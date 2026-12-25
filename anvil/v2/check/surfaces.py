"""Line 20 of the bar: a recorded ask is a served ask."""

from __future__ import annotations

import collections
from typing import Any, Iterator

from anvil.v2 import contract as C
from anvil.v2.check.found import Counts, Records

SURFACE_MIN = 200       # asks of a surface on a side before what it never shows is said to be missing
SURFACE_SHOWN = 20      # asks on the other side that show it
# The seat-games that would show a surface at the other side's rate, before a side that never does is said to miss it.
# A surface's asks stand together in a few games, and the two sides play unlike each other: over 240 games of 12-22 the
# heuristic's seats met chooseSingleEntityForEffect in 83 of 240 and the served network's in 20 of 240.
SURFACE_GAMES = 12
ASK_SHAPE = ("need", "par", "about", "subj", "host", "ak", "face", "abil", "cond", "rep", "trunc")


def _size(n: Any) -> str:
    return "none" if n is None else str(n) if n < 3 else "3 or more"


def ask_features(dec: dict[str, Any]) -> Iterator[str]:
    """What a surface's asks are compared by. An option closed whole after refused answers (`trunc`, `closed_whole`)
    is a trace of a refusal, as `out` is, and a recorded action is never refused: it is not compared."""
    yield f"form {dec['form']}"
    if dec["form"] != "number":
        opts = dec.get("opts", [])
        yield f"min {_size(dec.get('min'))}"
        yield "max " + ("every option" if dec.get("max") == len(opts) and len(opts) > 1 else _size(dec.get("max")))
        zone = {c["e"]: c["z"] for c in (dec.get("obs") or {}).get("ents", [])}
        for o in opts:
            i = o["id"]
            yield f"option {C.identity_kind(i)}" + (f" {i['lit']}" if "lit" in i else "") + (
                f" {i.get('sp', '')}" if "sy" in i else "")
            if i.get("ns") != "stack" and i.get("e") in zone:
                yield f"option's zone {zone[i['e']]}"
            for k in o.get("occ") or {}:
                yield f"option's occ.{k}"
    for k in ASK_SHAPE:
        if dec.get(k) and not (k == "trunc" and dec[k].get("why") == "closed_whole"):
            yield f"field {k}" + (f" ({', '.join(sorted(dec[k]))})" if k == "cond" else "")


def surface_counts(records: Records) -> Counts:
    """(side, surface) -> asks, the same with "in", "seat-games" -> the seat-games that have one, and
    (side, surface, feature) -> asks that show it. An ask counts where the seat
    chose, its play stood and, on a recorded seat, its replay did not fail. (side, surface, "in", "faulted") -> the
    asks that were put to the seat and answered by a fault."""
    t: Counts = collections.Counter()
    side = ["recorded" if p.get("ans") == "stock" else "served" for p in records[0]["players"]]
    out: set[int] = set()
    decs = [r for r in records if r["k"] == "dec"]
    for r in records:
        if r["k"] != "mark":
            continue
        if r["m"] in ("undo", "rollback"):
            out |= {d["s"] for d in decs if d.get("act") == r["act"] and d["p"] == r["p"]}
        elif r["m"] == "redo":
            out |= {d["s"] for d in decs if d.get("call") == r["call"] and d["s"] <= r["s"]}
        elif r["m"] in ("drop", C.REPLAY_FAILED):
            out |= {d["s"] for d in decs if d["p"] == r["p"] and r["from"] <= d["s"] <= r["s"]}
    by = {r["s"]: r["by"] for r in records if r["k"] == "ret"}
    met: set[Any] = set()
    for d in decs:
        if d.get("forced") or d.get("skip") or d["s"] in out or by.get(d["s"]) not in ("stock", "model", "fault"):
            continue
        at = (side[d["p"]], d["cb"].split("(")[0] + (":" + d["step"] if d.get("step") else ""))
        if by[d["s"]] == "fault":
            t[(*at, "in", "faulted")] += 1
            continue
        t[at] += 1
        if (d["p"], at) not in met:
            met.add((d["p"], at))
            t[(*at, "in", "seat-games")] += 1
        for f in set(ask_features(d)):
            t[(*at, f)] += 1
    return t


def surfaces_apart(t: Counts, games: dict[str, int], least: int = SURFACE_MIN, shown: int = SURFACE_SHOWN,
                   open_: list[str] | None = None) -> list[str]:
    """What one side shows and the other never does, where the other had `least` asks of the surface to show it. A
    surface one side never asks is a line where that side has the seat-games to show it (`SURFACE_GAMES`), and
    goes into `open_` where it has not. A surface the other side was asked and answered by faults alone (the network
    had no fit for its task) goes into `open_` too: the ask is there, and its shape is not compared."""
    bad = []
    pair = ("recorded", "served")
    for at in sorted({k[1] for k in t}):
        n = {s: t[(s, at)] for s in pair}
        for a, b in (pair, pair[::-1]):
            if n[a] >= shown and not n[b]:
                of = t[(a, at, "in", "seat-games")]
                expect = of * games.get(b, 0) / max(1, games.get(a, 0))
                line = f"{at}: {n[a]} {a} asks in {of} of {games.get(a, 0)} seat-games and no {b} one in {games.get(b, 0)}"
                faulted = t[(b, at, "in", "faulted")]
                if expect >= SURFACE_GAMES and not faulted:
                    bad.append(line)
                elif open_ is not None:
                    open_.append(line + (f", but {faulted} answered by a fault" if faulted else ""))
            elif n[b] >= least:
                for f in sorted({k[2] for k in t if len(k) == 3 and k[:2] == (a, at)}):
                    x = t[(a, at, f)]
                    if x >= shown and not t[(b, at, f)] and x / n[a] * n[b] >= shown:
                        bad.append(f"{at}: '{f}' in {x} of {n[a]} {a} asks and in none of {n[b]} {b} ones")
    return bad
