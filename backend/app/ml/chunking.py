"""Split a submission into ~400-token passages with overlap, keeping page numbers and section headings.

PDF text carries "[page N]" markers (app.services.pdf); pasted text has none and counts as page 1.
Tokens are approximated as words * 1.3, so the default 300-word window is about 400 tokens.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PAGE_MARKER = re.compile(r"^\[page (\d+)\]\s*$")
TRUNCATION = re.compile(r"^\[truncated: .*\]$")
HEADING = re.compile(
    r"^(?:#{1,4}\s+\S.*|(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+[A-Z][^.!?]{1,80}|[A-Z][A-Za-z ,&/-]{2,60}:?)$"
)


@dataclass
class Chunk:
    text: str
    page_start: int
    page_end: int
    section: str
    start_word: int

    def label(self) -> str:
        pages = (
            f"page {self.page_start}"
            if self.page_start == self.page_end
            else (f"pages {self.page_start}-{self.page_end}")
        )
        return f"[{pages}{' / ' + self.section if self.section else ''}]"


def _is_heading(line: str) -> bool:
    words = line.split()
    return 0 < len(words) <= 10 and bool(HEADING.match(line)) and not line.endswith((",", ";"))


def document_words(text: str) -> list[tuple[str, int, str]]:
    """Every word of the document with its page and the section heading above it (markers removed)."""
    words: list[tuple[str, int, str]] = []
    page, section = 1, ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or TRUNCATION.match(line):
            continue
        marker = PAGE_MARKER.match(line)
        if marker:
            page = int(marker.group(1))
            continue
        if _is_heading(line):
            section = line.lstrip("#").strip().rstrip(":")[:80]
        words.extend((w, page, section) for w in line.split())
    return words


def chunk_text(text: str, chunk_words: int = 300, overlap_words: int = 50) -> list[Chunk]:
    """Split text into windows of ``chunk_words`` words, each starting ``chunk_words - overlap_words`` after
    the previous one, so a sentence cut at a boundary appears whole in one of the two neighbours. Each chunk
    remembers the [page N] markers and the latest heading it falls under."""
    words = document_words(text)
    if not words:
        return []
    step = max(chunk_words - overlap_words, 1)
    chunks = []
    start = 0
    while start < len(words):
        window = words[start : start + chunk_words]
        chunks.append(
            Chunk(
                text=" ".join(w for w, _, _ in window),
                page_start=window[0][1],
                page_end=window[-1][1],
                section=window[0][2] or window[-1][2],
                start_word=start,
            )
        )
        if start + chunk_words >= len(words):
            break
        start += step
    return chunks
