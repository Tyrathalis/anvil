"""The X mask (audit 11-27): the X head is sampled, recorded and trained only at a cast whose option carries an X cost."""

from __future__ import annotations

import math

import torch

from anvil.bridge.featurize import option_has_x
from anvil.policy.sampling import mu_record
from anvil.training.dataset import COMBAT_COUNT_MAX, T_MAX, TASKS, X_CLASSES
from anvil.training.rl import (
    apply_mu_labels,
    composite_entropy,
    composite_entropy_parts,
    composite_logp,
)
from anvil.training.search_join import acted_override


def test_option_has_x_reads_the_flag_and_an_older_jar_keeps_x_everywhere():
    assert option_has_x({"sa": "Cast Fireball", "x": 1}) is True
    assert option_has_x({"sa": "Cast Grizzly Bears", "x": 0}) is False
    # no field = a jar from before the flag: X rides every cast, as before the mask
    assert (
        option_has_x({"sa": "Search your library for a creature card with mana value X or less"})
        is True
    )
    assert option_has_x({"sa": "Cast Grizzly Bears"}) is True


def test_mu_record_and_rl_gate_x_head_on_x_cost_only():
    ex = {
        "entities": torch.zeros(3, 4),
        "cand_rows": torch.tensor([-1, 0, 1]),
        "tgt_kind": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "tgt_idx": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "x_val": torch.tensor(-1, dtype=torch.int64),
        "task": torch.tensor(TASKS["priority"], dtype=torch.int64),
    }
    aux = {"cand_has_x": [False, False, True]}
    out_nonx = {
        "n_ent": 3,
        "stop_idx": 5,
        "choice": torch.tensor([1]),
        "tgt_picks": torch.tensor([[5, 5, 5, 5, 5]]),
        "x_cls": torch.tensor([2]),
        "logp_choice": torch.tensor([-0.4]),
        "logp_tgt": torch.tensor([-0.1]),
        "logp_x": torch.tensor([-2.5]),
        "ent_choice": torch.tensor([0.3]),
        "ent_tgt": torch.tensor([0.1]),
        "ent_x": torch.tensor([2.8]),
    }
    rec_nonx = mu_record(0, 1, "priority", ex, aux, out_nonx)
    assert "x" not in rec_nonx
    assert "x" not in rec_nonx["lp"]
    assert "x" not in rec_nonx["ent"]
    assert math.isclose(rec_nonx["logp"], -0.5, abs_tol=1e-4)

    ex_nonx = dict(ex)
    apply_mu_labels(ex_nonx, rec_nonx)
    assert int(ex_nonx["x_val"]) == -1

    # X-cost cast (candidate 2) DOES record x and populates x_val
    out_x = {**out_nonx, "choice": torch.tensor([2])}
    rec_x = mu_record(0, 2, "priority", ex, aux, out_x)
    assert rec_x["x"] == 2
    assert math.isclose(rec_x["lp"]["x"], -2.5, abs_tol=1e-4)
    assert math.isclose(rec_x["ent"]["x"], 2.8, abs_tol=1e-4)
    ex_x = dict(ex)
    apply_mu_labels(ex_x, rec_x)
    assert int(ex_x["x_val"]) == 2

    # composite_logp and composite_entropy_parts give exact 0 for x when x_val == -1
    fwd = {
        "policy_logits": torch.zeros(2, 3),
        "tgt_logits": torch.zeros(2, T_MAX + 1, 6),
        "x_logits": torch.zeros(2, X_CLASSES),
        "bool_logit": torch.zeros(2),
        "num_logits": torch.zeros(2, X_CLASSES),
        "atk_logits": torch.zeros(2, 1),
        "cmb_count_logits": torch.zeros(2, 1, COMBAT_COUNT_MAX),
        "atk_tgt_logits": torch.zeros(2, 1, 5),
        "blk_logits": torch.zeros(2, 1, 2),
    }
    batch = {
        "task": torch.tensor([TASKS["priority"], TASKS["priority"]]),
        "label": torch.tensor([1, 2]),
        "tgt_labels": torch.full((2, T_MAX + 1), -1, dtype=torch.int64),
        "x_val": torch.tensor([-1, 2]),
        "bool_label": torch.tensor([-1, -1]),
        "num_label": torch.tensor([-1, -1]),
        "atk_label": torch.full((2, 1), -1, dtype=torch.int64),
        "cmb_count_label": torch.full((2, 1), -1, dtype=torch.int64),
        "atk_tgt_labels": torch.full((2, 1), -1, dtype=torch.int64),
        "blk_label": torch.full((2, 1), -1, dtype=torch.int64),
    }
    lp = composite_logp(fwd, batch)
    ent_parts = composite_entropy_parts(fwd, batch)
    assert float(lp["x"][0]) == 0.0 and float(lp["x"][1]) < 0.0
    assert float(ent_parts["x"][0]) == 0.0 and float(ent_parts["x"][1]) > 0.0
    assert torch.allclose(ent_parts["total"], composite_entropy(fwd, batch))


def test_search_join_acted_override_omits_x_when_forced_has_no_x():
    row = {
        "ev": "search",
        "t": 3,
        "ph": "MAIN1",
        "seat": 0,
        "sw": 0,
        "opts": [{"o": 0, "label": "pass"}, {"o": 1, "label": "Cast Bolt"}],
        "p": [0.1, 0.9],
        "act_o": 1,
        "applied": "act",
        "margin": 0.2,
    }
    natural = {
        "g": 0,
        "s": 1,
        "task": "priority",
        "c": 0,
        "lp": {"choice": -0.5},
        "logp": -0.5,
        "ent": {},
    }
    forced = {
        "g": 0,
        "s": 2,
        "task": "priority",
        "c": 1,
        "tgt": [2],
        "lp": {"choice": 0.0, "tgt": -0.3},
        "logp": -0.3,
        "ent": {},
    }
    rec, cls = acted_override(row, natural, {1: 0}, {0: 1}, forced)
    assert cls == "act" and rec is not None
    assert "x" not in rec and "x" not in rec["lp"]
    assert math.isclose(rec["logp"], math.log(0.9) - 0.3)


def test_mu_matches_accepts_a_cast_without_an_x_and_bounds_one_with():
    """The trainer's structural check ran on every cast's X; a masked cast has none.
    Found by the first loop iteration on a jar that writes the flag (m13-xmask-smoke)."""
    from anvil.training.rl import mu_matches

    ex = {"entities": torch.zeros(3, 4), "players": torch.zeros(2, 4), "cand_rows": torch.zeros(3)}
    cast = {"task": "priority", "c": 1, "tgt": [0]}
    assert mu_matches(ex, cast)
    assert mu_matches(ex, {**cast, "x": 2})
    assert not mu_matches(ex, {**cast, "x": X_CLASSES})
