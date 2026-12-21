"""The outcome contract: one end kind for a game and one score for each seat (ADR-0141).

A game's row in `games.jsonl` is the authority. `classify` turns it into an `Outcome`:

- `win`: the rules ended the game and exactly one seat won. The winner scores 1, the other seat 0.
- `rules_draw`: the rules ended the game with no winner. Each seat scores a half.
- `cap`: a count ended it (`turn`, `windows`, `loop`, `stack`). Every seat scores 0, except that a loop
  cap whose streak was only the heuristic's payability probes (`loop:probe:<method>`) is void (ADR-0147).
- `void`: anything else: a crash, a hang, the wall clock, a dead worker, a game with no outcome, a
  skipped drill, a row that contradicts itself. A void game is counted and has no score.
- `stop`: a deliberate stop of play that is not a game end (a search leaf, a search void). No score.

Precedence: a void cause wins over every other; a cap wins over the survivors the engine marks as winners;
a clock that fired after the game was won changes nothing.

The score is the only terminal number: the trainer's terminal reward, a value target, a rollout's label and
a read's score. The two seats' scores sum to one except at a cap, so one seat's value is never taken as one
minus the other's. A comparison is a difference of scores (`score_difference`).

No other module interprets `status`, `winner`, `cap` or `draw_clock`; `tests/test_outcome.py` holds the
frozen list of files that did before this one existed. The contract is for two seats.

At the present pin the row cannot tell the stack's depth guard from a rules draw, nor a clock end that
followed a cap from one that did not; the first reads as `rules_draw` and the second as `void`. The engine
writes the cause from v2's boundary on.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

WIN, RULES_DRAW, CAP, VOID, STOP = "win", "rules_draw", "cap", "void", "stop"
# A cap whose streak was only the heuristic's payability probes is void, its reason kept as the cause: no
# player chose it (ADR-0147, amending ADR-0141's score of 0 for every cap).
PROBE_CAP = "loop:probe:"
KINDS = (WIN, RULES_DRAW, CAP, VOID, STOP)
CAP_REASONS = ("turn", "windows", "loop", "stack")
STOP_REASONS = ("leaf", "search_void")
SEATS = 2

_SEAT = re.compile(r"\((\d+)\)")  # a winner's name carries its seat as `(n)`, one-based


@dataclass(frozen=True)
class Outcome:
    """A game's adjudicated end. `cause` is a cap's reason (with the engine's detail, as `loop:<method>`),
    a void's cause or a stop's reason, and empty for a win or a rules draw."""

    kind: str
    cause: str = ""
    winner: int | None = None
    scores: tuple[float, ...] | None = None

    @property
    def scored(self) -> bool:
        return self.scores is not None


def _void(cause: str) -> Outcome:
    return Outcome(VOID, cause)


def classify(row: dict | None) -> Outcome:
    """The outcome of one game row. A missing row is a void game: a worker that died leaves none."""
    if not row:
        return _void("no_record")
    status = row.get("status") or ""
    if status not in ("won", "draw"):
        return _void(status or "no_status")
    cap = row.get("cap")
    if cap:
        if not isinstance(cap, str):
            return _void("unknown_cap")
        reason = cap.split(":", 1)[0]
        if reason in STOP_REASONS:
            return Outcome(STOP, cap)
        if reason not in CAP_REASONS:
            return _void(f"unknown_cap:{cap}")
        if status == "draw" and row.get("draw_clock"):
            return _void("clock")
        if cap.startswith(PROBE_CAP):
            return _void(cap)
        return Outcome(CAP, cap, None, (0.0,) * SEATS)
    if status == "draw":
        if row.get("winner"):
            return _void("draw_with_winner")
        if row.get("draw_clock"):
            return _void("clock")
        return Outcome(RULES_DRAW, "", None, (0.5,) * SEATS)
    m = _SEAT.search(row.get("winner") or "")
    seat = int(m.group(1)) - 1 if m else -1
    if not 0 <= seat < SEATS:
        return _void("winner_unreadable")
    return Outcome(WIN, "", seat, tuple(1.0 if s == seat else 0.0 for s in range(SEATS)))


def classify_end(end: dict | None, seats: int = SEATS) -> Outcome:
    """The outcome of one v2 game from its frame's `end` record (anvil/v2/contract, store schema 4), which
    the engine writes with the cause (ADR-0141, decision 9). A frame with no `end` record is a void game.
    A win needs the one winner the unique-winner rule gives; a cap's cause keeps the loop guard's callback
    as `loop:<callback>`."""
    if not end:
        return _void("no_record")
    if seats != SEATS:
        return _void("seats")
    cause = end.get("cause") or ""
    reason = end.get("reason") or ""
    if cause == "win":
        seat = end.get("winner", -1)
        if not isinstance(seat, int) or not 0 <= seat < seats:
            return _void("winner_unreadable")
        return Outcome(WIN, "", seat, tuple(1.0 if s == seat else 0.0 for s in range(seats)))
    if cause == "rules_draw":
        if end.get("winner", -1) != -1:
            return _void("draw_with_winner")
        return Outcome(RULES_DRAW, "", None, (0.5,) * seats)
    if cause == "cap":
        head, _, detail = reason.partition(":")
        if head not in CAP_REASONS:
            return _void(f"unknown_cap:{reason}")
        detail = detail or ((end.get("loop") or {}).get("cb") or "" if head == "loop" else "")
        if f"{head}:{detail}".startswith(PROBE_CAP):
            return _void(f"{head}:{detail}")
        return Outcome(CAP, f"{head}:{detail}" if detail else head, None, (0.0,) * seats)
    if cause == "stop":
        return Outcome(STOP, reason)
    return _void(reason or cause or "no_cause")


def seat_score(row: dict | None, seat: int) -> float | None:
    """One seat's score, or None when the game has none (void, or a stop)."""
    scores = classify(row).scores
    return None if scores is None else scores[seat]


def score_difference(row: dict | None, seat: int) -> float | None:
    """`seat`'s score minus the other seat's: +1, 0 or -1, and 0 at a cap or a rules draw. A head to head's
    share is half of one plus the mean of this."""
    scores = classify(row).scores
    return None if scores is None else scores[seat] - scores[1 - seat]


def tally(rows: Iterable[dict | None]) -> dict:
    """Games by kind, caps by reason and voids by cause: what every report prints beside its figure."""
    kinds: Counter[str] = Counter()
    caps: Counter[str] = Counter()
    voids: Counter[str] = Counter()
    stops: Counter[str] = Counter()
    n = 0
    for row in rows:
        o = classify(row)
        n += 1
        kinds[o.kind] += 1
        if o.kind == CAP:
            caps[o.cause.split(":", 1)[0]] += 1
        elif o.kind == VOID:
            voids[o.cause.split(":", 1)[0]] += 1
        elif o.kind == STOP:
            stops[o.cause] += 1
    return {
        "games": n,
        "scored": kinds[WIN] + kinds[RULES_DRAW] + kinds[CAP],
        "kinds": {k: kinds[k] for k in KINDS},
        "caps": dict(sorted(caps.items())),
        "voids": dict(sorted(voids.items())),
        "stops": dict(sorted(stops.items())),
    }
