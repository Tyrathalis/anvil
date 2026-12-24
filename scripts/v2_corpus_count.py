"""What a store of recorded games holds for each task of v2: the counts the first rung's corpus is sized by (O-145).

A task's example is an answer the imitation source learns from: the teacher's, it stood, it carries no
`unlearned` reason and the ask had more than one answer. The report gives each task's examples a game, the
share of seat-games that hold one, and the games that a floor of examples needs. It also gives the positions
a game, the encoded bytes and the encoding seconds a position, which price a corpus.

    uv run python scripts/v2_corpus_count.py <run>... --jobs 6 [--cards ... --abilities ...] [--floor 1000]
"""

from __future__ import annotations

import argparse
import time
from collections import Counter
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np

from anvil.v2 import sources as S
from anvil.v2 import store, train
from anvil.v2.encode import Encoder, Limits, Tables

CARDS, ABILITIES = "data/embeddings/cf2ca6ba-qwen3", "data/embeddings/abil-cf2ca6ba-m14-qwen3"


def size(x: Any) -> int:
    """The bytes of the arrays an encoded position holds."""
    if isinstance(x, np.ndarray):
        return x.nbytes
    if hasattr(x, "nbytes"):
        return int(x.nbytes)
    if isinstance(x, dict):
        return sum(size(v) for v in x.values())
    if isinstance(x, (list, tuple)):
        return sum(size(v) for v in x)
    if hasattr(x, "__dict__"):
        return sum(size(v) for v in vars(x).values())
    return 0


def shard(args: tuple[list[str], int, int, str, str]) -> dict[str, Any]:
    runs, k, of, cards, abilities = args
    recipe = train.Recipe()
    encoder = Encoder(Tables.load(cards, abilities), Limits(span=recipe.span))
    out: dict[str, Any] = {"n": Counter(), "examples": Counter(), "seats": Counter(), "picks": Counter()}
    i = -1
    for run in runs:
        for frame in store.frames(run):
            i += 1
            if i % of != k:
                continue
            corpus = train.Corpus()
            t0 = time.perf_counter()
            corpus.add(frame, encoder, recipe)
            out["n"]["seconds"] += time.perf_counter() - t0
            out["n"]["games"] += 1
            out["n"]["bytes"] += sum(size(e.enc) + size(e.steps) for e in corpus.examples)
            out["n"]["tokens"] += sum(int(getattr(e.enc, "n_tok", 0)) for e in corpus.examples)
            out["n"].update({f"skipped:{a}": b for a, b in corpus.skipped.items()})
            for track in corpus.tracks:
                out["n"]["seat_games"] += 1
                seen: Counter[str] = Counter()
                for e in corpus.examples[track.first:track.first + track.count]:
                    out["n"]["positions"] += 1
                    if e.by in S.TEACHERS and not e.weightless:
                        out["n"]["answered"] += 1
                        if e.chosen:
                            seen[str(e.task)] += 1
                            out["picks"][str(e.task)] += len(e.steps)
                out["examples"].update(seen)
                out["seats"].update(seen.keys())
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--cards", default=CARDS)
    ap.add_argument("--abilities", default=ABILITIES)
    ap.add_argument("--floor", type=int, default=1000)
    a = ap.parse_args()
    runs = [str(r) for r in a.runs]
    total: dict[str, Counter[Any]] = {"n": Counter(), "examples": Counter(), "seats": Counter(), "picks": Counter()}
    with get_context("spawn").Pool(a.jobs) as pool:
        for one in pool.imap_unordered(shard, [(runs, k, a.jobs, a.cards, a.abilities) for k in range(a.jobs)]):
            for key, v in one.items():
                total[key].update(v)
    n = total["n"]
    g, p = n["games"], max(1, n["positions"])
    if not g:
        print("no game was read")
        return 1
    print(f"{g} games, {n['seat_games']} seat-games: {p / g:.0f} positions a game, of them {n['answered'] / g:.0f} the "
          f"teacher's and {sum(total['examples'].values()) / g:.0f} with a choice; {n['bytes'] / p / 1024:.1f} KB and "
          f"{1000 * n['seconds'] / p:.2f} ms to encode a position")
    print("not learned from:", {k[8:]: round(v / g, 2) for k, v in n.most_common() if k.startswith("skipped:")})
    print(f"{'task':44s} {'examples':>9s} {'a game':>8s} {'seat-games':>11s} {'picks':>7s}  games for {a.floor}")
    for task, m in total["examples"].most_common():
        print(f"{task:44s} {m:9d} {m / g:8.2f} {total['seats'][task] / n['seat_games']:11.1%} "
              f"{total['picks'][task] / m:7.2f}  {a.floor * g / m:,.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
