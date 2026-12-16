"""Split a submission into passages with overlap, keeping page numbers and section headings.

PDF text carries "[page N]" markers (app.services.pdf); pasted text has none and counts as page 1.

A chunk is at most ``chunk_words`` words and, when a token counter is given, at most ``max_tokens`` model
tokens: bge-small reads 512 tokens and fastembed silently truncates anything longer, so an over-long chunk
is shrunk until it fits instead of losing its end.

Called by: app.ml.evidence (index_submission) and app.agents.tools.evidence (keyword index).
Calls: nothing in the app (pure Python).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

PAGE_MARKER = re.compile(r"^\[page (\d+)\]\s*$")
TRUNCATION = re.compile(r"^\[truncated: .*\]$")
MARKDOWN_HEADING = re.compile(r"^#{1,4}\s+\S")
# "2.", "3.1", "IV." followed by a capitalised title; at most two digits per level (not "2020 We ...").
NUMBERED_HEADING = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*\.?|[IVX]{1,5}\.)\s+[A-Z][^.!?]{0,80}$")
WORD = re.compile(r"^[A-Za-z][A-Za-z&/'-]*$")
SMALL_WORDS = frozenset("a an and as at by for from in into of on or the to vs via with".split())
# A line that starts like a sentence or ends on a word that needs a continuation is a wrapped line.
SENTENCE_STARTS = frozenset("we our it its this these they their i finally then however thus so".split())
CONTINUATION_ENDS = SMALL_WORDS | frozenset("before after than that which who is are was were be".split())
MAX_HEADING_WORDS = 8
MAX_SENTENCE_CASE_WORDS = 4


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


def is_heading(line: str) -> bool:
    """A section heading: markdown, numbered ("2. Related Work"), ALL CAPS, Title Case (up to 8 words) or a
    short sentence-case title ("Related work", up to 4 words). Wrapped sentence lines do not count: they
    start like a sentence ("We ...", "Our ..."), end on a word that needs a continuation ("... before"),
    or carry sentence punctuation."""
    line = line.strip()
    if not line or line.endswith((",", ";", ".")) or len(line) > 90:
        return False
    if MARKDOWN_HEADING.match(line):
        return True
    if NUMBERED_HEADING.match(line):
        return len(line.split()) <= MAX_HEADING_WORDS + 1
    words = line.rstrip(":").split()
    if not words or len(words) > MAX_HEADING_WORDS or not all(WORD.match(w) for w in words):
        return False
    first, last = words[0].lower(), words[-1].lower()
    if first in SENTENCE_STARTS or (len(words) > 1 and last in CONTINUATION_ENDS):
        return False
    if line.isupper():
        return True
    significant = [w for w in words[1:] if w.lower() not in SMALL_WORDS]
    if words[0][0].isupper() and all(w[0].isupper() for w in significant):
        return True  # Title Case
    return words[0][0].isupper() and len(words) <= MAX_SENTENCE_CASE_WORDS and first not in ("the", "a", "an")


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
        if is_heading(line):
            section = line.lstrip("#").strip().rstrip(":")[:80]
        words.extend((w, page, section) for w in line.split())
    return words


def chunk_text(
    text: str,
    chunk_words: int = 300,
    overlap_words: int = 50,
    count_tokens: Callable[[str], int] | None = None,
    max_tokens: int = 512,
) -> list[Chunk]:
    """Split text into windows of ``chunk_words`` words, each starting ``chunk_words - overlap_words`` after
    the previous one, so a sentence cut at a boundary appears whole in one of the two neighbours. Each chunk
    remembers the [page N] markers and the latest heading it falls under.

    With ``count_tokens`` a window whose token count exceeds ``max_tokens`` is shrunk (by 10% steps) until
    it fits; the overlap shrinks in proportion, so every word is still in at least one chunk.
    """
    words = document_words(text)
    if not words:
        return []
    chunks = []
    start = 0
    while start < len(words):
        size = chunk_words
        window = words[start : start + size]
        if count_tokens is not None:
            while size > 1 and count_tokens(" ".join(w for w, _, _ in window)) > max_tokens:
                size = max(1, int(size * 0.9))
                window = words[start : start + size]
        chunks.append(
            Chunk(
                text=" ".join(w for w, _, _ in window),
                page_start=window[0][1],
                page_end=window[-1][1],
                section=window[0][2] or window[-1][2],
                start_word=start,
            )
        )
        if start + size >= len(words):
            break
        # The overlap shrinks with a shrunk window (token limit), so no word is skipped between chunks.
        overlap = overlap_words * size // chunk_words if chunk_words else 0
        start += max(size - overlap, 1)
    return chunks
