# Model B - dataset task-type predictor (Hugging Face task categories)

Run: `training/runs/task_types/20261216T165345Z`

## Intended use

Predict which Hugging Face task categories a project needs, so ProjectPilot's dataset scout can search the Hub with the right task filters and rank candidate datasets by task match. Advisory only.

Not for grading, admission or any decision about a person.

## Model

- Input encoder (frozen, not trained by us): `BAAI/bge-small-en-v1.5` (MIT licence), 384-d L2-normalised sentence embeddings via fastembed ONNX.
- Deep part (ours): MLP 384 -> 512 -> 256 -> 50 (Linear, LayerNorm, GELU, dropout 0.5) (`training/model.py`).
- Wide part (ours): one linear layer on the TF-IDF vector of the same text (word 1-2 grams, 200,000 terms, vocabulary and IDF fitted on the training split only, sublinear tf, l2 norm, min_df 3; `training/tfidf_features.py`). Its logits are added to the MLP's and both parts are trained together (`WideDeepClassifier`). Word weights use SparseAdam, lr 0.005.
- Served copy: the word weights are stored as int8 with one scale per term (largest rounding error 0.04); see `export_check.json` for the served model's test scores.
- 10,342,834 trained parameters in total.
- Loss: BCEWithLogitsLoss (no class weighting). Optimiser: AdamW (MLP) + SparseAdam (word weights), lr 0.002, weight decay 0.0001, batch 256, linear warm-up + cosine decay, early stopping (patience 6) on validation micro-F1.
- Best epoch 17 of 23 run; training wall time 1.8 min on AMD EPYC 9655 96-Core Processor (CPU only, 16 threads, torch 2.15.0+cpu).
- Decision threshold 0.325 and temperature 1.245, both chosen on validation; at least the top-1 label is always returned.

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
| Wide & deep network (ours) | 0.6733 | 0.4271 | 0.7543 | 0.3635 |
| TF-IDF + linear (no NN) | 0.6665 | 0.3883 | 0.7463 | 0.3593 |
| Logistic regression (same embeddings) | 0.5667 | 0.3270 | 0.6461 | 0.3349 |
| MLP only (previous model) | 0.6226 | 0.3770 | 0.6965 | 0.3516 |

Paired bootstrap over the test samples (1000 draws): our model minus each baseline, with the 95% confidence interval (`comparison_ci.json`, `training/compare.py`).

| baseline | micro-F1 | macro-F1 | precision@1 | precision@3 |
|---|---|---|---|---|
| TF-IDF + linear (no NN) | +0.0068 [+0.0031, +0.0107] | +0.0388 [+0.0271, +0.0508] | +0.0081 [+0.0035, +0.0128] | +0.0043 [+0.0025, +0.0061] |
| Logistic regression (same embeddings) | +0.1065 [+0.1007, +0.1123] | +0.1001 [+0.0841, +0.1147] | +0.1083 [+0.1014, +0.1153] | +0.0287 [+0.0262, +0.0311] |
| MLP only, no word features (previous model) | +0.0507 [+0.0459, +0.0555] | +0.0500 [+0.0362, +0.0627] | +0.0577 [+0.0514, +0.0637] | +0.0119 [+0.0097, +0.0141] |

Hyperparameters were chosen by a small sweep (highest validation micro-F1; test metrics were not used):

