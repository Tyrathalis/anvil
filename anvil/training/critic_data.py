"""Windows from many stores whose game indices overlap (ADR-0125 layer 2).

A loop writes one store per iteration and opponent kind, each numbering its
games from its own seed stream, so `MultiStore` (one corpus, disjoint indices)
cannot join them. `StoreSetWindows` reads any set of stores of one
(obs_schema, pool) pair as a stream of windows keyed by (store name, game):

- the split is a hash of (store name, game), so a game is in one split for
  good, whatever other stores are named beside it;
- each worker walks its share of the games in a seeded order, keeps a
  fraction `keep` of each game's windows, and passes them through a shuffle
  buffer, so a batch is not eight games' worth of consecutive windows;
- stores open lazily behind a small cache, so thousands can be named.

The windows themselves are `PriorityWindows._examples`' (the same featurizer
the trainers and the bank use), full-visibility when asked, in its value-only
mode: priority action labels are left masked, since a critic trains on the outcome.
"""

from __future__ import annotations

import glob as _glob
import hashlib
import json
import random
from collections import OrderedDict
from pathlib import Path
from typing import Any, Iterator

from torch.utils.data import IterableDataset, get_worker_info

from anvil.store.trajectories import OBS_SCHEMA_VERSION, TrajectoryStore
from anvil.training.dataset import PriorityWindows

VAL_MOD = 20  # one game in twenty is validation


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


def store_games(root: str) -> tuple[tuple[int, str | None], list[int]]:
    """A store's (obs_schema, pool_version) and its game indices, from the manifest and the index file
    alone (no frames are opened)."""
    r = Path(root)
    man = json.loads((r / "manifest.json").read_text())
    games = [json.loads(ln)["g"] for ln in (r / "index.jsonl").read_text().splitlines() if ln.strip()]
    return (int(man.get("obs_schema") or OBS_SCHEMA_VERSION), man.get("pool_version")), games


class StoreSetWindows(IterableDataset):
    """A stream of windows over (store, game) pairs; see the module docstring."""

    def __init__(self, stores: list[str], embedding_stem: str | Path, methods: list[str] | None = None,
                 split: str | None = "train", seed: int = 0, full_vis: bool = False, keep: float = 1.0,
                 buffer: int = 0, shuffle: bool = True, max_games: int | None = None,
                 abilities_stem: str | Path | None = None, cache: int = 32):
        super().__init__()
        if not stores:
            raise ValueError("StoreSetWindows: no stores")
        self.stores = list(stores)
        self.split, self.seed, self.keep, self.buffer, self.shuffle = split, seed, keep, buffer, shuffle
        self.cache = cache
        eras, pairs = set(), []
        for si, root in enumerate(self.stores):
            era, games = store_games(root)
            eras.add(era)
            name = Path(root).name
            pairs.extend((si, g) for g in games if split is None or split_of(name, g) == split)
        if len(eras) > 1:
            # ADR-0102: one featurizer reads one (schema, pool) pair
            raise ValueError(f"StoreSetWindows refuses to join stores of different (obs_schema, pool_version): {sorted(eras, key=str)}")
        if max_games is not None:
            random.Random(seed).shuffle(pairs)
            pairs = sorted(pairs[:max_games])
        self.pairs = pairs
        # the featurizer; its own store spec is never opened
        self.pw = PriorityWindows(self.stores[0], embedding_stem, methods, shuffle_games=False,
                                  full_vis=full_vis, abilities_stem=abilities_stem, value_only=True)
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
        info = get_worker_info()
        rng = random.Random(self.seed * 7919 + self._epoch * 31 + (info.id if info else 0))
        opened: OrderedDict[int, TrajectoryStore] = OrderedDict()
        for si, g in self._order():
            st = opened.pop(si, None) or TrajectoryStore(self.stores[si])
            opened[si] = st
            while len(opened) > self.cache:
                opened.popitem(last=False)
            try:
                for ex in self.pw._examples(st, g):
                    if self.keep >= 1.0 or rng.random() < self.keep:
                        yield ex
            except Exception as e:
                if "did not decompress" in str(e):
                    continue  # a quarantined frame (store policy)
                raise

    def __iter__(self) -> Iterator[dict[str, Any]]:
        if self.buffer <= 1:
            yield from self._windows()
            return
        info = get_worker_info()
        rng = random.Random(self.seed * 104729 + self._epoch + (info.id if info else 0))
        buf: list[dict[str, Any]] = []
        for ex in self._windows():
            if len(buf) < self.buffer:
                buf.append(ex)
                continue
            j = rng.randrange(self.buffer)
            buf[j], ex = ex, buf[j]
            yield ex
        rng.shuffle(buf)
        yield from buf
