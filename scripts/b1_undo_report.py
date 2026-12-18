"""The read of the undo's proof in the mainline (registry O-095; M14 plan, Build 1 step 4).

A forkcheck run with ``-Dforkcheck.undo.main=N`` marks the mainline at every Nth priority ask that no step is
in flight at, lets the game play a step of one to three priority asks, undoes it with the fork's
``AnvilUndo``, compares the whole state with a snapshot taken at the mark, and lets the step play again.
This script adds up the rows' ``main`` blocks, compares the run's trace hashes with the pin's baseline, and
says whether the proof's bar is met:

- every undone step leaves no difference: none in the game's objects or the heuristic's, none in the view
  layer, none in the hidden digest, the random stream, the static counters, the loop counts or the log;
- no mark failed and no undo was unclean;
- every replayed step reached the state the undone play reached;
- every mainline hash, copy hash and status is the baseline's.

Usage: uv run python scripts/b1_undo_report.py <run_dir> [--baseline <dir>] [--require]
``--require`` exits 3 when the bar is not met. The run directory holds ``results.jsonl`` and, where the
chain merged them, ``undo-moments.csv``.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

BASE = Path("data/forkcheck/run-20261215-mergefix-baseline")  # ADR-0142
SUMS = [
    "events", "attempts", "markFailed", "measured", "unclean", "diffSteps", "gameDiffSteps", "viewDiffSteps",
    "textDiffSteps", "rngDiffSteps", "staticDiffSteps", "loopDiffSteps", "logDiffSteps", "drawSteps", "draws",
    "replayed", "replayMatch", "endedInStep", "endedInReplay", "errors", "markNs", "undoNs",
]
ZERO = [
    "markFailed", "unclean", "diffSteps", "gameDiffSteps", "viewDiffSteps", "textDiffSteps", "rngDiffSteps",
    "staticDiffSteps", "loopDiffSteps", "logDiffSteps", "endedInReplay", "errors",
]


def load(d: Path) -> tuple[dict[int, dict], list[str]]:
    """The run's rows by seed, and what is wrong with the file: a row that does not parse, a seed twice."""
    out: dict[int, dict] = {}
    bad: list[str] = []
    for n, line in enumerate(open(d / "results.jsonl"), 1):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            bad.append(f"row {n} does not parse")
            continue
        if r["seed"] in out:
            bad.append(f"seed {r['seed']} is in the file twice")
        out[r["seed"]] = r
    return out, bad


