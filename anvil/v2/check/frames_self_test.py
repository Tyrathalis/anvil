"""The frame check's self-test: weakened readers the swap must catch, and broken frames the rules must refuse."""

from __future__ import annotations

import collections
import contextlib
import itertools
import json
import multiprocessing
import zlib
from pathlib import Path
from typing import Any, Iterator, NamedTuple

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check import given, swap
from anvil.v2.check.given import (
    encoded_input,
    every_row_tables,
    seat_input,
    twins_folded,
    whole_games,
)
from anvil.v2.check.rules import disclosure, mirrored, named_moves, need_size, places, writer_rules
from anvil.v2.check.swap import remake

SELF_TEST_GAMES = 6
WIDEN_GAMES = 40         # the later games a line of the self-test is tried on where the first six do not settle it


NO_PLACE = "no frame of the self-test has a place for it"


class Weak(NamedTuple):
    """A reader made worse in one way: what takes the place of some of a module's or a class's attributes. `encoded`
    says that the encoded input tells it and the seat's own input does not."""

    label: str
    owner: Any
    attrs: dict[str, Any]
    encoded: bool = False


@contextlib.contextmanager
def in_place(owner: Any, attrs: dict[str, Any]) -> Iterator[None]:
    """`attrs` in the place of the owner's own, which are put back at the end."""
    own = {k: vars(owner)[k] for k in attrs}
    for k, v in attrs.items():
        setattr(owner, k, v)
    try:
        yield
    finally:
        for k, v in own.items():
            setattr(owner, k, v)


