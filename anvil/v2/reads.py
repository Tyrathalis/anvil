"""v2's reads keep score through `anvil.outcome` (ADR-0141, point 8; `O-093`, `O-078`).

A read of v2's frames takes each game's end from the frame's `end` record
through `outcome.classify_end` and from nowhere else, and prints beside its
figure the games by kind, the caps by reason and the voids by cause. A
figure has two standard errors: over games, and clustered by matchup (the
two decks, whichever seat each sat in), since a matchup's games are not
independent draws.

A reference that plays through the old bridge writes no frame. Its games
are read from the run's `games.jsonl` through `outcome.classify`
(`row_ends`), so both sides of a read are scored by the one module, and the
seat the checkpoint played is the run manifest's bridged seat.

A paired read joins two runs on the game's seed, its decks in seat order and
the seat the read is about, and reads the difference in that seat's score
over the pairs both runs scored. A pair one run voided is counted and left
out; it is never scored a half. Beside the figure the read is **restated
with every lost game counted against it** (the plan's rule for a verdict):
a game of the first side that is void, unscored, missing or answered in part
by a fault scores 0 for it, and a game of the second side that is void,
unscored or missing scores 1 for the second side. A verdict that holds only
without its lost games is not a verdict.

A read of several fits prints the split of its variance into game, deck and
training run (`anvil.v2.variance`).
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping, Sequence

from anvil import outcome
from anvil.v2 import store, variance

IDENT = ("fork_commit", "pool", "fmt")       # what says two runs played one game under one engine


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
    faults: tuple[tuple[str, int], ...] = ()         # the end record's faults, by reason
    ident: tuple[tuple[str, str], ...] = ()          # the header's fork commit, pool and format

    @property
    def matchup(self) -> tuple[str, ...]:
        return tuple(sorted(self.decks))

    @property
    def faulted(self) -> int:
        """Asks of this game a fault answered in the model's place."""
        return sum(n for _, n in self.faults)

    def seats_of(self, answerer: str) -> list[int]:
        return [i for i, a in enumerate(self.answerers) if a == answerer]


def _ident(source: Mapping[str, Any], pool_key: str = "pool") -> tuple[tuple[str, str], ...]:
    """The fork commit by its first ten digits, as a frame's header writes it."""
    out = {"fork_commit": str(source.get("fork_commit") or "")[:10], "pool": str(source.get(pool_key) or ""),
           "fmt": str(source.get("fmt") or source.get("format") or "")}
    return tuple(out.items())


def game_end(frame: store.Frame) -> GameEnd:
    game = frame.game
    players = game["players"]
    by_reason: Counter[str] = Counter()
    for f in (frame.end or {}).get("faults") or []:
        by_reason[str(f.get("why", ""))] += int(f.get("n", 0))
    return GameEnd(frame.run, frame.worker, frame.g, game.get("seed"),
                   tuple(p.get("deck", "") for p in players), tuple(p.get("ans", "") for p in players),
                   tuple(p.get("ckpt") for p in players),
                   outcome.classify_end(frame.end, len(players)),
                   tuple(sorted(by_reason.items())), _ident(game))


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


def has_frames(run: str | Path) -> bool:
    return any(Path(run).glob("workers/*/v2.idx.jsonl"))


