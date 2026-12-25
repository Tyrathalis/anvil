"""The bar's lines 18 to 21 of interface version 7 and the writer behind them, read from real frames.

The earlier checks ask whether a seat is shown what it must not see
(`scripts/v2_frame_check.py`). These ask whether what a seat is shown is right
and enough (docs/design/v2-interface.md, "The bar's new lines"). Each is a
rule a frame can break, and `tests/test_v2_bar.py` breaks each one with the
fault of interface version 6 it is for.

- **answers** (line 18): an ask's input does not hold the ask's own answer.
  Two parts. *The mutation*: a set answer's picks put in another order in the
  record, and an answer changed for another legal one, must leave the input of
  that ask, of every ask before it and, for the order, of every ask after it
  as it was. *The screen*: every relation the input has to an option (a card
  the subject attacks, a target of a stack entry, what `about` or `need`
  names, a mark or a number that changed on the card) is counted with whether
  that option was picked, and compared with the options of the same kind that
  do not hold it, so that a habit of the seat is no alarm. A relation that all
  but names the pick over the run fails, unless `EXPLAINED` gives its reason.
  For a yes or a no, what stands at each path is read against the answer. The
  mutation finds a leak the reader makes and the screen one the writer makes.
- **facts** (line 19): every public field of a card in every zone, a player,
  every stack entry and node, and the turn, changed alone or added where it is
  absent, must change the encoded input. `contract/public_facts.yaml` says
  which of the engine's public state each field carries and names what no
  field does; `--engine-source` holds that list to a checkout of the fork.
- **surfaces** (line 20): the asks of the recorded seats and of the served
  seats are compared by surface, a callback with its step. A surface, a form,
  a kind of option, a zone, a field of the ask or a shape of its limits that
  one side shows and the other never does fails, where the other side had
  enough asks, or for a whole surface enough seat-games, to show it. A
  recorded ask counts where its play was replayed and the replay ended alike,
  or where no replay was owed.
- **words** (line 21): every permanent's characteristics can be recovered. A
  permanent with no `ty` stands on its name's row, so it must be no token and
  no copy, its name must have a row and be a card's front face, that face must
  be a permanent, and it must have a power and toughness where the face is a
  creature and at no other time.
- **writer**: the four lines read one frame and believe it. This one holds what
  the writer wrote to another source of the same frame: X, a node's targets
  and what was paid to the seat's answers and the mana that left the pool, a
  stack entry to its cast, tap, damage, counters, attachments and links to
  the engine's events, and written types, colours and keywords to the script.

`--self-test` weakens the writer and the reader in the ways a review of 12-23
found the lines to pass (`WEAK_WRITERS`, `WEAK_READERS`), and fails where one
is not caught. A game that does not read is named, the others are read, and
the command fails.

    uv run python scripts/v2_bar_check.py <run> [<run> ...] [--games N] [--jobs N] [--only answers,facts] [--self-test]

It prints what each line stands on and exits 1 when one fails, 3 when a line
that was asked for had nothing to read. `surfaces` reads the recorded and the
served seats of all the runs given together.
"""

from __future__ import annotations

import argparse
import itertools
import multiprocessing
import re
from pathlib import Path
from typing import Any

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check.answers import answer_mutations, names_the_pick, screen
from anvil.v2.check.bar_self_test import self_test_game, self_test_lines
from anvil.v2.check.facts import (
    GLOB_CHANGES,
    PLAYER_CHANGES,
    STACK_CHANGES,
    card_changes,
    engine_view_state,
    facts_table,
    public_facts,
)
from anvil.v2.check.found import Found, Records
from anvil.v2.check.given import frame_at
from anvil.v2.check.surfaces import surface_counts, surfaces_apart
from anvil.v2.check.words import Faces, characteristics
from anvil.v2.check.writer import writer_facts, writer_misses

LINES = ("answers", "facts", "surfaces", "words", "writer")


def read_game(records: Records, where: str, lines: set[str], tables: encode.Tables | None,
              faces: Faces | None, every: int = 40) -> dict[str, Found]:
    out = {ln: Found() for ln in lines}
    seats = range(len(records[0]["players"]))
    if "answers" in lines:
        assert tables is not None
        f = out["answers"]
        for s in seats:
            bad, n = answer_mutations(records, s, tables)
            f.counts.update(n)
            for b in bad:
                f.note(re.sub(r"\d+", "#", b), f"{where} seat {s}: {b}")
            f.table.update(screen(store.read_seat(store.Frame("", "", 0, records), s).positions))
    if "facts" in lines:
        assert tables is not None
        f = out["facts"]
        bad, tried, places = public_facts(records, tables, every)
        f.table.update(tried)
        f.counts.update(places)
        for b in bad:
            f.note(re.sub(r"\d+", "#", b), f"{where}: {b}")
    if "surfaces" in lines:
        out["surfaces"].table.update(surface_counts(records))
        for p in records[0]["players"]:
            out["surfaces"].counts["recorded" if p.get("ans") == "stock" else "served"] += 1
    if "words" in lines:
        assert faces is not None
        f = out["words"]
        found, n = characteristics(records, faces)
        f.counts.update(n)
        for kind, b in found:
            f.note(kind, f"{where}: {b}")
    if "writer" in lines:
        f = out["writer"]
        found, n = writer_facts(records, faces)
        f.table.update(n)
        for kind, b in found:
            f.note(kind, f"{where}: {b}")
    return out


