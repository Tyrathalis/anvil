"""The v2 store's reader: a game frame as each seat's policy is given it.

Build 2 of docs/design/m14-plan.md, against `anvil.v2.contract` at interface
version 7. A frame is read one game at a time. `SeatView` is the one maker of
a seat's input (docs/design/v2-interface.md, point 2); this module feeds it the
frame's records in order and adds only what the contracts leave to the reader:

- **The history's filter and window** (contracts 3.3.1, 3.3.3). The view gives
  every event the seat may know. The reader keeps the kinds `events.yaml`
  marks `history`, and of those the ones in one cycle of turns: the shortest
  run of turns ending at the present one that holds a turn of every seat. An
  extra turn lengthens it. A window over the registered limit is a counted
  truncation and never a silent cut (3.3.6).
- **The seat's answers that no event shows yet** (contracts 4.1.6). An ask of
  an action is given the seat's earlier answers of that action. An ask of no
  action is given the earlier answers of its engine call (`call`: an attack is
  the attackers and then a defender for each, and the engine judges the
  declaration whole) and of its resolution (interface version 7): the seat's
  answers outside an action since its last priority ask or the last ability
  that resolved. The answers of a call a `redo` closed are given to no later
  ask, as an undone action's are not: the engine applied none of them. An
  action's answers go with the mark that closes it. A set's picks are given in
  the order of the view's places: the order they were made in is no part of
  the answer, and on a recorded seat it can be the next ask's label. A single
  pick the engine asked inside a set ask over the same cards is not given to
  that set ask (`_nested`).
- **What gives no label** (interface version 7). The asks a `replay_failed`
  mark names, an answer that `reads_hidden` and an ask whose menu or range is
  cut (`trunc`) keep their place in the game, and their position says why no
  source learns from its answer (`Position.unlearned`). The priority pick of a
  play whose replay failed is a label all the same (O-221): the seat chose the
  play, and what failed is the asks inside it. Without it the reader would keep
  every ask at which the seat passed such a card over and none at which it
  used it. The pick stays out where the play broke a rule, was not made, or
  was not on the menu a served seat is given (`NO_PLAY`).
- **What stood** (interface version 6, point 16). An ask of an action that was
  undone or rolled back, of a call a `redo` closed, or of an attempt a `drop`
  marks (the seat's asks from its `from` to the mark) did not stand, and its
  position says so (`Position.stood`, `unstood` the mark's kind). A redo takes
  back the asks of the calls made inside its call too. One that says
  `dead_end` takes nothing back: what was paid stays paid. An action still
  open when the frame ends did not stand (`open`); a pass is closed by its own
  answer. The answers of a dropped attempt are given to no later ask, as a
  redo's are not.
- **What is left to pay** (interface version 6, point 15). An ask made inside
  a payment is given that payment's `need` as its last step stood, read up the
  view's `par` from call to call to the nearest payment, and the outer
  payment's apart where one payment is inside another (`Position.paying`,
  nearest first). An ask that carries its own `need`, a payment's step or a
  convoke, delve or waterbend set, keeps it as the ask's.

Nothing here reads a record's fields for the network: an ask, an answer and an
event are taken from the view as it gives them. The game's end is scored by
`anvil.outcome` and by nothing else (ADR-0141).
"""

from __future__ import annotations

import io
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, NamedTuple

import zstandard

from anvil import outcome
from anvil.v2 import contract as C

# The server's reply to an ask of a task that the checkpoint's fit record keeps from the network. The frame stamps the
# row as a fault with this reason. It is a handover: the heuristic answers the task by design.
HANDED = "unfit"
# The event that says whose turn began, as events.yaml names it. It is data: the reader
# needs a turn's owner to find one cycle of turns, and the view gives it nowhere else.
TURN_EVENT = {"kind": "TurnBegan", "owner": "turnOwner"}
# The event that ends an ability's resolution, and the task of the ask that ends the stretch before it: between
# two of them the seat's answers outside an action belong together.
RESOLVED_EVENT = "SpellResolved"
PRIORITY_TASK = "priority"
# The records the view itself writes for the acting seat: of an undone action or a call
# refused whole, and of an action the engine rolled back.
REFUSED = C.REFUSED
ROLLED_BACK = C.ROLLED_BACK


