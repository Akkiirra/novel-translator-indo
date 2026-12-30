from __future__ import annotations

from pathlib import Path

from app.core.document import Book

from .common import (
    DEFAULT_WATERMARK,
    build_library_filename,
    build_output_filename,
    build_txt_content,
    extract_novel_title_and_volume,
    format_indonesian_date,
    make_output_stem,
)


def build_output(book: Book, out_path: Path | str, fmt: str, **kwargs) -> Path:
    fmt = fmt.lower().lstrip(".")
    watermark = kwargs.get("watermark", DEFAULT_WATERMARK)
    if fmt == "epub":
        from .epub_builder import build_epub

        return build_epub(book, out_path, bilingual=kwargs.get("bilingual", False), watermark=watermark)
    if fmt == "pdf":
        from .pdf_builder import build_pdf

        return build_pdf(
            book,
            out_path,
            page_size=kwargs.get("page_size", "a5"),
            bilingual=kwargs.get("bilingual", False),
            watermark=watermark,
        )
    raise ValueError(f"Format output tidak dikenal: {fmt}")