def row_ends(run: str | Path) -> Iterator[GameEnd]:
    """Every game of an old-bridge run from its `games.jsonl`, scored through
    `outcome.classify`. The manifest's bridged seat is the seat a checkpoint
    played; a run that bridged both seats or neither has no model seat. A deck
    is named as a frame names it, without the file's suffix."""
    run = Path(run)
    manifest = json.loads((run / "run.json").read_text())
    seat = str(manifest.get("bridge_seats"))
    ident = _ident(manifest, "pool_version")
    for line in (run / "games.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        decks = tuple(str(d).removesuffix(".dck") for d in row.get("decks") or ())
        answerers = tuple("model" if str(i) == seat else "stock" for i in range(len(decks)))
        yield GameEnd(run.name, "", int(row["i"]), row.get("seed"), decks, answerers,
                      (None,) * len(decks), outcome.classify(row), (), ident)


def run_ends(run: str | Path, source: str = "auto") -> Iterator[GameEnd]:
    """A run's games from its frames, or from its rows when it wrote none.
    `source` is `frames`, `rows` or `auto`."""
    if source not in ("auto", "frames", "rows"):
        raise ValueError(f"a run is read from frames or rows, not {source!r}")
    if source == "frames" or (source == "auto" and has_frames(run)):
        return ends(run)
    return row_ends(run)


def tally(games: Iterable[GameEnd]) -> dict[str, Any]:
    """Games by kind, caps by reason and voids by cause, and the games a
    fault answered in."""
    kinds: Counter[str] = Counter()
    caps: Counter[str] = Counter()
    voids: Counter[str] = Counter()
    stops: Counter[str] = Counter()
    faults: Counter[str] = Counter()
    n = faulted = 0
    for g in games:
        o = g.outcome
        n += 1
        faulted += g.faulted > 0
        faults.update(dict(g.faults))
        kinds[o.kind] += 1
        if o.kind == outcome.CAP:
            caps[o.cause] += 1
        elif o.kind == outcome.VOID:
            voids[o.cause] += 1
        elif o.kind == outcome.STOP:
            stops[o.cause] += 1
    return {"games": n, "scored": sum(kinds[k] for k in (outcome.WIN, outcome.RULES_DRAW, outcome.CAP)),
            "kinds": {k: kinds[k] for k in outcome.KINDS}, "caps": dict(sorted(caps.items())),
            "voids": dict(sorted(voids.items())), "stops": dict(sorted(stops.items())),
            "faulted_games": faulted, "faults": dict(sorted(faults.items()))}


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


def deck_unit(g: GameEnd, seat: int, unit: str) -> Any:
    """What a game is grouped by in the variance split: its matchup, the read
    seat's deck, or the deck it faced."""
    if unit == "matchup":
        return g.matchup
    if unit == "deck":
        return g.decks[seat]
    if unit == "opponent":
        return tuple(d for i, d in enumerate(g.decks) if i != seat)
    raise ValueError(f"a game is grouped by matchup, deck or opponent, not {unit!r}")


def seat_rows(games: Iterable[GameEnd], answerer: str) -> tuple[list[tuple[float, GameEnd, int]], int]:
    """The score of `answerer`'s seat in each scored game where it played
    one seat, and the count of games where it played both or neither."""
    rows, unread = [], 0
    for g in games:
        seats = g.seats_of(answerer)
        if len(seats) != 1:
            unread += 1
        elif g.outcome.scores is not None:
            rows.append((g.outcome.scores[seats[0]], g, seats[0]))
    return rows, unread


def seat_scores(games: Iterable[GameEnd], answerer: str) -> dict[str, Any]:
    """The mean score of the seats `answerer` played, over the scored games,
    with the tally of every game read. A game where it played both seats, or
    neither, has no seat to read and is counted apart."""
    games = list(games)
    rows, unread = seat_rows(games, answerer)
    return {"answerer": answerer, **figure([v for v, _, _ in rows], [g.matchup for _, g, _ in rows]),
            "no_single_seat": unread, "tally": tally(games), "identity": identity(games)}


def identity(games: Iterable[GameEnd]) -> dict[str, list[str]]:
    """The fork commits, pools and formats a side's games were played on."""
    seen: dict[str, set[str]] = {k: set() for k in IDENT}
    for g in games:
        for k, v in g.ident:
            seen[k].add(v)
    return {k: sorted(v) for k, v in seen.items()}


def pair_key(g: GameEnd, answerer: str) -> tuple | None:
    seats = g.seats_of(answerer)
    return (g.seed, g.decks, seats[0]) if len(seats) == 1 else None


def _keyed(games: Iterable[GameEnd], answerer: str) -> dict[tuple, GameEnd]:
    by: dict[tuple, GameEnd] = {}
    for g in games:
        key = pair_key(g, answerer)
        if key is None:
            continue
        if key in by:
            raise ValueError(f"two games of run {g.run} share the pairing key {key}")
        by[key] = g
    return by


def _restate(left: Mapping[tuple, GameEnd], right: Mapping[tuple, GameEnd]
             ) -> tuple[list[float], list[tuple[str, ...]], Counter]:
    """Every key either side holds, the lost ones at their worst for the first
    side: its void, unscored, missing or faulted game scores 0, and the second
    side's void, unscored or missing game scores 1 for the second side."""
    worst, clusters, against = [], [], Counter()
    for key in sorted(set(left) | set(right), key=repr):
        ga, gb = left.get(key), right.get(key)
        seat = key[2]
        if ga is None:
            against["a_missing"] += 1
            sa = 0.0
        elif ga.outcome.scores is None:
            against["a_unscored"] += 1
            sa = 0.0
        elif ga.faulted:
            against["a_faulted"] += 1
            sa = 0.0
        else:
            sa = ga.outcome.scores[seat]
        if gb is None:
            against["b_missing"] += 1
            sb = 1.0
        elif gb.outcome.scores is None:
            against["b_unscored"] += 1
            sb = 1.0
        else:
            sb = gb.outcome.scores[seat]
        worst.append(sa - sb)
        clusters.append((ga or gb).matchup)             # type: ignore[union-attr]
    return worst, clusters, against


def restated_rows(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str
                  ) -> tuple[list[float], list[tuple[str, ...]]]:
    """The restated differences of a paired read with their matchups, for a
    caller that pools several pairings."""
    worst, clusters, _ = _restate(_keyed(a, answerer), _keyed(b, answerer))
    return worst, clusters


def paired_rows(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str
                ) -> tuple[list[tuple[float, GameEnd, int]], dict[str, Any]]:
    """`a` minus `b` in the score of `answerer`'s seat for each pair both runs
    scored, with what the join lost and the restatement that counts every lost
    game against `a`."""
    left, right = _keyed(a, answerer), _keyed(b, answerer)
    both = sorted(set(left) & set(right), key=repr)
    rows, lost = [], Counter()
    for key in both:
        x, y = left[key].outcome, right[key].outcome
        if x.scores is None or y.scores is None:
            lost["a" if x.scores is None else "b"] += 1
            continue
        rows.append((x.scores[key[2]] - y.scores[key[2]], left[key], key[2]))
    worst, clusters, against = _restate(left, right)
    info = {"joined": len(both), "only_a": len(set(left) - set(right)), "only_b": len(set(right) - set(left)),
            "unscored_in": dict(lost),
            "restated": {**figure(worst, clusters), "counted_against": dict(sorted(against.items()))},
            "tally_a": tally(left.values()), "tally_b": tally(right.values()),
            "identity": {"a": identity(left.values()), "b": identity(right.values())}}
    return rows, info


def paired(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str) -> dict[str, Any]:
    """`a` minus `b` in the score of `answerer`'s seat, over the games both
    runs played and scored, joined on the seed, the decks in seat order and
    the seat. A key met twice in one run is refused: the join would be a guess."""
    rows, info = paired_rows(a, b, answerer)
    return {"answerer": answerer, **figure([v for v, _, _ in rows], [g.matchup for _, g, _ in rows]), **info}


def t_of(fig: Mapping[str, Any], se: str = "se") -> float:
    """A figure's mean over its standard error; NaN where there is none."""
    s = fig.get(se)
    if s is None or not s > 0 or fig.get("mean") is None or math.isnan(fig["mean"]):
        return float("nan")
    return fig["mean"] / s


def variance_split(rows_by_run: Mapping[str, Sequence[tuple[float, GameEnd, int]]], unit: str = "deck"
                   ) -> dict[str, Any]:
    """The variance of a read's rows by game, deck and run. A run is one fit's
    games (or one pairing of two fits, for a paired read's differences), and
    `unit` is what a deck group is (`deck_unit`). Runs that share seeds are
    split with them, so a deal two runs share is not read as the deck's.

    The default unit is the read seat's own deck. A matchup holds the games
    of both seatings, where the seat's score moves in opposite directions, so
    a seat's score has almost no variance by matchup and most of its deck
    variance by the deck it plays."""
    values, runs, decks, keys = [], [], [], []
    for run, rows in rows_by_run.items():
        for v, g, seat in rows:
            values.append(v)
            runs.append(run)
            decks.append(deck_unit(g, seat, unit))
            keys.append((g.seed, g.decks, seat))
    by_key = Counter(keys)
    shared = len(rows_by_run) > 1 and any(n > 1 for n in by_key.values())
    return {"unit": unit, **variance.split(values, runs, decks, keys if shared else None)}


def pooled(rows_by_run: Mapping[str, Sequence[tuple[float, GameEnd, int]]], unit: str = "deck"
           ) -> dict[str, Any]:
    """Several runs' rows as one figure: the pooled mean with its errors over
    games and by matchup, each run's own figure, and the variance split, whose
    `se_runs` is the error to read when the runs are fits of one recipe."""
    every = [row for rows in rows_by_run.values() for row in rows]
    return {**figure([v for v, _, _ in every], [g.matchup for _, g, _ in every]),
            "by_run": {run: figure([v for v, _, _ in rows], [g.matchup for _, g, _ in rows])
                       for run, rows in rows_by_run.items()},
            "split": variance_split(rows_by_run, unit)}
