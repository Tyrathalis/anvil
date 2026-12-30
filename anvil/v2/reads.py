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
unscored, missing or answered in part by a fault scores 1 for the second
side. A verdict that holds only without its lost games is not a verdict.

An ask the server answered `unfit` is a handover and no fault (contracts
2.2.2): the checkpoint's fit record keeps the task from the network, and the
heuristic answers it by design. Such asks are counted apart, by callback, and
a game that holds one is not lost.

The restatement is the lowest the mean over EVERY key can be, and it is no
bound on the plain figure, which is a mean over the scored pairs alone. A key
the first side lost and the second side lost the game of restates at 0, so a
plain figure below zero can restate higher. It is the test of a verdict that
the first side is above; a rule that the first side is below is registered
on the plain figure.

A figure's `se` takes two games of one pairing key as one draw. The fits of
an arm read on one set of seeds share each deal, and fits paired with one
reference share the reference's game, so their rows are not independent:
with F fits and one reference the per-row error is short by about
sqrt((F + 1) / 2). `se` is clustered on the key wherever a key is met twice
and is the plain standard error of the rows otherwise, where the two are the
same number. `se_decks` is the error with the decks as a sample (`dyadic_se`).

A read of several fits prints the split of its variance into game, deck and
training run (`anvil.v2.variance`).
"""

from __future__ import annotations

import dataclasses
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
    faults: tuple[tuple[str, int], ...] = ()         # the end record's faults, by reason, `unfit` left out
    ident: tuple[tuple[str, str], ...] = ()          # the header's fork commit, pool and format
    handed: tuple[tuple[str, int], ...] = ()         # the asks handed to the heuristic (`unfit`), by callback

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
    handed: Counter[str] = Counter()
    for f in (frame.end or {}).get("faults") or []:
        if f.get("why") == store.HANDED:
            handed[str(f.get("cb", ""))] += int(f.get("n", 0))
        else:
            by_reason[str(f.get("why", ""))] += int(f.get("n", 0))
    return GameEnd(frame.run, frame.worker, frame.g, game.get("seed"),
                   tuple(p.get("deck", "") for p in players), tuple(p.get("ans", "") for p in players),
                   tuple(p.get("ckpt") for p in players),
                   outcome.classify_end(frame.end, len(players)),
                   tuple(sorted(by_reason.items())), _ident(game), tuple(sorted(handed.items())))


def ends(run: str | Path) -> Iterator[GameEnd]:
    """Every game of a run directory with its end, reading the first and the
    last record of each frame and none between. A pool or a format the frame's
    header leaves blank is the run manifest's, where the run has one."""
    run = Path(run)
    if not has_frames(run):
        raise ValueError(f"{run} holds no v2 frame")
    stated: dict[str, str] = {}
    if (run / "run.json").exists():
        stated = dict(_ident(json.loads((run / "run.json").read_text()), "pool_version"))
    for row in store.rows(run, by_worker=True):
        lines = store.read_raw(row).splitlines()
        game = json.loads(lines[0])
        store.check_header(game)
        last = json.loads(lines[-1]) if len(lines) > 1 else {}
        records = [game] + ([last] if last.get("k") == "end" else [])
        end = game_end(store.Frame(row.run, row.worker, row.g, records))
        blank = [k for k, v in end.ident if not v and k != "fork_commit" and stated.get(k)]
        if blank:
            end = dataclasses.replace(end, ident=tuple((k, v or stated.get(k, "")) if k in blank else (k, v)
                                                       for k, v in end.ident))
        yield end


def has_frames(run: str | Path) -> bool:
    return bool(store.index_files(run))


