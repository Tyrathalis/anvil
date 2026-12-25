"""A small version 1 network and the rows it reads, for tests of the model and its losses."""

from __future__ import annotations

from typing import Any

import torch

from anvil.policy.model import AnvilNet
from anvil.training.dataset import T_MAX, TASKS, X_CLASSES

N_ENT, N_FEAT, N_GLOB, HIST = 5, 10, 6, 4


class TinyCardEnc(torch.nn.Module):
    """A stand-in for the card encoder: an embedding of 8 cards and the unknown card."""

    def __init__(self, n_cards: int = 8, d_card: int = 16):
        super().__init__()
        self.emb = torch.nn.Embedding(n_cards + 1, d_card)
        self.fuse = torch.nn.Sequential(torch.nn.Linear(d_card, d_card))

    def forward(self, idx: torch.Tensor) -> torch.Tensor:
        return self.fuse(self.emb((idx + 1).clamp(min=0, max=self.emb.num_embeddings - 1)))


def tiny_net(seed: int = 0, cls: Any = AnvilNet, **sizes) -> Any:
    """A net of one layer, in training mode as it is built. `cls` is AnvilNet or a class with its arguments."""
    torch.manual_seed(seed)
    return cls(TinyCardEnc(), **{
        "n_entity_features": N_FEAT, "n_global": N_GLOB, "n_players": 2, "n_player_features": 6, "n_methods": 12,
        "history_k": HIST, "d_model": 16, "n_heads": 2, "n_layers": 1, "n_sa": 4, "d_abil": 8, **sizes})


def example(task: str, n_ent: int = N_ENT, **over) -> dict:
    """One uncollated window with every key `collate` needs. The combat fields are empty and no label is set."""
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    ex = {
        "entities": torch.randn(n_ent, N_FEAT),
        "atk_tgt_ok": torch.tensor([i == 3 for i in range(n_ent)]),
        "ent_emb": torch.zeros(n_ent, dtype=torch.int64),
        "globals": torch.randn(N_GLOB),
        "players": torch.randn(2, 6),
        "history": torch.full((HIST, 3), -1, dtype=torch.int64),
        "cand_rows": i64([-1]), "cand_sa": i64([-1]), "cand_kind": i64([-1]),
        "label": i64(0), "label_row": i64(-1),
        "tgt_kind": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "tgt_idx": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "x_val": i64(-1), "task": i64(TASKS[task]),
        "bool_label": i64(-1), "num_label": i64(-1), "num_lo": i64(0), "num_hi": i64(X_CLASSES - 1),
        "ctx_row": i64(-1), "forced": i64(0), "has_outcome": i64(1), "won": i64(1),
        **{k: i64([]) for k in ("cmb_rows", "cmb_count", "atk_label", "cmb_count_label",
                                "atk_tgt_kind", "atk_tgt_idx", "blk_label", "blk_atk_rows")},
    }
    ex.update(over)
    return ex


def tiny_batch(with_surf: bool = False) -> dict:
    """A collated batch of one attack window over three entities; `with_surf` adds a surface ask."""
    b = {
        "entities": torch.randn(1, 3, 10),
        "ent_emb": torch.zeros(1, 3, dtype=torch.int64),
        "ent_mask": torch.ones(1, 3, dtype=torch.bool),
        "atk_tgt_ok": torch.tensor([[False, True, False]]),
        "globals": torch.randn(1, 6),
        "players": torch.randn(1, 2, 6),
        "history": torch.full((1, 4, 3), -1, dtype=torch.int64),
        "cand_rows": torch.tensor([[-1, 0]]),
        "cand_sa": torch.tensor([[-1, 0]]),
        "cand_kind": torch.tensor([[-1, 0]]),
        "cand_mask": torch.tensor([[True, True]]),
        "label": torch.tensor([1]),
        "tgt_labels": torch.full((1, T_MAX + 1), -1, dtype=torch.int64),
        "x_val": torch.tensor([-1]),
        "task": torch.tensor([TASKS["attack"]]),
        "bool_label": torch.tensor([-1]),
        "num_label": torch.tensor([-1]),
        "num_lo": torch.tensor([0]),
        "num_hi": torch.tensor([5]),
        "ctx_row": torch.tensor([-1]),
        "cmb_rows": torch.tensor([[0]]),
        "cmb_count": torch.tensor([[1]]),
        "blk_atk_rows": torch.tensor([[1]]),
        "blk_atk_mask": torch.tensor([[True]]),
    }
    if with_surf:
        b.update(
            {
                "opt_row": torch.tensor([[0, 1, 2]]),
                "opt_pi": torch.tensor([[-1, -1, -1]]),
                "opt_ak": torch.tensor([[-1, -1, -1]]),
                "opt_kind": torch.tensor([[0, 0, 0]]),
                "opt_mask": torch.tensor([[True, True, True]]),
                "opt_min": torch.tensor([1]),
                "opt_max": torch.tensor([1]),
                "opt_repeat": torch.tensor([0]),
                "surf_ctx_ak": torch.tensor([-1]),
                "surf_method": torch.tensor([0]),
                "surf_labels": torch.tensor([[1, 3] + [-1] * 11], dtype=torch.int64),
            }
        )
    return b
