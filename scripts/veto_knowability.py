"""M9 D1 — veto knowability decomposition (m9-plan.md D1, pinned 2026-08-19).

Question: of the vetoes the current policy eats, what fraction are
knowable-from-public — the acting seat's OWN observation carried enough
information to know the cast was unaffordable/illegal — vs
hidden-info-plausible? This is (a) the baseline the D4/D5 veto-collapse
mechanism check is measured against and (b) the premise check on the
interface theory (ADR-0062: probing-via-veto is optimal play only if
the vetoes are about things the model could in principle know).

Method (pinned at the D1 session): join census veto records to the raw
obs stream at (g, s) — census carries the veto + reason + pick, the obs
dec record carries the exact observation the model saw — and compute
affordability from that observation alone: untapped battlefield sources
(`tap` flag) resolved through a card table parsed from the fork's card
scripts (ManaCost + `A:AB$ Mana ... Produced$`, basic-land subtypes,
tokenscripts), commander tax from `cmdcast`. OPTIMISTIC arithmetic by
design: phyrexian pips payable via life, Combo/Any/ColorIdentity treated
as any color. v2 (ADR-0063 addendum) is sick-aware: `sick` IS in the obs
schema, so tap-production on summoning-sick hosts is excluded from the
usable view and payable-only-with-sick-sources is KNOWABLE
(`sickness_short`); spend-restricted / board-cost production
(RestrictValid, tapXType) is a separate conditional view resolving to
`uncertain`. Optimism only strengthens "unaffordable" verdicts, so
`knowable` classifications are conservative and disagreements
("obs says payable, engine vetoed") land OUTSIDE the knowable numerator.
Windows the arithmetic cannot settle (unparsed costs, chained
mana-costed activations available, unknown battlefield names, snow) go
to an explicit `uncertain` bucket — in the gate denominator, never the
numerator.

Gate basis (pinned): FIRST-ATTEMPT vetoes (census `reask` absent — the
chain-independent M3 rule), mana-relevant reasons only (`unpayable` +
`timing`). Gate: knowable fraction >= 0.50 => premise stands. The
all-reasons decomposition and the all-attempt basis are reported as
secondary tables.

Instrument validity bar (pinned): the same arithmetic must call >= 95%
of engine-ACCEPTED first-attempt casts affordable (accepted casts are
free engine-adjudicated ground truth; the miss rate bounds systematic
classifier error, chiefly cost-reduction statics and card-table gaps).

Usage:
  uv run python scripts/veto_knowability.py classify \
      --pop sampled=data/runs/d6-run17-i000-20260818-101603,data/runs/d6-run17-i000h0-20260818-102516,data/runs/d6-run17-i000h1-20260818-102923 \
      --pop argmax=data/runs/d3-rebaselinearm-s0-20260811-222754,data/runs/d3-rebaselinearm-s1-20260811-225502 \
      --out data/runs/veto-knowability-m9d1
  uv run python scripts/veto_knowability.py report --out data/runs/veto-knowability-m9d1
"""

from __future__ import annotations

import argparse
import io
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

import zstandard

from anvil.pool.mana import (
    ALT_KEYWORD,
    MANA_ABILITY_SA,
    CardInfo,
    Cost,
    build_card_table,
    can_pay,
    cost_from_sa,
    source_views,
)

ROOT = Path(__file__).resolve().parent.parent

MANA_RELEVANT = {"unpayable", "timing"}


# ---------------------------------------------------------------- obs frames


def read_frame(worker: Path, off: int, clen: int) -> list[dict]:
    with open(worker / "obs.zst", "rb") as fh:
        fh.seek(off)
        blob = fh.read(clen)
    out = []
    text = zstandard.ZstdDecompressor().decompress(blob, max_output_size=1 << 28)
    for line in io.TextIOWrapper(io.BytesIO(text), encoding="utf-8"):
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def frame_index(worker: Path) -> dict[int, tuple[int, int]]:
    idx = {}
    f = worker / "obs.idx.jsonl"
    if not f.exists():
        return idx
    for line in open(f):
        try:
            r = json.loads(line)
            idx[r["g"]] = (r["off"], r["clen"])
        except (json.JSONDecodeError, KeyError):
            continue
    return idx


# ---------------------------------------------------------------- classifier

