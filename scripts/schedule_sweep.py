#!/usr/bin/env python3
"""M10 planning-ceiling sweep planner (m10-ceiling-spec.md, launch pins in
scripts/sched_pins.py — imported, never redefined).

  sample  ingested census store(s) -> the pinned uniform sample (600
          eligible turn-groups + 200 marginal subset + 100 h4 side-sample,
          rng + draw order per sched_pins), per-turn arm construction
          (n<=3 full ordered-subset enumeration incl. hold-all; n>=4 the
          six canonical arms + seeded-random fill to the cap), schedfile
          TSV emission (sched-h2.tsv / sched-h4.tsv) + frame.json.
  lanes   split a schedfile across N lane TSVs (round-robin by game) and
          emit lane shell scripts that replay the census configuration
          (same jar flags — obs/census/paytelemetry parity) with
          -forceschedule.

Conventions shared with schedule_census.py / veto_knowability (recorded):
mana-ability options excluded; costs by the classify_window convention
(uncertain counted, never guessed); affordability under the `now` source
view; commander tax optimistic; X=0/phyrexian-free optimism throughout.

Candidate labels are taken from the FORK-CONSISTENT window: the first
MAIN1 own-turn dec with an obs in the turn-group (the RolloutMonitor
forks at the first quiescent MAIN1 own-priority event — the same window
that produces that dec, so its opts are the fork window's options; the
mechanical smoke's degrade:absent lesson). Turn-groups with no MAIN1 dec
are ineligible (rare; counted in the frame).

Arm shapes (spec knob b), n>=4 canonical:
  greedy-max-spend  largest total optimistic cmc, cost-descending order
  ramp-first        mana-producing permanents first (CardInfo.prod
                    non-empty — rocks; ramp sorceries approximate out,
                    recorded), then greedy over the rest
  curve-ascending   cost-ascending
  curve-descending  cost-descending (= greedy-max-spend when all fit;
                    kept distinct because greedy-max-spend SELECTS a
                    max-cmc subset when not all candidates fit a plan
                    cap of 3, while curve-desc takes all in desc order)
  hold-interaction  exclude instant-speed candidates (Instant type or
                    Flash keyword), greedy over the rest
  hold-all          the empty schedule
Dedup by label sequence; seeded-random ordered subsets fill to ARM_CAP.

Usage:
  uv run python scripts/schedule_sweep.py sample \
      --stores data/trajectories/m10-ceiling-census-... --out data/runs/sched-sweep-m10
  uv run python scripts/schedule_sweep.py lanes \
      --plan data/runs/sched-sweep-m10 --which h2 --lanes 8 \
      --jar <instrumented jar> --pairs data/runs/m10-ceiling-census-pairs.tsv
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

from anvil.bridge import sched_pins as pins
from anvil.bridge.sched_arms import build_arms, eligible_turns
from anvil.pool.mana import build_card_table

# ------------------------------------------------------------------ sample

def sample(args) -> None:
    table = build_card_table()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, frame = eligible_turns(args.stores, table)
    print(f"eligible universe: {len(rows)} turn-groups "
          f"(of {frame.get('own_turn_groups', 0)} own-turn)")
    if len(rows) < pins.SAMPLE_N:
        sys.exit(f"FATAL: eligible universe {len(rows)} < SAMPLE_N {pins.SAMPLE_N}")

    # the pinned rng + DOCUMENTED DRAW ORDER (sched_pins)
    rng = random.Random(pins.SAMPLE_RNG_SEED)
    sample600 = rng.sample(rows, pins.SAMPLE_N)                # draw 1
    marginal = rng.sample(sample600, pins.MARGINAL_N)          # draw 2
    h4 = rng.sample(sample600, pins.H4_N)                      # draw 3
    marginal_keys = {(r["g"], r["t"]) for r in marginal}
    h4_keys = {(r["g"], r["t"]) for r in h4}

    def write_sched(path: Path, turns: list[dict], horizon: int,
                    with_auto: bool) -> Counter:
        c = Counter()
        with open(path, "w") as f:
            f.write(f"# M10 ceiling sweep schedfile (schedule_sweep.py sample; "
                    f"rng {pins.SAMPLE_RNG_SEED}; horizon {horizon})\n")
            for r in turns:
                arms = build_arms(r)
                base = f"{r['g']}\t{r['t']}\t{horizon}\t{r['seat']}"
                for i, seq in enumerate(arms):
                    tail = ("\t" + "\t".join(seq)) if seq else ""
                    f.write(f"{base}\t{i + 1}\tjoint{tail}\n")
                    c["joint_arms"] += 1
                if with_auto and (r["g"], r["t"]) in marginal_keys:
                    for i, seq in enumerate(arms):
                        tail = ("\t" + "\t".join(seq)) if seq else ""
                        f.write(f"{base}\t{i + 101}\tauto{tail}\n")
                        c["auto_arms"] += 1
                c["turns"] += 1
        return c

    c2 = write_sched(out / "sched-h2.tsv", sample600, pins.HORIZON_H2, True)
    c4 = write_sched(out / "sched-h4.tsv",
                     [r for r in sample600 if (r["g"], r["t"]) in h4_keys],
                     pins.HORIZON_H4, False)
    frame.update({
        "eligible": len(rows),
        "sampled": pins.SAMPLE_N,
        "marginal": pins.MARGINAL_N,
        "h4": pins.H4_N,
        "h2_file": dict(c2), "h4_file": dict(c4),
        "rng_seed": pins.SAMPLE_RNG_SEED,
        "stores": {s: hashlib.sha256(
            (Path(s) / "manifest.json").read_bytes()).hexdigest()[:16]
            for s in args.stores},
        "sample_keys": sorted([r["g"], r["t"]] for r in sample600),
        "marginal_keys": sorted(map(list, marginal_keys)),
        "h4_keys": sorted(map(list, h4_keys)),
    })
    json.dump(frame, open(out / "frame.json", "w"), indent=2)
    print(f"h2: {c2['turns']} turns, {c2['joint_arms']} joint + "
          f"{c2['auto_arms']} auto arms; h4: {c4['turns']} turns, "
          f"{c4['joint_arms']} arms -> {out}")


# ------------------------------------------------------------------- lanes

def lanes(args) -> None:
    plan = Path(args.plan).resolve()  # lane scripts run with cwd=forge-gui
    sched = plan / f"sched-{args.which}.tsv"
    lines = [ln for ln in sched.read_text().splitlines()
             if ln and not ln.startswith("#")]
    games = sorted({int(ln.split("\t", 1)[0]) for ln in lines})
    lane_games = {g: i % args.lanes for i, g in enumerate(games)}
    gui = Path(args.jar).resolve().parent.parent.parent / "forge-gui"
    outdir = plan / f"lanes-{args.which}"
    outdir.mkdir(exist_ok=True)
    for i in range(args.lanes):
        tsv = outdir / f"lane-{i}.tsv"
        with open(tsv, "w") as f:
            for ln in lines:
                if lane_games[int(ln.split("\t", 1)[0])] == i:
                    f.write(ln + "\n")
        scratch = outdir / f"lane-{i}.scratch"
        sh = outdir / f"lane-{i}.sh"
        # replay parity: the census configuration's trajectory-perturbing
        # flags (-obs/-census/-paytelemetry) all on, scratch outputs
        sh.write_text(
            "#!/bin/sh\nset -e\n"
            f"cd '{gui}'\n"
            f"nice -n 19 java -Xms3g -Xmx3g -XX:ActiveProcessorCount=2 "
            f"-XX:+ExitOnOutOfMemoryError "
            f"-jar '{Path(args.jar).resolve()}' anvil "
            f"-pairs '{Path(args.pairs).resolve()}' -gpp 5 -f Commander "
            f"-range 0 {pins.CENSUS_GAMES} -seedbase {pins.CENSUS_SEED_BASE} "
            f"-b {args.bridge} "
            f"-obs '{scratch}.obs.zst' -census '{scratch}.census.jsonl' "
            f"-paytelemetry "
            f"-rollout {pins.K_ROLLS} -labels '{outdir}/lane-{i}.out.jsonl' "
            f"-forceschedule '{tsv}'\n")
        sh.chmod(0o755)
    print(f"{args.lanes} lanes -> {outdir} (games {len(games)}, "
          f"rows {len(lines)})")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    sp = sub.add_parser("sample")
    sp.add_argument("--stores", nargs="+", required=True)
    sp.add_argument("--out", required=True)
    sp.set_defaults(fn=sample)
    lp = sub.add_parser("lanes")
    lp.add_argument("--plan", required=True)
    lp.add_argument("--which", choices=["h2", "h4", "end"], required=True)
    lp.add_argument("--lanes", type=int, default=8)
    lp.add_argument("--jar", required=True)
    lp.add_argument("--pairs", required=True)
    lp.add_argument("--bridge", default="grpc:localhost:50065")
    lp.set_defaults(fn=lanes)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
