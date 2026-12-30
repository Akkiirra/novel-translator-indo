from __future__ import annotations

import re
from typing import Callable, Sequence, TypeVar

T = TypeVar("T")

_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef]")


def estimate_tokens(text: str) -> int:
    """Perkiraan kasar: ~1 token per karakter CJK (Jepang/Mandarin), ~4 karakter per token untuk huruf latin."""
    cjk = len(_CJK_RE.findall(text))
    return int(cjk + (len(text) - cjk) / 4) + 1


def make_chunks(
    items: Sequence[T],
    max_tokens: int,
    key: Callable[[T], str] = lambda x: x,  # type: ignore[assignment,return-value]
    max_items: int = 60,
) -> list[list[T]]:
    """Kelompokkan paragraf berurutan tanpa memotong paragraf di tengah."""
    chunks: list[list[T]] = []
    cur: list[T] = []
    cur_tokens = 0
    for it in items:
        t = estimate_tokens(key(it))
        if cur and (cur_tokens + t > max_tokens or len(cur) >= max_items):
            chunks.append(cur)
            cur, cur_tokens = [], 0
        cur.append(it)
        cur_tokens += t
    if cur:
        chunks.append(cur)
    return chunks