_COLOR_WORD = {"White": "W", "Blue": "U", "Black": "B", "Red": "R", "Green": "G"}
_TYPE_WORDS = ("Creature", "Artifact", "Enchantment", "Instant", "Sorcery",
               "Planeswalker", "Land", "Battle")


def _static_applies(valid: str, activator: str, static_seat: int, seat: int,
                    card: CardInfo) -> bool:
    """Coarse ValidCard/Activator filter match. Unknown conditions match
    (the engine's own unpayable verdict corroborates the raise path; the
    reduce path only downgrades to uncertain)."""
    if activator == "You" and static_seat != seat:
        return False
    if "Opponent" in activator and static_seat == seat:
        return False
    ctypes = set(card.types.split())
    colors = set().union(*card.cost.pips, *card.cost.twobrid_colors) if (
        card.cost.pips or card.cost.twobrid_colors) else set()
    for group in valid.split(","):
        ok = True
        for cond in group.strip().split(".")[1:]:
            neg = cond.startswith("non")
            base = cond[3:] if neg else cond
            if base in _TYPE_WORDS:
                hit = base in ctypes
            elif base in _COLOR_WORD:
                hit = _COLOR_WORD[base] in colors
            else:
                hit = True  # unknown condition — treat as matching
            if hit == neg:
                ok = False
                break
        if ok:
            return True
    return False


