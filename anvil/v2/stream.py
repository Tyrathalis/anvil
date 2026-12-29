"""Imitation's games read from disk as they are trained on (`O-217`; docs/design/v2-first-rung.md).

`train.Corpus` holds every encoded position of its games, which a first
rung's corpus cannot be (about 11 MB a game). `Stream` holds a block of games
at a time. The `Trainer` reads either.

**The order is a function of the recipe's salt and the place in the stream.**
The store's games stand in the order they were made in, by their number, and
a budget is the first N of them, so budgets are nested. A pass over the store
puts its games in an order drawn from the salt and the pass's number and cuts
it into blocks of about `Recipe.block_games`. A block's games are read and
encoded, all its examples are shuffled together by a draw from the salt, the
pass and the block, and the steps take them from the front. So a pass meets
every example once, a batch mixes as many games as a block holds, and the
workers decide when a game is ready and never which example comes next.

**The place is three numbers**: the pass, the block and how many of its
examples are taken. A state record holds them, and a run that is continued or
cloned reads that one block again and goes on where it stood. That is the
whole cost of resuming. A clone with another salt has another order from
there, so it can meet a game twice in the pass it was cloned in, or not at
all.

**Memory.** While a block is taken the next one is read, one game for each
worker at a time and at most a block ahead, so at most two blocks are held.

Only the asks imitation learns from are encoded. A position over a registered
limit is left out alone, since imitation reads no trace. A game that does not
read is counted by its key in `refused` and passed over.
"""

from __future__ import annotations

import ctypes
import hashlib
import itertools
import json
import multiprocessing
import signal
from collections import Counter, deque
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

import numpy as np

from anvil.v2 import store, train
from anvil.v2.encode import Encoder, Limits, Tables

_ENCODER: Encoder | None = None
_RECIPE: train.Recipe | None = None
_ASKS = False


def _begin(tables: Tables, limits: Limits, recipe: train.Recipe, asks: bool) -> None:
    """A worker's start. It dies with the trainer, which may be killed with no word to its children."""
    global _ENCODER, _RECIPE, _ASKS
    ctypes.CDLL(None).prctl(1, signal.SIGKILL)          # PR_SET_PDEATHSIG
    _ENCODER, _RECIPE, _ASKS = Encoder(tables, limits), recipe, asks


def _read(row: store.Row) -> train.Corpus:
    assert _ENCODER is not None and _RECIPE is not None
    return read(row, _ENCODER, _RECIPE, _ASKS)


def read(row: store.Row, encoder: Encoder, recipe: train.Recipe, asks: bool = False) -> train.Corpus:
    """One game's examples, as a corpus of its own. Their asks are left out but where `asks` wants
    them: a step reads the arrays, and a menu in words is a large part of what a worker would send."""
    game = train.Corpus.of_row(row, encoder, recipe, learned_only=recipe.source == "imitation")
    if not asks:
        for e in game.examples:
            e.ask = {}
    return game


def gather(runs: Sequence[str | Path], tables: Tables, recipe: train.Recipe, limits: Limits | None = None,
           games: int | None = None, workers: int = 0) -> train.Corpus:
    """The runs' games in memory, whole and in order, as the outcome reads them; `games` is each run's first ones. A
    game that does not read is in `refused` and in no source."""
    limits = limits or Limits(span=recipe.span)
    rows = [r for run in runs for r in store.rows(run)[:games]]
    corpus = train.Corpus()
    if workers:
        with ProcessPoolExecutor(workers, multiprocessing.get_context("spawn"), _begin, (tables, limits, recipe, False)) as pool:
            for game in pool.map(_read, rows, chunksize=2):
                corpus.join(game)
    else:
        encoder = Encoder(tables, limits)
        for row in rows:
            corpus.join(read(row, encoder, recipe))
    corpus.stores = [{**train.store_reference(run, games), "games": len(store.rows(run)[:games]),
                      "encoding": train.encoding_reference(tables, limits, recipe)} for run in runs]
    return corpus


