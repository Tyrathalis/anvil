"""Where the Ante ledger's draw corrections fail to average zero (`O-023`; no ADR).

A draw node's correction is the value with the card drawn minus the value
averaged over the cards the ledger says could have been drawn. It averages
zero for any value function if the card drawn is a uniform draw from that
pool, whatever else the node's record shows. A mean that is not zero is a
fault in the nodes or their pools (docs/ops/neon-bars-review-2026-12-09.md,
"Assessing the pooled draw-node positive mean"). This script looks for it
without running a value function: it walks the stored games again with
`anvil.ante.ledger.extract`, joins each draw node to its row in a ledger on
file, and prints

  1. the mean correction by the phase of the node's record, by the number of
     shuffles of the drawer's library so far, and by whether the drawer's
     decklist holds a split card;
  2. whether the cards drawn are lands as often as their pools say (a test
     of the pool with no value in it);
  3. by card name, how often it was the card drawn against how often the
     pools say, which finds a name that is in pools and is never the card
     drawn.

Every error is clustered on the game's seed. The splits are exploratory:
many are printed, and one that stands out is a lead and not a finding.

Usage (CPU only; a few minutes on a dozen stores):
  uv run python scripts/ante_draw_splits.py \\
      --stores 'data/trajectories/crn-s[1-4]-*' \\
      --ledgers iter405=data/runs/m13-critic-ante/iter405 \\
      --cards ../forge/forge-gui/res/cardsfolder

`--ledgers name=dir` names a directory that holds `<store>.json.ledger.jsonl`
for every store, as `anvil.ante.certify` writes it beside its report.
"""

from __future__ import annotations

import argparse
import bisect
import glob
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from anvil.ante import ledger
from anvil.ante.certify import _cluster_mean_se
from anvil.store.trajectories import GameTrajectory, open_store


def card_facts(cards_dir: Path) -> tuple[dict[str, bool], dict[str, str]]:
    """From the engine's card scripts: whether a name is a land, and each split card's first half
    with its full name. A decklist names a split card by its first half; a game names it in full."""
    land: dict[str, bool] = {}
    split: dict[str, str] = {}
    for f in cards_dir.rglob("*.txt"):
        text = f.read_text(errors="replace")
        names = [line[5:].strip() for line in text.splitlines() if line.startswith("Name:")]
        types = [line[6:].strip() for line in text.splitlines() if line.startswith("Types:")]
        if not names:
            continue
        land[names[0]] = bool(types) and "Land" in types[0].split()
        if "AlternateMode:Split" in text.replace(" ", "") and len(names) >= 2:
            split[names[0]] = f"{names[0]} // {names[1]}"
    return land, split


def node_rows(traj: GameTrajectory, decks: dict[int, Counter], on_file: dict[str, dict] | None = None) -> list[dict]:
    """One row a draw node of the game. `on_file` is the game's ledger record by ledger name; its
    nodes are in the order `extract` gives them, and a ledger that disagrees is an error."""
    nodes, _, _ = ledger.extract(traj, decks)
    for name, rec in (on_file or {}).items():
        if len(rec["nodes"]) != len(nodes) or any(
            (n.cls, n.p, n.k, n.dec["m"]) != (r["cls"], r["p"], r["k"], r["m"]) for n, r in zip(nodes, rec["nodes"])
        ):
            raise ValueError(f"ledger {name}: its nodes are not this game's (game {traj.header.get('g')})")
    shuffles: dict[int, list] = defaultdict(list)
    for m in traj.marks:
        if m.get("m") == "shuffle" and "_pos" in m:
            shuffles[m.get("p", -1)].append(m["_pos"])
    for v in shuffles.values():
        v.sort()
    rows = []
    for j, n in enumerate(nodes):
        if n.cls != "draw":
            continue
        glob_ = n.dec["obs"]["glob"]
        prev = next((d for d in reversed(traj.decisions[: n.prior_idx]) if d.get("obs")), None)
        pos = n.dec.get("_pos")
        rows.append({
            "seed": traj.header["seed"], "p": n.p, "k": n.k, "deck": traj.header["players"][n.p]["deck"],
            "phase": glob_.get("ph"), "prev_phase": prev["obs"]["glob"].get("ph") if prev else None,
            "shuffles": bisect.bisect_left(shuffles.get(n.p, []), pos) if pos is not None else 0,
            "drawn": sorted(n.drawn.values()), "pool": dict(n.pool),
            "corr": {name: rec["nodes"][j]["corr"] for name, rec in (on_file or {}).items()},
        })
    return rows


