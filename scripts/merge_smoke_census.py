"""Compare the bridged seat's callbacks per game between two served runs (an upstream merge's
served smoke: ADR-0128, ADR-0142). Each run is given as a glob of harness run directories; every
worker's census.jsonl is streamed, one row at a time.

For each callback it prints calls per game on the bridged seat in the old and the new run, the
ratio, and the share of the calls that carry an answer source (`by`), after each run's count of
games by final status. A callback reached in one
run and not in the other, or whose rate moved by more than --flag (default 3x), is marked.

    uv run python scripts/merge_smoke_census.py --old 'data/runs/m1215smokepinarm-s*' \
        --new 'data/runs/m1215smokenewarm-s*'
"""
from __future__ import annotations

import argparse
import glob
import json
from collections import Counter
from pathlib import Path


def read(pattern: str) -> tuple[int, Counter, Counter, Counter]:
    games = 0
    calls: Counter = Counter()
    answered: Counter = Counter()
    statuses: Counter = Counter()
    dirs = sorted(glob.glob(pattern))
    if not dirs:
        raise SystemExit(f"no run directory matches {pattern}")
    for d in dirs:
        for f in sorted(Path(d).glob("workers/*/census.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except json.JSONDecodeError:
                        continue  # a worker's last line, cut at a stop
                    if r.get("ev") == "start":
                        games += 1
                        continue
                    m = r.get("m")
                    if m is None or not str(r.get("p", "")).startswith("Anvil"):
                        continue
                    calls[m] += 1
                    if r.get("by") is not None:
                        answered[(m, str(r["by"]))] += 1
        for f in sorted(Path(d).glob("workers/*/games.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        g = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    statuses[str(g.get("status"))] += 1
    return games, calls, answered, statuses


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--flag", type=float, default=3.0)
    ap.add_argument("--min-rate", type=float, default=0.02, help="hide callbacks under this rate in both runs")
    a = ap.parse_args()
    go, co, ao, xo = read(a.old)
    gn, cn, an, xn = read(a.new)
    print(f"old: {go} games started, finished as {dict(xo)}")
    print(f"new: {gn} games started, finished as {dict(xn)}")
    print(f"{'callback':40s} {'old/game':>9s} {'new/game':>9s} {'ratio':>7s}  answered by (old | new)")
    for m in sorted(set(co) | set(cn), key=lambda k: -(co[k] + cn[k])):
        ro, rn = co[m] / max(go, 1), cn[m] / max(gn, 1)
        if ro < a.min_rate and rn < a.min_rate:
            continue
        ratio = rn / ro if ro else float("inf")
        mark = " <<" if (ro == 0 or rn == 0 or ratio > a.flag or ratio < 1 / a.flag) else ""
        by_o = ", ".join(f"{b} {n / max(co[m], 1):.2f}" for (mm, b), n in sorted(ao.items()) if mm == m)
        by_n = ", ".join(f"{b} {n / max(cn[m], 1):.2f}" for (mm, b), n in sorted(an.items()) if mm == m)
        print(f"{m:40s} {ro:9.2f} {rn:9.2f} {ratio:7.2f}  {by_o} | {by_n}{mark}")


if __name__ == "__main__":
    main()
