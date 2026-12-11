"""The allocation head's stop-gradient switch (audit 11-27): when set, its loss does not reach the trunk."""

from __future__ import annotations

import torch
import torch.nn.functional as F

from anvil.policy.model import AnvilNet
from anvil.training.dataset import T_MAX, TASKS


class _TinyCardEnc(torch.nn.Module):
    def __init__(self, n_cards: int = 8, d_card: int = 16):
        super().__init__()
        self.emb = torch.nn.Embedding(n_cards + 1, d_card)
        self.fuse = torch.nn.Sequential(torch.nn.Linear(d_card, d_card))

    def forward(self, idx: torch.Tensor) -> torch.Tensor:
        return self.fuse(self.emb((idx + 1).clamp(min=0, max=self.emb.num_embeddings - 1)))


def _tiny_net(n_entity_features=10, n_global=6, n_methods=12, history_k=4, n_sa=4):
    torch.manual_seed(0)
    net = AnvilNet(
        _TinyCardEnc(8, 16),  # pyright: ignore[reportArgumentType]  (a stand-in encoder)
        n_entity_features=n_entity_features,
        n_global=n_global,
        n_players=2,
        n_player_features=6,
        n_methods=n_methods,
        history_k=history_k,
        d_model=16,
        n_heads=2,
        n_layers=1,
        n_sa=n_sa,
        d_abil=8,
    )
    net.eval()
    return net


def _tiny_batch(n_ent=3, n_players=2, with_surf=False):
    b = {
        "entities": torch.randn(1, n_ent, 10),
        "ent_emb": torch.zeros(1, n_ent, dtype=torch.int64),
        "ent_mask": torch.ones(1, n_ent, dtype=torch.bool),
        "atk_tgt_ok": torch.tensor([[False, True, False]]),
        "globals": torch.randn(1, 6),
        "players": torch.randn(1, n_players, 6),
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


def _alloc_grads(stopgrad: bool) -> tuple[float, float]:
    net = _tiny_net()
    net.train()
    net.alloc_stopgrad = stopgrad
    # the head is zero-initialized, and a zero weight passes no gradient upstream either way
    torch.nn.init.normal_(net.alloc_head.weight)
    batch = _tiny_batch()
    out = net(batch)
    loss = F.binary_cross_entropy_with_logits(out["alloc"], torch.tensor([1.0]))
    loss.backward()
    alloc_grad = sum(
        p.grad.abs().sum().item()
        for n, p in net.named_parameters()
        if n.startswith("alloc_head.") and p.grad is not None
    )
    trunk_grad = sum(
        p.grad.abs().sum().item()
        for n, p in net.named_parameters()
        if n.startswith("trunk.") and p.grad is not None
    )
    return alloc_grad, trunk_grad


def test_alloc_head_detaches_trunk_gradient_when_switched_on():
    alloc_grad, trunk_grad = _alloc_grads(True)
    assert alloc_grad > 0.0
    assert trunk_grad == 0.0


def test_alloc_loss_reaches_the_trunk_by_default():
    alloc_grad, trunk_grad = _alloc_grads(False)
    assert alloc_grad > 0.0
    assert trunk_grad > 0.0
