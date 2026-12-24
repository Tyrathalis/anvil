"""Reads a fit task by task on a held-out store: the second condition of a task's bar
(docs/design/v2-first-rung.md, section 4). The figures and the prior are defined in `anvil.v2.taskread`.

    uv run python scripts/v2_fit_read.py --state data/training/<name>/iter-NNNN --store data/runs/<held-out> \
        [--workers 8] [--out read.json]

The store is read whole, each game once, by the tables the state's network reads. The first condition's training
examples are counted by `scripts/v2_corpus_count.py`. It exits 1 where a game did not read.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import torch

from anvil.v2 import stream, taskread, train
from anvil.v2.encode import Tables
from anvil.v2.net import V2Net


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True, type=Path)
    ap.add_argument("--store", required=True, nargs="+")
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    train.check_manifest(a.state)
    rec = json.loads((a.state / "state.json").read_text())
    net = V2Net.from_config(rec["net"])
    net.load_state_dict(torch.load(a.state / "model.pt", map_location="cpu", weights_only=True))
    recipe = train.Recipe(**rec["recipe"])
    held = stream.Stream(a.store, Tables.load(net.cfg.card_stem, net.cfg.abil_stem), recipe, games=a.games,
                         workers=a.workers, asks=True)
    reads = taskread.read(net.to(a.device), held.whole(), recipe.span, a.batch)
    held.close()
    print(f"{len(held.rows)} games, {len(held.refused)} not read; agreement is of whole answers, surprise in nats an answer")
    print(f"{'task':24s} {'examples':>9s} {'seats':>6s} {'agree':>7s} {'low':>7s} {'prior':>7s} "
          f"{'surprise':>9s} {'prior':>7s}  verdict")
    for r in reads:
        print(f"{r.task:24s} {r.examples:9d} {r.seat_games:6d} {r.agreement:7.3f} {r.agreement_low:7.3f} "
              f"{r.prior_agreement:7.3f} {r.surprise:9.4f} {r.prior_surprise:7.4f}  {r.verdict}")
    for key, why in held.refused:
        print(f"a game that does not read, left out whole: {key}: {why}", file=sys.stderr)
    if a.out:
        a.out.write_text(json.dumps({"state": str(a.state), "store": held.reference(), "refused": held.refused,
                                     "tasks": [{**asdict(r), "learned": r.learned, "verdict": r.verdict} for r in reads]}, indent=1) + "\n")
    return 1 if held.refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
