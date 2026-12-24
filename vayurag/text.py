"""Turn page text into passages worth retrieving."""
from __future__ import annotations

import re

MIN_WORDS = 40


def windows(page: str, size: int = 200, overlap: int = 40) -> list[str]:
    """Split a page into windows of about `size` words that share `overlap` words.
    A tail shorter than the overlap joins the window before it."""
    words = page.split()
    out, start = [], 0
    while start < len(words):
        end = start + size
        if len(words) - end <= overlap:
            out.append(" ".join(words[start:]))
            break
        out.append(" ".join(words[start:end]))
        start = end - overlap
    return out


def is_passage(chunk: str) -> bool:
    """False for fragments, reference lists, contents pages and tables of figures."""
    words = chunk.split()
    if len(words) < MIN_WORDS:
        return False
    if len(re.findall(r"doi:|et al|https?://", chunk)) >= 3 or ". . ." in chunk or "......" in chunk:
        return False
    plain = sum(1 for w in words if re.fullmatch(r"[(\"'“]?[A-Za-z][A-Za-z'’\-]+[)\"'”.,;:?!]*", w))
    return plain / len(words) >= 0.6
