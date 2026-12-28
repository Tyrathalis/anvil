"""v2's training driver on stored frames (`O-098`; contracts 4.4 to 4.6).

Fits a v2 network on a store of frames by one registered recipe,
and writes a whole state at every iteration, the first included. A run
directory that already holds a committed iteration is continued from its
last one; `--clone-of` starts the run as a clone of another run's committed
iteration, with `--salt` to make it differ and any other recipe flag to try
that change against the source's own continuation. `--start-from` begins a
new run, with its own recipe and optimiser, from another run's network.

    uv run python scripts/v2_train.py --store data/runs/<frames> --run data/training/<name> \
        --iterations 4 --device cuda

The driver does not generate games: v2's worker on the fork does. On a store
of the heuristic's games the source is imitation, and its games are read from
disk as they are trained on by `--workers` processes (`anvil.v2.stream`);
`--games` is then the budget, the first games by their number, and several
stores are read as one, in the order given. On a store whose seat a
model answered, the fork's random answerer among them, `--source outcome`
learns from the model's own rows and the log-probabilities written with them,
and holds its one store in memory.
A recipe flag given to a run that is continued is refused when it differs
from the run's own recipe, since a recipe is registered whole.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, fields
from pathlib import Path

import torch

from anvil.v2 import parking, stream, train
from anvil.v2.encode import ABILITIES, CARDS, Limits, Tables
from anvil.v2.net import V2Net


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--store", required=True, nargs="+", help="a run directory of frames; imitation takes several")
    ap.add_argument("--workers", type=int, default=8, help="the processes that read and encode imitation's games")
    ap.add_argument("--games", type=int, default=None, help="read only the store's first games")
    ap.add_argument("--run", required=True, help="the training run's directory")
    ap.add_argument("--iterations", type=int, default=1, help="iterations to add to the run")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--cards", default=CARDS)
    ap.add_argument("--abilities", default=ABILITIES)
    ap.add_argument("--yield-gpu", action="store_true",
                    help="leave the GPU while another program holds it (anvil.v2.parking)")
    ap.add_argument("--stop-file", type=Path, default=None, help="with --yield-gpu: ends a parked fit, exit code 3")
    ap.add_argument("--clone-of", default=None, help="a committed iteration of another run")
    ap.add_argument("--start-from", default=None,
                    help="a network a new run starts from: its weights, with a new optimiser and recipe; needs --read")
    ap.add_argument("--read", default=None, help="the held-out read that says what tasks --start-from may play")
    ap.add_argument("--init-seed", type=int, default=0, help="the seed of a new network's weights")
    ap.add_argument("--deterministic", action="store_true",
                    help="refuse any operation with no deterministic form (the clone's proof runs so)")
    for f in fields(train.Recipe):
        ap.add_argument(f"--{f.name.replace('_', '-')}", default=None,
                        help=f"recipe: {f.name} (default {f.default})")
    args = ap.parse_args()
    if args.deterministic:
        torch.use_deterministic_algorithms(True)

    run = Path(args.run)
    given = {}
    for f in fields(train.Recipe):
        v = getattr(args, f.name)
        if v is None:
            continue
        if f.type in ("bool", bool):
            given[f.name] = v.lower() in ("1", "true", "yes")
        elif f.type in ("str", str):
            given[f.name] = v
        elif f.type in ("float", float):
            given[f.name] = float(v)
        else:
            given[f.name] = int(v)
    if bool(args.start_from) != bool(args.read) or (args.start_from and args.clone_of):
        ap.error("--start-from needs --read, and is not given with --clone-of")
    if args.clone_of:
        if train.latest(run) is not None:
            print(f"{run} already holds a committed iteration; a clone starts a new run", file=sys.stderr)
            return 2
        train.clone(args.clone_of, run, given.get("salt"), {k: v for k, v in given.items() if k != "salt"})
    state = train.latest(run)
    if state is not None:
        rec = json.loads((state / "state.json").read_text())
        recipe = train.Recipe(**rec["recipe"])
        for flag, given_stem, stem in (("--cards", args.cards, rec["net"]["card_stem"]),
                                       ("--abilities", args.abilities, rec["net"]["abil_stem"])):
            if str(given_stem) != str(stem):
                print(f"the run's network reads {stem}; {flag} names {given_stem}", file=sys.stderr)
                return 2
        differ = {k: (v, getattr(recipe, k)) for k, v in given.items() if getattr(recipe, k) != v}
        if differ:
            print(f"the run's recipe is registered whole; these flags differ from it: {differ}", file=sys.stderr)
            return 2
    else:
        recipe = train.Recipe(**given)

    gate = parking.Gate(args.stop_file) if args.yield_gpu else None
    try:
        return fit(args, run, state, recipe, gate)
    except parking.Stopped as e:
        print(f"stopped while parked: {e}", flush=True)
        return 3


def fit(args: argparse.Namespace, run: Path, state: Path | None, recipe: train.Recipe,
        gate: parking.Gate | None) -> int:
    if gate is not None:
        gate.wait()
    tables = Tables.load(args.cards, args.abilities)
    start = time.monotonic()
    if recipe.source == "imitation":
        corpus = stream.Stream(args.store, tables, recipe, Limits(span=recipe.span), args.games, args.workers)
        print(f"corpus: {len(corpus.rows)} games, read from disk by {args.workers} workers", flush=True)
    elif len(args.store) > 1:
        print("the outcome source reads one store", file=sys.stderr)
        return 2
    else:
        corpus = train.Corpus.from_run(args.store[0], tables, recipe, Limits(span=recipe.span), args.games)
        print(f"corpus: {len(corpus.tracks)} seat-games, {len(corpus.examples)} positions, "
              f"skipped {dict(corpus.skipped)}, {time.monotonic() - start:.0f} s", flush=True)
    if state is not None:
        trainer = train.Trainer.load(state, corpus, args.device)
        print(f"continuing from {state}", flush=True)
    elif args.start_from:
        trainer = train.Trainer.start(args.start_from, args.read, recipe, corpus, args.device)
        print(f"a new run from {args.start_from}: {json.dumps(asdict(recipe))}", flush=True)
    else:
        torch.manual_seed(args.init_seed)
        trainer = train.Trainer(V2Net.from_tables(args.cards, args.abilities), recipe, corpus, args.device)
        print(f"a new run: {json.dumps(asdict(recipe))}", flush=True)
    if isinstance(corpus, train.Corpus):
        print(f"the source {recipe.source} reads {len(trainer._tracks)} seat-games", flush=True)
        if not trainer._tracks:
            print("the store holds nothing this source learns from", file=sys.stderr)
            return 1
    for _ in range(args.iterations):
        at = time.monotonic()
        state = trainer.iterate(run, None if gate is None else gate.wait)
        rows = [json.loads(ln) for ln in (state / "steps.jsonl").read_text().splitlines()]
        tail = rows[-max(1, len(rows) // 5):]
        print(f"{state.name}: {len(rows)} steps in {time.monotonic() - at:.0f} s, "
              f"surprise per pick {rows[0]['nll_per_pick']:.3f} -> "
              f"{sum(r['nll_per_pick'] for r in tail) / len(tail):.3f}, "
              f"value {rows[0]['value']:.3f} -> {sum(r['value'] for r in tail) / len(tail):.3f}", flush=True)
    if isinstance(corpus, stream.Stream):
        print(f"read {len(corpus.met)} of {len(corpus.rows)} games, now at {corpus.place}; "
              f"not learned from: {dict(corpus.skipped)}", flush=True)
        corpus.close()
    for key, why in corpus.refused:
        print(f"a game that does not read, left out whole: {key}: {why}", file=sys.stderr, flush=True)
    if corpus.refused:
        print(f"{len(corpus.refused)} games of the store did not read; the fit is of the others", file=sys.stderr)
    return 1 if corpus.refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
