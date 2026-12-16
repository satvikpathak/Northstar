"""Okapi BM25 over a small in-memory corpus (Robertson & Zaragoza, 2009).

Uses the non-negative IDF variant log(1 + (N - n + 0.5) / (n + 0.5)) so a term that appears in most
documents of a small candidate set still scores >= 0.

Called by: app.ml.evidence and app.ml.rerank.
Calls: nothing in the app (pure Python).
"""

from __future__ import annotations

import math
from collections import Counter


class BM25:
    """Keyword relevance of each document in a small corpus to a query.

    For every query word found in a document: idf x tf x (k1 + 1) / (tf + k1 x length_norm), summed over the
    words. idf rewards rare words, tf (how often the word occurs) saturates through k1 so repeating a word
    helps less and less, and length_norm (b) stops long documents winning just by being long.
    """

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.docs = [Counter(doc) for doc in corpus]
        self.lengths = [len(doc) for doc in corpus]
        self.n = len(corpus)
        self.avgdl = (sum(self.lengths) / self.n) if self.n else 0.0
        df: Counter[str] = Counter()
        for doc in self.docs:
            df.update(doc.keys())
        self.idf = {t: math.log(1 + (self.n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, query: list[str], index: int) -> float:
        """BM25 score of document ``index`` for the query words (0 when none of them occur)."""
        doc = self.docs[index]
        length = self.lengths[index]
        total = 0.0
        for term in set(query):
            tf = doc.get(term, 0)
            if not tf:
                continue
            norm = 1 - self.b + self.b * (length / self.avgdl if self.avgdl else 0)
            total += self.idf[term] * tf * (self.k1 + 1) / (tf + self.k1 * norm)
        return total

    def scores(self, query: list[str]) -> list[float]:
        """BM25 score of every document, in corpus order."""
        return [self.score(query, i) for i in range(self.n)]


def normalise(scores: list[float]) -> list[float]:
    """Divide by the maximum so the best match in the set is 1.0 (all zeros stay zero)."""
    top = max(scores, default=0.0)
    return [s / top if top > 0 else 0.0 for s in scores]