| run | word features | hidden | dropout | weight decay | lr | word lr | pos_weight cap | val micro-F1 | val P@1 |
|---|---|---|---|---|---|---|---|---|---|
| `training/runs/task_types_sweep_base/20261216T135013Z` | no | [512, 256] | 0.3 | 0.0001 | 0.002 | - | 10.0 | 0.5850 | 0.6833 |
| `training/runs/task_types_sweep_a/20261216T135056Z` | no | [512, 256] | 0.5 | 0.01 | 0.002 | - | 10.0 | 0.5830 | 0.6899 |
| `training/runs/task_types_sweep_b/20261216T135013Z` | no | [1024, 512] | 0.5 | 0.01 | 0.001 | - | 10.0 | 0.5966 | 0.6947 |
| `training/runs/task_types_sweep_c/20261216T135129Z` | no | [512, 256] | 0.5 | 0.0001 | 0.002 | - | 0 | 0.6084 | 0.7041 |
| `training/runs/task_types_sweep_d/20261216T135134Z` | no | [2048] | 0.5 | 0.05 | 0.002 | - | 10.0 | 0.5993 | 0.6937 |
| `training/runs/tt_wd_a/20261216T163640Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.002 | 0 | 0.6579 | 0.7522 |
| `training/runs/tt_wd_b/20261216T163640Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6614 | 0.7560 |
| `training/runs/tt_wd_c/20261216T163640Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.001 | 0 | 0.6441 | 0.7390 |
| `training/runs/tt_wd_d/20261216T163641Z` | TF-IDF wide part | [1024, 512] | 0.5 | 0.01 | 0.002 | 0.002 | 0 | 0.6551 | 0.7458 |
| `training/runs/tt_wd_e/20261216T163642Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.002 | 10 | 0.6575 | 0.7515 |
| `training/runs/tt_wd_f/20261216T164308Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.01 | 0 | 0.6580 | 0.7534 |
| `training/runs/tt_wd_w32/20261216T165027Z` | TF-IDF wide part + learned word vectors fed to the MLP (tried, lost on validation, code removed), word_dim 32 | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6311 | 0.7300 |
| `training/runs/tt_wd_w64/20261216T165027Z` | TF-IDF wide part + learned word vectors fed to the MLP (tried, lost on validation, code removed), word_dim 64 | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6297 | 0.7154 |
| `training/runs/tt_wd_w128/20261216T165027Z` | TF-IDF wide part + learned word vectors fed to the MLP (tried, lost on validation, code removed), word_dim 128 | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6349 | 0.7336 |
| `training/runs/tt_wd_b_seed14/20261216T164556Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6614 | 0.7533 |
| `training/runs/tt_wd_b_seed15/20261216T164557Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6640 | 0.7534 |
| `training/runs/tt_wd_b_seed16/20261216T164557Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6599 | 0.7529 |
| `training/runs/tt_wd_b_seed17/20261216T164557Z` | TF-IDF wide part | [512, 256] | 0.5 | 0.0001 | 0.002 | 0.005 | 0 | 0.6642 | 0.7555 |

Calibration (expected calibration error over all sample x label probabilities): raw 0.0041, after temperature scaling 0.0012.

Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.

## Limitations

- Labels are the task categories uploaders declared; many cards declare too few or loosely chosen tasks, which caps the reachable scores.
- Trained on dataset descriptions, used on project descriptions: a domain shift.
- Rare tasks (around 100-300 training datasets) score far lower than common ones; see the per-label table.
- The split is by author, so scores reflect new uploaders. Near-duplicate templated cards were capped, and validation/test cards whose template also occurs in an earlier split were dropped.

## Weights

Served files (`training/artifacts/task_types`):

- `idf.npy`: 800,128 bytes, sha256 `ba1807153c0e0e5c82efc7c257287f696b6bac0c4091fc81f2637c1d4fbc1fee`
- `model.safetensors`: 1,372,136 bytes, sha256 `1ceea4dd5578a65efa86216aa05d2bc295d8a3915daca0c468649f327f0b04fe`
- `settings.json`: 321 bytes, sha256 `ceb41b92c360cb2235cff7424547cafc56fbacf246d45276d12faa369d18e9c7`
- `vocabulary.json`: 3,133,944 bytes, sha256 `1da5908c2a70e527f95e688bc5c679c4a201a2534ec9f83f6707dc0222e289bf`
- `vocabulary_hash.npy`: 1,600,128 bytes, sha256 `11e95422266fb7cb90ff7ac570b532eb32480533ec792f92cd35976ee7cc86f3`
- `vocabulary_ids.npy`: 800,128 bytes, sha256 `e4cb51c64529edb134be096efa5d5b470277dc8c92d655dc559a1f81ca043b71`
- `wide_int8.npy`: 10,000,128 bytes, sha256 `07baf0d3fb2c907256cf436391da64dfd13b706ff5a8ae2717f992b02bf7222d`
- `wide_scale.npy`: 800,128 bytes, sha256 `b8d3731dd27afcc3f487b39fffd63ed6b257321d95c1e7f362612a64d733b150`

Full-precision files in the run folder (not committed):

- `model.safetensors`: 41,372,272 bytes, sha256 `f0c98e15a71887a13ae1fcb7e9e9fd7a27cc183afc17e35fac88dde12e685436`
- `model.pt`: 41,374,944 bytes, sha256 `f36eeebfff32bb084f3942b16543f467814a587bfe254541cee92bd755fd96a5`

## Licence

Our trained weights are part of this repository and follow its terms. The input encoder BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.
