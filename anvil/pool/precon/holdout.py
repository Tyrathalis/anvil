"""The precon pool's held-out decks: a fixed draw across the benchmark's eras.

A held-out deck stays in the pool, so its cards keep their rows in the card
table, and it is left out of the pairs training games are drawn from. The
draw is a pure function of the pool version and each deck's id: within an
era the decks are ranked by `sha256("<pool_version>:<deck_id>")` and the
lowest `per_era` are held out. No seed is chosen, so none can be chosen after
a look at what it gives, and no random number generator's version is in it.

The eras are the benchmark's (ADR-0140). The decision to hold decks out is
the user's of 12-19 (docs/ops/precon-pool-prep-2026-12-19.md).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from anvil.pool import current_manifest, pool_dir

ERAS: tuple[tuple[int, int], ...] = ((2011, 2020), (2021, 2023), (2024, 2026))
PER_ERA = 6
SUBSETS = ("all", "train", "heldout")


def _era(year: int) -> str:
    for lo, hi in ERAS:
        if lo <= year <= hi:
            return f"{lo}-{hi}"
    raise SystemExit(f"a deck of {year} is in no era of {ERAS}: the eras are ADR-0140's and need a new one")


def _rank(pool_version: str, deck_id: str) -> str:
    return hashlib.sha256(f"{pool_version}:{deck_id}".encode()).hexdigest()


def draw(manifest: dict, per_era: int = PER_ERA) -> dict:
    """The holdout of `manifest`: `per_era` decks of each era, by the rule above."""
    version = manifest["pool_version"]
    by_era: dict[str, list[dict]] = {f"{lo}-{hi}": [] for lo, hi in ERAS}
    for d in manifest["decks"]:
        by_era[_era(d["year"])].append(d)
    held: list[dict] = []
    for era, decks in by_era.items():
        if len(decks) <= per_era:
            raise SystemExit(f"era {era} has {len(decks)} decks, and {per_era} cannot be held out of it")
        for d in sorted(decks, key=lambda d: _rank(version, d["deck_id"]))[:per_era]:
            held.append({k: d[k] for k in ("deck_id", "file", "name", "year", "commanders")} | {"era": era})
    held.sort(key=lambda d: d["deck_id"])
    ids = {d["deck_id"] for d in held}
    unseen = sorted(n for n, c in manifest["pool"].items() if set(c["sources"]) <= ids)
    return {
        "pool_version": version,
        "rule": "within an era, the per_era decks lowest by sha256('<pool_version>:<deck_id>')",
        "eras": [list(e) for e in ERAS],
        "per_era": per_era,
        "held_out": held,
        "counts": {
            "decks_held_out": len(held),
            "decks_train": len(manifest["decks"]) - len(held),
            "cards_in_no_train_deck": len(unseen),
            "pool_cards": len(manifest["pool"]),
        },
        "cards_in_no_train_deck": unseen,
    }


def holdout_path(format: str = "precon", version: str | None = None) -> Path:
    version = version or current_manifest(format)["pool_version"]
    return pool_dir(format) / f"holdout-{version}.json"


def write(per_era: int = PER_ERA, out_dir: Path | None = None) -> dict:
    """Write `holdout-<pool_version>.json` beside the slot's pinned manifest.
    A file already there is kept if it says the same and refused if it does not:
    a holdout that moves after a training game was drawn from it is no holdout."""
    out_dir = Path(out_dir) if out_dir else pool_dir("precon")
    version = (out_dir / "CURRENT").read_text().strip()
    manifest = json.loads((out_dir / f"pool-{version}.json").read_text())
    out = draw(manifest, per_era)
    text = json.dumps(out, indent=1, sort_keys=True) + "\n"
    path = out_dir / f"holdout-{version}.json"
    if path.exists() and path.read_text() != text:
        raise SystemExit(f"{path} holds another holdout; it is not rewritten. Remove it by hand to redraw.")
    path.write_text(text)
    return {k: out[k] for k in ("pool_version", "per_era", "counts")} | {
        "file": str(path),
        "held_out": [f"{d['deck_id']} {d['name']}" for d in out["held_out"]],
    }


def select(decks: list[dict], subset: str, format: str, version: str) -> tuple[list[dict], str | None]:
    """The decks of `subset` (`all`, `train` or `heldout`) and, for the last
    two, the sha256 of the holdout file they were read from. `all` reads no
    file, so a pool with no holdout schedules as it always did."""
    if subset == "all":
        return decks, None
    path = holdout_path(format, version)
    if not path.exists():
        raise SystemExit(f"{path} missing: write it with `python -m anvil.pool --format {format} holdout`")
    raw = path.read_bytes()
    holdout = json.loads(raw)
    if holdout["pool_version"] != version:
        raise SystemExit(f"{path} is of pool {holdout['pool_version']}, not {version}")
    ids = {d["deck_id"] for d in holdout["held_out"]}
    missing = ids - {d["deck_id"] for d in decks}
    if missing:
        raise SystemExit(f"{path} names decks the pool does not hold: {sorted(missing)}")
    keep = [d for d in decks if (d["deck_id"] in ids) == (subset == "heldout")]
    return keep, hashlib.sha256(raw).hexdigest()