def classify_window(cen: dict, dec: dict, table: dict[str, CardInfo],
                    corroborated: bool = True) -> dict:
    """One vetoed (or validation) window -> verdict record. `corroborated`:
    the engine really vetoed this window as unpayable, so its verdict can
    break ties (the statics-tax branch); validation records pass False."""
    obs = dec.get("obs") or {}
    seat = dec.get("p")
    ents = {e["e"]: e for e in obs.get("ents", [])}
    reason = cen.get("veto")

    # -- resolve the picked option (census pick text == opts sa text, modulo
    # truncation on either side)
    pick = cen.get("pick") or ""
    opt = None
    for o in dec.get("opts", []):
        sa = str(o.get("sa") or "")
        if sa == pick or sa.startswith(pick) or pick.startswith(sa):
            opt = o
            break
    if opt is None:
        return {"verdict": "uncertain", "why": "pick_unmatched"}
    ent = ents.get(opt.get("e"))
    if ent is None:
        return {"verdict": "uncertain", "why": "entity_missing"}
    name = ent.get("n", "")
    card = table.get(name)
    zone = ent.get("z")
    sa = str(opt.get("sa") or "")
    kind = opt.get("kind")

    # -- timing reasons: fully public arithmetic on phase/priority/stack
    if reason == "timing":
        ttypes = (card.types if card else "").split()
        flashy = "Instant" in ttypes or (card and "Flash" in card.keywords)
        if flashy:
            return {"verdict": "not_knowable", "why": "timing_flexible", "card": name}
        glob = obs.get("glob", {})
        # both stack representations (anvil.bridge.featurize.quiescent_main):
        # cards on the stack are entities; triggered/activated abilities live
        # only in obs["stack"] (found 2026-09-04; this branch misrouted ~1
        # window per report into timing_unexplained before the fix)
        stack = bool(obs.get("stack")) or any(e.get("z") == "stack" for e in obs.get("ents", []))
        offphase = glob.get("ph") not in ("MAIN1", "MAIN2") or glob.get("ap") != seat
        if offphase or stack:
            return {"verdict": "knowable", "why": "timing", "card": name}
        return {"verdict": "not_knowable", "why": "timing_unexplained", "card": name}

    # -- determine the cost being attempted
    if kind == "ability":
        cost, free = cost_from_sa(sa)
        # a {T}-cost ability from an already-tapped battlefield host is
        # unaffordable on its face, no mana arithmetic needed
        if "T" in free and zone == "battlefield" and ent.get("tap"):
            return {"verdict": "knowable", "why": "source_tapped", "card": name}
        if "T" in free and zone == "battlefield" and ent.get("sick"):
            # {T} ability on a summoning-sick host — unusable, and the obs
            # carries the flag (v2: `sick` IS in the schema, ADR-0063 addendum)
            return {"verdict": "knowable", "why": "ability_sick", "card": name}
        if MANA_ABILITY_SA.search(sa.split(".", 1)[0]):
            # a mana-ability pick rejected by the realizer — rules-payable,
            # the interface can't route it (ADR-0062 artifact family)
            return {"verdict": "not_knowable", "why": "interface_mana_ability",
                    "card": name}
        if cost is None:
            cost = Cost()  # no brace cost — non-mana activation, payable
    else:  # spell cast
        if card is None:
            return {"verdict": "uncertain", "why": "card_unresolved", "card": name}
        if card.altcost:
            return {"verdict": "uncertain", "why": "alternative_cost", "card": name}
        plain = sa.startswith(f"{name} - ") or sa == name
        alt = ALT_KEYWORD.match(sa)
        if plain:
            cost = card.cost  # front face — correct even for multiface plain casts
        elif alt:
            cost, _ = cost_from_sa(sa)
            if cost is None:
                return {"verdict": "uncertain", "why": "altmode_cost_unparsed", "card": name}
        elif card.multiface:
            # split/adventure secondary face shown as effect text — which
            # face's cost applies isn't resolvable from the SA text alone
            return {"verdict": "uncertain", "why": "multiface_mode", "card": name}
        else:
            cost = card.cost  # non-permanent spell displayed as effect text
    if cost.uncertain:
        return {"verdict": "uncertain", "why": cost.uncertain, "card": name}

    # commander tax: cast from the command zone — optimistic: min cmdcast
    extra = 0
    if zone == "command":
        try:
            extra = 2 * min(obs["players"][seat]["cmdcast"])
        except (KeyError, IndexError, TypeError, ValueError):
            extra = 0

    views = source_views(obs, seat, table)
    src_now, src_cond, src_full = views.now, views.cond, views.full
    chained_avail, var_amount_avail = views.chained, views.var_amount
    unknown_untapped = views.unknown_untapped

    # cost-modifying statics anywhere on the battlefield (tapped ones too)
    raise_total, raise_unq, reduce_present = 0, False, False
    if kind != "ability" and card is not None:
        for e in obs.get("ents", []):
            if e.get("z") != "battlefield":
                continue
            info = table.get(e.get("n", ""))
            if info is None:
                continue
            for amt, valid, act in info.raises:
                if _static_applies(valid, act, e.get("c"), seat, card):
                    if amt is None:
                        raise_unq = True
                    else:
                        raise_total += amt
            for amt, valid, act in info.reduces:
                if _static_applies(valid, act, e.get("c"), seat, card):
                    reduce_present = True

    if can_pay(cost, src_now, extra):
        # optimistic arithmetic says payable, the engine said unpayable —
        # unpayability has no hidden causes, so attribute to the named
        # public mechanisms in confidence order
        if corroborated and raise_total:
            taxed = Cost(cost.generic + raise_total, cost.pips, cost.twobrid,
                         cost.twobrid_colors, cost.phyrexian, cost.x, cost.snow)
            if not can_pay(taxed, src_now, extra):
                # a visible tax static closes the gap and the engine agrees
                return {"verdict": "knowable", "why": "statics_tax", "card": name}
        if corroborated and (raise_unq or raise_total):
            return {"verdict": "uncertain", "why": "raisecost_unresolved", "card": name}
        if cost.phyrexian:
            # rules-payable via life; the auto-payer refuses — blind-spot family
            return {"verdict": "not_knowable", "why": "autopayer_phyrexian", "card": name}
        if cost.x:
            return {"verdict": "not_knowable", "why": "autopayer_xcost", "card": name}
        return {"verdict": "not_knowable", "why": "obs_says_payable", "card": name}
    if can_pay(cost, src_cond, extra):
        # payable only through spend-restricted / board-cost production —
        # whether the restriction admits THIS cast is unsettleable here
        return {"verdict": "uncertain", "why": "conditional_production", "card": name}
    if reduce_present:
        # a visible cost reducer could make this affordable after all
        return {"verdict": "uncertain", "why": "reducecost_in_play", "card": name}
    if chained_avail:
        return {"verdict": "uncertain", "why": "chained_source_available", "card": name}
    if var_amount_avail:
        return {"verdict": "uncertain", "why": "variable_amount_source", "card": name}
    if unknown_untapped:
        return {"verdict": "uncertain", "why": "unknown_battlefield_card", "card": name}
    if can_pay(cost, src_full, extra):
        # only counting tap-production on summoning-sick hosts rescues it —
        # unaffordable in fact, and the obs sick flags say so (v2)
        return {"verdict": "knowable", "why": "sickness_short", "card": name}
    # knowable — subtag: colorblind arithmetic distinguishes colors- vs
    # generic-short (treat every pip as generic and recheck)
    total_pips = len(cost.pips) + len(cost.twobrid_colors)
    colorblind = Cost(generic=cost.generic + total_pips)
    sub = "colors_short" if can_pay(colorblind, src_full, extra) else "generic_short"
    return {"verdict": "knowable", "why": sub, "card": name}


