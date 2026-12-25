"""Extend an ability table with the keys of a newer AnvilRun -abilities dump (ADR-0110
addendum 09-16: the 16 keys the upstream merge added; ADR-0105 for the table itself).

The base table's rows are copied byte for byte and only the keys it lacks are embedded
(`anvil.encoder.extend`, which holds the checks). v2's tables are extended from games by
`scripts/extend_v2_tables.py`.

    uv run python scripts/extend_ability_table.py --base data/embeddings/abil-cf2ca6ba-b3s2-qwen3 \
        --dump data/runs/build4-abilities/abilities-8137d0c41c.jsonl --out abil-cf2ca6ba-b4-qwen3
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="the table stem to extend")
    ap.add_argument("--dump", nargs="*", default=[], help="AnvilRun -abilities jsonl file(s)")
    ap.add_argument("--stores", nargs="*", default=[], help="ingested store dirs whose abil side tables to fold in (in-play keys)")
    ap.add_argument("--out", required=True, help="output stem (basename under data/embeddings)")
    ap.add_argument("--model", default="qwen3")
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--sample", type=int, default=16, help="base keys re-embedded for the revision check")
    a = ap.parse_args()

    from anvil.encoder.__main__ import EMBED_DIR, _load_abilities
    from anvil.encoder.extend import extend

    table = _load_abilities([Path(p) for p in a.dump], [Path(p) for p in a.stores])
    have = set(json.loads((REPO / f"{a.base}.json").read_text())["keys"])
    new = {k: r for k, r in table.items() if k not in have}
    print(f"[extend] base {len(have)} keys; dump {len(table)} keys; new {len(new)}")
    for k in sorted(new):
        print(f"  + {k} {new[k]['host']} {new[k]['kind']}")
    extend(REPO / a.base, EMBED_DIR / a.out, "keys", {k: r["txt"] for k, r in new.items()}, [*a.dump, *a.stores],
           {"hosts": {k: r["host"] for k, r in new.items()}, "kinds": {k: r["kind"] for k, r in new.items()}},
           a.model, a.batch, a.sample)


if __name__ == "__main__":
    main()
