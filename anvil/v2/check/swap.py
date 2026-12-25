"""The swap test: a frame with everything a seat may not know redrawn must give that seat the same input."""

from __future__ import annotations

import collections
import copy
import itertools
import json
import random
from typing import Any

from anvil.v2 import contract as C
from anvil.v2 import encode
from anvil.v2.check.given import encoded_input, seat_input, twins_folded

SEES = C.sees       # the remake's own reading of who sees a card, held apart from the reader under test


def hides_from(records: list[dict[str, Any]], seat: int, other: int) -> bool:
    """Whether the frame shows `other` anything `seat` may not see: a record or a card whose `see` holds the
    one and not the other."""
    def walk(v: Any) -> bool:
        if isinstance(v, list):
            return any(walk(x) for x in v)
        if not isinstance(v, dict):
            return False
        if isinstance(v.get("see"), list) and seat not in v["see"] and other in v["see"]:
            return True
        return any(walk(x) for x in v.values())
    return any(walk(r) for r in records)


VARIES = (None, "values", "lengths", "aliases")


def remake(records: list[dict[str, Any]], seat: int, vary: str | None = None,
           cut: bool = True) -> list[dict[str, Any]]:
    """The same game with everything `seat` may not see changed: every engine
    id moved (and so the order the ids give), every id of an engine call and
    of an action moved, every ask's options turned round with the answer's
    picks moved to match, every label and printed text changed, and the name
    of every card renamed wherever the seat is not shown it. What is left to
    pay and the commander damage are put in another order. Another seat's
    refused calls leave no mark, and another seat's undone action leaves only
    what it showed. If the seat's input depends on any of these, the two
    frames give it different inputs.

    A second pass breaks equality (the review of interface version 3): every
    occurrence of a thing the seat may not know takes a fresh id, name and
    ability key of its own, a hidden library card a random place and a random
    list of the other seats who know it, and the other seats' unplaced lists
    fresh names, so that a reader cannot pass by reading which hidden things
    are the same thing. An event's lists of cards are turned round, an event
    of a kind that is not a move loses the cards the seat may not see, and the
    lobby names and deck names of the game record are changed.

    Interface version 6, point 12 (`O-192`): every count of the times a seat
    lost sight of a card (`sg`) is redrawn but the seat's own of a card it is
    shown, which keys its aliases; another seat's asks and answers are cut to
    what the true reader takes of them (the seat, the action, the call); its
    `drop` marks and its unplaced lists go; every library card the seat does
    not know goes, so that their count is redrawn; and every ask's number `s`
    is moved by gaps of a random size, so that it no longer counts another
    seat's asks. `vary` changes one more thing of what the seat may not see:
    the values inside hidden references and hidden cards' choices (`values`),
    the lengths of their lists (`lengths`), or every hidden reference made the
    same thing (`aliases`). `cut=False` keeps another seat's records whole, for
    the check that the swap changed something the other seat sees."""

    def move(e: int) -> int:
        return 1_000_000 - e

    def name(s: str) -> str:
        return "~" + s[::-1]

    def walk(v: Any, hidden: bool, card: bool = False) -> Any:
        if isinstance(v, list):
            return [walk(x, hidden) for x in v]
        if not isinstance(v, dict):
            return v
        here = hidden or ("see" in v and seat not in v["see"])
        out = {}
        for k, x in v.items():
            if k in ("e", "host") and isinstance(x, int):
                out[k] = move(x)
            elif k == "att" and card and isinstance(x, int):    # a card's attachment; an ask's `att` is a count
                out[k] = move(x)
            elif k == "blk" and isinstance(x, list):
                out[k] = [move(i) for i in x]
            elif k == "lbl":
                out[k] = "label " + str(len(str(x)))
            elif k == "sg" and isinstance(x, list):
                # another seat's count of the times it lost sight of a card is not this seat's (point 12)
                out[k] = [y if i == seat else rnd.randrange(5) for i, y in enumerate(x)]
            elif k == "n" and isinstance(x, str) and here:
                out[k] = name(x)
            else:
                out[k] = walk(x, here)
        return out

    kinds = {k: v for part in ("bus", "added") for k, v in C.events()[part].items()}
    text = {k: set(v.get("text", ())) for k, v in kinds.items()}
    rnd = random.Random(7)
    fresh_id = itertools.count(5_000_000)
    seats = len(records[0]["players"])
    others = [x for x in range(seats) if x != seat]

    def unseen(v: Any) -> bool:
        return isinstance(v, dict) and "see" in v and seat not in v["see"]

    shared = next(fresh_id)     # the one id every hidden reference takes under `aliases`

    def varied(v: Any) -> Any:
        """What the seat may not see of a value, changed by `vary`: its scalars, or its lists' and records' lengths."""
        if isinstance(v, list):
            v = [varied(x) for x in v]
            if vary == "lengths":
                v = v + v[-1:] if v else [0]
            return v
        if isinstance(v, dict):
            out_d = {k: (x if k in ("see", "sg", "e", "n", "ak") else varied(x)) for k, x in v.items()}
            if vary == "lengths":
                out_d["~more"] = 0              # a record's count of fields is a length too
            return out_d
        if vary == "values":
            if isinstance(v, bool):
                return not v
            if isinstance(v, (int, float)):
                return v + 7
            if isinstance(v, str):
                return "~" + v
        return v

    def fresh(v: Any) -> Any:
        """Every reference the seat may not see, as a thing of its own."""
        if isinstance(v, list):
            return [fresh(x) for x in v]
        if not isinstance(v, dict):
            return v
        if unseen(v):
            out_v = varied(dict(v)) if vary in ("values", "lengths") else dict(v)
            if isinstance(out_v.get("e"), int):
                out_v["e"] = shared if vary == "aliases" else next(fresh_id)
            if "n" in out_v:
                out_v["n"] = f"#hidden-{next(fresh_id)}"
            if "ak" in out_v:
                out_v["ak"] = f"{rnd.getrandbits(64):016x}"
            if "sg" in out_v:
                # the seat's own count too: the reference takes a fresh id, so no alias rests on it (point 12)
                out_v["sg"] = [rnd.randrange(5) for _ in out_v["sg"]]
            return out_v
        return {k: fresh(x) for k, x in v.items()}

    def turn_lists(v: Any) -> Any:
        """An event's lists of cards put in another order: their order is the
        engine's. Cards that look alike keep their order among themselves. The
        reader tells those apart by a draw that goes with the place in the list,
        which says nothing of the order to a seat that does not know the draw,
        but is not the same input when two alike cards change places."""
        if isinstance(v, dict):
            # a node's targets stand in the order they were chosen, which is public (interface version 7)
            return {k: x if k == "nodes" else turn_lists(x) for k, x in v.items()}
        if isinstance(v, list):
            v = [turn_lists(x) for x in v]
            if v and all(isinstance(x, dict) and isinstance(x.get("e"), int) for x in v):
                v.sort(key=lambda x: json.dumps({k: y for k, y in x.items() if k not in ("e", "see", "sg")
                                                 and not isinstance(y, (dict, list))}, sort_keys=True), reverse=True)
        return v

    def shown_only(f: dict[str, Any]) -> dict[str, Any] | None:
        """An event of a kind that is not a move, without the cards the seat
        may not see; None when it has nothing left to tell the seat. Written
        apart from the reader's own rule, which it tests."""
        state = {"dropped": 0, "lone": False, "cards": 0}

        def strip(v: Any) -> Any:
            if isinstance(v, list):
                state["dropped"] += sum(unseen(x) for x in v)
                return [strip(x) for x in v if not unseen(x)]
            if isinstance(v, dict):
                state["lone"] = state["lone"] or any(unseen(x) for x in v.values())
                state["cards"] += isinstance(v.get("e"), int)
                return {k: strip(x) for k, x in v.items()}
            return v

        out_f = strip(f)
        return None if state["lone"] or (state["dropped"] and not state["cards"]) else out_f

    def renumber(r: dict[str, Any]) -> None:
        """An engine call's id and an action's id are the frame's own: a seat is given neither."""
        for k, mul, add in (("call", 7, 13), ("par", 7, 13), ("act", 5, 3)):
            if isinstance(r.get(k), int):
                r[k] = r[k] * mul + add

    # Another seat's undone action is, to this seat, only what it showed while it ran.
    undone = {r["act"] for r in records if r["k"] == "mark" and r["m"] == "undo" and r["p"] != seat}
    turned: dict[int, int] = {}
    asked_by = {r["s"]: r["p"] for r in records if r["k"] == "dec"}
    out = []
    for r in records:
        if cut and r["k"] == "dec" and r["p"] != seat:
            # another seat's ask is, to this seat, the seat, the action and the call (point 12)
            r = {k: r[k] for k in ("k", "s", "t", "p", "act", "call") if k in r}
            renumber(r)                             # as the action's events are, or the reader takes them for no seat's
            out.append(r)
            continue
        if cut and r["k"] == "ret" and asked_by.get(r["s"], seat) != seat:
            out.append({"k": "ret", "s": r["s"], "by": "stock"})
            continue
        r = copy.deepcopy(r)
        if r["k"] == "mark" and r["m"] in ("redo", "drop", *C.REPLAYS) and r["p"] != seat:
            continue                                # a seat is told nothing of another seat's refused call
        if r["k"] == "ev" and r.get("act") in undone and r["kind"] not in C.SHOWN_KINDS:
            continue
        if r["k"] in ("dec", "ev", "mark"):
            renumber(r)
        if r["k"] == "dec" and "need" in r:
            r["need"] = r["need"][::-1]             # the engine's order of a cost's parts
        if r["k"] == "game":
            r["players"] = [{**pl, **{k: f"{k}-{i}-changed" for k in ("name", "deck") if k in pl}}
                            for i, pl in enumerate(r["players"])]
            out.append(r)
            continue
        if r["k"] == "dec" and r.get("obs"):
            obs = r["obs"]
            ents = []
            for ent in obs["ents"]:
                if ent["z"] == "library" and not SEES(ent, seat):
                    continue                        # their count is another seat's knowledge (points 11, 12)
                e = walk(ent, False, card=True)
                if "link" in e:
                    e["link"] = fresh(e["link"])[::-1]      # the engine's order of the linked cards
                if "goad" in e:
                    e["goad"] = e["goad"][::-1]
                if not SEES(ent, seat):
                    e["n"] = f"#hidden-{next(fresh_id)}"
                    # a room, a level and an open door say which card it is (interface version 7, point 9)
                    if "room" in ent:
                        e["room"] = f"#hidden-{next(fresh_id)}"
                    if "lvl" in ent:
                        e["lvl"] = 1 + rnd.randrange(5)
                    if "used" in ent:
                        e["used"] = [f"{rnd.randrange(1 << 64):016x}"]
                    if "cp" in ent:
                        del e["cp"]                 # a copy is said with the name
                    if "st" in ent:
                        e["st"] = [x if not x.startswith(C.DOOR) else f"{C.DOOR}#{next(fresh_id)}" for x in ent["st"]]
                    if "cho" in ent:
                        e["cho"] = walk(ent["cho"], True)
                        if vary in ("values", "lengths"):
                            e["cho"] = varied(e["cho"])
                    if ent["z"] in C.HIDDEN_ZONES:
                        e["e"] = shared if vary == "aliases" else next(fresh_id)
                        if "sg" in e:
                            e["sg"] = [rnd.randrange(5) for _ in e["sg"]]   # the card takes a fresh id
                        if "top" in e and seat not in ent.get("ordv", ent.get("vis", [])):
                            e["top"] = rnd.randrange(200)
                        for k in ("vis", "ordv"):
                            if k in e:
                                e[k] = sorted(rnd.sample(others, rnd.randrange(len(others) + 1)))
                ents.append(e)
            # another order; cards of one name keep theirs among themselves (see turn_lists)
            kept = [ent for ent in obs["ents"] if ent["z"] != "library" or SEES(ent, seat)]
            order = sorted(range(len(ents)), reverse=True,
                           key=lambda i: kept[i]["n"] if SEES(kept[i], seat) else "")
            obs["ents"] = [ents[i] for i in order]
            obs["players"] = fresh(walk(obs["players"], False))
            for pl in obs["players"]:
                if "cdmg" in pl:
                    pl["cdmg"] = pl["cdmg"][::-1]   # the engine's order of the commanders
                if "manar" in pl:
                    pl["manar"] = pl["manar"][::-1]
            obs["stack"] = fresh([walk(st, False) for st in obs.get("stack", [])])
            if "rest" in obs:
                # another seat's unplaced lists are not the seat's: cut, they cannot be read by their lengths
                obs["rest"] = [x for x in obs["rest"] if x["s"] == seat] if cut else [
                    x if x["s"] == seat else {**x, "n": sorted(f"#hidden-{next(fresh_id)}" for _ in x["n"])}
                    for x in obs["rest"]]
            rest = {k: v for k, v in r.items() if k != "obs"}
            r = {**fresh(walk(rest, r["p"] != seat)), "obs": obs}
            if "abil" in r:
                r["abil"] = [{**a, "host": "host", "txt": "text"} for a in r["abil"]]
        elif r["k"] == "dec":
            r = walk(r, r["p"] != seat)
        elif r["k"] == "ret" and "picks" in r.get("ans", ()) and r["s"] in turned:
            r["ans"] = {"picks": [turned[r["s"]] - 1 - p for p in r["ans"]["picks"]]}
        if r["k"] == "dec" and r["form"] not in ("number", "yes_no"):
            # the engine's order of the options is not the seat's to see
            turned[r["s"]] = len(r["opts"])
            r["opts"] = r["opts"][::-1]
            if "out" in r:
                # the excluded answers name the options by place, so they turn with them (version 6, point 1)
                r["out"] = [sorted(len(r["opts"]) - 1 - i for i in o) for o in r["out"]]
            budget = (r.get("cond") or {}).get("budget")
            if budget:
                budget["w"] = budget["w"][::-1]
        if r["k"] == "ev":
            hidden = "see" in r and seat not in r["see"]
            f = walk(r["f"], hidden)
            for k in text.get(r["kind"], ()):       # printed text is for people: any change must go unseen
                if k in f:
                    f[k] = name(str(f[k]))
            if not hidden and not kinds.get(r["kind"], {}).get("hid"):
                f = shown_only(f)                   # which hidden cards an event names is not the seat's
                if f is None:
                    continue
            r = {**r, "f": turn_lists(fresh(f))}
        out.append(r)
    # every ask's number moved by gaps of a random size: it counts every seat's asks (point 12)
    if cut:
        nums = sorted({r[k] for r in out for k in ("s", "from", "fail") if isinstance(r.get(k), int)})
        to, at = {}, -10
        for v in nums:
            at += rnd.randint(1, 4)
            to[v] = at
        for r in out:
            for k in ("s", "from", "fail"):
                if isinstance(r.get(k), int):
                    r[k] = to[r[k]]
    return out


