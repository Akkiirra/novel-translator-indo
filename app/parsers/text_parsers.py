from __future__ import annotations

import re
from pathlib import Path

from app.core.document import Block, Book, detect_language

from .common import join_lines, split_into_chapters


def read_text_file(path: Path | str) -> str:
    data = Path(path).read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    # Deteksi otomatis encoding non-UTF8 (GB18030/GBK/Big5 untuk novel China, Shift-JIS/CP932 untuk Jepang)
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        if best is not None:
            return str(best)
    except Exception:  # noqa: BLE001
        pass
    for enc in ("gb18030", "cp932", "big5", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_txt(path: Path | str) -> Book:
    text = read_text_file(path).replace("\r\n", "\n").replace("\r", "\n")
    lang = detect_language(text[:20000])
    blank_splits = len(re.findall(r"\n\s*\n", text))
    lines_total = text.count("\n") + 1
    if blank_splits > lines_total * 0.1:
        raw_paras = re.split(r"\n\s*\n", text)
        paras = []
        for rp in raw_paras:
            joined = ""
            for ln in rp.split("\n"):
                joined = join_lines(joined, ln.strip(), lang)
            if joined.strip():
                paras.append(joined.strip())
    else:
        paras = [ln.strip() for ln in text.split("\n") if ln.strip()]
    book = Book(title=Path(path).stem)
    book.chapters = split_into_chapters([Block("p", p) for p in paras])
    return book


def parse_docx(path: Path | str) -> Book:
    import docx

    d = docx.Document(str(path))
    blocks: list[Block] = []
    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        style = (p.style.name if p.style is not None else "") or ""
        low = style.lower()
        if low.startswith("heading") or low == "title":
            m = re.search(r"\d+", style)
            blocks.append(Block("h", t, level=int(m.group()) if m else 1))
        else:
            blocks.append(Block("p", t))
    props = d.core_properties
    book = Book(title=(props.title or "").strip() or Path(path).stem, author=(props.author or "").strip())
    book.chapters = split_into_chapters(blocks)
    return book
