#!/usr/bin/env python3
"""Fits a branch of the value's own on a frozen trunk's tokens and reads it beside the head `both`
(docs/design/v2-first-rung.md, section 3d; `O-229`).

    uv run python scripts/v2_value_branch.py store --state STATE --store RUN... --out DIR [--pairs 8] [--games N] [--skip N]
    uv run python scripts/v2_value_branch.py fit --state STATE [--both both.pt] --train DIR --choose DIR --read DIR... --out DIR
    uv run python scripts/v2_value_branch.py graft --state STATE --branch branch+pull.pt --out DIR

`store` writes the encoded choices of `scripts/v2_value_features.py`'s draw, with no trunk run: one flat file for each
kind of leaf array, and `rows.npz` with `first` (where a choice's leaves start), `n_tok` and that script's columns.
`fit` runs the frozen trunk on them once for all heads. Heads: `branch`, `branch+pull` and `both`, on the same draws.
Each is kept at the step where the cross-entropy on `--choose` is lowest. The first `--read` decides the rule, and
the others are only printed. The head they are read against is `--both`, or with none the
`both` this fit learns beside them. `graft` writes the state's network with a branch as its value (`net.ValueBranch`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter, deque
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterator

os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np
import torch
import v2_value_features as F
import v2_value_fit as V
from torch import nn

from anvil.v2 import average, store, stream, taskread, train
from anvil.v2 import batch as B
from anvil.v2.encode import Encoded
from anvil.v2.net import NetConfig, V2Net, ValueBranch

LEAVES = {"leaf_tok": np.int16, "leaf_kind": np.int8, "leaf_path": np.int32, "leaf_num": np.float32, "leaf_row": np.int32}
TOKENS = 256 * 400     # the most padded tokens a part of a training step holds
GAIN = 0.005            # section 3d: the least a branch must gain on `both`


# --- the encoded choices -----------------------------------------------------------


def _pack(row: store.Row, game: int) -> tuple[Any, str | None]:
    """One game's choices as flat arrays: only the leaves the trunk reads."""
    got, why = F._one(row, game)
    if not got:
        return None, why
    leaves: dict[str, list[np.ndarray]] = {k: [] for k in LEAVES}
    n = []
    for e, *_ in got:
        assert e.n_tok < 2 ** 15
        keep = e.leaf_tok < e.n_tok
        n.append(int(keep.sum()))
        for k, t in LEAVES.items():
            leaves[k].append(getattr(e, k)[keep].astype(t))
    return ({k: np.concatenate(v) for k, v in leaves.items()}, n, [g[0].n_tok for g in got], [g[2:] for g in got]), why


def store_choices(args: argparse.Namespace) -> None:
    out = Path(args.out)
    if (out / "made.json").exists():
        print(f"{out} is there")
        return
    out.mkdir(parents=True, exist_ok=True)
    net, rec = train.load_net(args.state)
    rows = [r for s in args.store for r in store.rows(s, by_worker=True)] if args.answerer != "stock" else \
        stream.budget([Path(s) for s in args.store], args.games)
    todo = iter(list(enumerate(rows))[args.skip:args.games])
    n: list[int] = []
    n_tok: list[int] = []
    meta: list[Any] = []
    left: Counter[str] = Counter()
    at0, done = time.monotonic(), 0
    files = {k: open(out / f"{k}.bin", "wb") for k in LEAVES}
    with ProcessPoolExecutor(args.workers, initializer=F._begin, initargs=(
            net.cfg.card_stem, net.cfg.abil_stem, rec["recipe"]["span"], args.pairs, args.answerer)) as ex:
        waiting: deque[Future[Any]] = deque()
        while True:
            for g, r in todo:
                waiting.append(ex.submit(_pack, r, g))
                if len(waiting) >= 8 * args.workers:
                    break
            if not waiting:
                break
            got, why = waiting.popleft().result()
            done += 1
            if why:
                left[why] += 1
            if got:
                for k, f in files.items():
                    got[0][k].tofile(f)
                n += got[1]
                n_tok += got[2]
                meta += got[3]
            if done % 2000 == 0:
                print(f"{out.name}: {done} games, {len(meta)} choices, {time.monotonic() - at0:.0f} s", flush=True)
    for f in files.values():
        f.close()
    game, seat, place, task, score = (np.array(c) for c in zip(*meta))
    np.savez(out / "rows.npz", game=game, seat=seat, at=place, task=task, score=score,
             first=np.r_[0, np.cumsum(n)], n_tok=np.array(n_tok))
    (out / "made.json").write_text(json.dumps({"state": args.state, "store": args.store, "pairs": args.pairs, "skip": args.skip,
        "answerer": args.answerer, "games": done, "left_out": dict(left), "choices": len(meta)}, indent=1))
    print(f"{out.name}: {done} games, {len(meta)} choices, left out {dict(left)}, {time.monotonic() - at0:.0f} s")


