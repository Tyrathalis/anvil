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
the ways listed in `weak_readers` and reports whether the swap, or for one of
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
import functools
import itertools
import json
import multiprocessing
import re
from pathlib import Path
from typing import Any, Iterator

import jsonschema
import jsonschema.exceptions
import torch

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check import given, swap
from anvil.v2.check.frames_self_test import (
    FIXTURE_ONLY,
    SELF_TEST_GAMES,
    label_of,
    self_test_failed,
    whole_self_test,
)
from anvil.v2.check.given import encoded_input, frame_at, seat_input, whole_games
from anvil.v2.check.rules import (
    consistency,
    disclosure,
    input_scan,
    knowledge,
    named_moves,
    places,
    public_changes,
    writer_rules,
)
from anvil.v2.check.swap import hides_from, remake, swap_seat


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
def validators() -> dict[str, Any]:
    """One validator for each record kind, so an error names the field and not the whole record."""
    whole = C.store_schema()
    return {k: jsonschema.Draft202012Validator({"$schema": whole["$schema"], "$ref": f"#/$defs/{k}", "$defs": whole["$defs"]})
            for k in ("game", "dec", "ret", "ev", "mark", "end")}


def check_game(a: argparse.Namespace, n: int, worker: str, g: int, records: list[dict[str, Any]]) -> Tally:
    """Every check of one game, the run's `n`th from 1."""
    t = Tally(a.show)
    by_kind = validators()
    where = f"{worker} g{g}"
    t.totals["records"] += len(records)
    t.pools[str(records[0].get("pool"))] += 1
    for r in records:
        t.totals[r["k"]] += 1
        if r["k"] == "dec":
            t.by_cb[(r["cb"], r.get("step", ""), "forced" if r.get("forced") else r.get("skip", "ask"))] += 1
        if not a.no_schema:
            err = jsonschema.exceptions.best_match(by_kind[r["k"]].iter_errors(r)) if r.get("k") in by_kind else None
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
            moved = {vary for vary in swap.VARIES[1:] for key, _ in problems if key.endswith(f"the hidden {vary}")}
            if len(moved) == len(problems):     # the base remake moved nothing: the variants were tried
                t.totals["swap_ok"] += 1
                for vary in swap.VARIES[1:]:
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
    torch.set_num_threads(1)
    if not a.no_swap:
        given.TABLES = encode.Tables.load(a.cards, a.abilities)


def _read(job: tuple[argparse.Namespace, int, store.Row]) -> Tally:
    a, n, row = job
    try:
        return check_game(a, n, row.worker, row.g, frame_at(row))
    except Exception as e:  # noqa: BLE001 - one bad game is a fault of that game, and the run is read on
        t = Tally(a.show)
        t.note(f"the game was not read: {type(e).__name__}: {re.sub(r'[0-9]+', '#', str(e))[:120]}",
               f"{row.worker} g{row.g}: {str(e)[:200]}")
        return t


def tallies(a: argparse.Namespace) -> Iterator[Tally]:
    """The tally of each game of the run, in the run's order, over `--jobs` processes."""
    jobs = [(a, n, row) for n, row in enumerate(store.rows(a.run, by_worker=True), 1) if not a.games or n <= a.games]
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
    ap.add_argument("--cards", default=encode.CARDS,
                    help="the card table the encoded input is read against: the one a trainer or a server of "
                         "this run's pool reads (the stem of its .json)")
    ap.add_argument("--abilities", default=encode.ABILITIES, help="the ability table, the same way")
    ap.add_argument("--jobs", type=int, default=1,
                    help="processes that read the games; what is found and printed is the same for any number")
    a = ap.parse_args()

    if not a.no_swap:
        # The swap compares what the encoder makes of a seat's input, and the encoder reads names and ability
        # keys against the tables: with none, no name meets a row and the table branch is never compared.
        try:
            given.TABLES = encode.Tables.load(a.cards, a.abilities)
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
