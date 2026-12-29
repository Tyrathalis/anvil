"""Reads a fit task by task on a held-out store and says which tasks it may play: the bar of a task
(docs/design/v2-first-rung.md, section 4). The figures, the prior and the bar are defined in `anvil.v2.taskread`.

    uv run python scripts/v2_fit_read.py --state data/training/<name>/iter-NNNN --store data/runs/<held-out> \
        [--workers 8] [--out read.json]

The store is read whole, each game once, by the tables the state's network reads. A store the fit was trained on is
refused. The first condition's training examples are those
the fit has met at least once, from the state's count of what it drew and its passes. `--allow TASK` lets through a task that a paired read has cleared of the second
condition. The file `--out` writes is what `scripts/v2_serve.py --approved` plays by: it names the state by its
manifest. The bar's third condition, a gradient into each new input, is not read here. It exits 1 where a game did
not read.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path

import torch

from anvil.v2 import stream, taskread, train
from anvil.v2.encode import Tables


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--state", required=True, type=Path)
    ap.add_argument("--store", required=True, nargs="+")
    ap.add_argument("--games", type=int, default=None)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--allow", action="append", default=[], metavar="TASK")
    a = ap.parse_args()
    net, rec = train.load_net(a.state)
    seen = {s.get("run") for s in rec["stores"]} & {Path(s).name for s in a.store}
    if seen:
        ap.error(f"the fit was trained on {sorted(seen)}")
    recipe = train.Recipe(**rec["recipe"])
    # Every state is read on the same steps, the teacher's answers with a set in the view's order, whatever it learned from.
    held = stream.Stream(a.store, Tables.load(net.cfg.card_stem, net.cfg.abil_stem),
                         replace(recipe, source="imitation", any_order=False, value_pull=0.0), games=a.games,
                         workers=a.workers, asks=True)
    reads, value, games = taskread.read(net.to(a.device), held.whole(), recipe.span, a.batch)
    held.close()
    passes, share = 1.0, recipe.share_of()
    if "place" in rec:
        passes = rec["place"]["pass"] + rec["place"]["block"] / max(1, round(rec["stores"][-1]["games"] / recipe.block_games))
    trained = {t: taskread.met(f["decisions"], passes, share.get(t, 1.0)) for t, f in rec["fit"].items() if t != "value"}
    plays = taskread.approve(reads, trained, a.allow)
    print(f"{len(held.rows)} games, {len(held.refused)} not read; agreement is of whole answers, surprise in nats an answer")
    print(f"{'task':24s} {'examples':>9s} {'games':>6s} {'agree':>7s} {'low':>7s} {'prior':>7s} "
          f"{'lead low':>8s} {'surprise':>9s} {'prior':>7s} {'any order':>9s} {'prior':>7s} {'uncommon':>14s}  played")
    for r in reads:
        print(f"{r.task:24s} {r.examples:9d} {r.games:6d} {r.agreement:7.3f} {r.agreement_low:7.3f} "
              f"{r.prior_agreement:7.3f} {r.lead_low:+8.3f} {r.surprise:9.4f} {r.prior_surprise:7.4f} "
              f"{r.surprise_any:9.4f} {r.prior_surprise_any:7.4f} {r.uncommon_agreement:6.3f} of {r.uncommon:<5d} "
              f" {plays[r.task]}")
    print(f"value: cross-entropy {value.cross_entropy:.3f} (a half to everything has 0.693), Brier {value.brier:.3f} "
          f"(0.250), {value.examples} positions of {value.games} games")
    print(f"not learned from: {dict(held.skipped)}")
    for key, why in held.refused:
        print(f"a game that does not read, left out whole: {key}: {why}", file=sys.stderr)
    if a.out:
        a.out.write_text(json.dumps({"state": str(a.state), "store": held.reference(), "refused": held.refused,
                                     "manifest_sha256": train.sha256(a.state / train.MANIFEST), "plays": plays,
                                     "trained": trained, "allowed": a.allow, "value": asdict(value),
                                     "skipped": dict(held.skipped), "games": games,
                                     "tasks": [{**asdict(r), "learned": r.learned, "verdict": r.verdict} for r in reads]}, indent=1) + "\n")
    return 1 if held.refused else 0


if __name__ == "__main__":
    raise SystemExit(main())
