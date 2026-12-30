"""Extend v2's card and ability tables so that no name or ability of its games is left out (`O-142`).

The user ruled 12-25 that every name and ability, tokens, effects, dungeons and the
monarch included, is in the text tables before the first fit. Three commands, in order:

    uv run python scripts/extend_v2_tables.py collect --out <new.json> <run dir>...
    uv run python scripts/extend_v2_tables.py embed --new <new.json> --tag v2
    uv run python scripts/extend_v2_tables.py check --cards <stem> --abilities <stem> <run dir>...

`collect` sweeps every game of the runs (`anvil.v2.vocab`), gives each name and key outside
the base tables its text and writes them. It uses no GPU. It exits 1 and lists them where a
name has no text, or a key no frame describes. `embed` embeds the new texts and writes
`cf2ca6ba-<tag>-qwen3` and `abil-cf2ca6ba-<tag>-qwen3` beside the bases, whose rows they
keep; another pool's bases go to `collect` as `--cards` and `--abilities`
(`scripts/v2_pool.sh` names each pool's), and its tables are named after them (GPU; it makes a live game run yield). `check` sweeps the runs again against a pair of tables
and exits 1 when any name or key is outside: it is the first rung's registered bar.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import encode, store, vocab  # noqa: E402

# The tables of the pool and of the pinned engine, which an extension keeps row for row.
BASE_CARDS, BASE_ABILITIES = "data/embeddings/cf2ca6ba-qwen3", "data/embeddings/abil-cf2ca6ba-m14-qwen3"


def sweep(runs: list[str], jobs: int, stride: int = 1) -> vocab.Found:
    """Every game must read: a game passed over could hold the one name that is missing."""
    rows = [r for run in runs for r in store.rows(run)][::stride]
    if not rows:
        raise SystemExit(f"no game in {runs}")
    found = vocab.Found()
    with ProcessPoolExecutor(jobs, multiprocessing.get_context("spawn")) as pool:
        for one in pool.map(vocab.sweep_row, rows, chunksize=16):
            found.add(one)
    return found


def collect(a: argparse.Namespace) -> int:
    from anvil.encoder.extend import texts_path

    # without its texts a card table says nothing of a card's other face, and each face would count as a new name
    for stem, index in ((a.cards, "names"), (a.abilities, "keys")):
        if not texts_path(stem, index).exists():
            raise SystemExit(f"{stem} has no {texts_path(stem, index).name} beside it (anvil.encoder texts)")
    tables = encode.Tables.load(a.cards, a.abilities)
    found = sweep(a.runs, a.jobs, a.stride)
    names, keys = vocab.outside(found, tables)
    texts = vocab.Texts.of_fork(found.abilities)
    kinds: Counter[str] = Counter()
    new: dict[str, str] = {}
    lost = []
    for name, n in names.most_common():
        got = texts.of(name)
        if got is None:
            lost.append((name, n))
        else:
            kinds[got[0]] += 1
            new[name] = got[1]
    bare = [k for k in keys if k not in found.abilities]
    Path(a.out).write_text(json.dumps({
        "runs": a.runs, "stride": a.stride, "games": found.games, "cards": a.cards, "abilities": a.abilities,
        "names": new, "keys": {k: found.abilities[k] for k in keys if k in found.abilities},
        "names_without_text": lost, "keys_without_text": bare}, indent=1, ensure_ascii=False) + "\n")
    print(f"{found.games} games: {len(found.names)} names and {len(found.keys)} keys")
    print(f"outside the tables: {len(names)} names ({dict(kinds)}) and {len(keys)} keys")
    for name, n in lost:
        print(f"  NO TEXT for the name {name!r} ({n} mentions)")
    for k in bare:
        print(f"  NO TEXT for the key {k} ({keys[k]} mentions)")
    return 1 if lost or bare else 0


def embed(a: argparse.Namespace) -> int:
    from anvil.encoder.extend import extend

    got = json.loads(Path(a.new).read_text())
    if got["names_without_text"] or got["keys_without_text"] or got["stride"] != 1:
        raise SystemExit("the collection is a sample or has names or keys without a text")

    def out(stem: str) -> Path:
        base = Path(stem)
        return base.with_name(f"{base.name.split('-qwen3')[0].removesuffix('-m14')}-{a.tag}-qwen3")

    extend(got["cards"], out(got["cards"]), "names", got["names"], got["runs"])
    keys = got["keys"]
    extend(got["abilities"], out(got["abilities"]), "keys", {k: vocab.ability_text(r[2]) for k, r in keys.items()}, got["runs"],
           {"hosts": {k: r[0] for k, r in keys.items()}, "kinds": {k: r[1] for k, r in keys.items()}})
    before = encode.Tables.load(got["cards"], got["abilities"])
    after = encode.Tables.load(out(got["cards"]), out(got["abilities"]))
    if after.face_row != {f: r for f, r in before.face_row.items() if f not in after.card_row}:
        raise SystemExit("a card's other face is read from another row than before")
    return 0


def check(a: argparse.Namespace) -> int:
    names, keys = vocab.outside(found := sweep(a.runs, a.jobs, a.stride), encode.Tables.load(a.cards, a.abilities))
    print(f"{found.games} games: {len(names)} names and {len(keys)} keys outside the tables")
    print(*(f"  {n} {x!r}" for x, n in (names + keys).most_common(50)), sep="\n")
    return 1 if names or keys else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    for verb in (collect, check):
        p = sub.add_parser(verb.__name__)
        p.set_defaults(run=verb)
        p.add_argument("runs", nargs="+")
        p.add_argument("--cards", default=BASE_CARDS if verb is collect else encode.CARDS)
        p.add_argument("--abilities", default=BASE_ABILITIES if verb is collect else encode.ABILITIES)
        p.add_argument("--jobs", type=int, default=8)
        p.add_argument("--stride", type=int, default=1, help="read one game in this many: a trial, which embeds nothing")
        if verb is collect:
            p.add_argument("--out", required=True)
    p = sub.add_parser("embed")
    p.set_defaults(run=embed)
    p.add_argument("--new", required=True)
    p.add_argument("--tag", default="v2")
    a = ap.parse_args()
    return a.run(a)


if __name__ == "__main__":
    sys.exit(main())
