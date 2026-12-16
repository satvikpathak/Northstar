"""The API must never download the embedding model at run time unless a developer turns that on."""

import sys
import types

import pytest

from app.config import get_settings
from app.ml.encoder import FastEmbedEncoder


class FakeTextEmbedding:
    calls: list[dict] = []

    def __init__(self, name, local_files_only=False, **kwargs):
        FakeTextEmbedding.calls.append({"local_files_only": local_files_only})
        if local_files_only:
            raise ValueError("Could not find model files in /opt/models")
        self.embedding_size = 384


@pytest.fixture
def fake_fastembed(monkeypatch):
    FakeTextEmbedding.calls = []
    monkeypatch.setitem(sys.modules, "fastembed", types.SimpleNamespace(TextEmbedding=FakeTextEmbedding))
    return FakeTextEmbedding


def test_missing_model_fails_with_the_original_error_by_default(fake_fastembed):
    with pytest.raises(RuntimeError, match="not available locally") as info:
        FastEmbedEncoder("BAAI/bge-small-en-v1.5", "/opt/models")._load()
    assert "Could not find model files in /opt/models" in str(info.value)
    assert isinstance(info.value.__cause__, ValueError)
    assert fake_fastembed.calls == [{"local_files_only": True}]  # no download attempt


def test_download_only_when_explicitly_allowed(fake_fastembed, monkeypatch):
    monkeypatch.setattr(get_settings(), "ml_allow_model_download", True, raising=False)
    FastEmbedEncoder("BAAI/bge-small-en-v1.5")._load()
    assert fake_fastembed.calls == [{"local_files_only": True}, {"local_files_only": False}]
