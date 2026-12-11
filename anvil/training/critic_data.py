"""Windows from many stores whose game indices overlap (ADR-0125 layer 2).

A loop writes one store per iteration and opponent kind, each numbering its
games from its own seed stream, so `MultiStore` (one corpus, disjoint indices)
cannot join them. `StoreSetWindows` reads any set of stores of one
(obs_schema, pool) pair as a stream of windows keyed by (store name, game):

- the split is a hash of (store name, game), so a game is in one split for
  good, whatever other stores are named beside it;
- only the model's seats give windows: a store whose name marks a heuristic
  or Monte-Carlo opponent (`...h0`, `...m1`) records that opponent's windows
  too, and a value trained on them is the opponent's, with no input that says
  which is which (the loop's own trainer and the truth banks read model seats);
- each worker walks its share of the games in a seeded order, keeps a
  fraction `keep` of each game's windows (drawn before a window is
  featurized), and passes them through a shuffle buffer, so a batch is not
  eight games' worth of consecutive windows;
- without `shuffle` (validation) the game order and each game's kept windows
  are the same on every pass, so two evals read the same windows;
- a game that fails to featurize is skipped and counted, and the stream
  stops if more than one game in a hundred does;
- with `cycle` the stream runs pass after pass and the buffer is never flushed, each pass in a new
  order with a new draw of each game's windows;
- stores open lazily behind a small cache, so thousands can be named.
- with `keep` under 1 a frame's observations are parsed only for the windows kept, and a loader
  worker runs the garbage collector on a count of games; both are speed alone.

- with `successors` K above 0 each window carries, under `succ`, the windows of its seat's next K
  decisions that the policy trainer would bootstrap over (those with a behaviour-policy record in the
  store's `mu.jsonl`; every window of the seat in a store without that file), for a multi-step value
  target. The windows yielded, their order and their keep draws are those of K = 0. `collate_successors`
  batches the two together;
- with `no_winner_is_loss` a game that ended without a winner is kept as a loss for every seat (the
  policy trainer's reward) and every example says whether its game was decisive.

The windows themselves are `PriorityWindows._examples`' (the same featurizer
the trainers and the bank use), full-visibility when asked, in its value-only
mode: priority action labels are left masked, since a critic trains on the outcome.
"""

from __future__ import annotations

import gc
import glob as _glob
import hashlib
import json
import random
import re
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterator

import torch
from torch.utils.data import IterableDataset, get_worker_info

from anvil.store.trajectories import OBS_SCHEMA_VERSION, TrajectoryStore
from anvil.training.dataset import PriorityWindows, collate

VAL_MOD = 20  # one game in twenty is validation
GC_EVERY = 1024  # games between collections in a loader worker (see `_windows`)


def select_stores(patterns: list[str]) -> list[str]:
    """Store dirs matching any of the globs (a comma inside a pattern splits it), sorted, each once."""
    out: set[str] = set()
    for pat in patterns:
        for one in pat.split(","):
            one = one.strip()
            if one:
                out.update(p for p in _glob.glob(one) if (Path(p) / "manifest.json").exists())
    return sorted(out)


def split_of(store_name: str, g: int) -> str:
    """`val` for one game in twenty, by a hash of the store's name and the game index."""
    h = hashlib.sha256(f"critic:{store_name}:{g}".encode()).digest()
    return "val" if h[0] % VAL_MOD == 0 else "train"


def model_seats(store_name: str) -> set[int] | None:
    """The model's seats by the loop's store naming: `<loop>-iNNNh0-<stamp>` and `...m0-...` seat the model
    first against a heuristic or Monte-Carlo opponent, `...h1` / `...m1` second; any other store is
    self-play (None = every seat)."""
    m = re.search(r"([hm])([01])-\d{8}-\d{6}$", store_name)
    return {int(m.group(2))} if m else None


def store_games(root: str) -> tuple[tuple[int, str | None], list[int]]:
    """A store's (obs_schema, pool_version) and its game indices, from the manifest and the index file
    alone (no frames are opened)."""
    r = Path(root)
    man = json.loads((r / "manifest.json").read_text())
    games = [json.loads(ln)["g"] for ln in (r / "index.jsonl").read_text().splitlines() if ln.strip()]
    return (int(man.get("obs_schema") or OBS_SCHEMA_VERSION), man.get("pool_version")), games


