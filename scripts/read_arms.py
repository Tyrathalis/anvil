"""The run directories a read or a launch produced, named from its own records and checked complete (a utility
for the read scripts).

A script that resolves an arm by `ls -dt <prefix>* | head -1` takes whatever sorts newest: an earlier launch
under the same name, or a longer name that shares the prefix. This resolves in two ways and refuses when the
answer is not the one launch asked about.

  --read NAME     the two seat arms of a `scripts/final_read.py --name NAME` read, from the report that read
                  wrote (`data/runs/NAME-arms-report.json`, key `runs`). The report is not older than the
                  stamp and each `run.json` names purpose `NAMEarm-s<seat>`. Prints `<s0 dir>,<s1 dir>`.
  --purpose P     the one harness run of purpose P created at or after the stamp. Prints its directory.

Every run resolved is checked complete. The harness exits 0 after a STOP with games outstanding, so a run
directory is not proof of a finished run: it must have `games.jsonl`, the seed base asked for, and every index
of its range either in `games.jsonl` or in `skips.json` (the range is the manifest's, or `--start-index` and
`--games` when given, which the manifest must then match). Where the workers' own files are on disk the
resume check of `anvil.training.selfplay.batches_short` must agree.

The stamp is a file the calling script touches before it launches (`--after FILE`). It is required with
--purpose and optional with --read, where a read on file from an earlier day is resolved with no stamp.
The stamp-and-time test is a consistency check, not a launch identity: two launches of one purpose in the same
second, or a resumed run (whose `created` is its first launch's), are not told apart by it.

Usage (from the repo root; paths print as `data/runs/...`):
  touch "$OUT/plain.start"; uv run python scripts/final_read.py --name promo-x ...
  uv run python scripts/read_arms.py --read promo-x --after "$OUT/plain.start" --seed-base 20261107
  uv run python scripts/read_arms.py --purpose v2drift-b96k --after "$D/drift.start" --seed-base 20270315 \
      --start-index 0 --games 480
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

RUNS = Path("data/runs")


def _manifest(run_dir: Path) -> dict:
    path = run_dir / "run.json"
    if not path.exists():
        raise SystemExit(f"read_arms: {run_dir} has no run.json")
    return json.loads(path.read_text())


def check_complete(run_dir: Path, seed_base: int | None = None, start_index: int | None = None,
                   games: int | None = None) -> None:
    """Exit unless the run played or explicitly skipped every game of its range, on the seed base asked for."""
    man = _manifest(run_dir)
    if seed_base is not None and man.get("seed_base") != seed_base:
        raise SystemExit(f"read_arms: {run_dir} ran on seed base {man.get('seed_base')}, not {seed_base}")
    start, n = man.get("start_index") or 0, man["games"]
    if (start_index is not None and start != start_index) or (games is not None and n != games):
        raise SystemExit(f"read_arms: {run_dir} is {n} games from index {start}, not {games} from {start_index}")
    if not (run_dir / "games.jsonl").exists():
        raise SystemExit(f"read_arms: {run_dir} has no games.jsonl; the run did not finish")
    have = {json.loads(line)["i"] for line in (run_dir / "games.jsonl").read_text().splitlines() if line.strip()}
    skips = run_dir / "skips.json"
    have |= set(json.loads(skips.read_text())["indices"]) if skips.exists() else set()
    want = set(range(start, start + n))
    if have != want:
        missing, extra = sorted(want - have), sorted(have - want)
        raise SystemExit(f"read_arms: {run_dir} is not complete: {len(missing)} of {n} games neither played nor "
                         f"skipped (first {missing[:5]}), {len(extra)} outside its range")
    if any(run_dir.glob("workers/inv-*/games.jsonl")):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from anvil.training.selfplay import batches_short

        if short := batches_short([run_dir]):
            raise SystemExit(f"read_arms: {run_dir} has games still to play by its workers' files: {short[0][1]} of {short[0][2]}")


def read_arms(name: str, after: Path | None, seed_base: int | None, runs: Path = RUNS) -> list[Path]:
    report = runs / f"{name}-arms-report.json"
    if not report.exists():
        raise SystemExit(f"read_arms: no report {report}; the read {name} did not finish")
    if after is not None and report.stat().st_mtime < after.stat().st_mtime:
        raise SystemExit(f"read_arms: {report} is older than {after}; it is an earlier read's, not this launch's")
    dirs = [Path(d) for d in json.loads(report.read_text()).get(name, {}).get("runs", [])]
    if len(dirs) != 2:
        raise SystemExit(f"read_arms: {report} names {len(dirs)} runs for {name}; a read has one for each seat")
    for seat, d in enumerate(dirs):
        man = _manifest(d)
        if man.get("purpose") != f"{name}arm-s{seat}":
            raise SystemExit(f"read_arms: {d} has purpose {man.get('purpose')!r}, not {name}arm-s{seat}")
        check_complete(d, seed_base)
    return dirs


def purpose_run(purpose: str, after: Path, seed_base: int | None = None, start_index: int | None = None,
                games: int | None = None, runs: Path = RUNS) -> Path:
    # run.json stamps whole seconds of local time
    since = datetime.datetime.fromtimestamp(int(after.stat().st_mtime))
    found = []
    for d in sorted(runs.glob(f"{purpose}-*")):
        if not (d / "run.json").exists():
            continue
        man = _manifest(d)
        if man.get("purpose") == purpose and datetime.datetime.fromisoformat(man["created"]) >= since:
            found.append(d)
    if len(found) != 1:
        names = ", ".join(d.name for d in found) or "none"
        raise SystemExit(f"read_arms: {len(found)} runs of purpose {purpose} since {since.isoformat()} ({names}); expected one")
    check_complete(found[0], seed_base, start_index, games)
    return found[0]


def main() -> None:
    ap = argparse.ArgumentParser(description="the run directories a read or a launch produced, checked complete")
    how = ap.add_mutually_exclusive_group(required=True)
    how.add_argument("--read", metavar="NAME", help="a final_read.py read's two seat arms, from its arms report")
    how.add_argument("--purpose", help="the one harness run of this purpose created since --after")
    ap.add_argument("--after", type=Path, help="a file touched before the launch")
    ap.add_argument("--seed-base", type=int, help="refuse a run on another seed base")
    ap.add_argument("--start-index", type=int, help="with --purpose: refuse a run that starts at another index")
    ap.add_argument("--games", type=int, help="with --purpose: refuse a run of another game count")
    a = ap.parse_args()
    if a.after is not None and not a.after.exists():
        raise SystemExit(f"read_arms: no stamp file {a.after}")
    if a.read:
        print(",".join(map(str, read_arms(a.read, a.after, a.seed_base))))
    else:
        if a.after is None:
            ap.error("--purpose needs --after")
        print(purpose_run(a.purpose, a.after, a.seed_base, a.start_index, a.games))


if __name__ == "__main__":
    main()
