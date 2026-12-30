"""Builder PDF ramah HP: tipografi novel ringan + ilustrasi full-page otomatis portrait/landscape + header/footer."""
from __future__ import annotations

import io
import re
from html import escape
from pathlib import Path

import fitz

from app.config import FONTS_DIR
from app.core.document import Block, Book

from .common import DEFAULT_WATERMARK, block_html, chapter_needs_title, text_html, truncate_label

BASE_CSS = """
body {
  font-family: %(body_font)s;
  font-size: %(size).2fpt;
  line-height: 1.52;
  text-align: left;
  color: #191716;
}
p {
  margin: 0 0 %(p_gap).2fpt 0;
  text-indent: %(indent).2fpt;
}
p.divider {
  text-align: center;
  text-indent: 0;
  color: #7c7065;
  letter-spacing: 2pt;
  margin: %(div_gap).2fpt 0;
}
h1 {
  font-family: %(head_font)s;
  font-size: %(h1_size).2fpt;
  font-weight: bold;
  font-style: italic;
  text-align: center;
  line-height: 1.3;
  color: #151311;
  margin: 6pt 0 8pt 0;
}
h2 {
  font-family: %(head_font)s;
  font-size: %(h2_size).2fpt;
  font-weight: bold;
  font-style: italic;
  text-align: center;
  margin: 8pt 0 10pt 0;
}
h3, h4, h5, h6 {
  font-family: %(head_font)s;
  font-size: %(h3_size).2fpt;
  font-weight: bold;
  text-align: center;
}
.ch-rule {
  border-bottom: %(rule_w).2fpt solid #9d8943;
  margin: 0 0 %(ch_gap).2fpt 0;
  font-size: 2pt;
  line-height: 2pt;
}
.orig { color: #777777; font-size: %(orig_size).2fpt; text-indent: 0; margin-bottom: %(p_gap).2fpt; }
.img { text-align: center; margin: 8pt 0; text-indent: 0; }
.orn-end { text-align: center; text-indent: 0; color: #8c7f73; font-size: %(orn_size).2fpt; margin: 14pt 0 4pt 0; }
.tp-orn { text-align: center; text-indent: 0; color: #8c7f73; font-size: %(orn_size).2fpt; margin: 6pt 0; }
.title {
  font-family: %(head_font)s;
  font-size: %(tp_size).2fpt;
  text-align: center;
  text-indent: 0;
  font-weight: bold;
  font-style: italic;
  margin: 10pt 0 8pt 0;
}
.author { font-size: %(auth_size).2fpt; text-align: center; text-indent: 0; color: #57504a; margin: 2pt 0 14pt 0; }
.tp-wm { font-size: %(orn_size).2fpt; text-align: center; text-indent: 0; color: #6e645b; margin-top: 26pt; }
"""

HF_COLOR = (0.45, 0.42, 0.38)
PAGE_SIZES = {"a5": "a5", "a4": "a4", "b6": "b6", "letter": "letter"}
ACCENT = (0.58, 0.53, 0.48)
RULE_COLOR = (0.76, 0.72, 0.68)
WIN_FONTS = Path(r"C:\Windows\Fonts")

# Gambar >= 300px dianggap ilustrasi halaman penuh; di bawah itu dianggap ikon/ornamen inline.
FULL_PAGE_IMG_MIN_PX = 300
SCENE_DIVIDER_RE = re.compile(r"^[\s\*＊✦❖◇♦◆▪•·\-—–~～✝❀❁❂⁂☆★○●]{2,20}$")
SUBHEAD_PREFIXES = ("◆", "◇", "■", "□", "●", "○", "★", "☆", "❖")
TOC_TITLES = {"daftar isi", "table of contents", "contents", "toc", "目次", "もくじ", "目录", "目錄"}
MAJOR_TOC_RE = re.compile(
    r"^(?:【|\[|"
    r"(?:bab|chapter|bagian|part|side\s+story|cerita\s+sampingan|bonus|ekstra|extra)\b|"
    r"(?:prolog|prologue|epilog|epilogue|interlude|selingan|afterword|kata\s+penutup|penutup)\s*(?:[:\-–—0-9]|$))",
    re.IGNORECASE,
)
IND_NUM_WORDS = {
    "satu": "1", "dua": "2", "tiga": "3", "empat": "4", "lima": "5",
    "enam": "6", "tujuh": "7", "delapan": "8", "sembilan": "9", "sepuluh": "10",
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
}


def _clean_toc_heading_check(text: str) -> str:
    s = re.sub(r"[\s【】\[\]()—–\-✦❖◇♦◆·•:：]+", " ", (text or "").strip()).strip().lower()
    return s


def _is_toc_title(text: str) -> bool:
    return _clean_toc_heading_check(text) in TOC_TITLES


def _norm_toc_match(text: str) -> str:
    s = (text or "").lower()
    for k, v in IND_NUM_WORDS.items():
        s = re.sub(rf"\b{k}\b", v, s)
    s = re.sub(r"[^0-9a-z\u3040-\u30ff\u4e00-\u9fff]+", " ", s)
    return " ".join(s.split())


def _toc_num_token(norm_s: str) -> str:
    for tok in norm_s.split():
        if tok.isdigit() or tok in ("prolog", "prologue", "epilog", "epilogue", "bonus", "reboot"):
            return tok
    return ""


def _toc_similarity(entry: dict, lm: dict) -> float:
    en, ln = entry["norm"], lm["norm"]
    if not en or not ln:
        return 0.0
    if en == ln:
        score = 10.0
    else:
        ew, lw = set(en.split()), set(ln.split())
        inter = len(ew & lw)
        union = max(1, len(ew | lw))
        score = 5.5 * (inter / union)
        if en in ln or ln in en:
            score += 2.5
    et, lt = _toc_num_token(en), _toc_num_token(ln)
    if et and lt:
        score += 5.0 if et == lt else -5.0
    score += 1.4 if entry["is_major"] == lm["is_major"] else -1.2
    return score + 0.5


