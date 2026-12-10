"""A priority action-value head on a frozen policy, its targets, and its gate (M13 running record, 12-09; ADR-0125).

The head has the priority pointer's shape (`AnvilNet._pointer_logits`): a query from the [STATE] read-out,
a key per candidate from the candidate's entity row plus the projected ability and kind descriptors, and
a separate read-out for PASS. It gives one logit per candidate, read as the logit of the acting seat's
win probability if that candidate is taken. The policy net is frozen; the head owns its query, key,
descriptor projection and pass read-out, and reads the net's frozen descriptor embeddings.

Four parts live here, each used by `scripts/qhead_gate.py`:

- `QHead`, `trunk_forward`: the head and the frozen forward it reads.
- `build_targets`: a game's regression targets from a critic's values at the game's windows.
- `critic_values`, `ValueCache`, `QTrainWindows`: the critic's values per game, cached per store, and the
  stream of priority windows that joins them to the taken candidate.
- `load_points`, `map_point`, `gate_stats`: the option-against-option truth set (`data/runs/m13-fbpair`),
  the map from a fork point's two option labels to candidate indices, and the scoring statistics.

The critic is evaluated as `finetune_value --full-vis` evaluates it: the featurizer of
`critic_data.StoreSetWindows` (`PriorityWindows`, full visibility, value-only labels, no ability table)
and `finetune_value.value_logit`. `rl.py --critic-ckpt` (branch `grad-probe`) reads the same featurizer
through its trajectory loader, which needs a store's `mu.jsonl`; this module mirrors the critic trainer's
path instead, so it also reads stores without one.
"""

from __future__ import annotations

import glob as _glob
import json
import math
import random
import re
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import torch
from torch import nn
from torch.utils.data import IterableDataset, get_worker_info

from anvil.store.trajectories import GameTrajectory, TrajectoryStore, decode_frame
from anvil.training.critic_data import split_of, store_games
from anvil.training.dataset import PRIORITY, TASKS, PriorityWindows, collate

TARGETS = ("next", "lam", "eot", "outcome")


# ---------------------------------------------------------------------------------------------------
# The head
# ---------------------------------------------------------------------------------------------------


class QHead(nn.Module):
    """One win-probability logit per priority candidate, in the pointer's shape.

    `init="pointer"` copies the frozen net's `ptr_query`, `ptr_key`, `sa_proj` and `pass_head`, so the
    head starts as the policy's pointer logits; `init="fresh"` keeps PyTorch's default initialization.
    """

    def __init__(self, d_model: int, d_desc: int = 72):
        super().__init__()
        self.query = nn.Linear(d_model, d_model)
        self.key = nn.Linear(d_model, d_model)
        self.sa_proj = nn.Linear(d_desc, d_model)
        self.pass_head = nn.Sequential(nn.Linear(d_model, d_model), nn.GELU(), nn.Linear(d_model, 1))

    @classmethod
    def for_net(cls, net, init: str = "fresh") -> "QHead":
        if net.sa_emb is None:
            raise ValueError("QHead needs a net with SA-level candidates (n_sa > 0)")
        head = cls(net.ptr_query.in_features, net.sa_proj.in_features)
        if init == "pointer":
            head.query.load_state_dict(net.ptr_query.state_dict())
            head.key.load_state_dict(net.ptr_key.state_dict())
            head.sa_proj.load_state_dict(net.sa_proj.state_dict())
            head.pass_head.load_state_dict(net.pass_head.state_dict())
        elif init != "fresh":
            raise ValueError(f"init {init!r}: fresh or pointer")
        return head

    def forward(self, net, state: torch.Tensor, ent_out: torch.Tensor, batch: dict) -> torch.Tensor:
        """(B, C) logits; index 0 is PASS, and padded candidates read -1e9."""
        with torch.no_grad():
            # the frozen descriptor of each candidate: string id plus ability text, and the option kind
            desc = torch.cat(
                [
                    net.sa_emb(batch["cand_sa"].clamp(min=0)) + net._cand_abil(batch.get("cand_ak")),
                    net.kind_emb(batch["cand_kind"].clamp(min=0)),
                ],
                dim=-1,
            ).float()
        q = self.query(state).unsqueeze(1)
        k = self.key(ent_out)
        rows = batch["cand_rows"].clamp(min=0)
        k_cand = k.gather(1, rows.unsqueeze(-1).expand(-1, -1, k.shape[-1]))
        k_cand = k_cand + self.sa_proj(desc) * (batch["cand_sa"] >= 0).unsqueeze(-1)
        logits = (q * k_cand).sum(-1) / k.shape[-1] ** 0.5
        logits = torch.cat([self.pass_head(state), logits[:, 1:]], dim=1)
        return logits.masked_fill(~batch["cand_mask"], -1e9)


