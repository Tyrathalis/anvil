"""The corpus read of the option listing's two tests (registry O-072; contracts 2.4.4 and 2.4.6).

The fork's listing closes an option when its mana is shown to be out of the seat's reach or its required targets
cannot be chosen (`V2Check`), and leaves it open where it cannot tell. This reads what the fork counted of that,
from the end record of each game's frame, in two kinds of run:

  audit    a seat played by v2's controller with `-Danvil.v2.check.audit=<n>`: at every nth priority ask each
           option the engine's play test passes, closed or open, is played under a mark with the heuristic
           answering, read, and undone. `audit:<verdict>><outcome>` crosses the test's verdict with what came of
           the option.
  recorded heuristic seats with the frame writer on: a pick of the heuristic that a test had closed is counted,
           and whether the play then stood (`shut_pick_stood:<why>`).

The bar, written before the run (the record, 12-18): no option a test closed stands, in either kind of run. A
closed option that stands is a fault of the test and is fixed before the pin moves. Exactness has no bar: it is
reported, to size what an exact search would add.

The audit's judge (interface version 6, point 14; the bar of 12-21, registry O-201) plays each option with the
seat's own payment, every bound read and not applied. `--require` fails on a judged play that shows a closure or
a cut unsound (`judge_unsound`), on a trial or a judged play that threw, on a yes that `payable()` removed off
priority and the heuristic's payment test would pay (`payable_no:heuristic_yes`), on a game with no end record
on a game index written twice, on a game that ended in a crash, with `--games <n>` on a
run of fewer games, and with `--judged` on a run in which no ask was audited and judged. It reports the plays that stopped or had no mark, the asks cut at the cap,
and for each kind of cut how often a judged play tried it: a kind never tried is judged by no game of the run.

  uv run python scripts/b1_check_read.py sum <run> [<run> ...] [--require]
  uv run python scripts/b1_check_read.py same <run-a> <run-b>
  uv run python scripts/b1_check_read.py walk <run-on> <run-off>

`same` says whether two runs played the same games: each game's event records, the seat, moment and callback
of every ask, how the game ended, and the harness's result row. It is how a change to the listing is shown to
move no heuristic game. An ask's options, its observation (a forced ask carries none) and the action numbers are
left out, since they are what the tests change.

`walk` reads the two arms of `scripts/b1_check_walk.sh`: the fields the whole-state walk found changed around a
listing (`[v2-audit] field <n> listing <name>` in a worker's log), by name, with the tests on and off. The tests
leave the game as they found it when no name is in one arm only; the counts differ with the listings made.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterator

import zstandard

PREFIXES = ("check_", "audit", "stock_pick", "shut_pick", "number_", "undo", "tgt_open", "listing_", "mark_failed",
            "options_merged", "relisted", "action_threw", "judge", "cut_", "payable_", "planted")

# The kinds of cut the judge reads inside an action (the fork's V2Judge): a pass of the audit has a count of the
# times each was tried, in the games or on a constructed board (the bar of 12-21, registry O-201).
CUT_KINDS = ("pay_source", "pay_colour", "pay_elig", "pay_reflect", "pay_twin", "set_none", "set_member", "set_size",
             "set_strands", "delve", "keyword_count", "announce", "pay_combo")
# A cut of these kinds stands by no mana of its own: it is read by the option's verdict, a play the wide pass alone
# pays (`cut:wide_only`), so its count says the wide pass ran and not that the kind was judged answer by answer.
WIDE_KINDS = ("pay_elig", "pay_twin", "pay_reflect")


def frames(run: Path) -> Iterator[tuple[int, list[dict[str, Any]]]]:
    """Each game's records, one game at a time."""
    for idx_path in sorted(run.glob("workers/inv-*/v2.idx.jsonl")):
        store = idx_path.with_name("v2.zst")
        with store.open("rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                yield row["g"], [json.loads(x) for x in raw.decode().splitlines()]


def results(run: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    path = run / "games.jsonl"
    if path.exists():
        for line in path.read_text().splitlines():
            d = json.loads(line)
            out[d["i"]] = json.dumps({k: v for k, v in sorted(d.items()) if k not in ("ms", "windows")})
    return out


def pct(a: int, b: int) -> str:
    return f"{100.0 * a / b:.2f}%" if b else "n/a"


def cmd_sum(args: argparse.Namespace) -> int:
    n: collections.Counter[str] = collections.Counter()
    games = 0
    causes: collections.Counter[str] = collections.Counter()
    priority = forced = 0
    twice = 0
    for run in args.runs:
        seen: set[int] = set()
        for g, recs in frames(Path(run)):
            games += 1
            twice += g in seen
            seen.add(g)
            end = recs[-1]
            if end.get("k") != "end":
                causes["no_end_record"] += 1
                continue
            causes[str(end.get("cause")) + ("" if not end.get("reason") else ":" + str(end.get("reason")))] += 1
            for k, v in end.get("n", {}).items():
                if k.startswith(PREFIXES) or k in ("asks", "forced", "skipped"):
                    n[k] += v
            by: dict[int, dict[str, Any]] = {}
            for r in recs:
                if r.get("k") == "dec" and r.get("cb") == "chooseSpellAbilityToPlay()":
                    by[r["s"]] = r
                elif r.get("k") == "ret" and r.get("s") in by:
                    priority += 1
                    forced += r.get("by") == "forced"
                    del by[r["s"]]
    print(f"games {games}; ends {dict(causes)}")
    print(f"asks {n['asks']}, forced {n['forced']}; priority asks {priority}, of them forced {forced} "
          f"({pct(forced, priority)})")
    shut = {k: v for k, v in n.items() if k.startswith("check_shut:")}
    listed = n["check_open"] + sum(shut.values())
    print(f"\noptions the engine's play test passed: {listed}; closed {sum(shut.values())} ({pct(sum(shut.values()), listed)})")
    for k, v in sorted(shut.items(), key=lambda kv: -kv[1]):
        print(f"  {v:>9}  {k[len('check_shut:'):]}")
    unread = {k: v for k, v in n.items() if k.startswith("check_unread:")}
    print(f"options whose mana the bound did not read: {sum(unread.values())} ({pct(sum(unread.values()), listed)})")
    for k, v in sorted(unread.items(), key=lambda kv: -kv[1]):
        print(f"  {v:>9}  {k[len('check_unread:'):]}")
    faults = 0
    audit = {k[len("audit:"):]: v for k, v in n.items() if k.startswith("audit:")}
    if audit:
        print(f"\naudit: {n['audit_asks']} priority asks tried whole ({n['audit_capped']} cut at the cap), "
              f"{sum(audit.values())} options tried")
        rows: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
        for k, v in audit.items():
            verdict, _, outcome = k.rpartition(">")
            rows[verdict][outcome] += v
        outcomes = sorted({o for r in rows.values() for o in r})
        print("  " + "verdict".ljust(16) + "".join(o.rjust(10) for o in outcomes))
        for verdict in sorted(rows):
            print("  " + verdict.ljust(16) + "".join(str(rows[verdict][o]).rjust(10) for o in outcomes))
            if verdict != "open":
                faults += rows[verdict]["stood"]
        o = rows["open"]
        tried_open = sum(o.values())
        print(f"  open options that stood: {o['stood']} of {tried_open} ({pct(o['stood'], tried_open)}); refused at "
              f"payment {o['pay']} ({pct(o['pay'], tried_open)}), at targets {o['tgt']} ({pct(o['tgt'], tried_open)})")
        why = {k[len("audit_open_unpaid:"):]: v for k, v in n.items() if k.startswith("audit_open_unpaid:")}
        print("  open options refused at payment, by why the bound left them open:")
        for k, v in sorted(why.items(), key=lambda kv: -kv[1]):
            print(f"    {v:>8}  {k}")
        a = n["audit_asks"]
        print(f"  asks where nothing stands: {n['audit_ask:nothing_stands']} ({pct(n['audit_ask:nothing_stands'], a)}); "
              f"where nothing is open: {n['audit_ask:nothing_open']} ({pct(n['audit_ask:nothing_open'], a)}); "
              f"kept from being forced: {n['audit_ask:kept_from_forced']} ({pct(n['audit_ask:kept_from_forced'], a)})")
        print(f"  asks with a closed option that stood: {n['audit_ask:unsound']}")
    judge = {k[len("judge:"):]: v for k, v in n.items() if k.startswith("judge:")}
    threw = sum(v for k, v in audit.items() if k.endswith(">threw"))
    if judge:
        plays = n["judge_plays"] if "judge_plays" in n else "an uncounted number of"
        print(f"\njudge: {sum(judge.values())} options judged in {plays} plays; walked whole "
              f"{n['judge_walked']}, sampled {n['judge_sampled']}; open options a wide play alone paid where the "
              f"plain pass was sampled {n['judge_wide_only_sampled']} (no verdict); options sampled in which no play "
              f"stood {n['judge_no_verdict']} (no verdict); open options the heuristic paid and no play of the judge, "
              f"walked whole, did {n['judge_blind']}, sampled {n['judge_blind_sampled']}")
        jrows: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
        for k, v in judge.items():
            verdict, _, outcome = k.partition(">")
            jrows[verdict][outcome] += v
        outcomes = sorted({o for r in jrows.values() for o in r})
        print("  " + "verdict".ljust(16) + "".join(o[:18].rjust(19) for o in outcomes))
        for verdict in sorted(jrows):
            print("  " + verdict.ljust(16) + "".join(str(jrows[verdict][o]).rjust(19) for o in outcomes))
        # a play that threw is counted by itself since 12-21; before, only where no later play of its option stood
        threw += max(n["judge_threw"], sum(r["threw"] for r in jrows.values()))
        quiet = {o: sum(r[o] for r in jrows.values()) for o in ("stop", "nomark")}
        print(f"  judged plays that showed a closure or a cut unsound: {n['judge_unsound']}; options whose plays "
              f"stopped {quiet['stop']}, had no mark {quiet['nomark']}")
        for how, claim in (("exhausted", "a play that stands is a fault"), ("whole", "a truncation, no fault")):
            r = jrows.get(f"closed_{how}", collections.Counter())
            print(f"  options closed as {how} after a refusal and judged: {sum(r.values())}; a judged play stood in "
                  f"{r['stood']} ({claim})")
        print("  cut answers a judged play took, by kind (a kind at 0 is judged by no game here):")
        tried = {k[len("cut_tried:"):]: v for k, v in n.items() if k.startswith("cut_tried:")}
        for kind in sorted(set(CUT_KINDS) | set(tried)):
            print(f"    {tried.get(kind, 0):>8}  {kind}" + ("  (read by the wide pass's verdict)" if kind in WIDE_KINDS else ""))
        faults += n["judge_unsound"]
    planted = {k[len("planted:"):] for k in n if k.startswith("planted:")}
    if planted:
        print(f"\nPLANTED: the run plays a deliberately unsound bound ({', '.join(sorted(planted))}); it is a show of "
              "the audit's power and no read of the bounds")
    if n["payable_no"]:
        print(f"\nyes answers payable() removed off priority: {n['payable_no']}; the heuristic's test would pay "
              f"{n['payable_no:heuristic_yes']}, could not be read {n['payable_no:error']} (not judged)")
        faults += n["payable_no:heuristic_yes"]
    picks = {k: v for k, v in n.items() if k.startswith(("stock_pick", "shut_pick"))}
    if picks:
        print("\nthe heuristic's picks the listing did not offer:")
        for k, v in sorted(picks.items()):
            print(f"  {v:>9}  {k}")
        faults += sum(v for k, v in picks.items() if k.startswith("shut_pick_stood"))
    # A recorded answer above the maximum the bound gave a keyword cost's count: the bound was too low.
    over = sum(v for k, v in n.items() if k.startswith("number_outside:chooseNumberForKeywordCost"))
    if over:
        print(f"\na keyword cost's count the heuristic gave above the bound: {over}")
        faults += over
    rest = {k: v for k, v in n.items() if k.startswith(("undo", "number_", "tgt_open", "check_error", "check_twin",
                                                         "listing_", "mark_failed", "action_threw", "relisted"))}
    print("\nother counts:")
    for k, v in sorted(rest.items()):
        print(f"  {v:>9}  {k}")
    # A game that ended in a crash is void whatever the crash: an undo that failed, a hang, a lost wire. A cap
    # (`cap:loop`, the tripwire) is a way a game ends and is printed with the ends above.
    voids = sum(v for k, v in causes.items() if k.startswith("crash") or "undo_void" in k)
    unended = causes["no_end_record"]
    missing = max(0, args.games - games) if args.games else 0
    unjudged = int(args.judged and not (n["audit_asks"] and judge))
    print(f"\nRESULT: faults of the tests {faults}; games void {voids}; plays that threw {threw}; games with no end "
          f"record {unended}; game indices written twice {twice}"
          + (f"; games missing of {args.games}: {missing}" if args.games else "")
          + ("; NO ASK WAS AUDITED AND JUDGED" if unjudged else ""))
    if args.require and (faults or voids or threw or unended or twice or missing or unjudged or not games):
        return 3
    return 0


def cmd_same(args: argparse.Namespace) -> int:
    def games(run: Path) -> dict[int, str]:
        out: dict[int, str] = {}
        for g, recs in frames(run):
            h = hashlib.sha256()
            for r in recs:
                if r.get("k") == "ev":
                    # an event names the action it fell in by its number among the listed asks, which the tests change
                    h.update(json.dumps({k: v for k, v in r.items() if k != "act"}, sort_keys=True).encode())
                elif r.get("k") == "dec":
                    # an ask the tests force carries no observation, so the observation is not compared
                    h.update(json.dumps([r.get(k) for k in ("s", "t", "ph", "p", "cb")], sort_keys=True).encode())
                elif r.get("k") == "end":
                    # the whole end but its counters, which the tests add to, and its wall time
                    h.update(json.dumps({k: v for k, v in r.items() if k not in ("n", "ms")}, sort_keys=True).encode())
            out[g] = h.hexdigest()
        return out

    a, b = Path(args.a), Path(args.b)
    ga, gb = games(a), games(b)
    ra, rb = results(a), results(b)
    keys = sorted(set(ga) | set(gb))
    ev = [g for g in keys if ga.get(g) != gb.get(g)]
    res = [g for g in sorted(set(ra) | set(rb)) if ra.get(g) != rb.get(g)]
    print(f"games {len(ga)} and {len(gb)}; events and asks the same in {len(keys) - len(ev)}/{len(keys)}; "
          f"result rows the same in {len(set(ra) | set(rb)) - len(res)}/{len(set(ra) | set(rb))}")
    if ev or res:
        print(f"  events differ in games {ev[:40]}; results differ in games {res[:40]}")
        return 3
    return 0 if keys else 3


def cmd_rows(args: argparse.Namespace) -> int:
    """The result rows of two runs, every field but the wall time. It is the read of the writer against no
    writer: an arm that writes no frame has no events to compare, and a game that plays differently differs
    in its turns, its count of priority windows or its winner sooner or later. A loop made only of probes is
    named `loop:probe:<method>` where a frame is written and `loop:<method>` where none is (ADR-0147), so the
    two names are read as one cap."""
    def rows(run: Path) -> dict[int, str]:
        out: dict[int, str] = {}
        for line in (run / "games.jsonl").read_text().splitlines():
            d = json.loads(line)
            if isinstance(d.get("cap"), str):
                d["cap"] = re.sub(r"^loop:probe:", "loop:", d["cap"])
            out[d["i"]] = json.dumps({k: v for k, v in sorted(d.items()) if k != "ms"})
        return out

    ra, rb = rows(Path(args.a)), rows(Path(args.b))
    keys = sorted(set(ra) | set(rb))
    diff = [g for g in keys if ra.get(g) != rb.get(g)]
    print(f"games {len(ra)} and {len(rb)}; result rows the same but for the time in {len(keys) - len(diff)}/{len(keys)}")
    if diff:
        print(f"  rows differ in games {diff[:40]}")
    return 3 if diff or len(keys) != args.games else 0


def cmd_walk(args: argparse.Namespace) -> int:
    def names(run: Path) -> collections.Counter[str]:
        found: collections.Counter[str] = collections.Counter()
        for log in sorted(run.glob("workers/*/out.log")):
            for line in log.read_text(errors="replace").splitlines():
                m = re.match(r"\[v2-audit\] field (\d+) listing (.*)", line)
                if m:
                    found[m.group(2)] += int(m.group(1))
        return found

    on, off = names(Path(args.on)), names(Path(args.off))
    only_on, only_off = sorted(set(on) - set(off)), sorted(set(off) - set(on))
    print(f"field names: tests on {len(on)}, tests off {len(off)}; only on {only_on}; only off {only_off}")
    for name in sorted(set(on) | set(off)):
        if on[name] != off[name]:
            print(f"  {on[name]:>8} {off[name]:>8}  {name}")
    return 3 if only_on or not on or not off else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sum")
    s.add_argument("runs", nargs="+")
    s.add_argument("--require", action="store_true", help="exit 3 when the bar is missed: see the docstring")
    s.add_argument("--games", type=int, default=0, help="the games the run was to play: fewer frames miss the bar")
    s.add_argument("--judged", action="store_true",
                   help="an audit arm: a run in which no ask was audited whole and judged misses the bar")
    s.set_defaults(fn=cmd_sum)
    c = sub.add_parser("same")
    c.add_argument("a")
    c.add_argument("b")
    c.set_defaults(fn=cmd_same)
    r = sub.add_parser("rows")
    r.add_argument("a")
    r.add_argument("b")
    r.add_argument("--games", type=int, required=True)
    r.set_defaults(fn=cmd_rows)
    w = sub.add_parser("walk")
    w.add_argument("on")
    w.add_argument("off")
    w.set_defaults(fn=cmd_walk)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
