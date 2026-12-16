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
are MLP heads (`training/model.py`) on frozen BAAI/bge-small-en-v1.5 sentence embeddings, trained in PyTorch on
CPU. Every number below comes from the committed run files.

| | Model A: research-area classifier | Model B: dataset task-type predictor |
|---|---|---|
| Predicts | arXiv categories of a project idea (146 labels, multi-label) | Hugging Face task categories a project needs (50 labels) |
| Data | arXiv metadata snapshot, CC0 (3.22M papers downloaded) | Hugging Face Hub dataset listing (1.19M datasets crawled) |
| Train / val / test | 1,104,964 / 61,385 / 61,438 papers | 108,188 / 15,229 / 16,140 dataset cards (split by author) |
| Network | 384 → 1024 → 512 → 146, 997,010 parameters | 384 → 2048 → 50, 895,026 parameters |
| Training | 28 epochs (best 24), 14.1 min on 32 CPU cores | 58 epochs (best 52), 8.6 min on 12 CPU cores |
| Test micro-F1 / macro-F1 | **0.6371 / 0.6139** | **0.6608 / 0.5002** |
| Test precision@1 | 0.7531 | 0.7297 |
| Primary category in top-3 | 0.8802 | - |
| Logistic regression, same embeddings (micro-F1) | 0.5849 | 0.5873 |
| TF-IDF + linear, no neural network (micro-F1) | 0.6281 (full train), 0.6185 (300k subset) | 0.7063 |

Model A beats every baseline on micro-F1 (+0.0091 over the full-data TF-IDF model, paired-bootstrap 95% CI
+0.0073 to +0.0118) and is level with that model on precision@1. On Model B the TF-IDF word model scores higher on
micro-F1 and precision@1, while our network is better on macro-F1 (rare task types); see the model card.

- Notebooks (executed, with outputs): [01 data](notebooks/01_data_arxiv.ipynb),
  [02 training Model A](notebooks/02_train_research_area_classifier.ipynb),
  [03 Model B](notebooks/03_dataset_task_predictor.ipynb),
  [04 evaluation and error analysis](notebooks/04_evaluation_and_error_analysis.ipynb)
- Model cards: [Model A](training/runs/research_area/20261216T130918Z/MODEL_CARD.md),
  [Model B](training/runs/task_types/20261216T123455Z/MODEL_CARD.md)
- Data sources and licences: [training/DATA_SOURCES.md](training/DATA_SOURCES.md)
- Weights (safetensors + ONNX, about 4 MB each): `training/artifacts/`
- In the app: `POST /api/ml/research-area`, `POST /api/ml/task-types`, the `classify_project` agent tool (Scope
  Refiner and Dataset Scout), predictions on the Scope and Datasets pages, and the "Models we trained" page.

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
