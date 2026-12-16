"""ProjectPilot's own ML layer: a local open-source embedding model plus small, explainable models on top.

Everything here runs on CPU inside the API process with no external API call:

- ``encoder``: sentence embeddings (BAAI/bge-small-en-v1.5 through fastembed/ONNX), lazy singleton.
- ``store``: embeddings persisted per item in the ``embedding`` table, recomputed when the text changes.
- ``bm25``/``text``: lexical scoring and tokenisation.
- ``rerank``: hybrid ranking of dataset and paper candidates (semantic + BM25 + metadata priors).
- ``novelty``: novelty of a project idea against its retrieved related work.
- ``similar``: similar-project detection across the cohort.
- ``chunking``/``evidence``: chunk submissions and retrieve evidence passages for the reviewer.
- ``prior``: checklist-item pre-classifier (likely met / unclear / likely missing) without an LLM.
"""
