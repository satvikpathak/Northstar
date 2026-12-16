"""Offline evaluation of ProjectPilot's ML layer on the in-repo gold sets.

Run inside the API image (the embedding model is baked in):

    docker run --rm -v "$PWD":/repo -w /repo -e PYTHONPATH=/repo/backend projectpilot-api:dev \
        python evals/run_evals.py

Writes evals/results/*.json, evals/results/summary.md and backend/app/ml/eval_results/latest.json (served by
GET /api/evals/latest). Every number comes from running the code on the gold data; nothing is typed in.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import math
import os
import random
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
# The optional LLM reviewer run uses a throwaway in-memory database, never the app database.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("SCHEDULER_ENABLED", "false")
os.environ.setdefault("SEED_DEMO", "false")

from app.ml.bm25 import BM25, normalise  # noqa: E402
from app.ml.chunking import chunk_text, document_words  # noqa: E402
from app.ml.encoder import FastEmbedEncoder, HashEncoder  # noqa: E402
from app.ml.evidence import build_index, search  # noqa: E402
from app.ml.novelty import novelty_from_sims  # noqa: E402
from app.ml.prior import SIGNALS, features, item_query, label_for, signal_of  # noqa: E402
from app.ml.rerank import Candidate, candidate_prior, popularity, rank  # noqa: E402
from app.ml.settings import MLSettings, get_ml_settings  # noqa: E402
from app.ml.text import tokenize  # noqa: E402

GOLD = ROOT / "evals" / "gold"
RESULTS = ROOT / "evals" / "results"
LATEST = ROOT / "backend" / "app" / "ml" / "eval_results" / "latest.json"
GAIN = {"relevant": 2, "partly": 1, "not_relevant": 0}
THIS_YEAR = 2026  # the gold set was fetched in December 2026; fixed so reruns are reproducible
SEED = 7
# The a-priori reranker weights used before any calibration (commit 8a34c2d), evaluated for comparison.
APRIORI_WEIGHTS = (0.60, 0.25, 0.15)


def load(name: str) -> dict:
    return json.loads((GOLD / name).read_text(encoding="utf-8"))


def r4(x: float | None) -> float | None:
    return None if x is None else round(float(x), 4)


# ------------------------------------------------------------------ ranking metrics


def dcg(gains: list[int]) -> float:
    return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at(order: list[int], gains: list[int], k: int) -> float:
    ideal = dcg(sorted(gains, reverse=True)[:k])
    return dcg([gains[i] for i in order[:k]]) / ideal if ideal else 0.0


def recall_at(order: list[int], gains: list[int], k: int) -> float:
    relevant = {i for i, g in enumerate(gains) if g == 2}
    return len(relevant & set(order[:k])) / len(relevant) if relevant else 0.0


def precision_at(order: list[int], gains: list[int], k: int) -> float:
    return sum(1 for i in order[:k] if gains[i] == 2) / k


def order_by(scores: list[float]) -> list[int]:
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))


def candidate_text(c: dict) -> str:
    # Close to the app's text: a paper is "title. abstract" as in the app (app.ml.service.paper_text). A
    # dataset is "title. description"; the app also puts the modality the agent recorded between the two,
    # which the gold candidates do not carry.
    return ". ".join(x for x in (c["title"], c.get("text") or "") if x)


def to_candidate(i: int, c: dict) -> Candidate:
    return Candidate(
        id=i,
        kind=c["kind"],
        text=candidate_text(c),
        link_ok=c.get("link_ok"),
        licence=None if c["kind"] == "paper" else c.get("license"),
        popularity=c.get("popularity"),
        year=c.get("year") if c["kind"] == "paper" else None,
    )


def eval_reranker(bge, hashenc, settings: MLSettings) -> dict:
    gold = load("reranker.json")
    methods = [
        "random",
        "popularity_only",
        "metadata_prior_only",
        "bm25_only",
        "hash_embeddings_only",
        "bge_embeddings_only",
        "hybrid_hash_encoder",
        "hybrid_bge",
    ]
    per_idea = []
    totals = {m: {"ndcg@5": [], "recall@5": [], "precision@5": []} for m in methods}
    sweep_scores: dict[tuple[float, float, float], list[float]] = {}
    default_w = (settings.w_semantic, settings.w_lexical, settings.w_prior)
    grid = [(a / 10, b / 10, abs(round(1 - a / 10 - b / 10, 1))) for a in range(11) for b in range(11 - a)]
    if default_w not in grid:
        grid.append(default_w)
    apriori_scores: list[float] = []
    rng = random.Random(SEED)
    for idea in gold["ideas"]:
        cands = [to_candidate(i, c) for i, c in enumerate(idea["candidates"])]
        gains = [GAIN[c["label"]] for c in idea["candidates"]]
        texts = [c.text for c in cands]
        q = idea["idea"]
        qb, cb = bge.encode([q])[0], bge.encode(texts)
        qh, ch = hashenc.encode([q])[0], hashenc.encode(texts)
        lexical = normalise(BM25([tokenize(t) for t in texts]).scores(tokenize(q)))
        pop = [popularity(c.popularity, c.kind) or 0.0 for c in cands]
        prior = [candidate_prior(c, THIS_YEAR)[0] for c in cands]
        orders = {
            "popularity_only": order_by(pop),
            "metadata_prior_only": order_by(prior),
            "bm25_only": order_by(lexical),
            "hash_embeddings_only": order_by((ch @ qh).tolist()),
            "bge_embeddings_only": order_by((cb @ qb).tolist()),
            "hybrid_hash_encoder": order_by(
                [r["score"] for r in rank(q, cands, qh, ch, THIS_YEAR, settings)]
            ),
            "hybrid_bge": order_by([r["score"] for r in rank(q, cands, qb, cb, THIS_YEAR, settings)]),
        }
        row = {
            "idea": idea["id"],
            "candidates": len(cands),
            "relevant": gains.count(2),
            "partly": gains.count(1),
        }
        # random: mean over 200 shuffles
        rand = {"ndcg@5": [], "recall@5": [], "precision@5": []}
        for _ in range(200):
            o = list(range(len(cands)))
            rng.shuffle(o)
            rand["ndcg@5"].append(ndcg_at(o, gains, 5))
            rand["recall@5"].append(recall_at(o, gains, 5))
            rand["precision@5"].append(precision_at(o, gains, 5))
        for metric, vals in rand.items():
            totals["random"][metric].append(statistics.mean(vals))
        row["random_ndcg@5"] = r4(statistics.mean(rand["ndcg@5"]))
        for name, order in orders.items():
            totals[name]["ndcg@5"].append(ndcg_at(order, gains, 5))
            totals[name]["recall@5"].append(recall_at(order, gains, 5))
            totals[name]["precision@5"].append(precision_at(order, gains, 5))
            row[f"{name}_ndcg@5"] = r4(ndcg_at(order, gains, 5))
        row["hybrid_bge_top5"] = [
            {"title": idea["candidates"][i]["title"][:80], "label": idea["candidates"][i]["label"]}
            for i in orders["hybrid_bge"][:5]
        ]
        per_idea.append(row)
        for w in grid:
            scores = [r["score"] for r in rank(q, cands, qb, cb, THIS_YEAR, settings, weights=w)]
            sweep_scores.setdefault(w, []).append(ndcg_at(order_by(scores), gains, 5))
        scores = [r["score"] for r in rank(q, cands, qb, cb, THIS_YEAR, settings, weights=APRIORI_WEIGHTS)]
        apriori_scores.append(ndcg_at(order_by(scores), gains, 5))
    summary = {
        m: {metric: r4(statistics.mean(v)) for metric, v in vals.items()} for m, vals in totals.items()
    }
    sweep = sorted(
        (
            {"weights": {"semantic": w[0], "bm25": w[1], "prior": w[2]}, "ndcg@5": r4(statistics.mean(v))}
            for w, v in sweep_scores.items()
        ),
        key=lambda x: -x["ndcg@5"],
    )
    labels = [c["label"] for i in gold["ideas"] for c in i["candidates"]]
    # Leave-one-idea-out: choose the weights on 7 ideas, score the held-out idea. An honest estimate of
    # what tuning the weights would buy.
    loio = []
    chosen = []
    for held in range(len(gold["ideas"])):
        best_w = max(
            grid, key=lambda w: (statistics.mean(v for i, v in enumerate(sweep_scores[w]) if i != held), w)
        )
        chosen.append({"held_out": gold["ideas"][held]["id"], "weights": best_w})
        loio.append(sweep_scores[best_w][held])
    return {
        "task": "Rank each idea's real candidate pool (HF Hub datasets + OpenAlex papers); gains relevant=2, "
        "partly=1, not_relevant=0. Recall@5 and Precision@5 count 'relevant' only.",
        "ideas": len(gold["ideas"]),
        "candidates": len(labels),
        "label_counts": {k: labels.count(k) for k in GAIN},
        "default_weights": {
            "semantic": settings.w_semantic,
            "bm25": settings.w_lexical,
            "prior": settings.w_prior,
        },
        "summary": summary,
        "per_idea": per_idea,
        "weight_selection_cv": {
            "ndcg@5": r4(statistics.mean(loio)),
            "note": f"Leave-one-idea-out: the weights are picked by the sweep on the other {len(loio) - 1} ideas "
            "and scored on the held-out idea. This is the honest estimate of the tuned hybrid on an unseen idea; "
            "the hybrid_bge row is in-sample because the default weights were chosen on this same gold set.",
            "chosen": [
                {
                    "held_out": c["held_out"],
                    "weights": dict(zip(("semantic", "bm25", "prior"), c["weights"], strict=True)),
                }
                for c in chosen
            ],
        },
        "apriori_weights": {
            "weights": dict(zip(("semantic", "bm25", "prior"), APRIORI_WEIGHTS, strict=True)),
            "ndcg@5": r4(statistics.mean(apriori_scores)),
            "note": "The weights used before calibration, scored on the same gold set for comparison.",
        },
        "weight_sweep": {
            "note": "In-sample sweep on the same gold set. The default weights in app/config.py were chosen from "
            "this sweep (calibration commit 6cf5253), so the default's score here is optimistic; see "
            "weight_selection_cv for the held-out estimate.",
            "default_rank": 1
            + next(
                i
                for i, x in enumerate(sweep)
                if x["weights"] == {"semantic": default_w[0], "bm25": default_w[1], "prior": default_w[2]}
            ),
            "grid_points": len(sweep),
            "top5": sweep[:5],
            "worst": sweep[-1],
        },
    }


# ------------------------------------------------------------------ novelty + similar projects


def auc(pos: list[float], neg: list[float]) -> float:
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg)) if pos and neg else float("nan")


def eval_novelty_cross_topic(bge, settings: MLSettings) -> dict:
    """Sanity check only: on-topic related work (the idea's own papers) vs other ideas' papers. Too easy to
    calibrate on (in production every retrieved paper is on the idea's topic); see eval_novelty."""
    gold = load("reranker.json")
    papers = {
        i["id"]: [
            candidate_text(c) for c in i["candidates"] if c["kind"] == "paper" and c["label"] == "relevant"
        ]
        for i in gold["ideas"]
    }
    vecs = {k: bge.encode(v) for k, v in papers.items()}
    on, off, rows = [], [], []
    for idea in gold["ideas"]:
        q = bge.encode([idea["idea"]])[0]
        own = sorted((vecs[idea["id"]] @ q).tolist(), reverse=True)
        others = sorted(np.concatenate([vecs[k] for k in vecs if k != idea["id"]]) @ q, reverse=True)[
            : len(own)
        ]
        on_res = novelty_from_sims(own, settings)
        off_res = novelty_from_sims([float(x) for x in others], settings)
        on.append(on_res["closeness"])
        off.append(off_res["closeness"])
        rows.append({"idea": idea["id"], "on_topic": on_res, "off_topic": off_res})
    correct = sum(r["on_topic"]["band"] == "Low" for r in rows) + sum(
        r["off_topic"]["band"] == "High" for r in rows
    )
    return {
        "task": "Closeness s = mean(max sim, top-3 mean sim) of each idea against (a) its own relevant papers "
        "(existing close work: expect Low novelty) and (b) the same number of papers from other ideas (no "
        "close work: expect High novelty).",
        "on_topic_closeness": {"min": r4(min(on)), "mean": r4(statistics.mean(on)), "max": r4(max(on))},
        "off_topic_closeness": {"min": r4(min(off)), "mean": r4(statistics.mean(off)), "max": r4(max(off))},
        "auc_on_vs_off": r4(auc(on, off)),
        "thresholds": {"low_at": settings.novelty_low_at, "high_below": settings.novelty_high_below},
        "band_accuracy": r4(correct / (2 * len(rows))),
        "band_accuracy_note": "Cross-topic sanity check with the configured thresholds; not the calibration.",
        "per_idea": rows,
    }


def best_cut(pos: list[float], neg: list[float]) -> float:
    """The threshold (midpoint between neighbouring values) with the best accuracy for pos >= t > neg."""
    values = sorted(set(pos + neg))
    cuts = [(a + b) / 2 for a, b in zip(values, values[1:], strict=False)] or values
    return max(cuts, key=lambda t: (sum(p >= t for p in pos) + sum(n < t for n in neg), -abs(t - 0.75)))


def eval_novelty(bge, settings: MLSettings) -> dict:
    """Within-field calibration: for each idea, real papers doing the same thing (near_duplicate) against real
    papers from the same field on a different task (same_field_different), evals/gold/novelty.json."""
    gold = load("novelty.json")
    rows, near, diff, paper_aucs = [], [], [], []
    for idea in gold["ideas"]:
        q = bge.encode([idea["idea"]])[0]
        res = {}
        sims_by = {}
        for label in ("near_duplicate", "same_field_different"):
            texts = [candidate_text(p) for p in idea["papers"] if p["label"] == label]
            sims_by[label] = sorted((bge.encode(texts) @ q).tolist(), reverse=True)
            res[label] = novelty_from_sims(sims_by[label], settings)
        paper_aucs.append(auc(sims_by["near_duplicate"], sims_by["same_field_different"]))
        near.append(res["near_duplicate"]["closeness"])
        diff.append(res["same_field_different"]["closeness"])
        rows.append(
            {
                "idea": idea["id"],
                "near_duplicate": {**res["near_duplicate"], "papers": len(sims_by["near_duplicate"])},
                "same_field_different": {
                    **res["same_field_different"],
                    "papers": len(sims_by["same_field_different"]),
                },
            }
        )
    # Leave-one-idea-out: the Low/High cut is fitted on the other ideas and applied to the held-out one.
    loo_correct, cuts = 0, []
    for held in range(len(rows)):
        t = best_cut(
            [v for i, v in enumerate(near) if i != held], [v for i, v in enumerate(diff) if i != held]
        )
        cuts.append(round(t, 4))
        loo_correct += (near[held] >= t) + (diff[held] < t)
    lo, hi = settings.novelty_low_at, settings.novelty_high_below
    configured = {
        "near_duplicate": {
            b: sum(r["near_duplicate"]["band"] == b for r in rows) for b in ("Low", "Medium", "High")
        },
        "same_field_different": {
            b: sum(r["same_field_different"]["band"] == b for r in rows) for b in ("Low", "Medium", "High")
        },
    }
    return {
        "task": "Closeness s = mean(max sim, top-3 mean sim) of each idea against (a) real papers that do the "
        "same thing (near_duplicate: expect Low novelty) and (b) real papers from the same field on a different "
        "task (same_field_different: expect higher novelty). Papers are OpenAlex title + abstract, as the app "
        "embeds them.",
        "ideas": len(rows),
        "papers": {
            "near_duplicate": sum(r["near_duplicate"]["papers"] for r in rows),
            "same_field_different": sum(r["same_field_different"]["papers"] for r in rows),
        },
        "near_duplicate_closeness": {
            "min": r4(min(near)),
            "mean": r4(statistics.mean(near)),
            "max": r4(max(near)),
        },
        "same_field_different_closeness": {
            "min": r4(min(diff)),
            "mean": r4(statistics.mean(diff)),
            "max": r4(max(diff)),
        },
        "auc_idea_level": r4(auc(near, diff)),
        "auc_paper_level_mean": r4(statistics.mean(paper_aucs)),
        "loo_cut_accuracy": r4(loo_correct / (2 * len(rows))),
        "loo_cuts": cuts,
        "cut_fitted_on_all": r4(best_cut(near, diff)),
        "thresholds": {"low_at": lo, "high_below": hi},
        "configured_bands": configured,
        "note": "auc_idea_level: how often a near-duplicate set is closer than a different-task set (8 x 8 pairs). "
        "loo_cut_accuracy: one Low/not-Low cut fitted on 7 ideas, applied to the 8th, both conditions counted. "
        "Single-annotator labels; 8 ideas, so one idea moves accuracy by 6 points.",
        "per_idea": rows,
    }


def eval_similar(bge, settings: MLSettings) -> dict:
    gold = load("similar_projects.json")["projects"]
    v = bge.encode([p["text"] for p in gold])
    sims = v @ v.T
    pos, neg, pairs = [], [], []
    for i, j in itertools.combinations(range(len(gold)), 2):
        dup = gold[i]["group"] == gold[j]["group"]
        s = float(sims[i, j])
        (pos if dup else neg).append(s)
        pairs.append({"a": gold[i]["id"], "b": gold[j]["id"], "duplicate": dup, "similarity": r4(s)})
    t = settings.similar_threshold
    tp = sum(s >= t for s in pos)
    fp = sum(s >= t for s in neg)
    return {
        "task": "All pairs of 16 hand-written project descriptions; 5 pairs describe the same project.",
        "pairs": len(pairs),
        "duplicates": len(pos),
        "threshold": t,
        "precision": r4(tp / (tp + fp)) if tp + fp else None,
        "recall": r4(tp / len(pos)),
        "auc": r4(auc(pos, neg)),
        "duplicate_similarity": {"min": r4(min(pos)), "max": r4(max(pos))},
        "non_duplicate_similarity": {"max": r4(max(neg)), "mean": r4(statistics.mean(neg))},
        "duplicate_pairs": [p for p in pairs if p["duplicate"]],
        "hardest_non_duplicates": sorted(
            (p for p in pairs if not p["duplicate"]), key=lambda p: -p["similarity"]
        )[:3],
        "note": "The threshold was set just above the most similar different-project pair measured here "
        "(in-sample); the two distributions overlap, so one duplicate falls below it.",
    }


# ------------------------------------------------------------------ evidence retrieval + pre-classifier


def norm_words(text: str) -> list[str]:
    return [w.strip(".,:;()\"'") for w in text.split()]


def gold_span(words: list[str], snippet: str) -> tuple[int, int]:
    target = norm_words(snippet)
    for i in range(len(words) - len(target) + 1):
        if words[i : i + len(target)] == target:
            return i, i + len(target)
    raise ValueError(f"gold evidence not found: {snippet[:50]}")


EVIDENCE_CHUNKS = {
    "60w": (60, 15),
    "100w": (100, 20),
    "150w": (150, 30),
    "200w": (200, 40),
    "300w": (300, 50),
}


def eval_evidence(bge, settings: MLSettings, checklist_items: dict[str, dict]) -> dict:
    gold = load("submissions.json")
    configs = dict(EVIDENCE_CHUNKS)
    out = {}
    for name, (size, overlap) in configs.items():
        res = {m: {"r@1": [], "r@3": []} for m in ("bm25", "embeddings", "hybrid")}
        chance = {"r@1": [], "r@3": []}
        n_chunks = []
        for sub in gold["submissions"]:
            words = norm_words(" ".join(w for w, _, _ in document_words(sub["text"])))
            chunks = chunk_text(sub["text"], size, overlap, bge.count_tokens, settings.chunk_max_tokens)
            n_chunks.append(len(chunks))
            index = build_index(chunks, bge.encode([c.text for c in chunks]))
            for item_id, g in sub["gold"].items():
                if not g["evidence"]:
                    continue
                start, end = gold_span(words, g["evidence"])
                need = (end - start) / 2

                def hit(ci: int, chunks=chunks, start=start, end=end, need=need) -> bool:
                    c0 = chunks[ci].start_word
                    c1 = c0 + len(chunks[ci].text.split())
                    return max(0, min(end, c1) - max(start, c0)) >= need

                relevant = sum(hit(ci) for ci in range(len(chunks)))
                chance["r@1"].append(min(1.0, relevant / len(chunks)))
                chance["r@3"].append(
                    min(
                        1.0,
                        1
                        - math.comb(len(chunks) - relevant, min(3, len(chunks)))
                        / math.comb(len(chunks), min(3, len(chunks))),
                    )
                )
                q = item_query(checklist_items[item_id])
                for method, w in (
                    ("bm25", 0.0),
                    ("embeddings", 1.0),
                    ("hybrid", settings.evidence_w_semantic),
                ):
                    hits = search(index, q, 3, bge, w_semantic=w, min_score=settings.evidence_min_score)
                    # no passage above ML_EVIDENCE_MIN_SCORE is a miss, not a crash
                    res[method]["r@1"].append(float(bool(hits) and hit(hits[0]["chunk"])))
                    res[method]["r@3"].append(float(any(hit(h["chunk"]) for h in hits)))
        out[name] = {
            "production": size == settings.chunk_words,
            "chunk_words": size,
            "overlap_words": overlap,
            "mean_chunks_per_submission": r4(statistics.mean(n_chunks)),
            "queries": len(res["bm25"]["r@1"]),
            "chance": {k: r4(statistics.mean(v)) for k, v in chance.items()},
            **{m: {k: r4(statistics.mean(v)) for k, v in vals.items()} for m, vals in res.items()},
        }
    return {
        "task": "For every met/partial gold item, query = the checklist item's title + description + evidence "
        "rule; a hit is a returned chunk covering at least half of the gold evidence sentence.",
        "note": "Synthetic gold: 6 short reports (213-396 words) written by the project team, 25 queries. At 300 "
        "words most reports are 1-2 chunks, so retrieval is near-trivial and chance is high; smaller chunks are "
        "the real test. BM25 alone matches or beats the hybrid on several sizes; the numbers do not show that "
        "embeddings add retrieval quality on this set.",
        "chunk_sizes": list(configs),
        "min_score": settings.evidence_min_score,
        **out,
    }


LABEL_MAP = {"met": "likely_met", "partial": "unclear", "missing": "likely_missing"}
PRIOR_LABELS = ["likely_met", "unclear", "likely_missing"]


def macro_f1(gold: list[str], pred: list[str]) -> float:
    f1s = []
    for lab in PRIOR_LABELS:
        tp = sum(g == lab and p == lab for g, p in zip(gold, pred, strict=True))
        fp = sum(g != lab and p == lab for g, p in zip(gold, pred, strict=True))
        fn = sum(g == lab and p != lab for g, p in zip(gold, pred, strict=True))
        f1s.append(2 * tp / (2 * tp + fp + fn) if tp else 0.0)
    return statistics.mean(f1s)


def accuracy(gold: list[str], pred: list[str]) -> float:
    return sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold)


def fit_thresholds(rows: list[tuple[float, str]]) -> tuple[float, float]:
    grid = [round(x * 0.02, 2) for x in range(0, 51)]
    best = None
    for lo in grid:
        for hi in grid:
            if hi <= lo:
                continue
            pred = [label_for(s, hi, lo) for s, _ in rows]
            key = (macro_f1([g for _, g in rows], pred), accuracy([g for _, g in rows], pred), -abs(hi - lo))
            if best is None or key > best[0]:
                best = (key, hi, lo)
    assert best is not None
    return best[1], best[2]


def confusion(gold: list[str], pred: list[str]) -> dict:
    return {
        g: {p: sum(1 for a, b in zip(gold, pred, strict=True) if a == g and b == p) for p in PRIOR_LABELS}
        for g in PRIOR_LABELS
    }


def eval_prior(bge, settings: MLSettings, checklist_items: dict[str, dict]) -> tuple[dict, dict]:
    gold = load("submissions.json")
    per_sub: dict[str, list[dict]] = {}
    for sub in gold["submissions"]:
        chunks = chunk_text(
            sub["text"],
            settings.chunk_words,
            settings.chunk_overlap_words,
            bge.count_tokens,
            settings.chunk_max_tokens,
        )
        index = build_index(chunks, bge.encode([c.text for c in chunks]))
        items = [checklist_items[i] for i in gold["items"]]
        feats = features(items, index, bge, settings)
        per_sub[sub["id"]] = [{**f, "gold": LABEL_MAP[sub["gold"][f["item_id"]]["label"]]} for f in feats]

    def sig(variant: str):
        return lambda r: signal_of(r["similarity"], r["coverage"], variant)

    def cv_preds(signal, subs: list[str]) -> tuple[list[str], list[str]]:
        gold_all, pred_all = [], []
        for held in subs:
            train = [(signal(r), r["gold"]) for s in subs if s != held for r in per_sub[s]]
            hi, lo = fit_thresholds(train)
            for r in per_sub[held]:
                gold_all.append(r["gold"])
                pred_all.append(label_for(signal(r), hi, lo))
        return gold_all, pred_all

    def cv(signal) -> dict:
        gold_all, pred_all = cv_preds(signal, list(per_sub))
        return {
            "accuracy": r4(accuracy(gold_all, pred_all)),
            "macro_f1": r4(macro_f1(gold_all, pred_all)),
            "confusion": confusion(gold_all, pred_all),
        }

    # Nested selection: for each held-out report, the variant is chosen by an inner leave-one-out on the
    # other reports, its thresholds are fitted on them, and only then is the held-out report predicted.
    nested_gold, nested_pred, picks = [], [], []
    subs = list(per_sub)
    for held in subs:
        rest = [s for s in subs if s != held]
        inner = {v: macro_f1(*cv_preds(sig(v), rest)) for v in SIGNALS}
        best = max(SIGNALS, key=lambda v: (inner[v], v == "combined"))
        picks.append(
            {"held_out": held, "variant": best, "inner_macro_f1": {v: r4(x) for v, x in inner.items()}}
        )
        hi, lo = fit_thresholds([(sig(best)(r), r["gold"]) for s in rest for r in per_sub[s]])
        for r in per_sub[held]:
            nested_gold.append(r["gold"])
            nested_pred.append(label_for(sig(best)(r), hi, lo))

    all_rows = [r for rows in per_sub.values() for r in rows]
    golds = [r["gold"] for r in all_rows]
    majority = max(PRIOR_LABELS, key=golds.count)
    configured = sig(settings.prior_signal)
    hi, lo = fit_thresholds([(configured(r), r["gold"]) for r in all_rows])
    in_sample = [label_for(configured(r), hi, lo) for r in all_rows]
    result = {
        "task": "Predict met / partial / missing for 6 items x 6 synthetic reports (36 labels) from a signal "
        "(keyword coverage, rescaled best-chunk similarity, or their mean) with two thresholds.",
        "labels": {lab: golds.count(lab) for lab in PRIOR_LABELS},
        "majority_baseline": {
            "label": majority,
            "accuracy": r4(golds.count(majority) / len(golds)),
            "macro_f1": r4(macro_f1(golds, [majority] * len(golds))),
        },
        "leave_one_submission_out": {
            "combined (similarity + coverage)": cv(sig("combined")),
            "similarity only": cv(sig("similarity")),
            "keyword coverage only": cv(sig("coverage")),
        },
        "variant_selection_nested_cv": {
            "accuracy": r4(accuracy(nested_gold, nested_pred)),
            "macro_f1": r4(macro_f1(nested_gold, nested_pred)),
            "picks": picks,
            "note": "Variant and thresholds chosen without the held-out report: the honest estimate of 'pick the "
            "best variant, then deploy it'. 36 labels: one label moves accuracy by 2.8 points.",
        },
        "fitted_on_all": {
            "variant": settings.prior_signal,
            "prior_met_at": hi,
            "prior_missing_below": lo,
            "in_sample_accuracy": r4(accuracy(golds, in_sample)),
            "in_sample_macro_f1": r4(macro_f1(golds, in_sample)),
            "note": "Thresholds of the configured variant fitted on all 36 labels: the defaults in app/config.py. "
            "In-sample numbers are optimistic.",
        },
        "configured": {
            "variant": settings.prior_signal,
            "prior_met_at": settings.prior_met_at,
            "prior_missing_below": settings.prior_missing_below,
        },
    }
    return result, per_sub


# ------------------------------------------------------------------ LLM reviewer agreement (optional)


LLM_CONDITIONS = ("prior_hidden", "prior_shown")


def estimate_llm_cost(checklist_items: dict[str, dict]) -> dict:
    """Rough cost of one reviewer run per report and condition, before spending anything.

    Assumptions (stated in the output): every item gets one find_evidence and one assess_item turn, plus
    get_checklist, read_submission and finalize_review; the context grows by about 700 tokens per turn; the
    system prompt and tool definitions are cached after the first turn; 400 output tokens per turn. Tokens are
    estimated as characters / 4.
    """
    from app.agents.pricing import PRICES
    from app.agents.seed import load_seed_agents
    from app.agents.tools.registry import get_tool

    gold = load("submissions.json")
    seed = load_seed_agents()["reviewer"]
    model = seed["model"]
    price = PRICES[model]
    tools = [get_tool(t).definition() for t in seed["tools"] if get_tool(t)]
    base = (len(seed["system_prompt"]) + len(json.dumps(tools))) // 4
    growth, out_per_turn = 700, 400
    total = 0.0
    for sub in gold["submissions"]:
        turns = 3 + 2 * len(gold["items"])
        doc = len(sub["text"]) // 4
        uncached = sum(doc + growth * t for t in range(turns))
        cost = (
            base * price.cache_write
            + base * (turns - 1) * price.cache_read
            + uncached * price.input
            + turns * out_per_turn * price.output
        ) / 1e6
        total += cost
    return {
        "model": model,
        "runs_per_condition": len(gold["submissions"]),
        "conditions": list(LLM_CONDITIONS),
        "estimated_usd_per_condition": round(total, 2),
        "estimated_usd_total": round(total * len(LLM_CONDITIONS), 2),
        "assumptions": "turns = 3 + 2 x items; +700 context tokens per turn; prompt and tools cached after turn 1; "
        "400 output tokens per turn; tokens = characters / 4.",
    }


def eval_llm_reviewer(per_sub: dict, checklist_items: dict[str, dict], settings: MLSettings) -> dict:
    """LLM reviewer vs gold, run twice: with the ML prior hidden from the agent (unanchored) and shown.

    Spends real API credit, so it runs only with ANTHROPIC_API_KEY set and when the estimate is within
    LLM_EVAL_MAX_USD (default 1.50).
    """
    estimate = estimate_llm_cost(checklist_items)
    budget = float(os.environ.get("LLM_EVAL_MAX_USD", "1.50"))
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {
            "skipped": True,
            "estimate": estimate,
            "message": "ANTHROPIC_API_KEY is not set, so the LLM reviewer was not run "
            f"(estimated ${estimate['estimated_usd_total']} for both conditions).",
        }
    if estimate["estimated_usd_total"] > budget:
        return {
            "skipped": True,
            "estimate": estimate,
            "message": f"Not run: the estimated cost ${estimate['estimated_usd_total']} for both conditions is "
            f"above the LLM_EVAL_MAX_USD budget of ${budget:.2f}.",
        }
    from app.config import get_settings

    # get_settings() is cached, and get_checklist reads get_ml_settings().prior_in_checklist from it on every
    # call, so setting the field on the cached object switches the prior on and off for the agent.
    app_settings = get_settings()
    previous = app_settings.ml_prior_in_checklist
    out = {"skipped": False, "estimate": estimate}
    try:
        for condition in LLM_CONDITIONS:
            app_settings.ml_prior_in_checklist = condition == "prior_shown"
            out[condition] = asyncio.run(_run_llm_reviewer(per_sub, checklist_items, settings))
    finally:
        app_settings.ml_prior_in_checklist = previous
    return out


async def _run_llm_reviewer(per_sub: dict, checklist_items: dict[str, dict], settings: MLSettings) -> dict:
    from datetime import date, timedelta

    from app.agents.runtime import AgentRuntime
    from app.agents.seed import ensure_agent_configs
    from app.db import engine
    from app.models import Checklist, Project, Review, Submission, User
    from sqlmodel import Session, SQLModel

    gold = load("submissions.json")
    SQLModel.metadata.create_all(engine)
    status_map = {"met": "likely_met", "partial": "unclear", "missing": "likely_missing"}
    rows = []
    failed: list[str] = []
    with Session(engine) as db:
        ensure_agent_configs(db)
        tag = time.time_ns()  # each condition runs in the same throwaway database
        user = User(email=f"eval-{tag}@local", name="Eval", password_hash="x")
        checklist = Checklist(
            slug=f"eval-items-{tag}", name="Eval items", items=[checklist_items[i] for i in gold["items"]]
        )
        db.add_all([user, checklist])
        db.commit()
        for sub in gold["submissions"]:
            project = Project(
                owner_id=user.id,
                title=sub["title"],
                idea=sub["title"],
                start_date=date.today(),
                deadline=date.today() + timedelta(days=60),
                checklist_id=checklist.id,
            )
            db.add(project)
            db.commit()
            s = Submission(
                project_id=project.id, kind="text", stage="any", title=sub["title"], text=sub["text"]
            )
            db.add(s)
            db.commit()
            review = Review(project_id=project.id, submission_id=s.id, checklist_id=checklist.id)
            db.add(review)
            db.commit()
            extra = {"review_id": review.id, "submission_id": s.id, "checklist_id": checklist.id}
            started = time.time()
            async for _ in AgentRuntime().run(
                "reviewer",
                project_id=project.id,
                task=f"Review submission #{s.id}.",
                trigger="review",
                extra=extra,
            ):
                pass
            db.refresh(review)
            got = {i["item_id"]: i["status"] for i in review.items}
            if review.status != "done":
                failed.append(sub["id"])
            priors = {
                r["item_id"]: label_for(r["signal"], settings.prior_met_at, settings.prior_missing_below)
                for r in per_sub[sub["id"]]
            }
            for item_id, g in sub["gold"].items():
                rows.append(
                    {
                        "submission": sub["id"],
                        "item": item_id,
                        "gold": status_map[g["label"]],
                        "llm": status_map.get(got.get(item_id, ""), "none"),
                        "prior": priors[item_id],
                    }
                )
            rows[-1]["seconds"] = round(time.time() - started, 1)
    if len(failed) == len(gold["submissions"]):
        return {
            "skipped": True,
            "message": "Every reviewer run failed (see the log above), so no agreement was measured.",
            "failed_reviews": failed,
        }
    rows = [r for r in rows if r["submission"] not in failed]
    gold_l = [r["gold"] for r in rows]
    llm_l = [r["llm"] for r in rows]
    prior_l = [r["prior"] for r in rows]
    return {
        "skipped": False,
        "failed_reviews": failed,
        "llm_vs_gold": {"accuracy": r4(accuracy(gold_l, llm_l)), "macro_f1": r4(macro_f1(gold_l, llm_l))},
        "llm_vs_prior_agreement": r4(accuracy(prior_l, llm_l)),
        "prior_vs_gold": {"accuracy": r4(accuracy(gold_l, prior_l))},
        "rows": rows,
    }


# ------------------------------------------------------------------ report


def load_checklist_items() -> dict[str, dict]:
    import yaml

    items = {}
    for path in (ROOT / "backend" / "app" / "seeds" / "checklists").glob("*.yaml"):
        for item in yaml.safe_load(path.read_text(encoding="utf-8"))["items"]:
            items[item["id"]] = item
    return items


def markdown(res: dict) -> str:
    r = res["reranker"]
    sweep = r["weight_sweep"]
    lines = [
        "# ProjectPilot ML evaluation",
        "",
        f"Generated {res['generated_at']} with `{res['model']}` (commit {res['commit']}). "
        "Produced by `evals/run_evals.py`; do not edit by hand.",
        "",
        f"## Reranker ({r['ideas']} ideas, {r['candidates']} real candidates: {r['label_counts']})",
        "",
        "| Method | nDCG@5 | Recall@5 | Precision@5 |",
        "|---|---|---|---|",
    ]
    for m, v in r["summary"].items():
        name = f"{m} (default weights, in-sample)" if m == "hybrid_bge" else m
        lines.append(f"| {name} | {v['ndcg@5']} | {v['recall@5']} | {v['precision@5']} |")
    lines += [
        "",
        f"- Held-out estimate (leave-one-idea-out weight selection): **nDCG@5 {r['weight_selection_cv']['ndcg@5']}**.",
        f"- Default weights {r['default_weights']} were chosen from the in-sample sweep on this gold set; they rank "
        f"{sweep['default_rank']} of {sweep['grid_points']} there (best: {sweep['top5'][0]}).",
        f"- A-priori weights {r['apriori_weights']['weights']} (before calibration): nDCG@5 "
        f"{r['apriori_weights']['ndcg@5']} on the same set.",
        "",
    ]
    e = res["evidence"]
    lines += [
        "## Evidence retrieval (synthetic reports)",
        "",
        "| Chunk size | Chunks/report | Queries | Chance R@1 | BM25 R@1 | Emb R@1 | Hybrid R@1 | Chance R@3 | BM25 R@3 | Emb R@3 | Hybrid R@3 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in e["chunk_sizes"]:
        x = e[name]
        label = f"{name} (production)" if x["production"] else name
        lines.append(
            f"| {label} | {x['mean_chunks_per_submission']} | {x['queries']} | {x['chance']['r@1']} | "
            f"{x['bm25']['r@1']} | {x['embeddings']['r@1']} | {x['hybrid']['r@1']} | {x['chance']['r@3']} | "
            f"{x['bm25']['r@3']} | {x['embeddings']['r@3']} | {x['hybrid']['r@3']} |"
        )
    lines += ["", e["note"]]
    p = res["prior"]
    nested = p["variant_selection_nested_cv"]
    lines += [
        "",
        f"## Checklist pre-classifier ({sum(p['labels'].values())} labels: {p['labels']})",
        "",
        "| Variant (leave-one-report-out) | Accuracy | Macro-F1 |",
        "|---|---|---|",
        f"| majority class ({p['majority_baseline']['label']}) | {p['majority_baseline']['accuracy']} | "
        f"{p['majority_baseline']['macro_f1']} |",
    ]
    for name, v in p["leave_one_submission_out"].items():
        lines.append(f"| {name} | {v['accuracy']} | {v['macro_f1']} |")
    lines.append(
        f"| variant chosen inside each fold (nested) | {nested['accuracy']} | {nested['macro_f1']} |"
    )
    lines += [
        "",
        f"Shipped: `{p['configured']['variant']}` with thresholds {p['configured']}. {nested['note']}",
    ]
    n = res["novelty"]
    c = res["novelty_cross_topic"]
    s = res["similar_projects"]
    lines += [
        "",
        f"## Novelty calibration (within field: {n['papers']})",
        "",
        f"Closeness to near-duplicate work {n['near_duplicate_closeness']}, to same-field different-task work "
        f"{n['same_field_different_closeness']}. Idea-level AUC {n['auc_idea_level']}, paper-level AUC (mean "
        f"over ideas) {n['auc_paper_level_mean']}. One cut fitted leave-one-idea-out: accuracy "
        f"{n['loo_cut_accuracy']} (cuts {n['loo_cuts']}). Configured thresholds {n['thresholds']} give "
        f"{n['configured_bands']}.",
        "",
        f"Cross-topic sanity check (other ideas' papers): AUC {c['auc_on_vs_off']}, band accuracy "
        f"{c['band_accuracy']}.",
        "",
        "## Similar projects",
        "",
        f"{s['pairs']} pairs, {s['duplicates']} duplicates: AUC {s['auc']}, precision {s['precision']}, "
        f"recall {s['recall']} at threshold {s['threshold']} (duplicates {s['duplicate_similarity']}, "
        f"non-duplicates {s['non_duplicate_similarity']}). {s['note']}",
        "",
        "## LLM reviewer agreement",
        "",
    ]
    llm = res["llm_reviewer"]
    if llm.get("skipped"):
        lines.append(llm["message"])
    else:
        for condition in LLM_CONDITIONS:
            c = llm[condition]
            lines.append(
                f"- {condition}: "
                + (
                    c["message"]
                    if c.get("skipped")
                    else f"LLM vs gold {c['llm_vs_gold']}, LLM vs prior agreement {c['llm_vs_prior_agreement']}."
                )
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    settings = get_ml_settings()
    bge = FastEmbedEncoder(settings.embed_model, settings.embed_cache_dir)
    hashenc = HashEncoder()
    items = load_checklist_items()
    started = time.time()
    prior, per_sub = eval_prior(bge, settings, items)
    res = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "model": settings.embed_model,
        "commit": os.environ.get("EVAL_COMMIT", "unknown"),
        "reranker": eval_reranker(bge, hashenc, settings),
        "novelty": eval_novelty(bge, settings),
        "novelty_cross_topic": eval_novelty_cross_topic(bge, settings),
        "similar_projects": eval_similar(bge, settings),
        "evidence": eval_evidence(bge, settings, items),
        "prior": prior,
        "llm_reviewer": eval_llm_reviewer(per_sub, items, settings),
    }
    res["runtime_seconds"] = round(time.time() - started, 1)
    RESULTS.mkdir(parents=True, exist_ok=True)
    for key in (
        "reranker",
        "novelty",
        "novelty_cross_topic",
        "similar_projects",
        "evidence",
        "prior",
        "llm_reviewer",
    ):
        (RESULTS / f"{key}.json").write_text(json.dumps(res[key], indent=1) + "\n", encoding="utf-8")
    (RESULTS / "summary.md").write_text(markdown(res), encoding="utf-8")
    LATEST.parent.mkdir(parents=True, exist_ok=True)
    LATEST.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(markdown(res))


if __name__ == "__main__":
    main()
