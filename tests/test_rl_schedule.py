"""The trainer's epoch schedule: the replay subsample and the batch order (`RlTrajectories.schedule`)."""

import random
from collections import Counter

from anvil.training.rl import RlTrajectories

GAMES = [list(range(300)), list(range(300)), list(range(120))]
WEIGHTS = [0.33, 0.33, 1.0]


def _ds(seed: int, shuffle_seed: int | None = None) -> RlTrajectories:
    ds = object.__new__(RlTrajectories)
    ds.weights, ds.seed, ds.shuffle_seed = WEIGHTS, seed, shuffle_seed
    return ds


def _one_stream(seed: int, epoch: int) -> list[tuple[int, int]]:
    """The schedule as the loops have always drawn it: one stream for the subsample and the shuffle."""
    rng = random.Random(seed + epoch)
    out = []
    for si, (gs, w) in enumerate(zip(GAMES, WEIGHTS)):
        for g in gs:
            out += [(si, g)] * (int(w) + (1 if rng.random() < w - int(w) else 0))
    rng.shuffle(out)
    return out


def test_unset_shuffle_seed_keeps_the_one_stream_schedule():
    for seed, epoch in ((0, 0), (64, 0), (264, 1)):
        assert _ds(seed).schedule(GAMES, epoch) == _one_stream(seed, epoch)


def test_shuffle_seed_changes_the_order_and_not_the_games():
    base = _ds(64).schedule(GAMES, 0)
    a, b = _ds(64, 1).schedule(GAMES, 0), _ds(64, 2).schedule(GAMES, 0)
    assert Counter(a) == Counter(b) == Counter(base)
    assert a != b and a != base


def test_seed_changes_the_games_under_one_shuffle_seed():
    a, b = _ds(64, 1).schedule(GAMES, 0), _ds(264, 1).schedule(GAMES, 0)
    assert Counter(a) != Counter(b)
