# Northstar - Dependencies, licences and hosting

This document lists every model, external API, dataset source and key library Northstar uses, with
licences and terms, and the hosting the system needs. Figures marked *measured* were measured on the
development machine on 16 Dec 2026; figures marked *estimate* are calculations with the assumptions stated.
Provider terms and limits were read from the providers' own pages on 16 Dec 2026 and can change.

## 1. Models

| Model | Where it runs | What it does in Northstar | Licence / terms | Link |
|---|---|---|---|---|
| Claude Opus 5.5 (`claude-opus-5-5`) | Anthropic Messages API (hosted) | Default model for all five agents: mentor, scope, datasets, planner, reviewer | Commercial API, Anthropic usage policies and commercial terms | https://platform.claude.com/docs/en/about-claude/pricing |
| Claude Sonnet 5.5 / Haiku 5.5 | Anthropic Messages API (hosted) | Optional per-agent choice on the Admin page (cheaper) | Same as above | same |
| BAAI/bge-small-en-v1.5 (33M parameters, 384-dim) | Locally, on CPU, inside the API process (ONNX Runtime via fastembed) | Embeddings for the hybrid reranker, novelty score, similar-project detection, evidence retrieval and the checklist pre-classifier | MIT (model card tag `license:mit`) | https://huggingface.co/BAAI/bge-small-en-v1.5 |
| Qdrant/bge-small-en-v1.5-onnx-Q | Same file set, downloaded by fastembed | ONNX export of the model above that fastembed loads | MIT (model card tag `license:mit`) | https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q |
| Research-area classifier (ours) | Locally, numpy forward pass of a wide & deep model (MLP on bge-small embeddings + linear layer on TF-IDF words) | Predicts the arXiv research area of a project (`classify_project`, Scope page) | Our own work; trained on CC0 arXiv metadata (section 7) | `training/artifacts/research_area/` |
| Dataset task-type predictor (ours) | Same | Predicts Hugging Face task categories for a project (`classify_project`, Datasets page) | Our own work; trained on Hugging Face Hub listing metadata (section 7) | `training/artifacts/task_types/` |

The licences above were checked through the Hugging Face model API (`/api/models/<id>`) on 16 Dec 2026.

**Why this split.** The LLM agents need open-ended reasoning, planning and writing, which a hosted frontier
model does best. Everything that must be cheap, fast, deterministic and measurable runs on a small open-source
model the project owns: ranking, similarity, retrieval and the checklist prior run in milliseconds on a CPU,
cost nothing per call and are evaluated on gold sets (see section 6).

**What stays on our server and what goes to Anthropic.** The embeddings of submissions, papers, datasets and
project descriptions, the reranking, novelty, similar-project detection, evidence search and the checklist
prior are computed locally and never sent anywhere. The LLM agents are a different matter: when the reviewer
runs, the passages it reads (`read_submission`, `find_evidence`) and its checklist go to the Anthropic API as
part of the conversation, and the mentor, scope, dataset and planner agents send the project's idea, scope
and plan. So submission text does leave the server whenever an agent reads it; the local model only means
the ML scoring itself adds no further disclosure. bge-small was chosen because it is MIT-licensed, small enough for a 1-2 vCPU server, and
runs through ONNX Runtime without PyTorch or a GPU. The model is baked into the Docker image at build time
(`backend/Dockerfile`) and the API only loads it from disk: if it is missing, ML calls fail with the original
load error instead of downloading it, unless a developer sets `ML_ALLOW_MODEL_DOWNLOAD=true`.

## 2. External APIs

