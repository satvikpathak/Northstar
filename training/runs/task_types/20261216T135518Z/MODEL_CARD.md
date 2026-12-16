# Model B - dataset task-type predictor (Hugging Face task categories)

Run: `training/runs/task_types/20261216T135518Z`

## Intended use

Predict which Hugging Face task categories a project needs, so ProjectPilot's dataset scout can search the Hub with the right task filters and rank candidate datasets by task match. Advisory only.

Not for grading, admission or any decision about a person.

## Model

- Input encoder (frozen, not trained by us): `BAAI/bge-small-en-v1.5` (MIT licence), 384-d L2-normalised sentence embeddings via fastembed ONNX.
- Trained head (ours): MLP 384 -> 512 -> 256 -> 50 (Linear, LayerNorm, GELU, dropout 0.5), 342,834 parameters (`training/model.py`).
- Loss: BCEWithLogitsLoss (pos_weight = sqrt(neg/pos), range None). Optimiser: AdamW, lr 0.002, weight decay 0.0001, batch 256, linear warm-up + cosine decay, early stopping (patience 6) on validation micro-F1.
- Best epoch 34 of 40 run; training wall time 1.3 min on AMD EPYC 9655 96-Core Processor (CPU only, 16 threads, torch 2.15.0+cpu).
- Decision threshold 0.4 and temperature 1.349, both chosen on validation; at least the top-1 label is always returned.

## Data

- Source: Hugging Face Hub public dataset listing (metadata only) - https://huggingface.co/api/datasets?full=true
- Licence: Hub metadata used under the Hugging Face terms of service; each card keeps its own licence. We use only the listing fields (id, card excerpt, task tags), not dataset contents.
- Fields used: id, description (card excerpt), cardData.pretty_name, tags: task_categories
- train: 108,188 rows, sha256 `68b0a6807d5e2babbc086f2ded69db59aa6775fc8bb59465ea398bb6e18591c3`
- val: 13,133 rows, sha256 `c13e435f5f4cec6824182ee9da3122e84b813c07e4b227853baa6b3d4ba20b58`
- test: 13,889 rows, sha256 `034baa49c9b62c3b36cdb500d3eb683b658a48efe269ecffa7726840e6d3a7bc`
- Processing and split details: `data_manifest.json` in the run folder.

## Test results

Held-out test split, 13,889 samples, 50 labels.

| model | micro-F1 | macro-F1 | precision@1 | precision@3 |
|---|---|---|---|---|
| Neural MLP head (ours) | 0.6226 | 0.3770 | 0.6965 | 0.3516 |
| Logistic regression (same embeddings) | 0.5667 | 0.3270 | 0.6461 | 0.3349 |
| TF-IDF + linear (no NN) | 0.6665 | 0.3883 | 0.7463 | 0.3593 |

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on micro-F1 (0.6665 vs 0.6226).

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on macro-F1 (0.3883 vs 0.3770).

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on precision@1 (0.7463 vs 0.6965).

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on precision@3 (0.3593 vs 0.3516).

Hyperparameters were chosen by a small sweep (highest validation micro-F1; test metrics were not used):

| run | hidden | dropout | weight decay | lr | pos_weight cap | val micro-F1 |
|---|---|---|---|---|---|---|
| `training/runs/task_types_sweep_base/20261216T135013Z` | [512, 256] | 0.3 | 0.0001 | 0.002 | 10.0 | 0.5850 |
| `training/runs/task_types_sweep_a/20261216T135056Z` | [512, 256] | 0.5 | 0.01 | 0.002 | 10.0 | 0.5830 |
| `training/runs/task_types_sweep_b/20261216T135013Z` | [1024, 512] | 0.5 | 0.01 | 0.001 | 10.0 | 0.5966 |
| `training/runs/task_types_sweep_c/20261216T135129Z` | [512, 256] | 0.5 | 0.0001 | 0.002 | 0 | 0.6084 |
| `training/runs/task_types_sweep_d/20261216T135134Z` | [2048] | 0.5 | 0.05 | 0.002 | 10.0 | 0.5993 |

Calibration (expected calibration error over all sample x label probabilities): raw 0.0055, after temperature scaling 0.0054.

Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.

## Limitations

- Labels are the task categories uploaders declared; many cards declare too few or loosely chosen tasks, which caps the reachable scores.
- Trained on dataset descriptions, used on project descriptions: a domain shift.
- Rare tasks (around 100-300 training datasets) score far lower than common ones; see the per-label table.
- The split is by author, so scores reflect new uploaders. Near-duplicate templated cards were capped, and validation/test cards whose template also occurs in an earlier split were dropped.

## Weights

- `model.safetensors`: 1,372,136 bytes, sha256 `3e9bacf716dab6efb045a566ab80e9ae71037e7ac72298b902e73b6dca8f421a`
- `model.pt`: 1,374,693 bytes, sha256 `67522010a5d4f944a74978e3efff9b4f78ea6dbd0c58ee010e817011c1fe1f00`
- `model.onnx`: 1,375,153 bytes, sha256 `e3dce78b34f3dca8f8671783e726c193989beac59431bc4392ab60b28e198853`

## Licence

Our trained head weights are part of this repository and follow its terms. The input encoder BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.
