"""Says whether two fits are level (docs/design/v2-first-rung.md, section 3; the rule is `anvil.v2.taskread.level`).

    uv run python scripts/v2_fit_compare.py <fit read>.json <other fit read>.json

The files are what `scripts/v2_fit_read.py --out` wrote for the two, on the same held-out games. It exits 0 where
they are level and 1 where they are not. Below the verdict it prints the two on each task with enough held-out answers
for the bar, and their mean over those tasks, where each task counts once: `priority` and `pay` are most of all answers.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from anvil.v2 import taskread


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reads", nargs=2, type=Path)
    a = ap.parse_args()
    one, two = (json.loads(p.read_text()) for p in a.reads)
    got = taskread.level(one, two)
    print(f"agreement {100 * got.diff:+.2f} ± {100 * got.half:.2f}pp (95%), the first less the second, on "
          f"{len(one['games'])} games; level is an interval inside ±{100 * taskread.LEVEL:.1f}pp and the same tasks played")
    for name, tasks in zip(("first", "second"), got.only):
        print(f"played by the {name} alone: {', '.join(tasks) or 'none'}")
    print("level" if got.level else "not level")
    first, second = ({t["task"]: t for t in r["tasks"] if t["examples"] >= taskread.MIN_HELD} for r in (one, two))
    both = [t for t in first if t in second]
    print(f"\n{'task':16s} {'examples':>8s} {'agree':>7s} {'second':>7s} {'diff':>7s}   {'surprise':>8s} {'second':>7s} {'ratio':>6s}   (a set in any order)")
    for t in both:
        x, y = first[t], second[t]
        print(f"{t:16s} {x['examples']:8d} {x['agreement']:7.3f} {y['agreement']:7.3f} {100 * (x['agreement'] - y['agreement']):+6.1f}pp "
              f"{x['surprise_any']:8.3f} {y['surprise_any']:7.3f} {x['surprise_any'] / max(y['surprise_any'], 1e-9):6.2f}")
    mean = sum(first[t]["agreement"] - second[t]["agreement"] for t in both) / len(both)
    print(f"the mean over {len(both)} tasks: {100 * mean:+.2f}pp")
    return 0 if got.level else 1


if __name__ == "__main__":
    raise SystemExit(main())