class FrameError(ValueError):
    """A frame this reader does not read: another schema version, or no game record."""


@dataclass(frozen=True)
class Frame:
    run: str
    worker: str
    g: int
    records: list[dict[str, Any]]

    @property
    def game(self) -> dict[str, Any]:
        return self.records[0]

    @property
    def end(self) -> dict[str, Any] | None:
        last = self.records[-1]
        return last if last.get("k") == "end" else None

    @property
    def key(self) -> str:
        return f"{self.run}/{self.worker}/{self.g}"


def check_header(game: dict[str, Any]) -> None:
    if game.get("k") != "game":
        raise FrameError("the frame does not open with a game record")
    if game.get("sv") != C.STORE_SCHEMA:
        raise FrameError(f"store schema {game.get('sv')} is not {C.STORE_SCHEMA}")
    if game.get("iv") != C.INTERFACE_VERSION:
        raise FrameError(f"interface version {game.get('iv')} is not {C.INTERFACE_VERSION}")


def parse_records(raw: bytes) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in io.BytesIO(raw) if ln.strip()]


class Row(NamedTuple):
    """Where a game's frame is, by its line of a worker's index."""

    path: str                   # the frames file
    run: str
    worker: str
    g: int                      # the game's number in its run
    off: int
    clen: int
    rlen: int

    @property
    def key(self) -> str:
        return f"{self.run}/{self.worker}/{self.g}"


UNREADABLE = (ValueError, zstandard.ZstdError)       # what a game that does not read raises


def index_files(run: str | Path) -> list[Path]:
    """The index of each worker of a run directory, in the workers' order."""
    return sorted(Path(run).glob("workers/*/v2.idx.jsonl"))


def rows(run: str | Path, by_worker: bool = False) -> list[Row]:
    """The games of a run directory in the order of their numbers, which is the order the harness was given them
    in; with `by_worker`, in the order of its workers and of each worker's index."""
    name = Path(run).name
    out = [Row(str(idx.with_name("v2.zst")), name, idx.parent.name, r["g"], r["off"], r["clen"], r["rlen"])
           for idx in index_files(run) for r in map(json.loads, idx.read_text().splitlines())]
    return out if by_worker else sorted(out, key=lambda r: r.g)


def read_raw(row: Row) -> bytes:
    """One game's frame as the bytes its worker wrote: its records are neither decoded nor checked."""
    with open(row.path, "rb") as f:
        f.seek(row.off)
        return zstandard.ZstdDecompressor().decompress(f.read(row.clen), max_output_size=row.rlen + 1)


def read_row(row: Row) -> Frame:
    """One game's frame. One that does not read raises an error of `UNREADABLE`."""
    records = parse_records(read_raw(row))
    if not records:
        raise FrameError("the frame holds no record")
    check_header(records[0])
    return Frame(row.run, row.worker, row.g, records)


def frames(run: str | Path, limit: int | None = None, refused: list[tuple[str, str]] | None = None) -> Iterator[Frame]:
    """Every game of a run directory, one in memory at a time, in the order of
    its workers and of each worker's index. A game that does not read raises;
    with `refused` given, it is added there by its key and why, and the games
    after it are read."""
    for row in rows(run, by_worker=True)[:limit]:
        try:
            frame = read_row(row)
        except UNREADABLE as e:
            if refused is None:
                raise
            refused.append((row.key, f"{type(e).__name__}: {e}"))
            continue
        yield frame


