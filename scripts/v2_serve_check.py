"""How often a served game differs from itself, on v2's server (`O-015`; contracts 4.5).

Stored games are sent to a server as a worker sends them, with every seat
read as the model's, and the server's answers are compared between serving
modes. The stored answers stay applied, so every ask is a position of its
own and a difference at one ask moves no later one: the count is a rate for
each ask, and the share of games that would differ follows from it.

Three servers on one checkpoint answer the same asks:

- `alone`, twice: every position in a batch of its own. The two passes must
  agree in every answer and every number, or the mode is not what a proof
  can stand on.
- `batched`, in two compositions: the games' asks interleaved in waves of
  `--wave` games, and again in another order with another wave.

It reports the asks whose whole answer differs between each pair, greedy and
sampled, and the largest difference in a step's log probability.

    uv run python scripts/v2_serve_check.py --store data/runs/<frames> --state <run>/iter-NNNN \
        --games 16 --out <dir>/summary.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import torch

from anvil.v2 import serve, store
from anvil.v2.encode import Limits, Tables
from anvil.v2.net import V2Net


def run(srv: serve.Server, frames: list[store.Frame], wave: int, reverse: bool) -> dict:
    """Serve the games `wave` at a time, their asks interleaved."""
    out = {}
    for at in range(0, len(frames), wave):
        group = list(enumerate(frames[at:at + wave], start=at))
        if reverse:
            group.reverse()
        queues = []
        for i, fr in group:
            game, asks, _ = serve.session_of(fr, f"g{i}")
            srv.open(f"g{i}", game)
            queues.append(list(asks))
        while any(queues):
            for ans in srv.answer([q.pop(0) for q in queues if q]):
                out[(ans.game_id, ans.seq)] = ans
        for i, _ in group:
            srv.close(f"g{i}")
    return out


def compare(a: dict, b: dict) -> dict:
    differ, faults, worst, n = 0, 0, 0.0, 0
    for key, x in a.items():
        y = b[key]
        if not (x.answered and y.answered):
            faults += 1
            continue
        n += 1
        if (x.picks, x.number) != (y.picks, y.number):
            differ += 1
        elif x.logp and y.logp:
            worst = max(worst, max(abs(p - q) for p, q in zip(x.logp, y.logp)))
    return {"asks": n, "differ": differ, "faulted": faults, "max_logp_difference": worst,
            "identical_numbers": worst == 0.0 and differ == 0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", required=True)
    ap.add_argument("--state", required=True, help="a committed iteration of a v2 training run")
    ap.add_argument("--games", type=int, default=16)
    ap.add_argument("--wave", type=int, default=8)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    state = Path(args.state)
    rec = json.loads((state / "state.json").read_text())
    net = V2Net.from_config(rec["net"])
    net.load_state_dict(torch.load(state / "model.pt", map_location="cpu", weights_only=True))
    net.to(args.device).eval()
    tables = Tables.load(rec["net"]["card_stem"], rec["net"]["abil_stem"])
    frames = [serve.as_model_seats(fr, range(len(fr.game["players"])))
              for fr in store.frames(args.store, args.games)]
    summary: dict = {"store": Path(args.store).name, "state": str(state), "games": len(frames),
                     "device": args.device, "wave": args.wave, "modes": {}}
    ok = True
    for name, greedy in (("greedy", True), ("sampled", False)):
        def make(alone: bool) -> serve.Server:
            return serve.Server(net, tables, rec["fit"], Limits(span=rec["recipe"]["span"]),
                                greedy=greedy, temperature=args.temperature, salt=1, alone=alone)

        passes, seconds = {}, {}
        for label, alone, wave, reverse in (("alone", True, 1, False), ("alone_again", True, 1, True),
                                            ("batched", False, args.wave, False),
                                            ("batched_other", False, max(2, args.wave // 2 + 1), True)):
            srv = make(alone)
            at = time.monotonic()
            passes[label] = run(srv, frames, wave, reverse)
            seconds[label] = round(time.monotonic() - at, 1)
            faults = Counter(why for (_, why), n in srv.faults.items() for _ in range(n))
            print(f"{name} {label}: {len(passes[label])} asks, {seconds[label]} s, faults {dict(faults)}",
                  flush=True)
        asks = len(passes["alone"])
        per_seat_game = asks / (2 * len(frames))
        mode = {"seconds": seconds, "asks_a_seat_game": round(per_seat_game, 1),
                "alone_vs_alone": compare(passes["alone"], passes["alone_again"]),
                "alone_vs_batched": compare(passes["alone"], passes["batched"]),
                "batched_vs_batched": compare(passes["batched"], passes["batched_other"])}
        for pair in ("alone_vs_batched", "batched_vs_batched"):
            c = mode[pair]
            rate = c["differ"] / max(1, c["asks"])
            c["rate_per_ask"] = rate
            c["share_of_seat_games_that_would_differ"] = 1.0 - (1.0 - rate) ** per_seat_game
        ok = ok and mode["alone_vs_alone"]["identical_numbers"]
        summary["modes"][name] = mode
        print(json.dumps(mode, indent=1), flush=True)
    summary["alone_is_the_same_twice"] = ok
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(summary, indent=1))
    print("PASS" if ok else "FAIL: the alone mode is not the same twice")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
