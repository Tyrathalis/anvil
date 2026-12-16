"""Dump the engine's callbacks, cost parts and event kinds from a Forge jar (ADR-0144, point 1).

The v2 interface freeze keeps the list of every overridable method of
`forge.game.player.PlayerController` at the pin in
`anvil/v2/contract/engine_callbacks.txt`. The callback catalogue
(`callbacks.yaml`) is tested against that file, so a callback the engine adds,
drops or changes at a merge fails a test instead of being answered silently
(contracts 2.9, the coverage test).

Run it at a fork bump:

    uv run python scripts/v2_engine_callbacks.py --jar <jar> --commit <fork commit>

It reads the class with `javap` and writes one line a method:
`abstract|concrete <name>(<erased parameter types>) -> <erased return type>`.

Two more lists are written beside it, read the same way: `engine_cost_parts.txt`
(the cost-part kinds of `ICostVisitor`, each a cost pick the controller's cost
decisions can be asked) and `engine_events.txt` (the event bus's kinds of
`IGameEventVisitor`, each with its record's fields).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

CLASS = "forge.game.player.PlayerController"
OUT = Path(__file__).resolve().parent.parent / "anvil/v2/contract/engine_callbacks.txt"


def erase(t: str) -> str:
    """A type's simple name with its generic arguments dropped."""
    depth, out = 0, []
    for ch in t:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif depth == 0:
            out.append(ch)
    t = "".join(out).strip()
    t = re.sub(r"^(final\s+)", "", t)
    return re.sub(r"[\w.]+[.$](\w+)", r"\1", t)


def split_params(s: str) -> list[str]:
    parts, depth, cur = [], 0, []
    for ch in s:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur))
    return [erase(p) for p in parts]


def callbacks(jar: Path) -> list[str]:
    text = subprocess.run(
        ["javap", "-protected", "-cp", str(jar), CLASS],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    lines = []
    for raw in text.splitlines():
        raw = raw.strip().rstrip(";")
        m = re.match(r"(public|protected)\s+(.*?)\s*([\w$]+)\((.*)\)$", raw)
        if not m:
            continue
        mods, name, params = m.group(2), m.group(3), m.group(4)
        words = mods.split()
        if "static" in words or "final" in words or name == "PlayerController":
            continue
        kind = "abstract" if "abstract" in words else "concrete"
        ret = mods
        for w in ("abstract", "synchronized"):
            ret = re.sub(rf"\b{w}\b", "", ret)
        ret = re.sub(r"^\s*<[^()]*?>\s+(?=\S)", "", ret.strip()) if ret.strip().startswith("<") else ret
        lines.append(f"{kind} {name}({','.join(split_params(params))}) -> {erase(ret)}")
    return sorted(lines, key=lambda s: s.split(" ", 1)[1])


def javap(jar: Path, cls: str, private: bool = False) -> str:
    flag = ["-p"] if private else []
    return subprocess.run(
        ["javap", *flag, "-cp", str(jar), cls], check=True, capture_output=True, text=True
    ).stdout


def visited(jar: Path, visitor: str) -> list[str]:
    """The fully qualified classes a visitor interface has a `visit` method for."""
    return sorted(set(re.findall(r"visit\(([\w.$]+)\)", javap(jar, visitor))))


def cost_parts(jar: Path) -> list[str]:
    return [c.rsplit(".", 1)[1] for c in visited(jar, "forge.game.cost.ICostVisitor")]


def events(jar: Path) -> list[str]:
    rows = []
    for cls in visited(jar, "forge.game.event.IGameEventVisitor"):
        fields = re.findall(r"private final ([^;]+?) (\w+);", javap(jar, cls, private=True))
        name = cls.rsplit(".", 1)[1].removeprefix("GameEvent")
        rows.append(f"{name}({','.join(f'{n}:{erase(t)}' for t, n in fields)})")
    return sorted(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--jar", required=True, type=Path)
    ap.add_argument("--commit", required=True, help="the fork commit the jar was built from")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    rows = callbacks(a.jar)
    a.out.write_text(
        f"# {CLASS} at fork commit {a.commit}; written by scripts/v2_engine_callbacks.py\n"
        + "\n".join(rows)
        + "\n"
    )
    print(f"wrote {len(rows)} callbacks to {a.out}", file=sys.stderr)
    for name, lines, cls in (
        ("engine_cost_parts.txt", cost_parts(a.jar), "forge.game.cost.ICostVisitor"),
        ("engine_events.txt", events(a.jar), "forge.game.event.IGameEventVisitor"),
    ):
        out = a.out.with_name(name)
        out.write_text(
            f"# {cls} at fork commit {a.commit}; written by scripts/v2_engine_callbacks.py\n"
            + "\n".join(lines)
            + "\n"
        )
        print(f"wrote {len(lines)} lines to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
