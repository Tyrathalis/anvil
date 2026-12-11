"""Optimizer state across iterations (audit 11-27): the trainer saves AdamW's moments and the next iteration restores them under its own learning rates."""

from __future__ import annotations

import torch

from anvil.policy.model import AnvilNet
from anvil.training.dataset import T_MAX, TASKS
from anvil.training.rl import (
    load_opt_state_compat,
)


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


def test_load_opt_state_compat_preserves_new_lr_and_restores_moments(tmp_path):
    net = _tiny_net()
    opt1 = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=0.01)
    b = _tiny_batch()
    net.train()
    out = net(b)
    out["policy_logits"].sum().backward()
    opt1.step()
    p = tmp_path / "opt_state.pt"
    torch.save(opt1.state_dict(), p)

    # New optimizer with a different (e.g. rolled-back) LR
    opt2 = torch.optim.AdamW(net.parameters(), lr=2.5e-4, weight_decay=0.02)
    assert load_opt_state_compat(opt2, p, "cpu") is True
    assert opt2.param_groups[0]["lr"] == 2.5e-4
    assert opt2.param_groups[0]["weight_decay"] == 0.02
    assert len(opt2.state) > 0

    # Incompatible param groups fall back cleanly without raising
    opt3 = torch.optim.AdamW(
        [
            {"params": list(net.trunk.parameters()), "lr": 1e-4},
            {"params": list(net.value_head.parameters()), "lr": 1e-3},
        ]
    )
    assert load_opt_state_compat(opt3, p, "cpu") is False


def test_superseded_opt_states_are_unlinked_and_the_live_one_kept(tmp_path):
    from anvil.training.selfplay import _unlink_opt_states

    old, new = tmp_path / "old.pt", tmp_path / "new.pt"
    old.write_bytes(b"o")
    new.write_bytes(b"n")
    _unlink_opt_states([str(old), None, str(new), str(tmp_path / "missing.pt")], keep=str(new))
    assert not old.exists()
    assert new.exists()
