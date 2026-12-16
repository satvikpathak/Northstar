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
from app.ml.prior import features, item_query, label_for  # noqa: E402
from app.ml.rerank import Candidate, candidate_prior, popularity, rank  # noqa: E402
from app.ml.settings import MLSettings, get_ml_settings  # noqa: E402
from app.ml.text import tokenize  # noqa: E402

GOLD = ROOT / "evals" / "gold"
RESULTS = ROOT / "evals" / "results"
LATEST = ROOT / "backend" / "app" / "ml" / "eval_results" / "latest.json"
GAIN = {"relevant": 2, "partly": 1, "not_relevant": 0}
THIS_YEAR = 2026  # the gold set was fetched in December 2026; fixed so reruns are reproducible
SEED = 7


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
    # Same shape as the app: dataset "name. description", paper "title. abstract/summary".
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
            "note": "Leave-one-idea-out: weights picked by the sweep on the other 7 ideas, scored on the held-out "
            "idea.",
            "chosen": [
                {
                    "held_out": c["held_out"],
                    "weights": dict(zip(("semantic", "bm25", "prior"), c["weights"], strict=True)),
                }
                for c in chosen
            ],
        },
        "weight_sweep": {
            "note": "Sensitivity analysis on the same gold set (in-sample, optimistic). Not used to set the "
            "default weights, which were fixed before this evaluation.",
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


def eval_novelty(bge, settings: MLSettings) -> dict:
    """On-topic related work (the idea's own papers) vs off-topic work (other ideas' papers)."""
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
        "band_accuracy_note": "In-sample: the thresholds were chosen from these same distributions.",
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
        "note": "The threshold was set between the two distributions measured here (in-sample).",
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


def eval_evidence(bge, settings: MLSettings, checklist_items: dict[str, dict]) -> dict:
    gold = load("submissions.json")
    configs = {"production_300w": (settings.chunk_words, settings.chunk_overlap_words), "fine_60w": (60, 15)}
    out = {}
    for name, (size, overlap) in configs.items():
        res = {m: {"r@1": [], "r@3": []} for m in ("bm25", "embeddings", "hybrid")}
        chance = {"r@1": [], "r@3": []}
        n_chunks = []
        for sub in gold["submissions"]:
            words = norm_words(" ".join(w for w, _, _ in document_words(sub["text"])))
            chunks = chunk_text(sub["text"], size, overlap)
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
                    hits = search(index, q, 3, bge, w_semantic=w)
                    res[method]["r@1"].append(float(hit(hits[0]["chunk"])))
                    res[method]["r@3"].append(float(any(hit(h["chunk"]) for h in hits)))
        out[name] = {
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
        "note": "The synthetic reports are short (about 300 words), so at the production chunk size most "
        "reports are 1-2 chunks and retrieval is near-trivial; the 60-word setting is the harder test.",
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
        chunks = chunk_text(sub["text"], settings.chunk_words, settings.chunk_overlap_words)
        index = build_index(chunks, bge.encode([c.text for c in chunks]))
        items = [checklist_items[i] for i in gold["items"]]
        feats = features(items, index, bge, settings)
        per_sub[sub["id"]] = [{**f, "gold": LABEL_MAP[sub["gold"][f["item_id"]]["label"]]} for f in feats]

    def cv(signal_of) -> dict:
        gold_all, pred_all = [], []
        for held in per_sub:
            train = [(signal_of(r), r["gold"]) for s, rows in per_sub.items() if s != held for r in rows]
            hi, lo = fit_thresholds(train)
            for r in per_sub[held]:
                gold_all.append(r["gold"])
                pred_all.append(label_for(signal_of(r), hi, lo))
        return {
            "accuracy": r4(accuracy(gold_all, pred_all)),
            "macro_f1": r4(macro_f1(gold_all, pred_all)),
            "confusion": confusion(gold_all, pred_all),
        }

    all_rows = [r for rows in per_sub.values() for r in rows]
    golds = [r["gold"] for r in all_rows]
    majority = max(PRIOR_LABELS, key=golds.count)
    hi, lo = fit_thresholds([(r["signal"], r["gold"]) for r in all_rows])
    in_sample = [label_for(r["signal"], hi, lo) for r in all_rows]
    result = {
        "task": "Predict met / partial / missing for 6 items x 6 synthetic reports (36 labels) from "
        "signal = 0.5 * rescaled best-chunk similarity + 0.5 * keyword coverage, with two thresholds.",
        "labels": {lab: golds.count(lab) for lab in PRIOR_LABELS},
        "majority_baseline": {
            "label": majority,
            "accuracy": r4(golds.count(majority) / len(golds)),
            "macro_f1": r4(macro_f1(golds, [majority] * len(golds))),
        },
        "leave_one_submission_out": {
            "signal (similarity + coverage)": cv(lambda r: r["signal"]),
            "similarity only": cv(lambda r: r["similarity"]),
            "keyword coverage only": cv(lambda r: r["coverage"]),
        },
        "fitted_on_all": {
            "prior_met_at": hi,
            "prior_missing_below": lo,
            "in_sample_accuracy": r4(accuracy(golds, in_sample)),
            "in_sample_macro_f1": r4(macro_f1(golds, in_sample)),
            "note": "These thresholds are the defaults in MLSettings; in-sample numbers are optimistic.",
        },
        "configured_thresholds": {
            "prior_met_at": settings.prior_met_at,
            "prior_missing_below": settings.prior_missing_below,
        },
    }
    return result, per_sub


# ------------------------------------------------------------------ LLM reviewer agreement (optional)


def eval_llm_reviewer(per_sub: dict, checklist_items: dict[str, dict], settings: MLSettings) -> dict:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return {
            "skipped": True,
            "message": "ANTHROPIC_API_KEY is not set, so the LLM reviewer was not run. "
            "Set it and rerun to measure LLM-vs-gold and LLM-vs-prior agreement.",
        }
    return asyncio.run(_run_llm_reviewer(per_sub, checklist_items, settings))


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
        user = User(email="eval@local", name="Eval", password_hash="x")
        checklist = Checklist(
            slug="eval-items", name="Eval items", items=[checklist_items[i] for i in gold["items"]]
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
        lines.append(f"| {m} | {v['ndcg@5']} | {v['recall@5']} | {v['precision@5']} |")
    lines += [
        "",
        f"Leave-one-idea-out weight selection: nDCG@5 {r['weight_selection_cv']['ndcg@5']}.",
        "",
        f"Default weights {r['default_weights']}; rank {r['weight_sweep']['default_rank']} of "
        f"{r['weight_sweep']['grid_points']} in the in-sample weight sweep (best: {r['weight_sweep']['top5'][0]}).",
        "",
    ]
    e = res["evidence"]
    lines += [
        "## Evidence retrieval (synthetic reports)",
        "",
        "| Chunking | Queries | Chance R@1 | BM25 R@1 | Emb R@1 | Hybrid R@1 | Chance R@3 | BM25 R@3 | Emb R@3 | Hybrid R@3 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in ("production_300w", "fine_60w"):
        x = e[name]
        lines.append(
            f"| {name} ({x['mean_chunks_per_submission']} chunks/report) | {x['queries']} | {x['chance']['r@1']} | "
            f"{x['bm25']['r@1']} | {x['embeddings']['r@1']} | {x['hybrid']['r@1']} | {x['chance']['r@3']} | "
            f"{x['bm25']['r@3']} | {x['embeddings']['r@3']} | {x['hybrid']['r@3']} |"
        )
    p = res["prior"]
    lines += [
        "",
        f"## Checklist pre-classifier ({sum(p['labels'].values())} labels: {p['labels']})",
        "",
        "| Variant (leave-one-submission-out) | Accuracy | Macro-F1 |",
        "|---|---|---|",
        f"| majority class ({p['majority_baseline']['label']}) | {p['majority_baseline']['accuracy']} | "
        f"{p['majority_baseline']['macro_f1']} |",
    ]
    for name, v in p["leave_one_submission_out"].items():
        lines.append(f"| {name} | {v['accuracy']} | {v['macro_f1']} |")
    n = res["novelty"]
    s = res["similar_projects"]
    lines += [
        "",
        "## Novelty calibration",
        "",
        f"On-topic closeness {n['on_topic_closeness']}, off-topic {n['off_topic_closeness']}, "
        f"AUC {n['auc_on_vs_off']}, band accuracy {n['band_accuracy']} (in-sample) with thresholds "
        f"{n['thresholds']}.",
        "",
        "## Similar projects",
        "",
        f"{s['pairs']} pairs, {s['duplicates']} duplicates: AUC {s['auc']}, precision {s['precision']}, "
        f"recall {s['recall']} at threshold {s['threshold']} (duplicates {s['duplicate_similarity']}, "
        f"non-duplicates {s['non_duplicate_similarity']}).",
        "",
        "## LLM reviewer agreement",
        "",
    ]
    llm = res["llm_reviewer"]
    lines.append(
        llm["message"]
        if llm.get("skipped")
        else f"LLM vs gold {llm['llm_vs_gold']}, LLM vs prior agreement {llm['llm_vs_prior_agreement']}."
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
        "similar_projects": eval_similar(bge, settings),
        "evidence": eval_evidence(bge, settings, items),
        "prior": prior,
        "llm_reviewer": eval_llm_reviewer(per_sub, items, settings),
    }
    res["runtime_seconds"] = round(time.time() - started, 1)
    RESULTS.mkdir(parents=True, exist_ok=True)
    for key in ("reranker", "novelty", "similar_projects", "evidence", "prior", "llm_reviewer"):
        (RESULTS / f"{key}.json").write_text(json.dumps(res[key], indent=1) + "\n", encoding="utf-8")
    (RESULTS / "summary.md").write_text(markdown(res), encoding="utf-8")
    LATEST.parent.mkdir(parents=True, exist_ok=True)
    LATEST.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(markdown(res))


if __name__ == "__main__":
    main()
