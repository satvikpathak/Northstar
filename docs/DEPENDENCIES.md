# ProjectPilot - Dependencies, licences and hosting

This document lists every model, external API, dataset source and key library ProjectPilot uses, with
licences and terms, and the hosting the system needs. Figures marked *measured* were measured on the
development machine on 16 Dec 2026; figures marked *estimate* are calculations with the assumptions stated.
Provider terms and limits were read from the providers' own pages on 16 Dec 2026 and can change.

## 1. Models

| Model | Where it runs | What it does in ProjectPilot | Licence / terms | Link |
|---|---|---|---|---|
| Claude Opus 5.5 (`claude-opus-5-5`) | Anthropic Messages API (hosted) | Default model for all five agents: mentor, scope, datasets, planner, reviewer | Commercial API, Anthropic usage policies and commercial terms | https://platform.claude.com/docs/en/about-claude/pricing |
| Claude Sonnet 5.5 / Haiku 5.5 | Anthropic Messages API (hosted) | Optional per-agent choice on the Admin page (cheaper) | Same as above | same |
| BAAI/bge-small-en-v1.5 (33M parameters, 384-dim) | Locally, on CPU, inside the API process (ONNX Runtime via fastembed) | Embeddings for the hybrid reranker, novelty score, similar-project detection, evidence retrieval and the checklist pre-classifier | MIT (model card tag `license:mit`) | https://huggingface.co/BAAI/bge-small-en-v1.5 |
| Qdrant/bge-small-en-v1.5-onnx-Q | Same file set, downloaded by fastembed | ONNX export of the model above that fastembed loads | MIT (model card tag `license:mit`) | https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q |

The licences above were checked through the Hugging Face model API (`/api/models/<id>`) on 16 Dec 2026.

**Why this split.** The LLM agents need open-ended reasoning, planning and writing, which a hosted frontier
model does best. Everything that must be cheap, fast, deterministic and measurable runs on a small open-source
model the project owns: ranking, similarity, retrieval and the checklist prior run in milliseconds on a CPU,
cost nothing per call, keep student submissions on our own server, and are evaluated on gold sets
(see section 6). bge-small was chosen because it is MIT-licensed, small enough for a 1-2 vCPU server, and
runs through ONNX Runtime without PyTorch or a GPU. The model is baked into the Docker image at build time
(`backend/Dockerfile`), so the API never downloads it at runtime.

## 2. External APIs

| API | What ProjectPilot calls | Auth | Limits (provider docs, 16 Dec 2026) | Terms note |
|---|---|---|---|---|
| Anthropic Messages API | `messages.stream` with tools, for every agent run | `ANTHROPIC_API_KEY` (required for agents; without it runs fail fast, or use `LLM_FAKE=1` for tests) | Per usage tier, per model class: requests/min, input tokens/min, output tokens/min. Start tier example for Opus 5.5: 4,000 RPM, 2,000,000 ITPM, 400,000 OTPM. Cache reads do not count toward ITPM. | No free tier or free credits. Usage policies apply. |
| Hugging Face Hub API | `GET /api/datasets?search=...&full=true` (dataset search), `GET /datasets/<id>/raw/main/README.md` (dataset cards); fastembed model download at image build | Optional `HF_TOKEN` | Per 5-minute window (API / resolvers / pages): anonymous 500 / 3,000 / 100 per IP; free account 1,000 / 5,000 / 200. HTTP 429 when exceeded. | Each dataset has its own licence, which the Dataset Scout records and flags |
| OpenAlex | `GET https://api.openalex.org/works?search=...` (paper search with abstracts and citation counts) | None (optional free key) | No key: $0.10/day budget per IP, 10 requests/s; free key: $1/day, 30 requests/s | Data is CC0 |
| arXiv API | `GET https://export.arxiv.org/api/query` (recent preprints) | None | At most one request every 3 seconds, one connection at a time (the tool retries once after 3 s on 429) | Metadata is CC0 1.0; paper contents keep their authors' licences |
| GitHub REST API | `GET https://api.github.com/repos/...` (repository, languages, contents, commits, workflows) for GitHub submissions | Optional `GITHUB_TOKEN` | 60 requests/hour per IP without a token; 5,000/hour with a personal access token; secondary limits (100 concurrent requests) | GitHub Terms of Service |
| Arbitrary web pages | `HEAD`/`GET` to verify dataset links (`verify_url`), with private-address blocking | None | n/a | Only the status code and title are kept |

The ML layer (section 1, bge-small) calls no external API at run time.

## 3. Dataset sources

ProjectPilot trains nothing on student data. The only datasets in the repository are the evaluation gold sets
in `evals/gold/`:

| File | Source | What is stored | Licence |
|---|---|---|---|
| `reranker.json` | 16 Hugging Face Hub dataset searches and 8 OpenAlex searches run by `evals/fetch_candidates.py` on 16 Dec 2026 | For 125 candidates: id, title, URL, the first 700 characters of the card description or abstract, licence tag, downloads or citation count, year; plus our own relevance label and reason | OpenAlex metadata: CC0. Hub metadata: each dataset's licence is recorded per candidate (`license` field, from the Hub tags; many say `unknown`). Only short descriptive excerpts are stored, no dataset content. Labels: written by the project team. |
| `submissions.json` | Written by the project team | 6 synthetic student reports with checklist labels | Our own work |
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

**What that means for a deployment.**
- **API server:** 1-2 vCPU and 1 GB RAM. The whole API container used 388 MiB (*measured* with
  `docker stats` after the end-to-end test suite had run several times with the model loaded), so 1 GB leaves
  headroom for request spikes. No GPU is needed anywhere.
- **Database:** PostgreSQL 16 (SQLite works for a single-process demo). Embeddings are float32 BLOBs
  (384 x 4 = 1.5 KB per item or chunk).
- **Vector search:** exact cosine top-k in numpy over one project's vectors (tens of datasets/papers, at most
  a few hundred chunks per submission) takes well under a millisecond. Similar-project detection compares all
  projects pairwise: fine for hundreds of projects; at roughly 10x that (thousands of projects, or millions of
  chunks) switch to the `pgvector` extension with an HNSW index on the `embedding.vector` column, which keeps
  the same table layout.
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
`/evals`). Headline numbers from the committed run:

- Reranker, 8 ideas / 125 real candidates: nDCG@5 0.96 for the hybrid (0.9596 with the weights chosen by
  leave-one-idea-out cross-validation), against 0.94 embeddings only, 0.86 BM25 only, 0.64 popularity only and
  0.66 random order.
- Evidence retrieval (60-word chunks): Recall@3 0.96 against 0.54 by chance.
- Checklist pre-classifier: 0.64 accuracy / 0.63 macro-F1 with leave-one-report-out, against 0.42 / 0.20 for
  the majority class.
- The LLM reviewer agreement run needs `ANTHROPIC_API_KEY` and was not run.
