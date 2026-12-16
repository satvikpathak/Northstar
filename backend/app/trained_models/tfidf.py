"""TF-IDF word features for the wide part of a wide & deep model, computed exactly like scikit-learn's
TfidfVectorizer did in training (training/tfidf_features.py), without needing scikit-learn here.

Steps for one text, with the settings saved next to the weights (settings.json):
  1. lowercase, then remove accents (NFKD normalisation, drop combining marks)
  2. words = every run of 2+ letters/digits (regex \\b\\w\\w+\\b)
  3. terms = the words plus every pair of neighbouring words ("neural network")
  4. keep terms in the training vocabulary; value = (1 + log(count)) x IDF of the term
  5. scale the vector to length 1

Vocabulary lookup without a Python dict: a dict of 200,000 strings costs about 30 MB of RAM per model,
too much for the 512 MB server. Instead each term is hashed to a 64-bit number. vocabulary_hash.npy holds
the sorted hashes of the training vocabulary and vocabulary_ids.npy the column of each, so a lookup is a
binary search. Two different terms with the same 64-bit hash are vanishingly unlikely (export checks the
vocabulary has none; training/verify_export.py checks the served model on the whole test split).
"""

from __future__ import annotations

import hashlib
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


def term_hash(term: str) -> int:
    """64-bit hash of a term (first 8 bytes of BLAKE2b, little-endian); same as training/export_summary.py."""
    return int.from_bytes(hashlib.blake2b(term.encode("utf-8"), digest_size=8).digest(), "little")


def save_hashed_vocabulary(terms: list[str], folder: Path) -> None:
    """Write vocabulary_hash.npy / vocabulary_ids.npy for a vocabulary (term i = column i)."""
    hashes = np.array([term_hash(t) for t in terms], dtype=np.uint64)
    order = np.argsort(hashes)
    if len(np.unique(hashes)) != len(hashes):
        raise ValueError("two vocabulary terms share a hash")
    np.save(Path(folder) / "vocabulary_hash.npy", hashes[order])
    np.save(Path(folder) / "vocabulary_ids.npy", order.astype(np.int32))


class TfidfWords:
    def __init__(self, folder: Path):
        """Load settings.json, idf.npy and the hashed vocabulary; refuse settings not implemented here."""
        folder = Path(folder)
        self.settings = json.loads((folder / "settings.json").read_text())
        expected = {
            "lowercase": True,
            "strip_accents": "unicode",
            "ngram_range": [1, 2],
            "sublinear_tf": True,
            "norm": "l2",
            "smooth_idf": True,
        }
        for key, value in expected.items():
            if self.settings.get(key) != value:
                raise ValueError(f"{folder}: unsupported TF-IDF setting {key}={self.settings.get(key)!r}")
        self.hashes = np.load(folder / "vocabulary_hash.npy")  # sorted term hashes
        self.columns = np.load(folder / "vocabulary_ids.npy").astype(np.int64)  # column of each hash
        self.idf = np.load(folder / "idf.npy").astype(np.float32)
        self.token = re.compile(self.settings["token_pattern"])
        if not len(self.idf) == len(self.hashes) == len(self.columns):
            raise ValueError(f"{folder}: {len(self.idf)} IDF weights for {len(self.hashes)} terms")
        if len(self.hashes) > 1 and not (self.hashes[1:] > self.hashes[:-1]).all():
            raise ValueError(f"{folder}: vocabulary_hash.npy is not sorted and unique")

    def terms(self, text: str) -> list[str]:
        words = self.token.findall(strip_accents(text.lower()))
        return words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]

    def vector(self, text: str) -> tuple[np.ndarray, np.ndarray]:
        """(vocabulary ids, TF-IDF values) of the terms of one text; both empty if no term is known."""
        counts = Counter(self.terms(text))
        if not counts or not len(self.hashes):
            return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.float32)
        hashes = np.fromiter((term_hash(t) for t in counts), dtype=np.uint64, count=len(counts))
        pos = np.minimum(np.searchsorted(self.hashes, hashes), len(self.hashes) - 1)
        known = self.hashes[pos] == hashes  # binary search found the exact hash: term is in the vocabulary
        ids = self.columns[pos[known]]
        tf = np.array(list(counts.values()), dtype=np.float32)[known]
        values = (np.log(tf) + 1.0) * self.idf[ids]
        norm = float(np.sqrt((values**2).sum()))
        return ids, (values / norm if norm > 0 else values).astype(np.float32)
