"""The matchups of the held-out read (docs/design/precon-benchmark.md): a held-out precon deck against a training deck.

    uv run python scripts/v2_heldout_pairs.py --games <a seat> --seed <seed base> --out <directory>

It writes `pairs-s0.txt` and `pairs-s1.txt`, the same matchups with the held-out deck in seat 0 and in seat 1, one game
a matchup. The schedule is `anvil.bridge.harness.pairs.heldout_schedule`, a pure function of the pool, the count and
the seed. A file that is there with other matchups is refused, since a resumed read plays by it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.bridge.harness.pairs import heldout_schedule, write_pairs_file  # noqa: E402
from anvil.pool import current_manifest, verify_installed_decks  # noqa: E402
from anvil.pool.precon.holdout import select  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    pool = current_manifest("precon")
    problems = verify_installed_decks([d["file"] for d in pool["decks"]], format="precon")
    if problems:
        raise SystemExit(f"the installed decks are not the pool's: {problems[:5]}")
    held, train = ([d["file"] for d in select(pool["decks"], side, "precon", pool["pool_version"])[0]]
                   for side in ("heldout", "train"))
    pairs = heldout_schedule(held, train, a.games, a.seed)
    for name, mine in (("pairs-s0.txt", pairs), ("pairs-s1.txt", [(t, h) for h, t in pairs])):
        path, new = a.out / name, a.out / f".{name}"
        write_pairs_file(new, mine)
        if path.exists() and path.read_bytes() != new.read_bytes():
            raise SystemExit(f"{path} holds other matchups; it is not rewritten")
        new.replace(path)
    print(f"{len(pairs)} matchups of {len(held)} held-out and {len(train)} training decks, in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
