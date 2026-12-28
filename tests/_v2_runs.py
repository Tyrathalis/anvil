"""What the tests of v2 share: the contract's fixture frame, a small network with its tables and server, a corpus
to fit it on, and runs on disk (v2 frames as a worker writes them, and an old-bridge run's rows)."""

from __future__ import annotations

import copy
import json
import queue
from pathlib import Path
from typing import Iterable

import grpc
import torch
import zstandard

from anvil.v2 import contract as C
from anvil.v2 import encode, serve, store, train
from anvil.v2.net import NetConfig, V2Net
from anvil.v2.pb import wire_pb2 as pb
from anvil.v2.pb import wire_pb2_grpc as pb_grpc

FORK = "04b0f0696d"


# --- the contract's fixture, and a small network that reads it ---------------------------------


def records() -> list[dict]:
    """The contract's fixture frame, read anew, so a test may change what it is given."""
    return [json.loads(ln) for ln in (C.HERE / "fixtures" / "frame.jsonl").read_text().splitlines()]


def frame(g: int = 0, seed: int | None = None) -> store.Frame:
    recs = records()
    if seed is not None:
        recs[0]["seed"] = seed
    return store.Frame("fixture", "w", g, recs)


def tables() -> encode.Tables:
    return encode.Tables({"Change the Equation": 0, "Thundering Falls": 1, "Counterspell": 2},
                         {"6263bd32bff0e2ec": 0, "71137e6fc3d17b5a": 1})


def small_net(seed: int = 0, **kw) -> V2Net:
    """A small network. The text tables are not a checkpoint's, so they are
    the same for every seed; the seed makes the weights."""
    g = torch.Generator().manual_seed(99)
    card, abil = torch.randn(3, 12, generator=g), torch.randn(2, 12, generator=g)
    torch.manual_seed(seed)
    cfg = NetConfig(d_model=32, n_heads=4, n_layers=2, d_id=8, d_ptr=16, n_cards=3, d_card_text=12,
                    n_abil=2, d_abil=12, **kw)
    return V2Net(cfg, card, abil)


# --- a server of it, and a worker's side of a session -------------------------------------------


def all_fit() -> dict:
    tasks = {p.task for seat in (0, 1) for p in store.read_seat(frame(), seat).positions}
    return {t: {"served": True} for t in tasks if t}


def server(**kw) -> serve.Server:
    base = dict(net=small_net().double(), tables=tables(), fit=all_fit(), limits=encode.Limits(span=8))
    return serve.Server(**{**base, **kw})


def play(srv: serve.Server, fr: store.Frame, game_id: str = "g") -> list[serve.Answer]:
    game, asks, rest = serve.session_of(fr, game_id)
    srv.open(game_id, game)
    out = [srv.answer([a])[0] for a in asks]
    srv.close(game_id, rest)
    return out


class Worker:
    """A worker's side of one session."""

    def __init__(self, port: int, **hello):
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.out: queue.Queue = queue.Queue()
        self.replies = pb_grpc.SeatBridgeStub(self.channel).Session(iter(self.out.get, None))
        base = dict(interface_version=C.INTERFACE_VERSION, store_schema=C.STORE_SCHEMA, worker_id="w0",
                    fork_commit="x", catalogue_sha256=C.catalogue_sha256())
        self.send(hello=pb.WorkerHello(**{**base, **hello}))

    def send(self, **msg) -> None:
        self.out.put(pb.WorkerMsg(**msg))

    def ask(self, **msg) -> pb.ServerMsg:
        self.send(**msg)
        return next(self.replies)

    def close(self) -> None:
        self.out.put(None)
        self.channel.close()


# --- a corpus to fit it on ----------------------------------------------------------------------


