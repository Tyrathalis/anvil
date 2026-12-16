"""Compare the bridged seat's callbacks per game between two served runs (an upstream merge's
served smoke: ADR-0128, ADR-0142). Each run is given as a glob of harness run directories; every
worker's census.jsonl is streamed, one row at a time.

A census row is one of two kinds. The wrapper writes an ask row when a callback is entered, and the
bridge writes an answer row (it carries `by`) when it answers one. Some callbacks write only the
answer row (the priority window, attacks, blocks), and the entity-set surfaces all answer under the
name `chooseCardsForEffect`, whichever callback asked. So the two kinds are counted apart: for each
callback the script prints asks per game and answers per game in the old and the new run, the ratio
of the larger of the two, and the share of the new run's rows that its busiest game holds. A
callback reached in one run and not in the other, or whose rate moved by more than --flag (default
3x), is marked. Each run's games by final status are printed first.

    uv run python scripts/merge_smoke_census.py --old 'data/runs/m1215smokepinarm-s*' \\
        --new 'data/runs/m1215smokenewarm-s*'
"""
from __future__ import annotations

import argparse
import glob
import json
from collections import Counter
from pathlib import Path


def read(pattern: str) -> tuple[int, Counter, Counter, Counter, Counter]:
    games = 0
    asks: Counter = Counter()
    answers: Counter = Counter()
    per_game: Counter = Counter()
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
                    (answers if r.get("by") is not None else asks)[m] += 1
                    per_game[(m, str(f), r.get("g"))] += 1
        for f in sorted(Path(d).glob("workers/*/games.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        g = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    statuses[str(g.get("status"))] += 1
    busiest: Counter = Counter()
    for (m, _f, _g), n in per_game.items():
        busiest[m] = max(busiest[m], n)
    return games, asks, answers, busiest, statuses


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--flag", type=float, default=3.0)
    ap.add_argument("--min-rate", type=float, default=0.02, help="hide callbacks under this rate in both runs")
    a = ap.parse_args()
    go, ao, bo, _, xo = read(a.old)
    gn, an, bn, top, xn = read(a.new)
    print(f"old: {go} games started, finished as {dict(xo)}")
    print(f"new: {gn} games started, finished as {dict(xn)}")
    print(f"{'callback':38s} {'asks/game old':>13s} {'new':>7s} {'answers/game old':>17s} {'new':>7s} {'ratio':>6s} {'busiest':>8s}")
    names = set(ao) | set(an) | set(bo) | set(bn)
    for m in sorted(names, key=lambda k: -(ao[k] + an[k] + bo[k] + bn[k])):
        ro, rn = max(ao[m], bo[m]) / max(go, 1), max(an[m], bn[m]) / max(gn, 1)
        if ro < a.min_rate and rn < a.min_rate:
            continue
        ratio = rn / ro if ro else float("inf")
        mark = " <<" if (ro == 0 or rn == 0 or ratio > a.flag or ratio < 1 / a.flag) else ""
        share = top[m] / max(an[m] + bn[m], 1)
        print(f"{m:38s} {ao[m] / max(go, 1):13.2f} {an[m] / max(gn, 1):7.2f} {bo[m] / max(go, 1):17.2f} "
              f"{bn[m] / max(gn, 1):7.2f} {ratio:6.2f} {share:8.2f}{mark}")


if __name__ == "__main__":
    main()