_MU_HEAD = re.compile(rb'\{"g": (\d+), "s": (\d+)[,}]')


def mu_seqs(root: str | Path, games) -> dict[int, int] | None:
    """Per game of `games`, the decision sequence numbers with a behaviour-policy record in the store's
    `mu.jsonl`, as a bitmask (bit s set = a record for sequence s); None when the store has no such file.

    The loop copies an iteration's whole mu file into each of its stores (42 MB, 200,000 rows), and
    `TrajectoryStore.mu_for_game` parses every row to find a store's own (0.8 s a store). Only the two
    leading keys are needed here, so a row is read by its head (0.2 s) and parsed whole only when the head
    is not in the written order. A bitmask keeps a store's index near 70 kB, so one can be held for every
    store named."""
    path = Path(root) / "mu.jsonl"
    if not path.exists():
        return None
    own = set(games)
    out: dict[int, int] = {}
    with open(path, "rb") as fh:
        for line in fh:
            m = _MU_HEAD.match(line)
            if m is not None:
                g, s_ = int(m.group(1)), int(m.group(2))
            else:
                if not line.strip():
                    continue
                r = json.loads(line)
                if "g" not in r or "s" not in r:  # the meta row
                    continue
                g, s_ = int(r["g"]), int(r["s"])
            if g in own:
                out[g] = out.get(g, 0) | (1 << s_)
    return out


def collate_successors(batch: list[dict[str, Any]]) -> dict[str, torch.Tensor]:
    """`collate` of the windows, plus their successors as a second padded batch under `succ.<key>` (the
    successors of window 0 in order, then window 1's, ...) and `succ_n`, the number each window has.
    `split_successors` takes the two apart again."""
    out = collate(batch)
    succ = [s for x in batch for s in x["succ"]]
    out["succ_n"] = torch.tensor([len(x["succ"]) for x in batch], dtype=torch.int64)
    if succ:
        out.update({f"succ.{k}": v for k, v in collate(succ).items()})
    return out


def split_successors(batch: dict[str, torch.Tensor]) -> tuple[dict, dict, torch.Tensor | None]:
    """(windows, successors, succ_n) of a `collate_successors` batch; (the batch, {}, None) of any
    other. The windows' dict then slices along the batch like any `collate` batch."""
    if "succ_n" not in batch:
        return batch, {}, None
    main = {k: v for k, v in batch.items() if k != "succ_n" and not k.startswith("succ.")}
    return main, {k[5:]: v for k, v in batch.items() if k.startswith("succ.")}, batch["succ_n"]


