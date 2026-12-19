"""Derivation layer: the benchmark's deck folder -> pool manifest, deck
files, card check and report. Deterministic: the same folder on the same fork
commit gives the same output, and the manifest's content hash (taken with the
hash field absent) is the pool version.

Gates, in order per deck: parse and shape -> every name resolved against the
fork's cardsfolder. A deck that fails one is excluded, counted and reported,
never dropped silently. No ban list applies (ADR-0140, decision 1), and color
identity is the engine's to adjudicate.

The card check is written beside the manifest and is not part of its hash:
which cards have no script at the fork commit, and which carry an `AI:` hint
(forge_db.parse_ai_hints), each with the decks that hold it.

Every output carries the pool version in its name, and the one file a build
rewrites is the slot's own `CURRENT`. `out_dir` is the slot's folder and never
the Duel Commander pool's: the build refuses a folder whose `CURRENT` it does
not own.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from anvil.pool import forge_db, pool_dir
from anvil.pool.precon import STORE_SUBDIR
from anvil.pool.precon.decklist import ShapeError, parse_dck

FORMAT = "commander-precon"
HINTS = ("RemoveDeck:All", "RemoveDeck:Random", "RemoveDeck:NonCommander")


def _owned(out_dir: Path) -> None:
    """Refuse a folder that holds another format's pool: its pinned manifest
    would be superseded by this build's pin."""
    current = out_dir / "CURRENT"
    if not current.exists():
        return
    pinned = out_dir / f"pool-{current.read_text().strip()}.json"
    if pinned.exists() and json.loads(pinned.read_text()).get("format") != FORMAT:
        raise SystemExit(
            f"{out_dir} holds the pin of another format's pool ({current.read_text().strip()}); "
            f"the precon pool is built in its own folder"
        )


def build(
    source: Path,
    out_dir: Path | None = None,
    store_subdir: str = STORE_SUBDIR,
    pin: bool = True,
) -> dict:
    """`source` holds `decks/pc-NNN.dck` and `deck-map.json`. `pin=False`
    writes the manifest and leaves the slot's `CURRENT` as it is."""
    source = Path(source)
    out_dir = Path(out_dir) if out_dir else pool_dir("precon")
    _owned(out_dir)
    deck_map = json.loads((source / "deck-map.json").read_text())
    universe = forge_db.load_names()
    hints = forge_db.load_ai_hints()

    decks_out, excluded = [], []
    copies: list[tuple[Path, str]] = []
    pool: dict[str, dict] = {}  # forge name -> {sources, first_seen}
    unresolved: dict[str, list[str]] = {}
    hinted: dict[str, dict[str, list[str]]] = {h: {} for h in HINTS}
    other_hints: dict[str, dict[str, list[str]]] = {}

    for path in sorted((source / "decks").glob("*.dck")):
        deck_id = path.stem
        meta = deck_map.get(path.name)
        if meta is None:
            excluded.append({"deck_id": deck_id, "reason": "not in deck-map.json"})
            continue
        try:
            deck = parse_dck(path.read_text(encoding="utf-8", errors="replace"))
        except ShapeError as e:
            excluded.append({"deck_id": deck_id, "name": meta["name"], "reason": f"shape: {e}"})
            continue
        resolved: dict[str, str] = {}
        missing = []
        for n in deck.names:
            hit = forge_db.resolve(n, universe, {})
            if hit is None:
                missing.append(n)
                unresolved.setdefault(n, []).append(deck_id)
            else:
                resolved[n] = hit
        if missing:
            missing.sort()
            excluded.append(
                {"deck_id": deck_id, "name": meta["name"], "reason": f"unresolved in Forge: {missing}"}
            )
            continue

        year = str(meta["year"])
        decks_out.append(
            {
                "deck_id": deck_id,
                "file": f"{store_subdir}/{path.name}",
                "name": meta["name"],
                "year": meta["year"],
                "commanders": [resolved[c] for c in deck.commanders],
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        )
        copies.append((path, path.name))
        for name in sorted(set(resolved.values())):
            entry = pool.setdefault(name, {"sources": [], "first_seen": year})
            entry["sources"].append(deck_id)
            entry["first_seen"] = min(entry["first_seen"], year)
            for hint in hints.get(forge_db.normalize(name), []):
                table = hinted[hint] if hint in hinted else other_hints.setdefault(hint, {})
                table.setdefault(name, []).append(deck_id)

    manifest = {
        "format": FORMAT,
        "banlist": {"fetched": "none"},
        "fork_commit": forge_db.fork_commit(),
        "store_subdir": store_subdir,
        "decks": decks_out,
        "pool": {name: pool[name] for name in sorted(pool)},
        "counts": {
            "decks_included": len(decks_out),
            "decks_excluded": len(excluded),
            "pool_cards": len(pool),
        },
        "excluded": excluded,
    }
    version = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:8]
    manifest["pool_version"] = version

    decks_dir = out_dir / "decks" / store_subdir
    decks_dir.mkdir(parents=True, exist_ok=True)
    for src, name in copies:
        dst = decks_dir / name
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            dst.write_bytes(src.read_bytes())
    out = out_dir / f"pool-{version}.json"
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True))
    check = {
        "pool_version": version,
        "fork_commit": manifest["fork_commit"],
        "no_script": {n: unresolved[n] for n in sorted(unresolved)},
        "ai_hints": {h: {n: t[n] for n in sorted(t)} for h, t in {**hinted, **other_hints}.items()},
    }
    (out_dir / f"card-check-{version}.json").write_text(json.dumps(check, indent=1) + "\n")
    (out_dir / f"report-{version}.md").write_text(_report(manifest, check))
    if pin:
        (out_dir / "CURRENT").write_text(version + "\n")
    return {
        "manifest": str(out),
        "pool_version": version,
        "pinned": pin,
        **manifest["counts"],
        "cards_without_script": len(unresolved),
        **{f"cards_{h}": len(t) for h, t in check["ai_hints"].items()},
    }


def _report(manifest: dict, check: dict) -> str:
    c = manifest["counts"]
    names = {d["deck_id"]: d["name"] for d in manifest["decks"]}
    lines = [
        f"# Precon pool build report, version {manifest['pool_version']}",
        "",
        f"- decks: {c['decks_included']} included, {c['decks_excluded']} excluded",
        f"- pool: {c['pool_cards']} cards",
        f"- fork commit: {manifest['fork_commit'][:12]}",
        f"- deck store folder: {manifest['store_subdir']}",
        "",
    ]
    if manifest["excluded"]:
        lines += ["## Excluded decks", ""]
        lines += [f"- {e['deck_id']} ({e.get('name', '?')}): {e['reason']}" for e in manifest["excluded"]]
        lines.append("")
    if check["no_script"]:
        lines += ["## Cards with no script at the fork commit", ""]
        lines += [f"- `{n}`: {', '.join(d)}" for n, d in check["no_script"].items()]
        lines.append("")
    for hint, table in check["ai_hints"].items():
        decks = sorted({d for held in table.values() for d in held})
        lines += [f"## AI:{hint}: {len(table)} cards in {len(decks)} decks", ""]
        by_deck: dict[str, list[str]] = {}
        for name, held in table.items():
            for d in held:
                by_deck.setdefault(d, []).append(name)
        lines += [f"- {d} ({names[d]}): {'; '.join(by_deck[d])}" for d in sorted(by_deck)]
        lines.append("")
    return "\n".join(lines)