| API | What Northstar calls | Auth | Limits (provider docs, 16 Dec 2026) | Terms note |
|---|---|---|---|---|
| Anthropic Messages API | `messages.stream` with tools, for agent runs of users who saved a Claude key | the user's own key (OpenAI Chat Completions and the Gemini API the same way for OpenAI and Gemini keys); without a key, runs replay recordings. Earlier: `ANTHROPIC_API_KEY` (required for agents; without it runs fail fast, or use `LLM_FAKE=1` for tests) | Per usage tier, per model class: requests/min, input tokens/min, output tokens/min. Start tier example for Opus 5.5: 4,000 RPM, 2,000,000 ITPM, 400,000 OTPM. Cache reads do not count toward ITPM. | No free tier or free credits. Usage policies apply. |
| Hugging Face Hub API | `GET /api/datasets?search=...&full=true` (dataset search), `GET /datasets/<id>/raw/main/README.md` (dataset cards); fastembed model download at image build | Optional `HF_TOKEN` | Per 5-minute window (API / resolvers / pages): anonymous 500 / 3,000 / 100 per IP; free account 1,000 / 5,000 / 200. HTTP 429 when exceeded. | Each dataset has its own licence, which the Dataset Scout records and flags |
| OpenAlex | `GET https://api.openalex.org/works?search=...` (paper search with abstracts and citation counts) | None (optional free key) | No key: $0.10/day budget per IP, 10 requests/s; free key: $1/day, 30 requests/s | Data is CC0 |
| arXiv API | `GET https://export.arxiv.org/api/query` (recent preprints) | None | At most one request every 3 seconds, one connection at a time (the tool retries once after 3 s on 429) | Metadata is CC0 1.0; paper contents keep their authors' licences |
| GitHub REST API | `GET https://api.github.com/repos/...` (repository, languages, contents, commits, workflows) for GitHub submissions | Optional `GITHUB_TOKEN` | 60 requests/hour per IP without a token; 5,000/hour with a personal access token; secondary limits (100 concurrent requests) | GitHub Terms of Service |
| Arbitrary web pages | `HEAD`/`GET` to verify dataset links (`verify_url`), with private-address blocking | None | n/a | Only the status code and title are kept |

The ML layer (section 1, bge-small) calls no external API at run time.

## 3. Dataset sources

Northstar trains nothing on student data. Its two trained models are trained on public metadata only
(section 7). The evaluation gold sets of the ML layer are in `evals/gold/`:

| File | Source | What is stored | Licence |
|---|---|---|---|
| `reranker.json` | 16 Hugging Face Hub dataset searches and 8 OpenAlex searches run by `evals/fetch_candidates.py` on 16 Dec 2026, plus 31 hard negatives from 21 keyword-sharing Hub searches for a different task (`evals/fetch_hard_negatives.py`) | For 156 candidates: id, title, URL, the first 700 characters of the card description or abstract, licence tag, downloads or citation count, year; plus our own relevance label and reason. Junk card titles ("r", "c") and raw repo ids were replaced by the readable repo name (`title_source`); 30 datasets have no card text at all (`text_source`) | OpenAlex metadata: CC0. Hub metadata: each dataset's licence is recorded per candidate (`license` field, from the Hub tags; many say `unknown`). Only short descriptive excerpts are stored, no dataset content. Labels: the original 125 by the project team; the 31 hard negatives by the AI assistant during the review fix round (to be checked by the team). |
| `novelty.json` | 24 OpenAlex searches (`evals/fetch_novelty.py`, 16 Dec 2026): per idea one query for work doing the same thing and two for same-field work on a different task | 144 papers: title, URL, year, first 800 characters of the abstract; label near_duplicate (45), same_field_different (90) or drop (9) | OpenAlex metadata: CC0. Labels: by the AI assistant during the review fix round from titles and abstracts, single annotator, to be checked by the team. |
| `submissions.json` | Written by the project team | 6 synthetic student reports (213-396 words) with checklist labels. Synthetic: not real student work | Our own work |
| `similar_projects.json` | Written by the project team | 16 short project descriptions | Our own work |

Datasets the Dataset Scout suggests to students come with the licence the source states; non-commercial and
gated datasets are flagged in the rationale.

## 4. Key libraries

Versions are those installed in the `projectpilot-api:dev` image and `frontend/node_modules` on 16 Dec 2026;
licences come from the package metadata.

**Python (backend)**

| Package | Version | Licence | Use |
|---|---|---|---|
| anthropic | 2.21.0 | Apache-2.0 | Claude API client |
| fastapi | 0.168.1 | MIT | HTTP API |
| uvicorn | 0.58.0 | BSD-3-Clause | ASGI server |
| sqlmodel / pydantic / pydantic-settings | 0.0.50 / 2.14.4 / 2.16.4 | MIT | Models, validation, settings |
| psycopg (binary) | 3.3.10 | LGPL-3.0-only | Postgres driver (used unmodified, dynamically linked) |
| httpx | 0.29.0 | BSD-3-Clause | Outbound HTTP for tools |
| pypdf | 7.4.0 | BSD-3-Clause | PDF text extraction |
| python-multipart | 0.0.34 | Apache-2.0 | File uploads |
| PyJWT / bcrypt | 2.15.1 / 5.1.0 | MIT / Apache-2.0 | Auth |
| APScheduler | 3.11.3 | MIT | Weekly autonomous check-ins |
| PyYAML | 6.0.5 | MIT | Seed files |
| sse-starlette | 4.0.1 | BSD-3-Clause | Streaming agent events |
| fastembed | 0.10.0 | Apache-2.0 | Runs the embedding model |
| onnxruntime | 1.32.0 | MIT | Model inference on CPU |
| tokenizers | 0.23.3 | Apache-2.0 | Model tokenizer |
| huggingface_hub | 2.7.0 | Apache-2.0 | Model download at image build |
| numpy | 2.5.5 | BSD-3-Clause (bundled parts 0BSD, MIT, Zlib, CC0) | Vectors, cosine top-k |

