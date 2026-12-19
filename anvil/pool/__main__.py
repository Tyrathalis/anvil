"""CLI (docs/design/dc-pool-pipeline.md):

  python -m anvil.pool [--format dc|pauper] fetch [--since YYYY-MM] [--limit-decks N]
  python -m anvil.pool [--format dc|pauper] banlist
  python -m anvil.pool [--format dc|pauper] build
  python -m anvil.pool [--format dc|pauper] install
  python -m anvil.pool [--format dc|pauper] status
  python -m anvil.pool --format precon build --source DIR [--no-pin]
  python -m anvil.pool --format precon install|status
  python -m anvil.pool --format precon holdout [--per-era N]

--format defaults to dc (the original, un-migrated pool at data/pool/). Each
format has its own CURRENT pin and Forge deck-store subdir (DC ->
decks/commander/, Pauper -> decks/constructed/, precon -> a folder under
decks/commander/), so they can be fetched, built, and installed side by side
without conflicting. The precon slot (anvil.pool.precon) has no fetch and no
banlist: its source is the benchmark's deck folder, named with --source.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from anvil.pool import forge_user_decks, pool_dir


def main() -> None:
    p = argparse.ArgumentParser(prog="anvil.pool")
    p.add_argument("--format", choices=["dc", "pauper", "precon"], default="dc")
    sub = p.add_subparsers(dest="verb", required=True)
    f = sub.add_parser("fetch", help="fetch new decklists from mtgtop8")
    f.add_argument("--since", help="skip events before YYYY-MM(-DD)")
    f.add_argument("--limit-decks", type=int, help="stop after N new decks")
    sub.add_parser("banlist", help="snapshot the current banlist")
    b = sub.add_parser("build", help="derive pool manifest + .dck files from raw")
    b.add_argument(
        "--main-size",
        type=int,
        default=None,
        help="main-deck size the Constructed (pauper) slot accepts (default 60; "
        "40 for Limited decks). Ignored by the dc pipeline.",
    )
    b.add_argument(
        "--banlist",
        choices=["latest", "none"],
        default="latest",
        help="the Constructed (pauper) slot's banlist: latest = the newest banlist-*.json snapshot "
        "(the default; the slot drops decks that hit it), none = no exclusion (your own lists, "
        "no snapshot needed). Ignored by the dc pipeline.",
    )
    b.add_argument(
        "--source",
        type=Path,
        default=None,
        help="the precon slot's deck folder (decks/pc-NNN.dck and deck-map.json), "
        "e.g. data/benchmark/precons-178. Required there; ignored by the other pipelines.",
    )
    b.add_argument(
        "--no-pin",
        action="store_true",
        help="precon slot: write the manifest and leave the slot's CURRENT as it is.",
    )
    h = sub.add_parser("holdout", help="precon slot: write the pinned pool's held-out decks")
    h.add_argument(
        "--per-era",
        type=int,
        default=None,
        help="decks held out of each era (default 6). A holdout already on file is not rewritten.",
    )
    sub.add_parser("install", help="copy built .dck files into the Forge profile")
    sub.add_parser("status", help="raw/built state summary")
    a = p.parse_args()

    pool_pkg = f"anvil.pool.{a.format}"
    POOL_DIR = pool_dir(a.format)
    DECKS_OUT_DIR = POOL_DIR / "decks"
    FORGE_USER_DECKS = forge_user_decks(a.format)
    RAW_DECKS_DIR = POOL_DIR / "raw" / "decks"

    if a.format == "precon" and a.verb in ("fetch", "banlist"):
        sys.exit("the precon slot has no fetch and no banlist: its decks come from --source on build")
    if a.verb == "holdout":
        if a.format != "precon":
            sys.exit("only the precon slot has a holdout")
        from anvil.pool.precon import holdout

        print(json.dumps(holdout.write(a.per_era or holdout.PER_ERA), indent=2))
    elif a.verb == "fetch":
        import importlib

        fetch_decks = importlib.import_module(f"{pool_pkg}.fetch").fetch_decks
        print(json.dumps(fetch_decks(since=a.since, limit_decks=a.limit_decks), indent=2))
    elif a.verb == "banlist":
        import importlib

        fetch_banlist = importlib.import_module(f"{pool_pkg}.fetch").fetch_banlist
        print(json.dumps(fetch_banlist(), indent=2))
    elif a.verb == "build":
        import importlib

        build = importlib.import_module(f"{pool_pkg}.build").build
        kw = {}
        if a.format == "precon":
            if a.source is None:
                sys.exit("--format precon build needs --source (e.g. data/benchmark/precons-178)")
            kw = {"source": a.source, "pin": not a.no_pin}
        if a.format == "pauper":
            if a.main_size:
                kw["main_size"] = a.main_size
            kw["banlist"] = a.banlist
        print(json.dumps(build(**kw), indent=2))
    elif a.verb == "install":
        # the precon slot files its decks one folder down, as the deck store holds them
        dcks = sorted(DECKS_OUT_DIR.rglob("*.dck"))
        if not dcks:
            sys.exit(f"nothing built — run `python -m anvil.pool --format {a.format} build` first")
        for d in dcks:
            dst = FORGE_USER_DECKS / d.relative_to(DECKS_OUT_DIR)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(d, dst)
        print(f"installed {len(dcks)} decks -> {FORGE_USER_DECKS}")
    elif a.verb == "status":
        raws = len(list(RAW_DECKS_DIR.glob("*.txt"))) if RAW_DECKS_DIR.exists() else 0
        manifests = sorted(POOL_DIR.glob("pool-*.json"))
        print(f"format: {a.format}")
        print(f"raw decks: {raws}")
        print(f"banlist snapshots: {len(list((POOL_DIR / 'raw').glob('banlist-*.json')))}")
        print(f"manifests built: {len(manifests)}")
        current = POOL_DIR / "CURRENT"
        if current.exists():
            from anvil.pool import current_manifest

            m = current_manifest(a.format)
            print(f"ACTIVE ({current}): pool-{m['pool_version']} — {m['counts']}")
        else:
            print(
                f"no CURRENT pin — run `python -m anvil.pool --format {a.format} build` or "
                f"write a version to {current}"
            )


if __name__ == "__main__":
    main()
