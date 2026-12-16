import pytest

from app.ml.encoder import FastEmbedEncoder, HashEncoder, set_encoder
from app.ml.settings import get_ml_settings


class CountingEncoder(HashEncoder):
    """The hash encoder, counting how many texts it was asked to encode."""

    def __init__(self):
        super().__init__()
        self.calls: list[int] = []

    def encode(self, texts):
        self.calls.append(len(texts))
        return super().encode(texts)


@pytest.fixture
def counting_encoder():
    encoder = CountingEncoder()
    set_encoder(encoder)
    yield encoder
    set_encoder(None)


@pytest.fixture(scope="session")
def real_encoder():
    """BAAI/bge-small-en-v1.5 baked into the Docker image; skipped where the model is not available."""
    settings = get_ml_settings()
    encoder = FastEmbedEncoder(settings.embed_model, settings.embed_cache_dir)
    try:
        encoder.encode(["warm up"])
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"embedding model not available: {exc}")
    return encoder
