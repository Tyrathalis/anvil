"""Remake a run's version-4 frames as version-5 frames, for tests and the frame check (registry `O-096`).

    uv run python scripts/v2_upgrade_v4.py data/runs/<run> <out dir> [--games N]

It writes `<out dir>/workers/<worker>/v2.zst` and its index, one frame a game,
holding one game in memory at a time, and prints what it did by count. The
frames it writes are for `scripts/v2_frame_check.py` and for tests. They are
no training data: a version-4 frame does not hold what version 5 asks, and
this fills the new fields by inference.

What it does to a frame, and what it cannot do:

- **`call`, `ci`.** By the reader's adjacency rule of version 4: an ask joins
  the seat's previous ask in one call when both are of one callback, one
  action (or none), one turn and phase, and no event or mark stands between
  them. An ask that repeats a step and a subject its call already holds
  opens a new call: the engine asked again. This joins two invocations that
  follow each other with nothing between and no repeated step, which version
  4 cannot tell from one.
- **`redo`, `catt`.** Where the call that was asked again is one the engine
  judges whole (`cond.whole`), a `redo` is put before the new call, and the
  new call carries the count. The reason is `refused`, or `fault:<reason>`
  when the new call's answers are faults. An ask of such a call that has no
  answer gets a fault's answer that holds none.
- **`eng`, `si`** are dropped.
- **`cdmg`.** Version 4 names a commander by its card. The card's name is
  read from the frame's observations and events, its owner from the seat
  whose `cmd` list holds that name (or from the card's owner in an
  observation when two seats have the name), and its place is the name's
  place in that list. A card whose name the frame nowhere gives, or whose
  name no `cmd` list holds, stops the upgrade.
- **`asks`** takes the defaults: no plain taps, no cost order.
- **`at`** on an option of the stack's namespace is the place, from the
  bottom, of the one stack entry of that host. Two entries of one host stop
  the upgrade: version 4 does not say which was meant.
- **`par`, `need`, `ph`, `f.n`, `rollback`** are not made: version 4 holds
  nothing to make them of.
"""

from __future__ import annotations

import argparse
import collections
import io
import json
import sys
from pathlib import Path
from typing import Any, Iterator

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import contract as C  # noqa: E402

FROM = 4
ASKS = {"plain_taps": False, "cost_order": False}


class CannotUpgrade(ValueError):
    """A frame version 4 does not say enough of to write it at version 5."""