BM25 is implemented in `backend/app/ml/bm25.py` (no extra dependency).

**JavaScript (frontend)**

| Package | Version | Licence |
|---|---|---|
| next | 15.5.31 | MIT |
| react | 19.3.1 | MIT |
| @tanstack/react-query | 5.108.7 | MIT |
| recharts | 3.11.3 | MIT |
| radix-ui | 1.8.4 | MIT |
| lucide-react | 1.93.0 | ISC |
| tailwindcss | 4.3.5 | MIT |
| sonner, react-markdown, remark-gfm, next-themes, clsx, tailwind-merge | see package.json | MIT |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| geist (font) | 1.10.0 | OFL-1.1 |
| @playwright/test (dev) | 1.66.0 | Apache-2.0 |

## 5. Hosting requirements

**Embedding model (measured** with `evals/bench_embedding.py` in the API image, Docker CPU limit applied,
AMD EPYC 9655 host; raw numbers in `evals/results/bench_1cpu.json` and `bench_2cpu.json`):

| | 1 vCPU | 2 vCPU |
|---|---|---|
| Model load (first use) | 0.60 s | 0.53 s |
| Process memory after load (RSS) | 273 MB | 273 MB |
| Peak memory after encoding 256 passages | 320 MB | 317 MB |
| Batch throughput (256 passages, mean 61 words) | 32 passages/s | 59 passages/s |
| Single query latency p50 / p95 | 8.9 / 10.4 ms | 5.8 / 6.9 ms |
| Model files on disk | 191.5 MB | 191.5 MB |

The API image grows from 411 MB to 831 MB with fastembed, ONNX Runtime and the model (*measured*,
`docker image inspect`).

