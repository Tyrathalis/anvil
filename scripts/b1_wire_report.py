"""The reads of the wire client's proof (M14 Build 1, registry O-096; the bar is in the running record, 12-19).

    frames A B            two runs' frames, game by game: the same bytes but for the generating network's
                          name and the game's wall time (with `--wall-time-only`, but for the wall time
                          alone), or else what differs, by record
    received RUN DUMP     the records a server received (scripts/v2_serve.py --dump) against the run's frames
    replayed COUNTERS     a replay server's own count of what it was sent
    voids RUN             an arm whose server was stopped under its workers
    open RUN              the asks with no answer row, each the ask a void game was lost in, and the frame
                          checker's output on the run, which names no problem
    asks RUN              the asks of the model's seat by callback and step, with who answered them, and the
                          end records' counters of what the heuristic still answers there
    fit STATE             the tasks a committed iteration's fit record serves
    faults RUN COUNTERS   the fork's fault counters against the server's, game by game, and the void games
                          against the losses the server's schedule made

`--require` exits 3 when the read's bar is missed. Frames are read as bytes: the wire's rule is that the server
holds what the fork wrote, so nothing here parses a record before it has compared it.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

import zstandard


def raw_frames(run: Path) -> Iterator[tuple[int, list[bytes]]]:
    """Each game of a run as its frame's lines, undecoded."""
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        with open(idx_path.with_name("v2.zst"), "rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                yield row["g"], raw.splitlines(keepends=True)


def worker_of(run: Path) -> dict[int, str]:
    """The worker invocation that wrote each game's frame."""
    out: dict[int, str] = {}
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        for line in idx_path.read_text().splitlines():
            out[json.loads(line)["g"]] = idx_path.parent.name
    return out


def by_game(run: Path) -> dict[int, list[bytes]]:
    out: dict[int, list[bytes]] = {}
    for g, lines in raw_frames(run):
        if g in out:
            raise SystemExit(f"{run}: game {g} has two frames")
        out[g] = lines
    return out


def level(line: bytes, ignore: set[str], wall_only: bool = False) -> bytes:
    """A record with what two runs of one game may differ in taken out: the jar's commit and the name the
    game's record gives a seat's generating network (`fork_commit`, `ckpt`), the wall time of the end record
    (`ms`), and what `ignore` names. With `wall_only` the wall time alone is taken out and every other byte
    of the frame is compared: a frame is a function of its game, whatever its worker played before it."""
    if not line.startswith((b'{"k":"game"', b'{"k":"end"', b'{"k": "game"', b'{"k": "end"')):
        return line
    r = json.loads(line)
    if r.get("k") == "game":
        if wall_only:
            return line
        r.pop("fork_commit", None)
        for p in r.get("players", []):
            p.pop("ckpt", None)
    elif r.get("k") == "end":
        r.pop("ms", None)
        if "faults" in ignore:
            r.pop("faults", None)
        if "counts" in ignore:
            r.pop("n", None)
    else:
        return line
    return json.dumps(r, separators=(",", ":"), sort_keys=True).encode() + b"\n"


def play(lines: list[bytes]) -> list[Any]:
    """What was asked and answered, and how the game ended: the play of a frame without what its seats know."""
    out: list[Any] = []
    for ln in lines:
        r = json.loads(ln)
        if r["k"] == "dec":
            out.append(("dec", r["s"], r["p"], r["cb"], r.get("step"), r["form"], len(r.get("opts", [])),
                        r.get("lo"), r.get("hi"), r.get("skip"), r.get("forced")))
        elif r["k"] == "ret":
            out.append(("ret", r["s"], r["by"], json.dumps(r.get("ans"), sort_keys=True)))
        elif r["k"] == "mark":
            # a redo names a call and the other marks an action
            out.append(("mark", r["m"], r.get("act"), r.get("call"), r.get("why")))
        elif r["k"] == "end":
            # the end record less the wall time, the counters and the fault list: how the game ended
            out.append(("end", json.dumps({k: v for k, v in r.items() if k not in ("ms", "n", "faults")},
                                          sort_keys=True)))
    return out


def cmd_frames(a: argparse.Namespace) -> int:
    ignore = set(a.ignore.split(",")) if a.ignore else set()
    fa, fb = by_game(Path(a.a)), by_game(Path(a.b))
    games = sorted(set(fa) | set(fb))
    same = other_play = 0
    only: Counter = Counter()
    kinds: Counter = Counter()
    differing: list[int] = []
    void = 0
    for g in games:
        if g not in fa or g not in fb:
            only["A" if g in fa else "B"] += 1
            continue
        if a.skip_void and (void_of(fa[g]) or void_of(fb[g])):
            void += 1
            continue
        la = [level(x, ignore, a.wall_time_only) for x in fa[g]]
        lb = [level(x, ignore, a.wall_time_only) for x in fb[g]]
        if la == lb:
            same += 1
            continue
        differing.append(g)
        if play(fa[g]) != play(fb[g]):
            other_play += 1
        ca, cb = Counter(la), Counter(lb)
        for side, extra in (("A", ca - cb), ("B", cb - ca)):
            for line, n in extra.items():
                r = json.loads(line)
                kinds[f"only in {side}: {r['k']}" + (f" {r['kind']}" if r["k"] == "ev" else "")] += n
    both = len(games) - sum(only.values()) - void
    print(f"frames: {same}/{both} games the same in every record"
          + (f" (ignoring {sorted(ignore)})" if ignore else "")
          + (" but its wall time" if a.wall_time_only else "")
          + (f"; {void} games void in one run are left out" if a.skip_void else ""))
    if only:
        print(f"  games in one run alone: {dict(only)}")
    if differing:
        print(f"  {len(differing)} games differ: {differing[:40]}{' ...' if len(differing) > 40 else ''}")
        print(f"  of them {other_play} differ in play (an ask, an answer, a mark or the end)")
        for k, n in sorted(kinds.items()):
            print(f"    {k}: {n}")
    ok = not only and (same == both if not a.same_play else other_play == 0)
    if a.require and not ok:
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_received(a: argparse.Namespace) -> int:
    """The server's own copy of each game against the game's frame. A game that is not void is the frame byte
    for byte. A void game's session ended inside it, so the server holds what it had read when the stream
    ended (`<game>.partial`), and that is the start of the frame, byte for byte; a server that was stopped
    wrote none. A game that is not void and has no whole copy is one whose close the server did not get: the
    worker counts a close that had no reply and the game stands. `--closes-lost` allows that many, for an
    arm whose server is stopped under its workers. A game the server read no further after the fault `record`
    is kept as what it held (`<game>.dead`), the start of the frame byte for byte, and its close was answered
    with that count (interface version 6, point 13)."""
    frames = by_game(Path(a.run))
    dump = Path(a.dump)
    same = part = lost = dead = 0
    bad: list[str] = []
    voids = 0
    unheld = set()
    if a.counters:
        unheld = {int(t["g"][1:]) for t in json.loads(Path(a.counters).read_text())["games"] if t.get("refused")}
    for g, lines in sorted(frames.items()):
        whole = sorted(dump.glob(f"*-g{g}.jsonl"))
        frame = b"".join(lines)
        if g in unheld:
            continue                    # a game the server did not hold has no copy there
        if void_of(lines) == "wire_void":
            voids += 1
            if whole:
                bad.append(f"game {g} is void and the server holds it as closed")
            for held in sorted(dump.glob(f"*-g{g}.partial")):
                if frame.startswith(held.read_bytes()):
                    part += 1
                else:
                    bad.append(f"game {g}: what the server held of the void game is not the start of its frame")
            continue
        held_dead = sorted(dump.glob(f"*-g{g}.dead"))
        if held_dead:
            dead += 1
            if whole:
                bad.append(f"game {g}: the server read it no further and holds it as closed")
            if not frame.startswith(held_dead[-1].read_bytes()) or len(held_dead[-1].read_bytes()) >= len(frame):
                bad.append(f"game {g}: what the server held of the game it read no further is not a start of its frame")
            continue
        if not whole and sorted(dump.glob(f"*-g{g}.partial")):
            held = sorted(dump.glob(f"*-g{g}.partial"))[-1].read_bytes()
            lost += 1
            if not frame.startswith(held):
                bad.append(f"game {g}: what the server held of the game is not the start of its frame")
            continue
        if len(whole) != 1:
            if not whole:
                lost += 1
            else:
                bad.append(f"game {g}: {len(whole)} whole copies")
            continue
        if whole[0].read_bytes() == frame:
            same += 1
        else:
            bad.append(f"game {g}: the server's records are not the frame's")
    print(f"received: {same}/{len(frames) - voids - dead - len(unheld & set(frames))} games whose frame the server "
          f"holds byte for byte" + (f" ({len(unheld)} it did not hold are set aside)" if unheld else "") + "; "
          f"{lost} games stand whose close the server did not get; of {voids} void games the server kept "
          f"{part} starts, each the start of its frame; {dead} games it read no further after the fault `record`")
    if lost > a.closes_lost:
        bad.append(f"{lost} games that are not void have no whole copy at the server, and {a.closes_lost} are allowed")
    for b in bad[:20]:
        print("  MISSED: " + b)
    if a.require and bad:
        print("RESULT: the bar is missed")
        return 3
    return 0


def void_of(lines: list[bytes]) -> str | None:
    """Why a game's frame is of a void game; None where it is not."""
    end = json.loads(lines[-1]) if lines else {}
    if end.get("k") != "end":
        return "no end record"
    return str(end.get("reason")) if end["cause"] == "crash" else None


def capped_in_an_ask(lines: list[bytes]) -> bool:
    """Whether a game was capped for a loop. The cap falls inside the callback it counts (interface version 6,
    point 7) and shuts the frame, so the last ask of such a game may stand with no answer, as in the contract."""
    end = json.loads(lines[-1]) if lines else {}
    return end.get("cause") == "cap" and str(end.get("reason", "")).startswith("loop")


# what each loss of the schedule reads as at the worker (`wire_void:<kind>` in the end record's counters)
LOSS_READS_AS = {"hang": {"deadline"}, "late": {"deadline"}, "drop": {"stream", "send"}, "desync": {"desync"},
                 "cursor": {"cursor"}, "open": {"stream", "send"}}


def cmd_faults(a: argparse.Namespace) -> int:
    """The fork's fault counters against the server's, game by game (contracts 2.2.8). `counters` is the
    server's file (`scripts/v2_serve.py --counters`): for each game the faults it sent, by callback and reason,
    and the loss it put in an answer's place, where it put one.

    A game is void exactly where the server's schedule lost it: as `wire_void`, of the kind that loss reads as
    at a worker, and at the ask the schedule names, which is the game's last ask and has no answer (a stream
    dropped at a game's opening loses the game's first ask). `--lost N` allows N more void games, for an arm
    whose server is stopped under its workers. In every other game the two counts are the same but for two
    reasons. `reask_exhausted` is the worker's own and no server sends it. After a server's `record` the
    worker sends the game's asks no further and raises `record` for each itself, so the server sent one and
    every ask the answerer was put after it is a row stamped `record`, to the game's end.

    Every fault has a row: for each callback and reason the fork counts, at least as many answers stamped
    `fault` with that reason (a declaration's fault is stamped on the faulted step, which holds no answer,
    and on each row of the stock declaration that takes its place), but for the faults the fork counts as
    `rowless:<callback>`, an ask the frame cannot hold or one with no answer to give, which are `record` and
    have no row by design. No row is stamped with a reason the fork does not count for its callback. Both
    hold in a void game too, up to the ask it was lost in. The count of rows that hold no answer is printed.

    The read also says where the faults and the losses fell: by the ask's form, inside an action (an ask the
    engine put while it played the seat's choice), and inside an action the engine then refused, which the
    undo took back. `--need` names what the arm must hold: a reason, `void:<kind>`, `form:<form>`, `inner`
    (a fault inside an action), `inner-undone`, `void-inner`, `unheld` (a game the server did not hold, whose
    every ask is then the fault `record` and which is not void)."""
    served = json.loads(Path(a.counters).read_text())
    tallies: dict[int, dict] = {}
    bad: list[str] = []
    for t in served["games"]:
        g = int(t["g"][1:])
        if g in tallies:
            bad.append(f"game {g} was opened on two streams")
        tallies[g] = t
    fork_all: Counter = Counter()
    server_all: Counter = Counter()
    rows = bare = 0
    voids: Counter = Counter()
    scheduled: Counter = Counter()
    where: Counter = Counter()
    unscheduled = 0
    frames = by_game(Path(a.run))

    def rows_of(g: int, recs: list[dict], dec: dict) -> None:
        """The faults the fork counts against the rows stamped with them, both ways."""
        fork = Counter({(f["cb"], f["why"]): f["n"] for f in recs[-1]["faults"]})
        rowless = Counter({(k[8:], "record"): n for k, n in recs[-1]["n"].items() if k.startswith("rowless:")})
        stamped = Counter((dec[r["s"]]["cb"], r["why"]) for r in recs if r["k"] == "ret" and r["by"] == "fault")
        answered = {r["s"] for r in recs if r["k"] == "ret"}
        if dec and max(dec) not in answered and recs[-1].get("cause") == "cap" \
                and str(recs[-1].get("reason", "")).startswith("loop"):
            # the heuristic was answering the last ask for a fault when the loop's cap shut the frame
            rowless[(dec[max(dec)]["cb"], "record")] += 1
        for key, n in fork.items():
            if stamped[key] < n - rowless[key]:
                bad.append(f"game {g}, {key[0]} {key[1]}: {n} faults, {rowless[key]} of them with no row, and "
                           f"{stamped[key]} rows stamped with them")
        for key, n in stamped.items():
            if not fork[key]:
                bad.append(f"game {g}, {key[0]} {key[1]}: {n} rows stamped with a fault the fork does not count")

    for g, lines in sorted(frames.items()):
        tally = tallies.get(g, {"faults": [], "void": None})
        how, _, at = (tally["void"] or "").partition("@")
        if how:
            scheduled[how] += 1
        void = void_of(lines)
        recs = [json.loads(x) for x in lines]
        dec = {r["s"]: r for r in recs if r["k"] == "dec"}
        undone = {r["act"] for r in recs if r["k"] == "mark" and r["m"] == "undo"}
        if void is not None:
            voids[void] += 1
            if void != "wire_void":
                bad.append(f"game {g} is void as {void}")
            elif not how:
                unscheduled += 1
            else:
                kinds = {k[10:] for k in recs[-1]["n"] if k.startswith("wire_void:")}
                if not kinds or not kinds <= LOSS_READS_AS[how]:
                    bad.append(f"game {g}: the schedule's {tally['void']} reads at the worker as {sorted(kinds)}")
                answered = {r["s"] for r in recs if r["k"] == "ret"}
                last = max(dec) if dec else -1
                if last in answered:
                    bad.append(f"game {g} is void and its last ask has an answer")
                elif how != "open" and last != int(at):
                    bad.append(f"game {g}: the schedule lost ask {at} and the game's last ask is {last}")
                elif how == "open" and any(dec[x]["p"] == 0 and x in answered and not dec[x].get("forced")
                                           and not dec[x].get("skip") for x in dec):
                    bad.append(f"game {g}: its stream was dropped at its opening and an ask of it was answered")
                if last in dec and dec[last].get("ai", 0) > 0:
                    where["void-inner"] += 1
                    if dec[last].get("act") in undone:
                        where["void-inner-undone"] += 1
            if recs[-1].get("k") == "end":
                rows_of(g, recs, dec)
            continue
        if how:
            bad.append(f"game {g}: the server put {tally['void']} in an answer's place and the game is not void")
            continue
        fork = Counter({(f["cb"], f["why"]): f["n"] for f in recs[-1]["faults"]})
        server = Counter({(f["cb"], f["why"]): f["n"] for f in tally["faults"]})
        fork_all.update(fork)
        server_all.update(server)
        faulted = [r for r in recs if r["k"] == "ret" and r["by"] == "fault"]
        rows += len(faulted)
        bare += sum("ans" not in r for r in faulted)
        for r in faulted:
            d = dec[r["s"]]
            where["form:" + d["form"]] += 1
            if d.get("ai", 0) > 0:
                where["inner"] += 1
                if d.get("act") in undone:
                    where["inner-undone"] += 1
        rows_of(g, recs, dec)
        sent = sum(n for (_, why), n in server.items() if why == "record")
        put = [r for r in recs if r["k"] == "ret" and r["by"] in ("model", "fault")]
        first = next((i for i, r in enumerate(put) if r["by"] == "fault" and r["why"] == "record"), None)
        if (first is None) != (sent == 0) or sent > 1:
            bad.append(f"game {g}: the server sent {sent} faults `record` and the frame "
                       + ("has none" if first is None else "has one"))
        elif first is not None and any(r["by"] != "fault" or r["why"] != "record" for r in put[first:]):
            bad.append(f"game {g}: an ask after the server's `record` is not a row stamped `record`")
        if tally.get("refused"):
            where["unheld"] += 1
            if first != 0:
                bad.append(f"game {g}: the server did not hold it and its first ask is not a row stamped `record`")
        for key in sorted(set(fork) | set(server)):
            cb, why = key
            if why in ("reask_exhausted", "record"):
                continue
            if fork[key] != server[key]:
                bad.append(f"game {g}, {cb} {why}: the fork counts {fork[key]} and the server {server[key]}")
    if unscheduled > a.lost:
        bad.append(f"{unscheduled} games are void that no schedule voided, and {a.lost} are allowed")
    if len(frames) != a.games:
        bad.append(f"{len(frames)} games have a frame, not {a.games}")

    def by_why(c: Counter) -> dict[str, int]:
        out: Counter = Counter()
        for (_, why), n in c.items():
            out[why] += n
        return dict(sorted(out.items()))

    print(f"faults: {len(frames)} games, {len(frames) - sum(voids.values())} of them not void")
    print(f"  the fork counts {sum(fork_all.values())}: {by_why(fork_all)}")
    print(f"  the server sent {sum(server_all.values())}: {by_why(server_all)}")
    print(f"  rows stamped fault: {rows}, of them {bare} that hold no answer; where they fell: "
          f"{dict(sorted(where.items()))}")
    print(f"  void games {sum(voids.values())}: {dict(voids)}; the schedule lost {sum(scheduled.values())} "
          f"({dict(sorted(scheduled.items()))}); {unscheduled} more are void")
    for need in a.need.split(",") if a.need else []:
        if need.startswith("void:"):
            have = scheduled.get(need[5:], 0)
        elif need in where or need.startswith(("form:", "inner", "void-inner", "unheld")):
            have = where.get(need, 0)
        else:
            have = by_why(fork_all).get(need, 0)
        if not have:
            bad.append(f"the arm holds no {need}")
    for b in bad[:60]:
        print("  MISSED: " + b)
    if a.require and bad:
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_replayed(a: argparse.Namespace) -> int:
    """The replay server's own count: every game opened, every ask the recorded frame's bytes, every game
    closed on the recorded frame's last records, and nothing else."""
    c = json.loads(Path(a.counters).read_text())
    r = c["server"]["replay"]
    faults = sum(f["n"] for g in c["games"] for f in g["faults"])
    print(f"replayed: {r}; games served {len(c['games'])}, faults sent {faults}, "
          f"abandoned {c['abandoned']}, errors {c['errors']}")
    ok = (r.get("opened") == a.games and r.get("closed_the_same") == a.games and r.get("answered", 0) > 0
          and set(r) == {"opened", "answered", "closed_the_same"} and not faults and not c["abandoned"]
          and not c["errors"])
    if a.require and not ok:
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_voids(a: argparse.Namespace) -> int:
    """An arm whose server is stopped under its workers `--stops` times: every game is whole or void as
    `wire_void`, at least one is void, no worker's invocation has more void games than there were stops (a
    stop costs a worker the game it was in and no other), and no more are void than `--most`. The workers'
    own count of closes they could not send is printed."""
    run = Path(a.run)
    frames = by_game(run)
    inv = worker_of(run)
    voids = Counter(v for v in (void_of(x) for x in frames.values()) if v)
    per = Counter(inv[g] for g, x in frames.items() if void_of(x))
    worst = max(per.values(), default=0)
    closes = 0
    for log in run.glob("workers/*/out.log"):
        for found in re.finditer(r"^v2_wire .*?(\d+) closes not sent", log.read_text(errors="replace"), re.M):
            closes += int(found.group(1))
    print(f"voids: {len(frames)} games, void {dict(voids)}; the most in one invocation {worst}, in "
          f"{len(per)} invocations; closes the workers could not send: {closes}")
    ok = (len(frames) == a.games and set(voids) == {"wire_void"} and 1 <= voids["wire_void"] <= a.most
          and worst <= a.stops)
    if a.require and not ok:
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_open(a: argparse.Namespace) -> int:
    """The asks of a run that have no answer row. Every ask of a frame has an answer, a fault's among them,
    but the one a game that ended by a stop or a crash stopped at. So each ask with no answer is the last ask
    of a game that is void as `wire_void` or that was capped for a loop, a game has one at the most, and there is
    no other.

    `--checker` is the frame checker's output on the run: it names no problem. The checker's own rule allows
    the one open ask of a void game and nothing else, so this read and the checker hold the same line from
    two sides."""
    kinds: Counter = Counter()
    bad: list[str] = []
    frames = by_game(Path(a.run))
    for g, lines in sorted(frames.items()):
        recs = [json.loads(x) for x in lines]
        answered = {r["s"] for r in recs if r["k"] == "ret"}
        decs = [r for r in recs if r["k"] == "dec"]
        void = void_of(lines)
        for i, r in enumerate(decs):
            if r["s"] in answered:
                continue
            if i == len(decs) - 1 and void == "wire_void":
                kinds["the ask a void game was lost in"] += 1
            elif i == len(decs) - 1 and capped_in_an_ask(lines):
                kinds["the ask a loop was capped in"] += 1
            else:
                kinds["another"] += 1
                bad.append(f"game {g}: ask {r['s']} ({r['cb']}) has no answer"
                           + ("" if void is None else f" and the game is void as {void}"))
    voids = sum(void_of(x) is not None for x in frames.values())
    print(f"open asks: {dict(kinds)}; void games {voids}")
    if a.checker:
        text = Path(a.checker).read_text()
        found = re.search(r"^problems: (\d+) of (\d+) kinds", text, re.M)
        if found:
            bad.append(f"the frame checker reports {found.group(1)} problems of {found.group(2)} kinds")
        elif not re.search(r"^no problem found", text, re.M):
            bad.append("the frame checker's output names neither its problems nor their absence")
        else:
            print("the frame checker: no problem found")
    for b in bad[:40]:
        print("  MISSED: " + b)
    if a.require and bad:
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_closures(a: argparse.Namespace) -> int:
    """What a refusal closes on the model's seat (interface version 6, point 1; the bar's line on the served arm).
    A refused action that closes its option whole is at least the third refusal of that option since the seat last
    passed or an action last stood, and no option is refused a fourth time in one such stretch. No answer that
    stood on an ask is one the ask carried as excluded (`out`). It reads the records and calls nothing of the
    contract, so that it is a witness apart from the frame checker."""
    kinds: Counter = Counter()
    bad: list[str] = []
    frames = by_game(Path(a.run))
    for g, lines in sorted(frames.items()):
        dec: dict[int, dict[str, Any]] = {}
        option: dict[int, str] = {}         # an action's option, by the priority ask that chose it
        refused: Counter = Counter()        # the refusals of an option in this stretch
        for r in map(json.loads, lines):
            if r["k"] == "dec":
                dec[r["s"]] = {k: r.get(k) for k in ("cb", "form", "act", "p", "opts", "out")}
            elif r["k"] == "ret" and r["s"] in dec:
                d = dec.pop(r["s"])
                ans = r.get("ans") or {}
                got = ans.get("num") if d["form"] == "number" else sorted(ans.get("picks", []))
                if d["out"]:
                    kinds["asks with an excluded answer"] += 1
                    if r["by"] == "model" and got in (d["out"] if d["form"] == "number" else [sorted(o) for o in d["out"]]):
                        bad.append(f"game {g}: ask {r['s']} is answered {got}, which it carried as excluded")
                if d["cb"].startswith("chooseSpellAbilityToPlay(") and ans.get("picks"):
                    pick = d["opts"][ans["picks"][0]]
                    if pick["id"].get("lit"):
                        refused = Counter({k: n for k, n in refused.items() if k[0] != d["p"]})
                    elif d["act"] is not None:
                        option[d["act"]] = json.dumps([pick["id"], pick.get("occ")], sort_keys=True)
            elif r["k"] == "mark" and r["m"] == "commit":
                refused.clear()
            elif r["k"] == "mark" and r["m"] == "undo" and r.get("act") in option:
                key = (r["p"], option[r["act"]])
                refused[key] += 1
                kinds["refused, closed " + str(r.get("closed", "not"))] += 1
                if r.get("closed") == "whole" and refused[key] < 3:
                    bad.append(f"game {g}: action {r['act']} closes its option whole at refusal {refused[key]}")
                if refused[key] > 3:
                    bad.append(f"game {g}: action {r['act']} is refusal {refused[key]} of one option")
    print(f"closures: {len(frames)} games, {dict(sorted(kinds.items()))}")
    for b in bad[:40]:
        print("  MISSED: " + b)
    if not kinds["refused, closed whole"] or not kinds["asks with an excluded answer"]:
        bad.append("nothing to read")
        print("  MISSED: no option closed whole, or no ask carried an excluded answer: the read shows nothing")
    if a.require and bad:
        print("RESULT: the bar is missed")
        return 3
    return 0


# the end records' counters the asks read prints beside the heuristic's (`stock:`), by their prefixes
COUNTED = ("pay_", "cannot_pay:", "x_", "whole_refused:", "cost_declined:", "number_cut:", "unrepresented:")


def cmd_asks(a: argparse.Namespace) -> int:
    """The asks of the model's seat, by callback and step, with who answered each: the model, nobody (a forced
    ask or a skipped one), a fault, or another answerer (the heuristic, a handover, coverage). The model's
    seats are those the game record gives the answerer `model`. `--need` names asks the frames must hold with
    an answer of the model's, each as `<callback>:<step>`, where a step left empty takes every step of the
    callback and a step that ends in `*` every step that starts so.

    Then the end records' counters. Every counter that starts `stock:` is a callback the heuristic answered
    on v2's seat, printed with its count: under `--require` each must be one `--stock-allowed` names, by the
    callback's name before its parameters. The counters of the payment, of an X, of the calls refused whole,
    of the cost parts declined, of the numbers cut and of the answers an ask could not hold are printed
    beside them and are not barred."""
    table: dict[tuple[str, str], Counter] = {}
    counters: Counter = Counter()
    pools: Counter = Counter()
    games = seats = 0
    for _, lines in raw_frames(Path(a.run)):
        recs = [json.loads(x) for x in lines]
        games += 1
        pools[str(recs[0].get("pool"))] += 1
        mine = {i for i, p in enumerate(recs[0].get("players", [])) if p.get("ans") == "model"}
        seats += len(mine)
        dec = {r["s"]: r for r in recs if r["k"] == "dec" and r["p"] in mine}
        answered = set()
        for r in recs:
            if r["k"] != "ret" or r["s"] not in dec:
                continue
            answered.add(r["s"])
            d = dec[r["s"]]
            who = r["by"] if r["by"] in ("model", "forced", "fault") else "other"
            table.setdefault((d["cb"].split("(")[0], d.get("step", "")), Counter())[who] += 1
        for s_, d in dec.items():
            if s_ not in answered:
                table.setdefault((d["cb"].split("(")[0], d.get("step", "")), Counter())["open"] += 1
        if recs[-1].get("k") == "end":
            counters.update(recs[-1].get("n", {}))
    cols = ("model", "forced", "fault")
    total = sum(sum(c.values()) for c in table.values())
    print(f"asks of the model's seat: {total} in {games} games ({total / max(seats, 1):.1f} a seat-game); "
          f"the games' pool: {dict(pools)}")
    print(f"  {'callback and step':52}{'asks':>8}{'a game':>8}" + "".join(f"{c:>8}" for c in cols)
          + "".join(f"{c:>8}" for c in cols))
    for (cb, step), c in sorted(table.items(), key=lambda t: (-sum(t[1].values()), t[0])):
        n = sum(c.values())
        print(f"  {cb + (':' + step if step else ''):52}{n:>8}{n / max(games, 1):>8.2f}"
              + "".join(f"{c[k]:>8}" for k in cols) + "".join(f"{c[k] / n:>8.0%}" for k in cols)
              + (f"  other {c['other']}" if c["other"] else "") + (f"  open {c['open']}" if c["open"] else ""))
    bad: list[str] = []
    for need in [x for x in a.need.split(",") if x]:
        cb, _, step = need.partition(":")
        have = sum(c["model"] for (name, st), c in table.items()
                   if name == cb and (not step or st == step or (step.endswith("*") and st.startswith(step[:-1]))))
        print(f"  asks of {need} the model answered: {have}")
        if not have:
            bad.append(f"the frames hold no ask of {need} that the model's seat answered")
    allowed = {x for x in a.stock_allowed.split(",") if x}
    stock = {k: v for k, v in counters.items() if k.startswith("stock:")}
    print(f"the heuristic's answers on v2's seat (`stock:`), {sum(stock.values())} in {len(stock)} entries:")
    for k, v in sorted(stock.items(), key=lambda t: (-t[1], t[0])):
        ok = k[len("stock:"):].split("(")[0] in allowed
        print(f"  {v:>8}  {k}" + ("" if ok else "  NOT ALLOWED"))
        if not ok:
            bad.append(f"{k}: the heuristic answered {v} on v2's seat, and the bar allows {sorted(allowed)}")
    # The heuristic also answers on v2's seat at a fault, in a void game, at a callback the catalogue does not
    # enumerate and under a probe: each is its own counter and none starts `stock:` (an independent review,
    # 12-19). They are printed here. An arm with no wire and no fault schedule has a fault only where the frame
    # cannot hold an ask (`record`) or a payment outside an action reached no source (`pay_rest_stock`), and
    # no void: under `--no-faults` more than that misses the bar.
    for pre in ("fault_stock:", "void_stock:", "coverage:", "probe:", "other:"):
        some = {k: v for k, v in counters.items() if k.startswith(pre)}
        print(f"the heuristic's answers on v2's seat (`{pre}`), {sum(some.values())} in {len(some)} entries:")
        for k, v in sorted(some.items(), key=lambda t: (-t[1], t[0])):
            print(f"  {v:>8}  {k}")
    if a.no_faults:
        void = sum(v for k, v in counters.items() if k.startswith("void_stock:"))
        if void:
            bad.append(f"{void} answers of the heuristic in void games, in an arm that voids none")
        held = sum(v for k, v in counters.items() if k.startswith("fault:") and k.endswith(":record"))
        rest = counters.get("pay_rest_stock", 0)
        at_fault = sum(v for k, v in counters.items() if k.startswith("fault_stock:"))
        other = sum(v for k, v in counters.items()
                    if k.startswith("fault:") and not k.endswith(":record"))
        print(f"  faults in an arm with none scheduled: {at_fault} answers of the heuristic at a fault, "
              f"{held} asks the frame could not hold, {rest} payments that reached no source, {other} other faults")
        if at_fault > held + rest:
            bad.append(f"the heuristic answered {at_fault} at a fault, and the frame's unheld asks ({held}) and "
                       f"the payments with no source ({rest}) account for fewer")
        if other:
            bad.append(f"{other} faults that are no unheld ask, in an arm that schedules none")
    print("counters of the payment, an X, refusals, declined parts, cut numbers and unheld answers:")
    for k, v in sorted(counters.items()):
        if k.startswith(COUNTED):
            print(f"  {v:>8}  {k}  ({v / max(games, 1):.2f} a game)")
    for b in bad[:40]:
        print("  MISSED: " + b)
    if a.require and (bad or not games):
        print("RESULT: the bar is missed")
        return 3
    return 0


def cmd_fit(a: argparse.Namespace) -> int:
    """The fit record of a committed iteration (`state.json`), task by task. A server answers an ask only
    where the record serves the ask's task and gives the fault `unfit` elsewhere, so a served arm proves
    something of an ask only if its task is served: `--serves` names the tasks that must be."""
    fit = json.loads((Path(a.state) / "state.json").read_text())["fit"]
    for task, rec in sorted(fit.items(), key=lambda t: (-t[1].get("decisions", 0), t[0])):
        print(f"  {task:20}{rec.get('decisions', 0):>8} decisions  {'served' if rec.get('served') else 'not served'}")
    missing = [t for t in a.serves.split(",") if t and not fit.get(t, {}).get("served")]
    print(f"fit: {sum(bool(r.get('served')) for r in fit.values())} tasks served"
          + (f"; not served: {missing}" if missing else ""))
    if a.require and missing:
        print("RESULT: the bar is missed")
        return 3
    return 0


def main_of(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("frames")
    f.add_argument("a")
    f.add_argument("b")
    f.add_argument("--ignore", default="", help="by commas: `faults`, `counts` (fields of the end record)")
    f.add_argument("--wall-time-only", action="store_true",
                   help="take out the end record's wall time and nothing else: the game record is compared whole")
    f.add_argument("--same-play", action="store_true", help="the bar is the same play, not the same records")
    f.add_argument("--skip-void", action="store_true", help="leave out a game that is void in either run")
    f.add_argument("--require", action="store_true")
    f.set_defaults(fn=cmd_frames)
    r = sub.add_parser("received")
    r.add_argument("run")
    r.add_argument("dump")
    r.add_argument("--closes-lost", type=int, default=0, help="games not void with no whole copy that the arm allows")
    r.add_argument("--counters", default=None, help="the server's counters: a game it did not hold is set aside")
    r.add_argument("--require", action="store_true")
    r.set_defaults(fn=cmd_received)
    q = sub.add_parser("faults")
    q.add_argument("run")
    q.add_argument("counters")
    q.add_argument("--games", type=int, default=240)
    q.add_argument("--lost", type=int, default=0, help="void games no schedule voided that the arm allows")
    q.add_argument("--need", default="", help="what the arm must hold, by commas: a reason, `void:<kind>`, "
                   "`form:<form>`, `inner`, `inner-undone`, `void-inner`")
    q.add_argument("--require", action="store_true")
    q.set_defaults(fn=cmd_faults)
    p = sub.add_parser("replayed")
    p.add_argument("counters")
    p.add_argument("--games", type=int, default=240)
    p.add_argument("--require", action="store_true")
    p.set_defaults(fn=cmd_replayed)
    v = sub.add_parser("voids")
    v.add_argument("run")
    v.add_argument("--games", type=int, default=240)
    v.add_argument("--most", type=int, default=24)
    v.add_argument("--stops", type=int, default=2)
    v.add_argument("--require", action="store_true")
    v.set_defaults(fn=cmd_voids)
    o = sub.add_parser("open")
    o.add_argument("run")
    o.add_argument("--checker", default=None, help="the frame checker's output on the run")
    o.add_argument("--require", action="store_true")
    o.set_defaults(fn=cmd_open)
    c = sub.add_parser("closures")
    c.add_argument("run")
    c.add_argument("--require", action="store_true")
    c.set_defaults(fn=cmd_closures)
    k = sub.add_parser("asks")
    k.add_argument("run")
    k.add_argument("--need", default="", help="asks the model's seat must have answered, by commas: <callback>:<step>")
    k.add_argument("--stock-allowed", default="", help="the callbacks the heuristic may still answer, by commas")
    k.add_argument("--no-faults", action="store_true",
                   help="the arm schedules no fault and voids no game: bar the heuristic's answers at one")
    k.add_argument("--require", action="store_true")
    k.set_defaults(fn=cmd_asks)
    t = sub.add_parser("fit")
    t.add_argument("state")
    t.add_argument("--serves", default="", help="the tasks the fit record must serve, by commas")
    t.add_argument("--require", action="store_true")
    t.set_defaults(fn=cmd_fit)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main_of())
