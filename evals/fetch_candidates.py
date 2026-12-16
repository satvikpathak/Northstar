"""Fetch the raw candidate pool for the reranker gold set from public APIs (Hugging Face Hub, OpenAlex).

Run once by hand; the output is reviewed and labelled by a person and saved as evals/gold/reranker.json.
Usage: python evals/fetch_candidates.py > /tmp/raw_candidates.json
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request

UA = {"User-Agent": "projectpilot-eval/0.1"}

IDEAS = [
    {
        "id": "sentiment-reviews",
        "idea": "Classify the sentiment of English product and movie reviews as positive or negative "
        "with a fine-tuned transformer, and compare it with a bag-of-words baseline.",
        "hf": ["sentiment reviews", "product reviews"],
        "papers": "sentiment classification product reviews deep learning",
    },
    {
        "id": "plant-disease",
        "idea": "Detect plant leaf diseases from smartphone photos with a convolutional neural network so "
        "farmers can identify crop diseases early.",
        "hf": ["plant disease", "leaf disease"],
        "papers": "plant leaf disease detection convolutional neural network",
    },
    {
        "id": "speech-emotion",
        "idea": "Recognise emotions such as anger, happiness and sadness from short speech recordings using "
        "spectrogram features and a deep neural network.",
        "hf": ["speech emotion", "emotion audio"],
        "papers": "speech emotion recognition deep learning",
    },
    {
        "id": "fake-news",
        "idea": "Detect fake news articles and misleading headlines with a text classifier trained on "
        "labelled news data.",
        "hf": ["fake news", "fact checking"],
        "papers": "fake news detection deep learning",
    },
    {
        "id": "chest-xray",
        "idea": "Classify chest X-ray images as normal or pneumonia with transfer learning from an "
        "ImageNet-pretrained CNN, with attention to class imbalance.",
        "hf": ["chest xray", "pneumonia"],
        "papers": "pneumonia detection chest x-ray deep learning",
    },
    {
        "id": "sign-language",
        "idea": "Recognise American Sign Language alphabet hand signs from webcam images in real time with "
        "a lightweight neural network.",
        "hf": ["sign language", "asl alphabet"],
        "papers": "american sign language recognition deep learning",
    },
    {
        "id": "paper-summarization",
        "idea": "Generate abstractive summaries of long scientific papers with a pretrained "
        "sequence-to-sequence transformer and evaluate them with ROUGE.",
        "hf": ["scientific papers summarization", "arxiv summarization"],
        "papers": "abstractive summarization scientific papers",
    },
    {
        "id": "toxic-comments",
        "idea": "Detect toxic, abusive and hateful comments in online discussions with a multi-label text "
        "classifier to support content moderation.",
        "hf": ["toxic comments", "hate speech"],
        "papers": "toxic comment classification hate speech detection",
    },
]


def get(url: str) -> object:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def tag_values(tags: list[str], prefix: str) -> list[str]:
    return [t.split(":", 1)[1] for t in tags if t.startswith(prefix + ":")]


def hf(query: str, limit: int = 6) -> list[dict]:
    params = urllib.parse.urlencode(
        {"search": query, "limit": limit, "full": "true", "sort": "downloads", "direction": "-1"}
    )
    out = []
    for raw in get(f"https://huggingface.co/api/datasets?{params}"):
        tags = [t for t in raw.get("tags") or [] if isinstance(t, str)]
        card = raw.get("cardData") or {}
        desc = re.sub(r"\s+", " ", raw.get("description") or "").strip()
        out.append(
            {
                "kind": "dataset",
                "ref": raw["id"],
                "title": card.get("pretty_name") or raw["id"],
                "url": f"https://huggingface.co/datasets/{raw['id']}",
                "text": desc[:700],
                "license": ", ".join(tag_values(tags, "license")) or "unknown",
                "popularity": raw.get("downloads", 0),
                "year": int(str(raw.get("createdAt") or "0")[:4] or 0) or None,
                "link_ok": True,
                "tasks": tag_values(tags, "task_categories"),
                "query": query,
            }
        )
    return out


def openalex(query: str, limit: int = 5) -> list[dict]:
    params = urllib.parse.urlencode({"search": query, "per-page": limit})
    out = []
    for w in get(f"https://api.openalex.org/works?{params}")["results"]:
        inv = w.get("abstract_inverted_index") or {}
        words = sorted((p, word) for word, ps in inv.items() for p in ps)
        abstract = " ".join(word for _, word in words)
        out.append(
            {
                "kind": "paper",
                "ref": w["id"],
                "title": w.get("display_name") or "",
                "url": w.get("doi") or w["id"],
                "text": abstract[:700],
                "license": "n/a",
                "popularity": w.get("cited_by_count", 0),
                "year": w.get("publication_year"),
                "link_ok": True,
                "query": query,
            }
        )
    return out


def main() -> None:
    result = []
    for idea in IDEAS:
        seen: set[str] = set()
        cands = []
        for q in idea["hf"]:
            for c in hf(q):
                if c["ref"] not in seen:
                    seen.add(c["ref"])
                    cands.append(c)
            time.sleep(0.5)
        for c in openalex(idea["papers"]):
            if c["ref"] not in seen:
                seen.add(c["ref"])
                cands.append(c)
        time.sleep(0.5)
        result.append({**{k: idea[k] for k in ("id", "idea")}, "candidates": cands})
        print(idea["id"], len(cands), file=sys.stderr)
    json.dump(result, sys.stdout, indent=1)


if __name__ == "__main__":
    main()
