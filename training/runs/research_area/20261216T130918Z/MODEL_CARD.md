# Model A - research-area classifier (arXiv categories)

Run: `training/runs/research_area/20261216T130918Z`

## Intended use

Suggest the research area of a student project idea or abstract as arXiv subject categories, shown to the student and used by ProjectPilot's scope agent to name the area. Advisory only.

Not for grading, admission or any decision about a person.

## Model

- Input encoder (frozen, not trained by us): `BAAI/bge-small-en-v1.5` (MIT licence), 384-d L2-normalised sentence embeddings via fastembed ONNX.
- Trained head (ours): MLP 384 -> 1024 -> 512 -> 146 (Linear, LayerNorm, GELU, dropout 0.3), 997,010 parameters (`training/model.py`).
- Loss: BCEWithLogitsLoss with pos_weight (pos_weight = sqrt(neg/pos), range [3.930744171142578, 10.0]). Optimiser: AdamW, lr 0.002, weight decay 0.0001, batch 1024, linear warm-up + cosine decay, early stopping (patience 4) on validation micro-F1.
- Best epoch 24 of 28 run; training wall time 14.1 min on AMD EPYC 9655 96-Core Processor (CPU only, 32 threads, torch 2.15.0+cpu).
- Decision threshold 0.825 and temperature 1.010, both chosen on validation; at least the top-1 label is always returned.

## Data

- Source: arXiv metadata snapshot (Cornell University / arXiv), Hugging Face mirror - https://huggingface.co/datasets/librarian-bots/arxiv-metadata-snapshot
- Licence: CC0-1.0 (dataset card: license: cc0-1.0)
- Fields used: id, title, abstract, categories, update_date
- train: 1,104,964 rows, sha256 `9d126ea3fab08d5c2f57b3e1a2445b2188821a2c926a330f13be44f18db0df1d`
- val: 61,385 rows, sha256 `34c98ef0639a6739d0a269d6ce2f427f7a84f3aa8fc29180c320e476a1d737d2`
- test: 61,438 rows, sha256 `cd891dac2bd827c37f8528d804169bd8cbc059afb7b15380ef4c8a38b2bcb242`
- Processing and split details: `data_manifest.json` in the run folder.

## Test results

Held-out test split, 61,438 samples, 146 labels.

| model | micro-F1 | macro-F1 | precision@1 | precision@3 | primary top-1 accuracy | primary top-3 accuracy |
|---|---|---|---|---|---|---|
| Neural MLP head (ours) | 0.6371 | 0.6139 | 0.7531 | 0.4371 | 0.6259 | 0.8802 |
| Logistic regression (same embeddings) | 0.5849 | 0.5575 | 0.7065 | 0.4158 | 0.5709 | 0.8424 |
| TF-IDF + linear, full train (no NN) | 0.6281 | 0.5845 | 0.7550 | 0.4362 | 0.6090 | 0.8663 |
| TF-IDF + linear, 300k subset (no NN) | 0.6185 | 0.5742 | 0.7411 | 0.4304 | 0.5945 | 0.8568 |

Note: the baseline 'TF-IDF + linear, full train (no NN)' scores higher than our model on precision@1 (0.7550 vs 0.7531).

Hyperparameters were chosen by a small sweep (highest validation micro-F1; test metrics were not used):

| run | hidden | dropout | weight decay | lr | pos_weight cap | val micro-F1 |
|---|---|---|---|---|---|---|
| `training/runs/research_area/20261216T130918Z` | [1024, 512] | 0.3 | 0.0001 | 0.002 | 10.0 | 0.6342 |
| `training/runs/research_area_sweep_a/20261216T132602Z` | [1024, 512] | 0.1 | 0.0001 | 0.001 | 10.0 | 0.6272 |
| `training/runs/research_area_sweep_b/20261216T132602Z` | [2048, 1024] | 0.1 | 0.0001 | 0.002 | 10.0 | 0.6278 |

Calibration (expected calibration error over all sample x label probabilities): raw 0.0176, after temperature scaling 0.0177.

Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.

## Limitations

- Trained on arXiv papers: areas that rarely appear on arXiv (e.g. most humanities, business, clinical practice) are not covered and will be mapped to the nearest arXiv category.
- Large primary categories were capped at 12,000 papers each, so the test distribution is more balanced than arXiv itself; metrics on the natural distribution may differ.
- Labels are the categories authors chose to list; cross-listing is inconsistent, so some 'false positives' are plausible categories the authors did not list.
- Short project ideas are shorter than abstracts; predictions on one-sentence ideas are less certain.
- English only (the embedding model is English).

## Weights

- `model.safetensors`: 3,988,856 bytes, sha256 `a777664baee84fe7d5375b15d81ed51c0621af86f7671ed39a4decc613293234`
- `model.pt`: 3,991,397 bytes, sha256 `6bbfd3194543b22e30f0182e58cf5d23980465c755d7234f1a81de210a58ee1b`
- `model.onnx`: 3,991,863 bytes, sha256 `bebcd7465c47986638db3d50205697a6ac208c80bbb2d556d35c1e5a29f8d48d`

## Licence

Our trained head weights are part of this repository and follow its terms. The input encoder BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.
