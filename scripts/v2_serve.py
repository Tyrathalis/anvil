"""Serve v2's seats to the fork's workers over the wire (M14 Build 1, registry `O-096`; `v2-controller.md`).

    uv run python scripts/v2_serve.py --state data/training/<run>/iter-0001 --port 50151 --alone

A worker reaches the server with `-v2seat wire:<host>:<port>` beside `-v2frame` (the harness passes both through
`--forge-args`). The server answers every ask of the seats a game's record gives the model, from one committed
iteration of a v2 training run. `--alone` serves each position in a batch of its own, in which an answer depends
on nothing else in flight; a proof that needs one game to be the same game twice runs so. `--sample` draws each
answer, where the default takes the most likely one.

Two more servers are here for the wire client's proof, and neither holds a network:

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
import hashlib
import json
import os
import queue
import signal
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import zstandard

from anvil.v2 import contract as C
from anvil.v2 import serve, transport
from anvil.v2.pb import wire_pb2 as pb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from b1_wire_report import level  # noqa: E402

FAULT_KINDS = serve.FAULTS + ("invalid:range", "invalid:count", "invalid:kind", "invalid:unset")
VOID_KINDS = ("hang", "late", "drop", "desync", "cursor")


# --- a server that answers from a recorded run ----------------------------------------------------------


@dataclass
class _Replayed:
    g: int
    lines: list[bytes]
    held: int = 1
    dead: bool = False


class Replay:
    """The session's logic of `anvil.v2.serve.Server`, with a recorded run's answers in the network's place."""

    checkpoint_sha256 = ""          # it holds no network

    def __init__(self, run: str | Path):
        self.checkpoint = f"replay:{Path(run).name}"
        self.where: dict[int, tuple[Path, dict[str, Any]]] = {}
        for idx in sorted(Path(run).glob("workers/*/v2.idx.jsonl")):
            for line in idx.read_text().splitlines():
                row = json.loads(line)
                self.where[row["g"]] = (idx.with_name("v2.zst"), row)
        self.games: dict[str, _Replayed] = {}
        self.stats: Counter = Counter()
        self.faults: Counter = Counter()

    def _lines(self, g: int) -> list[bytes]:
        path, row = self.where[g]
        with open(path, "rb") as f:
            f.seek(row["off"])
            raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
        return raw.splitlines(keepends=True)

    def open(self, game_id: str, game_record: bytes) -> None:
        g = json.loads(game_record)["g"]
        lines = self._lines(g)
        self.stats["opened"] += 1
        if level(game_record, set()) != level(lines[0], set()):
            self.stats["game_record_differs"] += 1
        self.games[game_id] = _Replayed(g, lines)

    def close(self, game_id: str, records: bytes = b"", first: int | None = None) -> int:
        game = self.games.pop(game_id, None)
        held = serve.closed_count(game, records, first)
        if game is None:
            return held
        if first is None:
            self.stats["abandoned"] += 1
            return held
        got = records.splitlines(keepends=True)
        want = game.lines[first:]
        same = (not game.dead and first == game.held and len(got) == len(want) and got[:-1] == want[:-1]
                and bool(got) and level(got[-1], set()) == level(want[-1], set()))
        self.stats["closed_the_same" if same else "closed_another_way"] += 1
        return held

    def _fault(self, ask: serve.Ask, game: _Replayed | None, reason: str, what: str) -> serve.Answer:
        self.faults[("?", reason)] += 1
        self.stats[what] += 1
        if game is not None and reason == "record":
            game.dead = True
        return serve.Answer(ask.game_id, ask.seq, fault=reason, held=game.held if game else 0)

    def answer(self, asks: list[serve.Ask]) -> list[serve.Answer]:
        out = []
        for ask in asks:
            game = self.games.get(ask.game_id)
            if game is None or game.dead:
                out.append(self._fault(ask, game, "record", "ask_of_no_open_game"))
                continue
            n = len(ask.records.splitlines())
            if ask.first != game.held or ask.records != b"".join(game.lines[ask.first:ask.first + n]):
                out.append(self._fault(ask, game, "record", "ask_not_the_recorded_bytes"))
                continue
            game.held += n
            ret = None
            for line in game.lines[game.held:]:
                r = json.loads(line)
                if r["k"] == "ret" and r["s"] == ask.seq:
                    ret = r
                    break
                if r["k"] == "dec":
                    break
            if ret is None or ret["by"] != "model":
                out.append(self._fault(ask, game, "server_decline", "ask_the_recording_did_not_answer"))
                continue
            self.stats["answered"] += 1
            mdl = ret["mdl"]
            out.append(serve.Answer(ask.game_id, ask.seq, picks=ret["ans"].get("picks"), number=ret["ans"].get("num"),
                                    logp=mdl["logp"], temperature=mdl["temp"], greedy=mdl.get("greedy", False),
                                    held=game.held))
        return out

    def counters(self) -> dict[str, Any]:
        return {"replay": dict(self.stats)}


# --- the records a server received, kept for the comparison with the frame ----------------------------------