def weak_readers() -> list[Weak]:
    """The weakened readers of the self-test, made of the reader that is in place now."""
    keep = C.sees

    def blind(self: Any, v: Any) -> Any:                            # `see` ignored
        if isinstance(v, list):
            return [blind(self, x) for x in v]
        if isinstance(v, dict):
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else blind(self, x))
                    for k, x in v.items() if k not in ("see", "sg")}
        return v

    event = C.SeatView.event

    def texty(self: Any, r: dict[str, Any]) -> Any:                 # printed text passed on
        keep_text, self._text = self._text, {k: set() for k in self._text}
        try:
            return event(self, r)
        finally:
            self._text = keep_text

    order = C.SeatView.ask

    def engine_order(self: Any, dec: dict[str, Any]) -> Any:        # options in the engine's order
        out_ask = order(self, dec)
        if out_ask is not None and "opts" in out_ask and dec["form"] != "yes_no":
            back = sorted(range(len(self._order[dec["s"]])), key=lambda i: self._order[dec["s"]][i])
            out_ask["opts"] = [out_ask["opts"][i] for i in back]
        return out_ask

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

    # The weakenings of interface version 6, point 12 (O-192): one for each thing the remake now redraws.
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

    # The weakenings of interface version 7, points 9 and 6.
    def tells_replay(self: Any, r: dict[str, Any]) -> None:         # another seat's replay told to the seat
        feed(self, r)
        if r["k"] == "mark" and r["m"] in C.REPLAYS and r["p"] != self.seat:
            self._events.append({"t": r["t"], "kind": "Replay", "f": {"why": r["m"]}})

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

    def view(label: str, attr: str, weak: Any) -> Weak:
        return Weak(label, C.SeatView, {attr: weak})

    table = [
        Weak("shows every card", C, {"sees": lambda ent, seat: True}),
        view("gives engine ids", "_a", lambda self, e: e),
        view("ignores `see`", "_ref", blind),
        view("passes printed text", "event", texty),
        view("keeps the engine's option order", "ask", engine_order),
        view("links hidden references by engine id", "_ref", linked),
        view("keeps the ability key of a hidden reference", "_ref", keyed),
        view("tells which hidden hand cards share a name", "obs", with_obs(twins)),
        view("gives the copies in other seats' unplaced lists", "obs", with_obs(shape)),
        view("keeps a hidden library card's place and who knows it", "obs", with_obs(places)),
        view("keeps a hidden card's marker in every kind of event", "_shown_only", lambda self, f: f),
        view("gives aliases in an event's list order", "_meet", lambda self, v: None),
        Weak("keeps the engine's order of an event's lists", C, {"_cards_in_order": lambda v: v}),
        view("gives the frame's id of an engine call", "_call", lambda self, call: call),
        view("gives the frame's id of an action", "_act", lambda self, act: act),
        view("gives the frame's id of the call an ask was made inside", "ask", raw_par),
        view("places a stack entry by the order of the engine's ids", "ask", engine_at),
        view("gives what is left to pay in the engine's order", "ask", engine_need),
        view("gives commander damage in the frame's order", "obs", engine_cdmg),
        view("tells a seat of another seat's refused call", "feed", tells_redo),
        view("takes an undo for a rollback and keeps what another seat's undone action did", "feed",
         undo_as_rollback),
        view("keys aliases on every seat's count of lost sight", "_lost", every_sight),
        view("gives a hidden card's counts of lost sight", "obs",
         with_obs(lambda self, o: hidden_of(self, o, lambda c: c.get("sg")))),
        view("tells a seat of another seat's asks", "ask", their_asks),
        view("gives an ask's sequence number in the frame", "ask", with_seq),
        view("gives the lengths of other seats' unplaced lists", "obs",
         with_obs(lambda self, o: [(x["s"], x["o"], len(x["n"])) for x in o.get("rest", ())
                                   if x["s"] != self.seat])),
        view("counts the library cards the seat does not know", "obs",
         with_obs(lambda self, o: sum(c["z"] == "library" for c in o["ents"] if not keep(c, self.seat)))),
        view("gives a hidden card's choices", "obs",
         with_obs(lambda self, o: hidden_of(self, o, lambda c: c.get("cho")))),
        view("gives the length of a hidden card's choices", "obs",
         with_obs(lambda self, o: hidden_of(self, o, lambda c: len(c["cho"]) if "cho" in c else None))),
        view("gives the room, the level and the open doors of a card the seat does not know", "obs",
         with_obs(lambda self, o: hidden_of(self, o, lambda c: [c.get("room"), c.get("lvl"), [
             x for x in c.get("st", ()) if x.startswith(C.DOOR)]] if {"room", "lvl", "st"} & set(c) else None))),
        view("tells a seat how another seat's recorded play was replayed", "feed", tells_replay),
        Weak("gives another seat's answers as pending (the encoded input)", store.SeatReader,
             {"take": their_answers, "_pending": every_pending}, encoded=True),
        Weak("gives a hidden card's choices as a pending answer (the encoded input)", store.SeatReader,
             {"_pending": leak(lambda hidden: crc([c["cho"] for c in hidden if "cho" in c]))}, encoded=True),
        Weak("gives the length of a hidden card's choices as a pending answer (the encoded input)", store.SeatReader,
             {"_pending": leak(lambda hidden: sum(len(c.get("cho", ())) for c in hidden))}, encoded=True),
        Weak("counts the engine ids of the hidden cards as a pending answer (the encoded input)", store.SeatReader,
             {"_pending": leak(lambda hidden: len({c["e"] for c in hidden if c["z"] != "library"}))}, encoded=True)]
    return [weak._replace(label=f"a reader that {weak.label}") for weak in table]


