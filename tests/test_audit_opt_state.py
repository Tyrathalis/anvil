"""Optimizer state across iterations (audit 11-27): the trainer saves AdamW's moments and the next iteration restores them under its own learning rates."""

from __future__ import annotations

import torch

from anvil.training.rl import (
    load_opt_state_compat,
)
from tests._tiny import tiny_batch, tiny_net


def test_load_opt_state_compat_preserves_new_lr_and_restores_moments(tmp_path):
    net = tiny_net().eval()
    opt1 = torch.optim.AdamW(net.parameters(), lr=1e-3, weight_decay=0.01)
    b = tiny_batch()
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
