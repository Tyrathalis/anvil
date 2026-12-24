"""Check real frames against the v2 interface freeze (ADR-0144, point 1), at interface version 7.

The fork's frame writer (`-v2frame`, docs/design/v2-interface.md) writes one
zstd frame a game. This reads a run's frames one game at a time and runs the
contract's own reference functions on each: the schema on every record,
`check_frame` on the whole frame, `SeatView` for every seat, and the swap
test, which remakes the frame with everything a seat may not know changed,
and nothing hidden left equal to anything else hidden, and holds that seat's
input equal. It also holds the hidden-card tracker to four rules a frame can
show from outside (`knowledge`): a seat knows a hidden card only after it
was disclosed to that seat, keeps no card of a library across its shuffle,
keeps no card of another seat's hand across a departure it could not see,
and meets a card it lost sight of as a new card. An `undo` puts that
knowledge back to where the action opened, and a `rollback` does not: what a
rolled-back action showed stays shown. `disclosure` holds the reader to the
same rule from the seat's side: a card a seat is given in another seat's
hand or library was shown to it by something its input holds. `consistency`
holds a frame to the agreements the freeze's second review found
`check_frame` does not look at. `writer_rules` and `input_scan` hold what
the review of interface version 3 found: no engine id in a name or in a
seat's input, no lobby or deck name in a seat's input, and no `Zone` event
that names a card its move hides
(docs/ops/opus-v2-interface-v3-review-2026-12-16.md).

Interface version 6, point 12 (`O-192`), widens the swap. Each seat's frame
is remade four times, the base and three variants (`remake`), and the seat's
input must be the same in each; what `encode.py` makes of the store's reader,
pending answers included, must be the same on the base remake. `places` holds
each library place a seat is given to the moves the frame proves, and
`public_changes` is the positive control: a face-down card's power and
toughness and its ward, changed, must move the seat's encoded input.

`--self-test` runs over the run's first six games. It weakens the reader in
the ways listed in `self_test` and reports whether the swap, or for one of
them the disclosure rule, catches each; a check that passes a weakened reader
proves nothing. It then breaks the marks of a frame in the ways listed in
`broken_marks` and reports whether `check_frame`, the writer's rules or the
place rule refuses each. A line the first games do not settle is tried on
the run's later games, one at a time, and then on the contract's own
fixture, which holds shapes a run may not; a line the fixture alone settles
passes and is listed apart. A weakened reader that is not caught, one that
nothing gives anything to read wrongly, a broken frame that is not refused
and a self-test that did not run each fail the command.

    uv run python scripts/v2_frame_check.py data/runs/<run> [--games N] [--no-schema] [--self-test]

It prints counts by problem and the first examples, and exits 1 when a frame
fails or the self-test does. It holds one game in memory at a time.
"""

from __future__ import annotations

import argparse
import collections
import copy
import functools
import io
import itertools
import json
import multiprocessing
import random
import re
import sys
import zlib
from pathlib import Path
from typing import Any, Iterator

import jsonschema
import jsonschema.exceptions
import torch
import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import contract as C  # noqa: E402
from anvil.v2 import encode, store  # noqa: E402

SEES = C.sees       # the remake's own reading of who sees a card, held apart from the reader under test


def rows(run: Path) -> Iterator[tuple[Path, dict[str, Any]]]:
    """The index row of every game of a run, with its index file."""
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        for line in idx_path.read_text().splitlines():
            yield idx_path, json.loads(line)


def frame_at(idx_path: Path, row: dict[str, Any]) -> list[dict[str, Any]]:
    with open(idx_path.with_name("v2.zst"), "rb") as f:
        f.seek(row["off"])
        raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
    return [json.loads(ln) for ln in io.BytesIO(raw)]


def frames(run: Path) -> Iterator[tuple[str, int, list[dict[str, Any]]]]:
    """Every game of a run: the worker, the game index and its records."""
    for idx_path, row in rows(run):
        yield idx_path.parent.name, row["g"], frame_at(idx_path, row)


def seat_input(records: list[dict[str, Any]], seat: int) -> dict[str, Any]:
    """Everything `SeatView` gives one seat of a frame: each of its asks with
    the history before it, each of its answers, and the history at the end."""
    view = C.SeatView(records[0], seat)
    asks, answers, open_asks, shown, twins = [], [], {}, {}, []
    for r in records[1:]:
        if r["k"] == "dec":
            a = view.ask(r)
            open_asks[r["s"]] = r
            if a is not None:
                a.pop("s", None)
                asks.append({"ask": a, "history": len(view.history())})
                shown[r["s"]] = a.get("opts")
        elif r["k"] == "ret":
            a = view.answer(open_asks.pop(r["s"]), r)
            if a is not None:
                answers.append(a)
                twins.append(first_twin(shown.get(r["s"])))
            shown.pop(r["s"], None)
        else:
            view.feed(r)
    return {"header": view.header, "asks": asks, "answers": answers, "history": view.history(), "twins": twins}


# The tables of the live pool, which a trainer and a server read by default (scripts/v2_train.py).
CARDS = "data/embeddings/cf2ca6ba-qwen3"
ABILITIES = "data/embeddings/abil-cf2ca6ba-m14-qwen3"
# The tables the run's encoded input is read against: those a real read of the run uses (`main` loads them).
TABLES: encode.Tables | None = None


class _EveryRow(dict):  # type: ignore[type-arg]
    """A vocabulary that holds whatever it is asked for, a new row for each new name."""

    def get(self, key: Any, default: Any = None) -> Any:
        return self.setdefault(key, len(self))


def every_row_tables() -> encode.Tables:
    """Tables in which every card name and every ability key has a row, for the fixture and for tests, where
    no table is on disk. Every name then goes through the encoder's table branch, as a pool's names do in a
    real read, where empty tables send every name through the symbol branch (the reviews of 12-21, `O-192`)."""
    return encode.Tables(_EveryRow(), _EveryRow())


def encoded_input(records: list[dict[str, Any]], seat: int, tables: encode.Tables | None = None,
                  counts: collections.Counter[str] | None = None) -> list[Any]:
    """What `encode.py` makes of each of the seat's positions, pending answers and the history's window
    included (interface version 6, point 12): the network's input, read through the store's reader as a
    trainer and a server read it, against `tables` (the run's own by default). A position the encoder refuses
    is its refusal's words. `counts` takes the encoder's own counts and the positions read and refused, so a
    comparison that never met a row of the tables, or met only refusals, can be seen."""
    reader = store.SeatReader(records[0], seat)
    enc = encode.Encoder(tables or TABLES or encode.Tables({}, {}))
    out: list[Any] = []
    for r in records[1:]:
        if r["k"] == "end":
            break
        pos = reader.take(r)
        if pos is None or r["k"] != "dec" or "obs" not in pos.ask:
            continue
        if counts is not None:
            counts["read"] += 1
        try:
            e = enc.encode(pos)
        except (encode.Unread, encode.OverLimit) as err:
            out.append(f"{type(err).__name__}: {err}")
            if counts is not None:
                counts["refused"] += 1
            continue
        out.append((e.n_tok, e.n_loose, e.leaf_tok.tobytes(), e.leaf_kind.tobytes(), e.leaf_path.tobytes(),
                    e.leaf_num.tobytes(), e.leaf_row.tobytes(), e.opt_tok.tobytes(), e.ask_tok, e.form, e.lo, e.hi))
    if counts is not None:
        counts.update(enc.counts)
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


def first_twin(opts: list[Any] | None) -> list[int] | None:
    """For each option the seat is shown, the index of the first option that is the same to it; None when no
    two are the same. Two triggers of one ability whose causes the seat cannot see are such a pair."""
    if not opts:
        return None
    first: dict[str, int] = {}
    out = [first.setdefault(json.dumps(o, sort_keys=True), i) for i, o in enumerate(opts)]
    return out if any(j != i for i, j in enumerate(out)) else None


def twins_folded(made: dict[str, Any]) -> dict[str, Any]:
    """A seat's input with each pick of an option moved to the first option that is the same to the seat. Which
    of two such options an answer names is not something the seat's input holds, and turning the options round
    moves it, so the swap test compares the inputs folded."""
    answers = []
    for a, t in zip(made["answers"], made["twins"], strict=True):
        picks = (a.get("ans") or {}).get("picks")
        if t is not None and isinstance(picks, list) and all(isinstance(x, int) and 0 <= x < len(t) for x in picks):
            a = {**a, "ans": {**a["ans"], "picks": [t[x] for x in picks]}}
        answers.append(a)
    return {**{k: v for k, v in made.items() if k != "twins"}, "answers": answers}


def disclosure(records: list[dict[str, Any]], seat: int) -> list[str]:
    """The cards a seat is given by name in another seat's hand or library that nothing in its input showed it
    before: no event of its history and no earlier observation. The tracker is held to this rule on the frame
    (`knowledge`); this holds the reader to it on what the seat is given. A reader that drops what a rolled-back
    action showed fails it, and the swap cannot tell such a reader: it gives the seat less, and nothing hidden."""
    view = C.SeatView(records[0], seat)
    met: set[int] = set()
    read = 0
    bad = []

    def aliases(v: Any) -> Iterator[int]:
        if isinstance(v, list):
            for x in v:
                yield from aliases(x)
        elif isinstance(v, dict):
            if isinstance(v.get("e"), int):
                yield v["e"]
            for x in v.values():
                yield from aliases(x)

    for r in records[1:]:
        if r["k"] == "dec":
            before = view.history()
            a = view.ask(r)
            if a is None or "obs" not in a:
                continue
            # the history only grows but for an undone action's events, which showed the seat nothing it keeps
            for e in before[min(read, len(before)):]:
                met.update(aliases(e.get("f")))
            read = len(before)
            for c in a["obs"]["ents"]:
                if "e" not in c:
                    continue
                if c["z"] in C.HIDDEN_ZONES and c["c"] != seat and c["e"] not in met:
                    bad.append(f"ask {r['s']}: seat {seat} is given a card of seat {c['c']}'s {c['z']} "
                               "that nothing in its input showed it")
                met.add(c["e"])
            met.update(aliases([a.get("subj"), a.get("opts")]))
        elif r["k"] != "ret":
            view.feed(r)
    return bad