@torch.no_grad()
def trunk_forward(net, batch: dict) -> tuple[torch.Tensor, torch.Tensor]:
    """The frozen net's [STATE] read-out and entity outputs for a batch (the first lines of
    `AnvilNet.forward`)."""
    net._fill_stack(batch)
    tokens, pad = net.assemble(net.cards(batch["ent_emb"]), batch)
    out = net.trunk(tokens, src_key_padding_mask=pad)
    n_ent = batch["entities"].shape[1]
    return out[:, 0], out[:, 2 : 2 + n_ent]


def taken_loss(logits: torch.Tensor, label: torch.Tensor, target: torch.Tensor) -> tuple[torch.Tensor, int]:
    """The mean cross-entropy between the taken candidate's logit and its target, over the rows with a
    taken candidate (`label >= 0`). No other candidate's logit enters the loss, so none gets a gradient.
    Returns (loss, rows used); the loss is zero with a zero gradient when no row has a label."""
    use = label >= 0
    n = int(use.sum())
    if n == 0:
        return logits.sum() * 0.0, 0
    taken = logits.gather(1, label.clamp(min=0).unsqueeze(1)).squeeze(1)
    loss = nn.functional.binary_cross_entropy_with_logits(taken[use], target[use].to(taken.dtype))
    return loss, n


# ---------------------------------------------------------------------------------------------------
# Targets
# ---------------------------------------------------------------------------------------------------


def build_targets(
    seat: np.ndarray,
    turn: np.ndarray,
    value: np.ndarray,
    winner: int,
    target: str,
    lam: float = 0.9,
    horizon: int = 8,
    counts: np.ndarray | None = None,
) -> np.ndarray:
    """One target per window of a game, for the window's own seat.

    seat, turn, value: per window in game order (the critic's win probability for the window's seat).
    winner: the winning seat, or -1 when the game has no winner; a seat's outcome is 1 for the winner
    and 0 otherwise, so both seats read 0 in a game without a winner (as `rl.py` scores it).
    counts: which windows may serve as a successor (default: all).

    - `next`: the value at the seat's next window, or the outcome when there is none.
    - `lam`: the truncated lambda-return over the seat's next `horizon` windows with no discount and no
      step reward. The n-step return is the value at the seat's n-th following window, or the outcome
      when the game ends first: (1 - lam) * sum_{n=1}^{H-1} lam^(n-1) u_n + lam^(H-1) u_H.
    - `eot`: the value at the seat's first window whose turn number is higher, or the outcome.
    - `outcome`: the seat's outcome.
    """
    if target not in TARGETS:
        raise ValueError(f"target {target!r}: one of {TARGETS}")
    seat = np.asarray(seat)
    turn = np.asarray(turn)
    value = np.asarray(value, dtype=np.float64)
    n = len(seat)
    out = np.zeros(n, dtype=np.float64)
    ok = np.ones(n, dtype=bool) if counts is None else np.asarray(counts, dtype=bool)
    for p in np.unique(seat):
        mine = np.where(seat == p)[0]
        z = 1.0 if int(p) == int(winner) else 0.0
        if target == "outcome":
            out[mine] = z
            continue
        succ = np.where((seat == p) & ok)[0]
        v_ext = np.concatenate([value[succ], [z]])  # index len(succ) reads the outcome
        first = np.searchsorted(succ, mine, side="right")  # the seat's first counted window after each
        if target == "next":
            out[mine] = v_ext[first]
        elif target == "eot":
            # turn numbers do not fall within a game, so the first window of a higher turn is a search
            later = np.searchsorted(turn[succ], turn[mine], side="right")
            out[mine] = v_ext[np.maximum(first, later)]
        else:
            h = max(1, int(horizon))
            acc = np.zeros(len(mine))
            for step in range(1, h + 1):
                u = v_ext[np.minimum(first + step - 1, len(succ))]
                w = (1.0 - lam) * lam ** (step - 1) if step < h else lam ** (h - 1)
                acc += w * u
            out[mine] = acc
    return out


# ---------------------------------------------------------------------------------------------------
# Windows, the critic's values, and the training stream
# ---------------------------------------------------------------------------------------------------

