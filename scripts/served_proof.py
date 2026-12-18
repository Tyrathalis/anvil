"""The served proof of a fork commit (m14-plan.md, Build 1; ADR-0144, point 3).

The forkcheck's trace hashes are of heuristic seats and do not see a served seat. This proof plays
`big-run/iter-405` through the old bridge on fixed seeds, with one worker on a model server of its own,
and compares two runs game by game: the game's result row, every record of its observation frame
(the observation and options of each ask, the server's answer and what the engine took from it), and
its census rows. Two jars pass when every game is the same in all three. A record's top-level `ms`, a
wall time, and the `game` record's `fork_commit` are left out of the comparison, and nothing else is.

The proof means nothing until its null holds, which is the same jar run twice.

    uv run python scripts/served_proof.py run --tag <tag> --jar <jar> [--forge-dir <worktree>] [--port N]
    uv run python scripts/served_proof.py compare <tag-a> <tag-b> [--null <tag-a's second run>]

`run` plays `--games` games on each seat (default 100, one game a deck pair) on the seed base 20261217,
which no read uses. `compare` exits 0 when every game it counts is the same, 3 when one differs and 2
when the two runs do not hold the same games.

The null of 12-17 (the pin's jar twice, `null-a` and `null-b`) was 199 of 200 games the same. The one
that differed, seat 0's game 30, had the same result and the same count of records. The heuristic seat's
listing gave the alike land plays of its Icetill Explorers in another order, and the seat, which takes
the first, played its land by another Explorer: the order of a hash map whose key hashes a class's
identity, which two launches of one JVM do not share (`O-125`). With `--null`, a game that differs
between the first run and a second run of its own jar is set aside and named, and the rest are counted:
the seeds are fixed, so the game that is not stable is the same game every time. A game set aside is
not shown to be the same, and the count says how many were.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import zstandard

REPO = Path(__file__).resolve().parent.parent
RUNS = REPO / "data/runs"
CKPT = "data/training/big-run/iter-405/train/last.pt"
ABIL = "data/embeddings/abil-cf2ca6ba-m14-qwen3"
SEED_BASE = 20261217
# wall time, which is not the game
GAME_ROW_DROPS = ("ms",)


def arms(tag: str) -> dict[int, Path]:
    out = {}
    for seat in (0, 1):
        found = sorted(RUNS.glob(f"sp-{tag}arm-s{seat}-*"))
        if not found:
            sys.exit(f"no run sp-{tag}arm-s{seat}-* under {RUNS}")
        out[seat] = found[-1]
    return out


def game_rows(run: Path) -> dict[int, dict]:
    rows = {}
    for p in sorted(run.glob("workers/inv-*/games.jsonl")):
        for line in p.open():
            r = json.loads(line)
            rows[r["i"]] = {k: v for k, v in r.items() if k not in GAME_ROW_DROPS}
    return rows


def frames(run: Path) -> dict[int, tuple[Path, dict]]:
    out = {}
    for p in sorted(run.glob("workers/inv-*/obs.idx.jsonl")):
        for line in p.open():
            r = json.loads(line)
            out[r["g"]] = (p.parent / "obs.zst", r)
    return out


def frame_lines(where: tuple[Path, dict]) -> list[bytes]:
    path, r = where
    with path.open("rb") as f:
        f.seek(r["off"])
        raw = zstandard.ZstdDecompressor().decompress(f.read(r["clen"]), max_output_size=r["rlen"])
    return [timeless(x) for x in raw.split(b"\n")]


def census(run: Path) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    for p in sorted(run.glob("workers/inv-*/census.jsonl")):
        for line in p.open():
            try:
                g = json.loads(line)["g"]
            except (json.JSONDecodeError, KeyError):
                continue
            out.setdefault(g, []).append(str(timeless(line)))
    return out


def timeless(line):
    """A record without what is not the game: a top-level `ms`, the wall time of a game or of a call,
    and the `game` record's `fork_commit`, which names the jar and differs between two jars by design."""
    is_bytes = isinstance(line, bytes)
    text = line.decode() if is_bytes else line
    if '"ms":' not in text and '"fork_commit":' not in text:
        return line
    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        return line
    if not isinstance(d, dict):
        return line
    d.pop("ms", None)
    if d.get("k") == "game":
        d.pop("fork_commit", None)
    out = json.dumps(d, sort_keys=True)
    return out.encode() if is_bytes else out


def first_diff(a: list, b: list) -> int:
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return i
    return min(len(a), len(b))


def kind_of(line: bytes | str) -> str:
    try:
        d = json.loads(line)
    except (json.JSONDecodeError, TypeError):
        return "?"
    return f"{d.get('k', 'census')}:{d.get('m', '')}"


