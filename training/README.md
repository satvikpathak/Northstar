# training - how the two trained models are made

Model A `research_area` (arXiv abstracts -> arXiv categories) and Model B `task_types` (Hugging Face dataset cards ->
task categories). Both are wide & deep (`model.py`): an MLP on frozen BAAI/bge-small-en-v1.5 embeddings plus a linear layer on TF-IDF
word features, trained jointly. Hyperparameters:
`configs/research_area.json`, `configs/task_types.json` (override with `--set key=value`). Image: `docker build -t projectpilot-train:dev -f training/Dockerfile training`.

## Reproduce (commands from each script's docstring; run from the repository root)

1. Get data (Model B only; Model A uses the arXiv metadata parquet snapshot, see `notebooks/01_data_arxiv.ipynb`):
   `python training/crawl_hf_datasets.py --out ~/data/projectpilot/raw/hf_datasets/listing.jsonl.gz`
2. Prepare: writes `train.parquet`, `val.parquet`, `test.parquet`, `labels.json`, `stats.json`
   - A: `python training/prepare_arxiv.py --raw ~/data/projectpilot/raw/arxiv --taxonomy ~/data/projectpilot/raw/arxiv_taxonomy/taxonomy.html --out ~/data/projectpilot/processed/arxiv --cap-per-primary 12000 --min-train-support 1500`
   - B: `python training/prepare_hf_tasks.py --listing ~/data/projectpilot/raw/hf_datasets/listing.jsonl.gz --out ~/data/projectpilot/processed/hf_tasks`
3. Embed each split (train, val, test) into `shard_*.npy` files:
   `python training/embed.py --input ~/data/projectpilot/processed/arxiv/train.parquet --out ~/data/projectpilot/emb/arxiv/train --threads 8 --parallel 4 --shard-size 50000`
4. Train: `python training/train_classifier.py --config training/configs/research_area.json` (B: `configs/task_types.json`).
   The configs read `data_dir` `/data/processed/<x>` and `embeddings_dir` `/data/emb/<x>`; point them elsewhere with `--set data_dir=... embeddings_dir=...`.
   Logistic-regression baseline: add `--set hidden_sizes=[] name=research_area_linear`. TF-IDF baseline: `baseline_tfidf.py`.
5. Evaluate and plot: `python training/evaluate.py --run-dir training/runs/research_area/<ts> --data <processed dir> --emb <emb dir>`
6. Export for the app: `python training/export_summary.py --run-dir training/runs/research_area/<ts> --out-dir training/artifacts/research_area --title "Research-area classifier"`
7. Optional records: `write_manifest.py --run-dir ... --source arxiv --data ...` and `write_model_card.py --run-dir ... --kind research_area --artifacts ...`.

## Where things land

- `training/runs/<name>/<UTC time>/`: `config.json`, `train_log.jsonl`, `metrics_val.json`, `metrics_test.json`, `head.json`, weights; `plots/` from `evaluate.py`.
- `training/artifacts/<model>/`: `head.json`, `model.safetensors`, `model.onnx`, `summary.json`. This is what the API loads (`backend/app/trained_models/`).

Shared helpers: `common.py` (data loading, metrics, thresholds, calibration), `config.py` (`TrainConfig`).
