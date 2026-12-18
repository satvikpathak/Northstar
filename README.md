# Northstar

**An autonomous, multi-agent mentor for project teams.** Northstar takes a rough project idea and works with
the team until the final submission. It refines the scope and finds real datasets and papers. It plans
milestones against the real deadline and reviews submitted work against a checklist, quoting evidence. A
scheduler checks in on every project by itself and flags teams that are falling behind.

**Live:** https://northstar-edge.northstar-app.workers.dev

Built by Satvik Pathak.

## What makes it more than an LLM wrapper

- **Five agents that delegate to each other.** They run in a hand-written tool-use loop (`AgentRuntime`,
  `backend/app/agents/runtime.py`). Every step is streamed to the browser and saved as a trace. Every agent's
  prompt, model, effort, tools and step limit can be edited on the Admin page.
- **Two neural networks trained from scratch** on 1.2 million arXiv papers and 135,000 Hugging Face dataset
  cards. They are served on CPU in numpy and beat every baseline on every test metric (see below).
- **A local ML layer that calls no API.** It has embeddings, hybrid retrieval, a reranker, novelty and
  duplicate detection, and a checklist pre-classifier. It is measured against hand-labelled gold sets.
- **Agents propose and people decide.** A change to the scope or the plan is a proposal the team accepts or
  rejects. Spend is capped per day by a ledger that reserves the worst-case cost before every model call.

## Architecture

```
Browser ── Cloudflare Worker (Next.js 15 via OpenNext)
   │
   └── /api/* ── edge Worker (routing, keep-warm cron) ── FastAPI on Render ── Postgres (Neon)
                                                             │
                     ┌───────────────────────────────────────┼──────────────────────────────┐
                AgentRuntime (5 agents, tool loop,      ML layer on CPU:                  Scheduler:
                SSE stream, traces, spend ledger)       bge-small ONNX embeddings,        weekly check-ins,
                     │                                  BM25 + hybrid reranker,           at-risk flags
                     └── tools: arXiv, OpenAlex,        the two trained classifiers,
                         Hugging Face Hub, GitHub,      novelty, evidence retrieval
                         URL checks, project DB
```

| Agent | What it does | Tools |
|---|---|---|
| Mentor | Talks with the team, reads the project and delegates the work | `get_project_state`, `delegate` |
| Scope Refiner | Turns a rough idea into a SMART scope | `classify_project`, `search_papers`, `propose_scope` |
| Dataset Scout | Finds real datasets and papers and checks every link | `classify_project`, `search_hf_datasets`, `get_hf_dataset_card`, `search_papers`, `search_arxiv`, `verify_url`, `save_*` |
| Milestone Planner | Fits milestones to the real deadline (critical path, slack) | `get_checklist`, `schedule_milestones`, `propose_plan` |
| Progress Reviewer | Scores a submission (PDF, GitHub repo or text) item by item with quoted evidence | `get_checklist`, `read_submission`, `find_evidence`, `inspect_github_repo`, `assess_item`, `finalize_review` |

Checklists are templates that faculty can edit: Capstone project (the default), ML research project, Agentic AI
application, AI/ML project essentials and Hackathon project.