def _align_toc_to_landmarks(entries: list[dict], landmarks: list[dict]) -> list[int | None]:
    """Sejajarkan urutan item Daftar Isi dengan penanda bab/subjudul secara monotonik (DP)."""
    m, n = len(entries), len(landmarks)
    if m == 0 or n == 0:
        return [None] * m
    neg_inf = -1e9
    dp = [[neg_inf] * (n + 1) for _ in range(m + 1)]
    bt = [[0] * (n + 1) for _ in range(m + 1)]
    for j in range(n + 1):
        dp[0][j] = -0.12 * j
        if j > 0:
            bt[0][j] = 2  # lewati landmark
    for i in range(1, m + 1):
        dp[i][0] = -2.2 * i
        bt[i][0] = 3  # lewati entry
        for j in range(1, n + 1):
            pair_sc = dp[i - 1][j - 1] + _toc_similarity(entries[i - 1], landmarks[j - 1])
            skip_lm = dp[i][j - 1] - 0.12
            skip_en = dp[i - 1][j] - 2.2
            if pair_sc >= skip_lm and pair_sc >= skip_en:
                dp[i][j] = pair_sc
                bt[i][j] = 1
            elif skip_lm >= skip_en:
                dp[i][j] = skip_lm
                bt[i][j] = 2
            else:
                dp[i][j] = skip_en
                bt[i][j] = 3
    res: list[int | None] = [None] * m
    i, j = m, n
    while i > 0 and j > 0:
        move = bt[i][j]
        if move == 1:
            res[i - 1] = landmarks[j - 1]["page"]
            i -= 1
            j -= 1
        elif move == 2:
            j -= 1
        else:
            i -= 1
    return res


def _load_toc_fonts() -> tuple[fitz.Font, fitz.Font, fitz.Font, fitz.Font]:
    """Kembalikan (font_regular, font_bold, font_heading, font_cjk_fallback) untuk menggambar Daftar Isi."""
    custom = _find_custom_fonts()
    f_cjk = fitz.Font("cjk")
    if custom.get("regular"):
        f_reg = fitz.Font(fontfile=str(custom["regular"]))
        f_bld = fitz.Font(fontfile=str(custom.get("bold") or custom["regular"]))
        f_hd = fitz.Font(fontfile=str(custom.get("bolditalic") or custom.get("bold") or custom["regular"]))
        return f_reg, f_bld, f_hd, f_cjk
    f_reg = fitz.Font(fontfile=str(WIN_FONTS / "trebuc.ttf")) if (WIN_FONTS / "trebuc.ttf").exists() else fitz.Font("helv")
    f_bld = fitz.Font(fontfile=str(WIN_FONTS / "trebucbd.ttf")) if (WIN_FONTS / "trebucbd.ttf").exists() else f_reg
    if (WIN_FONTS / "georgiaz.ttf").exists():
        f_hd = fitz.Font(fontfile=str(WIN_FONTS / "georgiaz.ttf"))
    elif (WIN_FONTS / "georgiab.ttf").exists():
        f_hd = fitz.Font(fontfile=str(WIN_FONTS / "georgiab.ttf"))
    else:
        f_hd = fitz.Font("tibi")
    return f_reg, f_bld, f_hd, f_cjk


def _split_font_runs(text: str, primary: fitz.Font, fallback: fitz.Font) -> list[tuple[str, fitz.Font]]:
    if not text:
        return []
    runs: list[tuple[str, fitz.Font]] = []
    cur_chars: list[str] = []
    cur_font: fitz.Font | None = None
    for ch in text:
        fn = primary if primary.has_glyph(ord(ch)) else fallback
        if cur_font is not None and fn is not cur_font:
            runs.append(("".join(cur_chars), cur_font))
            cur_chars = [ch]
            cur_font = fn
        else:
            cur_chars.append(ch)
            cur_font = fn
    if cur_chars and cur_font is not None:
        runs.append(("".join(cur_chars), cur_font))
    return runs


def _measure_runs(text: str, primary: fitz.Font, fallback: fitz.Font, fontsize: float) -> float:
    return sum(fn.text_length(seg, fontsize=fontsize) for seg, fn in _split_font_runs(text, primary, fallback))


def _append_runs(
    tw: fitz.TextWriter,
    x: float,
    y: float,
    text: str,
    primary: fitz.Font,
    fallback: fitz.Font,
    fontsize: float,
) -> float:
    cur_x = x
    for seg, fn in _split_font_runs(text, primary, fallback):
        tw.append((cur_x, y), seg, font=fn, fontsize=fontsize)
        cur_x += fn.text_length(seg, fontsize=fontsize)
    return cur_x


def _layout_toc_rows(
    entries: list[dict],
    where: fitz.Rect,
    eff_size: float,
    scale: float,
) -> tuple[list[tuple[int, float]], int]:
    """Hitung posisi (halaman_lokal_toc, y_baseline) tiap baris Daftar Isi (1 baris per item)."""
    h1_size = eff_size * 1.55
    y_head = where.y0 + h1_size * 1.05
    y_rule = y_head + 9.0 * scale
    first_start_y = y_rule + 19.0 * scale
    next_start_y = where.y0 + 15.0 * scale

    has_sub = any(not e["is_major"] for e in entries) and any(e["is_major"] for e in entries)
    row_step = eff_size * (1.78 if len(entries) <= 18 else 1.48)
    major_gap = 4.0 * scale if has_sub else 0.0

    placements: list[tuple[int, float]] = []
    cur_pg = 0
    y_cur = first_start_y
    rows_on_pg = 0
    for e in entries:
        extra = major_gap if (e["is_major"] and rows_on_pg > 0) else 0.0
        if y_cur + extra + 3.0 * scale > where.y1:
            cur_pg += 1
            y_cur = next_start_y
            rows_on_pg = 0
            extra = 0.0
        y_row = y_cur + extra
        placements.append((cur_pg, y_row))
        y_cur = y_row + row_step
        rows_on_pg += 1
    return placements, cur_pg + 1