def mean_line(rows: list[dict], name: str) -> tuple[float, float]:
    """The mean correction under one ledger and its error clustered on the seed."""
    total: dict = defaultdict(float)
    count: dict = defaultdict(float)
    for r in rows:
        total[r["seed"]] += r["corr"][name]
        count[r["seed"]] += 1
    return _cluster_mean_se(np.array(list(total.values())), np.array(list(count.values())))


def attribute_excess(rows: list[dict], has: dict[str, bool]) -> dict | None:
    """Cards drawn with an attribute against the pools' share of it: the excess, and z from the
    exact hypergeometric variance and from the seeds' sums. Nodes with a name `has` lacks are left out."""
    by_seed: dict = defaultdict(float)
    excess = var = 0.0
    n = 0
    for r in rows:
        if any(nm not in has for nm in r["pool"]):
            continue
        tot = sum(r["pool"].values())
        f = sum(c for nm, c in r["pool"].items() if has[nm]) / tot
        d = sum(1 for nm in r["drawn"] if has[nm]) - r["k"] * f
        excess += d
        var += r["k"] * f * (1 - f) * (tot - r["k"]) / max(tot - 1, 1)
        by_seed[r["seed"]] += d
        n += 1
    if n < 2 or len(by_seed) < 2:
        return None
    e = np.array(list(by_seed.values()))
    k = len(e)
    clustered = math.sqrt(k / (k - 1) * float(((e - e.mean()) ** 2).sum()))
    return {"n": n, "excess": excess, "z_exact": excess / math.sqrt(var) if var > 0 else math.nan,
            "z_by_seed": excess / clustered if clustered > 0 else math.nan}


def name_table(rows: list[dict]) -> list[dict]:
    """By name, over the nodes that draw one card: times drawn, times expected from the pools, and
    z from the exact variance. Sorted from the name drawn least against its expectation."""
    drawn: Counter = Counter()
    expected: dict = defaultdict(float)
    var: dict = defaultdict(float)
    for r in rows:
        if r["k"] != 1:
            continue
        tot = sum(r["pool"].values())
        drawn[r["drawn"][0]] += 1
        for nm, c in r["pool"].items():
            expected[nm] += c / tot
            var[nm] += (c / tot) * (1 - c / tot)
    out = [{"name": nm, "drawn": drawn[nm], "expected": expected[nm],
            "z_exact": (drawn[nm] - expected[nm]) / math.sqrt(var[nm]) if var[nm] > 0 else 0.0} for nm in expected]
    return sorted(out, key=lambda r: r["z_exact"])