class Choices:
    """What `store` wrote, read from disk as it is asked for."""

    def __init__(self, d: Path):
        r = np.load(d / "rows.npz")
        self.rows = {k: r[k] for k in r.files}
        self.name, self.first, self.n_tok = d.name, self.rows["first"], self.rows["n_tok"]
        self.y = self.rows["score"].astype(float)
        self.next = V.neighbours(self.rows)
        self.leaves: dict[str, np.ndarray] = {k: np.memmap(d / f"{k}.bin", t, "r") for k, t in LEAVES.items()}
        self.leaves["leaf_path"] = self.leaves["leaf_path"].reshape(-1, 2)

    def batch(self, idx: np.ndarray) -> B.Batch:
        none = np.zeros(0, np.int32)
        es = []
        for i in idx:
            cut = slice(self.first[i], self.first[i + 1])
            a: dict[str, Any] = {k: np.asarray(v[cut]) for k, v in self.leaves.items()}
            a["leaf_tok"] = a["leaf_tok"].astype(np.int32)
            es.append(Encoded(n_tok=int(self.n_tok[i]), ask_tok=0, opt_tok=none, form="one", **a))
        return B.collate(es)


# --- the fit -----------------------------------------------------------------------


def ahead(jobs: Iterator[Any], make: Any, n: int = 6) -> Iterator[Any]:
    """`make` of each job, in order, a few made ahead in threads."""
    with ThreadPoolExecutor(3) as ex:
        waiting: deque[Future[Any]] = deque()
        for j in jobs:
            waiting.append(ex.submit(make, j))
            if len(waiting) >= n:
                yield waiting.popleft().result()
        while waiting:
            yield waiting.popleft().result()


def score(net: Any, heads: dict[str, nn.Module], c: Choices, size: int) -> dict[str, np.ndarray]:
    """Every head's logit at every choice, the present head's among them."""
    out = {k: np.empty(len(c.y)) for k in (*heads, "present")}
    with torch.no_grad():
        for part, b in ahead(iter(taskread.cut(list(c.n_tok), size)), lambda p: (p, c.batch(np.asarray(p)).to("cuda"))):
            feats, _ = net.encode(b)
            out["present"][part] = net.value(feats, b.pad).double().cpu().numpy()
            for k, h in heads.items():
                out[k][part] = h(feats, b.pad, True).double().cpu().numpy()
    return out


def pair_batches(c: Choices, rng: np.random.Generator, pairs: int, micro: int) -> Iterator[list[np.ndarray]]:
    """Batches of `pairs` choices that have a next one, without end, each cut into parts of like length."""
    first = np.flatnonzero(c.next)
    long = np.maximum(c.n_tok[first], c.n_tok[first + 1])
    while True:
        order = rng.permutation(len(first))
        for s in range(0, len(order) - pairs + 1, pairs):
            i = order[s:s + pairs]
            i = first[i[np.argsort(long[i], kind="stable")]]
            parts, a = [], 0
            while a < pairs:                    # the longest stand last, and a part of long ones holds fewer
                n = micro
                while n > 1 and 2 * n * max(c.n_tok[i[a:a + n]].max(), c.n_tok[i[a:a + n] + 1].max()) > TOKENS:
                    n //= 2
                parts.append(np.r_[i[a:a + n], i[a:a + n] + 1])
                a += n
            yield parts


