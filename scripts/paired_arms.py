"""Paired game-by-game comparison of two arms runs generated from the same
pairs file + seed base (the standing closeout comparison: matched seeds, so
per-game diffs cancel matchup/seed variance).

Scoring is `anvil.evals.game_score` (ADR-0135, late addendum of 2026-11-30): a
win 1, a loss 0, a rules draw a half, a capped game 0; a crashed or voided game
leaves the pairing. The figure with capped games at a half prints beside it.

Each side is a comma-list of run dirs (the s0,s1 mirrored pair); runs are
matched positionally and games joined on index `i`. Model win = winner
string starts with "Anvil" (the bridged seat).

Usage:
  uv run python scripts/paired_arms.py \
      --a data/runs/run6-finalarm-s0-...,data/runs/run6-finalarm-s1-... \
      --b data/runs/run3-finalarm-s0-...,data/runs/run3-finalarm-s1-...
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anvil.evals.game_score import CAP, RULES_DRAW, VOID, game_kind, game_score  # noqa: E402


def _scores(run_dir: Path) -> tuple[dict[int, float], dict[int, float], dict[int, str]]:
    """Per game index: the gate's score (a capped game 0), the same with a
    capped game at a half, and each game's kind. A void game (a crash,
    a yield void) is in neither map, so it leaves the pairing."""
    gate, half, kinds = {}, {}, {}
    for line in (run_dir / "games.jsonl").read_text().splitlines():
        g = json.loads(line)
        kinds[g["i"]] = game_kind(g)
        s = game_score(g)
        if s is None:
            continue
        gate[g["i"]] = s
        half[g["i"]] = game_score(g, cap=0.5)
    return gate, half, kinds


def _paired(diffs: list[float]) -> tuple[float, float]:
    n = len(diffs)
    mean = sum(diffs) / n
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1)
    return mean, math.sqrt(var / n)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="comma-list of run dirs (side A)")
    ap.add_argument("--b", required=True, help="comma-list of run dirs (side B)")
    args = ap.parse_args()

    a_dirs = [Path(p) for p in args.a.split(",")]
    b_dirs = [Path(p) for p in args.b.split(",")]
    if len(a_dirs) != len(b_dirs):
        raise SystemExit("side A and B need the same number of run dirs")

    diffs: list[float] = []
    diffs_half: list[float] = []
    kinds_a, kinds_b = Counter(), Counter()
    for ad, bd in zip(a_dirs, b_dirs):
        aw, ah, ka = _scores(ad)
        bw, bh, kb = _scores(bd)
        # seed sanity: same index must mean the same seeded game
        sa = json.loads((ad / "run.json").read_text())
        sb = json.loads((bd / "run.json").read_text())
        for key in ("seed_base", "pairs_sha256", "n_pairs", "games_per_pair"):
            if sa.get(key) != sb.get(key):
                raise SystemExit(
                    f"{ad.name} vs {bd.name}: {key} mismatch "
                    f"({sa.get(key)} != {sb.get(key)}) — not paired"
                )
        common = sorted(set(aw) & set(bw))
        diffs += [aw[i] - bw[i] for i in common]
        diffs_half += [ah[i] - bh[i] for i in common]
        # the kinds of the paired games; a void game is in no pair and is counted on its own
        kinds_a += Counter(ka[i] for i in common) + Counter(VOID for i in ka if ka[i] == VOID)
        kinds_b += Counter(kb[i] for i in common) + Counter(VOID for i in kb if kb[i] == VOID)

    n = len(diffs)
    mean, se = _paired(diffs)
    mean_h, se_h = _paired(diffs_half)
    up = sum(1 for d in diffs if d > 0)
    down = sum(1 for d in diffs if d < 0)
    print(f"paired games: {n}")
    print(
        f"A - B: {mean * 100:+.2f}pp ± {se * 100:.2f} "
        f"(t={mean / se if se else float('inf'):.2f}, {up} up / {down} down)"
    )
    # beside the gate's figure: what the same pairing reads if a capped game scores a half
    print(f"capped games at a half: {mean_h * 100:+.2f}pp ± {se_h * 100:.2f}")
    for side, k in (("A", kinds_a), ("B", kinds_b)):
        print(f"{side}: {k[CAP]} capped and {k[RULES_DRAW]} rules draws among the paired games; {k[VOID]} void in the run")


if __name__ == "__main__":
    main()