def _draw_toc_pages(
    toc_pages: dict[int, fitz.Page],
    entries: list[dict],
    placements: list[tuple[int, float]],
    where: fitz.Rect,
    eff_size: float,
    scale: float,
    total_pages: int,
) -> None:
    """Gambar halaman Daftar Isi dengan 1 baris per judul, titik-titik rapi (......), nomor halaman, dan link klik."""
    f_reg, f_bld, f_hd, f_cjk = _load_toc_fonts()
    has_sub = any(not e["is_major"] for e in entries) and any(e["is_major"] for e in entries)

    # Judul "Daftar Isi" + garis emas di halaman pertama Daftar Isi
    if 0 in toc_pages:
        pg0 = toc_pages[0]
        h1_size = eff_size * 1.55
        y_head = where.y0 + h1_size * 1.05
        y_rule = y_head + 9.0 * scale
        hd_text = "Daftar Isi"
        hd_w = _measure_runs(hd_text, f_hd, f_cjk, h1_size)
        tw_hd = fitz.TextWriter(pg0.rect)
        _append_runs(tw_hd, (pg0.rect.width - hd_w) / 2, y_head, hd_text, f_hd, f_cjk, h1_size)
        tw_hd.write_text(pg0, color=(0.082, 0.075, 0.067))

        sh = pg0.new_shape()
        sh.draw_line(fitz.Point(where.x0, y_rule), fitz.Point(where.x1, y_rule))
        sh.finish(color=(0.616, 0.537, 0.263), width=1.5 * scale)
        sh.commit()

    writers_main = {k: fitz.TextWriter(p.rect) for k, p in toc_pages.items()}
    writers_sub = {k: fitz.TextWriter(p.rect) for k, p in toc_pages.items()}
    writers_dots = {k: fitz.TextWriter(p.rect) for k, p in toc_pages.items()}

    dot_step = 4.2 * scale
    dot_fs = eff_size * 0.84
    min_dots_gap = 20.0 * scale
    x_right = where.x1

    for entry, (local_pg, y_base) in zip(entries, placements):
        pg = toc_pages[local_pg]
        is_major = entry["is_major"]
        fn = f_bld if is_major else f_reg
        tw_txt = writers_main[local_pg] if is_major else writers_sub[local_pg]
        tw_dot = writers_dots[local_pg]

        x_start = where.x0 if (is_major or not has_sub) else (where.x0 + 10.5 * scale)
        base_fs = eff_size * (0.94 if is_major else 0.90)
        num_fs = eff_size * (0.92 if is_major else 0.88)

        pg_num = max(1, min(int(entry.get("page") or 1), total_pages))
        num_str = str(pg_num)
        num_w = _measure_runs(num_str, fn, f_cjk, num_fs)
        x_num = x_right - num_w
        max_title_w = max(40.0 * scale, (x_num - min_dots_gap) - x_start)

        # Pastikan 100% hanya 1 baris: kecilkan sedikit bila hampir muat, baru potong dengan '…' bila sangat panjang
        label = entry["label"]
        row_fs = base_fs
        if _measure_runs(label, fn, f_cjk, row_fs) > max_title_w:
            for ratio in (0.94, 0.89, 0.85):
                cand_fs = base_fs * ratio
                if _measure_runs(label, fn, f_cjk, cand_fs) <= max_title_w:
                    row_fs = cand_fs
                    break
            else:
                row_fs = base_fs * 0.86
                trimmed = label
                while len(trimmed) > 4 and _measure_runs(trimmed.rstrip() + "…", fn, f_cjk, row_fs) > max_title_w:
                    trimmed = trimmed[:-1]
                label = trimmed.rstrip() + "…"

        x_title_end = _append_runs(tw_txt, x_start, y_base, label, fn, f_cjk, row_fs)
        _append_runs(tw_txt, x_num, y_base, num_str, fn, f_cjk, num_fs)

        # Titik-titik penghubung (.........) sejajar kolom vertikal menuju nomor halaman
        dot_min_x = x_title_end + 4.5 * scale
        dot_max_x = x_num - 5.0 * scale
        if dot_max_x >= dot_min_x:
            k_start = int((x_right - dot_max_x) // dot_step)
            k_end = int((x_right - dot_min_x) // dot_step) + 1
            dot_xs = [x_right - k * dot_step for k in range(max(1, k_start), max(1, k_end) + 1)]
            for gx in reversed(dot_xs):
                if dot_min_x <= gx <= dot_max_x:
                    tw_dot.append((gx, y_base), ".", font=f_reg, fontsize=dot_fs)

        # Tautan klik langsung ke halaman bab/subbab (nyaman saat baca di HP)
        pg.insert_link(
            {
                "kind": fitz.LINK_GOTO,
                "from": fitz.Rect(x_start, y_base - base_fs, x_right, y_base + 3.5 * scale),
                "page": pg_num - 1,
            }
        )

    for local_pg, pg in toc_pages.items():
        writers_dots[local_pg].write_text(pg, color=(0.56, 0.51, 0.45))
        writers_sub[local_pg].write_text(pg, color=(0.16, 0.145, 0.135))
        writers_main[local_pg].write_text(pg, color=(0.082, 0.075, 0.067))


def _find_custom_fonts() -> dict[str, Path]:
    """Cari font .ttf/.otf di folder fonts/ (opsional)."""
    found: dict[str, Path] = {}
    if not FONTS_DIR.exists():
        return found
    for f in sorted(FONTS_DIR.iterdir()):
        if f.suffix.lower() not in (".ttf", ".otf"):
            continue
        low = f.stem.lower()
        if "bolditalic" in low or "bold-italic" in low:
            found.setdefault("bolditalic", f)
        elif "bold" in low:
            found.setdefault("bold", f)
        elif "italic" in low:
            found.setdefault("italic", f)
        elif "regular" in low:
            found["regular"] = f
        else:
            found.setdefault("regular", f)
    return found


def _setup_fonts(archive: fitz.Archive) -> tuple[str, str, str]:
    """Muat font body & heading (prioritas: folder fonts/ -> Trebuchet MS & Georgia Windows -> bawaan)."""
    font_faces: list[str] = []
    custom = _find_custom_fonts()
    if custom.get("regular"):
        for key, weight, style in (
            ("regular", "normal", "normal"),
            ("bold", "bold", "normal"),
            ("italic", "normal", "italic"),
            ("bolditalic", "bold", "italic"),
        ):
            fp = custom.get(key)
            if fp:
                archive.add(fp.read_bytes(), fp.name)
                font_faces.append(
                    f'@font-face {{font-family: bodyfont; src: url("{fp.name}"); '
                    f"font-weight: {weight}; font-style: {style};}}"
                )
        return "bodyfont", "bodyfont", "\n".join(font_faces) + "\n"

    body_family = "sans-serif"
    head_family = "serif"
    trebuc_map = [
        ("trebuc.ttf", "normal", "normal"),
        ("trebucbd.ttf", "bold", "normal"),
        ("trebucit.ttf", "normal", "italic"),
        ("trebucbi.ttf", "bold", "italic"),
    ]
    if (WIN_FONTS / "trebuc.ttf").exists():
        for fname, weight, style in trebuc_map:
            fp = WIN_FONTS / fname
            if fp.exists():
                archive.add(fp.read_bytes(), fname)
                font_faces.append(
                    f'@font-face {{font-family: bodyfont; src: url("{fname}"); '
                    f"font-weight: {weight}; font-style: {style};}}"
                )
        body_family = "bodyfont"

    georgia_map = [
        ("georgia.ttf", "normal", "normal"),
        ("georgiab.ttf", "bold", "normal"),
        ("georgiai.ttf", "normal", "italic"),
        ("georgiaz.ttf", "bold", "italic"),
    ]
    if (WIN_FONTS / "georgia.ttf").exists():
        for fname, weight, style in georgia_map:
            fp = WIN_FONTS / fname
            if fp.exists():
                archive.add(fp.read_bytes(), fname)
                font_faces.append(
                    f'@font-face {{font-family: headfont; src: url("{fname}"); '
                    f"font-weight: {weight}; font-style: {style};}}"
                )
        head_family = "headfont"

    return body_family, head_family, ("\n".join(font_faces) + "\n" if font_faces else "")


def _prepare_image(data: bytes, max_dim: int = 1600, quality: int = 82) -> tuple[bytes, int, int]:
    """Kompres ilustrasi agar ringan tapi tetap tajam saat di-zoom di HP, kembalikan (bytes, w, h)."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            orig_w, orig_h = im.size
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if has_alpha:
                bg = Image.new("RGB", im.size, (255, 255, 255))
                rgba = im.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                im = bg
            else:
                im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > max_dim:
                scale = max_dim / max(w, h)
                w, h = max(1, int(w * scale)), max(1, int(h * scale))
                im = im.resize((w, h), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            out = buf.getvalue()
            if len(out) < len(data):
                return out, w, h
            return data, orig_w, orig_h
    except Exception:  # noqa: BLE001
        pix = fitz.Pixmap(data)
        return data, pix.width, pix.height


def _safe_hf_text(text: str, limit: int = 34) -> str:
    """Pastikan teks header/footer aman dirender font Latin-1 bawaan PDF (tanpa tanda '?' akibat karakter >255)."""
    repl = (
        text.replace("—", "-")
        .replace("–", "-")
        .replace("…", "...")
        .replace("“", '"')
        .replace("”", '"')
        .replace("‘", "'")
        .replace("’", "'")
        .replace("【", "[")
        .replace("】", "]")
    )
    cleaned = truncate_label(repl, limit)
    if all(ord(c) < 256 for c in cleaned):
        return cleaned
    ascii_only = "".join(c for c in cleaned if ord(c) < 256).strip()
    return ascii_only


def _draw_diamond(shape: fitz.Shape, cx: float, cy: float, r: float, fill=ACCENT) -> None:
    pts = [
        fitz.Point(cx, cy - r),
        fitz.Point(cx + r, cy),
        fitz.Point(cx, cy + r),
        fitz.Point(cx - r, cy),
        fitz.Point(cx, cy - r),
    ]
    shape.draw_polyline(pts)
    shape.finish(color=fill, fill=fill, width=0.4)


def _draw_ornamental_rule(page: fitz.Page, x0: float, x1: float, y: float, scale: float = 1.0) -> None:
    """Garis tipis berornamen berlian kecil di tengah dan titik halus di kedua ujung."""
    cx = (x0 + x1) / 2
    gap = 7.0 * scale
    sh = page.new_shape()
    sh.draw_line(fitz.Point(x0, y), fitz.Point(cx - gap, y))
    sh.draw_line(fitz.Point(cx + gap, y), fitz.Point(x1, y))
    sh.finish(color=RULE_COLOR, width=0.5 * scale)
    _draw_diamond(sh, cx, y, 2.3 * scale)
    _draw_diamond(sh, x0, y, 1.3 * scale, fill=RULE_COLOR)
    _draw_diamond(sh, x1, y, 1.3 * scale, fill=RULE_COLOR)
    sh.commit()


def _draw_title_frame(page: fitz.Page, margin: float, scale: float = 1.0) -> None:
    """Bingkai ganda dekoratif untuk halaman judul."""
    r = page.rect
    m = margin * 0.72
    outer = fitz.Rect(m, m, r.width - m, r.height - m)
    inset = 4.5 * scale
    inner = outer + (inset, inset, -inset, -inset)
    sh = page.new_shape()
    sh.draw_rect(outer)
    sh.finish(color=ACCENT, width=0.9 * scale)
    sh.draw_rect(inner)
    sh.finish(color=RULE_COLOR, width=0.45 * scale)
    for px, py in (
        (outer.x0, outer.y0),
        (outer.x1, outer.y0),
        (outer.x0, outer.y1),
        (outer.x1, outer.y1),
        ((outer.x0 + outer.x1) / 2, outer.y0),
        ((outer.x0 + outer.x1) / 2, outer.y1),
    ):
        _draw_diamond(sh, px, py, 3.0 * scale)
    sh.commit()


def _pdf_block_html(b: Block, bilingual: bool, img_attrs: str = "", elem_id: str = "") -> str:
    id_attr = f' id="{elem_id}"' if elem_id else ""
    if b.kind == "p":
        main = (b.translated or b.text).strip()
        if SCENE_DIVIDER_RE.match(main):
            return f'<p class="divider"{id_attr}>{text_html(main)}</p>'
    if b.kind == "h" and b.level == 1:
        main = b.translated or b.text
        html = f'<h1{id_attr}>{text_html(main)}</h1><div class="ch-rule">&nbsp;</div>'
        if bilingual and b.translated and b.translated != b.text:
            html += f'<p class="orig">{text_html(b.text)}</p>'
        return html
    raw = block_html(b, bilingual, img_attrs=img_attrs)
    if id_attr and raw.startswith("<"):
        gt = raw.find(">")
        sp = raw.find(" ")
        ins = sp if (0 < sp < gt) else gt
        if ins > 0:
            raw = raw[:ins] + id_attr + raw[ins:]
    return raw


def build_pdf(
    book: Book,
    out_path: Path | str,
    page_size: str = "a5",
    bilingual: bool = False,
    font_size: float | None = None,
    watermark: str = DEFAULT_WATERMARK,
) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wm = (watermark or "").strip()

    mediabox = fitz.paper_rect(PAGE_SIZES.get(page_size, "a5"))
    base_short = min(mediabox.width, mediabox.height)
    base_long = max(mediabox.width, mediabox.height)
    # Skala proporsional terhadap A5 (419.53pt) agar tampilan di layar HP selalu pas & nyaman dibaca
    scale = base_short / 419.53
    eff_size = (font_size if font_size is not None else 11.2) * (scale if font_size is None else 1.0)
    margin_x = round(35.0 * scale, 1)
    margin_y = round(38.0 * scale, 1)
    where = fitz.Rect(
        margin_x,
        margin_y + round(12.0 * scale, 1),
        mediabox.width - margin_x,
        mediabox.height - margin_y - round(14.0 * scale, 1),
    )

    archive = fitz.Archive()
    body_font, head_font, font_faces = _setup_fonts(archive)
    css = font_faces + (
        BASE_CSS
        % {
            "body_font": body_font,
            "head_font": head_font,
            "size": eff_size,
            "p_gap": eff_size * 0.78,
            "indent": eff_size * 1.65,
            "div_gap": eff_size * 1.1,
            "h1_size": eff_size * 1.55,
            "h2_size": eff_size * 1.28,
            "h3_size": eff_size * 1.12,
            "rule_w": 1.5 * scale,
            "ch_gap": eff_size * 1.15,
            "orig_size": eff_size * 0.80,
            "orn_size": eff_size * 0.86,
            "tp_size": eff_size * 1.95,
            "auth_size": eff_size * 1.10,
        }
    )

    # Siapkan gambar: pisahkan antara ilustrasi full-page dan ikon/ornamen kecil inline
    full_imgs: dict[str, tuple[bytes, int, int]] = {}
    inline_attrs: dict[str, str] = {}
    for name, data in book.images.items():
        try:
            comp, w, h = _prepare_image(data)
            if max(w, h) >= FULL_PAGE_IMG_MIN_PX or name == book.cover:
                full_imgs[name] = (comp, w, h)
            else:
                disp_w = min(w * 0.75 * scale, where.width * 0.45)
                disp_h = h * (disp_w / max(w, 1))
                inline_attrs[name] = f' style="width:{disp_w:.0f}pt; height:{disp_h:.0f}pt"'
                archive.add(comp, name)
        except Exception:  # noqa: BLE001
            inline_attrs[name] = ""

    # Semua segmen teks ditulis lewat satu DocumentWriter agar font body hanya di-embed SEKALI.
    tmp = out_path.with_suffix(".tmp.pdf")
    writer = fitz.DocumentWriter(str(tmp))
    text_page_idx = 0
    # Urutan halaman gabungan: ("title", text_idx) | ("text", text_idx, ch_title) | ("img", img_name) | ("toc", local_idx, "Daftar Isi")
    plan: list[tuple] = []
    toc: list[list] = []
    marker_pages: dict[str, int] = {}

    def emit_story(html: str, kind: str, ch_title: str = "") -> int:
        nonlocal text_page_idx
        start_final_pg = len(plan) + 1
        story = fitz.Story(html=html, user_css=css, archive=archive)
        more, guard = 1, 0
        while more:
            cur_final_pg = len(plan) + 1
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)

            def _record_pos(pos) -> None:
                eid = getattr(pos, "id", None)
                if eid and eid not in marker_pages:
                    marker_pages[eid] = cur_final_pg

            story.element_positions(_record_pos)
            story.draw(dev)
            writer.end_page()
            if kind == "title":
                plan.append(("title", text_page_idx))
            else:
                plan.append(("text", text_page_idx, ch_title))
            text_page_idx += 1
            guard += 1
            if guard > 5000:
                raise RuntimeError("Konten tidak muat di halaman.")
        return start_final_pg

    title = book.translated_title or book.title
    vol_str = (book.volume or "").strip()
    vol_in_title = bool(re.search(r"\b(?:vol(?:ume)?\.?|jilid|buku)\s*0*" + re.escape(vol_str) + r"\b", title, re.I)) if vol_str else False

    def emit_title_page() -> None:
        top_pad = int(mediabox.height * 0.25)
        vol_html = (
            f'<p class="author">Volume {escape(vol_str)}</p>'
            if (vol_str and not vol_in_title)
            else ""
        )
        author_html = f'<p class="author">{escape(book.author)}</p>' if book.author else ""
        wm_html = f'<p class="tp-wm">&#10022; &nbsp; {escape(wm)} &nbsp; &#10022;</p>' if wm else ""
        emit_story(
            f'<div style="margin-top:{top_pad}pt">'
            '<p class="tp-orn">&#10022; &nbsp;&middot;&nbsp; &#10022;</p>'
            f'<p class="title">{escape(title)}</p>'
            f"{vol_html}"
            f"{author_html}"
            '<p class="tp-orn">&mdash; &#10022; &mdash;</p>'
            f"{wm_html}"
            "</div>",
            kind="title",
        )

    def is_image_only_chapter(ch) -> bool:
        has_full = any(b.kind == "img" and b.src in full_imgs for b in ch.blocks)
        has_para = any(b.kind == "p" and (b.translated or b.text).strip() for b in ch.blocks)
        return has_full and not has_para

    def is_toc_chapter(ch) -> bool:
        if is_image_only_chapter(ch):
            return False
        if _is_toc_title(ch.title) or _is_toc_title(ch.display_title):
            return True
        first_txt = next(((b.translated or b.text).strip() for b in ch.blocks if b.kind in ("p", "h") and (b.translated or b.text).strip()), "")
        if first_txt and _is_toc_title(first_txt) and sum(1 for b in ch.blocks if b.href) >= 2:
            return True
        return False

    # Kumpulkan anchor pembuka bab & anchor subjudul (◆/◇) untuk membedakan bab utama vs subbab
    chapter_start_anchors: set[str] = set()
    subhead_anchors: set[str] = set()
    has_any_subheads = False
    for ch in book.chapters:
        if is_image_only_chapter(ch):
            continue
        first_text_checked = False
        for b in ch.blocks:
            if b.kind not in ("p", "h"):
                continue
            t = (b.translated or b.text).strip()
            if not t:
                continue
            if t.lstrip().startswith(SUBHEAD_PREFIXES):
                has_any_subheads = True
                if b.anchor:
                    for anc in b.anchor.split("|"):
                        if anc:
                            subhead_anchors.add(anc)
            if not first_text_checked:
                first_text_checked = True
                if ch.translate_title and not t.lstrip().startswith(SUBHEAD_PREFIXES) and b.anchor:
                    for anc in b.anchor.split("|"):
                        if anc:
                            chapter_start_anchors.add(anc)

    toc_ch_set: set[int] = set()
    for ci, ch in enumerate(book.chapters):
        if is_toc_chapter(ch):
            toc_ch_set.add(ci)
            nxt = ci + 1
            while nxt < len(book.chapters) and is_toc_chapter(book.chapters[nxt]):
                toc_ch_set.add(nxt)
                nxt += 1
            break

    toc_entries: list[dict] = []
    auto_toc_before_ch: int | None = None
    if toc_ch_set:
        for ci in sorted(toc_ch_set):
            for b in book.chapters[ci].blocks:
                if b.kind == "img":
                    continue
                raw_lbl = " ".join((b.translated or b.text or "").split()).strip()
                if not raw_lbl or SCENE_DIVIDER_RE.match(raw_lbl):
                    continue
                if wm and wm.lower() in raw_lbl.lower():
                    continue
                if not toc_entries and _is_toc_title(raw_lbl):
                    continue
                if _is_toc_title(raw_lbl) and not b.href:
                    continue
                lbl = re.sub(r"\s*[.…·•]{3,}\s*\d+\s*$", "", raw_lbl).strip()
                if not lbl:
                    continue
                if b.href and b.href in subhead_anchors:
                    is_maj = False
                else:
                    is_maj = bool(MAJOR_TOC_RE.match(lbl)) or (bool(b.href) and b.href in chapter_start_anchors)
                toc_entries.append(
                    {
                        "label": lbl,
                        "norm": _norm_toc_match(lbl),
                        "href": b.href,
                        "ch_idx": None,
                        "is_major": is_maj,
                        "page": None,
                    }
                )
        if toc_entries and not any(e["is_major"] for e in toc_entries) and not has_any_subheads:
            for e in toc_entries:
                e["is_major"] = True
    else:
        titled_chs = [
            (ci, c)
            for ci, c in enumerate(book.chapters)
            if c.translate_title and c.display_title.strip() and not is_image_only_chapter(c)
        ]
        if len(titled_chs) >= 2:
            auto_toc_before_ch = titled_chs[0][0]
            for ci, c in titled_chs:
                lbl = " ".join(c.display_title.split()).strip()
                toc_entries.append(
                    {
                        "label": lbl,
                        "norm": _norm_toc_match(lbl),
                        "href": "",
                        "ch_idx": ci,
                        "is_major": True,
                        "page": None,
                    }
                )

    toc_placements: list[tuple[int, float]] = []
    num_toc_pages = 0
    if toc_entries:
        toc_placements, num_toc_pages = _layout_toc_rows(toc_entries, where, eff_size, scale)

    # 1) Halaman 1: Cover light novel full-bleed (bila buku memiliki sampul / ilustrasi pembuka)
    cover_src: str | None = None
    if book.cover and book.cover in full_imgs:
        cover_src = book.cover
    elif book.chapters and is_image_only_chapter(book.chapters[0]):
        cover_src = next((b.src for b in book.chapters[0].blocks if b.kind == "img" and b.src in full_imgs), None)

    cover_bytes = full_imgs[cover_src][0] if cover_src else None
    if cover_src:
        plan.append(("img", cover_src))

    # 2) Halaman 2 (atau Halaman 1 jika tanpa cover): Halaman Judul & Kredit
    emit_title_page()

    # 3) Halaman 3+: Ilustrasi pembuka lainnya, Daftar Isi rapi (......... [hal]), lalu bab-bab cerita
    in_leading_imgs = True
    skipped_first_block_cover = False
    anchor_to_marker: dict[str, str] = {}
    chapter_start_pages: dict[int, int] = {}
    body_sub_markers: list[tuple[int, int, str, str, bool]] = []
    next_mid = 0

    def new_marker_id() -> str:
        nonlocal next_mid
        next_mid += 1
        return f"m{next_mid}"

    for ch_idx, ch in enumerate(book.chapters):
        if auto_toc_before_ch is not None and ch_idx == auto_toc_before_ch and num_toc_pages > 0:
            toc_start_pg = len(plan) + 1
            for t_pg in range(num_toc_pages):
                plan.append(("toc", t_pg, "Daftar Isi"))
            toc.append([1, "Daftar Isi", toc_start_pg])
            auto_toc_before_ch = None

        if ch_idx in toc_ch_set:
            if ch_idx == min(toc_ch_set) and num_toc_pages > 0:
                toc_start_pg = len(plan) + 1
                for t_pg in range(num_toc_pages):
                    plan.append(("toc", t_pg, "Daftar Isi"))
                toc.append([1, "Daftar Isi", toc_start_pg])
            continue

        if is_image_only_chapter(ch):
            imgs_to_emit = [
                b
                for b in ch.blocks
                if b.kind == "img"
                and b.src in full_imgs
                and not (in_leading_imgs and cover_bytes is not None and full_imgs[b.src][0] == cover_bytes)
            ]
            if not imgs_to_emit:
                if ch.translate_title and ch.display_title.strip() and cover_src:
                    if not toc or toc[0][2] != 1:
                        toc.insert(0, [1, ch.display_title, 1])
                continue
            first_pg = len(plan) + 1
            chapter_start_pages[ch_idx] = first_pg
            for b in imgs_to_emit:
                img_pg = len(plan) + 1
                if b.anchor:
                    mid = new_marker_id()
                    marker_pages[mid] = img_pg
                    for anc in b.anchor.split("|"):
                        if anc:
                            anchor_to_marker.setdefault(anc, mid)
                plan.append(("img", b.src))
            if ch.translate_title and ch.display_title.strip():
                toc.append([1, ch.display_title, first_pg])
            continue

        in_leading_imgs = False
        ch_start_pg = len(plan) + 1
        chapter_start_pages[ch_idx] = ch_start_pg
        ch_hdr_label = ch.display_title if ch.translate_title else ""
        buf_parts: list[str] = []
        if chapter_needs_title(ch):
            buf_parts.append(f'<h1>{escape(ch.display_title)}</h1><div class="ch-rule">&nbsp;</div>')

        has_any_text = False
        for b_idx, b in enumerate(ch.blocks):
            if (
                ch_idx == 0
                and b_idx == 0
                and not skipped_first_block_cover
                and b.kind == "img"
                and cover_bytes is not None
                and b.src in full_imgs
                and full_imgs[b.src][0] == cover_bytes
            ):
                skipped_first_block_cover = True
                continue

            b_txt = (b.translated or b.text or "").strip() if b.kind in ("p", "h") else ""
            is_subhead = bool(b_txt) and (b.kind == "h" or b_txt.lstrip().startswith(SUBHEAD_PREFIXES))
            elem_id = ""
            if b.anchor or is_subhead:
                elem_id = new_marker_id()
                if b.anchor:
                    for anc in b.anchor.split("|"):
                        if anc:
                            anchor_to_marker.setdefault(anc, elem_id)
                if is_subhead:
                    body_sub_markers.append(
                        (ch_idx, b_idx, b_txt, elem_id, b_txt.lstrip().startswith(SUBHEAD_PREFIXES))
                    )

            if b.kind == "img" and b.src in full_imgs:
                if buf_parts:
                    emit_story("<body>" + "\n".join(buf_parts) + "</body>", "text", ch_hdr_label)
                    buf_parts = []
                if elem_id:
                    marker_pages[elem_id] = len(plan) + 1
                plan.append(("img", b.src))
            elif b.kind == "img":
                if inline_attrs.get(b.src) is not None:
                    buf_parts.append(_pdf_block_html(b, bilingual, img_attrs=inline_attrs.get(b.src, ""), elem_id=elem_id))
            else:
                has_any_text = True
                buf_parts.append(_pdf_block_html(b, bilingual, elem_id=elem_id))

        if has_any_text:
            buf_parts.append('<p class="orn-end">&mdash; &#10022; &mdash;</p>')
        if buf_parts:
            emit_story("<body>" + "\n".join(buf_parts) + "</body>", "text", ch_hdr_label)
        if ch.translate_title and ch.display_title.strip():
            toc.append([1, ch.display_title, ch_start_pg])

    writer.close()
    del writer

    # Hubungkan setiap baris Daftar Isi ke nomor halaman finalnya secara presisi
    if toc_entries:
        for e in toc_entries:
            if e["ch_idx"] is not None:
                e["page"] = chapter_start_pages.get(e["ch_idx"])
            elif e["href"]:
                mid = anchor_to_marker.get(e["href"])
                if not mid and "#" in e["href"]:
                    mid = anchor_to_marker.get(e["href"].split("#", 1)[0])
                if mid:
                    e["page"] = marker_pages.get(mid)

        if any(e["page"] is None for e in toc_entries):
            toc_after_ch = (max(toc_ch_set) + 1) if toc_ch_set else 0
            subs_by_ch: dict[int, list[tuple[int, str, str, bool]]] = {}
            for ci, bi, btxt, mid, has_pref in body_sub_markers:
                if ci >= toc_after_ch:
                    subs_by_ch.setdefault(ci, []).append((bi, btxt, mid, has_pref))

            landmarks: list[dict] = []
            for ci in range(toc_after_ch, len(book.chapters)):
                if ci not in chapter_start_pages or is_image_only_chapter(book.chapters[ci]):
                    continue
                ch = book.chapters[ci]
                ch_pg = chapter_start_pages[ci]
                ch_norm = _norm_toc_match(ch.display_title) if ch.translate_title else ""
                ch_subs = subs_by_ch.get(ci, [])
                top_pref_same = any(
                    bi <= 4 and has_pref and _norm_toc_match(btxt) == ch_norm for bi, btxt, _, has_pref in ch_subs
                )
                if ch.translate_title and ch_norm and not top_pref_same:
                    landmarks.append({"norm": ch_norm, "is_major": True, "page": ch_pg})
                for bi, btxt, mid, has_pref in ch_subs:
                    bnorm = _norm_toc_match(btxt)
                    if not bnorm:
                        continue
                    if bi <= 4 and not has_pref and bnorm == ch_norm:
                        continue
                    pg_hit = marker_pages.get(mid, ch_pg)
                    landmarks.append({"norm": bnorm, "is_major": not has_pref and bool(MAJOR_TOC_RE.match(btxt)), "page": pg_hit})

            aligned = _align_toc_to_landmarks(toc_entries, landmarks)
            for e, pg_cand in zip(toc_entries, aligned):
                if e["page"] is None and pg_cand is not None:
                    e["page"] = pg_cand

        # Pastikan semua item memiliki nomor halaman valid & tidak mundur
        first_body_pg = min(chapter_start_pages.values()) if chapter_start_pages else 1
        last_pg = first_body_pg
        for e in toc_entries:
            if e["page"] is None:
                e["page"] = last_pg
            else:
                last_pg = e["page"]

    # Gabungkan halaman teks, halaman Daftar Isi, dan halaman ilustrasi full-bleed
    text_doc = fitz.open(str(tmp)) if text_page_idx > 0 else None
    out_doc = fitz.open()
    toc_pdf_indices: dict[int, int] = {}

    idx = 0
    while idx < len(plan):
        item = plan[idx]
        if item[0] in ("title", "text"):
            start_t = item[1]
            end_t = start_t
            while idx + 1 < len(plan) and plan[idx + 1][0] in ("title", "text") and plan[idx + 1][1] == end_t + 1:
                idx += 1
                end_t = plan[idx][1]
            out_doc.insert_pdf(text_doc, from_page=start_t, to_page=end_t)
        elif item[0] == "toc":
            out_doc.new_page(width=mediabox.width, height=mediabox.height)
            toc_pdf_indices[item[1]] = out_doc.page_count - 1
        elif item[0] == "img":
            comp, w, h = full_imgs[item[1]]
            if w > h:
                # Ilustrasi landscape -> halaman otomatis ikut landscape full gambar
                pw = base_long
                ph = max(72.0, round(base_long * (h / w), 2))
            else:
                # Ilustrasi portrait -> halaman portrait full gambar
                pw = base_short
                ph = max(72.0, round(base_short * (h / w), 2))
            pg = out_doc.new_page(width=pw, height=ph)
            pg.insert_image(pg.rect, stream=comp)
        idx += 1

    if text_doc is not None:
        text_doc.close()

    if toc_entries and toc_pdf_indices:
        toc_pdf_pages = {k: out_doc[pno] for k, pno in toc_pdf_indices.items()}
        _draw_toc_pages(toc_pdf_pages, toc_entries, toc_placements, where, eff_size, scale, total_pages=len(plan))

    # Tambahkan bingkai halaman judul + header/footer milik pengguna HANYA di halaman teks (bukan halaman ilustrasi!)
    short_book = _safe_hf_text(title, 34)
    wm_hf = _safe_hf_text(wm, 32)
    hf_fontsize = round(7.8 * scale, 2)

    for i, item in enumerate(plan):
        page = out_doc[i]
        kind = item[0]
        if kind == "img":
            # Halaman ilustrasi full gambar: bersih tanpa header, footer, atau tulisan tambahan
            continue
        if kind == "title":
            _draw_title_frame(page, margin_x, scale=scale)
            continue

        r = page.rect
        cx = r.width / 2
        ch_label = _safe_hf_text(item[2], 34)

        # Header berornamen (kiri: judul buku, kanan: bab aktif)
        hy = margin_y + 2 * scale
        _draw_ornamental_rule(page, margin_x, r.width - margin_x, hy, scale=scale)
        hdr_top = hy - 14 * scale
        if short_book:
            page.insert_textbox(
                fitz.Rect(margin_x, hdr_top, cx - 8 * scale, hy - 1 * scale),
                short_book,
                fontsize=hf_fontsize,
                fontname="tiit",
                color=HF_COLOR,
                align=0,
            )
        if ch_label:
            page.insert_textbox(
                fitz.Rect(cx + 8 * scale, hdr_top, r.width - margin_x, hy - 1 * scale),
                ch_label,
                fontsize=hf_fontsize,
                fontname="tiro",
                color=HF_COLOR,
                align=2,
            )

        # Footer berornamen (kiri: kredit/WM pengguna, kanan/tengah: nomor halaman)
        fy = r.height - margin_y - 2 * scale
        _draw_ornamental_rule(page, margin_x, r.width - margin_x, fy, scale=scale)
        ftr_y0, ftr_y1 = fy + 4 * scale, fy + 19 * scale
        if wm_hf:
            sh = page.new_shape()
            _draw_diamond(sh, margin_x + 2.5 * scale, ftr_y0 + 5.2 * scale, 2.1 * scale, fill=ACCENT)
            sh.commit()
            page.insert_textbox(
                fitz.Rect(margin_x + 8 * scale, ftr_y0, cx + 10 * scale, ftr_y1),
                wm_hf,
                fontsize=hf_fontsize,
                fontname="tiro",
                color=HF_COLOR,
                align=0,
            )
            page.insert_textbox(
                fitz.Rect(cx + 12 * scale, ftr_y0, r.width - margin_x, ftr_y1),
                f"- {i + 1} -",
                fontsize=hf_fontsize,
                fontname="tiro",
                color=HF_COLOR,
                align=2,
            )
        else:
            page.insert_textbox(
                fitz.Rect(margin_x, ftr_y0, r.width - margin_x, ftr_y1),
                f"- {i + 1} -",
                fontsize=hf_fontsize,
                fontname="tiro",
                color=HF_COLOR,
                align=1,
            )

    meta_title = f"{title} - Volume {vol_str}" if (vol_str and not vol_in_title) else title
    out_doc.set_metadata(
        {
            "title": meta_title,
            "author": book.author or "",
            "subject": f"Volume {vol_str}" if vol_str else "",
        }
    )
    if toc:
        out_doc.set_toc(toc)
    try:
        out_doc.subset_fonts()
    except Exception:  # noqa: BLE001
        pass
    out_doc.save(str(out_path), garbage=4, deflate=True, clean=True)
    out_doc.close()
    tmp.unlink(missing_ok=True)
    return out_path