def budget(paths: Sequence[Path], games: int | None) -> list[store.Row]:
    """The first `games` games of the runs by number, or all of them. Each run's must be numbered from 0 with none
    missing or there twice: a run that is still being made has gaps, and the first N rows on file are then not the
    first N games. A game that killed its worker twice is in the run's `skips.json`: its number counts and it has no
    row, so a budget holds the same games whether or not one of them could be played."""
    rows: list[store.Row] = []
    counted = 0
    for p in paths:
        skips = p / "skips.json"
        lost = set(json.loads(skips.read_text())["indices"]) if skips.exists() else set()
        mine = store.rows(p)
        have = Counter(r.g for r in mine)
        n = max([*have, *lost], default=-1) + 1
        if games is not None:
            n = min(n, games - counted)
        for g in range(n):
            if have[g] != (g not in lost):
                raise ValueError(f"{p}: game {g} is missing or there twice; the run is not finished")
        rows += [r for r in mine if r.g < n]
        counted += n
    if not rows:
        raise ValueError(f"no game in {[str(p) for p in paths]}")
    if games is not None and counted < games:
        raise ValueError(f"the runs hold {counted} games and the budget is {games}")
    return rows


def digest(rows: Sequence[store.Row], run: Path) -> str:
    """What names a run's games in a state: the rows read and no others, so a run that grows past its budget is
    still the store."""
    mine = [[str(Path(r.path).relative_to(run)), r.g, r.off, r.clen, r.rlen] for r in rows if Path(r.path).is_relative_to(run)]
    return hashlib.sha256(json.dumps(mine).encode()).hexdigest()