**Tech stack:** Python 3.12, FastAPI, SQLModel, Postgres (Neon) or SQLite, the Anthropic, OpenAI and Google
GenAI Python SDKs (bring your own key), PyTorch for training, numpy and ONNX Runtime for serving, Next.js 15, React 19,
TypeScript, TanStack Query, Tailwind, GSAP, WebGL2, Cloudflare Workers (OpenNext), Render, GitHub Actions.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design, [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for hosting
and [docs/SECURITY.md](docs/SECURITY.md) for the security model.

## The two trained models

Besides the agents, Northstar runs two neural networks trained from scratch on large public datasets. Both
are *wide & deep* networks (`WideDeepClassifier` in `training/model.py`): an MLP on frozen BAAI/bge-small-en-v1.5
sentence embeddings plus a linear layer on TF-IDF word features (200,000 words and word pairs learned from the
training split), trained together in PyTorch on CPU. Settings were chosen on the validation split only. Every number
below comes from the committed run files.

| | Model A: research-area classifier | Model B: dataset task-type predictor |
|---|---|---|
| Predicts | arXiv categories of a project idea (146 labels, multi-label) | Hugging Face task categories a project needs (50 labels) |
| Data | arXiv metadata snapshot, CC0 (3.22M papers downloaded) | Hugging Face Hub dataset listing (1.19M datasets crawled) |
| Train / val / test | 1,104,964 / 61,385 / 61,438 papers | 108,188 / 13,133 / 13,889 dataset cards (split by author) |
| Network | MLP 384 → 1024 → 512 → 146 + word layer 200,000 → 146; 30,197,010 parameters | MLP 384 → 512 → 256 → 50 + word layer 200,000 → 50; 10,342,834 parameters |
| Training | 12 epochs (best 8), 21.7 min on 24 CPU cores | 23 epochs (best 17), 1.8 min on 16 CPU cores |
| Test micro-F1 / macro-F1 | **0.6644 / 0.6390** | **0.6733 / 0.4271** |
| Test precision@1 / precision@3 | **0.7877 / 0.4494** | **0.7543 / 0.3635** |
| Primary category in top-3 (61,044 test papers whose primary is one of the 146 labels) | 0.8920 | - |
| TF-IDF + linear, no neural network (micro-F1 / P@1) | 0.6281 / 0.7550 (full train), 0.6185 / 0.7411 (300k subset) | 0.6665 / 0.7463 |
| Logistic regression, same embeddings (micro-F1 / P@1) | 0.5849 / 0.7064 | 0.5667 / 0.6460 |
| Previous model, MLP only (micro-F1 / P@1) | 0.6371 / 0.7531 | 0.6226 / 0.6965 |

Both models beat every baseline on all four test metrics, and every paired-bootstrap 95% interval (1,000 resamples
of the test set, `training/compare.py`) is above zero. Against the strongest baseline, TF-IDF + linear: Model A
micro-F1 +0.0363 [+0.0345, +0.0380], precision@1 +0.0327 [+0.0302, +0.0353]; Model B micro-F1 +0.0068
[+0.0031, +0.0107], precision@1 +0.0081 [+0.0035, +0.0128]. The first versions (the MLP alone) lost to TF-IDF on
Model B and only tied it on precision@1 for Model A; the word part fixed that.

**Head-to-head with Claude (notebook 05).** On 300 held-out arXiv test papers (stratified, fixed seed), Claude
(`claude-opus-5-5`, zero-shot, the 146 categories in the prompt) is more accurate than Model A: precision@1 0.820
vs 0.737 (difference -0.083, 95% CI -0.127 to -0.040), precision@3 0.471 vs 0.449. Model A answers in 0.11 s on the
CPU against 1.1 s, costs nothing per request (Claude: about $2.64 per 1,000 papers) and keeps the text on the
server. The one Claude run cost $0.79.

- Notebooks (executed, with outputs): [01 data](notebooks/01_data_arxiv.ipynb),
  [02 training Model A](notebooks/02_train_research_area_classifier.ipynb),
  [03 Model B](notebooks/03_dataset_task_predictor.ipynb),
  [04 evaluation and error analysis](notebooks/04_evaluation_and_error_analysis.ipynb),
  [05 head-to-head with Claude](notebooks/05_head_to_head_vs_claude.ipynb)
- Model cards: [Model A](training/runs/research_area/20261216T173124Z/MODEL_CARD.md),
  [Model B](training/runs/task_types/20261216T165345Z/MODEL_CARD.md)
- Data sources and licences: [docs/DEPENDENCIES.md, section 7](docs/DEPENDENCIES.md#7-training-data-of-the-models-we-trained)
- Weights: `training/artifacts/` (MLP part as safetensors; word weights as int8 with one scale per word, 10 MB and
  29 MB; the served copy matches the trained model on top-1 for 99.9% of test examples, see `export_check.json`)
- In the app: `POST /api/ml/research-area`, `POST /api/ml/task-types`, the `classify_project` agent tool (Scope
  Refiner and Dataset Scout), predictions on the Scope and Datasets pages, and the "Models we trained" section of the ML evaluation page (`/evals#models`).

Reproduce (in the training image, data under `~/data/projectpilot`):

```bash
docker build -t projectpilot-train:dev -f training/Dockerfile training
docker run --rm -v $PWD:/work -w /work -v ~/data/projectpilot:/data projectpilot-train:dev sh -c '
  python training/prepare_arxiv.py --raw /data/raw/arxiv --taxonomy /data/raw/arxiv_taxonomy/taxonomy.html --out /data/processed/arxiv
  for s in val test train; do python training/embed.py --input /data/processed/arxiv/$s.parquet --out /data/emb/arxiv/$s --threads 1 --parallel 32; done
  python training/tfidf_features.py --data /data/processed/arxiv --out /data/tfidf/arxiv
  python training/train_classifier.py --config training/configs/research_area.json'
```

## Bring your own key, and demo mode

Northstar never spends the owner's API key on visitors. Each user brings their own key, and everyone can explore
without one.

- **Try it in one click, no sign-up.** With `PUBLIC_DEMO=true` (on in production) the landing page's "Try the demo,
  no sign-up" button and the sign-in page open a **read-only demo** as a student or a faculty member
  (`POST /api/demo/session`, rate-limited per IP; no password exists for these accounts and none is in the web
  app). The demo project is a real one: its scope, datasets, papers, plan, review, check-in, chat and the eight
  agent runs with every step were written by the agents on Claude (`backend/app/demo/workspace.json`, exported
  with `backend/scripts/export_demo_workspace.py`; dates move so it always started yesterday). The server refuses
  every write by a demo account with a friendly 403, the app disables those buttons and says why, the agent
  buttons replay recorded runs (no model is ever called, nothing is charged) and the trained classifiers run
  live. Demo accounts only ever see the demo project, also in the faculty view.

- **Bring your own key (optional).** Right after sign-up (and on sign-in until you save or skip it), and at any
  time in Settings, you can add a key for **Anthropic (Claude)**, **OpenAI** or **Google Gemini**. Each provider
  has step-by-step instructions for getting a key. You pick a model from an allow-list that shows list prices,
  and those prices drive the spend display. The key is checked with a one-token generation on the chosen
  model, then encrypted at rest with Fernet under `KEY_ENCRYPTION_SECRET`, a server environment variable. It is
  never logged and never sent back to the browser: only the provider, the model and the last 4 characters are.
  You can delete it at any time, and deleting your account deletes it. Your runs use only your key.
- **One runtime, three providers.** `AgentRuntime` speaks the Anthropic Messages shape. The OpenAI and Gemini
  clients (`backend/app/agents/providers/`) take the same request and use the official SDKs (`openai`,
  `google-genai`). They map our tool schemas to function tools and tool calls and results both ways, map
  streaming to the same SSE events, and report token usage in the same terms, so traces and spend work the same.
  Gemini's thought signatures are sent back with each tool call. Claude-only features (prompt-caching hints,
  adaptive thinking, effort, refusal fallbacks) are dropped cleanly for the other two, which cache long prompts by
  themselves. Anthropic stays the reference implementation.
- **Demo mode (no key).** Every agent button still works. The answer is a **recorded real run** of the same agent
  on Claude (`backend/app/demo/recordings.json`: 8 runs on a sample project, $1.41 of real spend when recorded),
  streamed as the same events and clearly labelled "Recorded run" with the original question, model, date and
  cost. Nothing is fabricated and nothing is written to your project. The trained models, search, the reranker
  and the rest of the ML layer stay live. With no user key the server never falls back to an owner key.

## Run locally

```bash
cp .env.example .env          # set KEY_ENCRYPTION_SECRET to 32+ random characters
docker compose up --build     # API on http://localhost:8000
cd frontend && npm ci && npm run dev   # web app on http://localhost:3000
```

Tests: `docker compose run --rm api pytest -q`

Demo workspace: with `SEED_DEMO=true` an empty database gets the demo accounts and only the inputs a team
would type (project idea, checklist and a midterm report). Every output (scope, datasets, plan, review,
check-in) is produced once by the real agents and ML with a hard spend cap; it refuses `LLM_FAKE`:

```bash
docker compose run --rm api python -m app.cli demo-run --max-usd 2.00
```

The cap is checked before every model call against that call's worst-case reservation (its full output
allowance), so a tight cap can stop a long step such as the review; `--max-tokens` lowers the per-call
allowance. A database seeded by an older version (hand-typed review, scope and plan) is refused: recreate it.

