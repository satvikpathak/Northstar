"""Fetch the raw within-field novelty calibration pool from OpenAlex (run once by hand, then label).

For every reranker gold idea there is one query for prior work that does the same thing as the idea
("near" query) and queries for work in the same field on a different task ("different" queries). Every result
is then labelled by hand from its title and abstract: near_duplicate (same task and input as the idea),
same_field_different (same field or data, different task) or drop (off-topic or unclear). The labelled pool
is evals/gold/novelty.json.

Usage: python evals/fetch_novelty.py > /tmp/raw_novelty.json
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "projectpilot-eval/0.1"}
PER_QUERY = 6

QUERIES = {
    "sentiment-reviews": {
        "near": ["sentiment classification product reviews BERT fine-tuning"],
        "different": ["aspect term extraction product reviews", "fake review detection"],
    },
    "plant-disease": {
        "near": ["plant leaf disease classification convolutional neural network images"],
        "different": ["plant species identification leaf images", "weed detection crop images deep learning"],
    },
    "speech-emotion": {
        "near": ["speech emotion recognition spectrogram convolutional neural network"],
        "different": ["speaker identification deep learning", "music genre classification spectrogram"],
    },
    "fake-news": {
        "near": ["fake news detection text classification deep learning"],
        "different": ["news recommendation deep learning", "news article summarization"],
    },
    "chest-xray": {
        "near": ["pneumonia detection chest x-ray transfer learning convolutional neural network"],
        "different": [
            "radiology report generation chest x-ray",
            "brain tumor MRI classification deep learning",
        ],
    },
    "sign-language": {
        "near": ["american sign language alphabet recognition convolutional neural network"],
        "different": ["continuous sign language translation video", "3D hand pose estimation RGB images"],
    },
    "paper-summarization": {
        "near": ["abstractive summarization scientific papers transformer"],
        "different": [
            "citation recommendation scientific papers",
            "keyphrase extraction scientific articles",
        ],
    },
    "toxic-comments": {
        "near": ["toxic comment classification multi-label deep learning"],
        "different": [
            "sarcasm detection social media deep learning",
            "online community user engagement prediction",
        ],
    },
}


def openalex(query: str, limit: int = PER_QUERY) -> list[dict]:
    params = urllib.parse.urlencode({"search": query, "per-page": limit, "filter": "has_abstract:true"})
    req = urllib.request.Request(f"https://api.openalex.org/works?{params}", headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        results = json.load(resp)["results"]
    out = []
    for w in results:
        inv = w.get("abstract_inverted_index") or {}
        abstract = " ".join(word for _, word in sorted((p, word) for word, ps in inv.items() for p in ps))
        out.append(
            {
                "ref": w["id"],
                "title": w.get("display_name") or "",
                "url": w.get("doi") or w["id"],
                "year": w.get("publication_year"),
                "text": abstract[:800],  # the paper search tool keeps 800 characters
            }
        )
    return out


def main() -> None:
    pool = []
    for idea, queries in QUERIES.items():
        seen: set[str] = set()
        papers = []
        for kind in ("near", "different"):
            for q in queries[kind]:
                for p in openalex(q):
                    if p["ref"] not in seen:
                        seen.add(p["ref"])
                        papers.append({**p, "query": q, "query_kind": kind})
                time.sleep(0.5)
        pool.append({"id": idea, "papers": papers})
        print(idea, len(papers), file=sys.stderr)
    json.dump(pool, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
