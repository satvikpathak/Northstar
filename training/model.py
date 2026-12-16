"""The neural network we train: a small multi-layer perceptron (MLP) classifier head.

Input:  one 384-number sentence embedding of a text (from BAAI/bge-small-en-v1.5, computed beforehand).
Output: one score ("logit") per label. sigmoid(logit) is the probability that the label applies.
        Each label gets its own independent yes/no probability, because a paper can belong to several
        arXiv categories and a dataset can serve several task types (multi-label, not multi-class).

With the default config (hidden_sizes = [1024, 512]) the layers are:

    384  --Linear-->  1024  --LayerNorm--GELU--Dropout-->
    1024 --Linear-->   512  --LayerNorm--GELU--Dropout-->
    512  --Linear-->   number of labels (149 arXiv categories for Model A)

With hidden_sizes = [] it is a single Linear layer: plain logistic regression (our baseline).
"""

from __future__ import annotations

import torch
from torch import nn


class ClassifierHead(nn.Module):
    def __init__(self, input_dim: int, num_labels: int, hidden_sizes: list[int], dropout: float):
        super().__init__()
        layers: list[nn.Module] = []
        size_in = input_dim  # 384 for bge-small-en-v1.5
        for size_out in hidden_sizes:  # e.g. 1024 then 512
            layers.append(nn.Linear(size_in, size_out))  # weights + bias: size_in x size_out
            layers.append(nn.LayerNorm(size_out))  # keeps activations at a stable scale
            layers.append(nn.GELU())  # smooth non-linearity (like ReLU, but without the hard corner)
            layers.append(nn.Dropout(dropout))  # randomly zeroes units while training -> less overfitting
            size_in = size_out
        layers.append(nn.Linear(size_in, num_labels))  # final layer: one logit per label
        self.layers = nn.Sequential(*layers)

    def forward(self, embeddings: torch.Tensor) -> torch.Tensor:
        """embeddings: (batch, 384) float tensor -> logits: (batch, num_labels)."""
        return self.layers(embeddings)
