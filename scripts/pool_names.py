"""Write a pool's card names, one a line, in name order (interface version 6, point 8; v2-interface.md).

    uv run python scripts/pool_names.py [--format dc|precon] [--check]

v2's seat names a card from the faces of the game's pool that pass the engine's
test (the fork's V2Names); the harness passes this list with -Danvil.v2.names
(`--v2-names`, defaulting to this file). The pool is the format's card list and
is public, held-out decks' cards among it. The names are the pinned manifest's
cards, a split or double-faced card by its first face: the fork resolves a face's
name to the whole card and offers each of its faces that passes the test.
Written to `<pool dir>/pool-<version>-names.txt`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.pool import current_manifest_path  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--format", default="dc")
    ap.add_argument("--check", action="store_true", help="write nothing; fail when the file on disk differs")
    a = ap.parse_args()
    manifest = current_manifest_path(a.format)
    pool = json.loads(manifest.read_text())
    names = sorted(pool["pool"])
    out = manifest.with_name(f"pool-{pool['pool_version']}-names.txt")
    text = "".join(n + "\n" for n in names)
    print(f"{a.format}/{pool['pool_version']}: {len(names)} names -> {out}")
    if a.check:
        same = out.exists() and out.read_text(encoding="utf-8") == text
        print("the file on disk is this list" if same else "the file on disk is another list")
        return 0 if same else 1
    out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
