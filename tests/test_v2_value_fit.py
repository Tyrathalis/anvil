"""The value head's own fit (`scripts/v2_value_features.py`, `scripts/v2_value_fit.py`; `O-229`)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import v2_value_features as F  # noqa: E402
import v2_value_fit as V  # noqa: E402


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
