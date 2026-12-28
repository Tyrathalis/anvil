"""Serve v2's seats to the fork's workers over the wire (M14 Build 1, registry `O-096`; `v2-controller.md`).

    uv run python scripts/v2_serve.py --state data/training/<run>/iter-0001 --approved <fit read>.json --port 50151

A worker reaches the server with `-v2seat wire:<host>:<port>` beside `-v2frame` (the harness passes both through
`--forge-args`). The server answers every ask of the seats a game's record gives the model, from one committed
iteration of a v2 training run. `--alone` serves each position in a batch of its own, in which an answer depends
on nothing else in flight; a proof that needs one game to be the same game twice runs so. `--sample` draws each
answer, where the default takes the most likely one.

A state is served with one of three flags. `--approved` names its held-out read (`scripts/v2_fit_read.py --out`), and
the network plays the tasks that read let through; an ask of another is answered `unfit`. `--own-approval` is for a
state of a run that was started from such a network (`scripts/v2_train.py --start-from`), which carries the read's word. `--serve-all` plays every
task the fit has met, whatever it learned: a proof of the wire or a first look at a broken path needs no more, and
no figure of the network's strength is read so.

Two more ways to serve are for the wire client's proof (`scripts/v2_serve_proof.py`), and neither needs a network:

- `--replay RUN` answers each ask with the answer a recorded run gave it, and counts every ask whose records are
  not the recorded frame's own bytes. A worker served so plays the recorded game again.
- `--fault-rate` and `--void-rate` put faults and losses in the answers' place, by a schedule that is a function
  of the game, the ask and `--inject-seed`: the six reasons a server gives, four replies no ask takes, and five
  ways to lose a session (no answer, a late one, a dropped stream, another ask's answer, another count). The
  rates are set apart for a priority ask, for another ask outside an action, and for an ask inside an action,
  since the last two are rare and are where a fault or a loss meets the undo. `--open-drop-rate` drops a
  stream as a game is opened, and `--open-refuse-rate` leaves a game unheld, as a game record the server
  cannot read does.

The server's hello names the iteration it serves by its run directory and its own, with the hash of its
manifest, and every close of a game is answered with the count of records the server holds of it.

`--counters FILE` is the server's side of the fault counters, game by game (contracts 2.2.8), and `--dump DIR`
holds each closed game's records as the server received them. SIGTERM writes the counters and stops; SIGUSR1
asks every worker to finish its game and leave.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

from anvil.v2 import serve, transport

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v2_serve_proof import Counted, Dumping, Replay  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--state", help="a committed iteration of a v2 training run")
    src.add_argument("--replay", help="a recorded run whose answers are given again")
    by = ap.add_mutually_exclusive_group()
    by.add_argument("--approved", help="the state's held-out read, which says what tasks it may play")
    by.add_argument("--own-approval", action="store_true", help="play the tasks the state's run was started with")
    by.add_argument("--serve-all", action="store_true", help="play every task the fit has met; for proofs")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--device", default=None)
    ap.add_argument("--alone", action="store_true", help="each position in a batch of its own")
    ap.add_argument("--sample", action="store_true", help="draw each answer; the default takes the most likely")
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument("--salt", type=int, default=0)
    ap.add_argument("--deadline-ms", type=int, default=30000, help="the deadline a worker is told to hold")
    ap.add_argument("--max-batch", type=int, default=64)
    ap.add_argument("--window-ms", type=float, default=2.0)
    ap.add_argument("--dump", default=None)
    ap.add_argument("--counters", default=None)
    ap.add_argument("--fault-rate", type=float, default=0.0, help="a fault in a priority ask's answer's place")
    ap.add_argument("--void-rate", type=float, default=0.0, help="a loss in the place of an answer outside an action")
    ap.add_argument("--other-fault-rate", type=float, default=None,
                    help="a fault at an ask that is no priority ask and inside no action (--fault-rate unless set)")
    ap.add_argument("--inner-fault-rate", type=float, default=None,
                    help="a fault at an ask inside an action (--fault-rate unless set)")
    ap.add_argument("--inner-void-rate", type=float, default=None,
                    help="a loss at an ask inside an action (--void-rate unless set)")
    ap.add_argument("--open-drop-rate", type=float, default=0.0, help="a stream dropped as a game is opened")
    ap.add_argument("--open-refuse-rate", type=float, default=0.0, help="a game the server does not hold")
    ap.add_argument("--inject-seed", type=int, default=0)
    args = ap.parse_args()
    if args.state and not (args.approved or args.own_approval or args.serve_all):
        ap.error("--state needs --approved, --own-approval or --serve-all")

    if args.replay:
        server: Any = Replay(args.replay)
    else:
        import torch

        device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
        server = serve.load(args.state, device, args.approved, args.own_approval, greedy=not args.sample, temperature=args.temperature,
                      salt=args.salt, alone=args.alone)
        kept = sorted(t for t, r in server.fit.items() if not r.get("served"))
        print(f"tasks handed to the heuristic: {', '.join(kept) or 'none'}", flush=True)
    if args.dump:
        server = Dumping(server, args.dump)
    Counted.fault_rate, Counted.void_rate, Counted.inject_seed = args.fault_rate, args.void_rate, args.inject_seed
    Counted.other_fault_rate = args.fault_rate if args.other_fault_rate is None else args.other_fault_rate
    Counted.inner_fault_rate = args.fault_rate if args.inner_fault_rate is None else args.inner_fault_rate
    Counted.inner_void_rate = args.void_rate if args.inner_void_rate is None else args.inner_void_rate
    Counted.open_drop_rate, Counted.open_refuse_rate = args.open_drop_rate, args.open_refuse_rate
    rpc, bridge, port = transport.start(server, f"{args.host}:{args.port}", bridge_class=Counted,
                                        max_batch=args.max_batch, window=args.window_ms / 1000.0,
                                        deadline_ms=args.deadline_ms)
    assert isinstance(bridge, Counted)

    def write() -> None:
        if args.counters:
            tmp = Path(args.counters + ".tmp")
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(bridge.counters(), indent=1))
            os.replace(tmp, args.counters)

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGUSR1, lambda *_: bridge.drain("the operator asked"))
    what = f"replay of {args.replay}" if args.replay else f"{args.state} ({'alone' if args.alone else 'batched'}, " \
        f"{'sampled' if args.sample else 'greedy'})"
    print(f"v2 server on {args.host}:{port}: {what}", flush=True)
    at = time.monotonic()
    while not stop.wait(10.0):
        write()
        if time.monotonic() - at > 300:
            at = time.monotonic()
            c = bridge.counters()
            print(f"games {len(c['games'])}, asks {sum(g['asks'] for g in c['games'])}, "
                  f"abandoned {c['abandoned']}, errors {c['errors']}", flush=True)
    rpc.stop(2).wait()
    bridge.stop()
    write()
    print("v2 server stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