AS_IT_IS = "the reader as it is"
ROLLBACK_AS_UNDO = ("a reader that takes a rollback for an undo and drops what the action showed (the disclosure rule; "
                    "the swap cannot tell it)")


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
    tables = tables or given.TABLES or every_row_tables()

    def read(records: list[dict[str, Any]], seat: int, encoded: bool) -> Any:
        """The seat's input, or what the encoder makes of the store's reader, pending answers included."""
        return encoded_input(records, seat, tables) if encoded else twins_folded(seat_input(records, seat))

    def remade(g: int, s: int, vary: str | None) -> list[dict[str, Any]]:
        # the remake reads no part of the reader under test, so one remake serves every reader
        if (g, s, vary) not in made:
            made[(g, s, vary)] = remake(games[g], s, vary)
        return made[(g, s, vary)]

    def true(encoded: bool) -> list[list[Any]]:
        """What the reader as it is gives each seat of each game; first asked for before any reader is weakened."""
        name = "encoded" if encoded else "as_it_is"
        if name not in kept:
            kept[name] = [[read(records, s, encoded) for s in range(len(records[0]["players"]))] for records in games]
        return kept[name]

    def passes() -> bool:
        try:
            return all(read(remade(g, s, vary), s, encoded) == read(records, s, encoded) for encoded in (False, True)
                       for g, records in enumerate(games) for s in range(len(records[0]["players"])) for vary in swap.VARIES)
        except ValueError:      # a weakened reader that the reader's own guards stop is caught
            return False

    def judge(wants: list[list[Any]], encoded: bool) -> str:
        """The verdict on the reader that is in place now: caught when a remake of what the seat may not see,
        the base or one of its variants, moves the seat's input. `wants` is what the reader as it is gives."""
        differs = False
        try:
            for g, (records, seats) in enumerate(zip(games, wants, strict=True)):
                for s, want in enumerate(seats):
                    weak = read(records, s, encoded)
                    for vary in swap.VARIES:
                        if read(remade(g, s, vary), s, encoded) != weak:
                            return "caught" + (f" (by the remake that varies {vary})" if vary else "")
                    differs = differs or weak != want
        except ValueError:      # a weakened reader that the reader's own guards stop is caught
            return "caught"
        return "NOT caught" if differs else NO_PLACE

    if only is None or AS_IT_IS in only:
        out.append(f"{AS_IT_IS}: {'passes' if passes() else 'FAILS'}")
    for weak in weak_readers():
        if only is None or weak.label in only:
            wants = true(weak.encoded)
            with in_place(weak.owner, weak.attrs):
                out.append(f"{weak.label}: {judge(wants, weak.encoded)}")

    # A reader that takes a rollback for an undo gives the seat less and nothing hidden, so no swap can tell
    # it. The disclosure rule does: the seat is then given a card that nothing in its input showed it. The
    # weakened reader is caught when the rule finds what it does not find with the reader as it is.
    def disclosed() -> list[str] | None:
        try:
            return [b for records in games for s in range(len(records[0]["players"])) for b in disclosure(records, s)]
        except ValueError:
            return None

    feed = C.SeatView.feed

    def rollback_as_undo(self: Any, r: dict[str, Any]) -> None:
        feed(self, {**r, "m": "undo"} if r["k"] == "mark" and r["m"] == "rollback" else r)

    if only is None or ROLLBACK_AS_UNDO in only:
        whole = disclosed()
        with in_place(C.SeatView, {"feed": rollback_as_undo}):
            caught = whole is not None and disclosed() != whole
        rolled = any(r["k"] == "mark" and r["m"] == "rollback" for records in games for r in records)
        out.append(f"{ROLLBACK_AS_UNDO}: {'caught' if caught else 'NOT caught' if rolled else NO_PLACE}")
    return out


def label_of(ln: str) -> str:
    return ln.split(": ", 1)[0]


def is_open(ln: str) -> bool:
    """A self-test line the games so far have not settled: a reader not caught or a broken frame not refused."""
    return (ln.startswith("a reader that") or ln.startswith("a frame")) and \
        not (ln.split(": ", 1)[1].startswith("caught") or ln.endswith(": refused"))


def settled(lines: list[str], tried: list[str], where: str) -> list[str]:
    """The lines with what more games, tried on the open ones, said of them. A reader is caught, and a broken frame
    refused, when any game shows it: the line then says `where`. A place the check passed stays, unless another game
    settles it."""
    found: dict[str, str] = {}
    for ln in tried:
        lab, verdict = ln.split(": ", 1)
        if verdict.startswith("caught") or verdict == "refused":
            found[lab] = f"{lab}: {verdict.split(' (')[0]}, {where}"
        elif verdict.startswith("NOT"):
            found.setdefault(lab, ln)
    return [found.get(label_of(ln), ln) for ln in lines]