# --- the swap --------------------------------------------------------------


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


def places(records: list[dict[str, Any]]) -> list[str]:
    """Each place in a library a seat is given (`top`) held to the library moves the frame proves (interface
    version 6, point 12). Between two observations of a seat, a card's place moves only by a move the events
    prove: the turn's draw, the first card the active player takes from its library to its hand in its draw
    step before any ask of the step, which takes the top card and moves every other up by one. Any other move
    into or out of a library, a shuffle, a reordering, a scry or a surveil, and an undo or a rollback leave the
    places unproved until the seat's next observation; a `Shown` and a `ZoneReordered` carry no position, so
    what they place is held by the fork's scenarios and not here. Within one observation the places are
    distinct and inside the library."""
    bad: list[str] = []
    known: dict[tuple[int, int], dict[int, int] | None] = {}    # (seat, owner) -> card -> its place, proved
    ap: int | None = None
    drawn: set[Any] = set()                                     # turns whose draw is read
    asked: set[tuple[Any, Any]] = set()                         # (turn, step) with an ask

    def lose(owner: int | None = None) -> None:
        for key in known:
            if owner is None or key[1] == owner:
                known[key] = None

    for r in records:
        k = r["k"]
        if k == "dec":
            asked.add((r.get("t"), r.get("ph")))
            obs = r.get("obs")
            if not obs:
                continue
            seat = r["p"]
            libs = [p.get("lib", 0) for p in obs["players"]]
            given: dict[int, dict[int, int]] = {o: {} for o in range(len(libs))}
            for ent in obs["ents"]:
                if ent["z"] != "library" or "top" not in ent or seat not in ent.get("ordv", ent.get("vis", [])):
                    continue
                o, e, t = ent["c"], ent["e"], ent["top"]
                if not 0 <= t < libs[o]:
                    bad.append(f"ask {r['s']}: seat {seat} is given place {t} in a library of {libs[o]} cards")
                if t in given[o].values():
                    bad.append(f"ask {r['s']}: seat {seat} is given two cards at place {t} of seat {o}'s library")
                was = (known.get((seat, o)) or {}).get(e)
                if was is not None and was != t:
                    bad.append(f"ask {r['s']}: seat {seat} is given place {t} for a card of seat {o}'s library "
                               f"that the moves since its last observation put at {was}")
                given[o][e] = t
            for o, m in given.items():
                known[(seat, o)] = m
        elif k == "mark" and r["m"] in ("undo", "rollback"):
            lose()
        elif k == "ev":
            f = r.get("f") or {}
            kind = r["kind"]
            if kind == "TurnBegan":
                ap = ((f.get("turnOwner") or {}).get("pi"))
            elif kind == "CardChangeZone":
                fr, to = f.get("from") or {}, f.get("to") or {}
                if to.get("z") == "library":
                    lose(to.get("pi"))
                if fr.get("z") != "library":
                    continue
                o = fr.get("pi")
                t = r.get("t")
                draw = (to.get("z") == "hand" and to.get("pi") == o == ap and r.get("ph") == "DRAW"
                        and t not in drawn and (t, "DRAW") not in asked)
                if not draw:
                    lose(o)
                    continue
                drawn.add(t)
                e = (f.get("card") or {}).get("e")
                for (seat, owner), m in known.items():
                    if owner != o or m is None:
                        continue
                    if e in m and m[e] != 0:
                        bad.append(f"turn {t}: seat {seat} knew the card seat {o} drew at place {m[e]}")
                    elif e not in m and 0 in m.values():
                        bad.append(f"turn {t}: seat {seat} knew another card on top of the library seat {o} drew from")
                    known[(seat, owner)] = {x: p - 1 for x, p in m.items() if x != e}
            elif kind in ("Shuffle", "Scry", "Surveil"):
                lose((f.get("player") or {}).get("pi"))
            elif kind == "ZoneReordered" or (kind == "Zone" and f.get("zoneType") == "Library"
                                               and f.get("mode") not in ("Removed", "Added")):
                lose((f.get("player") or {}).get("pi"))
    return bad