def report(rows: list[dict], ledgers: list[str], land: dict[str, bool], split: dict[str, str],
           decks: dict[str, Counter], min_n: int = 150) -> list[str]:
    out = [f"{len(rows)} draw nodes on {len({r['seed'] for r in rows})} seeds. Corrections are in thousandths of a win "
           "probability, with one standard error clustered on the seed."]

    def table(title: str, key) -> None:
        out.append(f"\n## {title}")
        groups: dict = defaultdict(list)
        for r in rows:
            groups[key(r)].append(r)
        for g in sorted(groups, key=lambda g: -len(groups[g])):
            if len(groups[g]) < min_n:
                continue
            cells = []
            for name in ledgers:
                m, se = mean_line(groups[g], name)
                cells.append(f"{name} {1e3 * m:+.2f} ± {1e3 * se:.2f} (t {m / se:+.1f})" if se > 0 else f"{name} {1e3 * m:+.2f}")
            out.append(f"  {str(g):44s} n {len(groups[g]):6d}  " + "  ".join(cells))

    has_split = {d: sorted(n for n in ms if n in split) for d, ms in decks.items()}
    if ledgers:
        table("every draw node", lambda r: "all")
        table("the phase of the node's record", lambda r: r["phase"])
        table("the phase of the record before it, for one-card draws at a draw-step record",
              lambda r: r["prev_phase"] if r["k"] == 1 and r["phase"] == "DRAW" else "(other nodes)")
        table("shuffles of the drawer's library so far", lambda r: min(r["shuffles"], 4))
        table("the drawer's decklist names a split card by its first half",
              lambda r: "yes" if has_split.get(r["deck"]) else "no")
    out.append("\n## Cards drawn against their pools, with no value function")
    for title, has in (("lands", land), ("split cards' first halves", {**{n: False for r in rows for n in r["pool"]}, **{n: True for n in split}})):
        got = attribute_excess(rows, has)
        if got:
            out.append(f"  {title}: {got['excess']:+.1f} more than the pools say over {got['n']} nodes "
                       f"(z {got['z_exact']:+.2f} exact, {got['z_by_seed']:+.2f} by seed)")
    names = name_table(rows)
    out.append("\n## Names drawn least against their pools (one-card draws; z from the exact variance, which "
               "ignores that games of one seed share a deal)")
    for r in names[:12]:
        note = f"  <- a split card, in games as {split[r['name']]!r}" if r["name"] in split else ""
        out.append(f"  {r['name']:36s} drawn {r['drawn']:4d}  expected {r['expected']:7.1f}  z {r['z_exact']:+.2f}{note}")
    listed = Counter(n for v in has_split.values() for n in v)
    out.append(f"\n{sum(1 for v in has_split.values() if v)} of {len(decks)} decklists name a split card by its first "
               f"half: {dict(listed.most_common())}.")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stores", required=True, help="a glob of trajectory stores, or a comma list")
    ap.add_argument("--ledgers", default="", help="name=dir[,name=dir]: ledgers on file to join (optional)")
    ap.add_argument("--cards", required=True, help="the engine's cardsfolder")
    ap.add_argument("--decks", default=str(ledger.DECKS_DIR))
    ap.add_argument("--min-n", type=int, default=150)
    a = ap.parse_args()
    ledger.DECKS_DIR = Path(a.decks)
    stores = sorted(p for part in a.stores.split(",") for p in glob.glob(part))
    if not stores:
        raise SystemExit(f"no store matches {a.stores}")
    ledgers = dict(part.split("=", 1) for part in a.ledgers.split(",") if part)
    land, split = card_facts(Path(a.cards))
    rows: list[dict] = []
    decks_seen: dict[str, Counter] = {}
    for st in stores:
        on_file = {}
        for name, d in ledgers.items():
            path = Path(d) / f"{Path(st).name}.json.ledger.jsonl"
            on_file[name] = {rec["g"]: rec for rec in map(json.loads, path.read_text().splitlines())}
        store = open_store(st)
        for g in store.game_indices():          # one game at a time: a store is never held whole
            if any(g not in recs for recs in on_file.values()):
                continue
            traj = store.game(g)
            decks = {i: ledger.deck_multiset(pl["deck"]) for i, pl in enumerate(traj.header["players"])}
            for i, pl in enumerate(traj.header["players"]):
                decks_seen[pl["deck"]] = decks[i]
            rows += node_rows(traj, decks, {name: recs[g] for name, recs in on_file.items()})
    print("\n".join(report(rows, list(ledgers), land, split, decks_seen, a.min_n)))


if __name__ == "__main__":
    main()