def history_kinds() -> frozenset[str]:
    """The event kinds that make a seat's history (events.yaml, `history`)."""
    kinds = C.events()
    keep = {k for part in ("bus", "added") for k, v in kinds[part].items() if v.get("history")}
    return frozenset(keep | {REFUSED, ROLLED_BACK})


# Why a replay failed, where the heuristic's pick of the play is no label either: the rules refuse it, the engine did
# not make it, or a served seat's menu does not hold it (which then holds at the asks that passed it over too).
NO_PLAY = ("illegal", "not_played", "unlisted")


@dataclass
class Position:
    """One of a seat's asks as its policy is given it, and what was answered.

    `ask` is the view's ask with its observation; `history` the windowed
    events, oldest first; `pending` the seat's earlier answers that no event
    shows yet. `answer` is in the view's option places, and holds no `ans`
    for a fault that applied none. `s` is the frame's
    count of the ask: it joins a position to its record and is no input."""

    seat: int
    s: int
    header: dict[str, Any]
    ask: dict[str, Any]
    history: list[dict[str, Any]]
    pending: list[dict[str, Any]]
    cut: int = 0                              # events the window's limit left out
    answer: dict[str, Any] | None = None      # {"by": ..., "ans": ...} once the frame gives it
    mdl: dict[str, Any] | None = None         # the generating network's log probabilities
    why: str | None = None                    # a fault's or coverage's reason
    tried: dict[str, Any] | None = None       # the model's reply when it was not applied
    # what is left of each payment the ask was made inside, the nearest first (point 15)
    paying: list[list[dict[str, Any]]] = field(default_factory=list)
    # the mark that says the ask's action, call or attempt did not stand: undo, rollback, redo or
    # drop:<why>; None for an ask that stood (point 16). Set once the frame is read to its end.
    unstood: str | None = None
    # why no source learns from the answer, though the ask stood: replay_failed:<why>, reads_hidden or
    # trunc:<why> (interface version 7); None for an answer that may be learned from
    unlearned: str | None = None

    @property
    def stood(self) -> bool:
        return self.unstood is None

    @property
    def answered_by(self) -> str | None:
        """Who answered the ask. The fault `HANDED` is a handover (contracts 2.2.2)."""
        if self.answer is None:
            return None
        return "handover" if self.answer["by"] == "fault" and self.why == HANDED else self.answer["by"]

    @property
    def decision(self) -> bool:
        """Whether the ask had more than one legal answer (contracts 2.3.1)."""
        return not (self.ask.get("forced") or self.ask.get("skip"))

    @property
    def task(self) -> str | None:
        return C.task_of(self.ask)


# What a pending answer keeps of its ask: the fields that say which question it was.
PENDING_CTX = ("cb", "step", "form", "host", "ak", "face", "subj", "about", "ai", "att", "ci", "catt", "q")