def row_ends(run: str | Path) -> Iterator[GameEnd]:
    """Every game of an old-bridge run from its `games.jsonl`, scored through
    `outcome.classify`. The manifest's bridged seat is the seat a checkpoint
    played; a run that bridged both seats or neither has no model seat. A deck
    is named as a frame names it, without the file's suffix."""
    run = Path(run)
    if not (run / "run.json").exists() or not (run / "games.jsonl").exists():
        raise ValueError(f"{run} holds neither v2 frames nor an old-bridge run's run.json and games.jsonl")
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
    """Games by kind, caps by reason and voids by cause, the games a
    fault answered in, and those with an ask handed to the heuristic."""
    kinds: Counter[str] = Counter()
    caps: Counter[str] = Counter()
    voids: Counter[str] = Counter()
    stops: Counter[str] = Counter()
    faults: Counter[str] = Counter()
    handed: Counter[str] = Counter()
    n = faulted = handed_games = 0
    for g in games:
        o = g.outcome
        n += 1
        faulted += g.faulted > 0
        faults.update(dict(g.faults))
        handed_games += bool(g.handed)
        handed.update(dict(g.handed))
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
            "faulted_games": faulted, "faults": dict(sorted(faults.items())),
            "handed_games": handed_games, "handed": dict(sorted(handed.items()))}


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


def dyadic_se(values: Sequence[float], decks: Sequence[Sequence[str]]) -> float:
    """The standard error of the mean with the decks as a sample: two games
    are dependent when they share a deck in any seat (the dyadic-robust
    estimator of Aronow, Samii and Assenova, 2015, for two-seat games).

    A deck is met in the read seat and across the table. Clustering on the
    read seat's deck alone takes its games across the table as independent of
    it: where a deck's strength helps the seat that plays it and hurts the
    seat that faces it, the two cancel in a round robin and that error is far
    too large, and where an arm's edge depends on the deck it faces it is too
    small. This estimator sums the products of residuals over every pair of
    games that share a deck, once a pair. It is NaN with fewer than three
    decks, and where the sum comes out below zero."""
    n = len(values)
    if n == 0:
        return float("nan")
    mean = sum(values) / n
    by_deck: dict[str, float] = {}
    by_matchup: dict[tuple[str, ...], float] = {}
    for v, ds in zip(values, decks, strict=True):
        names = tuple(sorted(set(ds)))
        for d in names:
            by_deck[d] = by_deck.get(d, 0.0) + (v - mean)
        if len(names) > 1:                    # such a pair of games shares two decks, and is counted once
            by_matchup[names] = by_matchup.get(names, 0.0) + (v - mean)
    if len(by_deck) < 3:
        return float("nan")
    total = sum(x * x for x in by_deck.values()) - sum(x * x for x in by_matchup.values())
    return math.sqrt(total) / n if total >= 0 else float("nan")


def figure(values: Sequence[float], clusters: Sequence[Any], keys: Sequence[Any] | None = None,
           decks: Sequence[Sequence[str]] | None = None) -> dict[str, Any]:
    """A mean with its errors. `se` is over games, with two rows of one key
    taken as one draw (module docstring); `se_rows` is then the error that
    takes every row as independent, and is short."""
    n = len(values)
    shared = keys is not None and len(set(keys)) < n
    out = {"n": n, "mean": sum(values) / n if n else float("nan"),
           "se": clustered_se(values, keys) if shared and keys is not None else standard_error(values),
           "se_matchup": clustered_se(values, clusters), "matchups": len(set(clusters))}
    if shared:
        out["se_rows"] = standard_error(values)
    if decks is not None:
        out["se_decks"] = dyadic_se(values, decks)
    return out


