"""The in-loop reads of a self-play loop as one table (a utility; docs/style-guide.md, "Generated views").

One row per in-loop read: the network alone, the same checkpoint with lookahead, each paired on seed with the
loop's day-zero read, the lookahead lift paired game for game, and the iteration's mean divergence and choice
entropy. The last line pools the lift over every read, with the standard error clustered by seed.

The running record carries an in-loop read only when it trips a rule or surprises; this table is the rest.
It reads what the loop already wrote (each iteration's arms-report.json, the arms' games.jsonl, metrics.jsonl)
and writes nothing unless --out is given.

Usage:
  uv run python scripts/inloop_reads.py --name m13-control2
  uv run python scripts/inloop_reads.py --name m13-control2 --out data/training/m13-control2/analysis/inloop.md
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paired_arms import _paired, _scores  # noqa: E402

REPO = Path(__file__).resolve().parents[1]


def arm_scores(runs: list[str]) -> tuple[dict[tuple[int, int], float], int]:
    """Gate scores keyed by (seat arm, game index), and the capped-game count."""
    out, caps = {}, 0
    for seat, run in enumerate(runs):
        gate, _half, kinds = _scores(REPO / run)
        caps += sum(n for k, n in kinds.items() if "cap" in str(k).lower())
        out.update({(seat, i): s for i, s in gate.items()})
    return out, caps


def paired(a: dict, b: dict) -> tuple[float, float, int] | None:
    keys = sorted(set(a) & set(b))
    if len(keys) < 2:
        return None
    mean, se = _paired([a[k] - b[k] for k in keys])
    return mean, se, len(keys)


def iteration_means(metrics: Path, keys: tuple[str, ...]) -> dict[str, float]:
    acc: dict[str, list[float]] = defaultdict(list)
    if metrics.exists():
        with metrics.open() as f:
            for line in f:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                for k in keys:
                    if isinstance(row.get(k), (int, float)):
                        acc[k].append(row[k])
    return {k: sum(v) / len(v) for k, v in acc.items()}


def fmt_wr(scores: dict) -> str:
    n = len(scores)
    p = sum(scores.values()) / n
    return f"{p:.4f} ± {math.sqrt(p * (1 - p) / n):.4f}"


def fmt_diff(d: tuple[float, float, int] | None) -> str:
    return "" if d is None else f"{100 * d[0]:+.2f} ± {100 * d[1]:.2f}"


def main() -> None:
    ap = argparse.ArgumentParser(description="the in-loop reads of a self-play loop as one table")
    ap.add_argument("--name", required=True, help="the loop's name, e.g. m13-control2")
    ap.add_argument("--out", default=None, help="also write the table to this file")
    a = ap.parse_args()

    loop = REPO / "data/training" / a.name
    dz_report = REPO / "data/runs" / f"{a.name}-dayzero-arms-report.json"
    dayzero = None
    if dz_report.exists():
        dz = next(iter(json.loads(dz_report.read_text()).values()))
        dayzero, _ = arm_scores(dz["runs"])

    lines = [f"# In-loop reads: {a.name}", ""]
    if dayzero:
        lines += [f"Day zero, network alone: {fmt_wr(dayzero)} ({len(dayzero)} games).", ""]
    lines += [
        "Differences are in points, paired game for game on seed.",
        "",
        "| iter | network alone | vs day zero | with lookahead | lookahead lift | caps | kl_mu | choice entropy |",
        "|---|---|---|---|---|---|---|---|",
    ]
    lift_by_seed: dict[tuple[int, int], list[float]] = defaultdict(list)
    reads = 0
    for it_dir in sorted(loop.glob("iter-*")):
        report = it_dir / "arms-report.json"
        if not report.exists():
            continue
        arms = json.loads(report.read_text())
        plain_key = next((k for k in arms if not k.endswith("la")), None)
        la_key = next((k for k in arms if k.endswith("la")), None)
        if plain_key is None:
            continue
        plain, caps = arm_scores(arms[plain_key]["runs"])
        la = arm_scores(arms[la_key]["runs"])[0] if la_key else None
        lift = paired(la, plain) if la else None
        if la:
            for k in set(la) & set(plain):
                lift_by_seed[k].append(la[k] - plain[k])
        m = iteration_means(it_dir / "train/metrics.jsonl", ("kl_mu", "ent_choice"))
        reads += 1
        lines.append(
            f"| {int(it_dir.name[-3:])} | {fmt_wr(plain)} | {fmt_diff(paired(plain, dayzero) if dayzero else None)} "
            f"| {fmt_wr(la) if la else ''} | {fmt_diff(lift)} | {caps} "
            f"| {m.get('kl_mu', float('nan')):.4f} | {m.get('ent_choice', float('nan')):.3f} |"
        )
    if lift_by_seed:
        per_seed = [sum(v) / len(v) for v in lift_by_seed.values()]
        mean, se = _paired(per_seed)
        lines += [
            "",
            f"Lookahead lift over {reads} reads, clustered by seed ({len(per_seed)} seeds): "
            f"{100 * mean:+.2f} ± {100 * se:.2f} points.",
        ]
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if a.out:
        Path(a.out).write_text(text)


if __name__ == "__main__":
    main()