def differing(tag_a: str, tag_b: str) -> tuple[int, dict[tuple[int, int], dict]] | None:
    """(games compared, {(seat, game): what differs}) for two runs, or None when they do not hold the
    same games."""
    a_arms, b_arms = arms(tag_a), arms(tag_b)
    total = 0
    out: dict[tuple[int, int], dict] = {}
    for seat in (0, 1):
        ra, rb = a_arms[seat], b_arms[seat]
        ga, gb = game_rows(ra), game_rows(rb)
        if set(ga) != set(gb) or not ga:
            print(f"seat {seat}: the runs hold {len(ga)} and {len(gb)} games, not the same set")
            return None
        fa, fb = frames(ra), frames(rb)
        ca, cb = census(ra), census(rb)
        if set(fa) != set(ga) or set(fb) != set(gb):
            print(f"seat {seat}: a game has no observation frame ({len(fa)} and {len(fb)} frames for {len(ga)} games)")
            return None
        for g in sorted(ga):
            total += 1
            bad = []
            if ga[g] != gb[g]:
                bad.append("result")
            la, lb = frame_lines(fa[g]), frame_lines(fb[g])
            if hashlib.sha256(b"\n".join(la)).digest() != hashlib.sha256(b"\n".join(lb)).digest():
                bad.append("frame")
            if ca.get(g) != cb.get(g):
                bad.append("census")
            if bad:
                out[seat, g] = {"bad": bad, "la": la, "lb": lb, "ca": ca.get(g, []), "cb": cb.get(g, []),
                                "ga": ga[g], "gb": gb[g]}
    return total, out


def compare(tag_a: str, tag_b: str, show: int, nulls: list[str] | None = None) -> int:
    got = differing(tag_a, tag_b)
    if got is None:
        return 2
    total, diffs = got
    unstable: set[tuple[int, int]] = set()
    for n in nulls or []:
        null = differing(tag_a, n)
        if null is None:
            return 2
        unstable |= set(null[1])
    by_part = {"result": 0, "frame": 0, "census": 0}
    first_kinds: dict[str, int] = {}
    for (seat, g), d in diffs.items():
        bad, la, lb = d["bad"], d["la"], d["lb"]
        mark = " (not stable in the null)" if (seat, g) in unstable else ""
        if not mark:
            for part in bad:
                by_part[part] += 1
        if "frame" in bad:
            i = first_diff(la, lb)
            k = kind_of(la[i]) if i < len(la) else "end"
            if not mark:
                first_kinds[k] = first_kinds.get(k, 0) + 1
            if show > 0:
                show -= 1
                n_diff = sum(1 for x, y in zip(la, lb, strict=False) if x != y) + abs(len(la) - len(lb))
                print(f"seat {seat} game {g}{mark}: {'+'.join(bad)}; {n_diff} records differ, the first is "
                      f"record {i} of {len(la)}/{len(lb)} ({k})")
                if i < len(la) and i < len(lb):
                    j = first_diff(la[i], lb[i])
                    print(f"   a: ...{la[i][max(0, j - 160):j + 160]!r}")
                    print(f"   b: ...{lb[i][max(0, j - 160):j + 160]!r}")
                else:
                    print("   one frame ends here")
        elif show > 0:
            show -= 1
            print(f"seat {seat} game {g}{mark}: {'+'.join(bad)}")
            if "census" in bad:
                ca, cb = d["ca"], d["cb"]
                i = first_diff(ca, cb)
                print(f"   a: {ca[i][:300] if i < len(ca) else '<end>'}")
                print(f"   b: {cb[i][:300] if i < len(cb) else '<end>'}")
            else:
                print(f"   a: {d['ga']}\n   b: {d['gb']}")
    counted = total - len(unstable)
    same = counted - len(set(diffs) - unstable)
    print(f"served proof {tag_a} against {tag_b}: {same}/{counted} games the same "
          f"(differing in result {by_part['result']}, frame {by_part['frame']}, census {by_part['census']})")
    if nulls:
        where = ", ".join(f"seat {s} game {g}" for s, g in sorted(unstable)) or "none"
        print(f"set aside, {len(unstable)} of {total} games that differ between {tag_a} and its null "
              f"{'/'.join(nulls)}: {where}")
    if first_kinds:
        print("first differing frame record, by kind: "
              + ", ".join(f"{k} {n}" for k, n in sorted(first_kinds.items(), key=lambda kv: -kv[1])))
    return 0 if same == counted else 3


def run(a) -> int:
    jar = Path(a.jar).resolve()
    if not jar.exists():
        sys.exit(f"no jar at {jar}")
    env = dict(os.environ)
    if a.forge_dir:
        env["FORGE_DIR"] = str(Path(a.forge_dir).resolve())
    cmd = [
        sys.executable, "scripts/final_read.py", "--ckpt", CKPT, "--name", f"sp-{a.tag}",
        "--games", str(a.games), "--games-per-pair", "1", "--workers", "1", "--servers", "1",
        "--chunk", str(a.games), "--port", str(a.port), "--seed-base", str(SEED_BASE),
        "--jar", str(jar), "--skip-ante", "--quiet", "--no-yield-gpu", "--server-args", f"--abilities {ABIL}",
    ]
    print(" ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=REPO, env=env, check=False).returncode


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--tag", required=True)
    r.add_argument("--jar", required=True)
    r.add_argument("--games", type=int, default=100, help="games on each seat")
    r.add_argument("--port", type=int, default=50291)
    r.add_argument("--forge-dir", default=None, help="the worktree at the jar's commit (FORGE_DIR)")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--show", type=int, default=5, help="differing games to print")
    c.add_argument("--null", action="append", default=[],
                   help="a second run of a's jar; a game that differs between a and it is set aside (repeatable)")
    a = ap.parse_args()
    sys.exit(run(a) if a.cmd == "run" else compare(a.a, a.b, a.show, a.null))


if __name__ == "__main__":
    main()
