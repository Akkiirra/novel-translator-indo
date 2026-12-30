"""Representasi internal buku, terlepas dari format input/output."""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Block:
    kind: str  # "p" (paragraf) | "h" (judul) | "img" (gambar)
    text: str = ""
    src: str = ""  # nama gambar di Book.images (untuk kind="img")
    level: int = 1  # level heading
    translated: str | None = None
    anchor: str = ""  # id anchor sumber (mis. "xhtml/p-002.xhtml#id-a003")
    href: str = ""  # target tautan internal (mis. pada item Daftar Isi EPUB)


@dataclass
class Chapter:
    title: str
    blocks: list[Block] = field(default_factory=list)
    translated_title: str | None = None
    translate_title: bool = True  # False untuk judul otomatis seperti "Bagian 3"

    @property
    def display_title(self) -> str:
        return self.translated_title or self.title


@dataclass
class Book:
    title: str
    author: str = ""
    language: str = "unknown"  # "ja" | "zh" | "en" | "unknown"
    chapters: list[Chapter] = field(default_factory=list)
    images: dict[str, bytes] = field(default_factory=dict)
    cover: str | None = None
    fingerprint: str = ""
    translated_title: str | None = None
    volume: str = ""
    warnings: list[str] = field(default_factory=list)

    def text_blocks(self):
        for ch in self.chapters:
            for b in ch.blocks:
                if b.kind in ("p", "h") and b.text.strip():
                    yield b

    def char_count(self) -> int:
        return sum(len(b.text) for b in self.text_blocks())

    def sample_text(self, limit: int = 5000) -> str:
        out, n = [], 0
        for b in self.text_blocks():
            out.append(b.text)
            n += len(b.text)
            if n >= limit:
                break
        return "\n".join(out)

    def translated_ratio(self) -> float:
        blocks = list(self.text_blocks())
        if not blocks:
            return 0.0
        return sum(1 for b in blocks if b.translated) / len(blocks)

    def is_complete(self) -> bool:
        blocks = list(self.text_blocks())
        return bool(blocks) and all(bool(b.translated and str(b.translated).strip()) for b in blocks)


# Hiragana & Katakana murni (tanpa tanda baca bersama seperti '・' \u30fb agar teks Mandarin tidak salah deteksi)
_KANA_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\uff66-\uff9f]")
_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def detect_language(text: str) -> str:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return "unknown"
    total = len(chars)
    kana = len(_KANA_RE.findall(text)) / total
    han = len(_HAN_RE.findall(text)) / total
    cjk = kana + han
    latin = len(_LATIN_RE.findall(text)) / total
    if cjk > 0.15:
        # Teks Jepang selalu memiliki porsi Hiragana/Katakana; teks Mandarin murni Hanzi
        return "ja" if kana >= 0.02 else "zh"
    if latin > 0.5:
        return "en"
    return "unknown"
