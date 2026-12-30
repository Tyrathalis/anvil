"""A v2 arm's closeout packet, scored through `anvil.outcome` (ADR-0141, point 8; `O-093`; docs/data/README.md).

Reads docs/data/arms/<arm>.yaml, recomputes every read from the runs' v2 frames (or, for a side that played
through the old bridge, from its `games.jsonl`) with `anvil.v2.reads`, writes one record a read to
docs/data/reads/<id>.json, evaluates every rule and writes docs/generated/arms/<arm>.md. It is
`scripts/arm_close_report.py`'s counterpart for v2: that script keeps M13's scoring so M13's figures reproduce,
and refuses a v2 read's kind; this one refuses that script's kinds. The arm file's top level, its rules and its
resolutions are the same.

A read's `kind` is `v2-score` (the score of one answerer's seats) or `v2-paired` (that score's difference from a
reference, joined on seed, decks and seat). Its keys:

  a         the arm's runs: a list, or a mapping of fit name to runs when the arm has several fits
  b         the reference's runs, for a paired read: a list (every fit is paired with it) or a mapping by fit
  answerer  whose seats are scored (default `model`)
  unit      the deck group of the variance split: `deck` (default), `matchup` or `opponent`
  expect    what the runs must be: `games` (the games a fit plays, counted before any is lost), `a_fork_commit`,
            `b_fork_commit` and `pool`; and `handover`, the callbacks that may be handed to the heuristic because
            the checkpoint's fit record keeps their task from the network (none unless listed); and
            `skipped`, a mapping of `a` or `b` to the games of that side the harness gave up on, which must
            be the count its runs' `skips.json` hold (a skipped game still counts against the arm restated)
  mirror    true where `b` is the heuristic on both seats of the arm's own games (scripts/v2_rung_play.sh,
            STATE=heuristic): the difference is of the same deck in the same seat
  by_deck   true prints the read's figure for each deck the read seat played
  omitted   a reason; the read was not run on purpose

A rule's `stat` is one of STATS. `t` and `delta_pp` are the paired difference over the pairs both sides scored;
`t_restated` and `delta_restated_pp` are the same difference **with every lost game counted against the arm**
(a void, unscored, missing or faulted game of the arm scores 0, and such a game of the reference scores 1 for the
reference), which is how the plan has a verdict restated. The restatement is the lowest the mean over every key
can be and is no bound on the plain figure, so a rule that the arm is BELOW is registered on `t` or `delta_pp`.
Every t is on an error that takes the rows of one pairing key as one draw: fits read on one set of seeds, or
paired with one reference, are not independent rows. `void_share`, `cap_share` and `fault_share` are of the arm's
games; `lost_share` is the share of the join's keys that gave no pair.

A read with fewer than two scored games, or fewer than two pairs, has no figure and writes no record.

`--strict` is the close. It publishes nothing while anything holds: a read whose runs are not on disk and is not
omitted, an omission with no reason, a read with no `expect` or one its runs do not meet (the games a fit plays,
each side's fork commit and the pool are all named, and a side that states no pool does not meet one), a side
whose games were played on two fork commits, two sides of two formats, a key that one side of a paired read holds
and the other does not, and a rule that is TRIGGERED with no resolution, UNREADABLE or NOT READ.

Usage:
  uv run python scripts/v2_arm_close.py --arm <arm>
  uv run python scripts/v2_arm_close.py --arm <arm> --dry-run     # print the packet, write nothing
  uv run python scripts/v2_arm_close.py --arm <arm> --strict      # the close
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import sys
from pathlib import Path
from typing import Any

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arm_close_report as old  # noqa: E402

from anvil.v2 import reads, variance  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
KINDS = ("v2-score", "v2-paired")
READ_KEYS = {"id", "kind", "ckpt", "ref", "opponent", "note", "a", "b", "answerer", "unit", "expect", "mirror", "by_deck", "omitted"}
EXPECT_KEYS = {"games", "a_fork_commit", "b_fork_commit", "pool", "handover", "skipped"}
SCORE_STATS = ("score", "void_share", "cap_share", "fault_share")
STATS = SCORE_STATS + ("t", "delta_pp", "t_matchup", "t_restated", "delta_restated_pp", "lost_share")
SCORING_RULE = "anvil.outcome: win 1, rules draw 0.5 each, cap 0 for every seat, void and stop out"


def load_arm(name: str, repo: Path) -> dict:
    arm = yaml.safe_load((repo / "docs/data/arms" / f"{name}.yaml").read_text())
    old.check_keys(f"arm {name}", arm, old.ARM_KEYS, {"arm", "adr", "reads", "rules"})
    if arm["arm"] != name:
        raise SystemExit(f"arm {name}: its file names the arm {arm['arm']!r}")
    kinds = {}
    for r in arm["reads"]:
        old.check_keys(f"read {r.get('id')}", r, READ_KEYS, {"id", "kind", "ckpt", "ref"})
        if r["kind"] not in KINDS:
            raise SystemExit(f"read {r['id']}: kind is one of {KINDS}; scripts/arm_close_report.py closes the others")
        if "omitted" not in r:
            if "a" not in r or (r["kind"] == "v2-paired") != ("b" in r):
                raise SystemExit(f"read {r['id']}: a {r['kind']} read names a" + (" and b" if r["kind"] == "v2-paired" else " and no b"))
            if isinstance(r.get("b"), dict) and (not isinstance(r["a"], dict) or set(r["b"]) != set(r["a"])):
                raise SystemExit(f"read {r['id']}: b by fit names the fits of a")
        if "expect" in r:
            old.check_keys(f"read {r['id']}: expect", r["expect"], EXPECT_KEYS, set())
        if r.get("unit", "deck") not in ("deck", "matchup", "opponent"):
            raise SystemExit(f"read {r['id']}: unit is deck, matchup or opponent")
        if r["id"] in kinds:
            raise SystemExit(f"read {r['id']}: the id is used twice")
        kinds[r["id"]] = r["kind"]
    for rule in arm["rules"]:
        old.check_keys(f"rule {rule.get('id')}", rule, old.RULE_KEYS, {"id", "source", "read", "stat", "then"})
        if rule["read"] not in kinds:
            raise SystemExit(f"rule {rule['id']}: no read {rule['read']}")
        if "min" not in rule and "max" not in rule:
            raise SystemExit(f"rule {rule['id']}: a rule has min, max or both")
        allowed = STATS if kinds[rule["read"]] == "v2-paired" else SCORE_STATS
        if rule["stat"] not in allowed:
            raise SystemExit(f"rule {rule['id']}: stat is one of {allowed} on a {kinds[rule['read']]} read")
    for w in arm.get("resolutions") or []:
        old.check_keys(f"resolution of {w.get('rule')}", w, old.RESOLUTION_KEYS, old.RESOLUTION_KEYS)
        if w["action"] not in ("acted", "waived"):
            raise SystemExit(f"resolution of {w['rule']}: action is acted or waived")
    return arm


def fits_of(side) -> dict[str, list[str]]:
    """A side's runs by fit: a plain list is the one fit named `fit`."""
    return {str(k): list(v) for k, v in side.items()} if isinstance(side, dict) else {"fit": list(side)}