def fit(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    net, _ = train.load_net(args.state)
    net = net.to("cuda").eval().requires_grad_(False)
    net.half_trunk = True
    tr, ch = Choices(Path(args.train)), Choices(Path(args.choose))
    pull: dict[str, float] = {"branch": 0.0, "branch+pull": args.pull, "both": 0.0}
    heads: dict[str, nn.Module] = {}
    for k in pull:
        torch.manual_seed(0)
        heads[k] = ValueBranch(net.d, net.cfg.n_heads, 0 if k == "both" else args.layers).cuda()
    opts = {k: torch.optim.AdamW(h.parameters(), lr=args.lr, weight_decay=0.01) for k, h in heads.items()}
    rates = [torch.optim.lr_scheduler.LambdaLR(o, lambda s: min(1.0, (s + 1) / 200) * (1 - s / args.steps)) for o in opts.values()]
    best = {k: (float("inf"), 0) for k in pull}
    y = torch.from_numpy(tr.rows["score"].astype(np.float32)).cuda()
    draws = pair_batches(tr, np.random.default_rng(0), args.pairs_a_step, args.micro)
    if args.read_only:
        lines = [json.loads(t) for t in (out / "fit.jsonl").read_text().splitlines()]
        return read(args, net, heads, {k: min(lines, key=lambda t: t[k][1])["step"] for k in pull})
    todo = (next(draws) for _ in range(args.steps))
    at0 = time.monotonic()
    ran = {k: 0.0 for k in pull}
    for s, parts in enumerate(ahead(todo, lambda ps: [(torch.from_numpy(p), tr.batch(p)) for p in ps]), 1):
        for idx, b in parts:
            b = b.to("cuda")
            with torch.no_grad():
                feats, _ = net.encode(b)
            t = y[idx.cuda()]
            for k, h in heads.items():
                z = h(feats, b.pad, True)
                loss = nn.functional.binary_cross_entropy_with_logits(z, t)
                ran[k] += float(loss.detach()) * len(z) / (2 * args.pairs_a_step) if s % 10 == 0 else 0.0
                if pull[k]:
                    u, v = z.chunk(2)
                    loss = loss + pull[k] * (u - v).square().mean()
                (loss * len(z) / (2 * args.pairs_a_step)).backward()
        for o in opts.values():
            o.step()
            o.zero_grad()
        for r in rates:
            r.step()
        if s % (args.steps // args.looks) == 0:
            zs = score(net, heads, ch, args.micro * 2)
            seen = max(1, (args.steps // args.looks) // 10)
            line: dict[str, Any] = {"step": s, "seconds": round(time.monotonic() - at0)}
            for k in pull:
                c = float(V.ce(zs[k], ch.y).mean())
                line[k] = [round(ran[k] / seen, 4), round(c, 4), round(V.jitter(zs[k], ch.next)[0], 3)]
                ran[k] = 0.0
                if c < best[k][0]:
                    best[k] = c, s
                    torch.save(heads[k].state_dict(), out / f"{k}.pt")
            line["present"] = round(float(V.ce(zs["present"], ch.y).mean()), 4)
            print(json.dumps(line), flush=True)
            with open(out / "fit.jsonl", "a") as f:
                f.write(json.dumps(line) + "\n")
    read(args, net, heads, {k: v[1] for k, v in best.items()})


def read(args: argparse.Namespace, net: Any, heads: dict[str, nn.Module], kept: dict[str, int]) -> None:
    """The kept heads beside the reference on every `--read`."""
    out = Path(args.out)
    for k, h in heads.items():
        h.load_state_dict(torch.load(out / f"{k}.pt"))
        h.eval()
    was = ValueBranch(net.d, net.cfg.n_heads, 0).cuda()
    if args.both:
        was.head.load_state_dict(torch.load(args.both))
    else:
        was.load_state_dict(heads["both"].state_dict())
    was.eval()
    res: dict[str, Any] = {"kept": kept}
    net.half_trunk = False                      # the reads are in full precision, as section 3c's were
    for n, d in enumerate(args.read):
        c = Choices(Path(d))
        zs = score(net, {"reference": was, **heads}, c, args.micro * 2)
        for k, z in zs.items():
            np.save(out / f"{c.name}-{k.replace(' ', '-')}.npy", z)
        res[c.name] = table(zs, c, decides=n == 0)
    (out / "read.json").write_text(json.dumps(res, indent=1))


def table(zs: dict[str, np.ndarray], c: Choices, decides: bool) -> dict[str, Any]:
    y, game = c.y, c.rows["game"]
    ref = V.ce(zs["reference"], y)
    out: dict[str, Any] = {}
    print(f"\n{c.name}: {len(y)} choices of {len(np.unique(game))} games\n{'head':12s} cross-entropy  less reference, 95%   Brier  jitter  step")
    for k, z in zs.items():
        loss, v = V.ce(z, y), 1 / (1 + np.exp(-z))
        d, se = V.by_game(loss - ref, game)
        j, rms = V.jitter(z, c.next)
        tenth = np.minimum((v * 10).astype(int), 9)
        out[k] = {"cross_entropy": float(loss.mean()), "less_both": d, "se": se, "brier": float(((v - y) ** 2).mean()),
                  "jitter_share": j, "step_rms": rms, "passes": bool(d <= -GAIN and d + 1.96 * se < 0),
                  "calibration": [[round(float(v[tenth == t].mean()), 3), round(float(y[tenth == t].mean()), 3), int((tenth == t).sum())]
                                  for t in range(10) if (tenth == t).any()]}
        print(f"{k:12s} {loss.mean():.4f}         {d:+.4f} ± {1.96 * se:.4f}      {out[k]['brier']:.4f} {j:.3f}  {rms:.3f}"
              + (f"  {'passes' if out[k]['passes'] else 'no'}" if decides and k.startswith("branch") else ""), flush=True)
    return out


def graft(args: argparse.Namespace) -> None:
    """A checkpoint to read: the network of `--state` with the branch of `--branch` as its value."""
    out = Path(args.out)
    if out.exists():
        raise SystemExit(f"{out} exists")
    state = Path(args.state)
    old, rec = train.load_net(state)
    weights = torch.load(args.branch, map_location="cpu")
    layers = len({k.split(".")[1] for k in weights if k.startswith("layers.")})
    cfg = {**rec["net"], "value_layers": layers}
    model = {k: v for k, v in old.state_dict().items() if not k.startswith("value_head.")}
    model |= {f"value_head.{k}": v for k, v in weights.items()}
    V2Net(NetConfig.read({**cfg, "card_stem": "", "abil_stem": ""})).load_state_dict(model)      # every key and no other
    fit_ = {**rec["fit"], "value": {**rec["fit"].get("value", {}), "source": "branch", "served": True}}
    average.write(out, model, {**{k: rec[k] for k in ("recipe", "counters", "stores")}, "kind": "graft", "net": cfg, "fit": fit_,
        "grafted_from": {"state": str(state.resolve()), "manifest": train.sha256(state / train.MANIFEST),
                         "branch": str(Path(args.branch).resolve()), "branch_sha256": train.sha256(Path(args.branch))}})
    print(train.sha256(out / train.MANIFEST), out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    a = sub.add_parser("store")
    a.add_argument("--state", required=True)
    a.add_argument("--store", required=True, nargs="+")
    a.add_argument("--out", required=True)
    a.add_argument("--pairs", type=int, default=8)
    a.add_argument("--games", type=int, default=None, help="the runs' first N games, the skipped ones among them")
    a.add_argument("--skip", type=int, default=0)
    a.add_argument("--answerer", default="stock")
    a.add_argument("--workers", type=int, default=14)
    b = sub.add_parser("fit")
    b.add_argument("--state", required=True)
    b.add_argument("--both", default=None, help="a head `both` of an earlier fit, the reference; default this fit's own")
    b.add_argument("--train", required=True)
    b.add_argument("--choose", required=True)
    b.add_argument("--read", required=True, nargs="+")
    b.add_argument("--out", required=True)
    b.add_argument("--steps", type=int, default=5600)
    b.add_argument("--pairs-a-step", type=int, default=512)
    b.add_argument("--micro", type=int, default=128, help="pairs run at once")
    b.add_argument("--looks", type=int, default=14)
    b.add_argument("--layers", type=int, default=2)
    b.add_argument("--lr", type=float, default=3e-4)
    b.add_argument("--read-only", action="store_true", help="read the heads a fit kept in --out")
    b.add_argument("--pull", type=float, default=0.3)
    c = sub.add_parser("graft")
    c.add_argument("--state", required=True)
    c.add_argument("--branch", required=True, help="a branch `fit` kept")
    c.add_argument("--out", required=True)
    args = ap.parse_args()
    {"store": store_choices, "fit": fit, "graft": graft}[args.do](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