# ---------------------------------------------------------------- pipelines


def scan_census(worker: Path):
    """One pass over census.jsonl -> (bases, vetoes, accepted).

    Census `s` is CUMULATIVE per worker while obs `s` resets per game; both
    streams enumerate the same event set in order, so the obs step for a
    census record is s - base[g] where base[g] = the game's minimum census s
    over ALL records (not just chooseSpellAbilityToPlay)."""
    bases: dict[int, int] = {}
    vetoes: dict[int, dict[int, dict]] = {}
    accepted: list[dict] = []
    f = worker / "census.jsonl"
    if not f.exists():
        return bases, vetoes, accepted
    for line in open(f):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        g, s = r.get("g"), r.get("s")
        if g is None or s is None:
            continue
        if g not in bases or s < bases[g]:
            bases[g] = s
        if r.get("by") != "bridge" or r.get("m") != "chooseSpellAbilityToPlay":
            continue
        if r.get("veto"):
            vetoes.setdefault(g, {})[s] = r
        elif r.get("pick") != "pass" and not r.get("reask"):
            accepted.append(r)
    return bases, vetoes, accepted


def classify_run_dir(run_dir: Path, table: dict, val_per_worker: int, rng: random.Random):
    """Yields (kind, cen, result) — kind in {veto, val}."""
    for worker in sorted(run_dir.glob("workers/inv-*")):
        bases, vetoes, accepted = scan_census(worker)
        val = rng.sample(accepted, min(val_per_worker, len(accepted)))
        wanted: dict[int, dict[int, tuple[str, dict]]] = {}
        for g, by_s in vetoes.items():
            for s, r in by_s.items():
                wanted.setdefault(g, {})[s] = ("veto", r)
        for r in val:
            wanted.setdefault(r["g"], {}).setdefault(r["s"], ("val", r))
        idx = frame_index(worker)
        for g, by_s in sorted(wanted.items()):
            if g not in idx:
                continue
            off, clen = idx[g]
            try:
                recs = read_frame(worker, off, clen)
            except Exception:
                continue
            decs = {r["s"]: r for r in recs if r.get("k") == "dec"}
            base = bases.get(g, 0)
            for s, (kind, cen) in by_s.items():
                dec = decs.get(s - base)
                if dec is None or dec.get("m") != "chooseSpellAbilityToPlay":
                    yield kind, cen, {"verdict": "uncertain", "why": "dec_missing"}
                    continue
                if kind == "val":
                    cen = dict(cen)
                    cen["veto"] = "unpayable"  # run the affordability path
                    res = classify_window(cen, dec, table, corroborated=False)
                    yield "val", cen, res
                else:
                    yield "veto", cen, classify_window(cen, dec, table)


