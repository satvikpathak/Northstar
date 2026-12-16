"""Fetch hard-negative dataset candidates for the reranker gold set (run once by hand, then label).

The original pools came from searches for each idea's own keywords, so almost every candidate was at least
partly relevant and even random order looked good. These searches share a keyword with the idea but target
a different task (e.g. "toxicity" molecules for toxic comments, text-only "emotion" for speech emotion). The
results are real Hugging Face Hub search results; each one is checked by hand and only those that are truly a
different task are added to evals/gold/reranker.json as not_relevant.

Usage: python evals/fetch_hard_negatives.py > /tmp/raw_negatives.json
"""

from __future__ import annotations

import json
import sys
import time

from fetch_candidates import hf

QUERIES = {
    "sentiment-reviews": ["review summarization", "reviews question answering"],
    "plant-disease": ["plant species", "leaf segmentation"],
    "speech-emotion": ["emotion text classification", "speech recognition"],
    "fake-news": ["news summarization", "news topic classification"],
    "chest-xray": ["chest x-ray report generation", "dental x-ray"],
    "sign-language": ["sign language translation", "hand pose"],
    "paper-summarization": ["scientific citation intent", "news summarization"],
    "toxic-comments": ["toxicity molecules", "code comments"],
}


def main() -> None:
    out = {}
    for idea, queries in QUERIES.items():
        out[idea] = []
        for q in queries:
            out[idea].extend(hf(q, limit=4))
            time.sleep(0.5)
        print(idea, len(out[idea]), file=sys.stderr)
    json.dump(out, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