def load_games(runs: list[str], repo: Path) -> list[reads.GameEnd] | None:
    """A fit's games, or None when a run is not on disk or holds neither frames nor an old-bridge run's rows."""
    paths = [repo / r for r in runs]
    if not paths or not all(p.is_dir() and (reads.has_frames(p) or ((p / "run.json").exists()
                                                                    and (p / "games.jsonl").exists())) for p in paths):
        return None
    return [g for p in paths for g in reads.run_ends(p)]


def _fin(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _clean(x: Any) -> Any:
    """JSON without a number that is not finite: such a number is written as null."""
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return x


def _merge_tally(tallies: list[dict]) -> dict:
    out: dict = {"games": 0, "scored": 0, "faulted_games": 0, "handed_games": 0, "kinds": {}, "caps": {},
                 "voids": {}, "stops": {}, "faults": {}, "handed": {}}
    for t in tallies:
        for k in ("games", "scored", "faulted_games", "handed_games"):
            out[k] += t[k]
        for k in ("kinds", "caps", "voids", "stops", "faults", "handed"):
            for name, n in t[k].items():
                out[k][name] = out[k].get(name, 0) + n
    return out


def _handed(spec: dict, side: str, tally: dict) -> list[str]:
    """What holds the close where a side handed over a callback the read does not list."""
    extra = sorted(set(tally["handed"]) - set((spec.get("expect") or {}).get("handover") or []))
    return [f"{spec['id']}: side {side} handed {extra} to the heuristic, which `expect: handover` does not list"] \
        if extra else []


def _skipped(spec: dict, side: str, runs: list[str], repo: Path) -> tuple[int, list[str]]:
    """The games a side is declared to have skipped, and what holds the close where its runs say another count."""
    said = int(((spec.get("expect") or {}).get("skipped") or {}).get(side, 0))
    files = [repo / r / "skips.json" for r in runs]
    found = sum(len(json.loads(f.read_text())["indices"]) for f in files if f.exists())
    if said and said != found:
        return 0, [f"{spec['id']}: `expect: skipped` says {said} of side {side} and its runs' skips.json hold {found}"]
    return said, []


def read_one(spec: dict, repo: Path) -> tuple[dict | None, list[str]]:
    """A read's record and what holds its strict close. None when a run is not on disk."""
    answerer, unit = spec.get("answerer", "model"), spec.get("unit", "deck")
    a_fits = fits_of(spec["a"])
    a_loaded = {fit: load_games(runs, repo) for fit, runs in a_fits.items()}
    a_games = {fit: g for fit, g in a_loaded.items() if g is not None}
    if len(a_games) != len(a_loaded):
        return None, []
    rows = {fit: reads.seat_rows(g, answerer)[0] for fit, g in a_games.items()}
    no_seat = sum(reads.seat_rows(g, answerer)[1] for g in a_games.values())
    pooled = reads.pooled(rows, unit)
    if pooled["n"] < 2:
        return None, [f"{spec['id']}: " + ("no scored game" if not pooled["n"] else "one scored game")
                      + f" of the {answerer} seat on side a"]
    tally = _merge_tally([reads.tally(g) for g in a_games.values()])
    games = tally["games"]
    ident_a = reads.identity([g for gs in a_games.values() for g in gs])
    rec: dict = {
        "answerer": answerer, "n_scored": pooled["n"], "score": pooled["mean"], "se": pooled["se"],
        "se_matchup": pooled["se_matchup"], "matchups": pooled["matchups"],
        "se_decks": pooled["se_decks"], "se_rows": pooled.get("se_rows"),
        "games": games, "caps": tally["kinds"].get("cap", 0), "voids": tally["kinds"].get("void", 0),
        "kinds": tally["kinds"], "caps_by_reason": tally["caps"], "voids_by_cause": tally["voids"],
        "stops": tally["stops"], "faulted_games": tally["faulted_games"], "faults": tally["faults"],
        "handed_games": tally["handed_games"], "handed": tally["handed"],
        "no_single_seat": no_seat, "fits": {fit: len(g) for fit, g in a_games.items()},
        "by_fit": pooled["by_run"] if len(a_fits) > 1 else None,
        "split": pooled["split"], "unit": unit, "scoring_rule": SCORING_RULE,
        "source": {"a": a_fits}, "identity": {"a": ident_a},
    }
    stats: dict = {
        "score": pooled["mean"],
        "void_share": tally["kinds"].get("void", 0) / games if games else math.nan,
        "cap_share": tally["kinds"].get("cap", 0) / games if games else math.nan,
        "fault_share": tally["faulted_games"] / games if games else math.nan,
    }
    held: list[str] = []
    expect = spec.get("expect") or {}
    if not expect:
        held.append(f"{spec['id']}: no expect block (the games a fit plays, the fork commits and the pool)")
    if len(ident_a["fork_commit"]) > 1:
        held.append(f"{spec['id']}: side a was played on the fork commits {ident_a['fork_commit']}")
    skip_a, wrong = _skipped(spec, "a", [r for runs in a_fits.values() for r in runs], repo)
    held += wrong
    if skip_a and len(a_fits) > 1:
        held.append(f"{spec['id']}: `expect: skipped` is for a side of one fit")
    for fit, g in a_games.items():
        if "games" in expect and len(g) != expect["games"] - skip_a:
            held.append(f"{spec['id']}: fit {fit} holds {len(g)} games, not the {expect['games']} expected")
    if "a_fork_commit" in expect and ident_a["fork_commit"] != [str(expect["a_fork_commit"])[:10]]:
        held.append(f"{spec['id']}: side a's fork commit is {ident_a['fork_commit']}, not {expect['a_fork_commit']}")
    if "pool" in expect and ident_a["pool"] != [str(expect["pool"])]:
        held.append(f"{spec['id']}: side a's pool is {_stated(ident_a['pool'])}, not {expect['pool']}")
    held += _handed(spec, "a", tally)
    if no_seat:
        held.append(f"{spec['id']}: {no_seat} games of side a have no single {answerer} seat")

    if spec.get("by_deck") and spec["kind"] == "v2-score":
        rec["by_deck"] = reads.by_deck([r for rs in rows.values() for r in rs])
    if spec["kind"] == "v2-paired":
        b_fits = fits_of(spec["b"])
        shared = not isinstance(spec["b"], dict)
        b_loaded = {fit: load_games(runs, repo) for fit, runs in b_fits.items()}
        b_games = {fit: g for fit, g in b_loaded.items() if g is not None}
        if len(b_games) != len(b_loaded):
            return None, []
        if spec.get("mirror"):
            every = [g for gs in a_games.values() for g in gs]
            b_games = {fit: reads.mirrored(g, every, answerer) for fit, g in b_games.items()}
        pairs, infos = {}, {}
        for fit, g in a_games.items():
            pairs[fit], infos[fit] = reads.paired_rows(g, b_games["fit" if shared else fit], answerer)
        pp = reads.pooled(pairs, unit)
        if pp["n"] < 2:
            return None, [f"{spec['id']}: {pp['n']} pair{'' if pp['n'] == 1 else 's'} scored on both sides (the join "
                          f"held {sum(i['joined'] for i in infos.values())} keys); the two sides did not play the same games"]
        worst_v, worst_c, worst_k, against, lost, joined = [], [], [], {}, 0, 0
        for fit, g in a_games.items():
            # the restatement, pooled over the fits from each fit's own keys
            info = infos[fit]
            r = info["restated"]
            for k, n in r["counted_against"].items():
                against[k] = against.get(k, 0) + n
            lost += info["only_a"] + info["only_b"] + sum(info["unscored_in"].values())
            joined += info["joined"]
            wv, wc, wk = reads.restated_rows(g, b_games["fit" if shared else fit], answerer)
            worst_v += wv
            worst_c += wc
            worst_k += wk
        restated = reads.restated_figure(worst_v, worst_c, worst_k)
        ident_b = reads.identity([g for gs in b_games.values() for g in gs])
        tally_b = _merge_tally([reads.tally(g) for g in b_games.values()])
        held += _handed(spec, "b", tally_b)
        rec.update({
            "paired_n": pp["n"], "paired_delta": pp["mean"], "paired_se": pp["se"],
            "paired_se_matchup": pp["se_matchup"], "paired_se_decks": pp["se_decks"],
            "paired_se_rows": pp.get("se_rows"), "t": reads.t_of(pp), "t_matchup": reads.t_of(pp, "se_matchup"),
            "paired_by_fit": pp["by_run"] if len(a_fits) > 1 else None, "paired_split": pp["split"],
            "shared_reference": shared and len(a_fits) > 1,
            "joined": joined, "lost": lost,
            "unscored_in": {s: sum(i["unscored_in"].get(s, 0) for i in infos.values()) for s in ("a", "b", "both")},
            "only_a": sum(i["only_a"] for i in infos.values()), "only_b": sum(i["only_b"] for i in infos.values()),
            "restated": {"n": restated["n"], "delta": restated["mean"], "se": restated["se"],
                         "t": reads.t_of(restated), "counted_against": dict(sorted(against.items()))},
            "reference": {"games": tally_b["games"], "kinds": tally_b["kinds"], "caps_by_reason": tally_b["caps"],
                          "voids_by_cause": tally_b["voids"], "handed_games": tally_b["handed_games"],
                          "handed": tally_b["handed"]},
        })
        rec["source"]["b"] = b_fits
        if spec.get("by_deck"):
            rec["by_deck"] = reads.by_deck([r for rs in pairs.values() for r in rs])
        rec["identity"]["b"] = ident_b
        stats.update({
            "t": reads.t_of(pp), "delta_pp": 100 * pp["mean"], "t_matchup": reads.t_of(pp, "se_matchup"),
            "t_restated": reads.t_of(restated), "delta_restated_pp": 100 * restated["mean"],
            "lost_share": lost / (joined + rec["only_a"] + rec["only_b"]) if joined + rec["only_a"] + rec["only_b"] else math.nan,
        })
        if len(ident_b["fork_commit"]) > 1:
            held.append(f"{spec['id']}: side b was played on the fork commits {ident_b['fork_commit']}")
        if "b_fork_commit" in expect and ident_b["fork_commit"] != [str(expect["b_fork_commit"])[:10]]:
            held.append(f"{spec['id']}: side b's fork commit is {ident_b['fork_commit']}, not {expect['b_fork_commit']}")
        if expect and not {"a_fork_commit", "b_fork_commit"} <= set(expect):
            held.append(f"{spec['id']}: expect names the fork commit of each side of a paired read")
        if "pool" in expect and ident_b["pool"] != [str(expect["pool"])]:
            held.append(f"{spec['id']}: side b's pool is {_stated(ident_b['pool'])}, not {expect['pool']}")
        if ident_a["fmt"] != ident_b["fmt"]:
            held.append(f"{spec['id']}: side a's format is {_stated(ident_a['fmt'])} and side b's {_stated(ident_b['fmt'])}")
        skip_b, wrong = _skipped(spec, "b", [r for runs in b_fits.values() for r in runs], repo)
        held += wrong
        if skip_b and len(b_fits) > 1:
            held.append(f"{spec['id']}: `expect: skipped` is for a side of one fit")
        if rec["only_a"] > skip_b or rec["only_b"] > skip_a:
            held.append(f"{spec['id']}: {rec['only_a']} keys are on side a alone and {rec['only_b']} on side b alone; "
                        "the two sides did not play the same games")
        for fit, g in b_games.items():
            if "games" in expect and len(g) != expect["games"] - skip_b:
                held.append(f"{spec['id']}: the reference{'' if shared else ' of fit ' + fit} holds {len(g)} games, "
                            f"not the {expect['games']} expected")
    elif expect and "a_fork_commit" not in expect:
        held.append(f"{spec['id']}: expect names the fork commit of side a")
    if expect and "games" not in expect:
        held.append(f"{spec['id']}: expect names the games a fit plays")
    if expect and "pool" not in expect:
        held.append(f"{spec['id']}: expect names the pool")
    rec["rule_stats"] = stats          # not `stats`: the project map prints a record with that key as a report
    return rec, held


def _stated(values: list[str]) -> str:
    """A side's pools or formats as a hold prints them; a blank one is not stated by the run."""
    return "not stated by its frames or its manifest" if values == [""] else str(values)


def _differ(a: dict[str, list[str]], b: dict[str, list[str]]) -> list[str]:
    return [f"{k} ({_stated(a[k])} and {_stated(b[k])})" for k in a if a[k] != b[k]]


def _also(se: float | None, rows: float | None, scale: float, nd: int) -> str:
    """The errors beside a figure's own: with the decks as a sample, and taking every row as independent."""
    out = (f" It is ± {scale * se:.{nd}f} with the decks as a sample (two games are dependent where they share a "
           "deck in either seat)." if se is not None and not math.isnan(se) else
           " It has no error with the decks as a sample (fewer than three decks, or an estimate below zero).")
    if rows is not None and not math.isnan(rows):
        out += (f" Two rows of one pairing key are one draw in every error here; ± {scale * rows:.{nd}f} is the error "
                "that takes the rows as independent, and it is short.")
    return out


def _pm(mean: float | None, se: float | None, scale: float = 1.0, nd: int = 4, sign: bool = False) -> str:
    if mean is None or (isinstance(mean, float) and math.isnan(mean)):
        return "no figure"
    s = f"{scale * mean:+.{nd}f}" if sign else f"{scale * mean:.{nd}f}"
    return s + (f" ± {scale * se:.{nd}f}" if se is not None and not math.isnan(se) else "")


def packet(arm: dict, recs: dict[str, dict | None], rule_rows: list[str], why: dict[str, str] | None = None) -> str:
    lines = [
        f"<!-- GENERATED by scripts/v2_arm_close.py from docs/data/arms/{arm['arm']}.yaml. Do not edit. -->",
        f"# Closeout packet: {arm['arm']}", "",
        f"Decision record: {arm['adr']}. Verdict checkpoint: `{arm.get('verdict_ckpt', '')}`. Scored through "
        "`anvil.outcome`: a win is 1, a rules draw a half for each seat, a cap 0 for every seat, and a void or a "
        "stop has no score. Differences are in points with one standard error.", "",
        "## Reads", "",
        "| read | checkpoint | against | score | difference | t | restated | scored | pairs | caps | void | faulted |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    detail: list[str] = []
    for spec in arm["reads"]:
        r = recs[spec["id"]]
        against = f"`{spec['ref']}`" + (f", {spec['opponent']}" if spec.get("opponent") else "")
        if r is None or "omitted" in r:
            what = (f"NO FIGURE: {why[spec['id']]}" if why and spec["id"] in why else "MISSING") if r is None \
                else f"OMITTED: {r['omitted']}" + (" (its runs are on disk and were not read)" if r.get("on_disk") else "")
            lines.append(f"| `{spec['id']}` | `{spec['ckpt']}` | {against} | {what} | | | | | | | | |")
            continue
        note = f" ({spec['note']})" if spec.get("note") else ""
        paired = spec["kind"] == "v2-paired"
        diff = _pm(r["paired_delta"], r["paired_se"], 100, 2, True) if paired else ""
        t = f"{r['t']:+.2f}" if paired and r["t"] is not None and not math.isnan(r["t"]) else ""
        rs = r.get("restated") or {}
        restated = (_pm(rs["delta"], rs["se"], 100, 2, True) + (f", t {rs['t']:+.2f}" if not math.isnan(rs["t"]) else "")
                    if paired else "")
        lines.append(f"| `{spec['id']}`{note} | `{spec['ckpt']}` | {against} | {_pm(r['score'], r['se'])} | {diff} "
                     f"| {t} | {restated} | {r['n_scored']} | {r.get('paired_n', '')} | {r['caps']} | {r['voids']} "
                     f"| {r['faulted_games']} |")
        d = [f"### `{spec['id']}`", "",
             f"- Side a: {r['games']} games in {len(r['fits'])} fit{'s' if len(r['fits']) != 1 else ''}; by kind "
             f"{r['kinds']}; caps by reason {r['caps_by_reason'] or 'none'}; voids by cause "
             f"{r['voids_by_cause'] or 'none'}; stops {r['stops'] or 'none'}; faults {r['faults'] or 'none'} in "
             f"{r['faulted_games']} games; handed to the heuristic {r['handed'] or 'nothing'} in "
             f"{r['handed_games']} games. Fork commit {r['identity']['a']['fork_commit']}, pool "
             f"{r['identity']['a']['pool']}.",
             f"- The {r['answerer']} seat's score is {_pm(r['score'], r['se'])} over {r['n_scored']} scored games, "
             f"and ± {r['se_matchup']:.4f} clustered on {r['matchups']} matchups." + _also(r["se_decks"], r["se_rows"], 1, 4)]
        if r.get("by_fit"):
            d.append("- By fit: " + "; ".join(f"`{fit}` {_pm(f['mean'], f['se'])} on {f['n']}" for fit, f in r["by_fit"].items()) + ".")
        if paired:
            ref = r["reference"]
            d += [f"- Side b: {ref['games']} games; by kind {ref['kinds']}; caps by reason "
                  f"{ref['caps_by_reason'] or 'none'}; voids by cause {ref['voids_by_cause'] or 'none'}; handed to the "
                  f"heuristic {ref['handed'] or 'nothing'}. Fork commit "
                  f"{r['identity']['b']['fork_commit']}, pool {r['identity']['b']['pool']}.",
                  f"- The paired difference is {_pm(r['paired_delta'], r['paired_se'], 100, 2, True)} points over "
                  f"{r['paired_n']} pairs, and ± {100 * r['paired_se_matchup']:.2f} clustered by matchup. The join "
                  f"held {r['joined']} keys; {r['only_a']} were on side a alone, {r['only_b']} on side b alone, and "
                  f"{r['unscored_in']['a']} were unscored on side a alone, {r['unscored_in']['b']} on side b alone "
                  f"and {r['unscored_in']['both']} on both." + _also(r["paired_se_decks"], r["paired_se_rows"], 100, 2),
                  f"- Restated with every lost game against the arm: {_pm(rs['delta'], rs['se'], 100, 2, True)} "
                  f"points over {rs['n']} keys (counted against: {rs['counted_against'] or 'nothing'})."]
            if r.get("paired_by_fit"):
                d.append("- By fit: " + "; ".join(f"`{fit}` {_pm(f['mean'], f['se'], 100, 2, True)} on {f['n']}"
                                                  for fit, f in r["paired_by_fit"].items()) + "."
                         + (" Every fit is paired with one reference, so the run source of the split is the fits' alone."
                            if r["shared_reference"] else ""))
            differ = _differ(r["identity"]["a"], r["identity"]["b"])
            if differ:
                d.append(f"- **The two sides differ in {'; '.join(differ)}.** A difference across a dataset boundary "
                         "is not a comparison; the read's `expect` says which commits were meant.")
        d += ["", "```"] + variance.lines(r["split"], r["unit"], 100, "score, in points")
        if paired:
            d += variance.lines(r["paired_split"], r["unit"], 100, "paired difference, in points")
        detail += d + ["```", ""]
        if r.get("by_deck"):
            detail += ["| the read seat's deck | games | " + ("difference, in points |" if paired else "score, in points |"),
                       "|---|---|---|"] + [f"| {deck} | {f['n']} | {_pm(f['mean'], f['se'], 100, 1, paired)} |"
                                           for deck, f in r["by_deck"].items()] + [""]
    lines += ["", "A read is restated with a void, unscored, missing or faulted game of the arm at 0 and such a game "
              "of the reference at 1 for the reference. It is the lowest the mean over every key can be, not a bound "
              "on the plain figure. A verdict that holds only without its lost games is reported as invalid.", ""] + detail
    lines += ["## Pre-registered rules", "", "| rule | source | outcome | test | if triggered |", "|---|---|---|---|---|"]
    lines += rule_rows
    lines += ["", "A TRIGGERED rule gets a resolution in the arm's file (acted or waived, by whom and why) before the "
              "close is written."]
    return "\n".join(lines) + "\n"


def close(name: str, repo: Path, strict: bool = False, today: str | None = None
          ) -> tuple[str, list[str], list[str], list[tuple[Path, dict]]]:
    """The packet, what holds the strict close, the open rules and the records to publish."""
    arm = load_arm(name, repo)
    waivers = {w["rule"]: w for w in arm.get("resolutions") or []}
    today = today or datetime.date.today().isoformat()
    recs: dict[str, dict | None] = {}
    held: list[str] = []
    records: list[tuple[Path, dict]] = []
    why: dict[str, str] = {}
    for spec in arm["reads"]:
        if "omitted" in spec:
            if strict and not str(spec["omitted"] or "").strip():
                held.append(f"{spec['id']}: omitted with no reason")
            named = [r for side in (spec.get("a"), spec.get("b")) if side for runs in fits_of(side).values() for r in runs]
            recs[spec["id"]] = {"omitted": spec["omitted"],
                                "on_disk": bool(named) and all((repo / r).is_dir() for r in named)}
            continue
        got, problems = read_one(spec, repo)
        if got is None:
            if strict:
                held += problems or [f"{spec['id']}: MISSING (neither on file nor omitted)"]
            recs[spec["id"]] = None
            if problems:
                why[spec["id"]] = "; ".join(p.split(": ", 1)[1] for p in problems)
            continue
        if strict:
            held += problems
        got = {"id": spec["id"], "arm": arm["arm"], "kind": spec["kind"], "ckpt": spec["ckpt"], "ref": spec["ref"],
               "opponent": spec.get("opponent"), "note": spec.get("note"), **got, "problems": problems,
               "generated_by": "scripts/v2_arm_close.py"}
        recs[spec["id"]] = got
        out = repo / "docs/data/reads" / f"{spec['id']}.json"
        written = _clean(got)
        prior = json.loads(out.read_text()) if out.exists() else {}
        written["date"] = prior.get("date", today) if {k: v for k, v in prior.items() if k != "date"} == written else today
        records.append((out, written))
    rule_rows, open_rules = [], []
    for rule in arm["rules"]:
        r = recs[rule["read"]]
        view = r if r is None or "omitted" in r else {"stats": {k: _fin(v) for k, v in r["rule_stats"].items()}}
        outcome_, test = old.rule_outcome(rule, view, waivers)
        if outcome_ in ("TRIGGERED", "UNREADABLE") or (strict and outcome_ == "NOT READ"):
            open_rules.append(rule["id"])
        rule_rows.append(f"| `{rule['id']}` on `{rule['read']}` ({old.rule_band(rule)}) | {rule['source']} | "
                         f"**{outcome_}** | {test} | {rule['then']} |")
    return packet(arm, recs, rule_rows, why), held, open_rules, records


def main() -> None:
    ap = argparse.ArgumentParser(description="a v2 arm's closeout packet, scored through anvil.outcome")
    ap.add_argument("--arm", required=True)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 3 if a triggered rule has no resolution")
    ap.add_argument("--dry-run", action="store_true", help="as --check, and print the packet a full run would write")
    ap.add_argument("--strict", action="store_true", help="the close: nothing is published while anything holds")
    a = ap.parse_args()
    a.check = a.check or a.dry_run
    text, held, open_rules, records = close(a.arm, REPO, a.strict)
    publish = not a.check and not (a.strict and (held or open_rules))
    if publish:
        for out, rec in records:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rec, indent=1, allow_nan=False) + "\n")
        out = REPO / "docs/generated/arms" / f"{a.arm}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    elif not a.check:
        print("the strict close holds: no read record and no packet were written", file=sys.stderr)
    if not a.check or a.dry_run:
        print(text, end="")
    for h in held:
        print(f"HELD: {h}", file=sys.stderr)
    if open_rules:
        print(f"OPEN: triggered with no resolution, or unreadable{', or not read' if a.strict else ''}: "
              f"{', '.join(open_rules)}", file=sys.stderr)
    if open_rules or held:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