@dataclass
class SeatReader:
    """One seat of one game: feed it the frame's records in order.

    `take` returns a `Position` for each of the seat's asks, at the ask, and
    fills in its answer when the frame gives one. A frame the view refuses
    raises `contract.Refusal` and the reader is not to be fed further."""

    game: dict[str, Any]
    seat: int
    max_history: int | None = None
    view: C.SeatView = field(init=False)
    counts: Counter = field(default_factory=Counter)

    def __post_init__(self) -> None:
        check_header(self.game)
        self.view = C.SeatView(self.game, self.seat)
        self._kinds = history_kinds()
        self._open: dict[int, tuple[dict[str, Any], Position, int]] = {}
        self._done: list[dict[str, Any]] = []      # the seat's answers no mark has closed, newest last
        self._owner: dict[int, int] = {}           # a turn's owner, as the events said it
        self._seen = 0                             # events of the view already read for owners
        self._par: dict[int, int | None] = {}      # each of the seat's calls, by the view's id: the call it is in
        self._need: dict[int, list[dict[str, Any]]] = {}   # a payment's call: what its last step left to pay
        self._asked: dict[int, tuple[Any, Any]] = {}     # each of the seat's asks by `s`: its action and call
        self.unstood: dict[int, str] = {}               # the seat's asks that did not stand, and the mark that says so
        self._closed: set[Any] = set()                   # the seat's actions a mark or a pass has closed
        self._inside: dict[int, int | None] = {}         # each call by the frame's id: the call it was made inside
        self._stretch = 0                                # the resolution the frame stands in, counted
        self._priority: set[int] = set()                 # the seat's priority asks
        self.unlearned: dict[int, str] = {}              # the seat's asks that give no label, and why

    def take(self, r: dict[str, Any]) -> Position | None:
        k = r["k"]
        if k == "dec":
            ask = self.view.ask(r)
            if ask is None:
                return None
            if C.task_of(r) == PRIORITY_TASK:
                self._stretch += 1
                self._priority.add(r["s"])
            if "trunc" in r:
                self.unlearned[r["s"]] = f"trunc:{r['trunc']['why']}"
            events = self.view.history()
            history, cut = self._window(events, ask.get("t", 0))
            pos = Position(self.seat, r["s"], self.view.header, ask, history, self._pending(r, ask), cut,
                           paying=self._paying(ask))
            self._open[r["s"]] = (r, pos, len(events))
            self._asked[r["s"]] = (r.get("act"), r["call"])
            self._inside.setdefault(r["call"], r.get("par"))
            self.counts["asks"] += 1
            return pos
        if k == "ret":
            held = self._open.pop(r["s"], None)
            if held is None:
                return None
            dec, pos, n_events = held
            picks = (r.get("ans") or {}).get("picks") or []
            if "act" in dec and len(picks) == 1 and 0 <= picks[0] < len(dec["opts"]) \
                    and (dec["opts"][picks[0]].get("id") or {}).get("lit") == "pass":
                self._closed.add(dec["act"])        # a pass is its action whole, and no mark closes it
            pos.answer = self.view.answer(dec, r)
            pos.mdl = r.get("mdl")
            pos.why = r.get("why")
            if r.get("reads_hidden"):
                self.unlearned[r["s"]] = "reads_hidden"
            if "try" in r:
                tried = r["try"]
                if "picks" in tried:
                    # A tried pick may lie outside the options; it is kept as the frame has it.
                    tried = {"picks": [self.view.view_pick(dec["s"], p)
                                       if 0 <= p < len(dec["opts"]) else -1
                                       for p in tried["picks"]]}
                pos.tried = tried
            # A priority answer outside an action is a pass: the stretch it opens holds what follows it.
            if pos.answer is not None and "ans" in pos.answer and ("act" in dec or pos.task != PRIORITY_TASK):
                self._done.append(self._kept(pos, dec))
            return pos
        if k == "mark" and r.get("p") == self.seat:
            # The frame's own ids join an answer to its action and its call; neither is an input.
            if r["m"] in C.CLOSES:
                self._closed.add(r["act"])
                self._done = [d for d in self._done if d["act"] != r["act"]]
                if r["m"] != "commit":
                    self._unstood(lambda s, act, call: act == r["act"], r["m"])
            elif r["m"] == "redo" and r.get("why") != "dead_end":
                # A payment left with no source outside an action keeps what was paid, and the heuristic pays
                # the rest: its source picks stood, and so did the asks under them (O-193, the reviews of 12-21).
                # Any other redo takes back the call's asks and those of every call made inside it.
                inside = lambda call: r["call"] in self._chain(call)
                self._done = [d for d in self._done if not (inside(d["call"]) and d["s"] <= r["s"])]
                self._unstood(lambda s, act, call: inside(call) and s <= r["s"], "redo")
            elif r["m"] == "drop":
                self._done = [d for d in self._done if not r["from"] <= d["s"] <= r["s"]]
                self._unstood(lambda s, act, call: r["from"] <= s <= r["s"], f"drop:{r.get('why')}")
            elif r["m"] == C.REPLAY_FAILED:
                pick = r["from"] if r["why"] not in NO_PLAY and r["from"] in self._priority else None
                self.counts["replay_failed_pick_kept"] += pick is not None
                for s in self._asked:
                    if r["from"] <= s <= r["s"] and s != pick:
                        self.unlearned[s] = f"{C.REPLAY_FAILED}:{r['why']}"
        if k == "ev" and r["kind"] == RESOLVED_EVENT and self.seat in r.get("see", (self.seat,)):
            self._stretch += 1
        self.view.feed(r)
        return None

    def _chain(self, call: int) -> list[int]:
        """A call and the calls it was made inside, nearest first."""
        out: list[int] = []
        x: int | None = call
        while x is not None and x not in out:
            out.append(x)
            x = self._inside.get(x)
        return out

    def close(self) -> None:
        """The frame has no more records: an action still open did not stand (a game that ended inside it by a
        cap, a void or a crash), and neither did its asks (O-193, the reviews of 12-21). A pass is closed by
        its own answer."""
        self._unstood(lambda s, act, call: act is not None and act not in self._closed, "open")

    def _unstood(self, which: Any, why: str) -> None:
        """Mark the seat's asks a mark says did not stand; the first mark that names an ask keeps it."""
        for s, (act, call) in self._asked.items():
            if s not in self.unstood and which(s, act, call):
                self.unstood[s] = why

    # --- what is left to pay ----------------------------------------------------

    def _paying(self, ask: dict[str, Any]) -> list[list[dict[str, Any]]]:
        """The `need` of each payment an ask was made inside, nearest first, as
        its last step left it; the ask's own `need`, where it has one, stays
        the ask's. The view's `par` is the seat's own call or absent."""
        call = ask["call"]
        self._par.setdefault(call, ask.get("par"))
        out: list[list[dict[str, Any]]] = []
        seen: set[int] = set()
        x: int | None = call if "need" not in ask else self._par.get(call)
        while x is not None and x not in seen:
            seen.add(x)
            if x in self._need:
                out.append(self._need[x])
            x = self._par.get(x)
        if "need" in ask:
            self._need[call] = ask["need"]
        return out

    # --- the history's window -------------------------------------------------

    def _window(self, events: list[dict[str, Any]], turn: int) -> tuple[list[dict[str, Any]], int]:
        seats = self.header_seats
        for e in events[self._seen:]:
            if e.get("kind") == TURN_EVENT["kind"]:
                who = (e.get("f") or {}).get(TURN_EVENT["owner"]) or {}
                if isinstance(who.get("pi"), int) and isinstance(e.get("t"), int):
                    self._owner[e["t"]] = who["pi"]
        self._seen = len(events)
        # One cycle of turns: back from the present turn until every seat has had one.
        start, owners = turn, set()
        t = turn
        while t >= 1:
            if t in self._owner:
                owners.add(self._owner[t])
            start = t
            if len(owners) >= seats:
                break
            t -= 1
        if len(owners) < seats:
            start = 0                          # the game is younger than a cycle
        kept = [e for e in events if e["kind"] in self._kinds and e.get("t", 0) >= start]
        cut = 0
        if self.max_history is not None and len(kept) > self.max_history:
            cut = len(kept) - self.max_history
            kept = kept[cut:]
            self.counts["history_cut_asks"] += 1
            self.counts["history_cut_events"] += cut
        return kept, cut

    @property
    def header_seats(self) -> int:
        return self.view.header["seats"]

    # --- the seat's answers that no event shows yet ----------------------------

    def _kept(self, pos: Position, dec: dict[str, Any]) -> dict[str, Any]:
        ask, ans = pos.ask, (pos.answer or {}).get("ans") or {}
        item: dict[str, Any] = {k: ask[k] for k in PENDING_CTX if k in ask}
        if "picks" in ans:
            picks = sorted(ans["picks"]) if ask["form"] == "set" else ans["picks"]
            item["picks"] = [ask["opts"][p] for p in picks]
        elif "num" in ans:
            item["num"] = ans["num"]
        return {"item": item, "act": dec.get("act"), "call": dec["call"], "t": dec.get("t"), "s": dec["s"],
                "stretch": self._stretch, "menu": ask.get("opts", []),
                "names": {c["e"]: c["n"] for c in (ask.get("obs") or {}).get("ents", ()) if "e" in c and "n" in c}}

    def _pending(self, dec: dict[str, Any], ask: dict[str, Any]) -> list[dict[str, Any]]:
        """The seat's earlier answers an ask is given: those of its action when
        it has one, else those of its engine call and of the resolution the
        frame stands in. An action, a call and a resolution end with their
        turn, so an older turn's answers are let go here."""
        self._done = [d for d in self._done if d["t"] == dec.get("t")]
        here = {c["e"] for c in (ask.get("obs") or {}).get("ents", ()) if "e" in c}
        out = []
        for d in self._done:
            if d["act"] == dec.get("act") and ("act" in dec or d["call"] == dec["call"]
                                               or d["stretch"] == self._stretch):
                if d["call"] != dec["call"] and self._nested(d, ask):
                    self.counts["nested_single_withheld"] += 1
                else:
                    out.append(self._named(d, here))
        return out

    @staticmethod
    def _named(d: dict[str, Any], here: set[int]) -> dict[str, Any]:
        """An earlier answer, with the name of each card it picked that the present observation does not hold:
        a card put on the bottom of a library is known by nothing else."""
        item = d["item"]
        if all(p["id"].get("e") in here or p["id"].get("e") not in d["names"] for p in item.get("picks") or ()):
            return item
        return {**item, "picks": [
            p if p["id"].get("e") in here or p["id"].get("e") not in d["names"]
            else {**p, "id": {**p["id"], "n": d["names"][p["id"]["e"]]}} for p in item["picks"]]}

    @staticmethod
    def _nested(d: dict[str, Any], ask: dict[str, Any]) -> bool:
        """Whether an earlier answer is a single pick the heuristic made to answer
        this set ask: a one ask of the same ability over a part of the same menu.
        Its pick is a part of the set, which is this ask's label."""
        item = d["item"]
        return (ask["form"] == "set" and item["form"] == "one"
                and (item.get("host"), item.get("ak")) == (ask.get("host"), ask.get("ak"))
                and all(o in ask["opts"] for o in d["menu"] if "lit" not in o["id"]))


@dataclass
class SeatGame:
    """A seat's whole game: its positions in order, and its score."""

    frame_key: str
    seat: int
    positions: list[Position]
    outcome: outcome.Outcome
    counts: Counter

    @property
    def score(self) -> float | None:
        return None if self.outcome.scores is None else self.outcome.scores[self.seat]


def read_seat(frame: Frame, seat: int, max_history: int | None = None) -> SeatGame:
    """Every position of one seat of a frame. A refused frame raises `contract.Refusal`."""
    reader = SeatReader(frame.game, seat, max_history)
    positions = []
    for r in frame.records[1:]:
        if r["k"] == "end":
            break
        pos = reader.take(r)
        if pos is not None and r["k"] == "dec":
            positions.append(pos)
    reader.close()
    for pos in positions:
        pos.unstood = reader.unstood.get(pos.s)
        pos.unlearned = reader.unlearned.get(pos.s)
    seats = len(frame.game["players"])
    return SeatGame(frame.key, seat, positions, outcome.classify_end(frame.end, seats),
                    reader.counts)


def read_game(frame: Frame, max_history: int | None = None) -> list[SeatGame]:
    return [read_seat(frame, seat, max_history) for seat in range(len(frame.game["players"]))]
