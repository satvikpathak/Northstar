"""Text extraction from submitted PDFs (pypdf), with page markers and an explicit size cap."""

from __future__ import annotations

import logging
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import DependencyError, PdfReadError

from app.config import get_settings

log = logging.getLogger(__name__)

# The page and character caps are pdf_max_pages / pdf_max_chars in app/config.py (300 pages, 200,000
# characters: roughly 50k tokens, enough for a full report and bounded for the reviewer's context).


class PdfExtractionError(ValueError):
    """The file is not a readable PDF (corrupt, or encrypted with a password)."""


def extract_pdf_text(path: str | Path, max_chars: int | None = None, max_pages: int | None = None) -> str:
    """Return the PDF's text with a "[page N]" marker before each page.

    Extraction stops at `max_pages` pages or `max_chars` characters; when it stops early the text ends with
    a "[truncated: ...]" line saying how much was kept, so a reader (or the reviewer agent) never mistakes
    a partial document for a complete one. Pages without a text layer (scans) are marked as such.
    Both limits default to pdf_max_pages / pdf_max_chars in app/config.py.
    """
    settings = get_settings()
    max_chars = settings.pdf_max_chars if max_chars is None else max_chars
    max_pages = settings.pdf_max_pages if max_pages is None else max_pages
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfExtractionError("The PDF is password-protected")
        total = len(reader.pages)
    except PdfExtractionError:
        raise
    except (PdfReadError, DependencyError, OSError, ValueError, KeyError, TypeError) as exc:
        raise PdfExtractionError(f"Could not read the PDF: {exc}") from exc

    chunks: list[str] = []
    used = 0
    truncated_reason = ""
    pages_done = 0
    for number in range(1, total + 1):
        if number > max_pages:
            truncated_reason = f"page limit of {max_pages} reached"
            break
        try:
            text = (reader.pages[number - 1].extract_text() or "").strip()
        except Exception as exc:  # pypdf raises many types on malformed content streams
            log.warning("pdf page %s of %s failed: %s", number, path, exc)
            text = ""
        body = f"[page {number}]\n{text or '(no extractable text on this page)'}"
        if used + len(body) > max_chars:
            room = max_chars - used
            if room > len(f"[page {number}]\n"):  # keep a partial page only if some of its text fits
                chunks.append(body[:room])
                pages_done = number  # this page is partly kept
            truncated_reason = f"character limit of {max_chars} reached"
            break
        chunks.append(body)
        used += len(body) + 2  # the blank line that joins chunks
        pages_done = number

    result = "\n\n".join(chunks)
    if truncated_reason:
        result += f"\n\n[truncated: {truncated_reason}; text kept up to page {pages_done} of {total}]"
    return result
