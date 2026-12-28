"""The value head's own fit (`scripts/v2_value_features.py`, `scripts/v2_value_fit.py`; `O-229`)."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import v2_value_branch as X  # noqa: E402
import v2_value_features as F  # noqa: E402
import v2_value_fit as V  # noqa: E402

from anvil.v2.net import ValueBranch  # noqa: E402


def test_the_places_are_pairs_of_neighbours_one_from_each_part_and_none_twice():
    for n in (17, 18, 40, 263):
        got = F.places(n, 8, np.random.default_rng(n))
        assert len(got) == 16 and len(set(got)) == 16 and got == sorted(got) and 0 <= got[0] and got[-1] < n
        assert all(b == a + 1 for a, b in zip(got[::2], got[1::2]))
    assert F.places(12, 8, np.random.default_rng(0)) == list(range(12))
    assert F.places(300, 0, np.random.default_rng(0)) == list(range(300))


def test_the_jitters_share_is_none_for_a_random_walk_and_whole_for_noise_on_a_steady_value():
    rng = np.random.default_rng(0)
    nxt = np.r_[np.ones(199_999, bool), False]
    walk = np.concatenate([np.cumsum(rng.normal(0, 0.01, 100)) for _ in range(2000)])
    ends = nxt & (np.arange(len(walk)) % 100 != 99)
    assert abs(V.jitter(walk, ends)[0]) < 0.03
    assert abs(V.jitter(rng.normal(0, 0.1, 200_000), nxt)[0] - 1.0) < 0.03


def test_the_error_takes_a_game_as_one_draw():
    game = np.repeat(np.arange(50), 20)
    x = np.repeat(np.random.default_rng(1).normal(size=50), 20)
    mean, se = V.by_game(x, game)
    assert np.isclose(mean, x.mean()) and np.isclose(se, x[::20].std() / 50 ** 0.5)


def test_a_branch_with_silent_layers_is_the_head_on_both_vectors_and_padding_changes_nothing():
    torch.manual_seed(0)
    b = ValueBranch(32, 4, 2)
    feats, pad = torch.randn(3, 9, 32), torch.zeros(3, 9, dtype=torch.bool)
    pad[1, 6:] = True
    moved = feats.clone()
    moved[1, 6:] = 7.0
    assert torch.allclose(b(feats, pad), b(moved, pad), atol=1e-5)
    with torch.no_grad():
        for each in b.layers:
            each.self_attn.out_proj.weight.zero_()      # type: ignore[union-attr]
            each.self_attn.out_proj.bias.zero_()        # type: ignore[union-attr]
            each.linear2.weight.zero_()                 # type: ignore[union-attr]
            each.linear2.bias.zero_()                   # type: ignore[union-attr]
    one = ValueBranch(32, 4, 0)
    one.head = b.head
    assert torch.allclose(b(feats, pad), one(feats, pad), atol=1e-5)


def test_a_batch_holds_every_pair_once_a_pass_with_its_halves_side_by_side():
    c = SimpleNamespace(next=np.tile([True, False], 64), n_tok=np.arange(128) % 50)
    draws = X.pair_batches(c, np.random.default_rng(0), pairs=16, micro=4)      # type: ignore[arg-type]
    seen = []
    for _ in range(4):
        parts = next(draws)
        assert [len(p) for p in parts] == [8] * 4
        for p in parts:
            assert (p[4:] == p[:4] + 1).all()
            seen += list(p[:4])
    assert sorted(seen) == list(range(0, 128, 2))


def test_a_part_of_long_choices_holds_fewer_of_them():
    c = SimpleNamespace(next=np.tile([True, False], 64), n_tok=np.repeat([100, 5000], 64))
    parts = next(X.pair_batches(c, np.random.default_rng(0), pairs=64, micro=32))      # type: ignore[arg-type]
    assert sorted(np.concatenate(parts)) == list(range(128))
    assert all(len(p) * c.n_tok[p].max() <= X.TOKENS for p in parts) and max(map(len, parts)) == 64