def retry(lines: list[str], games: Any, where: str) -> tuple[list[str], int]:
    """Try the open lines on more games, one game at a time, until each is settled or the games run out. The lines
    come back with the verdicts found, marked with `where`, and the count of games read."""
    read = 0
    for records in games:
        open_ = {label_of(ln) for ln in lines if is_open(ln)}
        if not open_:
            break
        read += 1
        lines = settled(lines, self_test([records], only=open_) + broken_marks([records], only=open_), where)
    return lines, read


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

    each = ("commit", "undo", "rollback", "redo")
    table = [
        ("a frame whose events name a hidden card's move to every seat", named_to_all, named_moves),
        ("a frame whose call is made inside another call of its seat than it was", reparented, writer_rules),
        ("a frame whose payment needs more at a later step", need_grown, writer_rules),
        ("a frame whose library places are mirrored, bottom for top", mirrored, places),
        *((f"a frame with {'an' if m == 'undo' else 'a'} {m} mark taken out", without(m), C.check_frame) for m in each),
        *((f"a frame whose {m} mark names another seat", another(m, "p"), C.check_frame) for m in each),
        *((f"a frame whose {m} mark names another action", another(m, "act"), C.check_frame) for m in each[:3]),
        ("a frame whose redo mark names another call", another("redo", "call"), C.check_frame),
        ("a frame with an ask of a call after its redo", ask_after_redo, C.check_frame)]
    out = []
    for label, make, rule in table:
        if only is not None and label not in only:
            continue
        verdict = NO_PLACE
        for records in games:
            if rule(records):
                continue                # a frame that is refused as it stands shows nothing
            broken = make(records)
            if broken is not None:
                verdict = "refused" if rule(broken) else "NOT refused"
                break
        out.append(f"{label}: {verdict}")
    return out


LATER = "in a later game"
FIXTURE_ONLY = "in the fixture only"
HELD: list[list[dict[str, Any]]] = []       # a worker's games of the self-test, and what `self_test` keeps of them
KEPT: dict[str, Any] = {}


def hold_games(run: Path, games: int, tables: "encode.Tables | None") -> None:
    """A self-test worker's start: its games and its tables."""
    given.TABLES = tables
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
    with multiprocessing.get_context("fork").Pool(jobs, hold_games, (run, limit, given.TABLES)) as pool:
        done = pool.map(one_line, labels, chunksize=1)
        lines = [ln for one in done for ln in one]
        if [label_of(ln) for ln in lines] != labels:
            raise RuntimeError("a line of the self-test is missing or was given twice")
        held = min(limit or SELF_TEST_GAMES, SELF_TEST_GAMES)
        later = itertools.islice(whole_games(run), held, min(limit or held + WIDEN_GAMES, held + WIDEN_GAMES))
        while (open_ := [label_of(ln) for ln in lines if is_open(ln)]) and (few := list(itertools.islice(later, 8))):
            read += len(few)
            tried = pool.map(one_later, [(records, label) for records in few for label in open_], chunksize=1)
            lines = settled(lines, tried, LATER)
    return retry(lines, [fixture()], FIXTURE_ONLY)[0], read


def self_test_failed(lines: list[str]) -> list[str]:
    """The lines of a self-test that fail it. A line settled in the fixture
    only passes, and is listed apart: no game of the run shows it."""
    return [ln for ln in lines if "NOT " in ln or "FAILS" in ln or NO_PLACE in ln]


def fixture() -> list[dict[str, Any]]:
    """The contract's hand-written frame, which holds every shape of the interface."""
    return [json.loads(ln) for ln in (C.HERE / "fixtures" / "frame.jsonl").read_text().splitlines()]
