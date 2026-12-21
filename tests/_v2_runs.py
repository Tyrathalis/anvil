"""Runs on disk for the tests of v2's reads: v2 frames as a worker writes them, and an old-bridge run's rows."""

from __future__ import annotations

import json
from pathlib import Path

from anvil.v2 import contract as C

FORK = "04b0f0696d"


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


def write_frames(run: Path, games: list[list[dict]], worker: str = "inv-0000") -> Path:
    """A run directory of v2 frames: one compressed block a game and its index row."""
    import zstandard

    d = run / "workers" / worker
    d.mkdir(parents=True)
    off, idx = 0, []
    with open(d / "v2.zst", "wb") as f:
        for recs in games:
            raw = ("\n".join(json.dumps(r) for r in recs) + "\n").encode()
            comp = zstandard.ZstdCompressor().compress(raw)
            f.write(comp)
            idx.append({"g": recs[0]["g"], "off": off, "clen": len(comp), "rlen": len(raw)})
            off += len(comp)
    (d / "v2.idx.jsonl").write_text("".join(json.dumps(r) + "\n" for r in idx))
    return run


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
