#!/usr/bin/env python3
"""Stores a frozen fit's view of positions, for fits of the value head alone (docs/design/v2-first-rung.md, section 3c; `O-229`).

    uv run python scripts/v2_value_features.py --state data/training/<name>/iter-NNNN --store data/runs/<labels> \
        --out DIR [--pairs 8] [--games N] [--answerer stock] [--workers 14]

For each seat that `--answerer` played it takes `--pairs` pairs of neighbouring choices, one pair from each equal part
of the game, or every choice with `--pairs 0`. A choice is an ask with more than one answer that stood. It writes, by
choice: `x.npy` (N, 2, d) in half precision, the trunk's readout of the state and the mean of its tokens; `old.npy`,
the present head's logit; and `rows.npz`: `game`, `seat`, `at` (the choice's place in the seat's game), `task`, and
`score` (the seat's). Rows of one seat's game stand together and in order. A game with no score, or one that does not
read, is left out and counted.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter, deque
from concurrent.futures import Future, ProcessPoolExecutor
from pathlib import Path
from typing import Any

os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np

from anvil.v2 import batch as B
from anvil.v2 import sources as S
from anvil.v2 import store, stream, taskread, train
from anvil.v2.encode import Encoder, Limits, OverLimit, Tables

_ENC: Encoder | None = None
_PAIRS, _BY = 0, ""


def _begin(card: str, abil: str, span: int, pairs: int, by: str) -> None:
    global _ENC, _PAIRS, _BY
    _ENC, _PAIRS, _BY = Encoder(Tables.load(card, abil), Limits(span=span)), pairs, by


def places(n: int, pairs: int, rng: np.random.Generator) -> list[int]:
    """The first of each pair of neighbours and the one after it: one pair from each of `pairs` equal parts of a
    game of n choices, no choice twice. All of them where the game has no more, or with `pairs` 0."""
    if not pairs or n <= 2 * pairs:
        return list(range(n))
    edge = np.linspace(0, n, pairs + 1).astype(int)
    out: list[int] = []
    for a, b in zip(edge, edge[1:]):
        i = int(rng.integers(a, b - 1))
        out += [i, i + 1]
    return out


def _one(row: store.Row, game: int) -> tuple[list[Any], str | None]:
    assert _ENC is not None
    out: list[Any] = []
    try:
        frame = store.read_row(row)
        for seat, p in enumerate(frame.game["players"]):
            if p.get("ans") != _BY:
                continue
            rec = S.game_record(frame, store.read_seat(frame, seat), _ENC.limits.span)
            if rec.score is None:
                return [], f"no score: {rec.end_kind}"
            ds = [d for d in rec.decisions if d.pos.decision and d.observed]
            for i in places(len(ds), _PAIRS, np.random.default_rng([229, game, seat])):
                out.append((_ENC.encode(ds[i].pos), ds[i].steps, game, seat, i, str(ds[i].pos.task), rec.score))
    except OverLimit:
        return [], "over a limit"
    except (*store.UNREADABLE, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
        return [], f"unread: {type(e).__name__}"
    return out, None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True)
    ap.add_argument("--store", required=True, nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--pairs", type=int, default=8)
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--answerer", default="stock")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--batch", type=int, default=256)
    args = ap.parse_args()
    import torch

    net, rec = train.load_net(args.state)
    net = net.to("cuda").eval()
    rows = [r for s in args.store for r in store.rows(s, by_worker=True)] if args.answerer != "stock" else \
        stream.budget([Path(s) for s in args.store], args.games)
    rows = rows[:args.games]
    xs, olds, meta, left = [], [], [], Counter()
    at0 = time.monotonic()
    held: list[Any] = []

    def run() -> None:
        x = np.empty((len(held), 2, net.d), np.float16)
        old = np.empty(len(held), np.float32)
        for part in taskread.cut([h[0].n_tok for h in held], args.batch):
            b = B.collate([held[i][0] for i in part], [held[i][1] for i in part]).to("cuda")
            feats, _ = net.encode(b)
            real = (~b.pad).unsqueeze(-1)
            mean = (feats * real).sum(1) / real.sum(1)
            x[part] = torch.stack([feats[:, 0], mean], 1).float().cpu().numpy()
            old[part] = net.value(feats, b.pad).float().cpu().numpy()
        if not np.isfinite(x).all():
            raise SystemExit("a stored vector is not finite in half precision")
        xs.append(x)
        olds.append(old)
        meta.extend(h[2:] for h in held)
        held.clear()

    with ProcessPoolExecutor(args.workers, initializer=_begin, initargs=(
            net.cfg.card_stem, net.cfg.abil_stem, rec["recipe"]["span"], args.pairs, args.answerer)) as ex, torch.no_grad():
        waiting: deque[Future[Any]] = deque()
        todo = iter(enumerate(rows))
        done = 0
        while True:
            for g, r in todo:
                waiting.append(ex.submit(_one, r, g))
                if len(waiting) >= 8 * args.workers:
                    break
            if not waiting:
                break
            got, why = waiting.popleft().result()
            done += 1
            if why:
                left[why] += 1
            held += got
            if len(held) >= 4096:
                run()
            if done % 2000 == 0:
                print(f"{done} of {len(rows)} games, {len(meta)} choices, {time.monotonic() - at0:.0f} s", flush=True)
        if held:
            run()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    game, seat, place, task, score = (np.array(c) for c in zip(*meta))
    np.save(out / "x.npy", np.concatenate(xs))
    np.save(out / "old.npy", np.concatenate(olds))
    np.savez(out / "rows.npz", game=game, seat=seat, at=place, task=task, score=score)
    (out / "made.json").write_text(json.dumps({"state": args.state, "manifest_sha256": train.sha256(
        Path(args.state) / train.MANIFEST), "store": args.store, "pairs": args.pairs, "answerer": args.answerer,
        "games": len(rows), "left_out": dict(left), "choices": len(meta)}, indent=1))
    print(f"{len(rows)} games, {len(meta)} choices, left out {dict(left)}, {time.monotonic() - at0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
