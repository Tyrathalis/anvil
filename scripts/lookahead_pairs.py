"""The lookahead pilot's generation matchups (docs/design/v2-lookahead-pilot.md, "The games"; build item 8).

The generation plays 500 unordered matchups of the pool that are not on the evaluation schedule, and the
second tranche, if line 1 asks for it, 500 more. Both are drawn here, from every unordered matchup of the
pinned pool's decks minus the schedule's:

  generation   500 matchups, `random.Random(20270501).sample` of the off-schedule matchups in sorted order
  tranche 2    500 matchups, `random.Random(20270502).sample` of the off-schedule matchups the generation
               did not take, in sorted order

A matchup is written as one tab-separated row, the format `--pairs-file` takes; the same draw orients
each row (which deck is the row's first) by a coin from the same generator, so neither deck order nor seat
follows the decks' names. The run plays each row five times in each seat (games-per-pair 5, the row of
game i being i // 5).

The schedule is `scripts/final_read.py`'s default `--pairs-file`, the 200 ordered rows of 195 unordered
matchups that every read of the pilot is on (and the 12-05 read was on). The files and their SHA-256 are
written under `data/pool/lookahead-pilot/`, with `pairs.json` recording the pool version, the schedule's
path and hash, the seeds and the counts. `--check` rebuilds the draw and compares it with the files on disk
(exit 1 on any difference), which the generation script runs before it plays.

    uv run python scripts/lookahead_pairs.py            # write the files
    uv run python scripts/lookahead_pairs.py --check    # rebuild and compare; write nothing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from itertools import combinations
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCHEDULE = "data/runs/d5arm-d0-s0-20260714-143546/pairs.txt"  # final_read.py's default --pairs-file
OUT_DIR = "data/pool/lookahead-pilot"
TRANCHES = (("gen", 20270501), ("t2", 20270502))
N_PAIRS = 500


def read_pairs(path: Path) -> list[tuple[str, str]]:
    rows = []
    for line in path.read_text().splitlines():
        if line.strip():
            a, b = line.split("\t")
            rows.append((a, b))
    return rows


def unordered(rows) -> set[tuple[str, str]]:
    return {(min(a, b), max(a, b)) for a, b in rows}


def draw(decks: list[str], schedule: set[tuple[str, str]], tranches=TRANCHES, n: int = N_PAIRS
         ) -> dict[str, list[tuple[str, str]]]:
    """{tranche: rows}: each tranche `n` unordered matchups of `decks`, none on `schedule` and none in an
    earlier tranche, drawn by its own seed from the remaining matchups in sorted order."""
    if len(set(decks)) != len(decks):
        raise ValueError("a deck is named twice")
    left = sorted(set(combinations(sorted(decks), 2)) - schedule)
    out: dict[str, list[tuple[str, str]]] = {}
    for name, seed in tranches:
        rng = random.Random(seed)
        if len(left) < n:
            raise ValueError(f"tranche {name}: {len(left)} matchups left, {n} asked for")
        took = rng.sample(left, n)
        out[name] = [(b, a) if rng.random() < 0.5 else (a, b) for a, b in took]
        gone = set(took)
        left = [m for m in left if m not in gone]
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text_of(rows: list[tuple[str, str]]) -> str:
    # the harness's own format (anvil.bridge.harness.pairs.write_pairs_file)
    return "".join(f"{a}\t{b}\n" for a, b in rows)


def build(root: Path = REPO) -> tuple[dict[str, str], dict]:
    """({file name: text}, the pairs.json record), from the pinned pool and the schedule under `root`."""
    version = (root / "data/pool/CURRENT").read_text().strip()
    pool = json.loads((root / f"data/pool/pool-{version}.json").read_text())
    decks = [d["file"] for d in pool["decks"]]
    sched_path = root / SCHEDULE
    schedule = unordered(read_pairs(sched_path))
    drawn = draw(decks, schedule)
    files = {f"pairs-{name}-{seed}.txt": text_of(drawn[name]) for name, seed in TRANCHES}
    record = {
        "doc": "docs/design/v2-lookahead-pilot.md, The games; written by scripts/lookahead_pairs.py",
        "pool_version": version,
        "decks": len(decks),
        "unordered_matchups": len(decks) * (len(decks) - 1) // 2,
        "schedule": SCHEDULE,
        "schedule_sha256": sha256(sched_path),
        "schedule_rows": len(read_pairs(sched_path)),
        "schedule_unordered": len(schedule),
        "tranches": {
            name: {"file": f"{OUT_DIR}/pairs-{name}-{seed}.txt", "seed": seed, "pairs": N_PAIRS,
                   "sha256": hashlib.sha256(files[f"pairs-{name}-{seed}.txt"].encode()).hexdigest()}
            for name, seed in TRANCHES
        },
    }
    return files, record


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="rebuild and compare with the files on disk; write nothing")
    ap.add_argument("--root", type=Path, default=REPO)
    a = ap.parse_args()
    files, record = build(a.root)
    out = a.root / OUT_DIR
    rec_text = json.dumps(record, indent=1) + "\n"
    if a.check:
        bad = [n for n, t in files.items() if not (out / n).exists() or (out / n).read_text() != t]
        if not (out / "pairs.json").exists() or (out / "pairs.json").read_text() != rec_text:
            bad.append("pairs.json")
        if bad:
            print(f"lookahead_pairs: differs from the rebuild: {', '.join(bad)}", file=sys.stderr)
            raise SystemExit(1)
        print(f"lookahead_pairs: {', '.join(sorted(files))} and pairs.json match the rebuild")
        return
    out.mkdir(parents=True, exist_ok=True)
    for n, t in files.items():
        (out / n).write_text(t)
    (out / "pairs.json").write_text(rec_text)
    for name, t in record["tranches"].items():
        print(f"{name}: {t['file']} {t['pairs']} pairs, seed {t['seed']}, sha256 {t['sha256']}")


if __name__ == "__main__":
    main()
