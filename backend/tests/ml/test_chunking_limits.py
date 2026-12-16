"""Section labels must come from real headings, and no chunk may exceed the model's 512-token window
(fastembed silently truncates longer input, so the end of such a chunk would never be searchable)."""

import pytest

from app.ml.chunking import chunk_text, document_words, is_heading


@pytest.mark.parametrize(
    "line",
    [
        "Introduction",
        "Related work",
        "Results and discussion:",
        "Evaluation Metrics",
        "RESULTS",
        "2. Related Work",
        "3.1 Data collection and cleaning",
        "IV. Experiments",
        "## Method",
    ],
)
def test_real_headings_are_recognised(line):
    assert is_heading(line)


@pytest.mark.parametrize(
    "line",
    [
        "We compared three open-source backbones before",  # a wrapped sentence from a real report
        "Finally the results were compared with",
        "The baseline model and the",
        "2020 We trained the model on all images",
        "Our dataset has three classes",
        "accuracy on the test set",
        "This shows that the model",
    ],
)
def test_wrapped_sentence_lines_are_not_headings(line):
    assert not is_heading(line)


def test_a_wrapped_line_does_not_relabel_the_section():
    text = (
        "[page 2]\n3. Method\nOur pipeline has two stages and we tuned each stage separately.\n"
        "We compared three open-source backbones before\nchoosing the smallest one for deployment.\n"
    )
    assert {section for _, _, section in document_words(text)} == {"3. Method"}


def three_tokens_per_word(text: str) -> int:
    return 2 + 3 * len(text.split())  # [CLS] + [SEP] + a dense, number-heavy text


def test_chunks_are_shrunk_to_fit_the_token_limit_and_cover_every_word():
    words = [f"w{i}" for i in range(1000)]
    chunks = chunk_text(" ".join(words), 300, 50, count_tokens=three_tokens_per_word, max_tokens=512)
    assert all(three_tokens_per_word(c.text) <= 512 for c in chunks)
    covered = {w for c in chunks for w in c.text.split()}
    assert covered == set(words)
    assert all(
        b.start_word < a.start_word + len(a.text.split()) for a, b in zip(chunks, chunks[1:], strict=False)
    )


def test_index_uses_the_encoders_tokenizer(session, project, monkeypatch):
    from app.ml import evidence
    from app.ml.encoder import HashEncoder
    from app.models import Submission

    class Tokenizing(HashEncoder):
        def count_tokens(self, text: str) -> int:
            return three_tokens_per_word(text)

    sub = Submission(project_id=project.id, kind="text", title="r", text=" ".join(["word"] * 900))
    session.add(sub)
    session.commit()
    index = evidence.index_submission(session, sub, Tokenizing())
    assert all(three_tokens_per_word(c.text) <= 512 for c in index.chunks)


def test_the_real_tokenizer_counts_beyond_the_window(real_encoder):
    assert real_encoder.count_tokens("hello world " * 400) > 512
    assert real_encoder.count_tokens("hello") == 3  # [CLS] hello [SEP]
