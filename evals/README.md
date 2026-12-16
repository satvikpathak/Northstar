# evals - offline evaluation of the ML layer

## Run

`run_evals.py` has no command-line flags. Run it inside the API image (the embedding model is baked in;
build it with `docker build -f backend/Dockerfile --build-arg DEV=1 -t projectpilot-api:dev .`):

    docker run --rm -v "$PWD":/repo -w /repo -e PYTHONPATH=/repo/backend projectpilot-api:dev python evals/run_evals.py

Environment variables it reads:
- `ANTHROPIC_API_KEY` - only then the LLM reviewer comparison runs (real API spend); without it that part is skipped.
- `LLM_EVAL_MAX_USD` (default 1.50) - the LLM part is skipped if its cost estimate is above this.
- `EVAL_COMMIT` - commit id written into the results (default `unknown`).
It uses an in-memory SQLite database, never the app database.

Output: `evals/results/<part>.json` (reranker, novelty, novelty_cross_topic, similar_projects, evidence, prior,
llm_reviewer), `evals/results/summary.md`, and `backend/app/ml/eval_results/latest.json` (served by `GET /api/evals/latest`, shown on `/evals`).

## Gold data (`evals/gold/`)

- `reranker.json` - 8 project ideas, each with real Hugging Face and OpenAlex search results labelled by hand (relevant 2, partly 1, not_relevant 0), plus hard negatives.
- `novelty.json` - for the same 8 ideas, OpenAlex papers labelled near_duplicate or same_field_different; calibrates `ML_NOVELTY_*`.
- `similar_projects.json` - 16 hand-written project texts (originals, re-worded duplicates, same-domain different-task); calibrates `ML_SIMILAR_THRESHOLD`.
- `submissions.json` - 6 SYNTHETIC student reports with hand-set met / partial / missing labels and one gold evidence sentence per met or partial item; used for evidence retrieval and the checklist prior.

## Other scripts

- `bench_embedding.py` - load time, memory, throughput of the embedding model -> `results/bench_<cpus>cpu.json`.
- `fetch_candidates.py`, `fetch_hard_negatives.py`, `fetch_novelty.py` - one-off fetches of the raw pools, labelled by hand afterwards.
- `clean_reranker_gold.py` - one-off cleanup of `gold/reranker.json`. `build_submissions.py` - writes `gold/submissions.json`.
