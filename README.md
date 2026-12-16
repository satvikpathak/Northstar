# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Final-year project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
> Project Mentor). Satvik Pathak (CO23358) and Shivam Vats (CO23361).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design.

## Run locally

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up --build     # API on http://localhost:8000
```

Tests: `docker compose run --rm api pytest -q`

## AI/ML components

ProjectPilot has two AI layers:

- **LLM agents** (Claude via the Anthropic API): mentor, scope refiner, dataset scout, milestone planner and
  progress reviewer. They plan, call tools and write. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **Its own ML layer** (`backend/app/ml/`), running locally on CPU with the open-source
  [BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) embedding model (MIT, baked into the
  Docker image, no API calls):
  - hybrid reranker (embedding similarity + BM25 + metadata priors) that sets every dataset's and paper's fit
    score, with a breakdown shown on the dataset cards;
  - novelty score for the project idea against its saved related work (Scope page);
  - similar or duplicate project detection across the cohort (Faculty page);
  - evidence retrieval (`find_evidence`) that the reviewer agent uses to find quotes in a submission;
  - a checklist pre-classifier (likely met / unclear / likely missing) shown to the reviewer and in the report.

Measured results on hand-labelled gold sets (`evals/`, shown in the app at `/evals`): the hybrid reranker
reaches nDCG@5 0.96 against 0.86 for BM25 alone and 0.66 for random order. Run `evals/run_evals.py` to
reproduce them.

Every retrieval and ranking parameter (chunk size and overlap, top_k, score floor, reranker weights,
novelty and similarity thresholds) is defined once in `backend/app/config.py` (fields `ml_*`, env vars `ML_*`),
read when the ML code runs, and listed with its current value on the `/evals` page.

- [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md): models, APIs, licences, hosting requirements and cost per run.
- [docs/SCOPE.md](docs/SCOPE.md): problem, MVP, stretch goals and what is out of scope.
- [evals/results/summary.md](evals/results/summary.md): full evaluation results and their limits.
