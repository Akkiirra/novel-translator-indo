"""Parser PDF: teks biasa (horizontal & vertikal Jepang) + halaman scan/ilustrasi."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Callable

import fitz  # PyMuPDF

from app.core.document import Block, Book, Chapter, detect_language

from .common import is_heading_line, join_lines, split_into_chapters

ENDS = tuple("。．.！？!?」』）)…―—〟”’\"'~～♪》")
OPENERS = ("\u3000", "「", "『", "（", "“", "―", "──", "——", "《")
PAGE_NUM_RE = re.compile(r"^[\s\-–—・()（）\[\]]*([0-9０-９]+|[ivxlcdmIVXLCDM]+)[\s\-–—・()（）\[\]]*$")

OcrFn = Callable[[bytes], str]


def _line_text(line: dict) -> str:
    return "".join(s.get("text", "") for s in line.get("spans", []))


def _page_lines(page: fitz.Page) -> tuple[list[dict], bool]:
    d = page.get_text("dict", sort=True)
    lines = []
    for b in d.get("blocks", []):
        if b.get("type", 0) != 0:
            continue
        for ln in b.get("lines", []):
            t = _line_text(ln)
            if not t.strip():
                continue
            dx, dy = ln.get("dir", (1, 0))
            sizes = [s.get("size", 10) for s in ln.get("spans", [])] or [10]
            lines.append({
                "text": t, "bbox": ln["bbox"], "vertical": abs(dy) > abs(dx),
                "block": b.get("number", 0), "size": max(sizes),
            })
    vertical = sum(1 for ln in lines if ln["vertical"]) > len(lines) / 2 if lines else False
    if vertical:
        # Tulisan vertikal Jepang: kolom dibaca dari kanan ke kiri, atas ke bawah
        lines.sort(key=lambda ln: (-round(ln["bbox"][2] / 3), ln["bbox"][1]))
    return lines, vertical


def _norm_hf(text: str) -> str:
    return re.sub(r"[0-9０-９]+", "#", text.strip())[:80]


def _build_paragraphs(lines: list[dict], vertical: bool, lang: str) -> list[str]:
    if not lines:
        return []
    if vertical:
        start = lambda ln: ln["bbox"][1]  # noqa: E731
        end = lambda ln: ln["bbox"][3]  # noqa: E731
    else:
        start = lambda ln: ln["bbox"][0]  # noqa: E731
        end = lambda ln: ln["bbox"][2]  # noqa: E731
    min_start = min(start(ln) for ln in lines)
    max_end = max(end(ln) for ln in lines)
    full = max(1.0, max_end - min_start)

    paras: list[str] = []
    cur = ""
    prev = None
    for ln in lines:
        raw = ln["text"]
        t = raw.strip()
        new = prev is None
        if prev is not None:
            prev_t = prev["text"].strip()
            indent = start(ln) - min_start
            if raw.startswith(OPENERS) or (lang not in ("ja", "zh") and t.startswith(("“", '"'))):
                new = True
            elif indent > ln["size"] * 0.8:
                new = True
            elif end(prev) < min_start + full * 0.85 and prev_t.endswith(ENDS):
                new = True
            elif is_heading_line(t) or is_heading_line(prev_t):
                new = True
        if new and cur:
            paras.append(cur)
            cur = ""
        cur = join_lines(cur, t, lang)
        prev = ln
    if cur:
        paras.append(cur)
    return paras


def parse_pdf(
    path: Path | str,
    ocr: OcrFn | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> Book:
    doc = fitz.open(str(path))
    meta = doc.metadata or {}
    book = Book(title=(meta.get("title") or "").strip() or Path(path).stem, author=(meta.get("author") or "").strip())

    # --- Pass 1: ambil baris per halaman, tandai halaman gambar/scan ---
    pages: list[dict] = []
    all_text = []
    for i, page in enumerate(doc):
        lines, vertical = _page_lines(page)
        text_len = sum(len(ln["text"].strip()) for ln in lines)
        area = abs(page.rect)
        img_area = 0.0
        try:
            for info in page.get_image_info():
                img_area += abs(fitz.Rect(info["bbox"]) & page.rect)
        except Exception:  # noqa: BLE001
            pass
        is_image_page = text_len < 30 and area > 0 and img_area / area > 0.4
        pages.append({"lines": lines, "vertical": vertical, "image": is_image_page})
        if lines:
            all_text.append("".join(ln["text"] for ln in lines[:30]))
    lang = detect_language("\n".join(all_text)[:20000])
    if lang == "unknown" and ocr is not None:
        lang = "ja"  # buku hasil scan; bahasa akan dideteksi ulang setelah OCR

    # --- Buang header/footer yang berulang & nomor halaman ---
    def _hf_key(text: str) -> str:
        t = text.strip()
        return t if is_heading_line(t) else _norm_hf(t)

    edge_counter: Counter[str] = Counter()
    for p in pages:
        if p["lines"]:
            edge_counter[_hf_key(p["lines"][0]["text"])] += 1
            if len(p["lines"]) > 1:
                edge_counter[_hf_key(p["lines"][-1]["text"])] += 1
    threshold = max(3, int(len(pages) * 0.3))
    repeated = {k for k, v in edge_counter.items() if v >= threshold}
    for p in pages:
        lines = p["lines"]
        for idx in (0, -1):
            if lines and (_hf_key(lines[idx]["text"]) in repeated or PAGE_NUM_RE.match(lines[idx]["text"])):
                lines.pop(idx)
        p["lines"] = [ln for ln in lines if not PAGE_NUM_RE.match(ln["text"])]

    # --- Pass 2: susun paragraf ---
    items: list[tuple[int, Block]] = []  # (nomor halaman, block)
    for i, p in enumerate(pages):
        if progress:
            progress(i + 1, len(pages), f"Membaca halaman {i + 1}/{len(pages)}")
        if p["image"]:
            page = doc[i]
            ocr_text = ""
            if ocr is not None:
                png = page.get_pixmap(dpi=200).tobytes("png")
                ocr_text = (ocr(png) or "").strip()
            if ocr_text:
                for para in re.split(r"\n\s*\n", ocr_text):
                    para = para.strip()
                    if para:
                        kind = "h" if is_heading_line(para) else "p"
                        items.append((i, Block(kind, para.replace("\n", "" if lang in ("ja", "zh") else " "))))
            else:
                name = f"page{i + 1:04d}.jpg"
                book.images[name] = page.get_pixmap(dpi=120).tobytes("jpg", jpg_quality=85)
                items.append((i, Block("img", src=name)))
                if i == 0:
                    book.cover = name
            continue

        paras = _build_paragraphs(p["lines"], p["vertical"], lang)
        for j, para in enumerate(paras):
            # Sambung paragraf yang terpotong antar halaman
            if j == 0 and items and items[-1][1].kind == "p" and not items[-1][1].text.endswith(ENDS) \
                    and not is_heading_line(para) and not para.startswith(OPENERS):
                prev = items[-1][1]
                prev.text = join_lines(prev.text, para, lang)
                continue
            items.append((i, Block("p", para)))

    # --- Pembagian bab: daftar isi PDF -> deteksi judul -> per N paragraf ---
    toc = [t for t in doc.get_toc(simple=True) if t[2] >= 1]
    if toc:
        top = min(t[0] for t in toc)
        starts = [(t[2] - 1, t[1].strip()) for t in toc if t[0] == top]
        starts.sort()
        if starts and starts[0][0] > 0:
            starts.insert(0, (0, "Pembuka"))
        for idx, (pg, title) in enumerate(starts):
            nxt = starts[idx + 1][0] if idx + 1 < len(starts) else 10**9
            blocks = [b for (p_no, b) in items if pg <= p_no < nxt]
            if blocks:
                book.chapters.append(Chapter(title=title or f"Bagian {idx + 1}", blocks=blocks,
                                             translate_title=title != "Pembuka"))
    if not book.chapters:
        book.chapters = split_into_chapters([b for _, b in items])

    if ocr is None and sum(1 for p in pages if p["image"]) > len(pages) * 0.5:
        book.warnings.append(
            "Sebagian besar halaman PDF ini berupa gambar (hasil scan). Aktifkan OCR agar teksnya bisa diterjemahkan."
        )
    if not book.cover and len(doc) > 0:
        try:
            book.images["pdf_cover_p1.jpg"] = doc[0].get_pixmap(dpi=130).tobytes("jpg", jpg_quality=85)
            book.cover = "pdf_cover_p1.jpg"
        except Exception:  # noqa: BLE001
            pass
    doc.close()
    return book
