"""Two model corrections (audit 11-27): the attack-target mask covers the attacker's own player column, and a sampled surface decode applies the temperature once."""

from __future__ import annotations

import math

import torch

from tests._tiny import tiny_batch, tiny_net


def test_atk_tgt_masks_self_player_column_zero():
    net = tiny_net().eval()
    batch = tiny_batch()
    out = net(batch)
    lg = out["atk_tgt_logits"][0, 0]  # length n_ent + n_players = 5
    # entity 0 illegal, entity 1 legal, entity 2 illegal, player 0 (SELF) illegal, player 1 (opp) legal
    assert float(lg[0]) <= -1e8
    assert float(lg[1]) > -1e6
    assert float(lg[2]) <= -1e8
    assert float(lg[3]) <= -1e8  # SELF player column 0 masked!
    assert float(lg[4]) > -1e6  # opponent player column 1 open!


def test_surface_decode_does_not_double_divide_temperature():
    net = tiny_net().eval()
    batch = tiny_batch(with_surf=True)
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
