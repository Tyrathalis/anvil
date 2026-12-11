"""Reading a run's callback census, compressed or not.

A worker writes `workers/inv-*/census.jsonl`. `scripts/census_compress.sh`
turns a closed run's files into `census.jsonl.zst` in place (registry item
O-058), so a reader of closed runs finds either form through these two
functions and never an empty glob.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path


def census_files(run_dir: str | Path) -> list[Path]:
    """Every census file of a run, one per worker, in either form. A run
    with a single top-level census returns that file alone."""
    run = Path(run_dir)
    for name in ("census.jsonl", "census.jsonl.zst"):
        if (run / name).exists():
            return [run / name]
    found = {p.parent: p for p in run.glob("workers/inv-*/census.jsonl.zst")}
    found.update({p.parent: p for p in run.glob("workers/inv-*/census.jsonl")})
    return [found[k] for k in sorted(found)]


def census_lines(path: str | Path) -> Iterator[str]:
    """The lines of one census file, streamed."""
    path = Path(path)
    if path.suffix == ".zst":
        import zstandard

        with path.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as rd:
            yield from io.TextIOWrapper(rd, encoding="utf-8")
    else:
        with path.open() as f:
            yield from f