def swap_seat(records: list[dict[str, Any]], s: int, made: dict[str, Any], tables: encode.Tables | None = None,
              counts: collections.Counter[str] | None = None) -> tuple[list[tuple[str, str]], list[dict[str, Any]]]:
    """The swap for one seat (interface version 6, point 12): the frame is remade with everything the seat may
    not see redrawn, and again with the hidden values, lengths and aliases varied, and on each remake the
    seat's input and what the encoder makes of it must be what they are on the frame. Returns the problems, a
    key and a detail each, and the base remake. `made` is the seat's input on the frame."""
    problems: list[tuple[str, str]] = []
    remade = remake(records, s)
    theirs, folded = twins_folded(seat_input(remade, s)), twins_folded(made)
    if theirs != folded:
        what = "?"
        for part in ("header", "answers", "history", "asks"):
            if theirs[part] != folded[part]:
                what = part
                if isinstance(theirs[part], list):
                    i = next((i for i, (x, y) in enumerate(zip(theirs[part], folded[part])) if x != y),
                             min(len(theirs[part]), len(folded[part])))
                    x = json.dumps(folded[part][i], sort_keys=True) if i < len(folded[part]) else ""
                    y = json.dumps(theirs[part][i], sort_keys=True) if i < len(theirs[part]) else ""
                    j = next((j for j, (p, q) in enumerate(zip(x, y)) if p != q), 0)
                    what = f"{part}[{i}] …{x[max(0, j - 150):j + 120]} ≠ …{y[max(0, j - 60):j + 120]}"
                break
        return [("swap: the seat's input moved with what it may not see", what)], remade
    encoded = encoded_input(records, s, tables, counts)
    if encoded_input(remade, s, tables) != encoded:
        return [("swap: the encoded input moved with what the seat may not see", "")], remade
    for vary in VARIES[1:]:
        varied = remake(records, s, vary)
        if twins_folded(seat_input(varied, s)) != folded:
            problems.append((f"swap: the seat's input moved with the hidden {vary}", ""))
        elif encoded_input(varied, s, tables) != encoded:
            problems.append((f"swap: the encoded input moved with the hidden {vary}", ""))
    return problems, remade