def mirrored(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The frame with every library place a seat is given mirrored, bottom for top (the review of version 5,
    finding 3): a writer the place rule must refuse. None where no place is given."""
    out, any_ = [], False
    for r in records:
        if r["k"] == "dec" and r.get("obs"):
            r = copy.deepcopy(r)
            libs = [p.get("lib", 0) for p in r["obs"]["players"]]
            for ent in r["obs"]["ents"]:
                if ent["z"] == "library" and "top" in ent and libs[ent["c"]] > 1:
                    new = libs[ent["c"]] - 1 - ent["top"]
                    any_ = any_ or new != ent["top"]
                    ent["top"] = new
        out.append(r)
    return out if any_ else None


def public_changes(records: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]], dict[str, list[dict[str, Any]]]] | None:
    """Positive controls (interface version 6, point 12): a public change to a card a seat does not know must
    change the seat's input. The base turns one creature of the other seat face down at one observation of a
    seat, since a smoke's decks seldom play one; the controls change that card's power and toughness and give
    it ward. A face-down card's power and toughness, types and keywords are public (rule 708.2). None where no
    observation has a creature of the other seat with a power and toughness; else the observing seat, the
    base and the controls."""
    for i, r in enumerate(records):
        if r["k"] != "dec" or not r.get("obs"):
            continue
        for j, ent in enumerate(r["obs"]["ents"]):
            if ent["z"] != "battlefield" or ent["c"] == r["p"] or "pt" not in ent:
                continue
            base = copy.deepcopy(records)
            card = base[i]["obs"]["ents"][j]
            card["fd"] = 1
            card.pop("vis", None)
            out: dict[str, list[dict[str, Any]]] = {}
            for what in ("power and toughness", "ward"):
                moved = copy.deepcopy(base)
                c = moved[i]["obs"]["ents"][j]
                if what == "ward":
                    c["kw"] = sorted(c.get("kw", []) + ["Ward:3"])
                else:
                    c["pt"] = [x + 1 for x in c["pt"]]
                out[what] = moved
            return r["p"], base, out
    return None


def knowledge(records: list[dict[str, Any]]) -> list[str]:
    """What a frame shows of the hidden-card tracker from outside. A card's
    place is always the engine's, so the tracker can only be wrong about who
    knows a card; these are the rules a reader can hold it to."""
    n = len(records[0]["players"])
    bad: list[str] = []
    told: list[set[int]] = [set() for _ in range(n)]            # cards ever disclosed to the seat
    before: dict[tuple[int, str, int], set[int]] = {}           # (seat, zone, owner) -> cards known at the last obs
    shuffled: set[int] = set()                                  # libraries shuffled since the last obs
    unseen_out: set[tuple[int, int]] = set()                    # (seat, hand owner): a departure the seat could not name
    reshown: set[tuple[int, int]] = set()                       # (seat, card) disclosed again since the last obs
    last_sg: dict[tuple[int, int], int] = {}                    # (seat, card) -> its `sg` when the seat last saw it
    gap: set[tuple[int, int]] = set()                           # (seat, card) seen once and not seen at a later obs
    phased: set[int] = set()                                    # permanents that are phased out
    at_open: dict[Any, Any] = {}                                # action -> what was known as it opened
    for r in records[1:]:
        if r["k"] == "mark" and r.get("m") in C.CLOSES:
            # an undone action is as if it had not been played: the fork puts the tracker back to the action's
            # mark, so what an ask inside it showed is not known afterwards. A rolled-back action happened, and
            # what it showed stays shown: the knowledge stands as it is.
            was = at_open.pop(r.get("act"), None)
            if was is not None and r["m"] == "undo":
                told, before, shuffled, unseen_out, reshown, last_sg, gap, phased = was
            continue
        if r["k"] == "ev":
            f = r["f"]
            if r["kind"] == "Shuffle":
                shuffled.add(f["player"]["pi"])
            elif r["kind"] == "CardPhased" and isinstance((f.get("card") or {}).get("e"), int):
                # an observation that leaves a phased-out permanent out does not hide it: the seat was told
                # it phased out and has not lost it, so its return is no second sight of it
                (phased.add if f.get("phaseState") else phased.discard)(f["card"]["e"])
            elif r["kind"] in ("Shown", "MayLook"):
                for s in r.get("see", range(n)):
                    for c in f["cards"] if r["kind"] == "Shown" else [f["card"]]:
                        told[s].add(c["e"])
                        reshown.add((s, c["e"]))
            elif r["kind"] == "CardChangeZone":
                card, frm, to = f["card"], f.get("from") or {}, f.get("to") or {}
                for s in range(n):
                    named = "n" in card and ("see" not in card or s in card["see"])
                    if named:
                        told[s].add(card["e"])
                        if to.get("z") in C.HIDDEN_ZONES:
                            reshown.add((s, card["e"]))
                    elif frm.get("z") == "hand" and frm.get("pi") != s:
                        unseen_out.add((s, frm["pi"]))
        elif r["k"] == "dec" and r.get("obs"):
            now: dict[tuple[int, str, int], set[int]] = {}
            for ent in r["obs"]["ents"]:
                for s in range(n):
                    if not C.sees(ent, s):
                        continue
                    if ent["z"] not in C.HIDDEN_ZONES or (ent["z"] == "hand" and ent["c"] == s):
                        told[s].add(ent["e"])
                        continue
                    now.setdefault((s, ent["z"], ent["c"]), set()).add(ent["e"])
                    if ent["e"] not in told[s]:
                        bad.append(f"ask {r['s']}: seat {s} knows card {ent['e']} in seat {ent['c']}'s {ent['z']} "
                                   "and was never shown it")
                        told[s].add(ent["e"])       # once
            for (s, z, o), cards in now.items():
                kept = {e for e in cards & before.get((s, z, o), set()) if (s, e) not in reshown}
                if z == "library" and o in shuffled and kept:
                    bad.append(f"ask {r['s']}: seat {s} keeps cards {sorted(kept)} of seat {o}'s library across its shuffle")
                if z == "hand" and (s, o) in unseen_out and kept:
                    bad.append(f"ask {r['s']}: seat {s} keeps cards {sorted(kept)} of seat {o}'s hand "
                               "across a departure it could not see")
            before = now
            shuffled, unseen_out, reshown = set(), set(), set()
            # a card the seat saw, then did not, then sees again is a new card to it: `sg` rose
            here = {ent["e"]: ent for ent in r["obs"]["ents"]}
            for s in range(n):
                for e, ent in here.items():
                    if not SEES(ent, s):
                        continue
                    v = (ent.get("sg") or [0] * n)[s]
                    if (s, e) in gap and v <= last_sg[(s, e)]:
                        bad.append(f"ask {r['s']}: seat {s} lost sight of card {e} and sees it again as the same card")
                    gap.discard((s, e))
                    last_sg[(s, e)] = v
            for s, e in last_sg:
                if (e not in here and e not in phased) or (e in here and not SEES(here[e], s)):
                    gap.add((s, e))
        if r["k"] == "dec" and r.get("ai") == 0 and "act" in r and r["act"] not in at_open:
            at_open[r["act"]] = copy.deepcopy((told, before, shuffled, unseen_out, reshown, last_sg, gap, phased))
    return bad


def named_moves(records: list[dict[str, Any]]) -> list[str]:
    """Each card named to a seat as it moves from a hidden zone to a hidden zone, held to what the seat could
    know: the hand's owner sees its own hand, and another seat knows the card only where it stood in the open or
    was shown to that seat, and its library has not been shuffled since. Who put a card back into its library is
    not in the event, so there a `see` is taken at its word. A writer that leaves `see` off the reference names
    every such move to every seat."""
    n = len(records[0]["players"])
    knows: list[set[int]] = [set() for _ in range(n)]
    library: dict[int, int] = {}                                # a card moved into a library -> the owner
    bad: list[str] = []

    def told(ref: dict[str, Any], see: Any) -> None:
        if isinstance(ref.get("e"), int):
            for s in range(n):
                if s in see and s in ref.get("see", range(n)):
                    knows[s].add(ref["e"])

    for r in records[1:]:
        if r["k"] == "dec":
            for ent in (r.get("obs") or {}).get("ents", ()):
                for s in range(n):
                    if SEES(ent, s):
                        knows[s].add(ent["e"])
                if ent["z"] == "library":
                    library[ent["e"]] = ent["c"]
        if r["k"] != "ev":
            continue
        f, see = r["f"], r.get("see", range(n))
        if r["kind"] == "Shuffle":
            gone = {e for e, o in library.items() if o == f["player"]["pi"]}
            for known in knows:
                known -= gone
        elif r["kind"] in ("Shown", "MayLook"):
            for c in f["cards"] if r["kind"] == "Shown" else [f["card"]]:
                told(c, see)
        elif r["kind"] == "CardChangeZone" and isinstance(f["card"].get("e"), int):
            c, ends = f["card"], (f.get("from") or {}, f.get("to") or {})
            if all(z.get("z") in C.HIDDEN_ZONES for z in ends):
                for s in range(n):
                    if "n" in c and s in see and s in c.get("see", range(n)) and c["e"] not in knows[s] and not any(
                            z["z"] == "hand" and z.get("pi") == s for z in ends) and not (
                            "see" in c and ends[0]["z"] == ends[1]["z"] == "library"):
                        bad.append(f"event {r['c']}: seat {s} is told that card {c['e']} moved from a {ends[0]['z']} "
                                   f"to a {ends[1]['z']}, and it was never shown the card")
            told(c, see)
            library.pop(c["e"], None)
            if ends[1].get("z") == "library":
                library[c["e"]] = ends[1].get("pi", -1)
    return bad


def consistency(records: list[dict[str, Any]]) -> list[str]:
    """Whether a frame agrees with itself where `check_frame` does not look.
    These are the mutations the freeze's second review found `check_frame`
    accepts (docs/ops/opus-v2-interface-review-2026-12-16.md), turned into
    checks: a real frame should have none of them, whether or not the
    contract comes to refuse them. Who won is not read here: a game's end is
    `anvil.outcome`'s to score (ADR-0141)."""
    n = len(records[0]["players"])
    seats = set(range(n))
    bad: list[str] = []
    end = records[-1]
    decs = [r for r in records if r["k"] == "dec"]
    if end.get("k") == "end":
        want = {"asks": len(decs), "forced": sum(1 for r in decs if r.get("forced")),
                "skipped": sum(1 for r in decs if r.get("skip")),
                "events": sum(1 for r in records if r["k"] == "ev")}
        for k, v in want.items():
            if end["n"].get(k) != v:
                bad.append(f"end: counts {k} {end['n'].get(k)} and the frame holds {v}")
    last_s, last_c = -1, -1
    opened: dict[int, int] = {}         # action -> its seat
    closed: set[int] = set()
    step: dict[int, int] = {}           # action -> its last ask's index in the action
    for r in records[1:-1]:
        k = r["k"]
        if k == "ev":
            if r["s"] != last_s:
                bad.append(f"event {r['c']}: stands after ask {last_s} and says ask {r['s']}")
            if r["c"] <= last_c:
                bad.append(f"event {r['c']}: counter does not rise")
            last_c = r["c"]
            if "act" in r and r["act"] not in opened:
                bad.append(f"event {r['c']}: belongs to action {r['act']}, which no ask opened")
            if not set(r.get("see", ())) <= seats:
                bad.append(f"event {r['c']}: `see` names a seat that is not in the game")
        elif k == "mark" and r["m"] in C.CLOSES:
            if opened.get(r["act"]) != r["p"]:
                bad.append(f"mark {r['m']} at ask {r['s']}: action {r['act']} is seat {opened.get(r['act'])}'s and the mark says {r['p']}")
            if r["m"] == "undo" and not r.get("why"):
                bad.append(f"mark undo at ask {r['s']}: no reason")
            closed.add(r["act"])
        elif k == "dec":
            last_s = r["s"]
            if "act" in r:
                a = r["act"]
                if a in closed:
                    bad.append(f"ask {r['s']}: belongs to action {a}, which is closed")
                if r["ai"] == 0:
                    opened.setdefault(a, r["p"])
                elif r["ai"] != step.get(a, -9) + 1:
                    bad.append(f"ask {r['s']}: step {r['ai']} of action {a} follows step {step.get(a)}")
                if opened.get(a) != r["p"]:
                    bad.append(f"ask {r['s']}: seat {r['p']} asked inside seat {opened.get(a)}'s action")
                step[a] = r["ai"]
            obs = r.get("obs")
            if not obs:
                continue
            if obs["glob"].get("ap", 0) not in seats:
                bad.append(f"ask {r['s']}: the active player is not a seat")
            ids: set[int] = set()
            tops: set[tuple[int, int]] = set()
            hand = [0] * n
            lib_known = [[0] * n for _ in range(n)]         # [seat][owner]
            hidden_else = [[0] * n for _ in range(n)]
            for ent in obs["ents"]:
                if ent["e"] in ids:
                    bad.append(f"ask {r['s']}: two cards with one id")
                ids.add(ent["e"])
                if not set(ent.get("vis", ())) <= seats:
                    bad.append(f"ask {r['s']}: `vis` names a seat that is not in the game")
                if "top" in ent:
                    if ent["z"] != "library":
                        bad.append(f"ask {r['s']}: a place from the top on a card outside a library")
                    if (ent["c"], ent["top"]) in tops:
                        bad.append(f"ask {r['s']}: two cards at one place of one library")
                    tops.add((ent["c"], ent["top"]))
                if ent["z"] == "hand":
                    hand[ent["c"]] += 1
                owner = ent.get("o", ent["c"])
                for seat in seats:
                    if ent["z"] == "library" and SEES(ent, seat):
                        lib_known[seat][owner] += 1
                    elif ent["z"] != "library" and not SEES(ent, seat) and not ent.get("tok"):
                        hidden_else[seat][owner] += 1
            for i, pl in enumerate(obs["players"]):
                if pl.get("hand", 0) != hand[i]:
                    bad.append(f"ask {r['s']}: seat {i} holds {pl.get('hand', 0)} cards and the frame lists {hand[i]}")
            for x in obs.get("rest", ()):
                if x["s"] not in seats or x["o"] not in seats:
                    bad.append(f"ask {r['s']}: a list of unplaced cards for a seat that is not in the game")
                    continue
                unplaced = obs["players"][x["o"]].get("lib", 0) - lib_known[x["s"]][x["o"]] + hidden_else[x["s"]][x["o"]]
                if x.get("whole") and len(x["n"]) != unplaced:
                    bad.append(f"ask {r['s']}: a whole list of unplaced cards holds a different number from the cards unplaced")
                if len(x["n"]) > unplaced:
                    bad.append(f"ask {r['s']}: more unplaced names than cards unplaced")
            seen = {ent["e"] for ent in obs["ents"] if SEES(ent, r["p"]) or ent["z"] not in C.HIDDEN_ZONES}
            # A token that was its own ability's cost has left the game, and its ability is still on the stack.
            on_stack = {st.get("e") for st in obs.get("stack", ())}
            if isinstance(r.get("host"), int) and r["host"] not in ids | on_stack:
                bad.append(f"ask {r['s']}: its host is not among the cards")
            if isinstance(r.get("subj"), dict) and "e" in r["subj"] and r["subj"]["e"] not in seen:
                bad.append(f"ask {r['s']}: its subject is a card the asked seat is not shown")
        elif k == "ret":
            dec = decs[r["s"]] if r["s"] < len(decs) and decs[r["s"]]["s"] == r["s"] else None
            if dec is not None and "picks" in r.get("ans", ()) and dec["form"] != "number":
                picks: list[int] = []
                for i in r["ans"]["picks"]:
                    still, _ = C.open_picks(dec, picks)
                    if i not in still:
                        bad.append(f"ask {r['s']}: the decoder would not offer a pick the answer holds")
                        break
                    picks.append(i)
                else:
                    if not C.open_picks(dec, picks)[1]:
                        bad.append(f"ask {r['s']}: the decoder may not stop where the answer stops")
    return bad


ENGINE_ID = re.compile(r"\(\d+\)")


def need_size(need: list[dict[str, Any]]) -> int:
    """The units a payment's `need` holds: one for each symbol and the generic amount."""
    return sum(x.get("num", 1) for x in need)


def call_rules(records: list[dict[str, Any]]) -> list[str]:
    """Rules of version 5's calls that the contract's check only parses (an independent review, 12-19). The
    call an ask was made inside (`par`) is a call of the same seat, and when a call opens it is the call of
    the seat's last ask or a call that one was made inside: the frame holds no end of a call, so this is what
    of "the nearest call it was put inside" a frame can decide, and a `par` left off a call is not seen. And
    what is left to pay (`need`) never grows between the steps of one payment."""
    bad: list[str] = []
    calls: dict[int, tuple[int, Any]] = {}
    last: dict[int, int] = {}
    owed: dict[int, int] = {}
    for r in records:
        if r["k"] != "dec" or "call" not in r:
            continue
        call, par, p = r["call"], r.get("par"), r["p"]
        if call not in calls:
            calls[call] = (p, par)
            if par is not None and par in calls:
                if calls[par][0] != p:
                    bad.append(f"s={r['s']}: call {call} of seat {p} made inside call {par} of seat {calls[par][0]}")
                chain: list[int] = []
                x = last.get(p)
                while x is not None and x not in chain:
                    chain.append(x)
                    x = calls[x][1] if x in calls else None
                if par not in chain:
                    bad.append(f"s={r['s']}: call {call} made inside call {par}, which the seat's last ask "
                               "was not in")
        last[p] = call
        if isinstance(r.get("need"), list):
            n = need_size(r["need"])
            if call in owed and n > owed[call]:
                bad.append(f"s={r['s']}: a payment's need grew from {owed[call]} to {n} within call {call}")
            owed[call] = n
    return bad


LAST_REFUSAL = ("fault:reask_exhausted", "fault:exhausted")     # how a targeting node marks the refusal that ends it


def writer_rules(records: list[dict[str, Any]]) -> list[str]:
    """Rules for the fork's writer that the review of interface version 3
    found broken: a name holds no engine id, and a `Zone` event names no card
    to a seat that the move's own `CardChangeZone` hides from it. And one of
    version 5: every call the engine refused whole is closed by a `redo` mark,
    so the marks with the reason `refused` are, callback by callback, as many
    as the end record counts (`whole_refused:<callback>`). A targeting node's
    last refusal is marked as the fault it ends in (v2-interface.md, version 5,
    point 18), so for it those marks count too. A refused call
    that left no mark would leave its answers in the seat's later asks."""
    bad: list[str] = []
    seats = range(len(records[0]["players"]))
    end = records[-1] if records[-1].get("k") == "end" else {}
    counted = {k[len("whole_refused:"):]: v for k, v in (end.get("n") or {}).items()
               if k.startswith("whole_refused:")}
    of_call = {r["call"]: r["cb"] for r in records if r["k"] == "dec" and "call" in r}
    marked = collections.Counter(of_call.get(r.get("call"), "?") for r in records
                                 if r["k"] == "mark" and r["m"] == "redo" and (
                                     r.get("why") == "refused" or r.get("why") in LAST_REFUSAL
                                     and of_call.get(r.get("call"), "").startswith("chooseTargetsFor(")))
    for cb in sorted(set(counted) | set(marked)):
        if counted.get(cb, 0) != marked[cb]:
            bad.append(f"the end record: {counted.get(cb, 0)} calls refused whole and {marked[cb]} redo marks "
                       f"that say refused, of {cb}")
    bad.extend(call_rules(records))

    def names(v: Any) -> Iterator[str]:
        if isinstance(v, list):
            for x in v:
                yield from names(x)
        elif isinstance(v, dict):
            for k, x in v.items():
                if k == "n" and isinstance(x, str):
                    yield x
                elif k == "n" and isinstance(x, list):
                    yield from (y for y in x if isinstance(y, str))
                else:
                    yield from names(x)

    block: list[dict[str, Any]] = []

    def flush() -> None:
        # the engine posts a zone's own events before the move's: each is held to the next move of its card
        for i, z in enumerate(block):
            zc = z["f"].get("card") if z["kind"] == "Zone" else None
            if not (isinstance(zc, dict) and "n" in zc):
                continue
            r = next((x for x in block[i + 1:] if x["kind"] == "CardChangeZone"
                      and isinstance(x["f"].get("card"), dict) and x["f"]["card"].get("e") == zc.get("e")), None)
            if r is None:
                continue
            card = r["f"]["card"]
            for s in seats:
                if ("see" in r and s not in r["see"]) or "see" not in card or s in card["see"]:
                    continue
                shown = any(x["kind"] == "Shown" and s in x.get("see", [s])
                            and any(c.get("e") == card["e"] and s in c.get("see", [s]) for c in x["f"]["cards"])
                            for x in block)
                if not shown and s in zc.get("see", [s]) and s in z.get("see", [s]):
                    bad.append(f"event {z['c']}: a Zone event names to seat {s} a card whose move "
                               f"({r['f']['from'].get('z')} to {r['f']['to'].get('z')}) is hidden from it")
        block.clear()

    for r in records[1:]:
        if r["k"] in ("dec", "ev"):
            where = f"ask {r['s']}" if r["k"] == "dec" else f"event {r['c']}"
            ided = [n for n in names(r.get("obs", {}) if r["k"] == "dec" else r["f"]) if ENGINE_ID.search(n)]
            if ided:
                bad.append(f"{where}: a name holds an engine id ({ided[0]!r})")
        if r["k"] == "ev":
            block.append(r)
        elif r["k"] == "dec":
            flush()
    flush()
    return bad


def input_scan(records: list[dict[str, Any]], seat: int, made: dict[str, Any]) -> list[str]:
    """Strings a seat's input must not hold: an engine id in brackets, and a
    lobby name or a deck name of the game record."""
    flat = json.dumps(made, ensure_ascii=False)
    bad = []
    if ENGINE_ID.search(flat):
        bad.append(f"seat {seat}: its input holds an engine id in brackets ({ENGINE_ID.search(flat).group(0)})")
    for pl in records[0]["players"]:
        for k in ("name", "deck"):
            if pl.get(k) and str(pl[k]) in flat:
                bad.append(f"seat {seat}: its input holds a player's {k}")
    return bad


SELF_TEST_GAMES = 6
WIDEN_GAMES = 40         # the later games a line of the self-test is tried on where the first six do not settle it


NO_PLACE = "no frame of the self-test has a place for it"


def self_test(games: list[list[dict[str, Any]]], only: set[str] | None = None,
              tables: encode.Tables | None = None,
              kept: dict[str, Any] | None = None) -> list[str]:
    """Whether the swap catches a weakened reader, over some games (not every
    game holds what a weakening reads). Each line should say `caught`. One
    that says `NOT caught` is a reader whose input differs from the true
    reader's and that the swap passes. One that says no frame has a place for
    it is a reader whose input on these games is the true reader's: the games
    hold nothing it reads wrongly. Either fails the command, and so does
    `FAILS` for the reader as it is. With `only`, the readers of those labels
    alone are tried. `kept` holds what the true reader and the remakes gave, for
    the next call on the same games and tables."""
    out = []
    kept = {} if kept is None else kept
    made: dict[tuple[int, int, str | None], list[dict[str, Any]]] = kept.setdefault("made", {})
    # the run's tables where a run is read, and tables that hold every name where there is none
    tables = tables or TABLES or every_row_tables()

    def encoded_input(records: list[dict[str, Any]], seat: int) -> list[Any]:
        return globals()["encoded_input"](records, seat, tables)

    def remade(g: int, s: int, vary: str | None) -> list[dict[str, Any]]:
        # the remake reads no part of the reader under test, so one remake serves every reader
        if (g, s, vary) not in made:
            made[(g, s, vary)] = remake(games[g], s, vary)
        return made[(g, s, vary)]

    def passes() -> bool:
        try:
            return all(twins_folded(seat_input(remade(g, s, vary), s)) == twins_folded(seat_input(records, s))
                       for g, records in enumerate(games) for s in range(len(records[0]["players"]))
                       for vary in VARIES) and \
                all(encoded_input(remade(g, s, vary), s) == encoded_input(records, s)
                    for g, records in enumerate(games) for s in range(len(records[0]["players"]))
                    for vary in VARIES)
        except ValueError:      # a weakened reader that the reader's own guards stop is caught
            return False

    def judge(label: str, encoded: bool = False) -> None:
        """The verdict on the reader that is in place now: caught when a remake of what the seat may not see,
        the base or one of its variants, moves the seat's input. With `encoded` the input compared is what
        the encoder makes of the store's reader, pending answers included, on the base remake and on every
        variant, as the seat's input is (the reviews of 12-21)."""
        if only is not None and label not in only:
            return
        differs = False
        read = encoded_input if encoded else (lambda rs, s: twins_folded(seat_input(rs, s)))
        try:
            for g, (records, true) in enumerate(zip(games, as_it_is if not encoded else as_encoded(), strict=True)):
                for s, want in enumerate(true):
                    weak = read(records, s)
                    for vary in VARIES:
                        if read(remade(g, s, vary), s) != weak:
                            out.append(f"{label}: caught" + (f" (by the remake that varies {vary})" if vary else ""))
                            return
                    differs = differs or weak != want
        except ValueError:      # a weakened reader that the reader's own guards stop is caught
            out.append(f"{label}: caught")
            return
        out.append(f"{label}: {'NOT caught' if differs else NO_PLACE}")

    if "as_it_is" not in kept:
        kept["as_it_is"] = [[twins_folded(seat_input(records, s)) for s in range(len(records[0]["players"]))]
                            for records in games]
    as_it_is = kept["as_it_is"]
    encoded_true: list[list[Any]] = kept.setdefault("encoded", [])

    def as_encoded() -> list[list[Any]]:
        if not encoded_true:
            encoded_true.extend([encoded_input(records, s) for s in range(len(records[0]["players"]))]
                                for records in games)
        return encoded_true

    if only is None or "the reader as it is" in only:
        out.append(f"the reader as it is: {'passes' if passes() else 'FAILS'}")
    keep = C.sees
    C.sees = lambda ent, seat: True                                 # every card shown to every seat
    judge("a reader that shows every card")
    C.sees = keep
    alias = C.SeatView._a
    C.SeatView._a = lambda self, e: e                               # the engine's ids in place of aliases
    judge("a reader that gives engine ids")
    C.SeatView._a = alias
    ref = C.SeatView._ref

    def blind(self: Any, v: Any) -> Any:                            # `see` ignored
        if isinstance(v, list):
            return [blind(self, x) for x in v]
        if isinstance(v, dict):
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else blind(self, x))
                    for k, x in v.items() if k not in ("see", "sg")}
        return v

    C.SeatView._ref = blind
    judge("a reader that ignores `see`")
    C.SeatView._ref = ref
    event = C.SeatView.event

    def texty(self: Any, r: dict[str, Any]) -> Any:                 # printed text passed on
        keep_text, self._text = self._text, {k: set() for k in self._text}
        try:
            return event(self, r)
        finally:
            self._text = keep_text

    C.SeatView.event = texty
    judge("a reader that passes printed text")
    C.SeatView.event = event
    order = C.SeatView.ask

    def engine_order(self: Any, dec: dict[str, Any]) -> Any:        # options in the engine's order
        out_ask = order(self, dec)
        if out_ask is not None and "opts" in out_ask and dec["form"] != "yes_no":
            back = sorted(range(len(self._order[dec["s"]])), key=lambda i: self._order[dec["s"]][i])
            out_ask["opts"] = [out_ask["opts"][i] for i in back]
        return out_ask

    C.SeatView.ask = engine_order
    judge("a reader that keeps the engine's option order")
    C.SeatView.ask = order

    # The weakenings of the review of interface version 3, which read which hidden things are equal.
    obs = C.SeatView.obs

    def linked(self: Any, v: Any) -> Any:                           # hidden references linked by engine id
        if isinstance(v, list):
            return [linked(self, x) for x in v]
        if isinstance(v, dict):
            if "see" in v and self.seat not in v["see"]:
                tok = self.__dict__.setdefault("_tok", {})
                return {"hid": 1, "tok": tok.setdefault(v["e"], len(tok))} if isinstance(v.get("e"), int) else {"hid": 1}
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else linked(self, x))
                    for k, x in v.items() if k not in ("see", "sg")}
        return v

    def keyed(self: Any, v: Any) -> Any:                            # the ability key kept in a hidden reference
        if isinstance(v, list):
            return [keyed(self, x) for x in v]
        if isinstance(v, dict):
            if "see" in v and self.seat not in v["see"]:
                return {"hid": 1, **({"ak": v["ak"]} if "ak" in v else {})}
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else keyed(self, x))
                    for k, x in v.items() if k not in ("see", "sg")}
        return v

    def with_obs(extra: Any) -> Any:
        def weak(self: Any, o: dict[str, Any]) -> Any:
            made = obs(self, o)
            more = extra(self, o)
            if more:                # a reader with nothing to read here gives the true input
                made["extra"] = more
            return made
        return weak

    def twins(self: Any, o: dict[str, Any]) -> Any:                 # which hidden hand cards share a name
        return sorted(collections.Counter(c["n"] for c in o["ents"]
                                          if not keep(c, self.seat) and c["z"] == "hand").values())

    def shape(self: Any, o: dict[str, Any]) -> Any:                 # the copies in other seats' unplaced lists
        return sorted((x["s"], x["o"], sorted(collections.Counter(x["n"]).values()))
                      for x in o.get("rest", []) if x["s"] != self.seat)

    def places(self: Any, o: dict[str, Any]) -> Any:                # a hidden library card's place and knowers
        return sorted((c["c"], c.get("top", -1), c.get("vis", [])) for c in o["ents"]
                      if c["z"] == "library" and not keep(c, self.seat))

    for label, attr, weak in (
            ("links hidden references by engine id", "_ref", linked),
            ("keeps the ability key of a hidden reference", "_ref", keyed),
            ("tells which hidden hand cards share a name", "obs", with_obs(twins)),
            ("gives the copies in other seats' unplaced lists", "obs", with_obs(shape)),
            ("keeps a hidden library card's place and who knows it", "obs", with_obs(places)),
            ("keeps a hidden card's marker in every kind of event", "_shown_only", lambda self, f: f),
            ("gives aliases in an event's list order", "_meet", lambda self, v: None)):
        kept = getattr(C.SeatView, attr)
        setattr(C.SeatView, attr, weak)
        judge(f"a reader that {label}")
        setattr(C.SeatView, attr, kept)
    in_order = C._cards_in_order
    C._cards_in_order = lambda v: v
    judge("a reader that keeps the engine's order of an event's lists")
    C._cards_in_order = in_order

    # The weakenings of interface version 5: one for each field of it that a seat could be given wrongly.
    def raw_par(self: Any, dec: dict[str, Any]) -> Any:             # the frame's id of the call an ask was made inside
        out_ask = order(self, dec)
        if out_ask is not None and "par" in dec:
            out_ask["par"] = dec["par"]
        return out_ask

    def engine_at(self: Any, dec: dict[str, Any]) -> Any:           # a stack entry's place by the rank of its engine id
        out_ask = order(self, dec)
        ids = sorted(st["e"] for st in (dec.get("obs") or {}).get("stack", ()))
        for j, o in enumerate((out_ask or {}).get("opts", ())):
            if o["id"].get("ns") == "stack":
                o["id"]["at"] = ids.index(dec["opts"][self._order[dec["s"]][j]]["id"]["e"])
        return out_ask

    def engine_need(self: Any, dec: dict[str, Any]) -> Any:         # what is left to pay in the engine's order
        out_ask = order(self, dec)
        if out_ask is not None and "need" in dec:
            out_ask["need"] = dec["need"]
        return out_ask

    def engine_cdmg(self: Any, o: dict[str, Any]) -> Any:           # commander damage in the frame's order
        made = obs(self, o)
        for mine, theirs in zip(made["players"], o["players"], strict=True):
            if "cdmg" in theirs:
                mine["cdmg"] = theirs["cdmg"]
        return made

    feed = C.SeatView.feed

    def tells_redo(self: Any, r: dict[str, Any]) -> None:           # another seat's refused call told to the seat
        feed(self, r)
        if r["k"] == "mark" and r["m"] == "redo" and r["p"] != self.seat:
            self._events.append({"t": r["t"], "kind": C.REFUSED, "f": {"why": r.get("why")}})

    def undo_as_rollback(self: Any, r: dict[str, Any]) -> None:     # an undone action's events kept, as a rollback's
        feed(self, {**r, "m": "rollback"} if r["k"] == "mark" and r["m"] == "undo" else r)

    for label, attr, weak in (
            ("gives the frame's id of an engine call", "_call", lambda self, call: call),
            ("gives the frame's id of an action", "_act", lambda self, act: act),
            ("gives the frame's id of the call an ask was made inside", "ask", raw_par),
            ("places a stack entry by the order of the engine's ids", "ask", engine_at),
            ("gives what is left to pay in the engine's order", "ask", engine_need),
            ("gives commander damage in the frame's order", "obs", engine_cdmg),
            ("tells a seat of another seat's refused call", "feed", tells_redo),
            ("takes an undo for a rollback and keeps what another seat's undone action did", "feed",
             undo_as_rollback)):
        kept = getattr(C.SeatView, attr)
        setattr(C.SeatView, attr, weak)
        judge(f"a reader that {label}")
        setattr(C.SeatView, attr, kept)

    # The weakenings of interface version 6, point 12 (O-192): one for each thing the remake now redraws.
    lost = C.SeatView._lost

    def every_sight(self: Any, v: dict[str, Any]) -> None:          # aliases keyed on every seat's sight count
        if "sg" in v and isinstance(v.get("e"), int):
            self._sg[v["e"]] = tuple(v["sg"])

    def their_asks(self: Any, dec: dict[str, Any]) -> Any:          # another seat's asks told to the seat
        if dec["p"] != self.seat:
            self._events.append({"t": dec.get("t"), "kind": "Asked",
                                 "f": {"cb": dec.get("cb"), "n": len(dec.get("opts", ()))}})
        return order(self, dec)

    def with_seq(self: Any, dec: dict[str, Any]) -> Any:            # the frame's sequence number of an ask
        out_ask = order(self, dec)
        if out_ask is not None:
            out_ask["seq"] = dec["s"]
        return out_ask

    def hidden_of(self: Any, o: dict[str, Any], what: Any) -> Any:
        return [what(c) for c in o["ents"] if not keep(c, self.seat) and what(c) is not None]

    for label, attr, weak in (
            ("keys aliases on every seat's count of lost sight", "_lost", every_sight),
            ("gives a hidden card's counts of lost sight", "obs",
             with_obs(lambda self, o: hidden_of(self, o, lambda c: c.get("sg")))),
            ("tells a seat of another seat's asks", "ask", their_asks),
            ("gives an ask's sequence number in the frame", "ask", with_seq),
            ("gives the lengths of other seats' unplaced lists", "obs",
             with_obs(lambda self, o: [(x["s"], x["o"], len(x["n"])) for x in o.get("rest", ())
                                       if x["s"] != self.seat])),
            ("counts the library cards the seat does not know", "obs",
             with_obs(lambda self, o: sum(c["z"] == "library" for c in o["ents"] if not keep(c, self.seat)))),
            ("gives a hidden card's choices", "obs",
             with_obs(lambda self, o: hidden_of(self, o, lambda c: c.get("cho")))),
            ("gives the length of a hidden card's choices", "obs",
             with_obs(lambda self, o: hidden_of(self, o, lambda c: len(c["cho"]) if "cho" in c else None)))):
        kept = getattr(C.SeatView, attr)
        setattr(C.SeatView, attr, weak)
        judge(f"a reader that {label}")
        setattr(C.SeatView, attr, kept)
    assert C.SeatView._lost is lost

    # The weakenings of interface version 7, points 9 and 6.
    def tells_replay(self: Any, r: dict[str, Any]) -> None:         # another seat's replay told to the seat
        feed(self, r)
        if r["k"] == "mark" and r["m"] in C.REPLAYS and r["p"] != self.seat:
            self._events.append({"t": r["t"], "kind": "Replay", "f": {"why": r["m"]}})

    for label, attr, weak in (
            ("gives the room, the level and the open doors of a card the seat does not know", "obs",
             with_obs(lambda self, o: hidden_of(self, o, lambda c: [c.get("room"), c.get("lvl"), [
                 x for x in c.get("st", ()) if x.startswith(C.DOOR)]] if {"room", "lvl", "st"} & set(c) else None))),
            ("tells a seat how another seat's recorded play was replayed", "feed", tells_replay)):
        kept = getattr(C.SeatView, attr)
        setattr(C.SeatView, attr, weak)
        judge(f"a reader that {label}")
        setattr(C.SeatView, attr, kept)

    # The store's reader is weakened in place, and the encoded input is what tells it.
    take = store.SeatReader.take

    def their_answers(self: Any, r: dict[str, Any]) -> Any:         # another seat's answers given as pending
        theirs = self.__dict__.setdefault("_theirs", {})
        if r["k"] == "dec" and r["p"] != self.seat:
            theirs[r["s"]] = r
        elif r["k"] == "ret" and r["s"] in theirs:
            dec = theirs.pop(r["s"])
            self._done.append({"item": {"cb": dec.get("cb"), "picks": (r.get("ans") or {}).get("picks")},
                               "act": None, "call": None, "t": dec.get("t"), "s": dec["s"], "stretch": None, "menu": []})
        return take(self, r)

    pend = store.SeatReader._pending

    def every_pending(self: Any, dec: dict[str, Any], ask: dict[str, Any]) -> Any:
        return pend(self, dec, ask) + [d["item"] for d in self._done if d["call"] is None and d["t"] == dec.get("t")]

    if only is None or "a reader that gives another seat's answers as pending (the encoded input)" in only:
        as_encoded()        # the true reader's encoded input, read before the reader is weakened
        store.SeatReader.take, store.SeatReader._pending = their_answers, every_pending
        try:
            judge("a reader that gives another seat's answers as pending (the encoded input)", encoded=True)
        finally:
            store.SeatReader.take, store.SeatReader._pending = take, pend

    # Three readers that only the encoded input on a variant can tell: each gives the seat, as a pending answer,
    # one thing of the cards it may not see that the base remake keeps (a hidden choice's values, its length,
    # and how many engine ids the hidden cards have between them). The seat's input holds no pending answer, and
    # the base remake redraws none of the three.
    def leak(what: Any) -> Any:
        def weak(self: Any, dec: dict[str, Any], ask: dict[str, Any]) -> Any:
            hidden = [c for c in (dec.get("obs") or {}).get("ents", ()) if not keep(c, self.seat)]
            return pend(self, dec, ask) + [{"cb": "leak", "num": what(hidden)}]
        return weak

    def crc(v: Any) -> int:
        return zlib.crc32(json.dumps(v, sort_keys=True).encode()) % 997

    for label, what in (
            ("gives a hidden card's choices as a pending answer (the encoded input)",
             lambda hidden: crc([c["cho"] for c in hidden if "cho" in c])),
            ("gives the length of a hidden card's choices as a pending answer (the encoded input)",
             lambda hidden: sum(len(c.get("cho", ())) for c in hidden)),
            ("counts the engine ids of the hidden cards as a pending answer (the encoded input)",
             lambda hidden: len({c["e"] for c in hidden if c["z"] != "library"}))):
        if only is None or f"a reader that {label}" in only:
            as_encoded()
            store.SeatReader._pending = leak(what)
            try:
                judge(f"a reader that {label}", encoded=True)
            finally:
                store.SeatReader._pending = pend

    # A reader that takes a rollback for an undo gives the seat less and nothing hidden, so no swap can tell
    # it. The disclosure rule does: the seat is then given a card that nothing in its input showed it. The
    # weakened reader is caught when the rule finds what it does not find with the reader as it is.
    def disclosed() -> list[str] | None:
        try:
            return [b for records in games for s in range(len(records[0]["players"])) for b in disclosure(records, s)]
        except ValueError:
            return None

    whole = disclosed()

    def rollback_as_undo(self: Any, r: dict[str, Any]) -> None:
        feed(self, {**r, "m": "undo"} if r["k"] == "mark" and r["m"] == "rollback" else r)

    label = ("a reader that takes a rollback for an undo and drops what the action showed (the disclosure rule; "
             "the swap cannot tell it)")
    if only is None or label in only:
        C.SeatView.feed = rollback_as_undo
        rolled = any(r["k"] == "mark" and r["m"] == "rollback" for records in games for r in records)
        verdict = ("caught" if whole is not None and disclosed() != whole else "NOT caught" if rolled else NO_PLACE)
        out.append(f"{label}: {verdict}")
        C.SeatView.feed = feed
    return out


