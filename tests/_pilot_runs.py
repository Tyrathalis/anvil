"""Run directories shaped as the harness writes them, for the lookahead pilot's read tests: a run.json with the
keys the pairing checks, a merged games.jsonl whose seeds are the seed base's, and optional worker directories."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anvil.bridge.harness.seeds import game_seed  # noqa: E402

DECKS = [("a.dck", "b.dck"), ("c.dck", "a.dck"), ("b.dck", "c.dck")]
# the schedule a run copies beside its manifest (pairs.txt), and its hash
PAIRS_TXT = "".join(f"{x}\t{y}\n" for x, y in DECKS)
PAIRS_SHA = hashlib.sha256(PAIRS_TXT.encode()).hexdigest()
# a game's result: a win or a loss of the bridged seat, a cap, a crash, a GPU-yield void
RESULTS = {
    "W": {"status": "won", "winner": "Anvil(1)"},
    "L": {"status": "won", "winner": "Heuristic(2)"},
    "K": {"status": "draw", "winner": None, "cap": "windows"},
    "C": {"status": "crash_or_hang:StackOverflowError", "winner": None},
    "Y": {"status": "yield_clock", "winner": None},
}


def game(base: int, i: int, result: str, decks=None) -> dict:
    return {"i": i, "seed": game_seed(base, i), **RESULTS[result],
            "decks": list(decks or DECKS[i % len(DECKS)]), "ms": 1000, "turns": 10}


def pilot_run(root: Path, name: str, base: int, seat, results: str, skips: tuple[int, ...] = (), **manifest) -> Path:
    """A run under root: game i's result is results[i] ('-' for a skipped game, which must be in `skips`)."""
    d = root / name
    d.mkdir(parents=True)
    rows = [game(base, i, r) for i, r in enumerate(results) if r != "-"]
    (d / "games.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    m = {"seed_base": base, "bridge_seats": None if seat is None else str(seat), "pairs_sha256": PAIRS_SHA,
         "n_pairs": 3, "games_per_pair": 1, "games": len(results), "start_index": 0, "format": "Commander",
         "reask": True, "pool_version": "cf2ca6ba", "jar_sha256": "j" * 64, "fork_commit": "a56adb3c27",
         "purpose": name.rsplit("-", 2)[0], "created": "2026-12-14T06:00:00", **manifest}
    (d / "run.json").write_text(json.dumps(m))
    (d / "pairs.txt").write_text(PAIRS_TXT)
    if skips:
        (d / "skips.json").write_text(json.dumps({"indices": list(skips)}))
    return d


def worker(run: Path, inv: str, base: int, finished: dict[int, str], started: tuple[int, ...] = (),
           labels: list[dict] | None = None, census: list[str] | None = None, cmd: str = "", tally: bool = True) -> Path:
    """A worker invocation: the games it finished (index: result), the games it started and left (a frame in the
    observation index, a census start), its labels and extra census lines, as the fork writes them: compact JSON,
    a 100-byte frame a game in obs.zst, a census start and (for a finished game) end per game, and at a clean exit
    the leak tally over its search rows."""
    w = run / "workers" / inv
    w.mkdir(parents=True)
    (w / "games.jsonl").write_text("".join(json.dumps(game(base, i, r)) + "\n" for i, r in finished.items()))
    idx = [*finished, *started]
    (w / "obs.zst").write_bytes(b"\0" * (100 * len(idx)))
    (w / "obs.idx.jsonl").write_text("".join(
        json.dumps({"g": i, "off": 100 * k, "clen": 100, "rlen": 1000, "seed": game_seed(base, i), "recs": 1},
                   separators=(",", ":")) + "\n" for k, i in enumerate(idx)))
    lines = [f'{{"ev":"start","g":{i},"seed":{game_seed(base, i)}}}' for i in idx] + list(census or [])
    lines += [f'{{"ev":"end","g":{i},"winner":"x","turns":10,"ms":1000}}' for i in finished]
    (w / "census.jsonl").write_text("".join(line + "\n" for line in lines))
    rows = labels or []
    (w / "labels.jsonl").write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows))
    (w / "cmd.txt").write_text(cmd + "\n")
    n = sum(1 for r in rows if r.get("ev") == "search")
    (w / "out.log").write_text(f"search_leaks             0 of {n} searched windows\n" if tally else "")
    return w