META_KEYS = ("meta_s", "meta_p", "meta_t", "meta_ph", "meta_cand_opts")


def meta_collate(batch: list[dict[str, Any]]) -> dict[str, Any]:
    """`collate`, with the per-window identity fields carried beside the tensors as lists."""
    out: dict[str, Any] = collate(batch)
    for k in ("meta_store", "meta_g", "meta_s", "meta_p", "meta_t"):
        if k in batch[0]:
            out[k] = [x[k] for x in batch]
    return out


def tensors(batch: dict[str, Any], device: str) -> dict[str, torch.Tensor]:
    """The tensor fields of a collated batch on a device."""
    return {k: v.to(device) for k, v in batch.items() if isinstance(v, torch.Tensor)}


class GameWindows(IterableDataset):
    """Every window of the named (store, game) pairs, game by game in the order given, each with its
    identity (`meta_store` the index into `stores`, `meta_g`, `meta_s`, `meta_p`, `meta_t`). A loader
    worker takes every n-th store whole (`worker_of`), so a reader can tell when a store is finished.
    A game the featurizer refuses is skipped and named on stderr."""

    def __init__(self, stores: list[str], pairs: list[tuple[int, int]], embedding_stem: str | Path,
                 methods: list[str] | None = None, full_vis: bool = False, value_only: bool = True,
                 tasks: set[str] | None = None, abilities_stem: str | Path | None = None, cache: int = 8):
        super().__init__()
        self.stores, self.pairs, self.cache = list(stores), list(pairs), cache
        self.pw = PriorityWindows(self.stores[0], embedding_stem, methods, shuffle_games=False, full_vis=full_vis,
                                  abilities_stem=abilities_stem, value_only=value_only, tasks=tasks)
        self.pw.emit_meta = True

    @staticmethod
    def worker_of(pairs: list[tuple[int, int]], n_workers: int) -> dict[int, int]:
        """The loader worker that reads each store: stores in first-seen order, dealt round-robin."""
        order = list(dict.fromkeys(si for si, _ in pairs))
        return {si: i % max(1, n_workers) for i, si in enumerate(order)}

    def __iter__(self) -> Iterator[dict[str, Any]]:
        info = get_worker_info()
        pairs = self.pairs
        if info is not None:
            cls = self.worker_of(self.pairs, info.num_workers)
            pairs = [(si, g) for si, g in self.pairs if cls[si] == info.id]
        opened: OrderedDict[int, TrajectoryStore] = OrderedDict()
        for si, g in pairs:
            st = opened.pop(si, None) or TrajectoryStore(self.stores[si])
            opened[si] = st
            while len(opened) > self.cache:
                opened.popitem(last=False)
            try:
                for ex in self.pw._examples(st, g):
                    ex["meta_store"], ex["meta_g"] = si, g
                    yield ex
            except Exception as e:
                print(f"[qhead] skipped {Path(self.stores[si]).name}:{g}: {type(e).__name__}: {str(e)[:120]}",
                      file=sys.stderr, flush=True)


def pick_games(stores: list[str], max_games: int | None, seed: int) -> list[tuple[int, int]]:
    """The (store index, game) pairs of a store set, or a seeded subset of them, sorted by store."""
    pairs = [(si, g) for si, root in enumerate(stores) for g in store_games(root)[1]]
    if max_games is not None and max_games < len(pairs):
        random.Random(seed).shuffle(pairs)
        pairs = sorted(pairs[:max_games])
    return pairs


