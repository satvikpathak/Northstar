# Training data sources, licences and model dependencies

Facts below were checked on 2026-12-16 against each source's own page or API. Row counts come from the files
we downloaded and the `stats.json` of each prepare step; sha256 hashes of the processed splits are in each
run's `data_manifest.json`.

## Model A - research-area classifier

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

## Model B - dataset task-type predictor

| | |
|---|---|
| Dataset | Hugging Face Hub public dataset listing (metadata only) |
| URL | https://huggingface.co/api/datasets?full=true (paginated with the `Link` header, no token, within the published rate limit of 500 requests per 5 minutes) |
| Terms | Hub metadata used under the Hugging Face terms of service; every dataset keeps its own licence. We use only the listing fields (repository id, card excerpt, pretty name, `task_categories` tags), never dataset contents. |
| Crawled | 2026-12-16 11:11:59Z to 11:37:12Z, 1,187 pages, 1,186,517 datasets |
| Used for training | 275,991 declare task categories; 135,210 after cleaning, template de-duplication, an author cap and dropping validation/test cards whose template occurs in an earlier split: 108,188 train / 13,133 validation / 13,889 test, split by author; 50 task categories |

## Models and libraries the training depends on

| Dependency | Use | Licence |
|---|---|---|
| BAAI/bge-small-en-v1.5 (https://huggingface.co/BAAI/bge-small-en-v1.5) | frozen sentence encoder, 384-d | MIT |
| Qdrant/bge-small-en-v1.5-onnx-Q (https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q) | the ONNX export fastembed downloads for that model | MIT |
| fastembed 0.10.0, onnxruntime 1.32.0 | CPU embedding | Apache-2.0, MIT |
| PyTorch 2.15.0 (CPU wheel) | training the wide & deep networks | BSD-3-Clause (package metadata also lists bundled Apache-2.0, MIT and other permissive licences) |
| scikit-learn 1.10.0 | TF-IDF baseline and the TF-IDF word features of the wide part (served by our own numpy code) | BSD-3-Clause |
| anthropic 2.22.0 (Python SDK) | only the one-off head-to-head against Claude (`training/head_to_head.py`, notebook 05); the trained models do not use it | Apache-2.0 |

## Hosting and compute

Training ran in `training/Dockerfile` (CPU only) on a 96-core AMD EPYC 9655 server with no GPU, capped at 32
cores. Inference in the API is a numpy forward pass of the committed weights (MLP parts 1.4 MB and 4.0 MB; int8
word weights 10 MB and 29 MB, memory-mapped) plus the bge-small encoder; no GPU and no extra API keys are needed.
Measured API process memory with both models loaded: about 420 MiB after 100 predictions, 438 MiB in the worst
case where every word-weight page has been read (`training/measure_memory.py`; 391 MiB with the earlier MLP-only
models).
