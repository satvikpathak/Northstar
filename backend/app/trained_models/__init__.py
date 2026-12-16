"""The neural networks ProjectPilot trained itself (see training/ and notebooks/ at the repository root).

Model A ("research_area") maps project text to arXiv subject categories; Model B ("task_types") maps it to
Hugging Face dataset task categories. Both are small MLP heads on top of BAAI/bge-small-en-v1.5 sentence
embeddings. Inference runs in numpy (head.py), so the API image needs no PyTorch.
"""