def pct(sorted_vals: list[float], q: float) -> float:
    return sorted_vals[min(len(sorted_vals) - 1, int(q * len(sorted_vals)))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--baseline", default=str(BASE))
    ap.add_argument("--require", action="store_true")
    ap.add_argument("--games", type=int, default=None, help="the rows the run must hold (the chain passes 500)")
    a = ap.parse_args()
    run = Path(a.run)
    (rows, bad), (base, _) = load(run), load(Path(a.baseline))
    if a.games is not None and len(rows) != a.games:
        bad.append(f"{len(rows)} games read, {a.games} expected")
    missing = sorted(set(rows) - set(base))
    if missing:
        bad.append(f"{len(missing)} seeds are not in the baseline: {missing[:10]}")
    for b in bad[:10]:
        print(f"FILE: {b}")
    common = sorted(set(rows) & set(base))
    with_main = [s for s in rows if "main" in rows[s]]
    print(f"run {run}: {len(rows)} games, {len(with_main)} with the mainline undo on, {len(common)} in the baseline")

    tot: Counter[str] = Counter()
    fields: Counter[str] = Counter()
    field_games: Counter[str] = Counter()
    kinds: dict[str, list[int]] = {}
    statics: Counter[str] = Counter()
    errors: list[tuple[int, str]] = []
    every = set()
    perturbed = {bool(rows[s]["main"].get("perturbed")) for s in with_main}
    ended_in_step = set()
    for s in with_main:
        m = rows[s]["main"]
        every.add(m["every"])
        if m.get("endedInStep"):
            ended_in_step.add(s)
        for k in SUMS:
            tot[k] += m.get(k, 0)
        for name, (steps, _occ) in m["fields"].items():
            fields[name] += steps
            field_games[name] += 1
        for kind, v in m["kinds"].items():
            acc = kinds.setdefault(kind, [0, 0, 0, 0])
            for i in range(4):
                acc[i] += v[i]
        for name, n in m["statics"].items():
            statics[name] += n
        if m.get("firstError"):
            errors.append((s, m["firstError"]))

    print(f"a step at every {sorted(every)} idle priority asks; {tot['events']:,} priority events counted")
    print(f"steps marked {tot['attempts']:,}, undone and compared {tot['measured']:,}, "
          f"ended the game before the undo {tot['endedInStep']:,}")
    print("after the undo, steps with:")
    for k, label in [
        ("markFailed", "a mark that failed"), ("unclean", "an undo that reported a problem"),
        ("gameDiffSteps", "a difference in the game's or the heuristic's objects"),
        ("viewDiffSteps", "a difference in the view layer"), ("textDiffSteps", "a difference in the hidden digest"),
        ("rngDiffSteps", "a random stream that is not the marked one"),
        ("staticDiffSteps", "a static counter that is not the marked one"),
        ("loopDiffSteps", "loop counts that are not the marked ones"),
        ("logDiffSteps", "a log of another length"), ("errors", "an error in the measurement"),
    ]:
        print(f"  {label:58s} {tot[k]:>8,} of {tot['measured'] if k != 'markFailed' else tot['attempts']:,}")
    print(f"steps that drew from the random stream {tot['drawSteps']:,} ({tot['draws']:,} draws)")
    print(f"replayed {tot['replayed']:,}, reached the undone play's state {tot['replayMatch']:,}, "
          f"did not {tot['replayed'] - tot['replayMatch']:,} (the game ended inside the replay {tot['endedInReplay']:,})")
    if tot["measured"]:
        print(f"mean mark {tot['markNs'] / max(1, tot['attempts'] - tot['markFailed']) / 1e6:.1f} ms, "
              f"mean undo {tot['undoNs'] / tot['measured'] / 1e6:.1f} ms")
    if kinds:
        print("by kind of step (span:what happened): steps, with a difference, replayed, replay matched")
        for kind in sorted(kinds, key=lambda k: -kinds[k][0]):
            v = kinds[kind]
            if v[1] or v[2] != v[3] or v[0] >= 0.01 * max(1, tot["measured"]):
                print(f"  {kind:40s} {v[0]:>8,} {v[1]:>7,} {v[2]:>8,} {v[3]:>8,}")
    if fields:
        print("named differences after the undo (steps, games):")
        for name, n in fields.most_common(60):
            print(f"  {n:>8,} {field_games[name]:>5,}  {name}")
    if statics:
        print("static counters not put back (steps):")
        for name, n in statics.most_common():
            print(f"  {n:>8,}  {name}")
    for s, e in errors[:10]:
        print(f"  error at seed {s}: {e}")

    mom = run / "undo-moments.csv"
    if mom.exists():
        mark, undo, objs = [], [], []
        with open(mom) as f:
            for r in csv.DictReader(f):
                if r["mode"] != "main":
                    continue
                mark.append(int(r["mark_ns"]) / 1e6)
                undo.append(int(r["restore_ns"]) / 1e6)
                objs.append(int(r["objects"]))
        if mark:
            mark.sort(), undo.sort(), objs.sort()
            print(f"moments file: {len(mark):,} steps; mark median {statistics.median(mark):.1f} ms, "
                  f"99th percentile {pct(mark, 0.99):.1f} ms; undo median {statistics.median(undo):.1f} ms, "
                  f"99th percentile {pct(undo, 0.99):.1f} ms; objects median {statistics.median(objs):,.0f}, "
                  f"99th percentile {pct(objs, 0.99):,.0f}")

    same_main = [s for s in common if rows[s]["mainTraceHash"] == base[s]["mainTraceHash"]]
    same_fork = [s for s in common if rows[s]["forkTraceHash"] == base[s]["forkTraceHash"]]
    same_status = [s for s in common if rows[s]["status"] == base[s]["status"]]
    print(f"against {a.baseline}: mainline hashes {len(same_main)}/{len(common)}, "
          f"copy hashes {len(same_fork)}/{len(common)}, statuses {len(same_status)}/{len(common)}")
    for label, same in [("mainline", same_main), ("copy", same_fork), ("status", same_status)]:
        diff = [s for s in common if s not in set(same)]
        if diff:
            print(f"  {label} differs at seeds: {diff[:40]}{' ...' if len(diff) > 40 else ''}")

    steps_ok = (
        not bad and bool(with_main) and len(with_main) == len(rows) and all(tot[k] == 0 for k in ZERO)
        and tot["replayed"] == tot["replayMatch"] and tot["measured"] > 0
        and tot["replayed"] == tot["measured"]
    )
    if perturbed == {True}:
        # The undone step played from another random stream, so the replay is not compared with it, a game that
        # ended inside a perturbed step is another game, and the forkcheck's copy may be made inside one.
        # A game's last step always ends the game inside its first play, so nearly every game is in ended_in_step;
        # only one whose mainline is not the baseline's is set aside, and each is named.
        differ = [s for s in common if s not in set(same_main)]
        aside = [s for s in differ if s in ended_in_step]
        other = [s for s in differ if s not in ended_in_step]
        outcome = [s for s in common if rows[s].get("mainOutcome") != base[s].get("mainOutcome")]
        print(f"perturbed steps: {len(common) - len(differ)} of {len(common)} mainlines are the baseline's; "
              f"{len(aside)} that are not ended inside a perturbed step and are set aside"
              + (f" ({aside[:40]})" if aside else "")
              + f"; {len(other)} that are not did not" + (f" ({other[:40]})" if other else "")
              + f"; the outcome is not the baseline's in {len(outcome)}" + (f" ({outcome[:40]})" if outcome else ""))
        ok = steps_ok and not other and len(common) == len(rows)
        print("BAR MET (perturbed): every undone step left no difference, and every game is the baseline's or "
              "ended inside a perturbed step" if ok else "BAR NOT MET")
    else:
        ok = (
            steps_ok and perturbed == {False}
            and len(same_main) == len(common) == len(rows) and len(same_fork) == len(common)
            and len(same_status) == len(common)
        )
        print("BAR MET: every undone step left no difference, every replay matched, and the games are the baseline's"
              if ok else "BAR NOT MET")
    return 0 if ok or not a.require else 3


if __name__ == "__main__":
    sys.exit(main())
