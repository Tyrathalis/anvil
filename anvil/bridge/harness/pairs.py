"""Deterministic deck-pair schedule over the pool (census-driver pattern).

Decks sorted by filename, seeded shuffle passes, consecutive pairing;
repeated passes until the requested pair count is met, so every deck appears
with near-uniform frequency (an odd deck count drops one random deck per
pass — harmless across many passes). The schedule is a pure function of
(deck list, n_pairs, seed): run manifests pin all three, and the worker maps
game index -> pair via (index // games_per_pair) % n_pairs.
"""

from __future__ import annotations

import random
import sys
from pathlib import Path

# pinned CURRENT resolver (anvil.pool; never newest-mtime).
# Re-exported: harness callers import it from this module.
from anvil.pool import current_manifest as latest_pool_manifest  # noqa: F401


def pair_schedule(deck_files: list[str], n_pairs: int, seed: int) -> list[tuple[str, str]]:
    if len(deck_files) < 2:
        sys.exit("need at least 2 decks to schedule pairs")
    pairs: list[tuple[str, str]] = []
    rng = random.Random(seed)
    while len(pairs) < n_pairs:
        order = sorted(deck_files)
        rng.shuffle(order)
        it = iter(order)
        pairs.extend(zip(it, it))
    return pairs[:n_pairs]


def write_pairs_file(path: Path, pairs: list[tuple[str, str]]) -> None:
    # Tab-separated: deck names contain spaces and brackets.
    path.write_text("".join(f"{a}\t{b}\n" for a, b in pairs))


def heldout_schedule(held: list[str], train: list[str], n_pairs: int, seed: int) -> list[tuple[str, str]]:
    """A held-out deck against a training deck: every held-out deck once a round, in a shuffled order, each meeting the
    training decks in a shuffled order of its own, so no matchup comes twice before a deck has met them all. A pure
    function of its arguments, and prefix-stable in `n_pairs`."""
    if not held or not train or set(held) & set(train):
        sys.exit("the held-out and the training decks must be two sets with no deck in both")
    foes = {}
    for h in sorted(held):
        foes[h] = sorted(train)
        random.Random(f"{seed}:{h}").shuffle(foes[h])
    pairs: list[tuple[str, str]] = []
    rng, turn = random.Random(seed), 0
    while len(pairs) < n_pairs:
        order = sorted(held)
        rng.shuffle(order)
        pairs.extend((h, foes[h][turn % len(train)]) for h in order)
        turn += 1
    return pairs[:n_pairs]
