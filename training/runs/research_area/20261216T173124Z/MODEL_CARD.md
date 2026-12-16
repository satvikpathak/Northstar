# Model A - research-area classifier (arXiv categories)

Run: `training/runs/research_area/20261216T173124Z`

## Intended use

Suggest the research area of a student project idea or abstract as arXiv subject categories, shown to the student and used by ProjectPilot's scope agent to name the area. Advisory only.

Not for grading, admission or any decision about a person.

## Model

- Input encoder (frozen, not trained by us): `BAAI/bge-small-en-v1.5` (MIT licence), 384-d L2-normalised sentence embeddings via fastembed ONNX.
- Deep part (ours): MLP 384 -> 1024 -> 512 -> 146 (Linear, LayerNorm, GELU, dropout 0.3) (`training/model.py`).
- Wide part (ours): one linear layer on the TF-IDF vector of the same text (word 1-2 grams, 200,000 terms, vocabulary and IDF fitted on the training split only, sublinear tf, l2 norm, min_df 3; `training/tfidf_features.py`). Its logits are added to the MLP's and both parts are trained together (`WideDeepClassifier`). Word weights use SparseAdam, lr 0.005.
- Served copy: the word weights are stored as int8 with one scale per term (largest rounding error 0.042); see `export_check.json` for the served model's test scores.
- 30,197,010 trained parameters in total.
- Loss: BCEWithLogitsLoss (no class weighting). Optimiser: AdamW (MLP) + SparseAdam (word weights), lr 0.002, weight decay 0.0001, batch 1024, linear warm-up + cosine decay, early stopping (patience 4) on validation micro-F1.
- Best epoch 8 of 12 run; training wall time 21.7 min on AMD EPYC 9655 96-Core Processor (CPU only, 24 threads, torch 2.15.0+cpu).
- Decision threshold 0.35 and temperature 1.040, both chosen on validation; at least the top-1 label is always returned.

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
| Wide & deep network (ours) | 0.6644 | 0.6390 | 0.7877 | 0.4494 | 0.6490 | 0.8920 |
| TF-IDF + linear, full train (no NN) | 0.6281 | 0.5845 | 0.7550 | 0.4362 | 0.6090 | 0.8663 |
| TF-IDF + linear, 300k subset (no NN) | 0.6185 | 0.5742 | 0.7411 | 0.4304 | 0.5945 | 0.8568 |
| Logistic regression (same embeddings) | 0.5849 | 0.5575 | 0.7065 | 0.4158 | 0.5709 | 0.8424 |
| MLP only (previous model) | 0.6371 | 0.6139 | 0.7531 | 0.4371 | 0.6259 | 0.8802 |

Paired bootstrap over the test samples (1000 draws): our model minus each baseline, with the 95% confidence interval (`comparison_ci.json`, `training/compare.py`).

| baseline | micro-F1 | macro-F1 | precision@1 | precision@3 |
|---|---|---|---|---|
| TF-IDF + linear, full train (no NN) | +0.0363 [+0.0345, +0.0380] | +0.0545 [+0.0516, +0.0577] | +0.0327 [+0.0302, +0.0353] | +0.0132 [+0.0123, +0.0141] |
| TF-IDF + linear, 300k subset (no NN) | +0.0458 [+0.0440, +0.0477] | +0.0648 [+0.0616, +0.0680] | +0.0466 [+0.0438, +0.0495] | +0.0190 [+0.0180, +0.0200] |
| Logistic regression (same embeddings) | +0.0795 [+0.0772, +0.0816] | +0.0813 [+0.0781, +0.0844] | +0.0813 [+0.0783, +0.0843] | +0.0336 [+0.0324, +0.0346] |
| MLP only, no word features (previous model) | +0.0273 [+0.0253, +0.0291] | +0.0251 [+0.0221, +0.0278] | +0.0345 [+0.0320, +0.0373] | +0.0123 [+0.0113, +0.0133] |

Hyperparameters were chosen by a small sweep (highest validation micro-F1; test metrics were not used):