class StoreSetWindows(IterableDataset):
    """A stream of windows over (store, game) pairs; see the module docstring."""

    def __init__(self, stores: list[str], embedding_stem: str | Path, methods: list[str] | None = None,
                 split: str | None = "train", seed: int = 0, full_vis: bool = False, keep: float = 1.0,
                 buffer: int = 0, shuffle: bool = True, max_games: int | None = None,
                 abilities_stem: str | Path | None = None, cache: int = 32, cycle: bool = False,
                 successors: int = 0, no_winner_is_loss: bool = False):
        super().__init__()
        if not stores:
            raise ValueError("StoreSetWindows: no stores")
        self.stores = list(stores)
        self.split, self.seed, self.keep, self.buffer, self.shuffle = split, seed, keep, buffer, shuffle
        self.cache = cache
        self.cycle = cycle
        eras, pairs = set(), []
        for si, root in enumerate(self.stores):
            era, games = store_games(root)
            eras.add(era)
            name = Path(root).name
            pairs.extend((si, g) for g in games if split is None or split_of(name, g) == split)
        if len(eras) > 1:
            # ADR-0102: one featurizer reads one (schema, pool) pair
            raise ValueError(f"StoreSetWindows refuses to join stores of different (obs_schema, pool_version): {sorted(eras, key=str)}")
        if max_games is not None or not shuffle:
            # a seeded order: a subset is a sample of every store, and an unshuffled pass that stops early
            # has not read the stores in name order
            random.Random(seed).shuffle(pairs)
            pairs = pairs[:max_games] if max_games is not None else pairs
        self.pairs = pairs
        self.seats = [model_seats(Path(r).name) for r in self.stores]
        self.skipped = 0
        # the featurizer; its own store spec is never opened
        self.pw = PriorityWindows(self.stores[0], embedding_stem, methods, shuffle_games=False,
                                  full_vis=full_vis, abilities_stem=abilities_stem, value_only=True)
        self.successors = successors
        self.pw.successors = successors
        self.pw.no_winner_is_loss = no_winner_is_loss
        # store number -> its mu index (`mu_seqs`), read on a worker's first game of the store and kept
        self._mu: dict[int, dict[int, int] | None] = {}
        self._epoch = 0

    def __len__(self) -> int:  # games, not windows
        return len(self.pairs)

    def _order(self) -> list[tuple[int, int]]:
        info = get_worker_info()
        pairs = self.pairs[info.id:: info.num_workers] if info is not None else list(self.pairs)
        epoch, self._epoch = self._epoch, self._epoch + 1
        if self.shuffle:
            random.Random(self.seed + 100003 * epoch + (info.id if info else 0)).shuffle(pairs)
        return pairs

    def _windows(self) -> Iterator[dict[str, Any]]:
        opened: OrderedDict[int, TrajectoryStore] = OrderedDict()
        order = self._order()
        epoch = self._epoch if self.shuffle else 0
        self.pw.window_keep = self.keep
        # only the kept windows' observations are parsed (four fifths of a frame is observations)
        self.pw.lazy_obs = self.keep < 1.0
        # A loader worker holds a shuffle buffer of thousands of windows, and the collector walks all
        # of it each time a frame's parse allocates enough: measured at twice the loader's whole cost
        # with 10,000 windows held. The featurizer leaves almost no cycles (about one object in three
        # windows), so a worker collects every GC_EVERY games instead. The main process is left alone.
        in_worker = get_worker_info() is not None
        if in_worker:
            gc.disable()
        for n, (si, g) in enumerate(order):
            if in_worker and n % GC_EVERY == GC_EVERY - 1:
                gc.collect()
            st = opened.pop(si, None) or TrajectoryStore(self.stores[si])
            opened[si] = st
            while len(opened) > self.cache:
                opened.popitem(last=False)
            self.pw.only_seats = self.seats[si]
            if self.successors > 0:
                if si not in self._mu:
                    self._mu[si] = mu_seqs(self.stores[si], st.game_indices())
                seqs = self._mu[si]
                self.pw.succ_seqs = None if seqs is None else seqs.get(g, 0)
            # a game's kept windows depend on the game and the epoch alone, not on the worker or the order
            self.pw.keep_rng = random.Random(f"{self.seed}:{epoch}:{Path(self.stores[si]).name}:{g}")
            try:
                yield from self.pw._examples(st, g)
            except Exception as e:
                # a quarantined frame (store policy) or a game the featurizer refuses: skip it, loudly
                self.skipped += 1
                print(f"[critic-data] skipped {Path(self.stores[si]).name}:{g}: {type(e).__name__}: {str(e)[:120]}",
                      file=sys.stderr, flush=True)
                if self.skipped > 5 and self.skipped > 0.01 * (n + 1):
                    raise RuntimeError(f"critic_data: {self.skipped} of {n + 1} games failed to featurize") from e

    def _stream(self) -> Iterator[dict[str, Any]]:
        """One pass over the games, or with `cycle` pass after pass without end: the shuffle buffer then
        stays full across passes, where a stream that ends flushes it (a run of short batches of the
        last games, then a refill before the next step)."""
        while True:
            n = 0
            for ex in self._windows():
                n += 1
                yield ex
            if not self.cycle:
                return
            if n == 0:
                raise RuntimeError("critic_data: a pass gave no windows; cycle would spin")

    def __iter__(self) -> Iterator[dict[str, Any]]:
        if self.buffer <= 1:
            yield from self._stream()
            return
        info = get_worker_info()
        rng = random.Random(self.seed * 104729 + self._epoch + (info.id if info else 0))
        buf: list[dict[str, Any]] = []
        for ex in self._stream():
            if len(buf) < self.buffer:
                buf.append(ex)
                continue
            j = rng.randrange(self.buffer)
            buf[j], ex = ex, buf[j]
            yield ex
        rng.shuffle(buf)
        yield from buf
