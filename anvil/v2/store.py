"""The v2 store's reader: a game frame as each seat's policy is given it.

Build 2 of docs/design/m14-plan.md, against `anvil.v2.contract` at interface
version 5. A frame is read one game at a time. `SeatView` is the one maker of
a seat's input (docs/design/v2-interface.md, point 2); this module feeds it the
frame's records in order and adds only what the contracts leave to the reader:

- **The history's filter and window** (contracts 3.3.1, 3.3.3). The view gives
  every event the seat may know. The reader keeps the kinds `events.yaml`
  marks `history`, and of those the ones in one cycle of turns: the shortest
  run of turns ending at the present one that holds a turn of every seat. An
  extra turn lengthens it. A window over the registered limit is a counted
  truncation and never a silent cut (3.3.6).
- **The seat's answers that no event shows yet** (contracts 4.1.6). An ask of
  an action is given the seat's earlier answers of that action, and an ask of
  no action the earlier answers of its engine call (`call`: an attack is the
  attackers and then a defender for each, and the engine judges the
  declaration whole). The answers of a call a `redo` closed are given to no
  later ask, as an undone action's are not: the engine applied none of them.
  An action's answers go with the mark that closes it.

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
from typing import Any, Iterator

from anvil import outcome
from anvil.v2 import contract as C

# The event that says whose turn began, as events.yaml names it. It is data: the reader
# needs a turn's owner to find one cycle of turns, and the view gives it nowhere else.
TURN_EVENT = {"kind": "TurnBegan", "owner": "turnOwner"}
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


def frames(run: str | Path, limit: int | None = None) -> Iterator[Frame]:
    """Every game of a run directory, one in memory at a time, in the order of
    its workers and of each worker's index."""
    import zstandard

    run = Path(run)
    n = 0
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        with open(idx_path.with_name("v2.zst"), "rb") as f:
            for line in idx_path.read_text().splitlines():
                if limit is not None and n >= limit:
                    return
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(
                    f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                records = parse_records(raw)
                check_header(records[0])
                n += 1
                yield Frame(run.name, idx_path.parent.name, row["g"], records)


def history_kinds() -> frozenset[str]:
    """The event kinds that make a seat's history (events.yaml, `history`)."""
    kinds = C.events()
    keep = {k for part in ("bus", "added") for k, v in kinds[part].items() if v.get("history")}
    return frozenset(keep | {REFUSED, ROLLED_BACK})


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

    @property
    def decision(self) -> bool:
        """Whether the ask had more than one legal answer (contracts 2.3.1)."""
        return not (self.ask.get("forced") or self.ask.get("skip"))

    @property
    def task(self) -> str | None:
        return C.task_of(self.ask)


# What a pending answer keeps of its ask: the fields that say which question it was.
PENDING_CTX = ("cb", "step", "form", "host", "ak", "subj", "ai", "att", "ci", "catt", "q")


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

    def take(self, r: dict[str, Any]) -> Position | None:
        k = r["k"]
        if k == "dec":
            ask = self.view.ask(r)
            if ask is None:
                return None
            events = self.view.history()
            history, cut = self._window(events, ask.get("t", 0))
            pos = Position(self.seat, r["s"], self.view.header, ask, history, self._pending(r), cut)
            self._open[r["s"]] = (r, pos, len(events))
            self.counts["asks"] += 1
            return pos
        if k == "ret":
            held = self._open.pop(r["s"], None)
            if held is None:
                return None
            dec, pos, n_events = held
            pos.answer = self.view.answer(dec, r)
            pos.mdl = r.get("mdl")
            pos.why = r.get("why")
            if "try" in r:
                tried = r["try"]
                if "picks" in tried:
                    # A tried pick may lie outside the options; it is kept as the frame has it.
                    tried = {"picks": [self.view.view_pick(dec["s"], p)
                                       if 0 <= p < len(dec["opts"]) else -1
                                       for p in tried["picks"]]}
                pos.tried = tried
            if pos.answer is not None and "ans" in pos.answer:
                self._done.append(self._kept(pos, dec))
            return pos
        if k == "mark" and r.get("p") == self.seat:
            # The frame's own ids join an answer to its action and its call; neither is an input.
            if r["m"] in C.CLOSES:
                self._done = [d for d in self._done if d["act"] != r["act"]]
            elif r["m"] == "redo":
                self._done = [d for d in self._done if d["call"] != r["call"]]
        self.view.feed(r)
        return None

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
            item["picks"] = [ask["opts"][p] for p in ans["picks"]]
        elif "num" in ans:
            item["num"] = ans["num"]
        return {"item": item, "act": dec.get("act"), "call": dec["call"], "t": dec.get("t")}

    def _pending(self, dec: dict[str, Any]) -> list[dict[str, Any]]:
        """The seat's earlier answers an ask is given: those of its action when
        it has one, else those of its engine call. An action and a call end
        with their turn, so an older turn's answers are let go here."""
        self._done = [d for d in self._done if d["t"] == dec.get("t")]
        if "act" in dec:
            return [d["item"] for d in self._done if d["act"] == dec["act"]]
        return [d["item"] for d in self._done if d["act"] is None and d["call"] == dec["call"]]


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
    seats = len(frame.game["players"])
    return SeatGame(frame.key, seat, positions, outcome.classify_end(frame.end, seats),
                    reader.counts)


def read_game(frame: Frame, max_history: int | None = None) -> list[SeatGame]:
    return [read_seat(frame, seat, max_history) for seat in range(len(frame.game["players"]))]