def cmd_classify(args):
    table = build_card_table()
    print(f"card table: {len(table)} entries", file=sys.stderr)
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20260819)
    meta = {"instrument": "v2-sick-aware", "pops": {},
            "pin": {"gate": 0.50, "basis": "first-attempt, mana-relevant",
                    "validity_bar": 0.95}}
    with open(out / "windows.jsonl", "w") as wf, open(out / "validation.jsonl", "w") as vf:
        for pop, dirs in args.pops:
            meta["pops"][pop] = dirs
            for d in dirs:
                rd = ROOT / d
                print(f"[{pop}] {rd.name}", file=sys.stderr)
                for kind, cen, res in classify_run_dir(rd, table, args.val_per_worker, rng):
                    rec = {
                        "pop": pop, "run": rd.name, "g": cen.get("g"), "s": cen.get("s"),
                        "t": cen.get("t"), "ph": cen.get("ph"),
                        "reason": cen.get("veto") if kind == "veto" else None,
                        "reask": bool(cen.get("reask")), "pick": (cen.get("pick") or "")[:60],
                        **res,
                    }
                    (wf if kind == "veto" else vf).write(json.dumps(rec) + "\n")
    (out / "meta.json").write_text(json.dumps(meta, indent=1))
    print(f"wrote {out}", file=sys.stderr)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def cmd_report(args):
    out = ROOT / args.out
    windows = [json.loads(x) for x in open(out / "windows.jsonl")]
    vals = [json.loads(x) for x in open(out / "validation.jsonl")]
    meta = json.loads((out / "meta.json").read_text())
    rep: dict = {"pin": meta["pin"], "pops": {}}
    for pop in meta["pops"]:
        W = [w for w in windows if w["pop"] == pop]
        V = [v for v in vals if v["pop"] == pop]
        # validity bar: accepted casts the arithmetic could settle should be
        # payable; unsettleable ones are reported but don't count against it
        v_settled = [v for v in V if v["verdict"] != "uncertain"]
        v_ok = sum(1 for v in v_settled if v["verdict"] == "not_knowable")
        p: dict = {
            "validation": {
                "n_sampled": len(V), "n_settled": len(v_settled),
                "affordable_ok": v_ok,
                "rate": round(v_ok / max(1, len(v_settled)), 4),
                "uncertain_reasons": dict(Counter(v["why"] for v in V
                                                  if v["verdict"] == "uncertain")),
            },
            "all_reasons": dict(Counter(w["reason"] for w in W)),
        }
        for basis, sel in (("first_attempt", [w for w in W if not w["reask"]]),
                           ("all_attempts", W)):
            mr = [w for w in sel if w["reason"] in MANA_RELEVANT]
            k = sum(1 for w in mr if w["verdict"] == "knowable")
            lo, hi = wilson(k, len(mr))
            p[basis] = {
                "n_mana_relevant": len(mr), "knowable": k,
                "fraction": round(k / max(1, len(mr)), 4),
                "ci95": [round(lo, 4), round(hi, 4)],
                "verdicts": dict(Counter(w["verdict"] for w in mr)),
                "taxonomy": dict(Counter(f"{w['verdict']}:{w['why']}" for w in mr)),
            }
        f = p["first_attempt"]
        p["gate"] = {
            "threshold": meta["pin"]["gate"],
            "fraction": f["fraction"], "ci95": f["ci95"],
            "pass": f["fraction"] >= meta["pin"]["gate"],
        }
        rep["pops"][pop] = p
    (out / "report.json").write_text(json.dumps(rep, indent=1))
    for pop, p in rep["pops"].items():
        f = p["first_attempt"]
        v = p["validation"]
        print(f"== {pop} ==")
        print(f"  validity bar: {v['rate']:.4f} affordable on {v['n_settled']} settled "
              f"accepted casts (bar >= {meta['pin']['validity_bar']}) "
              f"{'OK' if v['rate'] >= meta['pin']['validity_bar'] else 'FAIL'}")
        print(f"  first-attempt mana-relevant: n={f['n_mana_relevant']} "
              f"knowable={f['fraction']:.4f} CI95=[{f['ci95'][0]:.4f},{f['ci95'][1]:.4f}] "
              f"gate>=0.50 {'PASS' if p['gate']['pass'] else 'FAIL'}")
        print(f"  verdicts: {f['verdicts']}")
        print(f"  taxonomy: {json.dumps(f['taxonomy'], indent=4)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def pop_arg(s: str):
        name, _, dirs = s.partition("=")
        return (name, [d for d in dirs.split(",") if d])

    c = sub.add_parser("classify")
    c.add_argument("--pop", dest="pops", action="append", type=pop_arg, required=True,
                   metavar="NAME=DIR[,DIR...]")
    c.add_argument("--out", required=True)
    c.add_argument("--val-per-worker", type=int, default=60,
                   help="accepted-cast validation sample per worker")
    c.set_defaults(func=cmd_classify)

    r = sub.add_parser("report")
    r.add_argument("--out", required=True)
    r.set_defaults(func=cmd_report)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