def verdicts(found: dict[str, Found]) -> tuple[dict[str, list[str]], list[str]]:
    """Each line's failures, and the lines that had nothing to read."""
    out: dict[str, list[str]] = {}
    empty = []
    for ln, f in found.items():
        out[ln] = writer_misses(f) if ln == "writer" else [
            f"{n:7}  {k}   first: {f.where[k]}" for k, n in f.bad.most_common()]
        if ln == "answers":
            out[ln] += names_the_pick(f.table)[0]
        if ln == "facts":
            out[ln] += [f"{x} was never changed" for x in sorted(
                {*card_changes(2, 0), *PLAYER_CHANGES, *GLOB_CHANGES, *STACK_CHANGES} - set(f.table))] if f.table else []
        if ln == "surfaces":
            if not (f.counts["recorded"] and f.counts["served"]):
                empty.append(ln)
                continue
            out[ln] += surfaces_apart(f.table, dict(f.counts))
        if not f.table and not f.counts:
            empty.append(ln)
    return out, empty


_STATE: dict[str, Any] = {}


def _begin(a: argparse.Namespace) -> None:
    lines = set(a.only.split(","))
    _STATE.update(lines=lines, every=a.every,
                  tables=encode.Tables.load(a.cards, a.abilities) if a.self_test or lines & {"answers", "facts"} else None,
                  faces=Faces.load(a.cards) if a.self_test or lines & {"words", "writer"} else None)


def _read(job: tuple[store.Row, bool]) -> tuple[dict[str, Found] | None, dict[str, Found], str | None]:
    """The lines of one game, what the self-test finds in it where the job asks for that, and why the game did not
    read, where it did not."""
    row, weaken = job
    where = f"{row.run}/{row.worker} g{row.g}"
    try:
        records = frame_at(row)
        found = read_game(records, where, _STATE["lines"], _STATE["tables"], _STATE["faces"], _STATE["every"])
        return found, self_test_game(records, where, _STATE["tables"], _STATE["faces"]) if weaken else {}, None
    except Exception as e:  # noqa: BLE001 - one bad game is a fault of that game, and the runs are read on
        return None, {}, f"{where}: {type(e).__name__}: {str(e)[:200]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("runs", type=Path, nargs="*")
    ap.add_argument("--only", default=",".join(LINES), help="the lines to read, by name")
    ap.add_argument("--games", type=int, default=0, help="the first games of each run")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--every", type=int, default=40, help="facts: one ask in this many of each seat")
    ap.add_argument("--cards", default=encode.CARDS, help="the card table of the runs' pool")
    ap.add_argument("--abilities", default=encode.ABILITIES)
    ap.add_argument("--engine-source", type=Path, help="a checkout of the fork: hold the engine's list to it")
    ap.add_argument("--self-test", action="store_true",
                    help="weaken the writer and the reader on the first games of each run, and fail the command "
                         "where a line passes one of them")
    ap.add_argument("--self-test-games", type=int, default=8, help="the games of each run the self-test reads")
    a = ap.parse_args()
    if set(a.only.split(",")) - set(LINES):
        ap.error(f"the lines are {', '.join(LINES)}")
    failed = False
    if a.engine_source:
        have = (C.HERE / "engine_view_state.txt").read_text().split()
        now = engine_view_state(a.engine_source)
        for x in sorted(set(now) ^ set(have)):
            print(f"the engine's list: {x} is {'new' if x in now else 'gone'} in {a.engine_source}")
            failed = True
        print(f"the engine's list holds {len(now)} names; "
              f"{sum(str((v or {}).get('not', '')).startswith('gap') for part in facts_table().values() for v in part.values() if isinstance(v, dict))} "
              "public facts reach no field (contract/public_facts.yaml)")
    if not a.runs:
        return 1 if failed else 0 if a.engine_source else 3
    jobs = [(row, a.self_test and i < a.self_test_games) for run in a.runs
            for i, row in enumerate(itertools.islice(store.rows(run, by_worker=True), a.games or None))]
    found = {ln: Found() for ln in a.only.split(",")}
    weak: dict[str, Found] = {}
    unread = []
    if a.jobs <= 1:
        _begin(a)
        results: Any = map(_read, jobs)
    else:
        pool = multiprocessing.get_context("spawn").Pool(a.jobs, _begin, (a,))
        results = pool.imap(_read, jobs)
    for one, tested, why in results:
        if why is not None:
            unread.append(why)
        for ln, f in (one or {}).items():
            found[ln].add(f)
        for name, f in tested.items():
            weak.setdefault(name, Found()).add(f)
    out, empty = verdicts(found)
    print(f"{len(jobs)} games" + (f", {len(unread)} of them NOT READ" if unread else ""))
    for x in unread:
        print("    not read:", x)
    if a.self_test:
        lines = self_test_lines(weak)
        for ln, ok in lines:
            print("self-test:", ln[:300])
        held = sum(ok for _, ok in lines)
        print(f"self-test: {held} of {len(lines)} hold" + ("" if lines else ": IT DID NOT RUN"))
        failed = failed or not lines or held < len(lines)
    for ln, f in found.items():
        print(f"{ln}: " + ("NOTHING TO READ" if ln in empty else "FAILS" if out[ln] else "holds")
              + f"; {dict(f.counts) if f.counts else sum(f.table.values())}")
        for x in out[ln]:
            print("   ", x)
        if ln == "answers":
            for x in names_the_pick(f.table)[1]:
                print("    explained:", x)
        if ln == "surfaces" and ln not in empty:
            unsettled: list[str] = []
            surfaces_apart(f.table, dict(f.counts), open_=unsettled)
            for x in unsettled:
                print("    not settled:", x)
    return 1 if failed or unread or any(out.values()) else 3 if empty else 0
