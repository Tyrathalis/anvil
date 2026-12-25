"""What a frame gives one seat: its input as `SeatView` makes it, and what the encoder makes of that input."""

from __future__ import annotations

import collections
import io
import json
from pathlib import Path
from typing import Any, Iterator

from anvil.v2 import contract as C
from anvil.v2 import encode, store


def frame_at(row: store.Row) -> list[dict[str, Any]]:
    """A game's records with none of the store's checks: a frame the store refuses is still read and judged."""
    return [json.loads(ln) for ln in io.BytesIO(store.read_raw(row))]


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


# The tables the run's encoded input is read against: those a real read of the run uses (`frames.main` loads them).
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


def whole_games(run: Path) -> Iterator[list[dict[str, Any]]]:
    """The games of a run the self-test stands on: a game the reader refuses is reported by the checks and shows
    nothing of a weakened one."""
    for row in store.rows(run, by_worker=True):
        try:
            records = frame_at(row)
            for s in range(len(records[0]["players"])):
                seat_input(records, s)
        except Exception:  # noqa: BLE001 - `frames` reports it
            continue
        yield records