## AI/ML components

Northstar has two AI layers:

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

- The landing particle engine in `frontend/src/features/particles/` is an original WebGL2 implementation.
- The direction-aware cube cards in the How it works section follow Noel Delgado's "Direction Aware 3D Cube Animation"
  technique (CodePen, MIT), written from scratch for React in `frontend/src/components/landing/sections/cube-card.tsx`.
- The screenshot ring in the See it work section follows the GSAP 3D carousel pattern (drag with inertia,
  snapping to a panel), built on [GSAP](https://gsap.com) with Draggable and InertiaPlugin, installed from npm under the GSAP
  standard licence and bundled with the app (no CDN). The screenshots are original, taken from the app on demo data.
- Wordmark type: [Unbounded](https://github.com/googlefonts/unbounded) ExtraBold by The Unbounded Project Authors, SIL Open Font License 1.1, self-hosted
  from `frontend/src/fonts/` as a Latin subset of the 800 instance (licence text in `frontend/src/fonts/OFL-Unbounded.txt`).
- Interface and heading type: [Funnel Display](https://github.com/Dicotype/Funnel) by Dicotype (NORD ID, Kristian Möller),
  SIL Open Font License 1.1, self-hosted from `frontend/src/fonts/` (licence text in `frontend/src/fonts/OFL-FunnelDisplay.txt`).
