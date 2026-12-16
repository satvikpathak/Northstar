# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Final-year project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
> Project Mentor). Satvik Pathak (CO23358) and Shivam Vats (CO23361).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design, [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for hosting
and [docs/SECURITY.md](docs/SECURITY.md) for the security model.

## Run locally

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up --build     # API on http://localhost:8000
```

Tests: `docker compose run --rm api pytest -q`

Demo workspace: with `SEED_DEMO=true` an empty database gets the demo accounts and only the inputs a team
would type (project idea, course, checklist and a midterm report). Every output (scope, datasets, plan, review,
check-in) is produced once by the real agents and ML with a hard spend cap; it refuses `LLM_FAKE`:

```bash
docker compose run --rm api python -m app.cli demo-run --max-usd 2.00
```

The cap is checked before every model call against that call's worst-case reservation (its full output
allowance), so a tight cap can stop a long step such as the review; `--max-tokens` lowers the per-call
allowance. A database seeded by an older version (hand-typed review, scope and plan) is refused: recreate it.

## AI/ML components

ProjectPilot has two AI layers:

- **LLM agents** (Claude via the Anthropic API): mentor, scope refiner, dataset scout, milestone planner and
  progress reviewer. They plan, call tools and write. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Its own ML layer** (`backend/app/ml/`), running locally on CPU with the open-source
  [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) embedding model (MIT, baked into the
  Docker image, no API calls):
  - hybrid reranker (embedding similarity + BM25 + metadata priors) that scores every dataset and paper; a
    dataset's fit score is this score, with its breakdown on the dataset card (papers are scored too, for the
    `/ml/scores` breakdown, but have no fit score in the UI); scores are recomputed when the idea, the
    accepted scope, the candidate set or the weights change;
  - closeness of the project idea to its saved related work (Scope page; papers are embedded from their real
    abstracts);
  - similar or duplicate project detection across the cohort (Faculty page; students only see a count);
  - evidence retrieval (`find_evidence`) that the reviewer agent uses to find quotes in a submission;
  - a checklist pre-classifier (likely met / unclear / likely missing) shown to the reviewer and in the report.

Measured results on hand-labelled gold sets (`evals/`, shown in the app at `/evals`): the hybrid reranker
reaches nDCG@5 0.92 on held-out ideas (0.94 in-sample with the calibrated weights) against 0.81 for BM25 alone
and 0.52 for random order. The limits of each number (synthetic reports, single annotator, in-sample
thresholds) are in [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) section 6. Run `evals/run_evals.py` to
reproduce them.

Agent prompts and tools come from `backend/app/agents/seeds/agents.yaml`. On startup, an agent whose stored
prompt and tools still equal a previously shipped default is upgraded to the new default; an agent edited on
the Admin page is left alone (the log says so) and gets the new default with Admin > Agents > Reset to default.

Every retrieval and ranking parameter (chunk size and overlap, top_k, score floor, reranker weights,
novelty and similarity thresholds) is defined once in `backend/app/config.py` (fields `ml_*`, env vars `ML_*`),
read when the ML code runs, and listed with its current value on the `/evals` page.

- [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md): models, APIs, licences, hosting requirements and cost per run.
- [docs/SCOPE.md](docs/SCOPE.md): problem, MVP, stretch goals and what is out of scope.
- [evals/results/summary.md](evals/results/summary.md): full evaluation results and their limits.