class ValueCache:
    """A critic's values at every window of a set of games, one file per store.

    `<dir>/<store name>.npz` holds the store's cached games (`games`, `winner` with -1 for none), an
    offset table (`off`, one more entry than games), and per window in game order the decision's
    sequence number `s`, seat `p`, turn `t`, task id `task` and the critic's win probability `v`.
    `<dir>/meta.json` names the critic and the stores.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        meta = self.root / "meta.json"
        self.meta: dict = json.loads(meta.read_text()) if meta.exists() else {}
        self._open: OrderedDict[str, dict] = OrderedDict()

    def games(self, store_name: str) -> list[int]:
        f = self.root / f"{store_name}.npz"
        if not f.exists():
            return []
        with np.load(f) as z:
            return [int(g) for g in z["games"]]

    def _store(self, store_name: str) -> dict:
        d = self._open.pop(store_name, None)
        if d is None:
            with np.load(self.root / f"{store_name}.npz") as z:
                d = {k: z[k] for k in z.files}
            d["at"] = {int(g): i for i, g in enumerate(d["games"])}
        self._open[store_name] = d
        while len(self._open) > 16:
            self._open.popitem(last=False)
        return d

    def game(self, store_name: str, g: int) -> dict[str, Any]:
        d = self._store(store_name)
        i = d["at"][g]
        a, b = int(d["off"][i]), int(d["off"][i + 1])
        return {"winner": int(d["winner"][i]), **{k: d[k][a:b] for k in ("s", "p", "t", "task", "v")}}

    @staticmethod
    def write_store(root: str | Path, store_name: str, per_game: dict[int, dict[str, list]],
                    winners: dict[int, int]) -> None:
        root = Path(root)
        root.mkdir(parents=True, exist_ok=True)
        games = sorted(per_game)
        off = np.zeros(len(games) + 1, dtype=np.int64)
        cols: dict[str, list] = {k: [] for k in ("s", "p", "t", "task", "v")}
        for i, g in enumerate(games):
            rows = per_game[g]
            order = np.argsort(np.asarray(rows["s"]), kind="stable")  # batches arrive in order; this pins it
            off[i + 1] = off[i] + len(order)
            for k in cols:
                cols[k].append(np.asarray(rows[k])[order])
        cat = {k: (np.concatenate(v) if v else np.zeros(0)) for k, v in cols.items()}
        tmp = root / f".{store_name}.tmp.npz"
        np.savez_compressed(
            tmp, games=np.asarray(games, dtype=np.int64),
            winner=np.asarray([winners[g] for g in games], dtype=np.int64), off=off,
            s=cat["s"].astype(np.int64), p=cat["p"].astype(np.int8), t=cat["t"].astype(np.int32),
            task=cat["task"].astype(np.int8), v=cat["v"].astype(np.float32),
        )
        tmp.rename(root / f"{store_name}.npz")


def load_frozen(ckpt: str, device: str, abilities: str | None = None):
    """A checkpoint's net, frozen and in eval mode, with the named ability table set (None = no table,
    as the critic trainer runs). Returns (net, checkpoint dict)."""
    from anvil.training.dataset import default_methods
    from anvil.training.train import build_net

    ck = torch.load(ckpt, map_location="cpu", weights_only=False)
    cfg = ck["config"]
    net = build_net(cfg["embed"], cfg["pool_manifest"], len(default_methods()), n_sa=cfg.get("sa_vocab_size", 0))
    net.load_compat(ck["model"])
    net = net.to(device)
    if abilities:
        from anvil.policy.surfaces import AbilityCache

        net.set_ability_table(AbilityCache(abilities).vectors)
    net.eval()
    net.requires_grad_(False)
    return net, ck


def critic_values(critic, stores: list[str], pairs: list[tuple[int, int]], embed: str, out_dir: str | Path,
                  device: str, batch: int = 256, workers: int = 2, log_every: int = 200) -> dict:
    """Run a full-visibility critic over every window of the named games and write a `ValueCache`.
    A store's file is written when its last game has been read; a store that already has a file is
    skipped whole, so a cache directory belongs to one choice of games. Returns counts and the measured
    throughput."""
    import time

    from torch.utils.data import DataLoader

    from anvil.training.dataset import default_methods
    from anvil.training.finetune_value import value_logit

    out_dir = Path(out_dir)
    done = {si for si in {si for si, _ in pairs} if (out_dir / f"{Path(stores[si]).name}.npz").exists()}
    todo = [(si, g) for si, g in pairs if si not in done]
    want: dict[int, set[int]] = defaultdict(set)
    for si, g in todo:
        want[si].add(g)
    n_win = 0
    t0 = time.monotonic()
    rows: dict[int, dict[int, dict[str, list]]] = defaultdict(dict)

    def flush(si: int) -> None:
        games = rows.pop(si, {})
        st = TrajectoryStore(stores[si])
        seats = {g: st.winner_seat(g) for g in games}
        ValueCache.write_store(out_dir, Path(stores[si]).name, games,
                               {g: (-1 if w is None else int(w)) for g, w in seats.items()})
        missing = want[si] - set(games)
        if missing:
            print(f"[qhead] values: {Path(stores[si]).name}: {len(missing)} games gave no windows", flush=True)

    if todo:
        ds = GameWindows(stores, todo, embed, default_methods(), full_vis=True, value_only=True)
        loader = DataLoader(ds, batch_size=batch, collate_fn=meta_collate, num_workers=workers)
        # A loader worker reads its stores one after another, so a row of a new store from a worker
        # means that worker's previous store is finished: it is written and dropped from memory.
        cls = GameWindows.worker_of(todo, workers)
        current: dict[int, int] = {}
        with torch.no_grad():
            for bi, b in enumerate(loader):
                with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                    vl = value_logit(critic, tensors(b, device))
                v = torch.sigmoid(vl.float()).cpu().numpy()
                task = b["task"].numpy()
                for j in range(len(v)):
                    si = b["meta_store"][j]
                    if current.get(cls[si], si) != si:
                        flush(current[cls[si]])
                    current[cls[si]] = si
                    r = rows[si].setdefault(b["meta_g"][j], {"s": [], "p": [], "t": [], "task": [], "v": []})
                    r["s"].append(b["meta_s"][j])
                    r["p"].append(b["meta_p"][j])
                    r["t"].append(b["meta_t"][j])
                    r["task"].append(int(task[j]))
                    r["v"].append(float(v[j]))
                n_win += len(v)
                if bi % log_every == log_every - 1:
                    dt = time.monotonic() - t0
                    print(f"[qhead] values: {n_win} windows, {n_win / dt:.0f} windows/s", flush=True)
        for si in sorted(rows):
            flush(si)
    dt = time.monotonic() - t0
    return {"stores": len({si for si, _ in pairs}), "stores_cached_before": len(done), "games": len(todo),
            "windows": n_win, "wall_s": round(dt, 1), "windows_per_s": round(n_win / dt, 1) if dt > 0 and n_win else None}


class QTrainWindows(IterableDataset):
    """Priority windows of cached games with the taken candidate's target (`q_target`, `q_label`).

    A window is yielded when its recorded action maps to a candidate (`label >= 0`; PASS is candidate 0),
    it has at least `min_cands` candidates, and the cache holds its decision. A window whose taken
    candidate is PASS is kept with probability `pass_keep` (a draw seeded by the game and the pass over
    the data), since a taken pass trains the pass read-out alone. The split is
    `critic_data.split_of` (one game in twenty is validation). With `shuffle` the game order is seeded
    per pass and worker and the windows pass through a shuffle buffer; with `cycle` the stream never ends.
    """

    def __init__(self, stores: list[str], cache_dir: str | Path, embedding_stem: str | Path,
                 methods: list[str] | None, abilities_stem: str | Path | None, target: str, lam: float = 0.9,
                 horizon: int = 8, value_windows: str = "all", min_cands: int = 2, split: str | None = "train",
                 seed: int = 0, buffer: int = 4096, shuffle: bool = True, cycle: bool = False,
                 max_games: int | None = None, pass_keep: float = 1.0):
        super().__init__()
        self.pass_keep = pass_keep
        if target not in TARGETS:
            raise ValueError(f"target {target!r}: one of {TARGETS}")
        self.stores, self.cache_dir = list(stores), str(cache_dir)
        self.target, self.lam, self.horizon, self.value_windows = target, lam, horizon, value_windows
        self.min_cands, self.seed, self.buffer, self.shuffle, self.cycle = min_cands, seed, buffer, shuffle, cycle
        vc = ValueCache(cache_dir)
        pairs = []
        for si, root in enumerate(self.stores):
            name = Path(root).name
            pairs.extend((si, g) for g in vc.games(name) if split is None or split_of(name, g) == split)
        if max_games is not None or not shuffle:
            random.Random(seed).shuffle(pairs)
            pairs = pairs[:max_games] if max_games is not None else pairs
        self.pairs = pairs
        self.pw = PriorityWindows(self.stores[0], embedding_stem, methods, shuffle_games=False,
                                  abilities_stem=abilities_stem, tasks={"priority"})
        self.pw.emit_meta = True
        self._epoch = 0

    def __len__(self) -> int:  # games, not windows
        return len(self.pairs)

    def _windows(self) -> Iterator[dict[str, Any]]:
        info = get_worker_info()
        pairs = self.pairs[info.id :: info.num_workers] if info is not None else list(self.pairs)
        epoch, self._epoch = self._epoch, self._epoch + 1
        if self.shuffle:
            random.Random(self.seed + 100003 * epoch + (info.id if info else 0)).shuffle(pairs)
        vc = ValueCache(self.cache_dir)
        opened: OrderedDict[int, TrajectoryStore] = OrderedDict()
        prio = TASKS["priority"]
        for si, g in pairs:
            name = Path(self.stores[si]).name
            st = opened.pop(si, None) or TrajectoryStore(self.stores[si])
            opened[si] = st
            while len(opened) > 8:
                opened.popitem(last=False)
            c = vc.game(name, g)
            counts = None if self.value_windows == "all" else c["task"] == prio
            tg = build_targets(c["p"], c["t"], c["v"], c["winner"], self.target, self.lam, self.horizon, counts)
            at = {int(s): i for i, s in enumerate(c["s"])}
            # an unshuffled stream (validation) draws the same windows on every pass
            keep = random.Random(f"{self.seed}:{epoch if self.shuffle else 0}:{name}:{g}")
            try:
                for ex in self.pw._examples(st, g):
                    i = at.get(ex["meta_s"])
                    if i is None or int(ex["label"]) < 0 or ex["cand_rows"].shape[0] < self.min_cands:
                        continue
                    if self.pass_keep < 1.0 and int(ex["label"]) == 0 and keep.random() >= self.pass_keep:
                        continue
                    ex["q_target"] = torch.tensor(float(tg[i]), dtype=torch.float32)
                    yield ex
            except Exception as e:
                # the policy loader refuses a game whose recorded action is not among its candidates
                print(f"[qhead] skipped {name}:{g}: {type(e).__name__}: {str(e)[:120]}", file=sys.stderr, flush=True)

    def _stream(self) -> Iterator[dict[str, Any]]:
        while True:
            n = 0
            for ex in self._windows():
                n += 1
                yield ex
            if not self.cycle:
                return
            if n == 0:
                raise RuntimeError("qhead: a pass gave no windows; cycle would spin")

    def __iter__(self) -> Iterator[dict[str, Any]]:
        if self.buffer <= 1 or not self.shuffle:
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


def q_collate(batch: list[dict[str, Any]]) -> dict[str, torch.Tensor]:
    out = collate(batch)
    out["q_target"] = torch.stack([x["q_target"] for x in batch])
    return out


# ---------------------------------------------------------------------------------------------------
# The truth set: fork points of the option-against-option read
# ---------------------------------------------------------------------------------------------------

LABEL_CUT = 60  # the fork's Census.str cuts an option's label at 60 characters
_SEAT = re.compile(r"Anvil\((\d+)\)")


class RunFrames:
    """The mainline frames of a harness run directory (`workers/inv-*/obs.zst` with their index
    sidecars), read one game at a time. The first complete frame of a game is kept, as `ingest` keeps it."""

    def __init__(self, run_dir: str | Path):
        self.root = Path(run_dir)
        self.name = self.root.name
        self._at: dict[int, tuple[Path, dict]] = {}
        self._winner: dict[int, int | None] = {}
        for src in sorted(self.root.glob("workers/inv-*/obs.zst")):
            idx = src.with_name("obs.idx.jsonl")
            if not idx.exists():
                continue
            size = src.stat().st_size
            for line in idx.read_text().splitlines():
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if e["off"] + e["clen"] <= size and e["g"] not in self._at:
                    self._at[e["g"]] = (src, e)
            games = src.with_name("games.jsonl")
            if games.exists():
                for line in games.read_text().splitlines():
                    try:
                        r = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    m = _SEAT.search(r.get("winner") or "") if r.get("status") == "won" else None
                    self._winner.setdefault(r["i"], int(m.group(1)) - 1 if m else None)

    def game_indices(self) -> list[int]:
        return sorted(self._at)

    def winner_seat(self, g: int) -> int | None:
        return self._winner.get(g)

    def game(self, g: int, lazy_obs: bool = False) -> GameTrajectory:
        src, e = self._at[g]
        with open(src, "rb") as f:
            f.seek(e["off"])
            data = f.read(e["clen"])
        header, decisions, end, marks = decode_frame(data, lazy_obs=lazy_obs)
        return GameTrajectory(header, decisions, end, e, marks)


def load_points(run_dirs: list[str]) -> tuple[list[dict], dict]:
    """The fork points of pair-read run directories, as `data/runs/m13-fbpair/read.py` reads them: one
    row per (game, turn, seat) (a replayed game's second row is dropped), the paired differences
    d_r = win(A_r) - win(B_r) over the rolls where both branches ended with a winner, and the point kept
    when it has at least max(4, k // 2) such rolls. Label files are read in sorted order.

    Returns (points, counts). A point: game `i`, turn `t`, fork point `fp`, seat index `seat`, the two
    option labels `pair`, the differences `d`, their mean `d_mean` and the mean's noise variance `noise_var`.
    """
    rows = []
    for run in run_dirs:
        for p in sorted(_glob.glob(f"{run}/workers/*/labels.jsonl")):
            for line in open(p):
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("forced") and not r.get("seat_skip"):
                    rows.append(r)
    seen, uniq = set(), []
    for r in rows:
        key = (r["i"], r["t"], r["seat"])
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    k = max((r["k"] for r in uniq), default=0)
    need = max(4, k // 2)
    pts = []
    n_pair = 0
    for r in uniq:
        si = int(_SEAT.match(r["seat"]).group(1)) - 1  # type: ignore[union-attr]
        d = [(1.0 if a == si else 0.0) - (1.0 if b == si else 0.0)
             for a, b in zip(r["o_act"], r["o_hold"]) if a >= 0 and b >= 0]
        pair = r.get("pair")
        n_pair += bool(pair and pair[1])
        if len(d) < need:
            continue
        da = np.asarray(d)
        pts.append({"i": r["i"], "t": r["t"], "fp": r.get("fp"), "seat": si, "pair": pair, "d": d,
                    "d_mean": float(da.mean()), "noise_var": float(da.var(ddof=1) / len(d))})
    return pts, {"rows": len(rows), "fork_points": len(uniq), "pair_fixed": n_pair, "min_pairs": need,
                 "points": len(pts)}


def load_forced(files: list[str]) -> dict[tuple[int, int, str], list[tuple[int, dict]]]:
    """The server's forced-ask rows by (game, fork point, branch), each with its roll number."""
    out: dict[tuple[int, int, str], list[tuple[int, dict]]] = defaultdict(list)
    for f in sorted(files):
        for line in open(f):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            w = re.match(r"g(\d+)\.f(\d+)r(\d+)([ah])$", r.get("wid") or "")
            if w:
                out[(int(w.group(1)), int(w.group(2)), w.group(4))].append((int(w.group(3)), r))
    return out


def logged_probs(pt: dict, forced: dict) -> tuple[float, float] | None:
    """The served probabilities (p(A), p(B)) of a point's two options among the options the fixing asks
    offered, as `read.py` computes them: p(A) is the fixing ask's probability, and B's fixing ask had A
    removed, so p(B) = p(B | not A) (1 - p(A)). None when either fixing ask is missing or was a re-ask."""
    pr = []
    for lab, br in zip(pt["pair"], "ah"):
        rows = sorted(forced.get((pt["i"], pt["fp"], br), []), key=lambda x: (x[0], x[1].get("s", 0)))
        hit = next((r for _, r in rows if r.get("label") == lab and r.get("n_cand", 0) > 1), None)
        if hit is None:
            hit = next((r for _, r in rows if r.get("label") == lab), None)
        if hit is None or hit.get("retry"):
            return None
        pr.append(math.exp(hit["logp"]))
    pa, pb = pr[0], pr[1] * (1 - pr[0])
    return (pa, pb) if pa + pb > 0 else None


def fork_window(traj: GameTrajectory, fp: int, seat: int) -> dict | None:
    """The stored decision a fork point was copied at: the seat's first priority decision after the
    frame's `fork` mark of that fork point. The copy resumes at priority, and the seat's first
    priority ask on it is the forced one, so this decision's observation is the forced ask's state."""
    mark = next((m for m in traj.marks if m.get("m") == "fork" and m.get("fp") == fp), None)
    if mark is None:
        return None
    for dec in traj.decisions:
        if dec["_pos"] > mark["_pos"] and dec.get("m") == PRIORITY and dec.get("p") == seat:
            return dec if dec.get("obs") is not None else None
    return None


def label_candidates(opts: list[dict], cand_opts: list[list[int]], label: str) -> list[int]:
    """The candidate indices whose options carry a label, in option order. The forced ask offers the
    non-land options under labels cut at 60 characters, and the fork forces the first option with the
    label, so the first index is the forced candidate; more than one index is an ambiguous label."""
    of_opt = {oi: c for c, ois in enumerate(cand_opts) for oi in ois}
    out: list[int] = []
    for oi, o in enumerate(opts):
        if o.get("kind") == "land" or str(o.get("sa", ""))[:LABEL_CUT] != label:
            continue
        c = of_opt.get(oi)
        if c is not None and c not in out:
            out.append(c)
    return out


# ---------------------------------------------------------------------------------------------------
# Scoring statistics
# ---------------------------------------------------------------------------------------------------


def _rank(a: np.ndarray) -> np.ndarray:
    """Mid-ranks (ties share the mean of their ranks)."""
    order = np.argsort(a, kind="stable")
    r = np.empty(len(a), dtype=np.float64)
    sa = a[order]
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and sa[j + 1] == sa[i]:
            j += 1
        r[order[i : j + 1]] = 0.5 * (i + j)
        i = j + 1
    return r


def _pearson(a: np.ndarray, b: np.ndarray) -> float:
    if len(a) < 3:
        return float("nan")
    a = a - a.mean()
    b = b - b.mean()
    den = math.sqrt(float((a * a).sum()) * float((b * b).sum()))
    return float((a * b).sum() / den) if den > 0 else float("nan")


def point_stats(x: np.ndarray, d: np.ndarray, noise_var: np.ndarray, big: float = 0.25) -> dict[str, float]:
    """A score's agreement with the rollouts over a set of points.

    x: the score's difference for (A, B) per point; d: the rollouts' mean outcome difference;
    noise_var: the variance of each point's mean difference (its rolls' variance over their count).

    The rollouts are noisy and the score is not, so the correlation of any score with the observed
    differences is at most sqrt(reliability), where reliability = 1 - mean(noise_var) / var(d). The
    `_ceil` entries divide by that ceiling. `sign` is the share of points with an observed gap of at
    least `big` whose score has the gap's sign (a score of exactly zero counts half).
    """
    x = np.asarray(x, dtype=np.float64)
    d = np.asarray(d, dtype=np.float64)
    n = len(d)
    out = {"n": float(n)}
    var_obs = float(d.var(ddof=1)) if n > 1 else float("nan")
    rel = 1.0 - float(np.mean(noise_var)) / var_obs if n > 1 and var_obs > 0 else float("nan")
    ceil = math.sqrt(rel) if rel == rel and rel > 0 else float("nan")
    out["reliability"] = rel
    out["ceiling"] = ceil
    out["pearson"] = _pearson(x, d)
    out["spearman"] = _pearson(_rank(x), _rank(d)) if n >= 3 else float("nan")
    out["pearson_ceil"] = out["pearson"] / ceil
    out["spearman_ceil"] = out["spearman"] / ceil
    m = np.abs(d) >= big
    out["n_big"] = float(m.sum())
    if m.any():
        agree = np.sign(x[m]) == np.sign(d[m])
        out["sign"] = float((agree + 0.5 * (x[m] == 0)).mean())
    else:
        out["sign"] = float("nan")
    return out


def gate_stats(x: np.ndarray, d: np.ndarray, noise_var: np.ndarray, games: np.ndarray, boot: int = 2000,
               seed: int = 0, big: float = 0.25) -> dict[str, Any]:
    """`point_stats` with a bootstrap over games: games are drawn with replacement, every point of a
    drawn game enters once per draw, and each statistic (its ceiling included) is recomputed. Each
    statistic gets its bootstrap standard error and 2.5% and 97.5% quantiles over the draws where it is
    defined."""
    x = np.asarray(x, dtype=np.float64)
    d = np.asarray(d, dtype=np.float64)
    noise_var = np.asarray(noise_var, dtype=np.float64)
    games = np.asarray(games)
    full = point_stats(x, d, noise_var, big)
    out: dict[str, Any] = {"n": int(full["n"]), "n_games": int(len(np.unique(games))), "n_big": int(full["n_big"])}
    keys = ("pearson", "spearman", "pearson_ceil", "spearman_ceil", "sign", "ceiling")
    if len(d) < 3:
        return {**out, **{k: {"est": full[k], "se": float("nan"), "lo": float("nan"), "hi": float("nan")} for k in keys}}
    uniq = np.unique(games)
    members = [np.where(games == g)[0] for g in uniq]
    rng = np.random.default_rng(seed)
    draws: dict[str, list[float]] = {k: [] for k in keys}
    for _ in range(boot):
        idx = np.concatenate([members[j] for j in rng.integers(0, len(uniq), len(uniq))])
        s = point_stats(x[idx], d[idx], noise_var[idx], big)
        for k in keys:
            if s[k] == s[k] and math.isfinite(s[k]):
                draws[k].append(s[k])
    for k in keys:
        v = np.asarray(draws[k])
        out[k] = {
            "est": full[k],
            "se": float(v.std(ddof=1)) if len(v) > 1 else float("nan"),
            "lo": float(np.quantile(v, 0.025)) if len(v) else float("nan"),
            "hi": float(np.quantile(v, 0.975)) if len(v) else float("nan"),
            "defined": len(v),
        }
    return out