| run | word features | hidden | dropout | weight decay | lr | word lr | pos_weight cap | val micro-F1 | val P@1 |
|---|---|---|---|---|---|---|---|---|---|
| `training/runs/research_area/20261216T130918Z` | no | [1024, 512] | 0.3 | 0.0001 | 0.002 | - | 10.0 | 0.6342 | 0.7485 |
| `training/runs/research_area_sweep_a/20261216T132602Z` | no | [1024, 512] | 0.1 | 0.0001 | 0.001 | - | 10.0 | 0.6272 | 0.7391 |
| `training/runs/research_area_sweep_b/20261216T132602Z` | no | [2048, 1024] | 0.1 | 0.0001 | 0.002 | - | 10.0 | 0.6278 | 0.7437 |
| `training/runs/ra_wd_a/20261216T163630Z` | TF-IDF wide part | [1024, 512] | 0.3 | 0.0001 | 0.002 | 0.002 | 10.0 | 0.6574 | 0.7768 |
| `training/runs/ra_wd_b/20261216T165345Z` | TF-IDF wide part | [1024, 512] | 0.3 | 0.0001 | 0.002 | 0.005 | 10.0 | 0.6553 | 0.7779 |
| `training/runs/ra_wd_c/20261216T170114Z` | TF-IDF wide part | [1024, 512] | 0.3 | 0.0001 | 0.002 | 0.005 | 0 | 0.6600 | 0.7813 |

Calibration (expected calibration error over all sample x label probabilities): raw 0.0007, after temperature scaling 0.0004.

Per-label precision, recall, F1 and support: `metrics_test.json`; plots in `plots/`.

## Limitations

- Trained on arXiv papers: areas that rarely appear on arXiv (e.g. most humanities, business, clinical practice) are not covered and will be mapped to the nearest arXiv category.
- Large primary categories were capped at 12,000 papers each, so the test distribution is more balanced than arXiv itself; metrics on the natural distribution may differ.
- Labels are the categories authors chose to list; cross-listing is inconsistent, so some 'false positives' are plausible categories the authors did not list.
- Short project ideas are shorter than abstracts; predictions on one-sentence ideas are less certain.
- English only (the embedding model is English).

## Weights

Served files (`training/artifacts/research_area`):

- `idf.npy`: 800,128 bytes, sha256 `ce7f5637e69737310333ba426bdb13e87e129048139e488b218dda6ed889d62b`
- `model.safetensors`: 3,988,856 bytes, sha256 `ad13bb59989c5251f752e5e6f9eeb06d3cbe1fa9052d8b630c910c5292603d1d`
- `settings.json`: 319 bytes, sha256 `a9eb4b3e21ff79ad01eb7ca75ea18b6bc6cf7d137cf87ad3159c64955def06c1`
- `vocabulary.json`: 3,190,918 bytes, sha256 `2652590608cc857dd953a4f14ce15a9521aaa974b9cb4ecc689c86230e6d56a6`
- `vocabulary_hash.npy`: 1,600,128 bytes, sha256 `54c211ca9adf7432b57c31505d7b413d0ce83a2d6af949cf6441cdceb9371977`
- `vocabulary_ids.npy`: 800,128 bytes, sha256 `66d2e125ec974f1a254f9f33a691bef5edfd96fccda9301ebcdf5bd8e7c6117f`
- `wide_int8.npy`: 29,200,128 bytes, sha256 `ddb74f5bc0e65e2063aa42a78d2161eae56ce20a234f12bbd8cea687e81ce1d6`
- `wide_scale.npy`: 800,128 bytes, sha256 `8728cad52bf215f6e9d58bacbe94c643009f717826ded95f3ff140b675f6c246`

Full-precision files in the run folder (not committed):

- `model.safetensors`: 120,788,992 bytes, sha256 `6b928acb8a07474b9933869e680136baf100c42d0f2f292ac7979b6a0abc30e2`
- `model.pt`: 120,791,648 bytes, sha256 `e054f4febeac4ebba518b19e1be8f2d55bc161ea3e55633649ddb6d3ee4490bd`

## Licence

Our trained weights are part of this repository and follow its terms. The input encoder BAAI/bge-small-en-v1.5 is MIT-licensed. Training data licences are listed above.
