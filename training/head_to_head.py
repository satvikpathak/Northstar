"""Head-to-head, part 1: ask Claude (claude-opus-5-5, zero-shot) for the arXiv categories of 300 held-out test
papers. Runs ONCE: it refuses to start if the results file already exists. Notebook 05 then scores Claude
and our model on the same 300 papers.

Design, fixed before the run:
  * 300 papers from the TEST split (never used for any tuning), stratified by primary category, seed 2026,
    only papers whose primary category is one of the 146 labels.
  * System prompt: the task plus the 146 label ids and names, cached (cache_control), so each request only
    adds the paper's title and abstract.
  * Output: strict JSON via structured outputs, {"top3": [three label ids, most likely first]}. A first launch
    with the 146 ids as a JSON-schema enum was aborted by the up-front estimate ($1.588 > $1.50) before any
    message was sent; the enum was dropped (ids stay listed in the prompt, an unknown id counts as wrong).
  * effort "low", max_tokens 600, no retries (max_retries=0), no fallback model; every request id is logged.
  * Spend cap $1.50, enforced here: the free count_tokens endpoint gives the exact input size first and the
    run aborts if the estimate exceeds the cap; during the run, a request is only sent if the money already
    spent plus the worst case of that request (all input at the cache-write rate + max_tokens of output) stays
    under the cap. A failed request is counted at its worst case, and every request is appended to a ledger
    file as it happens. (The ledger and the failed-request accounting were added after the one real run, in
    which all 300 requests succeeded; the cost guard itself is unchanged.)

The API key is read by the SDK from ANTHROPIC_API_KEY; it is never printed or written anywhere.

Example (in the training image, key passed in the environment):
    python training/head_to_head.py --data /data/processed/arxiv --out training/runs/head_to_head/claude.json
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sklearn.model_selection import train_test_split

MODEL = "claude-opus-5-5"
N_PAPERS = 300
SEED = 2026
CAP_USD = 1.50
MAX_TOKENS = 600
# USD per token (claude-opus-5-5 list prices): input $4/M, output $20/M, 5-min cache write $5/M, read $0.20/M
PRICE = {"input": 4e-6, "output": 20e-6, "cache_write": 5e-6, "cache_read": 0.2e-6}
# Output tokens per answer assumed for the up-front estimate only (low effort, a 3-id JSON answer); the hard
# guard in the loop assumes the worst case, max_tokens, for every request.
ASSUMED_OUTPUT_TOKENS = 150


def sample_papers(data: Path, labels: list[dict]) -> pd.DataFrame:
    codes = {x["code"] for x in labels}
    test = pd.read_parquet(data / "test.parquet")
    test = test[test["primary"].isin(codes)].reset_index(drop=True)
    picked, _ = train_test_split(test, train_size=N_PAPERS, stratify=test["primary"], random_state=SEED)
    return picked.sort_values("id").reset_index(drop=True)


def system_prompt(labels: list[dict]) -> str:
    lines = "\n".join(f"{x['code']}: {x['name']}" for x in labels)
    return (
        "You classify research papers into arXiv subject categories. You get a paper's title and abstract. "
        "Answer with the three category ids from the list below that best describe the paper, most likely "
        "first. Use only ids from the list.\n\nCategories (id: name):\n" + lines
    )


def output_schema(labels: list[dict]) -> dict:
    return {
        "type": "object",
        # ids as plain strings: an enum would repeat all 146 ids in every request (about 1,500 more tokens);
        # an id outside the list simply scores as wrong
        "properties": {"top3": {"type": "array", "items": {"type": "string"}}},
        "required": ["top3"],
        "additionalProperties": False,
    }


def cost(usage) -> float:
    return (
        usage.input_tokens * PRICE["input"]
        + usage.output_tokens * PRICE["output"]
        + (usage.cache_creation_input_tokens or 0) * PRICE["cache_write"]
        + (usage.cache_read_input_tokens or 0) * PRICE["cache_read"]
    )


def main() -> None:
    import anthropic

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} exists: the head-to-head runs once only")
    args.out.parent.mkdir(parents=True, exist_ok=True)

    labels = json.loads((args.data / "labels.json").read_text())
    papers = sample_papers(args.data, labels)
    system = [{"type": "text", "text": system_prompt(labels), "cache_control": {"type": "ephemeral"}}]
    output_config = {"effort": "low", "format": {"type": "json_schema", "schema": output_schema(labels)}}
    client = anthropic.Anthropic(max_retries=0, timeout=120)

    # ---- estimate before sending anything (count_tokens is free)
    def user(text: str) -> list[dict]:
        return [{"role": "user", "content": f"Title and abstract:\n{text}"}]

    base = client.messages.count_tokens(
        model=MODEL, system=system, messages=user("x"), output_config=output_config
    )
    everything = client.messages.count_tokens(
        model=MODEL, system=system, messages=user("\n\n".join(papers["text"])), output_config=output_config
    )
    shared = base.input_tokens  # system prompt + schema + one-token paper
    paper_tokens = everything.input_tokens - shared  # all 300 papers together
    estimate = (
        shared * PRICE["cache_write"]
        + (N_PAPERS - 1) * shared * PRICE["cache_read"]
        + paper_tokens * PRICE["input"]
        + N_PAPERS * ASSUMED_OUTPUT_TOKENS * PRICE["output"]
    )
    print(
        f"estimate: shared prefix {shared} tokens, papers {paper_tokens} tokens, ${estimate:.3f}", flush=True
    )
    if estimate > CAP_USD:
        raise SystemExit(f"estimated ${estimate:.3f} exceeds the ${CAP_USD} cap; nothing sent")

    # ledger: one line per request, written as it happens, so a crash cannot lose the spend record and a
    # second launch refuses to start (the ledger exists)
    ledger = args.out.with_suffix(".ledger.jsonl")
    if ledger.exists():
        raise SystemExit(f"{ledger} exists: a run already started; the head-to-head runs once only")
    results, spent, stopped = [], 0.0, None
    for i, row in papers.iterrows():
        # worst case of one request: every prompt token billed at the highest input rate (a cache write; a
        # paper cannot have more tokens than UTF-8 bytes), plus max_tokens of output
        prompt_bound = shared + len(row["text"].encode("utf-8")) + 50
        worst = prompt_bound * PRICE["cache_write"] + MAX_TOKENS * PRICE["output"]
        if spent + worst > CAP_USD:
            stopped = f"cap guard before paper {i}: spent ${spent:.4f} + worst case ${worst:.4f} > ${CAP_USD}"
            break
        item = {"id": row["id"], "primary": row["primary"], "labels": list(row["labels"])}
        t0 = time.perf_counter()
        try:
            msg = client.messages.create(
                model=MODEL,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=user(row["text"]),
                output_config=output_config,
            )
            item["latency_s"] = time.perf_counter() - t0
            item["request_id"] = msg._request_id
            item["stop_reason"] = msg.stop_reason
            item["usage"] = msg.usage.model_dump()
            item["cost_usd"] = cost(msg.usage)
            spent += item["cost_usd"]
            text = next((b.text for b in msg.content if b.type == "text"), None)
            item["top3"] = json.loads(text)["top3"] if msg.stop_reason == "end_turn" and text else None
        except anthropic.APIError as exc:  # failed request: it may still be billed, so count its worst case
            item.update(
                latency_s=time.perf_counter() - t0,
                error=f"{type(exc).__name__} {getattr(exc, 'status_code', '')}".strip(),
                request_id=getattr(exc, "request_id", None),
                cost_usd_assumed=worst,
            )
            spent += worst
        except Exception as exc:  # noqa: BLE001 - an answer we cannot read counts as wrong, the run goes on
            item["error"] = f"unparseable output: {type(exc).__name__}"
        results.append(item)
        with ledger.open("a") as fh:
            fh.write(json.dumps({**item, "spent_usd_so_far": spent}) + "\n")
        if (i + 1) % 25 == 0:
            print(f"{i + 1} papers, ${spent:.4f} spent", flush=True)

    out = {
        "model": MODEL,
        "effort": "low",
        "max_tokens": MAX_TOKENS,
        "max_retries": 0,
        "seed": SEED,
        "n_requested": N_PAPERS,
        "n_sent": len(results),
        "cap_usd": CAP_USD,
        "spent_usd": spent,
        "estimate_usd": estimate,
        "count_tokens": {"shared_prefix": shared, "all_papers": paper_tokens},
        "prices_usd_per_token": PRICE,
        "stopped": stopped,
        "finished_utc": datetime.now(UTC).isoformat(),
        "system_prompt": system[0]["text"],
        "items": results,
    }
    args.out.write_text(json.dumps(out, indent=1))
    print(f"done: {len(results)} papers, ${spent:.4f} spent, stopped={stopped}")


if __name__ == "__main__":
    main()