class Dumping:
    """A server whose every closed game's records are written as it received them."""

    def __init__(self, base: Any, where: str | Path):
        self.base = base
        self.where = Path(where)
        self.where.mkdir(parents=True, exist_ok=True)
        self.got: dict[str, list[bytes]] = {}

    @property
    def games(self) -> dict[str, Any]:
        return self.base.games

    @property
    def checkpoint(self) -> str:
        return getattr(self.base, "checkpoint", "")

    @property
    def checkpoint_sha256(self) -> str:
        return getattr(self.base, "checkpoint_sha256", "")

    def open(self, game_id: str, game_record: bytes) -> None:
        self.got[game_id] = [game_record]
        self.base.open(game_id, game_record)

    def answer(self, asks: list[serve.Ask]) -> list[serve.Answer]:
        for a in asks:
            if a.game_id in self.got:
                self.got[a.game_id].append(a.records)
        return self.base.answer(asks)

    def close(self, game_id: str, records: bytes = b"", first: int | None = None) -> int:
        got = self.got.pop(game_id, None)
        game = self.base.games.get(game_id)
        if got is not None:
            # a game its stream left open is kept as what the server held of it when the stream ended
            worker, gid = game_id.rsplit("/", 1)
            name = "".join(c if c.isalnum() or c in "-_" else "_" for c in worker)
            if game is not None and game.dead:
                # a game the server read no further (the fault `record`) is kept as what it held, and its close
                # is answered with that count (interface version 6, point 13)
                held = b"".join(got).splitlines(keepends=True)[:game.held]
                (self.where / f"{name}-{gid}.dead").write_bytes(b"".join(held))
            else:
                kind = "jsonl" if first is not None else "partial"
                (self.where / f"{name}-{gid}.{kind}").write_bytes(b"".join(got) + records)
        return self.base.close(game_id, records, first)

    def counters(self) -> dict[str, Any]:
        return self.base.counters()


# --- the server's side of the counters, and the injections -----------------------------------------------


@dataclass
class _Tally:
    g: str
    asks: int = 0
    faults: Counter = field(default_factory=Counter)        # "callback|reason" -> count
    void: str | None = None
    refused: bool = False


