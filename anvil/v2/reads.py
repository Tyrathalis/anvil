"""v2's reads keep score through `anvil.outcome` (ADR-0141, point 8; `O-093`, `O-078`).

A read of v2's frames takes each game's end from the frame's `end` record
through `outcome.classify_end` and from nowhere else, and prints beside its
figure the games by kind, the caps by reason and the voids by cause. A
figure has two standard errors: over games, and clustered by matchup (the
two decks, whichever seat each sat in), since a matchup's games are not
independent draws.

A paired read joins two runs on the game's seed, its decks in seat order and
the seat the read is about, and reads the difference in that seat's score
over the pairs both runs scored. A pair one run voided is counted and left
out; it is never scored a half.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

from anvil import outcome
from anvil.v2 import store


@dataclass(frozen=True)
class GameEnd:
    """One game as a read sees it: who sat where, and how it ended."""

    run: str
    worker: str
    g: int
    seed: Any
    decks: tuple[str, ...]
    answerers: tuple[str, ...]
    checkpoints: tuple[str | None, ...]
    outcome: outcome.Outcome

    @property
    def matchup(self) -> tuple[str, ...]:
        return tuple(sorted(self.decks))

    def seats_of(self, answerer: str) -> list[int]:
        return [i for i, a in enumerate(self.answerers) if a == answerer]


def game_end(frame: store.Frame) -> GameEnd:
    game = frame.game
    players = game["players"]
    return GameEnd(frame.run, frame.worker, frame.g, game.get("seed"),
                   tuple(p.get("deck", "") for p in players), tuple(p.get("ans", "") for p in players),
                   tuple(p.get("ckpt") for p in players),
                   outcome.classify_end(frame.end, len(players)))


def ends(run: str | Path) -> Iterator[GameEnd]:
    """Every game of a run directory with its end, reading the first and the
    last record of each frame and none between."""
    import zstandard

    run = Path(run)
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        with open(idx_path.with_name("v2.zst"), "rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(
                    f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                lines = raw.splitlines()
                game = json.loads(lines[0])
                store.check_header(game)
                last = json.loads(lines[-1]) if len(lines) > 1 else {}
                records = [game] + ([last] if last.get("k") == "end" else [])
                yield game_end(store.Frame(run.name, idx_path.parent.name, row["g"], records))


def tally(games: Iterable[GameEnd]) -> dict[str, Any]:
    """Games by kind, caps by reason and voids by cause."""
    kinds: Counter[str] = Counter()
    caps: Counter[str] = Counter()
    voids: Counter[str] = Counter()
    stops: Counter[str] = Counter()
    n = 0
    for g in games:
        o = g.outcome
        n += 1
        kinds[o.kind] += 1
        if o.kind == outcome.CAP:
            caps[o.cause] += 1
        elif o.kind == outcome.VOID:
            voids[o.cause] += 1
        elif o.kind == outcome.STOP:
            stops[o.cause] += 1
    return {"games": n, "scored": sum(kinds[k] for k in (outcome.WIN, outcome.RULES_DRAW, outcome.CAP)),
            "kinds": {k: kinds[k] for k in outcome.KINDS}, "caps": dict(sorted(caps.items())),
            "voids": dict(sorted(voids.items())), "stops": dict(sorted(stops.items()))}


def standard_error(values: Sequence[float]) -> float:
    n = len(values)
    if n < 2:
        return float("nan")
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1) / n)


def clustered_se(values: Sequence[float], clusters: Sequence[Any]) -> float:
    """The standard error of the mean with errors clustered on `clusters`:
    the sandwich estimator over cluster sums, with the G / (G - 1) factor
    (as `scripts/paired_arms.py` has it). NaN with fewer than two clusters."""
    n = len(values)
    if n == 0:
        return float("nan")
    mean = sum(values) / n
    sums: dict[Any, float] = {}
    for v, c in zip(values, clusters, strict=True):
        sums[c] = sums.get(c, 0.0) + (v - mean)
    g = len(sums)
    if g < 2:
        return float("nan")
    return math.sqrt(g / (g - 1) * sum(s * s for s in sums.values())) / n


def figure(values: Sequence[float], clusters: Sequence[Any]) -> dict[str, Any]:
    n = len(values)
    return {"n": n, "mean": sum(values) / n if n else float("nan"),
            "se": standard_error(values), "se_matchup": clustered_se(values, clusters),
            "matchups": len(set(clusters))}


def seat_scores(games: Iterable[GameEnd], answerer: str) -> dict[str, Any]:
    """The mean score of the seats `answerer` played, over the scored games,
    with the tally of every game read. A game where it played both seats, or
    neither, has no seat to read and is counted apart."""
    games = list(games)
    values, clusters, unread = [], [], 0
    for g in games:
        seats = g.seats_of(answerer)
        if len(seats) != 1:
            unread += 1
            continue
        if g.outcome.scores is not None:
            values.append(g.outcome.scores[seats[0]])
            clusters.append(g.matchup)
    return {"answerer": answerer, **figure(values, clusters), "no_single_seat": unread,
            "tally": tally(games)}


def pair_key(g: GameEnd, answerer: str) -> tuple | None:
    seats = g.seats_of(answerer)
    return (g.seed, g.decks, seats[0]) if len(seats) == 1 else None


def paired(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str) -> dict[str, Any]:
    """`a` minus `b` in the score of `answerer`'s seat, over the games both
    runs played and scored, joined on the seed, the decks in seat order and
    the seat. A key met twice in one run is refused: the join would be a guess."""
    sides = []
    for games in (a, b):
        by: dict[tuple, GameEnd] = {}
        for g in games:
            key = pair_key(g, answerer)
            if key is None:
                continue
            if key in by:
                raise ValueError(f"two games of run {g.run} share the pairing key {key}")
            by[key] = g
        sides.append(by)
    left, right = sides
    both = sorted(set(left) & set(right), key=repr)
    diffs, clusters, lost = [], [], Counter()
    for key in both:
        x, y = left[key].outcome, right[key].outcome
        if x.scores is None or y.scores is None:
            lost["a" if x.scores is None else "b"] += 1
            continue
        seat = key[2]
        diffs.append(x.scores[seat] - y.scores[seat])
        clusters.append(left[key].matchup)
    return {"answerer": answerer, **figure(diffs, clusters), "joined": len(both),
            "only_a": len(set(left) - set(right)), "only_b": len(set(right) - set(left)),
            "unscored_in": dict(lost), "tally_a": tally(left.values()), "tally_b": tally(right.values())}
