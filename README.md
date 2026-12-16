# ProjectPilot

**An autonomous, multi-agent mentor for academic projects.** ProjectPilot helps a student team refine its
project scope, find datasets and prior work, plan milestones against the real deadline, and review submitted
progress against a checklist that faculty can customise. A scheduler checks in on every project by itself and
flags teams that are falling behind.

> Final-year project, Neural Networks & Deep Learning (P29: Agentic AI Applications - Autonomous Academic
> Project Mentor). Satvik Pathak (CO23358) and Shivam Vats (CO23361).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design.

## Models we trained

Besides the agents, ProjectPilot runs two neural networks that we trained ourselves on large public datasets. Both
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
| Our previous model, MLP only (micro-F1 / P@1) | 0.6371 / 0.7531 | 0.6226 / 0.6965 |

Both models beat every baseline on all four test metrics, and every paired-bootstrap 95% interval (1,000 resamples
of the test set, `training/compare.py`) is above zero. Against the strongest baseline, TF-IDF + linear: Model A
micro-F1 +0.0363 [+0.0345, +0.0380], precision@1 +0.0327 [+0.0302, +0.0353]; Model B micro-F1 +0.0068
[+0.0031, +0.0107], precision@1 +0.0081 [+0.0035, +0.0128]. Our first models (the MLP alone) lost to TF-IDF on
Model B and only tied it on precision@1 for Model A; the word part fixed that.

**Head-to-head with Claude (notebook 05).** On 300 held-out arXiv test papers (stratified, fixed seed), Claude
(`claude-opus-5-5`, zero-shot, the 146 categories in the prompt) is more accurate than Model A: precision@1 0.820
vs 0.737 (difference -0.083, 95% CI -0.127 to -0.040), precision@3 0.471 vs 0.449. Model A answers in 0.11 s on one
CPU against 1.1 s, costs nothing per request (Claude: about $2.64 per 1,000 papers) and keeps the text on our
server. The one Claude run cost $0.79.

- Notebooks (executed, with outputs): [01 data](notebooks/01_data_arxiv.ipynb),
  [02 training Model A](notebooks/02_train_research_area_classifier.ipynb),
  [03 Model B](notebooks/03_dataset_task_predictor.ipynb),
  [04 evaluation and error analysis](notebooks/04_evaluation_and_error_analysis.ipynb),
  [05 head-to-head with Claude](notebooks/05_head_to_head_vs_claude.ipynb)
- Model cards: [Model A](training/runs/research_area/20261216T173124Z/MODEL_CARD.md),
  [Model B](training/runs/task_types/20261216T165345Z/MODEL_CARD.md)
- Data sources and licences: [training/DATA_SOURCES.md](training/DATA_SOURCES.md)
- Weights: `training/artifacts/` (MLP part as safetensors; word weights as int8 with one scale per word, 10 MB and
  29 MB; the served copy matches the trained model on top-1 for 99.9% of test examples, see `export_check.json`)
- In the app: `POST /api/ml/research-area`, `POST /api/ml/task-types`, the `classify_project` agent tool (Scope
  Refiner and Dataset Scout), predictions on the Scope and Datasets pages, and the "Models we trained" page.

Reproduce (in the training image, data under `~/data/projectpilot`):

```bash
docker build -t projectpilot-train:dev -f training/Dockerfile training
docker run --rm -v $PWD:/work -w /work -v ~/data/projectpilot:/data projectpilot-train:dev sh -c '
  python training/prepare_arxiv.py --raw /data/raw/arxiv --taxonomy /data/raw/arxiv_taxonomy/taxonomy.html --out /data/processed/arxiv
  for s in val test train; do python training/embed.py --input /data/processed/arxiv/$s.parquet --out /data/emb/arxiv/$s --threads 1 --parallel 32; done
  python training/tfidf_features.py --data /data/processed/arxiv --out /data/tfidf/arxiv
  python training/train_classifier.py --config training/configs/research_area.json'
```

## Run locally

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY
docker compose up --build     # API on http://localhost:8000
```

Tests: `docker compose run --rm api pytest -q`
