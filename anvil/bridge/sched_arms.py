"""Which turns can be scheduled, and the schedules tried at each: the eligibility rule over a trajectory
store and the arms of one turn. The inline certifier (`anvil.bridge.certify`) and the paired strength
read (`scripts/sched_paired_read.py`) share it, so they enumerate the same arms at the same window.
The constants are in `anvil.bridge.sched_pins`."""

from __future__ import annotations

import itertools
import random
from collections import Counter
from pathlib import Path

from anvil.bridge import sched_pins as pins
from anvil.pool.mana import can_pay, cmc, resolve_cost, source_views


def eligible_turns(stores: list[str], table) -> tuple[list[dict], dict]:
    """Walk the census stores; -> (eligible turn rows sorted (store, g, t),
    frame counters). Each row carries the fork-window candidate list with
    per-candidate (label, cost bucket, optimistic cmc, affordable-now,
    mana_producer, instant_speed)."""
    from anvil.store.trajectories import TrajectoryStore

    rows: list[dict] = []
    frame = Counter()
    for store in stores:
        ts = TrajectoryStore(Path(store))
        sname = Path(store).name
        for traj in ts.games(skip_undecodable=True):
            g = traj.header["g"]
            players = traj.header.get("players") or []
            seat = next((i for i, p in enumerate(players)
                         if str(p.get("name", "")).startswith("Anvil")), 0)
            groups: dict[int, list] = {}
            for dec in traj.decisions:
                if dec.get("m") != "chooseSpellAbilityToPlay":
                    continue
                if dec.get("p") != seat or dec.get("t", 0) < 1:
                    continue
                groups.setdefault(dec["t"], []).append(dec)
            for t, decs in sorted(groups.items()):
                frame["turn_groups"] += 1
                # fork-consistent window: first MAIN1 own-turn dec with obs
                emis = next((d for d in decs if d.get("obs")
                             and d["obs"].get("glob", {}).get("ph") == "MAIN1"
                             and d["obs"].get("glob", {}).get("ap") == seat), None)
                if emis is None:
                    frame["no_main1_window"] += 1
                    continue
                frame["own_turn_groups"] += 1
                obs = emis["obs"]
                ents = {e["e"]: e for e in obs.get("ents", [])}
                try:
                    cmd_extra = 2 * min(obs["players"][seat]["cmdcast"])
                except (KeyError, IndexError, TypeError, ValueError):
                    cmd_extra = 0
                views = source_views(obs, seat, table)
                seen: set[tuple] = set()
                cands = []
                afford_now = 0
                for opt in emis.get("opts", []):
                    key = (opt.get("e"), str(opt.get("sa") or "")[:60])
                    if key in seen:
                        continue
                    seen.add(key)
                    bucket, cost, extra, name = resolve_cost(opt, ents, table)
                    if bucket == "spell" and ents.get(opt.get("e"), {}).get("z") == "command":
                        extra = cmd_extra
                    if bucket not in ("spell", "ability") or cost is None:
                        continue
                    label = str(opt.get("sa") or "")[:60]
                    if "\t" in label or "\n" in label:
                        frame["label_tab_dropped"] += 1
                        continue
                    ok = can_pay(cost, views.now, extra)
                    afford_now += int(ok)
                    card = table.get(name)
                    cands.append({
                        "label": label,
                        "cmc": cmc(cost, extra),
                        "afford": ok,
                        "mana_producer": bool(card and card.prod),
                        "instant_speed": bool(card and (
                            "Instant" in (card.types or "")
                            or "Flash" in (card.keywords or ""))),
                    })
                if afford_now < 2:
                    continue
                rows.append({
                    "store": sname, "g": g, "t": t, "seat": seat,
                    "cands": [c for c in cands if c["afford"]],
                    # census-convention strata inputs (exploratory reads):
                    # capacity = now-sources; demand computable from cands
                    "capacity": len(views.now),
                })
    rows.sort(key=lambda r: (r["store"], r["g"], r["t"]))
    return rows, dict(frame)


def _dedup_append(arms: list[tuple[str, ...]], seq: tuple[str, ...]) -> None:
    if seq not in arms:
        arms.append(seq)


def build_arms(row: dict) -> list[tuple[str, ...]]:
    """Ordered label sequences for one turn, per spec knob b. Index in the
    returned list + 1 = armId (stable given the row + pins)."""
    cands = row["cands"]
    n = len(cands)
    if n <= 3:
        arms: list[tuple[str, ...]] = []
        labels = [c["label"] for c in cands]
        for k in range(0, n + 1):
            for sub in itertools.permutations(labels, k):
                _dedup_append(arms, sub)
        return arms[: pins.ARM_CAP]

    by_cost_desc = sorted(cands, key=lambda c: (-c["cmc"], c["label"]))
    by_cost_asc = sorted(cands, key=lambda c: (c["cmc"], c["label"]))
    lab = lambda cs: tuple(c["label"] for c in cs)  # noqa: E731

    arms = []
    _dedup_append(arms, ())                          # hold-all
    _dedup_append(arms, lab(by_cost_desc[:3]))       # greedy-max-spend
    ramp = [c for c in cands if c["mana_producer"]]
    rest = [c for c in by_cost_desc if not c["mana_producer"]]
    _dedup_append(arms, lab((sorted(ramp, key=lambda c: (c["cmc"], c["label"]))
                             + rest)[:3]))           # ramp-first
    _dedup_append(arms, lab(by_cost_asc[:3]))        # curve-ascending
    _dedup_append(arms, lab(by_cost_desc))           # curve-descending (all)
    noint = [c for c in by_cost_desc if not c["instant_speed"]]
    _dedup_append(arms, lab(noint[:3]))              # hold-interaction

    rng = random.Random(pins.arm_fill_seed(row["g"], row["t"]))
    labels = [c["label"] for c in cands]
    tries = 0
    while len(arms) < pins.ARM_CAP and tries < 500:
        tries += 1
        k = rng.randint(1, min(n, 4))
        seq = tuple(rng.sample(labels, k))
        _dedup_append(arms, seq)
    return arms[: pins.ARM_CAP]
