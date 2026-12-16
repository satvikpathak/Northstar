# Model B - dataset task-type predictor (Hugging Face task categories)

Run: `training/runs/task_types/20261216T123455Z`

## Intended use

Predict which Hugging Face task categories a project needs, so ProjectPilot's dataset scout can search the Hub with the right task filters and rank candidate datasets by task match. Advisory only.

Not for grading, admission or any decision about a person.

## Model

- Input encoder (frozen, not trained by us): `BAAI/bge-small-en-v1.5` (MIT licence), 384-d L2-normalised sentence embeddings via fastembed ONNX.
- Trained head (ours): MLP 384 -> 2048 -> 50 (Linear, LayerNorm, GELU, dropout 0.5), 895,026 parameters (`training/model.py`).
- Loss: BCEWithLogitsLoss with pos_weight (pos_weight = sqrt(neg/pos), range [1.6319595575332642, 10.0]). Optimiser: AdamW, lr 0.002, weight decay 0.05, batch 256, linear warm-up + cosine decay, early stopping (patience 6) on validation micro-F1.
- Best epoch 52 of 58 run; training wall time 8.6 min on AMD EPYC 9655 96-Core Processor (CPU only, 12 threads, torch 2.15.0+cpu).
- Decision threshold 0.525 and temperature 1.648, both chosen on validation; at least the top-1 label is always returned.

## Data

- Source: Hugging Face Hub public dataset listing (metadata only) - https://huggingface.co/api/datasets?full=true
- Licence: Hub metadata used under the Hugging Face terms of service; each card keeps its own licence. We use only the listing fields (id, card excerpt, task tags), not dataset contents.
- Fields used: id, description (card excerpt), cardData.pretty_name, tags: task_categories
- train: 108,188 rows, sha256 `68b0a6807d5e2babbc086f2ded69db59aa6775fc8bb59465ea398bb6e18591c3`
- val: 15,229 rows, sha256 `c40a14b44a1fea9cbf12942d554c9cd4515c98e770692f8a6e26ccb2d4a2e9c7`
- test: 16,140 rows, sha256 `8af07c6f65461e1930344f8c7dec5474ccaec11887bacf7d24db2637cc597cfb`
- Processing and split details: `data_manifest.json` in the run folder.

## Test results

Held-out test split, 16,140 samples, 50 labels.

| model | micro-F1 | macro-F1 | precision@1 | precision@3 |
|---|---|---|---|---|
| Neural MLP head (ours) | 0.6608 | 0.5002 | 0.7297 | 0.3592 |
| Logistic regression (same embeddings) | 0.5873 | 0.3469 | 0.6727 | 0.3394 |
| TF-IDF + linear (no NN) | 0.7063 | 0.4727 | 0.7795 | 0.3693 |

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on micro-F1 (0.7063 vs 0.6608).

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on precision@1 (0.7795 vs 0.7297).

Note: the baseline 'TF-IDF + linear (no NN)' scores higher than our model on precision@3 (0.3693 vs 0.3592).

Hyperparameters were chosen by a small sweep (highest validation micro-F1; test metrics were not used):

| run | hidden | dropout | weight decay | lr | pos_weight cap | val micro-F1 |
|---|---|---|---|---|---|---|
| `training/runs/task_types_sweep_base/20261216T120937Z` | [512, 256] | 0.3 | 0.0001 | 0.002 | 10.0 | 0.6282 |
| `training/runs/task_types_sweep_a/20261216T121302Z` | [512, 256] | 0.5 | 0.01 | 0.002 | 10.0 | 0.6143 |
| `training/runs/task_types_sweep_b/20261216T121434Z` | [1024, 512] | 0.5 | 0.01 | 0.001 | 10.0 | 0.6436 |
| `training/runs/task_types_sweep_c/20261216T122136Z` | [512, 256] | 0.5 | 0.0001 | 0.002 | 0 | 0.6415 |
| `training/runs/task_types_sweep_d/20261216T122518Z` | [2048] | 0.5 | 0.05 | 0.002 | 10.0 | 0.6581 |

Calibration (expected calibration error over all sample x label probabilities): raw 0.0095, after temperature scaling 0.0086.

Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.

## Limitations

- Labels are the task categories uploaders declared; many cards declare too few or loosely chosen tasks, which caps the reachable scores.
- Trained on dataset descriptions, used on project descriptions: a domain shift.
- Rare tasks (around 100-300 training datasets) score far lower than common ones; see the per-label table.
- The split is by author, so scores reflect new uploaders; near-duplicate templated cards were capped.

## Weights

- `model.safetensors`: 3,580,592 bytes, sha256 `fe33dce3b3d4890b3f7133ed8cb3fc31bae379c8a28bc705adb2b1b2f8cedabf`
- `model.pt`: 3,582,653 bytes, sha256 `4be257d00fac22d3fe13b2f09addacd52508f95d7e944d5fad95bbfb5193bdff`
- `model.onnx`: 3,582,293 bytes, sha256 `83fc68837dc70066825579d68f24adc8b674213fae52bb403f1757a33f32d85d`

## Licence

Our trained head weights are part of this repository and follow its terms. The input encoder BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.
