"""DeepNewsNet: token-embedding CNN + numeric head for news direction.

Architecture:
  token ids -> Embedding(64) -> Conv1d(k=2,3,4, 96 filters) -> ReLU -> max-pool
             -> concat with numeric/one-hot features -> Linear(128) -> ReLU -> Linear(1)
Trained in scratch/train_news_ml.py; loaded by backend_py/engine/news_ml_reader.py.
"""

import torch
import torch.nn as nn


class DeepNewsNet(nn.Module):
    def __init__(self, vocab_size: int, num_dim: int, emb: int = 64, ch: int = 96):
        super().__init__()
        self.emb = nn.Embedding(vocab_size + 1, emb, padding_idx=0)
        self.convs = nn.ModuleList([nn.Conv1d(emb, ch, k, padding=k // 2) for k in (2, 3, 4)])
        self.drop = nn.Dropout(0.3)
        self.head = nn.Sequential(nn.Linear(ch * 3 + num_dim, 128), nn.ReLU(),
                                  nn.Dropout(0.3), nn.Linear(128, 1))

    def forward(self, x, num):
        e = self.emb(x).transpose(1, 2)
        pooled = [torch.relu(c(e)).max(dim=2).values for c in self.convs]
        h = torch.cat(pooled + [num], dim=1)
        return self.head(self.drop(h)).squeeze(1)
