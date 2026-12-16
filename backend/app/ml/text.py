"""Tokenisation shared by BM25, keyword coverage and explanations (no external NLP dependency)."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+")

STOPWORDS = frozenset(
    """a about above after again against all also am an and any are as at be because been before being
    below between both but by can could did do does doing down during each either etc few for from further
    had has have having he her here hers him his how i if in into is it its itself just less may me more
    most must my no nor not now of off on once one only or other our ours out over own per same she should
    so some such than that the their theirs them then there these they this those through to too two under
    until up upon us use used using very via was we were what when where which while who whom why will with
    within without would yet you your""".split()
)


def stem(token: str) -> str:
    """A deliberately light suffix stripper: plural and common verb endings only."""
    for suffix, repl in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("s", "")):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            if suffix == "s" and token.endswith(("ss", "us", "is")):
                return token
            return token[: len(token) - len(suffix)] + repl
    return token


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with stopwords removed and a light stem."""
    return [stem(t) for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]
