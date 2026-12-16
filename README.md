# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Academic project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
> Project Mentor). Satvik Pathak (CO23358) and Shivam Vats (CO23361).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design, [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for hosting
and [docs/SECURITY.md](docs/SECURITY.md) for the security model.

## Models we trained

Besides the agents, ProjectPilot runs two neural networks that we trained ourselves on large public datasets. Both
are MLP heads (`training/model.py`) on frozen BAAI/bge-small-en-v1.5 sentence embeddings, trained in PyTorch on
CPU. Every number below comes from the committed run files.

| | Model A: research-area classifier | Model B: dataset task-type predictor |
|---|---|---|
| Predicts | arXiv categories of a project idea (146 labels, multi-label) | Hugging Face task categories a project needs (50 labels) |
| Data | arXiv metadata snapshot, CC0 (3.22M papers downloaded) | Hugging Face Hub dataset listing (1.19M datasets crawled) |
| Train / val / test | 1,104,964 / 61,385 / 61,438 papers | 108,188 / 13,133 / 13,889 dataset cards (split by author) |
| Network | 384 → 1024 → 512 → 146, 997,010 parameters | 384 → 512 → 256 → 50, 342,834 parameters |
| Training | 28 epochs (best 24), 14.1 min on 32 CPU cores | 40 epochs (best 34), 1.3 min on 16 CPU cores |
| Test micro-F1 / macro-F1 | **0.6371 / 0.6139** | **0.6226 / 0.3770** |
| Test precision@1 | 0.7531 | 0.6965 |
| Primary category in top-3 (61,044 test papers whose primary is one of the 146 labels) | 0.8802 | - |
| Logistic regression, same embeddings (micro-F1) | 0.5849 | 0.5667 |
| TF-IDF + linear, no neural network (micro-F1) | 0.6281 (full train), 0.6185 (300k subset) | 0.6665 |

Model A beats every baseline on micro-F1 (+0.0091 over the full-data TF-IDF model, paired-bootstrap 95% CI
+0.0073 to +0.0118, computed in notebook 04) and is level with that model on precision@1. On Model B the TF-IDF word
model scores higher than our network on every test metric (micro-F1, macro-F1, precision@1, precision@3); our network
beats the logistic regression on the same embeddings. See notebook 03 and the model card.

- Notebooks (executed, with outputs): [01 data](notebooks/01_data_arxiv.ipynb),
  [02 training Model A](notebooks/02_train_research_area_classifier.ipynb),
  [03 Model B](notebooks/03_dataset_task_predictor.ipynb),
  [04 evaluation and error analysis](notebooks/04_evaluation_and_error_analysis.ipynb)
- Model cards: [Model A](training/runs/research_area/20261216T130918Z/MODEL_CARD.md),
  [Model B](training/runs/task_types/20261216T135518Z/MODEL_CARD.md)
- Data sources and licences: [docs/DEPENDENCIES.md, section 7](docs/DEPENDENCIES.md#7-training-data-of-the-models-we-trained)
- Weights (safetensors + ONNX, about 4 MB each): `training/artifacts/`
- In the app: `POST /api/ml/research-area`, `POST /api/ml/task-types`, the `classify_project` agent tool (Scope
  Refiner and Dataset Scout), predictions on the Scope and Datasets pages, and the "Models we trained" section of the ML evaluation page (`/evals#models`).

Reproduce (in the training image, data under `~/data/projectpilot`):

```bash
docker build -t projectpilot-train:dev -f training/Dockerfile training
docker run --rm -v $PWD:/work -w /work -v ~/data/projectpilot:/data projectpilot-train:dev sh -c '
  python training/prepare_arxiv.py --raw /data/raw/arxiv --taxonomy /data/raw/arxiv_taxonomy/taxonomy.html --out /data/processed/arxiv
  for s in val test train; do python training/embed.py --input /data/processed/arxiv/$s.parquet --out /data/emb/arxiv/$s --threads 1 --parallel 32; done
  python training/train_classifier.py --config training/configs/research_area.json'
```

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

## Credits

- Landing animation inspired by Rinkit Adhana's [landing-page animation](https://www.linkedin.com/posts/rinkitadhana_worked-on-this-landing-page-animation-activity-7537563024732151808-XBEr). The
  particle engine in `frontend/src/features/particles/` is our own WebGL2 implementation.
- The direction-aware cube cards in the How it works section follow Noel Delgado's "Direction Aware 3D Cube Animation"
  technique (CodePen, MIT), written from scratch for React in `frontend/src/components/landing/sections/cube-card.tsx`.
- The screenshot ring in the See it work section follows the GSAP 3D carousel pattern (drag with inertia,
  snapping to a panel), built on [GSAP](https://gsap.com) with Draggable and InertiaPlugin, installed from npm under the GSAP
  standard licence and bundled with the app (no CDN). The screenshots are our own, taken from the app on demo data.
- Wordmark type: [Unbounded](https://github.com/googlefonts/unbounded) ExtraBold by The Unbounded Project Authors, SIL Open Font License 1.1, self-hosted
  from `frontend/src/fonts/` as a Latin subset of the 800 instance (licence text in `frontend/src/fonts/OFL-Unbounded.txt`).
- Interface and heading type: [Funnel Display](https://github.com/Dicotype/Funnel) by Dicotype (NORD ID, Kristian Möller),
  SIL Open Font License 1.1, self-hosted from `frontend/src/fonts/` (licence text in `frontend/src/fonts/OFL-FunnelDisplay.txt`).