class Counted(transport.Bridge):
    """The transport, counting each game's answers and faults as they are sent, and putting a fault or a loss
    in an answer's place where the schedule says so."""

    fault_rate = 0.0            # at a priority ask
    void_rate = 0.0
    other_fault_rate = 0.0      # at any other ask outside an action
    inner_fault_rate = 0.0      # at an ask inside an action, which the engine may yet refuse and undo
    inner_void_rate = 0.0
    open_drop_rate = 0.0        # a stream dropped as a game is opened, before any ask
    open_refuse_rate = 0.0      # a game the server does not hold: every ask of it is the fault `record`
    inject_seed = 0

    def __init__(self, server: Any, **kw: Any):
        self.tally: dict[str, _Tally] = {}
        self.lock = threading.Lock()
        super().__init__(server, **kw)

    def _draw(self, ask: pb.Ask, what: str) -> float:
        text = f"{self.inject_seed}|{ask.game_id}|{ask.seq}|{what}".encode()
        return int.from_bytes(hashlib.blake2b(text, digest_size=8).digest(), "little") / 2.0 ** 64

    def _opened(self, out: queue.Queue, key: str, game: pb.GameOpen) -> None:
        at = pb.Ask(game_id=game.game_id, seq=0)
        if self.open_refuse_rate and self._draw(at, "refuse") < self.open_refuse_rate:
            # as a game record the server could not read leaves it: the game is not held (the review of
            # 12-19, F1)
            with self.lock:
                self.tally.setdefault(key, _Tally(game.game_id)).refused = True
            self.server.close(key)
            return
        if self.open_drop_rate and self._draw(at, "open") < self.open_drop_rate:
            with self.lock:
                self.tally.setdefault(key, _Tally(game.game_id)).void = "open@-1"
            out.put(("abort", "an injected drop at a game's opening"))

    def _send(self, out: queue.Queue, key: str, ask: pb.Ask, ans: serve.Answer) -> None:
        with self.lock:
            tally = self.tally.setdefault(key, _Tally(ask.game_id))
            tally.asks += 1
        injecting = any((self.fault_rate, self.void_rate, self.other_fault_rate, self.inner_fault_rate,
                         self.inner_void_rate))
        dec = None
        if ans.fault is not None or injecting:
            try:
                dec = json.loads(ask.records.rstrip(b"\n").rsplit(b"\n", 1)[-1])
            except ValueError:
                dec = {}
        cb = (dec or {}).get("cb") or "?"
        if ans.fault is not None:
            with self.lock:
                tally.faults[f"{cb}|{ans.fault}"] += 1
            out.put(transport.to_wire(ans, ask.game_id))
            return
        if not injecting:
            out.put(transport.to_wire(ans, ask.game_id))
            return
        inner = (dec or {}).get("ai", 0) > 0
        priority = cb == "chooseSpellAbilityToPlay()"
        void_rate = self.inner_void_rate if inner else self.void_rate
        fault_rate = self.inner_fault_rate if inner else self.fault_rate if priority else self.other_fault_rate
        u = self._draw(ask, "which")
        if u < void_rate:
            kind = VOID_KINDS[int(self._draw(ask, "void") * len(VOID_KINDS))]
            with self.lock:
                tally.void = f"{kind}@{ask.seq}"
            right = transport.to_wire(ans, ask.game_id)
            if kind == "late":
                threading.Timer(self.deadline_ms / 1000.0 + 1.5, out.put, [right]).start()
            elif kind == "drop":
                out.put(("abort", "an injected drop"))
            elif kind == "desync":
                right.answer.seq = ask.seq + 1
                out.put(right)
            elif kind == "cursor":
                right.answer.held = ans.held + 1
                out.put(right)
            return                                      # hang: nothing is sent
        if u < void_rate + fault_rate:
            kind = FAULT_KINDS[int(self._draw(ask, "fault") * len(FAULT_KINDS))]
            msg = pb.Answer(game_id=ask.game_id, seq=ask.seq, held=ans.held)
            why = kind
            if kind in serve.FAULTS:
                msg.fault = transport.FAULT[kind]
                if kind == "record":
                    msg.held = ask.first               # a server that reads a game no further holds no more of it
                    # and it is read no further: the server's later asks of it are `record` and its close is
                    # answered with what it held before this ask, as a real server's are (point 13)
                    game = self.server.games.get(key)
                    if game is not None:
                        game.dead = "record"
                        game.held = ask.first
            else:
                why = "invalid_reply"
                self._invalid(msg, kind, dec or {})
            with self.lock:
                tally.faults[f"{cb}|{why}"] += 1
            out.put(pb.ServerMsg(answer=msg))
            return
        out.put(transport.to_wire(ans, ask.game_id))

    @staticmethod
    def _invalid(msg: pb.Answer, kind: str, dec: dict[str, Any]) -> None:
        """A reply the ask does not take. One the contract would take after all becomes an index out of range."""
        n = len(dec.get("opts", []))
        number = dec.get("form") == "number"
        if kind == "invalid:unset":
            return
        if kind == "invalid:kind":
            if number:
                msg.picks.indices.extend([0])
            else:
                msg.number = 0
            return
        if number:
            msg.number = dec.get("hi", 0) + 1 if kind == "invalid:range" else dec.get("lo", 0) - 1
            return
        picks = [n] if kind == "invalid:range" else [0] * (max(n, dec.get("max") or 0) + 1)
        try:
            if not C.check_answer(dec, {"picks": picks}):
                picks = [n]
        except Exception:
            picks = [n]
        msg.picks.indices.extend(picks)

    def counters(self) -> dict[str, Any]:
        with self.lock:
            games = [{"key": k, "g": t.g, "asks": t.asks, "void": t.void, "refused": t.refused,
                      "faults": [{"cb": f.rsplit("|", 1)[0], "why": f.rsplit("|", 1)[1], "n": n}
                                 for f, n in sorted(t.faults.items())]} for k, t in self.tally.items()]
        return {"games": games, "abandoned": self.abandoned, "errors": self.errors,
                "inject": {"seed": self.inject_seed, "fault_rate": self.fault_rate, "void_rate": self.void_rate,
                           "other_fault_rate": self.other_fault_rate, "inner_fault_rate": self.inner_fault_rate,
                           "inner_void_rate": self.inner_void_rate, "open_drop_rate": self.open_drop_rate,
                           "open_refuse_rate": self.open_refuse_rate},
                "server": self.server.counters()}


def load(state: str | Path, device: str, **kw: Any) -> serve.Server:
    """A server of one committed iteration of a v2 training run. The hello
    names it by its run directory and its own, and by the hash of its
    manifest, which holds the hash of every file of the state."""
    import torch

    from anvil.v2 import train
    from anvil.v2.encode import Limits, Tables
    from anvil.v2.net import V2Net

    state = Path(state)
    train.check_manifest(state)
    where = state.resolve()
    kw.setdefault("checkpoint", f"{where.parent.name}/{where.name}")
    kw.setdefault("checkpoint_sha256", train.sha256(state / train.MANIFEST))
    rec = json.loads((state / "state.json").read_text())
    net = V2Net.from_config(rec["net"])
    net.load_state_dict(torch.load(state / "model.pt", map_location="cpu", weights_only=True))
    net.to(device).eval()
    tables = Tables.load(rec["net"]["card_stem"], rec["net"]["abil_stem"])
    return serve.Server(net, tables, rec["fit"], Limits(span=rec["recipe"]["span"]), **kw)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--state", help="a committed iteration of a v2 training run")
    src.add_argument("--replay", help="a recorded run whose answers are given again")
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

    if args.replay:
        server: Any = Replay(args.replay)
    else:
        import torch

        device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
        server = load(args.state, device, greedy=not args.sample, temperature=args.temperature,
                      salt=args.salt, alone=args.alone)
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
