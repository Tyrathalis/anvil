"""Run v2's main loop, or go on with one: play, learn, look (`anvil.v2.loop`; `O-098`).

    uv run python -m anvil.runs launch --name <NAME> --dir data/training/<NAME> --watch 'data/runs/<NAME>-*' \
        --launched-by '<name> [<ref>]' --stall-min 45 --resume-on-gone -- \
        uv run python scripts/v2_loop.py --name <NAME> --start <state> --read <its fit read>.json --seed-base <N> \
        --games 9600 -- --lr 1e-5 --value-lr 1e-5 --batch 16 ...

What stands after the last `--` is the trainer's recipe (`scripts/v2_train.py`), registered with the loop. The same
command goes on with a loop that died or was stopped; `--games` and `--hours` say how far it goes and may change. A
STOP file in the loop's folder ends it between two parts of a batch, and at once in a parked fit; `anvil.runs pause`
writes it. The ledger is `data/training/<NAME>/ledger.jsonl`, and the states are under `run/`.

The code read is this checkout's, by every part of every batch: a long run is launched from a worktree of its own, with
links to the main folder's `data/runs`, `data/training`, `data/embeddings` and `data/pool`.

Exit codes: 0 the games are played or the hours are spent, 1 a failure or a guard, 2 other settings than the
registered ones, 3 stopped by a STOP file.
"""

from __future__ import annotations

import argparse
import sys

from anvil.v2.loop import POOLS, REPO, Loop, Paths, Settings, Stop


def main(argv: list[str]) -> int:
    cut = argv.index("--") if "--" in argv else len(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True)
    ap.add_argument("--start", required=True, help="the network the run starts from")
    ap.add_argument("--read", required=True, help="its held-out read, which says what tasks the run may play")
    ap.add_argument("--seed-base", type=int, required=True)
    ap.add_argument("--games", type=int, required=True, help="the games the loop goes to, refused batches among them")
    ap.add_argument("--hours", type=float, default=None, help="the loop hours it ends after")
    ap.add_argument("--batch-games", type=int, default=480)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--port", type=int, default=50181)
    ap.add_argument("--salt", type=int, default=1)
    ap.add_argument("--max-kl", type=float, default=0.06, help="the most a policy may move in one batch")
    ap.add_argument("--watch-store", default="", help="a held-out store of the teacher's games")
    ap.add_argument("--watch-games", type=int, default=512)
    ap.add_argument("--watch-every", type=int, default=1)
    ap.add_argument("--pool", choices=list(POOLS), default="dc", help="the decks the batches are drawn from")
    ap.add_argument("--jar", default=str(REPO / "data/runs/m14-b1/forge-b1-pin8b.jar"))
    ap.add_argument("--fork", default=str((REPO / "../forge-b1c").resolve()))
    a = ap.parse_args(argv[:cut])
    own = vars(a)
    games, hours = own.pop("games"), own.pop("hours")
    try:
        Loop(Settings(**own, recipe=argv[cut + 1:]), Paths(REPO / "data/training" / a.name, REPO / "data/runs")).run(games, hours)
    except Stop as e:
        print(f"[loop] {e}", flush=True)
        return e.code
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
