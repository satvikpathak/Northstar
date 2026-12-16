# notebooks - the story of the two trained models

Each notebook computes its numbers from the files on disk when it runs (data, run folders in `training/runs/`,
weights in `training/artifacts/`). The heavy work is done by the scripts in `training/` (see `training/README.md`).

| Notebook | What it shows |
|---|---|
| `01_data_arxiv.ipynb` | Data for Model A: the arXiv metadata snapshot (source, CC0 licence, row count, raw records), cleaning and de-duplication (from the `stats.json` that `prepare_arxiv.py` writes), the processed splits and label set, and the sentence embeddings. |
| `02_train_research_area_classifier.ipynb` | Model A training: the config file, the network (`training/model.py`), a short training run live in the notebook, the full script run on 1.1M papers, test results on 61,438 held-out papers, and predictions on project ideas. |
| `03_dataset_task_predictor.ipynb` | Model B: the Hugging Face Hub crawl, cleaning and the author-grouped split (no author in two splits), the training run and how hyperparameters were chosen, test results on unseen authors, predicted task types and dataset ranking. |
| `04_evaluation_and_error_analysis.ipynb` | Both models on their test splits: paired bootstrap against the baselines, threshold sensitivity, calibration, confusion between areas, F1 against training support, confident mistakes. |

Order to read them: 01 -> 02 -> 03 -> 04.

Where the code they call lives:
- Network: `training/model.py`. Training loop: `training/train_classifier.py`. Hyperparameters: `training/configs/*.json`.
- Inference used by the app: `backend/app/trained_models/head.py` (numpy, same layers).
