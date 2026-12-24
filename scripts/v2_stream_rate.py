"""How fast imitation's games reach the network, and how well their examples are mixed (`O-217`).

    uv run python scripts/v2_stream_rate.py <run>... --workers 1 2 4 --batch 64
    uv run python scripts/v2_stream_rate.py <run>... --workers 4 --batch 64 256 --device cuda

Without `--device` it times the path to a collated batch: `examples/s` is from the first block's arrival on, over
`--examples` of them. With it, the full-size network is also timed: `in memory` is the trainer's step on examples drawn
beforehand, collation included, and `whole` the same step reading from disk. `company` is the mean number of other examples
of an example's own game in its batch.
"""

from __future__ import annotations

import argparse
import time

import torch

from anvil.v2 import batch as B
from anvil.v2 import stream, train
from anvil.v2.encode import Tables
from anvil.v2.net import V2Net

CARDS, ABILITIES = "data/embeddings/cf2ca6ba-qwen3", "data/embeddings/abil-cf2ca6ba-m14-qwen3"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--workers", type=int, nargs="+", default=[1, 2, 4])
    ap.add_argument("--batch", type=int, nargs="+", default=[64])
    ap.add_argument("--block-games", type=int, default=train.Recipe.block_games)
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--examples", type=int, default=20000)
    ap.add_argument("--device", default=None)
    ap.add_argument("--cards", default=CARDS)
    ap.add_argument("--abilities", default=ABILITIES)
    a = ap.parse_args()
    tables = Tables.load(a.cards, a.abilities)
    for size in a.batch:
        recipe = train.Recipe(batch=size, block_games=a.block_games, constant=float(size), value_constant=float(size),
                              grad_rows_every=0)
        for workers in a.workers:
            s = stream.Stream(a.runs, tables, recipe, games=a.games, workers=workers)
            t0 = time.perf_counter()
            s.draw(size)
            first = time.perf_counter() - t0
            steps = max(1, a.examples // size)
            company, seen, collate = 0.0, 0, 0.0
            t0 = time.perf_counter()
            for _ in range(steps):
                s.draw(size)
                t = time.perf_counter()
                B.collate([e.enc for e in s.examples.values()], [e.steps for e in s.examples.values()])
                collate += time.perf_counter() - t
                company += stream.company([s.tracks[i].key for i in s.examples])
                seen += size
            took = time.perf_counter() - t0
            line = (f"batch {size} workers {workers}: first batch {first:.1f} s, {seen / took:.0f} examples/s, collate alone "
                    f"{seen / collate:.0f}/s, company {company / steps:.3f}")
            if a.device:
                torch.manual_seed(0)
                net = V2Net.from_tables(a.cards, a.abilities)
                trainer = train.Trainer(net, recipe, s, a.device)
                wait = torch.cuda.synchronize if a.device.startswith("cuda") else lambda: None
                for _ in range(5):
                    trainer.step()
                wait()
                t0 = time.perf_counter()
                for _ in range(steps):
                    trainer.step()
                wait()
                line += f", whole {steps * size / (time.perf_counter() - t0):.0f}/s"
                held = []
                for _ in range(16):
                    s.draw(size)
                    held.append((s.examples, s.tracks))
                s.draw = lambda k, at=iter(held * (steps // 16 + 1)): _put(s, *next(at))  # type: ignore[method-assign]
                t0 = time.perf_counter()
                for _ in range(steps // 16 * 16):
                    trainer.step()
                wait()
                line += f", trainer on batches in memory {steps // 16 * 16 * size / (time.perf_counter() - t0):.0f}/s"
            print(line, flush=True)
            s.close()
    return 0


def _put(s: stream.Stream, examples: dict[int, train.Example], tracks: dict[int, train.Track]) -> list[int]:
    s.examples, s.tracks = examples, tracks
    return list(examples)


if __name__ == "__main__":
    raise SystemExit(main())
