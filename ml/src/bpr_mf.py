from __future__ import annotations

import torch
from torch import nn


class BPRMF(nn.Module):
    """Bayesian Personalized Ranking + Matrix Factorization.

    Score(u, i) = <p_u, q_i> + b_i
    Loss: -log σ(score(u,i) - score(u,j)) + L2
    """

    def __init__(
        self,
        n_users: int,
        n_items: int,
        dim: int = 64,
        item_freq: torch.Tensor | None = None,
    ) -> None:
        super().__init__()
        self.user_emb = nn.Embedding(n_users, dim)
        self.item_emb = nn.Embedding(n_items, dim)
        self.item_bias = nn.Embedding(n_items, 1)
        nn.init.normal_(self.user_emb.weight, std=0.01)
        nn.init.normal_(self.item_emb.weight, std=0.01)
        nn.init.zeros_(self.item_bias.weight)
        if item_freq is not None:
            # Mild popularity prior; full log-count saturates BPR gradients.
            bias = 0.05 * (torch.log1p(item_freq.float()) - torch.log1p(item_freq.float()).mean())
            self.item_bias.weight.data.copy_(bias.unsqueeze(1))

    def score(self, users: torch.Tensor, items: torch.Tensor) -> torch.Tensor:
        pu = self.user_emb(users)
        qi = self.item_emb(items)
        bi = self.item_bias(items).squeeze(-1)
        return (pu * qi).sum(dim=-1) + bi

    def bpr_loss(
        self,
        users: torch.Tensor,
        pos_items: torch.Tensor,
        neg_items: torch.Tensor,
        weight_decay: float,
    ) -> torch.Tensor:
        """Compute BPR loss supporting either 1D (B,) or 2D (B, K) negative items."""
        pu = self.user_emb(users)
        qi = self.item_emb(pos_items)
        bi = self.item_bias(pos_items).squeeze(-1)
        pos_scores = (pu * qi).sum(dim=-1) + bi

        batch_size = users.shape[0]
        if neg_items.dim() == 1:
            qj = self.item_emb(neg_items)
            bj = self.item_bias(neg_items).squeeze(-1)
            neg_scores = (pu * qj).sum(dim=-1) + bj
            diff = pos_scores - neg_scores
            n_neg = 1
        else:
            qj = self.item_emb(neg_items)  # (B, K, D)
            bj = self.item_bias(neg_items).squeeze(-1)  # (B, K)
            neg_scores = (pu.unsqueeze(1) * qj).sum(dim=-1) + bj
            diff = pos_scores.unsqueeze(1) - neg_scores
            n_neg = neg_items.shape[1]

        loss = -torch.nn.functional.logsigmoid(diff).mean()
        l2_pos = (pu.pow(2).sum() + qi.pow(2).sum() + bi.pow(2).sum()) / batch_size
        l2_neg = (qj.pow(2).sum() + bj.pow(2).sum()) / (batch_size * n_neg)
        return loss + weight_decay * (l2_pos + l2_neg)

    def item_scores_for_user(self, user_idx: int, device: torch.device) -> torch.Tensor:
        u = torch.tensor([user_idx], device=device)
        pu = self.user_emb(u)
        scores = (self.item_emb.weight * pu).sum(dim=-1) + self.item_bias.weight.squeeze(-1)
        return scores