def frames(run: Path) -> Iterator[tuple[str, int, list[dict[str, Any]]]]:
    """Every game of a run: the worker, the game index and its records."""
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        with open(idx_path.with_name("v2.zst"), "rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                yield idx_path.parent.name, row["g"], [json.loads(ln) for ln in io.BytesIO(raw) if ln.strip()]


def _cards(records: list[dict[str, Any]]) -> tuple[dict[int, str], dict[int, int]]:
    """Every card's name and owner, as the frame's observations and events give them."""
    names: dict[int, str] = {}
    owners: dict[int, int] = {}

    def walk(v: Any) -> None:
        if isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            if isinstance(v.get("e"), int) and isinstance(v.get("n"), str):
                names.setdefault(v["e"], v["n"])
            for x in v.values():
                walk(x)

    for r in records:
        if r["k"] == "dec" and r.get("obs"):
            for c in r["obs"]["ents"]:
                if "n" in c:
                    names.setdefault(c["e"], c["n"])
                if "o" in c or c["z"] in ("command", "hand", "library"):
                    owners.setdefault(c["e"], c.get("o", c["c"]))
        elif r["k"] == "ev":
            walk(r["f"])
    return names, owners


def upgrade(records: list[dict[str, Any]], notes: collections.Counter | None = None) -> list[dict[str, Any]]:
    """A version-4 frame's records as a version-5 frame's. The records are not changed in place."""
    notes = collections.Counter() if notes is None else notes
    game = records[0]
    if game.get("k") != "game" or game.get("sv") != FROM:
        raise CannotUpgrade(f"not a version-{FROM} frame (sv {game.get('sv')})")
    names, owners = _cards(records)
    cmd = [p.get("cmd", []) for p in game["players"]]
    end = records[-1] if records[-1].get("k") == "end" else {}
    answered = {r["s"] for r in records if r["k"] == "ret"}
    last_dec = max((r["s"] for r in records if r["k"] == "dec"), default=-1)

    def commander(e: int, s: int) -> dict[str, int]:
        name = names.get(e)
        if name is None:
            raise CannotUpgrade(f"ask {s}: commander damage from card {e}, whose name the frame nowhere gives")
        seats = [i for i, held in enumerate(cmd) if name in held]
        if len(seats) > 1 and owners.get(e) in seats:
            seats = [owners[e]]
        if len(seats) != 1:
            raise CannotUpgrade(f"ask {s}: commander damage from {name!r}, which is in the cmd list of seats {seats}")
        return {"o": seats[0], "k": cmd[seats[0]].index(name)}

    out: list[dict[str, Any]] = [{**game, "sv": C.STORE_SCHEMA, "iv": C.INTERFACE_VERSION, "asks": dict(ASKS)}]
    calls = refused = 0
    open_call: dict[int, dict[str, Any]] = {}       # seat -> its last call
    for i, r in enumerate(records[1:], start=1):
        k = r["k"]
        if k in ("ev", "mark"):
            for call in open_call.values():
                call["broken"] = True               # an event or a mark stands after its last ask
            out.append(r)
            continue
        if k != "dec":
            out.append(r)
            continue
        d = {key: v for key, v in r.items()}
        if "opts" in d:
            d["opts"] = [{key: v for key, v in o.items() if key != "eng"} for o in d["opts"]]
            notes["eng dropped"] += sum("eng" in o for o in r["opts"])
        obs = d.get("obs")
        if obs:
            obs = d["obs"] = dict(obs)
            notes["si dropped"] += sum("si" in st for st in obs.get("stack", ()))
            obs["stack"] = [{key: v for key, v in st.items() if key != "si"} for st in obs.get("stack", ())]
            players = []
            for pl in obs["players"]:
                if "cdmg" in pl:
                    pl = {**pl, "cdmg": [{**commander(x["e"], r["s"]), "n": x["n"]} for x in pl["cdmg"]]}
                    notes["cdmg entries renamed"] += len(pl["cdmg"])
                players.append(pl)
            obs["players"] = players
            hosts = [st.get("e") for st in obs["stack"]]
            for o in d.get("opts", ()):
                if o["id"].get("ns") == "stack":
                    at = [n for n, h in enumerate(reversed(hosts)) if h == o["id"]["e"]]
                    if len(at) != 1:
                        raise CannotUpgrade(f"ask {r['s']}: a stack option of host {o['id']['e']}, which "
                                            f"{len(at)} entries of the stack have")
                    o["id"] = {**o["id"], "at": at[0]}
                    notes["stack options placed"] += 1

        # the call: version 4's adjacency, and a new call where a step is asked again
        p = r["p"]
        key = (r["cb"], r.get("act"), r.get("t"), r.get("ph"))
        step = (r.get("step", ""), json.dumps(r.get("subj"), sort_keys=True))
        prev = open_call.get(p)
        joins = prev is not None and prev["key"] == key and not prev["broken"]
        again = joins and step in prev["steps"]
        if joins and not again:
            prev["steps"].add(step)
            prev["ci"] += 1
            d.update(call=prev["id"], ci=prev["ci"])
            if prev["catt"]:
                d["catt"] = prev["catt"]
            notes["asks joined to a call"] += 1
        else:
            catt = 0
            if again and prev["whole"]:
                # the engine refused the declaration whole and asked again
                rets = [x for x in records[i + 1:i + 3] if x["k"] == "ret" and x["s"] == r["s"]]
                why = f"fault:{rets[0]['why']}" if rets and rets[0]["by"] == "fault" else "refused"
                out.append({"k": "mark", "m": "redo", "s": prev["last"], "t": prev["t"], "call": prev["id"], "p": p,
                            "why": why})
                catt = prev["catt"] + 1
                refused += why == "refused"
                notes[f"redo made ({why.split(':')[0]}): {r['cb']}"] += 1
            elif again:
                notes["a step asked again in a call the engine does not judge whole: a new call"] += 1
            open_call[p] = prev = {"id": calls, "key": key, "steps": {step}, "ci": 0, "catt": catt, "broken": False,
                                   "whole": bool((r.get("cond") or {}).get("whole")), "t": r.get("t"), "last": r["s"]}
            calls += 1
            d.update(call=prev["id"], ci=0)
            if catt:
                d["catt"] = catt
        prev["last"] = r["s"]
        out.append(d)
        if r["s"] not in answered and not (r["s"] == last_dec and end.get("cause") in C.ENDS_ON_AN_ASK):
            # a step of a declaration that came to a fault: version 4 wrote it no answer
            later = next((x for x in records[i + 1:] if x["k"] == "ret" and x["by"] == "fault"), None)
            out.append({"k": "ret", "s": r["s"], "by": "fault", "why": later["why"] if later else "record"})
            notes["answer made for an ask with none"] += 1
    counted = sum(v for key, v in (end.get("n") or {}).items() if key.startswith("whole_refused:"))
    if refused != counted:
        notes["frames whose refused redos are not the end record's whole_refused count"] += 1
    return out


def write(run: Path, out_dir: Path, limit: int = 0) -> collections.Counter:
    notes: collections.Counter = collections.Counter()
    files: dict[str, tuple[Any, Any]] = {}
    n = 0
    for worker, g, records in frames(run):
        if limit and n >= limit:
            break
        n += 1
        try:
            made = upgrade(records, notes)
        except CannotUpgrade as e:
            notes[f"NOT UPGRADED: {str(e).split(': ', 1)[-1][:70]}"] += 1
            print(f"{worker} g{g}: {e}", file=sys.stderr)
            continue
        if worker not in files:
            where = out_dir / "workers" / worker
            where.mkdir(parents=True, exist_ok=True)
            files[worker] = (open(where / "v2.zst", "wb"), open(where / "v2.idx.jsonl", "w"))
        store, idx = files[worker]
        raw = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in made).encode()
        packed = zstandard.ZstdCompressor(level=3).compress(raw)
        idx.write(json.dumps({"off": store.tell(), "clen": len(packed), "rlen": len(raw), "g": g}) + "\n")
        store.write(packed)
        notes["games written"] += 1
    for store, idx in files.values():
        store.close()
        idx.close()
    return notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--games", type=int, default=0, help="stop after this many games")
    a = ap.parse_args()
    notes = write(a.run, a.out, a.games)
    for key, n in sorted(notes.items(), key=lambda t: (-t[1], t[0])):
        print(f"{n:9}  {key}")
    return 1 if any(key.startswith("NOT UPGRADED") for key in notes) else 0


if __name__ == "__main__":
    raise SystemExit(main())
