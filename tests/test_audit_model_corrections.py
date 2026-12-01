"""Two model corrections (audit 11-27): the attack-target mask covers the attacker's own player column, and a sampled surface decode applies the temperature once."""

from __future__ import annotations

import math

import torch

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


def test_atk_tgt_masks_self_player_column_zero():
    net = _tiny_net()
    batch = _tiny_batch(n_ent=3, n_players=2)
    out = net(batch)
    lg = out["atk_tgt_logits"][0, 0]  # length n_ent + n_players = 5
    # entity 0 illegal, entity 1 legal, entity 2 illegal, player 0 (SELF) illegal, player 1 (opp) legal
    assert float(lg[0]) <= -1e8
    assert float(lg[1]) > -1e6
    assert float(lg[2]) <= -1e8
    assert float(lg[3]) <= -1e8  # SELF player column 0 masked!
    assert float(lg[4]) > -1e6  # opponent player column 1 open!


def test_surface_decode_does_not_double_divide_temperature():
    net = _tiny_net()
    batch = _tiny_batch(with_surf=True)
    # Build deterministic noise scaled by temperature=0.5 (make_noise convention).
    # If _surface_decode divided logits by temperature BEFORE adding noise,
    # argmax(lg/T + nz) != argmax(lg + nz) when lg and nz differ on scale.
    with torch.no_grad():
        card_vecs = net.cards(batch["ent_emb"])
        tokens, pad = net.assemble(card_vecs, batch)
        out_t = net.trunk(tokens, src_key_padding_mask=pad)
        state, ent_out = out_t[:, 0], out_t[:, 2 : 2 + 3]
        raw = net._surface_decode(state, ent_out, batch, labels=batch["surf_labels"])["surf_logits"]
        lg0 = raw[0, 0].float()  # (O+1,)
        # Choose noise that flips pick ONLY if lg is NOT pre-divided by T=0.1:
        # Let best_i = argmax(lg0[:3]), runner_i = another open index.
        open_lg = lg0[:3]
        best_i = int(open_lg.argmax())
        other_i = (best_i + 1) % 3
        gap = float(open_lg[best_i] - open_lg[other_i])
        # Add noise = gap + 0.05 on other_i:
        # With single-temp (lg + nz): other_i wins by +0.05.
        # With double-temp (lg/0.1 + nz = 10*lg + nz): best_i still leads by 9*gap - 0.05!
        nz = torch.zeros(1, net.surf_max + 1, 4)
        nz[0, 0, other_i] = gap + 0.05
        # Make gap large enough that 9*gap > 0.05 by scaling surf_key weight if needed
        if gap < 0.02:
            net.surf_key.weight.mul_(20.0)
            raw = net._surface_decode(state, ent_out, batch, labels=batch["surf_labels"])[
                "surf_logits"
            ]
            lg0 = raw[0, 0].float()
            open_lg = lg0[:3]
            best_i = int(open_lg.argmax())
            other_i = (best_i + 1) % 3
            gap = float(open_lg[best_i] - open_lg[other_i])
            nz = torch.zeros(1, net.surf_max + 1, 4)
            nz[0, 0, other_i] = gap + 0.05
        sd = net._surface_decode(state, ent_out, batch, temperature=0.1, noise=nz)
        assert int(sd["surf_picks"][0, 0]) == other_i
        expected_lp = float(torch.log_softmax(lg0 / 0.1, dim=-1)[other_i])
        # slot 1 is forced STOP (log_softmax = 0)
        assert math.isclose(float(sd["surf_logp"][0]), expected_lp, abs_tol=1e-4)