**Small hosts (0.1 CPU / 512 MB, for example Render's free size).** There the model load took 14 s and
encoding about 0.5 s per chunk (measured by the deploy lane), so no request waits for the model for long:
- At start-up the model loads in a background thread (`ML_WARMUP`). Until it is ready, a request waits at
  most `ML_MODEL_WAIT_SECONDS` (2 s) and then falls back: `find_evidence` ranks passages by BM25 only and
  says so (`"retrieval": "bm25_only"` with a note), `get_checklist` leaves out the prior with an
  `ml_prior_note`, the insights endpoint answers 503 with `Retry-After: 5`, and an agent's dataset or paper
  save hands its rescore (with the save's inputs, such as Hub downloads) to a thread that waits for the model.
- An uploaded PDF or text submission is chunked and embedded by a background task after the upload
  response; the submission's `index_status` is `indexing` while that task is scheduled or running, then
  `indexed`, or `failed` if the model was unavailable. A text submission with no chunks and no task (for
  example uploaded before a restart) is `not_indexed`. In both of those cases the review's `find_evidence`
  indexes it when it runs. The task state is kept in the API process (the image runs one worker).
- Background work that has to wait for the model (and every upload's indexing) runs in a thread of its own,
  not in FastAPI's background task, so the request's database connection is released at once.
- ONNX Runtime uses 1 thread and batches of 4 (`ML_EMBED_THREADS`, `ML_EMBED_BATCH_SIZE`): peak memory of a
  load plus 32 passages fell from 295 to 264 MiB (*measured*, model alone). The whole app process, started
  under a 0.1 CPU / 512 MB Docker limit with the model loaded and 28 chunks encoded, peaked at 393 MiB
  (*measured* with a smoke script; encoding the 28 chunks took 18.5 s there).

**What that means for a deployment.**
- **API server:** 1-2 vCPU and 1 GB RAM. The whole API container used 388 MiB (*measured* with
  `docker stats` after the end-to-end test suite had run several times with the model loaded), so 1 GB leaves
  headroom for request spikes. No GPU is needed anywhere.
- **Database:** PostgreSQL 16 (SQLite works for a single-process demo). Embeddings are float32 BLOBs
  (384 x 4 = 1.5 KB per item or chunk).
- **Vector search:** exact cosine top-k in numpy over one project's vectors (tens of datasets/papers, at most
  a few hundred chunks per submission) takes well under a millisecond. Similar-project detection reads only
  stored project embeddings (a page view never re-embeds the cohort or writes): a student's page compares one
  project with the cohort (one matrix-vector product); the faculty view compares at most
  `ML_SIMILAR_MAX_PROJECTS` (2,000) newest projects pairwise and caches the result until a project's text
  changes. Beyond that, switch to the `pgvector` extension with an HNSW index on the `embedding.vector`
  column, which keeps the same table layout.
- **Network:** outbound HTTPS to api.anthropic.com (agents), huggingface.co, api.openalex.org,
  export.arxiv.org, api.github.com and the dataset links being verified. The embedding model needs no network
  after the image is built.
- **Frontend:** Next.js standalone server (Node 22) or any static/Node host; no special requirements.

**Estimated cost per agent run** (*estimate*, not measured: no runs against the real API were made while
writing this, because no API key was configured). Prices: Opus 5.5 $4 / M input, $20 / M output, cache reads
$0.20 / M, cache writes $5 / M (`backend/app/agents/pricing.py`, matching the pricing page).

| Run | Assumptions | Estimate |
|---|---|---|
| Reviewer (one submission) | 10 model turns; 12k input tokens per turn of which 80% are cache reads; one 12k cache write; 800 output tokens per turn | 24k x $4 + 96k x $0.20 + 12k x $5 + 8k x $20 per M = $0.096 + $0.019 + $0.060 + $0.160 = **about $0.34** |
| Dataset Scout | 15 turns; 10k input per turn, 80% cached; one 10k cache write; 600 output per turn | $0.120 + $0.024 + $0.050 + $0.180 = **about $0.37** |
| Mentor chat reply (no delegation) | 1-2 turns; 6k input and 400 output per turn, no caching | **about $0.03-0.06** |

Choosing Sonnet 5.5 halves these; Haiku 5.5 makes them about 40x cheaper. Real per-run costs are recorded in
`agentrun.cost_usd` and shown on the Admin > Usage page. The ML layer adds no per-call cost.

## 6. How the ML layer is evaluated

`evals/run_evals.py` (results in `evals/results/`, summary in `evals/results/summary.md`, shown in the app at
`/evals`). Headline numbers from the committed run, with what each one can and cannot claim:

- **Reranker**, 8 ideas / 156 real candidates (41 not relevant, including 31 hard negatives): held-out
  nDCG@5 **0.92** (weights chosen leave-one-idea-out), against 0.89 embeddings only, 0.81 BM25 only, 0.59
  popularity only and 0.52 random order. The default weights 0.70/0.20/0.10 are the best point of the weight
  sweep on this same gold set, so their own score (0.94) is in-sample and optimistic; the a-priori weights
  0.60/0.25/0.15 score 0.90 on the same set.
- **Evidence retrieval** on 6 synthetic reports (25 queries): the gold set is synthetic and small, and BM25
  alone does as well as the hybrid. At the production chunk size (150 words, chosen as the size with the
  largest Recall@1 gain over chance among 60/100/150/200/300 words) Recall@1 is 0.92 for BM25, 0.88 for the
  hybrid, 0.76 for embeddings only, against 0.46 by chance; Recall@3 is 1.0 for every method because a report
  has only 2-3 chunks. These numbers do not show that the embeddings improve retrieval; they show the
  pipeline finds the right passage on easy, keyword-rich reports.
- **Checklist pre-classifier**, 36 labels: keyword coverage alone 0.69 accuracy / 0.69 macro-F1
  (leave-one-report-out), combined similarity + coverage 0.64 / 0.63, similarity alone 0.47 / 0.47, majority
  class 0.42 / 0.20. Choosing the variant inside each fold (nested cross-validation) scores 0.67 / 0.65 and
  picked coverage in 5 of 6 folds, so coverage is shipped. The differences are 1-2 labels out of 36; the
  synthetic reports reuse the rubric's wording, which favours keyword matching. The embedding model still
  finds the passage the prior points to.
- **Novelty**, within field (45 same-task vs 90 same-field different-task real papers, 8 ideas): idea-level
  AUC 0.94, paper-level AUC 0.97; one threshold fitted leave-one-idea-out is right 81% of the time. The bands
  (Low at closeness >= 0.825, High below 0.74, Medium between) are fitted on the same 8 ideas; Medium means
  the score cannot tell. The score only knows the papers saved for the project.
- **Similar projects**, 16 hand-written descriptions: AUC 0.998, precision 1.0 and recall 0.8 at 0.78
  (threshold set on the same pairs).
- **LLM reviewer agreement** (LLM vs gold, with the ML prior hidden from the agent and shown): not run. The
  harness estimates $5.46 for both conditions with Opus 5.5, above its default $1.50 budget
  (`LLM_EVAL_MAX_USD`).

## 7. Training data of the models we trained

Facts below were checked on 2026-12-16 against each source's own page or API. Row counts come from the files
we downloaded and the `stats.json` of each prepare step; sha256 hashes of the processed splits are in each
run's `data_manifest.json`.

### Model A - research-area classifier

| | |
|---|---|
| Dataset | arXiv metadata snapshot (Cornell University / arXiv), weekly Hugging Face mirror |
| URL | https://huggingface.co/datasets/librarian-bots/arxiv-metadata-snapshot (original: https://www.kaggle.com/datasets/Cornell-University/arxiv) |
| Licence | CC0 1.0 (dataset card: `license: cc0-1.0`); no token, not gated |
| Hub revision | `c428226b689a0e17db2cd55265133b9eca15d97f` (last modified 2026-10-27) |
| Downloaded | 2026-12-16T11:11Z, 11 parquet shards, 2.7 GB, 3,224,635 papers |
| Fields used | id, title, abstract, categories, update_date (no full texts, no author data) |
| Used for training | 1,227,787 papers after cleaning and a cap of 12,000 per primary category: 1,104,964 train / 61,385 validation / 61,438 test; 146 categories |
| Category names | https://arxiv.org/category_taxonomy (names and the six official aliases, which we merge) |

### Model B - dataset task-type predictor

| | |
|---|---|
| Dataset | Hugging Face Hub public dataset listing (metadata only) |
| URL | https://huggingface.co/api/datasets?full=true (paginated with the `Link` header, no token, within the published rate limit of 500 requests per 5 minutes) |
| Terms | Hub metadata used under the Hugging Face terms of service; every dataset keeps its own licence. We use only the listing fields (repository id, card excerpt, pretty name, `task_categories` tags), never dataset contents. |
| Crawled | 2026-12-16 11:11:59Z to 11:37:12Z, 1,187 pages, 1,186,517 datasets |
| Used for training | 275,991 declare task categories; 135,210 after cleaning, template de-duplication, an author cap and dropping validation/test cards whose template occurs in an earlier split: 108,188 train / 13,133 validation / 13,889 test, split by author; 50 task categories |

### Models and libraries the training depends on

| Dependency | Use | Licence |
|---|---|---|
| BAAI/bge-small-en-v1.5 (https://huggingface.co/BAAI/bge-small-en-v1.5) | frozen sentence encoder, 384-d | MIT |
| Qdrant/bge-small-en-v1.5-onnx-Q (https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q) | the ONNX export fastembed downloads for that model | MIT |
| fastembed 0.10.0, onnxruntime 1.32.0 | CPU embedding | Apache-2.0, MIT |
| PyTorch 2.15.0 (CPU wheel) | training the wide & deep networks | BSD-3-Clause (package metadata also lists bundled Apache-2.0, MIT and other permissive licences) |
| scikit-learn 1.10.0 | TF-IDF baseline and the TF-IDF word features of the wide part (served by our own numpy code) | BSD-3-Clause |
| anthropic 2.22.0 (Python SDK) | only the one-off head-to-head against Claude (`training/head_to_head.py`, notebook 05); the trained models do not use it | Apache-2.0 |

### Hosting and compute

Training ran in `training/Dockerfile` (CPU only) on a 96-core AMD EPYC 9655 server with no GPU, capped at 32
cores. Inference in the API is a numpy forward pass of the committed weights (MLP parts 1.4 MB and 4.0 MB; int8
word weights 10 MB and 29 MB, memory-mapped) plus the bge-small encoder; no GPU and no extra API keys are needed.
Measured API process memory with both models loaded: about 420 MiB after 100 predictions, 438 MiB in the worst
case where every word-weight page has been read (`training/measure_memory.py`; 391 MiB with the earlier MLP-only
models).
