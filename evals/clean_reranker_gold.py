"""One-off maintenance of evals/gold/reranker.json (kept for the record; rerunning it is idempotent).

1. Titles: some Hub cards have a junk ``pretty_name`` (e.g. "r", "c") and many datasets have none, so the
   title was the raw repo id. A dataset's title becomes its card's pretty_name when that is a real name,
   otherwise the repo name made readable ("owner/fake-news-80k" -> "fake news 80k"); ``title_source`` says
   which.
2. Empty descriptions: when the Hub API returned no description, the first prose paragraphs of the dataset's
   README (front matter, headings, tables, images and link-only lines removed) are used, up to 700
   characters, as the Dataset Scout would see them with get_hf_dataset_card. ``text_source`` says which.
3. Hard negatives: real Hub results of keyword-sharing searches for a different task
   (evals/fetch_hard_negatives.py), checked by hand, are added as not_relevant with a reason.

Usage: python evals/clean_reranker_gold.py RAW_NEGATIVES.json [MORE_RAW.json ...]
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

GOLD = Path(__file__).parent / "gold" / "reranker.json"
UA = {"User-Agent": "projectpilot-eval/0.1"}

# idea -> {repo id: reason it is a different task}; every one was read on the Hub before being added.
NEGATIVES = {
    "sentiment-reviews": {
        "sentence-transformers/amazon-qa": "Amazon product question-answer pairs for retrieval; no sentiment labels.",
        "embedding-data/Amazon-QA": "Amazon question-answer pairs for sentence similarity; no sentiment labels.",
        "amazon/AmazonQAC": "Amazon search query autocomplete; not reviews and not sentiment.",
    },
    "plant-disease": {
        "InstaDeepAI/plant-multi-species-genomes": "Plant genome sequences; no images and no diseases.",
        "zhangtaolab/plant-multi-species-promoter-strength": "Plant promoter-strength regression on DNA.",
        "avaishnav/Indian-plant-leaves-species": "Leaf photos labelled by species, not by disease.",
        "Karonwala/Tobacco-Leaf-Vein-Segmentation": "Leaf vein segmentation masks; no disease labels.",
    },
    "speech-emotion": {
        "GudepuRakshithaReddy/emotion-text-classification": "Emotion labels on text, no audio.",
        "techiaith/evals-speech-recognition-cy-en-2611": "Welsh speech recognition transcripts; no emotion labels.",
        "eyob7/oromo-music-speech-recognition-corpus": "Speech-to-text for Afaan Oromoo music; no emotions.",
        "Svngoku/speech-recognition-congolese-languages": "Speech recognition for Congolese languages; no emotions.",
    },
    "fake-news": {
        "alexandrainst/nordjylland-news-summarization": "Danish news summarization; no veracity labels.",
        "daekeun-ml/naver-news-summarization-ko": "Korean news summarization; no veracity labels.",
        "Thisisruiii/ag-news-topic-classification-processed": "News topic classification (AG News); no veracity.",
        "hugmanskj/korean-news-topic-classification": "Synthetic Korean news topic classification; no veracity.",
    },
    "chest-xray": {
        "Perle-ai/multimodal-ct-radiology-reports": "Abdominal and chest CT with reports; not X-ray pneumonia labels.",
        "InfoBayAI/MRI-Radiology-Reports-Without-Findings-Dataset": "MRI report catalogue; not chest X-rays.",
        "reza362/dental-xray-caries": "Dental X-rays for caries; not chest.",
        "sidiki07/dental-xray-segmentation": "Dental X-ray segmentation; not chest.",
    },
    "sign-language": {
        "sltAI/crowdsourced-text-to-sign-language-rule-based-translation-corpus": (
            "Text-to-sign gloss translation; no images."
        ),
        "Selimx2001x/Arabic-Text-to-Sign-Language-Translation": "Arabic text-to-sign translation; no hand images.",
        "Menlo/robot-hand-poses-train": "Robot hand joint poses for control; not sign language.",
        "talosdataworks/electrician-wire-nuts-tactile-glove-hand-pose-sample": (
            "Egocentric video and glove data of electrical work."
        ),
    },
    "paper-summarization": {
        "allenai/asta-summary-citation-counts": "Counts of which papers an agent cites; no summaries.",
        "Tasfiya025/Scientific_Abstract_Claim_Verification": "Claim verification against abstracts; no summaries.",
        "ola13/wikipedia_citations": "Citations extracted from Wikipedia; no summaries.",
        "gt-csse/false-citation-bench": "Checking case-law citations in legal documents.",
    },
    "toxic-comments": {
        "scikit-fingerprints/MoleculeNet_Tox21": "Chemical toxicity of molecules (Tox21); not text.",
        "zpn/tox21_srp53": "Molecule toxicity assay (Tox21 SR-p53); not text.",
        "Jkatzy/code-comments-small": "Comments extracted from source code; no toxicity labels.",
        "SalutefaceAAC/synthetic-code-review-comments": "Synthetic code review comments; no toxicity labels.",
    },
}


def readable(repo_id: str) -> str:
    name = repo_id.split("/", 1)[-1]
    return re.sub(r"\s+", " ", re.sub(r"[-_]+", " ", name)).strip()


def is_real_name(title: str, repo_id: str) -> bool:
    return (
        bool(title) and title != repo_id and len(title.strip()) >= 4 and not re.fullmatch(r"\W*\w?\W*", title)
    )


def readme_prose(repo_id: str, limit: int = 700) -> str:
    req = urllib.request.Request(f"https://huggingface.co/datasets/{repo_id}/raw/main/README.md", headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            text = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError):
        return ""
    text = re.sub(
        r"\A\s*---\s*\n.*?\n---[ \t]*(\r?\n|\Z)", "", text.replace("\r\n", "\n"), flags=re.S
    )  # front matter
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if (
            not s
            or s.startswith(("#", "|", "!", "<", "```", "- [", "[!"))
            or re.fullmatch(r"\[.*\]\(.*\)", s)
        ):
            continue
        if "More Information Needed" in s:
            continue
        keep.append(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s))
    return re.sub(r"\s+", " ", " ".join(keep)).strip()[:limit]


def clean(candidate: dict) -> dict:
    if candidate["kind"] != "dataset":
        return candidate
    ref = candidate["ref"]
    if not candidate.get("title_source"):
        if is_real_name(candidate["title"], ref):
            candidate["title_source"] = "card pretty_name"
        else:
            candidate["title"] = readable(ref)
            candidate["title_source"] = "repo name"
    if not candidate.get("text") and not candidate.get("text_source"):
        candidate["text"] = readme_prose(ref)
        candidate["text_source"] = "README prose" if candidate["text"] else "none (no card text)"
        time.sleep(0.3)
    elif not candidate.get("text_source"):
        candidate["text_source"] = "Hub API description"
    return candidate


def main(raw_paths: list[str]) -> None:
    gold = json.loads(GOLD.read_text(encoding="utf-8"))
    raw: dict[str, dict[str, dict]] = {}
    for path in raw_paths:
        for idea, cands in json.loads(Path(path).read_text(encoding="utf-8")).items():
            for c in cands:
                raw.setdefault(idea, {})[c["ref"]] = c
    for idea in gold["ideas"]:
        present = {c["ref"] for c in idea["candidates"]}
        for ref, reason in NEGATIVES[idea["id"]].items():
            if ref in present:
                continue
            c = {k: v for k, v in raw[idea["id"]][ref].items() if k != "tasks"}
            idea["candidates"].append({**c, "label": "not_relevant", "reason": reason, "hard_negative": True})
        idea["candidates"] = [clean(c) for c in idea["candidates"]]
    gold["description"] = (
        "Reranker gold set. Each idea's candidates are the real results of 2 Hugging Face Hub dataset searches "
        "and 1 OpenAlex search (evals/fetch_candidates.py, fetched 2026-12-16), labelled by hand by the project "
        "team: relevant (gain 2), partly (gain 1), not_relevant (gain 0); plus 3-4 hard negatives per idea: "
        "real Hub results of keyword-sharing searches for a different task (evals/fetch_hard_negatives.py), "
        "checked and labelled not_relevant during the review fix round (hard_negative: true). Dataset titles "
        "and empty descriptions were cleaned from the card metadata (evals/clean_reranker_gold.py; "
        "title_source / text_source). Single annotator; see docs/DEPENDENCIES.md for licences of the sources."
    )
    GOLD.write_text(json.dumps(gold, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