def frames(n: int = 6, teacher: bool = True) -> list[store.Frame]:
    """The fixture's game n times over. With `teacher`, the model's answers
    are given as the stock controller's, so an imitation source has picks."""
    recs = records()
    out = []
    for g in range(n):
        mine = copy.deepcopy(recs)
        if teacher:
            for r in mine:
                if r["k"] == "ret" and r["by"] == "model":
                    r["by"] = "stock"
                    del r["mdl"]
        if g % 2:
            mine[-1]["winner"] = 1
        out.append(store.Frame("fixture", "w", g, mine))
    return out


def corpus(recipe: train.Recipe, **kw) -> train.Corpus:
    return train.Corpus.from_frames(frames(**kw), tables(), recipe, ref={"run": "fixture"})


def recipe(**kw) -> train.Recipe:
    base = dict(batch=8, steps=3, constant=8.0, value_constant=8.0, lr=1e-2, warmup=4,
                span=8, grad_rows_every=2, chunk=5, max_fallback_share=1.0)
    return train.Recipe(**{**base, **kw})


def same_state(a, b) -> bool:
    return all(train.sha256(a / name) == train.sha256(b / name) for name in ("model.pt", "opt.pt"))


def state_record(state) -> dict:
    """A state's record without its wall time."""
    rec = json.loads((state / "state.json").read_text())
    rec["counters"].pop("wall")
    return rec


# --- runs on disk -------------------------------------------------------------------------------


def header(g: int, seed: int, decks: tuple[str, str], model_seat: int | None, fork: str = FORK,
           pool: str = "cf2ca6ba") -> dict:
    players = [{"deck": d, "ans": "model" if i == model_seat else "stock", "ckpt": "ck" if i == model_seat else None}
               for i, d in enumerate(decks)]
    return {"k": "game", "sv": C.STORE_SCHEMA, "iv": C.INTERFACE_VERSION, "g": g, "seed": seed, "fmt": "Commander", "pool": pool,
            "fork_commit": fork, "players": players}


def end(cause: str = "win", seat: int = -1, reason: str | None = None, faults: list[dict] | None = None) -> dict:
    out = {"k": "end", "cause": cause, "faults": faults or []}
    if cause == "win":
        out["winner"] = seat
    if reason:
        out["reason"] = reason
    return out


def write_worker(run: Path, worker: str, games: Iterable[tuple[int, list[dict]]]) -> Path:
    """One worker's v2 frames in a run directory: a compressed block for each numbered game, and its index row."""
    d = run / "workers" / worker
    d.mkdir(parents=True)
    blocks, idx, off = [], [], 0
    for g, recs in games:
        raw = "".join(json.dumps(r) + "\n" for r in recs).encode()
        blocks.append(zstandard.ZstdCompressor().compress(raw))
        idx.append({"g": g, "off": off, "clen": len(blocks[-1]), "rlen": len(raw)})
        off += len(blocks[-1])
    (d / "v2.zst").write_bytes(b"".join(blocks))
    (d / "v2.idx.jsonl").write_text("".join(json.dumps(r) + "\n" for r in idx))
    return run


def write_frames(run: Path, games: list[list[dict]], worker: str = "inv-0000") -> Path:
    """A run of one worker, whose games have the numbers their game records give."""
    return write_worker(run, worker, ((recs[0]["g"], recs) for recs in games))


def write_rows(run: Path, rows: list[dict], bridged: str = "0", fork: str = FORK + "7435ea98503fc2ba0a36357ea65c66",
               pool: str = "cf2ca6ba") -> Path:
    """An old-bridge run: its manifest and its `games.jsonl`."""
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"bridge_seats": bridged, "fork_commit": fork, "pool_version": pool,
                                             "format": "Commander"}))
    (run / "games.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return run


def row(i: int, seed: int, decks: tuple[str, str], won_by: int | None, **over) -> dict:
    """A result row as the harness writes it; `won_by` is the winning seat."""
    name = f"{'Anvil' if won_by == 0 else 'Heur'}({won_by + 1})-{decks[won_by]}" if won_by is not None else None
    return {"i": i, "seed": seed, "status": "won", "winner": name, "draw_clock": False, "cap": None,
            "decks": [f"{d}.dck" for d in decks], **over}
