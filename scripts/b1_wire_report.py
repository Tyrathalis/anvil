"""The reads of the wire client's proof (M14 Build 1, registry O-096; the bar is in the running record, 12-19).

    frames A B            two runs' frames, game by game: the same bytes but for the generating network's
                          name and the game's wall time, or else what differs, by record
    received RUN DUMP     the records a server received (scripts/v2_serve.py --dump) against the run's frames
    replayed COUNTERS     a replay server's own count of what it was sent
    voids RUN             an arm whose server was stopped under its workers
    open RUN              the asks with no answer row, by what each is, against the frame checker's count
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


def _less_ids(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _less_ids(x) for k, x in v.items() if k not in ("eng", "si")}
    if isinstance(v, list):
        return [_less_ids(x) for x in v]
    return v


def level(line: bytes, ignore: set[str]) -> bytes:
    """A record with what two runs of one game may differ in taken out: the jar's commit and the name the
    game's record gives a seat's generating network (`fork_commit`, `ckpt`), the wall time of the end record
    (`ms`), and what `ignore` names. `ids` names the engine's own object ids (`eng`, `si`), which count up
    over a worker's whole life, so a game has other ids after another game before it, and with them the order
    of the cards one stats event lists; no reader takes either."""
    if "ids" in ignore:
        r = _less_ids(json.loads(line))
        if r.get("k") == "ev" and r.get("kind") == "CardStatsChanged":
            # the event lists its cards in the order of a hash set of the engine's, which follows the ids
            r["f"]["cards"] = sorted(r["f"].get("cards", []), key=lambda c: json.dumps(c, sort_keys=True))
    elif line.startswith((b'{"k":"game"', b'{"k":"end"', b'{"k": "game"', b'{"k": "end"')):
        r = json.loads(line)
    else:
        return line
    if r.get("k") == "game":
        r.pop("fork_commit", None)
        for p in r.get("players", []):
            p.pop("ckpt", None)
    elif r.get("k") == "end":
        r.pop("ms", None)
        if "faults" in ignore:
            r.pop("faults", None)
        if "counts" in ignore:
            r.pop("n", None)
    elif "ids" not in ignore:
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
            out.append(("ret", r["s"], r["by"], json.dumps(r["ans"], sort_keys=True)))
        elif r["k"] == "mark":
            out.append(("mark", r["m"], r["act"], r.get("why")))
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
        la = [level(x, ignore) for x in fa[g]]
        lb = [level(x, ignore) for x in fb[g]]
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
    wrote none. A game that is not void and has no whole copy is one whose close the server did not get, which
    the wire cannot tell the worker of (it has no reply to a close): `--closes-lost` allows that many, for an
    arm whose server is stopped under its workers."""
    frames = by_game(Path(a.run))
    dump = Path(a.dump)
    same = part = lost = 0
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
    print(f"received: {same}/{len(frames) - voids - len(unheld & set(frames))} games whose frame the server "
          f"holds byte for byte" + (f" ({len(unheld)} it did not hold are set aside)" if unheld else "") + "; "
          f"{lost} games stand whose close the server did not get; of {voids} void games the server kept "
          f"{part} starts, each the start of its frame")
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
    rows = 0
    voids: Counter = Counter()
    scheduled: Counter = Counter()
    where: Counter = Counter()
    unscheduled = 0
    frames = by_game(Path(a.run))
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
            continue
        if how:
            bad.append(f"game {g}: the server put {tally['void']} in an answer's place and the game is not void")
            continue
        fork = Counter({(f["cb"], f["why"]): f["n"] for f in recs[-1]["faults"]})
        server = Counter({(f["cb"], f["why"]): f["n"] for f in tally["faults"]})
        fork_all.update(fork)
        server_all.update(server)
        faulted = [r for r in recs if r["k"] == "ret" and r["by"] == "fault"]
        stamped = Counter((dec[r["s"]]["cb"], r["why"]) for r in faulted)
        rows += len(faulted)
        for r in faulted:
            d = dec[r["s"]]
            where["form:" + d["form"]] += 1
            if d.get("ai", 0) > 0:
                where["inner"] += 1
                if d.get("act") in undone:
                    where["inner-undone"] += 1
        for key, n in fork.items():     # a declaration's fault is stamped on each row of the stock declaration
            if stamped[key] < n and not recs[-1]["n"].get("unrepresented:" + key[0]):
                bad.append(f"game {g}, {key[0]} {key[1]}: {n} faults and {stamped[key]} rows stamped with them")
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
    print(f"  rows stamped fault: {rows}; where they fell: {dict(sorted(where.items()))}")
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
    """The asks of a run that have no answer row, each by what it is. The frame at version 4 has an answer for
    every ask but the one a stopped game stopped at, so the frame checker reports three things the wire
    brings, and this read holds that it reports nothing else:

    - the ask a `wire_void` game was lost in, which is the game's last ask;
    - a step of an attack or a block that came to a fault, whose whole declaration is then the stock one: the
      next ask is the same callback's, answered as a fault;
    - an ask that came to a fault and whose stock answer the ask cannot hold, which the fork counts
      `unrepresented:<callback>` beside the fault (the heuristic cancels a choice of modes the ask gives a
      least count, and the engine then refuses the action): no more of them in a game than that count.

    `--checker` is the frame checker's output on the run, made with `--show` high enough to print every
    problem: its problems must be those asks, and as many. One more kind is allowed, which the bar of 12-19
    names and which is not the wire's: a heuristic seat's cast that the engine could not put on the stack and
    returned to its hand, whose card the checker then reports as never shown (`O-169`). Each such report is
    held to its game: the mark before the ask is an `undo` with the reason `not_played`, and the action it
    closes moved that card."""
    kinds: Counter = Counter()
    bad: list[str] = []
    frames = by_game(Path(a.run))
    for g, lines in sorted(frames.items()):
        recs = [json.loads(x) for x in lines]
        answered = {r["s"] for r in recs if r["k"] == "ret"}
        decs = [r for r in recs if r["k"] == "dec"]
        void = void_of(lines)
        n = recs[-1].get("n", {}) if recs and recs[-1]["k"] == "end" else {}
        unheld = Counter({k[14:]: v for k, v in n.items() if k.startswith("unrepresented:")})
        for i, r in enumerate(decs):
            if r["s"] in answered:
                continue
            later = decs[i + 1] if i + 1 < len(decs) else None
            if later is None and void == "wire_void":
                kinds["the ask a void game was lost in"] += 1
            elif (later is not None and r.get("step") and later["cb"] == r["cb"] and later["s"] in answered
                  and next(x for x in recs if x["k"] == "ret" and x["s"] == later["s"])["by"] == "fault"):
                kinds["a faulted step of a declaration"] += 1
            elif unheld[r["cb"]] > 0 and any(k.startswith(f"fault:{r['cb']}:") for k in n):
                unheld[r["cb"]] -= 1
                kinds["a fault whose stock answer the ask cannot hold"] += 1
            else:
                kinds["another"] += 1
                bad.append(f"game {g}: ask {r['s']} ({r['cb']}) has no answer")
    print(f"open asks: {dict(kinds)}")
    if a.checker:
        text = Path(a.checker).read_text()
        found = re.search(r"^problems: (\d+) of (\d+) kinds", text, re.M)
        n, k = (int(found.group(1)), int(found.group(2))) if found else (0, 0)
        if not found and "no problem found" not in text:
            bad.append("the frame checker's output names neither its problems nor their absence")
        rolled = 0
        shown = re.findall(r"g(\d+): ask (\d+): seat \d+ knows card (\d+) in seat \d+'s hand and was never shown it",
                           text)
        for g, ask, card in shown:
            recs = [json.loads(x) for x in frames[int(g)]]
            at = next((i for i, r in enumerate(recs) if r["k"] == "dec" and r["s"] == int(ask)), None)
            marks = [r for r in recs[:at or 0] if r["k"] == "mark"]
            last = marks[-1] if marks else {}
            moved = any(r["k"] == "ev" and r.get("act") == last.get("act")
                        and r.get("f", {}).get("card", {}).get("e") == int(card) for r in recs[:at or 0])
            if last.get("m") == "undo" and last.get("why") == "not_played" and moved:
                rolled += 1
            else:
                bad.append(f"game {g}, ask {ask}: card {card} is reported as never shown and no cast of it was "
                           f"rolled back before the ask")
        never = re.search(r"^\s*(\d+)  knowledge: seat # knows card # in seat \S+ hand and was never shown it",
                          text, re.M)
        if (int(never.group(1)) if never else 0) != len(shown):
            bad.append("the frame checker's output does not print each card it reports as never shown")
        print(f"the frame checker: {n} problems of {k} kinds; {rolled} of them a heuristic seat's cast the "
              f"engine rolled back (O-169)")
        if (n != sum(kinds.values()) + rolled or k > (1 if kinds else 0) + (1 if rolled else 0)
                or (kinds and "frame: ask # has no answer" not in text)):
            bad.append(f"the frame checker reports {n} problems of {k} kinds, and {sum(kinds.values())} asks are "
                       f"open and {rolled} casts were rolled back")
    for b in bad[:40]:
        print("  MISSED: " + b)
    if a.require and bad:
        print("RESULT: the bar is missed")
        return 3
    return 0


def main_of(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("frames")
    f.add_argument("a")
    f.add_argument("b")
    f.add_argument("--ignore", default="", help="by commas: `faults`, `counts` (fields of the end record), `ids` (the engine's ids)")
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
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main_of())