def label_of(ln: str) -> str:
    return ln.split(": ", 1)[0]


def is_open(ln: str) -> bool:
    """A self-test line the games so far have not settled: a reader not caught or a broken frame not refused."""
    return (ln.startswith("a reader that") or ln.startswith("a frame")) and \
        not (ln.split(": ", 1)[1].startswith("caught") or ln.endswith(": refused"))


def retry(lines: list[str], games: Any, where: str) -> tuple[list[str], int]:
    """Try the open lines on more games, one game at a time, until each is
    settled or the games run out. A reader is caught, and a broken frame
    refused, when any game shows it. The lines come back with the verdicts
    found, marked with `where`, and the count of games read."""
    open_ = {label_of(ln) for ln in lines if is_open(ln)}
    found: dict[str, str] = {}
    read = 0
    for records in games:
        if not open_:
            break
        read += 1
        for ln in self_test([records], only=set(open_)) + broken_marks([records], only=set(open_)):
            lab, verdict = label_of(ln), ln.split(": ", 1)[1]
            if verdict.startswith("caught") or verdict == "refused":
                found[lab] = f"{lab}: {verdict.split(' (')[0]}, {where}"
                open_.discard(lab)
            elif verdict.startswith("NOT"):
                found.setdefault(lab, ln)     # a place the check passed, unless another game settles it
    return [found.get(label_of(ln), ln) for ln in lines], read


