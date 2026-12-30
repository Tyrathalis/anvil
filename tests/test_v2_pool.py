"""What a v2 script draws from a pool: scripts/v2_pool.sh, the loop's table and the held-out read's matchups."""

from __future__ import annotations

import subprocess
from collections import Counter
from pathlib import Path

import pytest

from anvil.bridge.harness.pairs import heldout_schedule
from anvil.v2 import loop

REPO = Path(__file__).resolve().parents[1]
HELD, TRAIN = [f"h{i}" for i in range(18)], [f"t{i}" for i in range(160)]


def shell(pool: str) -> list[str]:
    out = subprocess.run(["bash", "-c", '. scripts/v2_pool.sh; printf "%s\\n" "${POOL_ARGS[@]}"'], cwd=REPO,
                         env={"PATH": "/usr/bin:/bin", "POOL": pool}, capture_output=True, text=True, check=True)
    return out.stdout.split()


@pytest.mark.parametrize("pool", loop.POOLS)
def test_the_loop_and_the_scripts_draw_a_pools_decks_alike(pool):
    assert shell(pool) == loop.POOLS[pool]


def test_a_pool_that_is_not_known_is_refused():
    with pytest.raises(subprocess.CalledProcessError):
        shell("modern")


def test_every_heldout_deck_plays_as_often_and_meets_no_deck_twice():
    pairs = heldout_schedule(HELD, TRAIN, 2500, 7)
    assert len(pairs) == len(set(pairs)) == 2500
    n = Counter(h for h, _ in pairs)
    assert set(n) == set(HELD) and max(n.values()) - min(n.values()) <= 1
    assert {t for _, t in pairs} == set(TRAIN)


def test_the_heldout_schedule_is_a_function_of_its_seed_and_grows_at_its_end():
    pairs = heldout_schedule(HELD, TRAIN, 100, 7)
    assert pairs == heldout_schedule(HELD[::-1], TRAIN[::-1], 300, 7)[:100] != heldout_schedule(HELD, TRAIN, 100, 8)


def test_a_deck_on_both_sides_is_refused():
    with pytest.raises(SystemExit):
        heldout_schedule(HELD, [*TRAIN, "h3"], 10, 7)
