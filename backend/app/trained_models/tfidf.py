"""TF-IDF word features for the wide part of a wide & deep model, computed exactly like scikit-learn's
TfidfVectorizer did in training (training/tfidf_features.py), without needing scikit-learn here.

Steps for one text, with the settings saved next to the weights (settings.json):
  1. lowercase, then remove accents (NFKD normalisation, drop combining marks)
  2. words = every run of 2+ letters/digits (regex \\b\\w\\w+\\b)
  3. terms = the words plus every pair of neighbouring words ("neural network")
  4. keep terms in the training vocabulary; value = (1 + log(count)) x IDF of the term
  5. scale the vector to length 1
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np


def strip_accents(text: str) -> str:
    """As sklearn's strip_accents_unicode: ASCII text is returned as is."""
    if text.isascii():
        return text
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c))


class TfidfWords:
    def __init__(self, folder: Path):
        folder = Path(folder)
        self.settings = json.loads((folder / "settings.json").read_text())
        expected = {
            "lowercase": True,
            "strip_accents": "unicode",
            "ngram_range": [1, 2],
            "sublinear_tf": True,
        }
        for key, value in expected.items():
            if self.settings.get(key) != value:
                raise ValueError(f"{folder}: unsupported TF-IDF setting {key}={self.settings.get(key)!r}")
        terms = json.loads((folder / "vocabulary.json").read_text())
        self.index = {term: i for i, term in enumerate(terms)}  # term -> column of the wide weights
        self.idf = np.load(folder / "idf.npy").astype(np.float32)
        self.token = re.compile(self.settings["token_pattern"])
        if len(self.idf) != len(self.index):
            raise ValueError(f"{folder}: {len(self.idf)} IDF weights for {len(self.index)} terms")

    def terms(self, text: str) -> list[str]:
        words = self.token.findall(strip_accents(text.lower()))
        return words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]

    def vector(self, text: str) -> tuple[np.ndarray, np.ndarray]:
        """(vocabulary ids, TF-IDF values) of the terms of one text; both empty if no term is known."""
        counts = Counter(t for t in self.terms(text) if t in self.index)
        ids = np.array([self.index[t] for t in counts], dtype=np.int64)
        values = (np.log(np.array(list(counts.values()), dtype=np.float32)) + 1.0) * self.idf[ids]
        norm = float(np.sqrt((values**2).sum()))
        return ids, (values / norm if norm > 0 else values).astype(np.float32)
