# backend/app/trained_models - our two trained neural networks (inference only)

- Model A `research_area`: project text -> arXiv categories (146 labels, hidden sizes [1024, 512]).
- Model B `task_types`: project text -> Hugging Face dataset task types (50 labels, hidden sizes [512, 256]).
- Both are wide & deep: an MLP on BAAI/bge-small-en-v1.5 embeddings (384 numbers), plus a linear layer on the TF-IDF
  word features of the text (200,000 word and two-word terms, fitted on the training split). Training code: `training/`.

## Where the weights come from (`find_models_dir` in `service.py`, first match wins)

1. `TRAINED_MODELS_DIR` (`trained_models_dir` in `config.py`), if set.
2. `/opt/trained` (the Docker image copies `training/artifacts` there).
3. `training/artifacts` in a repository checkout.

Each model folder in the image holds `head.json` (labels, hidden sizes, threshold, temperature, the "wide" entry), `model.safetensors`
(the MLP), `summary.json` (curves and test metrics for the UI) and the word part: `wide_int8.npy` + `wide_scale.npy`
(term weights as int8 with one scale per term, memory-mapped), `idf.npy`, `settings.json` (TF-IDF settings),
`vocabulary_hash.npy` + `vocabulary_ids.npy` (the vocabulary as sorted 64-bit hashes). About 52.6 MB for both models.
A checkout also has `vocabulary.json` and `export_check.json`; the root `.dockerignore` keeps them out of the image. A missing or broken model is reported as unavailable; the rest of the API keeps working.

## Forward pass (`head.py` and `tfidf.py`, numpy only, no PyTorch)

For each hidden layer: `x = x @ W.T + b`, then LayerNorm, then GELU (Dropout is skipped at inference).
Last layer: `logits = x @ W.T + b`. Then the wide part adds, for every term in the text, its TF-IDF value times
that term's weight row (`tfidf.py` reimplements scikit-learn's TfidfVectorizer for these settings; the export
check on the test split, `export_check.json`, agrees with the training model on top-1 for 99.9% of texts). Probability =
`sigmoid(logits / temperature)`. `load_safetensors()` reads the weights by hand.

- Temperature: fitted on the validation split, saved in `head.json` (1.04 for A, 1.24 for B today).
- Threshold: chosen on validation, saved in `head.json` (0.35 for A, 0.325 for B). Override: `TRAINED_MODELS_THRESHOLD_RESEARCH_AREA` / `TRAINED_MODELS_THRESHOLD_TASK_TYPES`.
- `TrainedHead.top_k()`: the top label always counts as predicted; the others only when probability >= threshold.
- `trained_models_top_k` (5) labels per call; text is cut to `trained_models_max_chars` (8000) first.

## Who uses it

- API (`backend/app/api/trained_models.py`): `POST /api/ml/research-area`, `POST /api/ml/task-types`, `GET /api/ml/trained-models` (503 when a model is not loaded).
- Agent tool `classify_project` (`backend/app/agents/tools/classify.py`), used by the scope and datasets agents.
- Frontend: `frontend/src/lib/trained.ts`.