class Stream:
    """The games of one or more run directories, in the order of the runs given and of the games' numbers.
    `games` is the budget: the first N. With `workers` 0 the games are read in this process. `asks` keeps each
    example's ask, which a read by task needs and a step does not."""

    def __init__(self, runs: str | Path | Sequence[str | Path], tables: Tables, recipe: train.Recipe,
                 limits: Limits | None = None, games: int | None = None, workers: int = 4, asks: bool = False):
        if recipe.source != "imitation":
            raise ValueError("the outcome source reads whole games in order, from a corpus in memory")
        paths = [Path(r) for r in ([runs] if isinstance(runs, (str, Path)) else runs)]
        self.recipe, self.limits = recipe, limits or Limits(span=recipe.span)
        self.rows = budget(paths, games)
        self.stores = [{"run": p.name, "limit": games, "reader": "stream", "games_sha256": digest(self.rows, p)}
                       for p in paths]
        self.stores[-1].update(games=len(self.rows), encoding=train.encoding_reference(tables, self.limits, recipe))
        self.examples: dict[int, train.Example] = {}    # the last draw's, by their count since this process began
        self.tracks: dict[int, train.Track] = {}        # the seat-games of the last draw
        self.skipped: Counter[str] = Counter()          # what was left out of the games read, each game once
        self.refused: list[tuple[str, str]] = []
        self.met: set[int] = set()                      # the games read so far, by their place in `rows`
        self.place = {"pass": 0, "block": 0, "at": 0}
        self._block: list[Any] = []
        self._blocks: Iterator[tuple[int, int, list[Any]]] | None = None
        self._drawn = 0
        self._asks = asks
        self._encoder = None if workers else Encoder(tables, self.limits)
        self._ahead = max(1, workers)
        self._pool = ProcessPoolExecutor(
            workers, multiprocessing.get_context("spawn"), _begin, (tables, self.limits, recipe, asks)) if workers else None

    def reference(self) -> list[dict[str, Any]]:
        return self.stores

    def close(self) -> None:
        self._blocks = None
        if self._pool is not None:
            self._pool.shutdown(cancel_futures=True)

    # --- the order -------------------------------------------------------------------

    def blocks(self, pass_: int) -> list[list[int]]:
        """A pass's games, by their places in `rows`, in the blocks it reads them in."""
        order = np.random.default_rng([self.recipe.salt, pass_, 0]).permutation(len(self.rows))
        n = max(1, round(len(order) / self.recipe.block_games))
        return [part.tolist() for part in np.array_split(order, n)]

    def _plan(self, pass_: int, block: int) -> Iterator[tuple[int, int, list[int]]]:
        for p in itertools.count(pass_):
            for b, games in enumerate(self.blocks(p)):
                if p > pass_ or b >= block:
                    yield p, b, games

    def _games(self, games: Iterable[int], ahead: int) -> Iterator[train.Corpus]:
        """The games read, in the order asked for, with at most `ahead` of them read before they are taken."""
        def one(i: int, game: train.Corpus) -> train.Corpus:
            if i not in self.met:
                self.met.add(i)
                self.skipped.update(game.skipped)
                self.refused += game.refused
            return game

        if self._pool is None:
            assert self._encoder is not None
            for i in games:
                yield one(i, read(self.rows[i], self._encoder, self.recipe, self._asks))
            return
        waiting: deque[tuple[int, Future[train.Corpus]]] = deque()
        try:
            for i in games:
                waiting.append((i, self._pool.submit(_read, self.rows[i])))
                if len(waiting) > ahead:
                    j, done = waiting.popleft()
                    yield one(j, done.result())
            while waiting:
                j, done = waiting.popleft()
                yield one(j, done.result())
        finally:
            for _, left in waiting:
                left.cancel()

    def _read_blocks(self, pass_: int, block: int) -> Iterator[tuple[int, int, list[Any]]]:
        plan, again = itertools.tee(self._plan(pass_, block))
        read_ = self._games((i for _, _, games in again for i in games), max(self._ahead, self.recipe.block_games))
        empty, share = 0, self.recipe.share_of()
        for p, b, games in plan:
            rows = [(e, game.tracks[e.track]) for game in itertools.islice(read_, len(games)) for e in game.examples]
            empty = 0 if rows else empty + len(games)
            if empty >= 2 * len(self.rows):         # so many games in a row hold a whole pass
                raise train.StateError("the store holds nothing imitation learns from")
            rng = np.random.default_rng([self.recipe.salt, p, 1 + b])
            order = rng.permutation(len(rows))
            if share:
                order = order[rng.random(len(rows)) < [share.get(str(rows[i][0].task), 1.0) for i in order]]
            yield p, b, [rows[i] for i in order]

    # --- the draw --------------------------------------------------------------------

    def seek(self, place: dict[str, int]) -> None:
        """Stand where `place` says: its block is read again and the examples taken from it are passed over."""
        self._blocks = self._read_blocks(place["pass"], place["block"])
        p, b, self._block = next(self._blocks)
        self.place = {"pass": p, "block": b, "at": min(place["at"], len(self._block))}
        self._block[:self.place["at"]] = [None] * self.place["at"]

    def draw(self, k: int) -> list[int]:
        """The next k examples. `examples` and `tracks` hold them, by the numbers returned, until the next draw."""
        if self._blocks is None:
            self.seek(self.place)
        assert self._blocks is not None
        self.examples, self.tracks = {}, {}
        while len(self.examples) < k:
            at = self.place["at"]
            if at == len(self._block):
                p, b, self._block = next(self._blocks)
                self.place = {"pass": p, "block": b, "at": 0}
                continue
            e, track = self._block[at]
            self._block[at] = None                      # a taken example is held no longer
            self.place["at"] = at + 1
            e.track = self._drawn
            self.examples[self._drawn], self.tracks[self._drawn] = e, track
            self._drawn += 1
        return list(self.examples)

    # --- a store read whole ------------------------------------------------------------

    def whole(self) -> Iterator[train.Corpus]:
        """Every game once, in the store's order: how a held-out store is read."""
        return self._games(range(len(self.rows)), 4 * self._ahead)


def company(games: Sequence[str]) -> float:
    """How alike a batch is: the mean number of other examples of an example's own game beside it."""
    n = Counter(games)
    return sum(m * (m - 1) for m in n.values()) / len(games)


__all__ = ["Stream", "company", "gather", "read"]