def _fig(rows: Sequence[tuple[float, GameEnd, int]]) -> dict[str, Any]:
    return figure([v for v, _, _ in rows], [g.matchup for _, g, _ in rows],
                  [(g.seed, g.decks, seat) for _, g, seat in rows], [g.decks for _, g, _ in rows])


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
    return {"answerer": answerer, **_fig(rows),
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


def mirrored(games: Iterable[GameEnd], of: Iterable[GameEnd], answerer: str) -> list[GameEnd]:
    """Games the heuristic played on both seats, as a reference for the seat `answerer` played in the same games of
    `of`: that seat is named `answerer`'s, so that a paired read joins the two. The figure is then the difference two
    players make with one deck from one seat. A game `of` does not hold is left as it is, and pairs with nothing."""
    seat = {(g.seed, g.decks): s[0] for g in of if len(s := g.seats_of(answerer)) == 1}
    out = []
    for g in games:
        if set(g.answerers) != {"stock"}:
            raise ValueError(f"game {g.g} of run {g.run} is no mirror: {g.answerers} played it")
        at = seat.get((g.seed, g.decks))
        out.append(g if at is None else dataclasses.replace(
            g, answerers=tuple(answerer if i == at else a for i, a in enumerate(g.answerers))))
    return out


def by_deck(rows: Iterable[tuple[float, GameEnd, int]]) -> dict[str, dict[str, Any]]:
    """The figure of each deck the read seat played."""
    decks: dict[str, list[float]] = {}
    for v, g, seat in rows:
        decks.setdefault(g.decks[seat], []).append(v)
    return {d: {"n": len(v), "mean": sum(v) / len(v), "se": standard_error(v)} for d, v in sorted(decks.items())}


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
             ) -> tuple[list[float], list[tuple[str, ...]], Counter, list[tuple]]:
    """Every key either side holds, the lost ones at their worst for the first
    side: its void, unscored, missing or faulted game scores 0, and the second
    side's void, unscored, missing or faulted game scores 1 for the second
    side. The keys are returned in the rows' order."""
    worst, clusters, against, keys = [], [], Counter(), []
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
        elif gb.faulted:
            against["b_faulted"] += 1
            sb = 1.0
        else:
            sb = gb.outcome.scores[seat]
        worst.append(sa - sb)
        clusters.append((ga or gb).matchup)             # type: ignore[union-attr]
        keys.append(key)
    return worst, clusters, against, keys


def restated_figure(worst: Sequence[float], clusters: Sequence[Any], keys: Sequence[tuple]) -> dict[str, Any]:
    """The restated rows as a figure; a key holds its decks second."""
    return figure(worst, clusters, keys, [k[1] for k in keys])


def restated_rows(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str
                  ) -> tuple[list[float], list[tuple[str, ...]], list[tuple]]:
    """The restated differences of a paired read with their matchups and their
    keys, for a caller that pools several pairings (`restated_figure`)."""
    worst, clusters, _, keys = _restate(_keyed(a, answerer), _keyed(b, answerer))
    return worst, clusters, keys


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
            lost["both" if x.scores is None and y.scores is None else "a" if x.scores is None else "b"] += 1
            continue
        rows.append((x.scores[key[2]] - y.scores[key[2]], left[key], key[2]))
    worst, clusters, against, keys = _restate(left, right)
    info = {"joined": len(both), "only_a": len(set(left) - set(right)), "only_b": len(set(right) - set(left)),
            "unscored_in": dict(lost),
            "restated": {**restated_figure(worst, clusters, keys), "counted_against": dict(sorted(against.items()))},
            "tally_a": tally(left.values()), "tally_b": tally(right.values()),
            "identity": {"a": identity(left.values()), "b": identity(right.values())}}
    return rows, info


def paired(a: Iterable[GameEnd], b: Iterable[GameEnd], answerer: str) -> dict[str, Any]:
    """`a` minus `b` in the score of `answerer`'s seat, over the games both
    runs played and scored, joined on the seed, the decks in seat order and
    the seat. A key met twice in one run is refused: the join would be a guess."""
    rows, info = paired_rows(a, b, answerer)
    return {"answerer": answerer, **_fig(rows), **info}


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
    variance by the deck it plays.

    The model has one deck factor and a game has two decks. The split says
    how much of the variance a unit's groups carry; its `se_all` takes those
    groups as independent draws, which they are not where a deck is also met
    across the table. The error of a mean with the decks as a sample is the
    figure's `se_decks`, and the split's `se_all` is not to be read for it."""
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
    games (two runs' rows of one key are one draw), by matchup and with the
    decks as a sample, each run's own figure, and the variance split, whose
    `se_runs` is the error to read when the runs are fits of one recipe."""
    every = [row for rows in rows_by_run.values() for row in rows]
    return {**_fig(every),
            "by_run": {run: _fig(rows) for run, rows in rows_by_run.items()},
            "split": variance_split(rows_by_run, unit)}
