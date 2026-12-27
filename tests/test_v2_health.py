"""scripts/v2_health.py: the swap of the cards' names, and the trunk's figures."""

import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import v2_health  # noqa: E402

from anvil.v2 import encode, train  # noqa: E402
from tests._v2_runs import corpus, recipe, small_net  # noqa: E402


def test_a_swap_moves_the_pointed_cards_names_and_nothing_else():
    c = corpus(recipe())
    found = [(e, s) for e in c.examples if e.steps and (s := v2_health.swapped(e.enc, e.steps[0].open)) is not None]
    assert found
    for e, (other, places) in found:
        moved = other.leaf_row != e.enc.leaf_row
        assert moved.any() and (e.enc.leaf_kind[moved] == encode.CARD).all() and set(places) <= set(e.steps[0].open)
        assert sorted(other.leaf_row) == sorted(e.enc.leaf_row)
        for name in ("leaf_tok", "leaf_kind", "leaf_path", "leaf_num", "opt_tok"):
            assert np.array_equal(getattr(other, name), getattr(e.enc, name))


@torch.no_grad()
def test_the_trunks_figures_tell_a_stuck_attention_from_a_new_one():
    c: train.Corpus = corpus(recipe())
    net = small_net().eval()
    encs, steps = [e.enc for e in c.examples[:8]], [e.steps for e in c.examples[:8]]
    growth, entropy, stuck = v2_health.trunk(net, encs, steps)
    assert 1 <= growth < 5 and 0.8 < entropy <= 1 and stuck < 0.05
    for name, p in net.trunk.named_parameters():
        if name.endswith("in_proj_weight"):
            p *= 100
    _, low, high = v2_health.trunk(net, encs, steps)
    assert low < 0.5 and high > 0.2
