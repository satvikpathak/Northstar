import io

import pytest
from pypdf import PdfWriter

from app.services.pdf import PdfExtractionError, extract_pdf_text
from tests.pdf_utils import make_pdf


def _write(tmp_path, data: bytes, name="doc.pdf"):
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_extracts_text_with_page_markers(tmp_path):
    path = _write(tmp_path, make_pdf(["Problem statement (draft)", "Results: macro-F1 0.91"]))
    text = extract_pdf_text(path)
    assert text.startswith("[page 1]\nProblem statement (draft)")
    assert "[page 2]\nResults: macro-F1 0.91" in text
    assert "[truncated" not in text


def test_truncates_explicitly_on_char_limit(tmp_path):
    path = _write(tmp_path, make_pdf([f"Page {i} " + "x" * 80 for i in range(1, 11)]))
    text = extract_pdf_text(path, max_chars=300)
    assert text.endswith("of 10]")
    assert "[truncated: character limit of 300 reached" in text
    assert len(text) < 300 + 120
    assert "[page 10]" not in text


def test_truncates_explicitly_on_page_limit(tmp_path):
    path = _write(tmp_path, make_pdf(["one", "two", "three"]))
    text = extract_pdf_text(path, max_pages=2)
    assert "[page 2]\ntwo" in text
    assert "[page 3]" not in text
    assert text.endswith("[truncated: page limit of 2 reached; text kept up to page 2 of 3]")


def test_page_without_text_is_marked(tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    text = extract_pdf_text(_write(tmp_path, buffer.getvalue()))
    assert text == "[page 1]\n(no extractable text on this page)"


def test_rejects_corrupt_and_encrypted_pdfs(tmp_path):
    with pytest.raises(PdfExtractionError):
        extract_pdf_text(_write(tmp_path, b"%PDF-1.4\nthis is not really a pdf", "bad.pdf"))

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(user_password="secret", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(PdfExtractionError, match="password"):
        extract_pdf_text(_write(tmp_path, buffer.getvalue(), "locked.pdf"))


def test_truncation_note_never_names_a_page_that_was_not_kept(tmp_path):
    path = _write(tmp_path, make_pdf(["abc", "def", "ghi"]))
    # "[page 1]\nabc" is 12 characters plus the 2-character joiner: no room left for page 2.
    text = extract_pdf_text(path, max_chars=14)
    assert "[page 2]" not in text
    assert text.endswith("text kept up to page 1 of 3]")
