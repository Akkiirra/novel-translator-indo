from __future__ import annotations

import re

from app.core.document import Block, Chapter

HEADING_RE = re.compile(
    r"^\s*(?:"
    r"(?:chapter|bab|part|volume|prologue|epilogue|interlude|afterword|side\s*story|extra)\b.*"
    r"|第[0-9０-９一二三四五六七八九十百千万两〇零]+\s*[章話话幕部巻卷節节回集篇册冊].*"
    r"|(?:プロローグ|エピローグ|あとがき|序章|終章|终章|幕間|間章|番外編|番外|楔子|引子|序言|序幕|前言|尾声|尾聲|后记|後記|完本感言).*"
    r")$",
    re.IGNORECASE,
)


def is_heading_line(text: str) -> bool:
    t = text.strip()
    return 0 < len(t) <= 60 and bool(HEADING_RE.match(t))


def split_into_chapters(blocks: list[Block], fallback_size: int = 150) -> list[Chapter]:
    """Bagi daftar block menjadi bab.

    1. Pakai block heading ("h") dengan level paling tinggi bila ada.
    2. Jika tidak, deteksi baris seperti "Chapter 1" / "第一章" / "プロローグ".
    3. Jika tetap tidak ada, potong per `fallback_size` paragraf.
    """
    headings = [b for b in blocks if b.kind == "h"]
    if headings:
        top = min(b.level for b in headings)
        is_start = lambda b: b.kind == "h" and b.level == top  # noqa: E731
    else:
        for b in blocks:
            if b.kind == "p" and is_heading_line(b.text):
                b.kind, b.level = "h", 1
        is_start = lambda b: b.kind == "h"  # noqa: E731

    chapters: list[Chapter] = []
    current: Chapter | None = None
    for b in blocks:
        if is_start(b):
            current = Chapter(title=b.text.strip(), blocks=[b])
            chapters.append(current)
        else:
            if current is None:
                current = Chapter(title="Pembuka", blocks=[], translate_title=False)
                chapters.append(current)
            current.blocks.append(b)
    chapters = [c for c in chapters if c.blocks]

    if len(chapters) <= 1 and len(blocks) > fallback_size:
        chapters = []
        for i in range(0, len(blocks), fallback_size):
            chapters.append(
                Chapter(title=f"Bagian {i // fallback_size + 1}", blocks=blocks[i:i + fallback_size],
                        translate_title=False)
            )
    return chapters


def join_lines(a: str, b: str, lang: str) -> str:
    if not a:
        return b
    if not b:
        return a
    if lang in ("ja", "zh"):
        return a + b
    if a.endswith("-") and len(a) > 1 and a[-2].isalpha() and b[:1].islower():
        return a[:-1] + b
    return a + " " + b