def widen(lines: list[str], later: Any) -> tuple[list[str], int]:
    """The open lines tried on the run's later games."""
    return retry(lines, later, "in a later game")


def broken_marks(games: list[list[dict[str, Any]]], only: set[str] | None = None) -> list[str]:
    """Whether `check_frame` refuses a frame whose marks are broken, over the
    games of the self-test. Each mutation is made on the first game that has
    a place for it. Each line should say `refused`; one that says `NOT
    refused`, or that found no place, fails the command."""

    def marks(records: list[dict[str, Any]], kind: str) -> list[int]:
        return [i for i, r in enumerate(records) if r["k"] == "mark" and r["m"] == kind]

    def without(kind: str) -> Any:
        def make(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
            at = marks(records, kind)
            if kind == "redo":      # a redo is told by the call that asks again; one the engine gave up leaves no trace
                at = [i for i in at if any(r["k"] == "dec" and r.get("catt") and r["p"] == records[i]["p"]
                                           for r in records[i + 1:i + 3])]
            return records[:at[0]] + records[at[0] + 1:] if at else None
        return make

    def another(kind: str, field: str) -> Any:
        def make(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
            at = marks(records, kind)
            if not at:
                return None
            r = records[at[0]]
            seats = len(records[0]["players"])
            new = (r["p"] + 1) % seats if field == "p" else r[field] + 1
            if field in ("act", "call"):
                # the nearest other action or call of the same seat: the hardest wrong id to tell
                own = sorted({x[field] for x in records if x["k"] == "dec" and x["p"] == r["p"] and field in x
                              and x[field] != r[field]}, key=lambda v: abs(v - r[field]))
                if not own:
                    return None
                new = own[0]
            return records[:at[0]] + [{**r, field: new}] + records[at[0] + 1:]
        return make

    def ask_after_redo(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        at = marks(records, "redo")
        if not at:
            return None
        i = at[0]
        last = max(j for j in range(i) if records[j]["k"] == "dec" and records[j].get("call") == records[i]["call"])
        late = {**records[last], "s": 10**9, "ci": records[last]["ci"] + 1}
        return records[:-1] + [late, {"k": "ret", "s": 10**9, "by": "stock", "ans": {"picks": []}}, records[-1]]

    def reparented(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """Every step of a call given another earlier call of its seat as the call it was made inside."""
        seen: dict[int, tuple[int, Any]] = {}
        for r in records:
            if r["k"] != "dec" or "call" not in r or r["call"] in seen:
                continue
            seen[r["call"]] = (r["p"], r.get("par"))
            par = r.get("par")
            if par is None:
                continue
            chain, x = [], par
            while x is not None and x not in chain:
                chain.append(x)
                x = seen[x][1] if x in seen else None
            other = [c for c, (seat, _) in seen.items() if seat == r["p"] and c != r["call"] and c not in chain]
            if other:
                return [{**x, "par": other[0]} if x["k"] == "dec" and x.get("call") == r["call"] else x
                        for x in records]
        return None

    def need_grown(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """A later step of a payment that needs more than the step before it."""
        first: dict[int, int] = {}
        for i, r in enumerate(records):
            if r["k"] == "dec" and isinstance(r.get("need"), list) and "call" in r:
                if r["call"] in first:
                    grown = {**r, "need": r["need"] + [{"num": 1 + need_size(records[first[r["call"]]]["need"])}]}
                    return records[:i] + [grown] + records[i + 1:]
                first[r["call"]] = i
        return None

    def named_to_all(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """Every reference of an event without its `see`."""
        def walk(v: Any) -> Any:
            if isinstance(v, list):
                return [walk(x) for x in v]
            if isinstance(v, dict):
                return {k: walk(x) for k, x in v.items() if k != "see" or "e" not in v}
            return v
        moves = [r for r in records if r["k"] == "ev" and r["kind"] == "CardChangeZone" and "see" in r["f"]["card"]
                 and "n" in r["f"]["card"] and all((r["f"].get(k) or {}).get("z") in C.HIDDEN_ZONES for k in ("from", "to"))]
        return [walk(r) if r["k"] == "ev" else r for r in records] if moves else None

    out = []
    for label, make, rule in (
            ("a frame whose events name a hidden card's move to every seat", named_to_all, named_moves),
            ("a frame whose call is made inside another call of its seat than it was", reparented, writer_rules),
            ("a frame whose payment needs more at a later step", need_grown, writer_rules),
            ("a frame whose library places are mirrored, bottom for top", mirrored, places)):
        if only is not None and label not in only:
            continue
        verdict = "no frame of the self-test has a place for it"
        for records in games:
            if rule(records):
                continue
            broken = make(records)
            if broken is not None:
                verdict = "refused" if rule(broken) else "NOT refused"
                break
        out.append(f"{label}: {verdict}")
    for label, make in (
            [(f"a frame with {'an' if m == 'undo' else 'a'} {m} mark taken out", without(m)) for m in ("commit", "undo", "rollback", "redo")]
            + [(f"a frame whose {m} mark names another seat", another(m, "p"))
               for m in ("commit", "undo", "rollback", "redo")]
            + [(f"a frame whose {m} mark names another action", another(m, "act"))
               for m in ("commit", "undo", "rollback")]
            + [("a frame whose redo mark names another call", another("redo", "call")),
               ("a frame with an ask of a call after its redo", ask_after_redo)]):
        if only is not None and label not in only:
            continue
        verdict = "no frame of the self-test has a place for it"
        for records in games:
            if C.check_frame(records):
                continue                # a frame that is refused as it stands shows nothing
            broken = make(records)
            if broken is not None:
                verdict = "refused" if C.check_frame(broken) else "NOT refused"
                break
        out.append(f"{label}: {verdict}")
    return out


FIXTURE_ONLY = "in the fixture only"
HELD: list[list[dict[str, Any]]] = []       # a worker's games of the self-test, and what `self_test` keeps of them
KEPT: dict[str, Any] = {}


def hold_games(run: Path, games: int, tables: "encode.Tables | None") -> None:
    """A self-test worker's start: its games and its tables."""
    global TABLES
    TABLES = tables
    KEPT.clear()
    HELD[:] = itertools.islice(whole_games(run), min(games or SELF_TEST_GAMES, SELF_TEST_GAMES))


def one_line(label: str) -> list[str]:
    """One line of the self-test on the held games."""
    return self_test(HELD, {label}, kept=KEPT) + broken_marks(HELD, {label})


def one_later(task: tuple[list[dict[str, Any]], str]) -> str:
    """One line of the self-test on one later game."""
    records, label = task
    return (self_test([records], {label}) + broken_marks([records], {label}))[0]


def whole_self_test(run: Path, limit: int, jobs: int) -> tuple[list[str], int]:
    """Every line of the self-test in its order, and the count of later games read for those the held games left
    open. An open line is tried on `WIDEN_GAMES` later games and then on the fixture. The bound hides no failure: a
    line that no game settles passes only on the fixture, which is asked either way, and is listed apart."""
    labels = [label_of(ln) for ln in self_test([]) + broken_marks([])]
    read = 0
    with multiprocessing.get_context("fork").Pool(jobs, hold_games, (run, limit, TABLES)) as pool:
        done = pool.map(one_line, labels, chunksize=1)
        lines = [ln for one in done for ln in one]
        if [label_of(ln) for ln in lines] != labels:
            raise RuntimeError("a line of the self-test is missing or was given twice")
        held = min(limit or SELF_TEST_GAMES, SELF_TEST_GAMES)
        later = itertools.islice(whole_games(run), held, min(limit or held + WIDEN_GAMES, held + WIDEN_GAMES))
        while (open_ := [label_of(ln) for ln in lines if is_open(ln)]) and (few := list(itertools.islice(later, 8))):
            read += len(few)
            found: dict[str, str] = {}
            for ln in pool.map(one_later, [(records, label) for records in few for label in open_], chunksize=1):
                lab, verdict = label_of(ln), ln.split(": ", 1)[1]
                if verdict.startswith("caught") or verdict == "refused":
                    found[lab] = f"{lab}: {verdict.split(' (')[0]}, in a later game"
                elif verdict.startswith("NOT"):
                    found.setdefault(lab, ln)
            lines = [found.get(label_of(ln), ln) for ln in lines]
    return retry(lines, [fixture()], FIXTURE_ONLY)[0], read


def self_test_failed(lines: list[str]) -> list[str]:
    """The lines of a self-test that fail it. A line settled in the fixture
    only passes, and is listed apart: no game of the run shows it."""
    return [ln for ln in lines if "NOT " in ln or "FAILS" in ln or "no frame of the self-test" in ln]


def fixture() -> list[dict[str, Any]]:
    """The contract's hand-written frame, which holds every shape of the interface."""
    return [json.loads(ln) for ln in (C.HERE / "fixtures" / "frame.jsonl").read_text().splitlines()]


# --- the run -----------------------------------------------------------------


class Tally:
    """What the checks found and counted, of one game or of a run."""

    COUNTS = ("bad", "totals", "by_cb", "extras", "pools", "encoded_counts")

    def __init__(self, show: int) -> None:
        self.show = show
        self.bad: collections.Counter[str] = collections.Counter()
        self.totals: collections.Counter[str] = collections.Counter()
        self.by_cb: collections.Counter[tuple[str, str, str]] = collections.Counter()
        self.extras: collections.Counter[str] = collections.Counter()
        self.pools: collections.Counter[str] = collections.Counter()
        self.encoded_counts: collections.Counter[str] = collections.Counter()
        self.examples: dict[str, list[str]] = {}

    def note(self, key: str, where: str) -> None:
        self.bad[key] += 1
        ex = self.examples.setdefault(key, [])
        if len(ex) < self.show:
            ex.append(where)

    def add(self, other: Tally) -> None:
        """Takes in the tally of the next game: in the run's order, a run read by many processes says what one
        that read it alone says."""
        for name in self.COUNTS:
            mine = getattr(self, name)
            for k, v in getattr(other, name).items():
                mine[k] += v
        for k, ex in other.examples.items():
            mine_ex = self.examples.setdefault(k, [])
            mine_ex += ex[:self.show - len(mine_ex)]


@functools.cache
def schemas() -> dict[str, Any]:
    """One schema for each record kind, so an error names the field and not the whole record."""
    whole = C.store_schema()
    return {k: {"$schema": whole["$schema"], "$ref": f"#/$defs/{k}", "$defs": whole["$defs"]}
            for k in ("game", "dec", "ret", "ev", "mark", "end")}


def check_game(a: argparse.Namespace, n: int, worker: str, g: int, records: list[dict[str, Any]]) -> Tally:
    """Every check of one game, the run's `n`th from 1."""
    t = Tally(a.show)
    by_kind = schemas()
    where = f"{worker} g{g}"
    t.totals["records"] += len(records)
    t.pools[str(records[0].get("pool"))] += 1
    for r in records:
        t.totals[r["k"]] += 1
        if r["k"] == "dec":
            t.by_cb[(r["cb"], r.get("step", ""), "forced" if r.get("forced") else r.get("skip", "ask"))] += 1
        if not a.no_schema:
            err = jsonschema.exceptions.best_match(
                jsonschema.Draft202012Validator(by_kind[r["k"]]).iter_errors(r)) if r.get("k") in by_kind else None
            if r.get("k") not in by_kind:
                t.note(f"schema: unknown record kind {r.get('k')!r}", where)
            if err is not None:
                path = "/".join(str(p) for p in err.absolute_path)
                t.note(f"schema: {r['k']} {path}: {err.message[:90]}", f"{where} s={r.get('s')} c={r.get('c')}")
    for b in C.check_frame(records):
        key = b
        for tok in b.split():
            if tok.rstrip(":").isdigit() or tok.startswith("["):
                key = key.replace(tok, "#")
        t.note("frame: " + key, f"{where}: {b[:160]}")
    for b in knowledge(records) + named_moves(records):
        key = b.split(": ", 1)[1]
        for tok in key.split():
            if tok.isdigit() or tok.startswith("["):
                key = key.replace(tok, "#")
        t.note("knowledge: " + key, f"{where}: {b[:170]}")
    for b in consistency(records):
        key = b.split(": ", 1)[1]
        for tok in key.split():
            if tok.rstrip(",").isdigit():
                key = key.replace(tok, "#", 1)
        t.note("consistency: " + key, f"{where}: {b[:170]}")
    for b in writer_rules(records):
        key = re.sub(r"\d+|\(.*\)", "#", b.split(": ", 1)[1])
        t.note("writer: " + key, f"{where}: {b[:200]}")
    for b in places(records):
        t.note("place: " + re.sub(r"\d+", "#", b.split(": ", 1)[1]), f"{where}: {b[:200]}")
    t.totals["places_given"] += sum("top" in e for r in records if r["k"] == "dec" and r.get("obs")
                                  for e in r["obs"]["ents"])
    if not a.no_swap and n <= SELF_TEST_GAMES:
        # positive controls (point 12): a public change to a card the seat does not know moves its input
        control = public_changes(records)
        if control is not None:
            seat, base, moved = control
            was = encoded_input(base, seat)
            for what, frame in moved.items():
                if encoded_input(frame, seat) == was:
                    t.note(f"control: a face-down card's {what} did not move the seat's input", where)
                else:
                    t.totals["controls_moved"] += 1
    end = records[-1]
    if end.get("k") == "end":
        t.totals["cause:" + end["cause"]] += 1
        for k, v in end["n"].items():
            t.extras[k] += v
    try:
        mine = [seat_input(records, s) for s in range(len(records[0]["players"]))]
        t.totals["seat_asks"] += sum(len(m["asks"]) for m in mine)
        t.totals["seat_history"] += sum(len(m["history"]) for m in mine)
        for s, made in enumerate(mine):
            for b in input_scan(records, s, made):
                t.note("input: " + b.split(": ", 1)[1][:60], f"{where}: {b}")
            for b in disclosure(records, s):
                t.note("disclosure: " + re.sub(r"\d+", "#", b.split(": ", 1)[1]), f"{where}: {b}")
    except Exception as e:  # noqa: BLE001
        t.note(f"seatview: {type(e).__name__}: {str(e)[:120]}", where)
        return t
    if a.no_swap:
        return t
    for s in range(len(mine)):
        try:
            problems, remade = swap_seat(records, s, mine[s], counts=t.encoded_counts)
            for key, detail in problems:
                t.note(key, f"{where} seat {s}" + (f": {detail}" if detail else ""))
            moved = {vary for vary in VARIES[1:] for key, _ in problems if key.endswith(f"the hidden {vary}")}
            if len(moved) == len(problems):     # the base remake moved nothing: the variants were tried
                t.totals["swap_ok"] += 1
                for vary in VARIES[1:]:
                    t.totals[f"swap_ok_{vary}"] += vary not in moved
                t.totals["swap_twins_folded"] += sum(t is not None for t in mine[s]["twins"])
                t.totals["swap_names_changed"] += json.dumps(remade).count('"~')
                other = 1 - s if len(mine) == 2 else None
                try:
                    # the other seat's records whole: the cut changes what that seat is asked
                    same = other is not None and seat_input(remake(records, s, cut=False), other) == mine[other]
                except C.Refusal:       # what the other seat sees was changed past reading: it moved
                    same = False
                # owed only where the frame shows the other seat a card this one may not see: a game lost at its
                # first ask, before a hand is dealt, has nothing for the swap to change (the restart read, 12-20)
                if same and other is not None and hides_from(records, s, other):
                    t.note("swap: the other seat's input did not move (the swap changed nothing it sees)", where)
                elif same:
                    t.totals["swap_nothing_hidden"] += 1
        except Exception as e:  # noqa: BLE001
            t.note(f"swap: {type(e).__name__}: {str(e)[:120]}", f"{where} seat {s}")
    return t


def _begin(a: argparse.Namespace) -> None:
    """A reading process loads the tables for itself, and works on one thread."""
    global TABLES
    torch.set_num_threads(1)
    if not a.no_swap:
        TABLES = encode.Tables.load(a.cards, a.abilities)


def _read(job: tuple[argparse.Namespace, int, Path, dict[str, Any]]) -> Tally:
    a, n, idx_path, row = job
    try:
        return check_game(a, n, idx_path.parent.name, row["g"], frame_at(idx_path, row))
    except Exception as e:  # noqa: BLE001 - one bad game is a fault of that game, and the run is read on
        t = Tally(a.show)
        t.note(f"the game was not read: {type(e).__name__}: {re.sub(r'[0-9]+', '#', str(e))[:120]}",
               f"{idx_path.parent.name} g{row['g']}: {str(e)[:200]}")
        return t


def whole_games(run: Path) -> Iterator[list[dict[str, Any]]]:
    """The games of a run the self-test stands on: a game the reader refuses is reported by the checks and shows
    nothing of a weakened one."""
    for idx_path, row in rows(run):
        try:
            records = frame_at(idx_path, row)
            for s in range(len(records[0]["players"])):
                seat_input(records, s)
        except Exception:  # noqa: BLE001 - reported by `_read`
            continue
        yield records


def tallies(a: argparse.Namespace) -> Iterator[Tally]:
    """The tally of each game of the run, in the run's order, over `--jobs` processes."""
    jobs = [(a, n, idx_path, row) for n, (idx_path, row) in enumerate(rows(a.run), 1) if not a.games or n <= a.games]
    if a.jobs <= 1 or len(jobs) <= 1:
        yield from map(_read, jobs)
        return
    with multiprocessing.get_context("spawn").Pool(min(a.jobs, len(jobs)), _begin, (a,)) as pool:
        yield from pool.imap(_read, jobs)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--games", type=int, default=0, help="stop after this many games")
    ap.add_argument("--no-schema", action="store_true", help="skip the schema on every record")
    ap.add_argument("--no-swap", action="store_true")
    ap.add_argument("--self-test", action="store_true",
                    help="weaken the reader and break the marks on the first games and the fixture, and fail "
                         "the command when a check passes one of them")
    ap.add_argument("--show", type=int, default=3, help="examples printed for each problem")
    ap.add_argument("--cards", default=CARDS,
                    help="the card table the encoded input is read against: the one a trainer or a server of "
                         "this run's pool reads (the stem of its .json)")
    ap.add_argument("--abilities", default=ABILITIES, help="the ability table, the same way")
    ap.add_argument("--jobs", type=int, default=1,
                    help="processes that read the games; what is found and printed is the same for any number")
    a = ap.parse_args()

    global TABLES
    if not a.no_swap:
        # The swap compares what the encoder makes of a seat's input, and the encoder reads names and ability
        # keys against the tables: with none, no name meets a row and the table branch is never compared.
        try:
            TABLES = encode.Tables.load(a.cards, a.abilities)
        except OSError as e:
            print(f"the tables a real read uses are not here ({e}); give --cards and --abilities, or --no-swap")
            return 2
    held = list(itertools.islice(
        whole_games(a.run), min(a.games or SELF_TEST_GAMES, SELF_TEST_GAMES))) if a.self_test else []
    run = Tally(a.show)
    games = 0
    for one in tallies(a):
        games += 1
        run.add(one)
    bad, examples, totals, note = run.bad, run.examples, run.totals, run.note
    by_cb, extras, pools, encoded_counts = run.by_cb, run.extras, run.pools, run.encoded_counts

    failed: list[str] = []
    ran = False
    if a.self_test:
        if held:
            # The run's games first and the fixture last, so that what only the fixture shows is said apart.
            lines, read = whole_self_test(a.run, a.games, a.jobs)
            for line in lines:
                print("self-test:", line)
            failed = self_test_failed(lines)
            ran = True
            apart = [ln for ln in lines if ln.endswith(FIXTURE_ONLY)]
            print(f"self-test: {len(lines) - len(failed)} of {len(lines)} hold over {len(held)} games and the fixture"
                  + (f", and {read} later games for the lines those did not settle" if read else ""))
            if apart:
                print(f"self-test: {len(apart)} are settled in the fixture only, which no game of the run shows:")
                for ln in apart:
                    print("self-test:   ", label_of(ln))
        else:
            print("self-test: DID NOT RUN, the run holds no game")
    if encoded_counts["read"]:
        # what the swap's encoded comparison stood on: the positions the encoder read on the frames as they are,
        # those it refused (a refusal compares by its words alone), and the names and keys that met a table row
        for k in ("read", "refused", "name_in_table", "name_of_another_face", "name_outside_table", "ability_in_table",
                  "ability_outside_table"):
            totals[f"encoded_{k}"] = encoded_counts[k]
        if not encoded_counts["name_in_table"] or not encoded_counts["ability_in_table"]:
            note("swap: the encoded input met no row of a table, so the tables are not this run's",
                 f"--cards {a.cards} --abilities {a.abilities}")
        if encoded_counts["refused"] == encoded_counts["read"]:
            note("swap: the encoder refused every position, so no encoded input was compared", "the whole run")
    print(f"games {games}; the pool their game records name: {dict(pools)}")
    for k in sorted(totals):
        print(f"  {k:24} {totals[k]:>10}  ({totals[k] / max(games, 1):.1f} a game)")
    print("asks by callback, step and kind (a game):")
    for (cb, step, kind), n in sorted(by_cb.items(), key=lambda t: -t[1]):
        print(f"  {n / max(games, 1):9.2f}  {kind:9} {cb.split('(')[0]}{':' + step if step else ''}")
    print("the end records' counters (a game):")
    for k, v in sorted(extras.items(), key=lambda t: -t[1]):
        print(f"  {v / max(games, 1):9.2f}  {k}")
    self_bad = a.self_test and (failed or not ran)
    said = ("" if not a.self_test else "; the self-test did not run" if not ran
            else f"; the self-test fails on {len(failed)} lines" if failed else "; the self-test holds")
    if not games:
        print("no frame was read: this is no pass")
        return 3
    if not bad:
        print(f"no problem found{said}")
        return 1 if self_bad else 0
    print(f"problems: {sum(bad.values())} of {len(bad)} kinds{said}")
    for k, n in bad.most_common():
        print(f"  {n:7}  {k}")
        for ex in examples[k]:
            print(f"           {ex}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
