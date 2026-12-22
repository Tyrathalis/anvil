"""Version 5's own frozen frame checker on version 6's frames (docs/design/v2-interface.md, the bar of version 6).

The checker is `scripts/v2_frame_check.py` of Anvil's commit 8017bd2, read from a checkout of that commit with that
commit's contract beside it, so nothing of version 6's reader or checker is in it. A version 6 frame is first taken
back to version 5's shape: the fields and marks version 6 added are left out, and nothing else is changed. What those
fields say is held by version 6's checker alone. One message of version 5's is set aside, and only for an ask that
carried excluded answers: that it is forced with more than one legal answer, which version 5 counts with the excluded
ones among them. The report prints how many were set aside.

    uv run python scripts/v2_v5_check.py <run> --checkout <dir> [--jobs N] [--games N]

`--jobs` splits the games among processes, each of which prints its own report; the exit code is 0 only where every
one of them found no problem.
"""

from __future__ import annotations

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterator

COMMIT = "8017bd2"
ENT = ("ty", "col", "kw", "face")               # points 4 and 11: public characteristics and the face-down key
DEC = ("out", "trunc")                          # point 1: what is excluded, and what is closed short
PILE = ("cards", "cnt")                         # point 8: what a pile holds
MARK = ("fail", "closed")                       # point 1: the failed prefix of an undone action


FORCED = "marked forced with more than one legal answer"


def bare(v: Any) -> Any:
    """A value with a face-down card's own ability key in the key's place, as version 5 wrote it (point 4)."""
    if isinstance(v, list):
        return [bare(x) for x in v]
    if isinstance(v, dict):
        own = v.get("face")
        out = {k: bare(x) for k, x in v.items() if not (k == "face" and isinstance(x, dict))}
        return {**out, "ak": own["ak"]} if isinstance(own, dict) else out
    return v


def to_v5(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in records:
        if r["k"] == "mark" and r["m"] == "drop":
            continue                            # point 10: an attempt that did not stand inside an action that did
        was = r
        r = bare(r)
        if r["k"] == "game":
            r["sv"] = r["iv"] = 5
        elif r["k"] == "dec":
            r = {k: v for k, v in r.items() if k not in DEC}
            r["opts"] = [{**o, "f": {k: v for k, v in o["f"].items() if k not in PILE}} if o.get("f") else o
                         for o in r.get("opts", [])]
            if "opts" not in was:
                del r["opts"]
            if r.get("obs"):
                r["obs"] = {**r["obs"], "ents": [{k: v for k, v in e.items() if k not in ENT} for e in r["obs"]["ents"]]}
        elif r["k"] == "mark":
            r = {k: v for k, v in r.items() if k not in MARK}
        out.append(r)
    return out


def child(a: argparse.Namespace) -> int:
    sys.path.insert(0, str(a.checkout))
    spec = importlib.util.spec_from_file_location("v5_frame_check", a.checkout / "scripts" / "v2_frame_check.py")
    assert spec and spec.loader
    v5: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v5)
    theirs = Path(v5.C.__file__).resolve()
    if a.checkout.resolve() not in theirs.parents:
        print(f"the contract read is {theirs}, not the checkout's")
        return 2
    whole = v5.frames
    excluded: set[int] = set()          # the asks of the game under way that carried excluded answers
    aside = [0]
    theirs_ask = v5.C.check_ask

    def check_ask(dec: dict[str, Any]) -> list[str]:
        bad = theirs_ask(dec)
        kept = [b for b in bad if not (b == FORCED and dec["s"] in excluded)]
        aside[0] += len(bad) - len(kept)
        return kept

    v5.C.check_ask = check_ask

    def frames(run: Path) -> Iterator[tuple[str, int, list[dict[str, Any]]]]:
        for n, (worker, g, records) in enumerate(whole(run)):
            if n % a.jobs == a.shard and not (a.games and n >= a.games):
                excluded.clear()
                excluded.update(r["s"] for r in records if r["k"] == "dec" and r.get("out"))
                yield worker, g, to_v5(records)

    v5.frames = frames
    sys.argv = ["v2_frame_check.py", str(a.run)]
    code = v5.main()
    print(f"asks forced once their excluded answers are left out, set aside: {aside[0]}")
    return code


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--checkout", type=Path, required=True, help=f"a checkout of {COMMIT}")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--games", type=int, default=0, help="stop after this many games")
    ap.add_argument("--shard", type=int, default=-1, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.shard >= 0:
        return child(a)
    head = subprocess.run(["git", "-C", str(a.checkout), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    dirty = subprocess.run(["git", "-C", str(a.checkout), "diff", "--name-only", "HEAD"], capture_output=True,
                           text=True).stdout
    if not head.startswith(COMMIT) or dirty:
        print(f"{a.checkout} is not a clean checkout of {COMMIT}")
        return 2
    args = [sys.executable, __file__, str(a.run), "--checkout", str(a.checkout), "--jobs", str(a.jobs), "--games",
            str(a.games)]
    running = [subprocess.Popen([*args, "--shard", str(k)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
               for k in range(a.jobs)]
    codes = []
    for p in running:
        said, _ = p.communicate()
        codes.append(p.returncode)
        print(said)
    failed = [k for k, c in enumerate(codes) if c]
    print(f"version 5's checker: {a.jobs - len(failed)} of {a.jobs} parts found no problem"
          + (f"; parts {failed} did not pass" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
