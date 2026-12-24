"""Interface version 7's proof that recording changes no heuristic game (docs/design/v2-interface.md, points 5 to 7).

Two runs of the same pairs and seeds, one with recording off and one with it on, both launched with
`-Danvil.v2.fold=<dir>`: the fork's `V2Fold` writes a line at every priority ask with the hash of the board, both
libraries in order, the count of random draws and the heuristics' memory. Every line must agree but for the id
counters, which the frame's writer draws from. The recorded run's end records then say how many plays were replayed.

    uv run python scripts/b1_replay_read.py <off's fold dir> <on's fold dir> <recorded run> --games 240 --least 0.95
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from b1_check_read import frames


def lines(path: Path) -> list[tuple[str, str, str]]:
    """Each ask's head (turn, phase, random draws), board hash and memory hash; the last line is a count of calls."""
    out = []
    for line in path.read_text().splitlines():
        if line.startswith("calls "):
            continue
        head, _, hashes = line.partition(" | ")
        board, memory = hashes.split(" ")[:2]
        out.append((head, board, memory))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("off", type=Path)
    ap.add_argument("on", type=Path)
    ap.add_argument("run", type=Path)
    ap.add_argument("--games", type=int, required=True)
    ap.add_argument("--least", type=float, default=0.95, help="the least share of the heuristic's plays replayed")
    a = ap.parse_args()
    bad: list[str] = []
    off, on = ({p.name: p for p in d.glob("g*.txt")} for d in (a.off, a.on))
    if set(off) != set(on) or len(off) != a.games:
        bad.append(f"{len(off)} games off and {len(on)} on, not {a.games} of each")
    asks = 0
    for name in sorted(set(off) & set(on), key=lambda n: int(n[1:-4])):
        x, y = lines(off[name]), lines(on[name])
        asks += len(x)
        if x != y:
            i = next((i for i, (p, q) in enumerate(zip(x, y, strict=False)) if p != q), min(len(x), len(y)))
            what = "length" if i == min(len(x), len(y)) else \
                " ".join(k for k, p, q in zip(("head", "board", "memory"), x[i], y[i], strict=True) if p != q)
            bad.append(f"{name[:-4]}: ask {i} of {len(x)} and {len(y)} differs by {what}")
    n: Counter[str] = Counter()
    played = 0
    for _, records in frames(a.run):
        played += 1
        for r in records:
            if r.get("k") == "end":
                n.update({k: v for k, v in r["n"].items()
                          if k.startswith(("replay", "undo_void", "unwritten:", "coverage:"))})
    stood = sum(v for k, v in n.items() if k.startswith("replay:"))
    failed = sum(v for k, v in n.items() if k.startswith("replay_failed:") and k.split(":")[1] in KINDS)
    share = stood / max(1, stood + failed)
    for k in ("replay_diverged", "undo_void"):
        if n[k]:
            bad.append(f"{k} {n[k]}")
    if played != a.games:
        bad.append(f"{played} recorded games, not {a.games}")
    if share < a.least:
        bad.append(f"the share replayed is under {a.least}")
    print(f"{asks} priority asks in {len(off)} games; {stood} of {stood + failed} plays replayed ({share:.1%})")
    for k, v in sorted(n.items(), key=lambda kv: -kv[1]):
        print(f"{v:8d}  {k}")
    print("\n".join(bad[:40]) or "every ask agrees")
    print("RESULT: FAILED" if bad else "RESULT: PASSED")
    return 1 if bad else 0


KINDS = ("action", "land", "land_plain", "attack", "block", "triggers", "static_trigger", "no_stack", "unless",
         "effect_cast", "combat_cost")

if __name__ == "__main__":
    raise SystemExit(main())
