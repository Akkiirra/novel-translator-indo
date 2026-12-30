from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable

from app.core.document import Book, detect_language

SUPPORTED_INPUT = (".epub", ".pdf", ".txt", ".md", ".docx")


def file_fingerprint(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:24]


def load_book(
    path: Path | str,
    ocr: Callable[[bytes], str] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
) -> Book:
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".epub":
        from .epub_parser import parse_epub

        book = parse_epub(path)
    elif ext == ".pdf":
        from .pdf_parser import parse_pdf

        book = parse_pdf(path, ocr=ocr, progress=progress)
    elif ext in (".txt", ".md"):
        from .text_parsers import parse_txt

        book = parse_txt(path)
    elif ext == ".docx":
        from .text_parsers import parse_docx

        book = parse_docx(path)
    else:
        raise ValueError(f"Format {ext} belum didukung. Gunakan: {', '.join(SUPPORTED_INPUT)}")

    book.fingerprint = file_fingerprint(path)
    book.language = detect_language(book.sample_text(20000))
    if not book.chapters or book.char_count() == 0:
        book.warnings.append("Tidak ada teks yang berhasil diekstrak dari file ini.")
    return book
