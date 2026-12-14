"""The lookahead pilot's reads (docs/design/v2-lookahead-pilot.md, "The games", "The fit", "The reads" and
"The lines"; arm docs/data/arms/v2-lookahead-pilot.yaml). Each subcommand reads run directories already on
disk, prints its table and its line's verdict, and writes a JSON file with `--out`, atomically and with no NaN
(a figure that cannot be computed is null). It plays nothing. Missing or non-finite evidence fails closed: it
gives no verdict, never a clear one.

  paired     A minus B, paired by game through paired_arms.validated_pairs (one run per seed base and seat on
             each side, both seats, the declared bases, complete ranges, the seeds and ordered decks of every
             game), each seed base printed apart and pooled: the by-game standard error and t, the
             matchup-clustered and the seed-index-clustered errors beside them. `--line lift --pooled` gives line
             1's verdict on the generation and the second tranche pooled, `--line lift` on the generation alone
             (the second tranche's own lift is printed with no line: only the pooled read decides), `--line dose`
             lines 2 to 4 for one dose, `--line doubled` the doubled read.
  doses      the production fit's outcome for each of the plan's two doses, once line 1 is confirmed: the
             grid's contract (scripts/lookahead_fit_grid.py's `contract.json`: the production grid, the frozen
             teacher by content, the confirmed lift's searched runs), its finished manifest's selections, each
             served dose's chosen evaluation at its grid position and its checkpoint by content, bound by the
             contract's digest; or the dose dropped with the selection's reason. Every later stage takes its
             doses from it and from nothing else.
  shakedown-check  each dose's outcome from the shakedown's completion (its DONE's digests, its doses the
             fit's, the teacher's and each dose's arms through their records, each report of those arms with
             its verdict file's verdict): go, stopped with its stops, or dropped.
  decide     lines 2 to 5 and the final decision, recomputed from every stage's evidence (line 1 from the
             generation's arms, doses, the shakedown's outcomes, the strength arms through their completion
             records and the registered recipe, the one doubling its record binds to the lines, the full head
             to head report bound to its queue): pass, fail, unclear or no-dose-read; the better dose; whether
             the head to head and the precon read are due. It withdraws lines.json, final.json and the precon
             pairing before it recomputes; `--check` compares lines.json and final.json with it.
  double-mark  the one doubling's record (`doubled.json`): written before any doubling game when the lines
             read unclear with this dose the better, bound to their digest; on a relaunch checked against them.
  h2h        line 5 on a head to head report (scripts/h2h_read.py --resume): the frozen recipe's read of the
             dose against the teacher (both by content, the seed base, 5,000 games a seating at five a pair,
             the schedule, the jar, the serving), its two arms complete and of its queue, every segment routed
             to both seats, and its figures recomputed from the games: t under -2 suspends a pass; a score at
             or under one half is said aloud. The matchup-clustered error is printed beside the report's own.
  precon     the precon pairing of the passing dose and the teacher, on the decision as it recomputes and
             each side's extension record (`extension-mark`, `extension-check`: the source by content).
  recall     the allocation's weighted recall on searched runs: the weight of the windows where the search's
             margin reached the acting bar that the head searched (`alloc.by` = head), over the weight of every
             such window, a floor window standing for 1 / floor windows (anvil.training.search_join.alloc_fields,
             the loop's tau derivation). An unserved window is a positive the head did not take, and is counted
             apart. It reads each row's own margin and allocation record and matches no option, so it does not
             depend on option identity on the Python side; the margin is the fork's, and on the pin `a56adb3c27`
             the fork values the natural pick by its identity (O-085).
  shakedown  a dose's shakedown arms beside the teacher's on the same games: capped games, crashes (a skipped
             game counted with them), the first-attempt veto rate and the first-ask pass rate, and each stop
             rule's verdict, decided on exact counts. Each game read has one census, opened with its seed and
             closed; a census-derived stop counts only on complete census evidence.
  verify     an arm is what its manifest names: the run manifests, every worker's command, every server segment,
             every search row (no answer stage, option identity with no scan mismatch), no leaked search and no
             unfinished invocation; `--out` writes the reconciliation, streamed.
  manifest   write a stage's manifest after checking it against the arm file's frozen hashes, or refuse a
             relaunch whose identity differs from it.
  decks      the pairs file's decks are installed as the pool built them (anvil.pool.verify_installed_decks),
             or with `--source-dir` as the copies there (the held-out precons).
  done-mark, done-check, done-digests  a stage's completion record, and a directory's DONE by digest, naming
             exactly its stage's files (stage_files).

Exit codes: 0 read (whatever the verdict), 1 a check failed, 4 the read has no verdict on its evidence.

    uv run python scripts/lookahead_reads.py paired --a S0,S1 --b P0,P1 --bases 20270501 --line lift --out lift.json
    uv run python scripts/lookahead_reads.py recall --runs S0,S1 --out recall.json
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paired_arms import clustered_se, run_games, seat_runs, validated_pairs  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anvil.evals.game_score import CAP, VOID, game_kind  # noqa: E402

# the plan's search flags, priority options only (docs/design/v2-lookahead-pilot.md, "The games")
SEARCH_FLAGS = ["-search", "-searchrate", "1", "-searchrolls", "2", "-searchact", "0.10", "-searchtemp", "0.025",
                "-searchalloc", "0.01855", "-searchfloor", "0.1"]
# the answer-search stage of the 12-05 read and its relatives: none may be on (AnvilRun's flags)
ANSWER_FLAGS = ("-searchsurf", "-searchsurfcap", "-searchactkinds", "-searchpay", "-searchpayleaf",
                "-searchpaybridge", "-searchdeep", "-searchvoidrescue")
# the fields the answer stage writes on a search row (the 12-05 rows carry them; a priority-only row does not)
ANSWER_ROW_KEYS = ("sub", "lifted", "ans")
PRIORITY = "chooseSpellAbilityToPlay"
ACT_BAR, FLOOR = 0.10, 0.1  # -searchact, -searchfloor
CRASH_FREE = ("won", "draw")  # as anvil.training.lookahead_join.CRASH_FREE: a game that ran to its end

# the lines (agreed 12-13): bounds are min-inclusive and max-strict, as written in the plan
LIFT_UNCONFIRMED, LIFT_CONFIRMED = 1.0, 2.0  # t: under 1 unconfirmed; 1 to under 2 the second tranche
PASS_PP, FAIL_PP = 1.0, 0.3  # a dose's paired difference: +1.0pp or more passes; under +0.3pp fails
H2H_GATE_PP = 0.3  # the head to head runs when the better dose reads +0.3pp or more
H2H_LOSS_T = -2.0  # a loss at t under -2 suspends a pass
STOP_CAPPED = 10  # the shakedown's stops: ten or more capped games,
STOP_VETO = Fraction(35, 1000)  # a first-attempt veto rate of 3.5% or more,
STOP_PASS_GAP = Fraction(2, 100)  # a first-ask pass rate more than 2 points from the teacher's
STRENGTH_BASES, DOUBLING_BASES = (20270511, 20270512), (20270514, 20270515)
H2H_BASE = 20270513
# the plan's two doses, in the order that breaks a tie, and the fit's temperature of each
PILOT_DOSES = {"T05": 0.05, "T025": 0.025}
INTERPRETATION = ("a dose stopped at its shakedown or dropped at the fit's selection is not read and cannot pass; "
                  "line 3 is read on the doses that were read (an interpretation of 'both doses' that awaits "
                  "the user's confirmation before any strength read)")


def finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _clean(obj):
    """NaN and infinities become null, so the JSON is standard and no reader compares against one."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    return obj


def write_json(path: str | Path | None, obj: dict) -> None:
    """Write `obj` as standard JSON, atomically (a reader never sees half a file)."""
    if not path:
        return
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(_clean(obj), indent=1, allow_nan=False) + "\n")
    os.replace(tmp, path)


def _manifest(d: Path) -> dict:
    return json.loads((d / "run.json").read_text())


# ---- the paired read ----

def summarize(rows: list[dict]) -> dict:
    """The paired mean with its by-game, matchup-clustered and seed-index-clustered errors (both seats of a seed
    index play the same seed). Fewer than two pairs, or no variance, is no read."""
    d = [r["d"] for r in rows]
    n = len(d)
    if n < 2:
        return {"n": n}
    mean = sum(d) / n
    se = math.sqrt(sum((x - mean) ** 2 for x in d) / (n - 1) / n)
    se_m = clustered_se(d, [r["matchup"] for r in rows])
    se_i = clustered_se(d, [(r["base"], r["i"]) for r in rows])
    return {
        "n": n, "delta_pp": 100 * mean, "se_pp": 100 * se, "t": mean / se if se else float("nan"),
        "se_matchup_pp": 100 * se_m, "t_matchup": mean / se_m if se_m else float("nan"),
        "se_index_pp": 100 * se_i,
        "matchups": len({r["matchup"] for r in rows}), "up": sum(x > 0 for x in d), "down": sum(x < 0 for x in d),
    }


def paired_table(a_dirs: list[Path], b_dirs: list[Path], bases: list[int] | None = None) -> dict:
    got = validated_pairs(a_dirs, b_dirs, bases)
    by_base = defaultdict(list)
    for r in got["rows"]:
        by_base[r["base"]].append(r)
    return {"by_base": {str(b): summarize(rs) for b, rs in sorted(by_base.items())}, "pooled": summarize(got["rows"]),
            "seed_bases": got["bases"], "a": [str(d) for d in a_dirs], "b": [str(d) for d in b_dirs],
            "jar_sha256": got["jar_sha256"], "kinds": {k: dict(v) for k, v in got["kinds"].items()},
            "skipped": got["skipped"]}


def fmt(s: dict) -> str:
    if not finite(s.get("t")):
        return f"{s.get('n', 0)} pairs: no read"
    return (f"{s['delta_pp']:+.2f}pp ± {s['se_pp']:.2f} by game (t {s['t']:+.2f}); ± {s['se_matchup_pp']:.2f} by "
            f"matchup (t {s['t_matchup']:+.2f}); ± {s['se_index_pp']:.2f} by seed index; {s['n']} pairs, "
            f"{s['matchups']} matchups, {s['up']} up / {s['down']} down")


def lift_line(t, pooled: bool = False) -> tuple[str, str]:
    """Line 1 on the lift's by-game t: the generation alone, or the generation and the second tranche pooled."""
    if not finite(t):
        return "no-read", "the lift has no finite t (too few pairs, or no variance): no verdict"
    if pooled:
        if t >= LIFT_CONFIRMED:
            return "confirmed", "the pooled lift is at t = 2 or over: the fit runs on both tranches' searched games"
        return "unconfirmed", ("the pooled lift is under t = 2: unconfirmed at this size; nothing is fitted and "
                               "there is no third tranche")
    if t < LIFT_UNCONFIRMED:
        return "unconfirmed", "the lift is under t = 1: unconfirmed at this size; nothing is fitted"
    if t < LIFT_CONFIRMED:
        return "near-miss", ("the lift is at t = 1 to under 2: generate the second tranche (seed base 20270502, "
                             "500 further matchups), pool the two and judge the pooled lift at t = 2")
    return "confirmed", "the lift is at t = 2 or over: the fit runs on the generation's searched games"


def dose_line(delta_pp) -> str:
    """Lines 2 to 4 for one dose's paired difference; no finite difference is no read."""
    if not finite(delta_pp):
        return "no-read"
    if delta_pp >= PASS_PP:
        return "pass"
    return "below-fail-line" if delta_pp < FAIL_PP else "unclear"


def strength_lines(doses: dict[str, float], not_read: dict[str, dict] | None = None,
                   tags: tuple[str, ...] | None = tuple(PILOT_DOSES)) -> dict:
    """The lines over the doses, in the order given: {tag: paired difference in points} for the doses read, and
    {tag: {"why": ..., "reason": ...}} for the doses not read (stopped at the shakedown, dropped at the fit's
    selection), which cannot pass. Pass when a dose reads +1.0pp or more; fail when every dose read is under
    +0.3pp (INTERPRETATION, when a dose was not read); unclear otherwise. A read dose with no finite difference
    stops the lines. The better-reading dose is the higher (the first given on a tie); the head to head runs when
    it reads +0.3pp or more, the precon read on a pass. Every dose of `tags` (the plan's two) is read or named
    as not read with its reason, and no other is given: a forgotten dose is refused, never a silent omission."""
    not_read = dict(not_read or {})
    if bad := [k for k, v in doses.items() if not finite(v)]:
        raise SystemExit(f"lines: doses {bad} have no finite paired difference; the lines are not read")
    if both := sorted(set(doses) & set(not_read)):
        raise SystemExit(f"lines: doses {both} are both read and not read")
    if tags is not None and sorted([*doses, *not_read]) != sorted(tags):
        raise SystemExit(f"lines: the doses given are {sorted([*doses, *not_read])}; each of {list(tags)} is read or "
                         "named as not read, with its reason")
    if empty := [k for k, v in not_read.items() if not str(v.get("reason") or "").strip() or v["reason"] == "no reason given"]:
        raise SystemExit(f"lines: doses {empty} are not read and give no reason")
    unread = {k: f"{v['why']} ({v['reason']})" for k, v in not_read.items()}
    if not doses:
        return {"verdict": "no-dose-read", "better": None, "h2h": False, "precon": False, "not_read": not_read,
                "say": "no dose reached a strength read: " + "; ".join(f"{k} {v}" for k, v in unread.items())}
    better = next(iter(doses))
    for k, v in doses.items():
        if v > doses[better]:
            better = k
    each = {k: dose_line(v) for k, v in doses.items()}
    if any(v == "pass" for v in each.values()):
        verdict = "pass"
    elif all(v == "below-fail-line" for v in each.values()):
        verdict = "fail"
    else:
        verdict = "unclear"
    say = {"pass": f"line 2: {better} passes; the precon read runs on it and the head to head beside it",
           "fail": ("line 3: every dose read is under +0.3pp; the recipe is put aside"
                    + (" (read on the doses that were read: see `interpretation`)" if not_read else "")),
           "unclear": (f"line 4: the user chooses between one doubling of {better}'s paired read to 20,000 pairs "
                       "(bases 20270514 and 20270515) and moving on with the question open")}[verdict]
    if unread:
        say += "; not read, which is not a measured loss: " + "; ".join(f"{k} {v}" for k, v in unread.items())
    return {"verdict": verdict, "each": each, "doses_pp": doses, "better": better, "better_pp": doses[better],
            "h2h": doses[better] >= H2H_GATE_PP, "precon": verdict == "pass", "not_read": not_read,
            **({"interpretation": INTERPRETATION} if not_read else {}), "say": say}


def doubled_line(delta_pp) -> str:
    """The doubled read, judged on lines 2 and 3; there is no second doubling."""
    return {"pass": "pass", "below-fail-line": "fail", "unclear": "unclear", "no-read": "no-read"}[dose_line(delta_pp)]


def final_decision(lines: dict, doubled: dict | None = None, doubled_dose: str | None = None,
                   h2h: dict | None = None) -> dict:
    """The decision the precon stage reads: the lines', or after line 4's one doubling its decision. A doubling
    is refused unless the lines read unclear, it is of their better dose, and it holds that dose's two strength
    bases and the two doubling bases. The head to head's line 5 rides along, checked to be of the better dose;
    a pass with a line-5 suspension stays a pass, marked suspended until it is talked over."""
    out = {"lines_verdict": lines["verdict"], "dose": lines.get("better"), "by": "lines",
           "verdict": lines["verdict"], "not_read": lines.get("not_read", {})}
    if doubled is not None:
        if lines["verdict"] != "unclear":
            raise SystemExit(f"final: the lines read {lines['verdict']}; a doubling follows only an unclear read")
        if doubled_dose != lines["better"]:
            raise SystemExit(f"final: the doubling is of {doubled_dose}, the lines' better dose is {lines['better']}")
        want = sorted(STRENGTH_BASES + DOUBLING_BASES)
        if sorted(int(b) for b in doubled.get("seed_bases") or []) != want:
            raise SystemExit(f"final: the doubled read is on seed bases {doubled.get('seed_bases')}, not {want}")
        v = doubled_line(doubled["pooled"].get("delta_pp") if finite(doubled["pooled"].get("t")) else None)
        if v == "no-read":
            raise SystemExit("final: the doubled read has no finite paired difference")
        out.update(verdict=v, by="doubling", doubled_pp=doubled["pooled"]["delta_pp"])
    if h2h is not None:
        if h2h.get("dose") != lines.get("better"):
            raise SystemExit(f"final: the head to head is of {h2h.get('dose')}, not the better dose {lines.get('better')}")
        out["h2h"] = {k: h2h.get(k) for k in ("a_score", "t", "suspends_pass", "at_or_under_half", "say",
                                              "report_sha256", "games_scored", "identity_sha256")}
    out["suspended"] = out["verdict"] == "pass" and bool((out.get("h2h") or {}).get("suspends_pass"))
    # a pass whose head to head is due (the lines' better dose read +0.3pp or more) waits for line 5's evidence
    out["awaiting_h2h"] = out["verdict"] == "pass" and bool(lines.get("h2h")) and h2h is None
    out["precon"] = out["verdict"] == "pass" and not out["awaiting_h2h"]
    out["say"] = {"pass": f"pass on {out['dose']} ({out['by']})", "fail": f"fail ({out['by']})",
                  "unclear": ("unclear after the one doubling: the question stays open" if out["by"] == "doubling"
                              else "unclear: the user chooses between one doubling and moving on"),
                  "no-dose-read": "no dose was read"}[out["verdict"]]
    if out["suspended"]:
        out["say"] += "; suspended by line 5 until it is talked over"
    if out["awaiting_h2h"]:
        out["say"] += "; awaiting the head to head (line 5) before the precon read"
    return out


def h2h_line(report: dict) -> dict:
    """Line 5 on a head to head report: it decides nothing by itself. A report with no finite figures is no read."""
    t, score, se = report.get("t_vs_half"), report.get("a_score"), report.get("se")
    if not (finite(t) and finite(score) and finite(se)) or not se:
        raise SystemExit("h2h: the report has no finite score, error and t; line 5 is not read")
    out = {"a_score": score, "se": se, "t": t, "suspends_pass": t < H2H_LOSS_T, "at_or_under_half": score <= 0.5}
    say = [f"A scores {score:.4f} ± {se:.4f} (t {t:+.2f} against a half)"]
    if out["suspends_pass"]:
        say.append("a loss at t under -2: a pass is suspended until it is talked over")
    if out["at_or_under_half"]:
        say.append("the score is at or under one half: said aloud")
    out["say"] = "; ".join(say)
    return out


def h2h_matchup_se(report: dict) -> float:
    """The head to head's error clustered by unordered matchup, on its own per-index means (both seatings of a
    seed index averaged, as scripts/h2h_read.py scores them)."""
    from h2h_read import game_score as h2h_score

    by_index: dict[int, list[float]] = defaultdict(list)
    match: dict[int, tuple[str, str]] = {}
    for seat, d in (report.get("arm_dirs") or {}).items():
        with open(Path(d) / "games.jsonl") as fh:
            for line in fh:
                if not line.strip():
                    continue
                g = json.loads(line)
                sc = h2h_score(g, int(seat))
                if sc is None:
                    continue
                by_index[int(g["i"])].append(sc)
                a, b = (Path(x).name for x in g["decks"])
                match[int(g["i"])] = (min(a, b), max(a, b))
    idx = sorted(by_index)
    return clustered_se([sum(by_index[i]) / len(by_index[i]) for i in idx], [match[i] for i in idx])


# ---- the allocation's weighted recall ----

def _outcomes(path: Path) -> dict[int, dict]:
    """A games.jsonl's whole records by seed (the first of a seed), streamed."""
    out: dict[int, dict] = {}
    if path.exists():
        with open(path, "rb") as fh:
            for line in fh:
                if line.strip() and line.endswith(b"\n"):
                    g = json.loads(line)
                    out.setdefault(int(g["seed"]), g)
    return out


def read_games(run_dirs: list[Path]):
    """(run, worker dir, the seeds read from it) for each worker directory under `workers/` (an invocation moved
    out of the run is not there): a game is read once, from the first worker in name order whose own
    games.jsonl finished it, and only when the run's merged record of it ran to its end (the merged record
    carries the GPU-yield voids the workers' do not)."""
    for rd in run_dirs:
        merged = _outcomes(rd / "games.jsonl")
        seen: set[int] = set()
        for wd in sorted((rd / "workers").glob("inv-*")):
            own = _outcomes(wd / "games.jsonl")
            keep = {s for s in own if s not in seen and (merged.get(s) or {}).get("status") in CRASH_FREE}
            seen |= set(own)
            yield rd, wd, keep


def _label_rows(wd: Path, keep: set[int], ev: bytes):
    labels = wd / "labels.jsonl"
    if not labels.exists():
        return
    with open(labels, "rb") as fh:
        for line in fh:
            if ev not in line:
                continue
            r = json.loads(line)
            if r.get("seed") in keep:
                yield r


def search_rows(run_dirs: list[Path]):
    """(run, row) for every `ev: search` row of a game `read_games` reads."""
    for rd, wd, keep in read_games(run_dirs):
        for r in _label_rows(wd, keep, b'"ev":"search"'):
            yield rd, r


def skip_rows(run_dirs: list[Path]) -> int:
    """The windows the allocation skipped (`ev: alloc` rows), on the same games as `search_rows`."""
    return sum(1 for _, wd, keep in read_games(run_dirs) for _ in _label_rows(wd, keep, b'"ev":"alloc"'))


def weighted_recall(rows, bar: float = ACT_BAR, floor: float = FLOOR) -> dict:
    """The allocation's weighted recall over searched rows (the rl.py tau derivation's figure): a row is a
    positive when the search's margin is at or over the acting bar; a floor row weighs 1 / floor, a head or
    unserved row 1; recall is the positive weight the head (`alloc.by` = head, and nothing else) searched over
    the positive weight. A row with no margin (the natural pick unvalued or unsearched) is a negative, as in
    `alloc_fields`. The error is clustered by game. With no positive there is no recall."""
    by, pos, acts, no_margin = Counter(), Counter(), Counter(), Counter()
    games: dict = defaultdict(lambda: [0.0, 0.0])  # (run, seed): [positive weight, positive weight the head took]
    for rd, r in rows:
        a = (r.get("alloc") or {}).get("by") or "unserved"
        by[a] += 1
        m = r.get("margin")
        if m is None:
            no_margin[r.get("by")] += 1
        if r.get("by") == "search":
            acts[a] += 1
        if m is None or float(m) < bar:
            continue
        pos[a] += 1
        w = 1.0 / floor if a == "floor" else 1.0
        g = games[(str(rd), r.get("seed"))]
        g[0] += w
        g[1] += w if a == "head" else 0.0
    x = sum(v[0] for v in games.values())
    y = sum(v[1] for v in games.values())
    out = {"rows": dict(by), "positives": dict(pos), "acts": dict(acts), "no_margin_by_verdict": dict(no_margin),
           "unserved_rows": by["unserved"], "unserved_positives": pos["unserved"],
           "bar": bar, "floor": floor, "games_with_a_positive": len(games), "weighted_recall": None}
    if x > 0:
        rec = y / x
        z = [v[1] - rec * v[0] for v in games.values()]
        g = len(z)
        out["weighted_recall"] = rec
        out["se_by_game"] = math.sqrt(g / (g - 1) * sum(v * v for v in z)) / x if g > 1 else None
    return out


def recall_report(run_dirs: list[Path], bar: float = ACT_BAR, floor: float = FLOOR) -> dict:
    out = weighted_recall(search_rows(run_dirs), bar, floor)
    skips = skip_rows(run_dirs)
    out["skip_rows"] = skips
    # alloc_smoke_read.py's estimate from the acts: the floor's act rate stands for every window the head did not
    # take (the skipped ones and the floor's own), so the head's acts are over the head's and that estimate
    head, fl, fl_acts = out["acts"].get("head", 0), out["rows"].get("floor", 0), out["acts"].get("floor", 0)
    if fl and head:
        out["acts_recall_estimate"] = head / (head + (skips + fl) * fl_acts / fl)
    rec = out["weighted_recall"]
    out["under_80"] = rec is not None and rec < 0.80
    out["stats"] = {"weighted_recall": rec} if rec is not None else {}
    out["identity"] = {"runs": [str(d) for d in run_dirs],
                       "seed_bases": sorted({int(_manifest(d)["seed_base"]) for d in run_dirs})}
    if rec is None:
        out["say"] = "no window reached the acting bar: the recall is not read"
    return out


# ---- the shakedown ----

def first_asks(run_dirs: list[Path]) -> dict:
    """The bridged seat's mainline priority asks of the games `read_games` reads, first attempts only (no
    re-ask): per (seed base, bridged seat, game index) the asks with a real choice (one option or more besides
    pass), their passes, the first attempts that cast or were vetoed (the veto rate's basis, arms_report.py's
    `first_veto_rate`), whether the game's census was cut at its byte cap, and its census evidence: the
    workers whose census opened it (`census_starts`, with the seed its seed base and index give: `seed_ok`) and
    closed it (`census_ends`)."""
    from anvil.bridge.harness.seeds import game_seed
    from anvil.store.census import census_lines

    per: dict = defaultdict(Counter)
    for rd, wd, keep in read_games(run_dirs):
        m = _manifest(rd)
        base = int(m["seed_base"])
        seat = m.get("bridge_seats")
        key = (base, None if seat is None else str(seat))
        cf = wd / "census.jsonl" if (wd / "census.jsonl").exists() else wd / "census.jsonl.zst"
        if not cf.exists():
            continue
        idx = {int(g["i"]) for s, g in _outcomes(wd / "games.jsonl").items() if s in keep}
        for line in census_lines(cf):
            if line.startswith('{"ev":'):
                ev = json.loads(line)
                g = ev.get("g")
                if g not in idx:
                    continue
                c = per[(*key, g)]
                if ev["ev"] == "census_cap":
                    c["census_capped"] += 1
                elif ev["ev"] == "start":
                    c["census_starts"] += 1
                    c["seed_ok"] += ev.get("seed") == game_seed(base, g)
                elif ev["ev"] == "end":
                    c["census_ends"] += 1
                continue
            if f'"m":"{PRIORITY}"' not in line or '"by":"bridge"' not in line:
                continue
            r = json.loads(line)
            if r.get("copy") or r.get("reask") or r.get("g") not in idx:
                continue
            c = per[(*key, r["g"])]
            c["asks"] += 1
            real = (r.get("options") or 0) >= 1
            if r.get("veto"):
                c["first_veto"] += 1
            elif r.get("pick") == "pass":
                c["pass_all"] += 1
                c["pass"] += real
            else:
                c["first_cast"] += 1
            c["real"] += real
    return per


def _ratio(per: dict, keys: list, num: str, den: tuple[str, ...]) -> tuple[Fraction | None, float | None]:
    """A ratio over the games `keys`, exact, with its by-game clustered error; None with no denominator."""
    xs = [sum(per[k][d] for d in den) for k in keys]
    ys = [per[k][num] for k in keys]
    x = sum(xs)
    if not x:
        return None, None
    r = Fraction(sum(ys), x)
    z = [yy - float(r) * xx for yy, xx in zip(ys, xs, strict=True)]
    g = len(z)
    return r, (math.sqrt(g / (g - 1) * sum(v * v for v in z)) / x if g > 1 else None)


def shakedown_population(dose: list[Path], teacher: list[Path]) -> dict:
    """The dose's and the teacher's shakedown runs on one set of games: the same (seed base, seat) runs, both
    seats, the same schedule, range and jar, each range complete (paired_arms.run_games), and each index the same
    ordered decks on both sides. Returns each side's game records by (seed base, seat, index) and its skips."""
    D, T = seat_runs(dose, "dose"), seat_runs(teacher, "teacher")
    if set(D) != set(T):
        raise SystemExit(f"shakedown: the dose's runs are on {sorted(D, key=str)}, the teacher's on {sorted(T, key=str)}")
    if sorted(str(k[1]) for k in D) != ["0", "1"]:
        raise SystemExit(f"shakedown: the runs bridge seats {sorted(str(k[1]) for k in D)}, not one each of 0 and 1")
    out: dict = {"dose": {}, "teacher": {}, "skipped": {"dose": 0, "teacher": 0}}
    if len({m.get("jar_sha256") for _, m in [*D.values(), *T.values()]}) != 1:
        raise SystemExit("shakedown: the runs are on more than one jar")
    for key in D:
        (dd, md), (td, mt) = D[key], T[key]
        for k in ("pairs_sha256", "games_per_pair", "games", "start_index", "jar_sha256", "reask", "format"):
            if md.get(k) != mt.get(k):
                raise SystemExit(f"shakedown: {dd.name} and {td.name} differ in {k}")
        gd, gt = run_games(dd, md, schedule=True), run_games(td, mt, schedule=True)
        for i in set(gd) & set(gt):
            if gd[i].get("decks") != gt[i].get("decks"):
                raise SystemExit(f"shakedown: game {i} of {dd.name} and {td.name} is not one game")
        out["dose"].update({(*key, i): g for i, g in gd.items()})
        out["teacher"].update({(*key, i): g for i, g in gt.items()})
        for side, d in (("dose", dd), ("teacher", td)):
            if (d / "skips.json").exists():
                out["skipped"][side] += len(json.loads((d / "skips.json").read_text())["indices"])
    return out


def shakedown_read(dose: list[Path], teacher: list[Path]) -> dict:
    """The shakedown's counts and stops on exact counts. The caps, crashes and veto rate are the dose's own; the
    first-ask pass rate is compared with the teacher's on the games that ran to their end on both sides (the
    teacher's crashes, skips and GPU-yield voids are counted beside). Each game of that population needs one
    census, opened with its seed and closed. The read fails closed (verdict no-read, no stats) when a game has
    no census asks, a census that is not one closed block, or one cut at its byte cap, or a rate has no
    denominator; a stop counted from the games' outcomes (capped games, crashes) still stops it, and a stop
    counted from the census (the veto rate, the pass gap) counts only on complete census evidence."""
    pop = shakedown_population(dose, teacher)
    asks = {"dose": first_asks(dose), "teacher": first_asks(teacher)}
    out: dict = {}
    for side in ("dose", "teacher"):
        kinds = Counter("yield_voided" if g.get("status") == "yield_clock" else game_kind(g) for g in pop[side].values())
        out[side] = {"games": sum(kinds.values()), "capped": kinds[CAP], "crashes": kinds[VOID],
                     "skipped": pop["skipped"][side], "yield_voided": kinds["yield_voided"]}
    both = sorted(k for k, g in pop["dose"].items() if g.get("status") in CRASH_FREE
                  and (pop["teacher"].get(k) or {}).get("status") in CRASH_FREE)
    own = sorted(k for k, g in pop["dose"].items() if g.get("status") in CRASH_FREE)
    why = []
    for side, keys in (("dose", own), ("teacher", both)):
        per = asks[side]
        if missing := [k for k in keys if not per[k]["asks"]]:
            why.append(f"{len(missing)} {side} games with no census asks")
        if cut := [k for k in keys if per[k]["census_capped"]]:
            why.append(f"{len(cut)} {side} games whose census stops at its byte cap")
        if open_ := [k for k in keys if (per[k]["census_starts"], per[k]["census_ends"], per[k]["seed_ok"]) != (1, 1, 1)]:
            why.append(f"{len(open_)} {side} games without one census opened with their seed and closed")
    veto, veto_se = _ratio(asks["dose"], own, "first_veto", ("first_veto", "first_cast"))
    pd, pd_se = _ratio(asks["dose"], both, "pass", ("real",))
    pt, pt_se = _ratio(asks["teacher"], both, "pass", ("real",))
    if veto is None or pd is None or pt is None:
        why.append("a rate has no denominator")
    for side in ("dose", "teacher"):
        per = asks[side]
        n_all = sum(per[k]["asks"] for k in both)
        out[side].update(first_asks_real=sum(per[k]["real"] for k in both), first_asks=n_all,
                         first_ask_pass_rate_all_asks=sum(per[k]["pass_all"] for k in both) / n_all if n_all else None)
    out["population"] = {"games_both_ran_to_end": len(both), "dose_games_ran_to_end": len(own)}
    out["dose"].update(first_veto_rate=None if veto is None else float(veto), first_veto_se=veto_se,
                       first_ask_pass_rate=None if pd is None else float(pd), first_ask_pass_se=pd_se)
    out["teacher"].update(first_ask_pass_rate=None if pt is None else float(pt), first_ask_pass_se=pt_se)
    d = out["dose"]
    crashes = d["crashes"] + d["skipped"]
    stops = {"capped": d["capped"] >= STOP_CAPPED, "crash": crashes >= 1}
    # the census's stops stand only on complete census evidence: a truncated or open census reads no stop of its own
    if veto is not None and not why:
        stops["first_veto"] = veto >= STOP_VETO
    if pd is not None and pt is not None and not why:
        stops["pass_gap"] = abs(pd - pt) > STOP_PASS_GAP  # exact: no rounding at the boundary
    out["stops"] = stops
    out["stopped"] = any(stops.values())
    out["reasons"] = [k for k, v in stops.items() if v]
    out["no_read"] = why
    out["verdict"] = "stopped" if out["stopped"] else "no-read" if why else "go"
    # the arm file's rules test these; each is exact (a rational's nearest float keeps a bound it equals)
    stats: dict = {"capped": d["capped"], "crashes": crashes}
    if why:
        # an incomplete census reads no rate: the outcome counts stand, the census's rates are not published
        for side, keys in (("dose", ("first_veto_rate", "first_veto_se", "first_ask_pass_rate", "first_ask_pass_se",
                                     "first_ask_pass_rate_all_asks")),
                           ("teacher", ("first_ask_pass_rate", "first_ask_pass_se", "first_ask_pass_rate_all_asks"))):
            out[side].update(dict.fromkeys(keys))
        if out["stopped"]:
            # a stop of the outcomes settled the dose; the census's rules are not applicable, and say why
            out["stats_unread"] = dict.fromkeys(("first_veto_pct", "pass_gap_pp"),
                                                "the census evidence is incomplete (" + "; ".join(why) + "); the dose "
                                                "stopped on " + ", ".join(out["reasons"]))
    else:
        if veto is not None:
            stats["first_veto_pct"] = float(100 * veto)
        if pd is not None and pt is not None:
            stats["pass_gap_pp"] = out["pass_gap_pp"] = float(100 * (pd - pt))
    # incomplete evidence with no stop met gives no clear verdict: the arm's rules find nothing to read
    out["stats"] = stats if out["verdict"] != "no-read" else {}
    return out


# ---- verify and manifest ----

_SHA_MEMO: dict[tuple, str] = {}


def sha256(path: Path) -> str:
    """A file's sha256, remembered within the process by its real path, size and modification time (the decision
    path hashes the teacher and each checkpoint many times)."""
    st = os.stat(path)
    key = (os.path.realpath(path), st.st_size, st.st_mtime_ns)
    if key in _SHA_MEMO:
        return _SHA_MEMO[key]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    _SHA_MEMO[key] = h.hexdigest()
    return _SHA_MEMO[key]


MODEL_LINE = re.compile(r"^\[server\] model (\S+) step=\S+ pass_delta=(\S+) device=\S+ sample=(\S+) .*sched_binding=(\S+)")
TABLE_LINE = re.compile(r"^\[server\] ability table (\S+) \(override\)")
LEAK_LINE = re.compile(r"^search_leaks\s+(\d+) of (\d+) searched windows")


def server_logs(log: Path) -> list[Path]:
    """An arm server's log and every segment shelved beside it by a resume."""
    return sorted(log.parent.glob(log.stem + ".seg*.log")) + ([log] if log.exists() else [])


def verify_servers(logs: list[Path], ckpt: str | None, abilities: str | None, search: bool,
                   fleet: int | None = None) -> tuple[list[str], dict]:
    """Every server of every segment: the checkpoint, greedy, no pass delta, the carry off, the ability table,
    on a searched arm the allocation head served, and (`fleet`) the fleet's every server in each segment."""
    bad, rec = [], {"segments": [p.name for p in logs], "model_lines": 0, "per_segment": {}}
    if not logs:
        return ["no server log"], rec
    for log in logs:
        models = tables = alloc = 0
        with open(log, errors="replace") as fh:
            for line in fh:
                if line.startswith("[server] model "):
                    models += 1
                    m = MODEL_LINE.match(line)
                    if not m:
                        bad.append(f"{log.name}: a model line the check cannot read: {line.strip()[:120]}")
                        continue
                    path, pass_delta, sample, binding = m.groups()
                    if ckpt and path != ckpt:
                        bad.append(f"{log.name}: a server served {path}, not {ckpt}")
                    if sample != "False":
                        bad.append(f"{log.name}: a server samples (sample={sample}); the plan serves greedy")
                    if float(pass_delta) != 0.0:
                        bad.append(f"{log.name}: a server has pass_delta={pass_delta}")
                    if binding != "n/a":
                        bad.append(f"{log.name}: a server's schedule carry is on (sched_binding={binding})")
                elif tm := TABLE_LINE.match(line):
                    tables += 1
                    t = tm.group(1)
                    if abilities and not (t == abilities or t.endswith("/" + abilities.lstrip("./"))):
                        bad.append(f"{log.name}: a server's ability table is {t}, not {abilities}")
                elif line.startswith("[server] alloc head:") and "anvil.alloc served" in line:
                    alloc += 1
        rec["model_lines"] += models
        rec["per_segment"][log.name] = models
        if not models:
            bad.append(f"{log.name}: no server served a model")
        elif fleet is not None and models != fleet:
            bad.append(f"{log.name}: {models} servers served, not the fleet's {fleet}")
        if abilities and tables != models:
            bad.append(f"{log.name}: {models} servers, {tables} with the ability table {abilities}")
        if search and alloc != models:
            bad.append(f"{log.name}: {models} servers, {alloc} serving the allocation head")
    return bad, rec


def _g(line: bytes) -> int | None:
    m = re.search(rb'"g":\s*(-?\d+)', line[:200])
    return int(m.group(1)) if m else None


def scan_invocation(wd: Path) -> dict:
    """One worker invocation's evidence, every file streamed: the games it finished (whole lines of its
    games.jsonl), its observation frames ({game: (offset, length)}) and the frame file's size, its census
    start, end and cap records by game, its search and allocation rows by game, its option identity and
    answer-stage counts, its leak tallies (`search_leaks N of M`, written at a worker's clean exit) and its
    searchLeak census rows."""
    c: Counter = Counter()
    out: dict = {"finished": {}, "obs": {}, "obs_size": 0, "start": set(), "end": set(), "cap": set(),
                 "rows": Counter(), "tallies": [], "counts": c}
    if (wd / "games.jsonl").exists():
        with open(wd / "games.jsonl", "rb") as fh:
            for line in fh:
                if line.strip() and line.endswith(b"\n"):
                    try:
                        g = json.loads(line)
                        out["finished"].setdefault(int(g["i"]), g)
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        c["unreadable_outcomes"] += 1
    if (wd / "obs.zst").exists():
        out["obs_size"] = (wd / "obs.zst").stat().st_size
    if (wd / "obs.idx.jsonl").exists():
        with open(wd / "obs.idx.jsonl", "rb") as fh:
            for line in fh:
                if line.strip() and line.endswith(b"\n"):
                    try:
                        r = json.loads(line)
                        out["obs"].setdefault(int(r["g"]), (int(r["off"]), int(r["clen"])))
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        c["unreadable_frames"] += 1
    if (wd / "out.log").exists():
        with open(wd / "out.log", errors="replace") as fh:
            for line in fh:
                if lm := LEAK_LINE.match(line):
                    out["tallies"].append((int(lm.group(1)), int(lm.group(2))))
    if (wd / "labels.jsonl").exists():
        with open(wd / "labels.jsonl", "rb") as fh:
            for line in fh:
                if b'"ev":"alloc"' in line:
                    c["alloc_rows"] += 1
                    r = json.loads(line)
                    out["rows"][r.get("i")] += 1
                    continue
                if b'"ev":"search"' not in line:
                    continue
                row = json.loads(line)
                out["rows"][row.get("i")] += 1
                c["search_rows"] += 1
                c["answer_rows"] += any(k in row for k in ANSWER_ROW_KEYS)
                if "scan_mis" not in row:
                    c["scan_mis_missing"] += 1
                elif row["scan_mis"] != 0:
                    # a window whose natural ask lists its options otherwise than the scan: where the natural choice
                    # was played (the search did not act) the game is unaffected and the join sets the row aside
                    # (identity_scan_mismatch), so it is counted and printed; where the search acted it is a problem
                    if row.get("applied") == "natural":
                        c["scan_mis_natural"] += 1
                    else:
                        c["scan_mis_nonzero"] += 1
                c["options_without_identity"] += sum(
                    1 for o in row.get("opts") or [] if o.get("label") != "pass" and not ("e" in o and "oi" in o))
    if (wd / "census.jsonl").exists():
        with open(wd / "census.jsonl", "rb") as fh:
            for line in fh:
                if line.startswith(b'{"ev":"start"'):
                    out["start"].add(_g(line))
                elif line.startswith(b'{"ev":"end"'):
                    out["end"].add(_g(line))
                elif line.startswith(b'{"ev":"census_cap"'):
                    out["cap"].add(_g(line))
                    c["census_caps"] += 1
                elif b'"m":"searchLeak"' in line:
                    c["leak_census_rows"] += 1
    return out


SCAN_MIS_NATURAL_MAX = 0.001  # the share of search rows that may mismatch their scan where the natural choice was played
ROW_PROBLEMS = (("answer_rows", "search rows carry the answer stage's fields"),
                ("scan_mis_missing", "search rows without option identity (no scan_mis)"),
                ("scan_mis_nonzero", "search rows whose option scan mismatched (scan_mis > 0) where the search acted"),
                ("options_without_identity", "searched options without a host and an index"),
                ("search_leaks", "searched windows leaked (search_leaks; read it before the numbers)"),
                ("leak_census_rows", "searchLeak rows in the census (read them before the numbers)"),
                ("unreadable_outcomes", "outcome lines in workers' games.jsonl that do not parse"),
                ("unreadable_frames", "observation index lines that do not parse"))
RECON_KEYS = ("games_expected", "games_skipped", "games_finished", "games_crash_free", "obs_frames",
              "census_closed", "census_capped", "games_with_rows", "search_rows", "alloc_rows", "leak_tallies",
              "search_leaks", "leak_windows", "leak_census_rows", "census_caps", "invocations", "quarantined")


def reconcile_run(rd: Path, search: bool, m: dict) -> tuple[list[str], dict]:
    """A run's file-level reconciliation: every index of its range is skipped or finished by exactly one
    invocation under `workers/`, whose outcome is the merged record's; each game that ran to its end has a
    complete observation frame, a census opened and closed (or cut at its byte cap) and, on a searched arm,
    its search or allocation rows; every invocation with search rows left its leak tally, over exactly its
    search rows; the run has no GPU-yield void. Missing evidence is a problem, never a pass."""
    from anvil.training.selfplay import unfinished_invocations, yield_voids

    bad: list[str] = []
    r: Counter = Counter({k: 0 for k in RECON_KEYS})
    if voids := yield_voids(rd):
        bad.append(f"{rd.name}: GPU-yield voids at {voids[:5]}: reconcile by hand (the generation runs without "
                   "the yield, so a void means the run is not the manifest's)")
    if (rd / "quarantine.jsonl").exists():
        with open(rd / "quarantine.jsonl") as fh:
            r["quarantined"] = sum(1 for line in fh if line.strip())
    if left := unfinished_invocations(rd):
        bad.append(f"{rd.name}: {len(left)} invocations started a game they did not finish ({sorted(left)[:3]})")
    start, n = int(m.get("start_index", 0)), int(m.get("games") or 0)
    skips = set(json.loads((rd / "skips.json").read_text())["indices"]) if (rd / "skips.json").exists() else set()
    want = set(range(start, start + n)) - skips
    r["games_expected"], r["games_skipped"] = n, len(skips)
    merged = _outcomes(rd / "games.jsonl")
    merged_by_i = {int(g["i"]): g for g in merged.values()}
    if set(merged_by_i) != want or len(merged) != len(merged_by_i):
        bad.append(f"{rd.name}: the merged games.jsonl holds {len(merged_by_i)} games, not the {len(want)} of its "
                   "range (a merge is missing or stale)")
    finisher: dict[int, list] = defaultdict(list)
    scans = {}
    for wd in sorted((rd / "workers").glob("inv-*")):
        r["invocations"] += 1
        sc = scans[wd.name] = scan_invocation(wd)
        for i in sc["finished"]:
            finisher[i].append(wd.name)
        for k, v in sc["counts"].items():
            r[k] += v
        rows = sc["counts"]["search_rows"]
        if search and (rows or sc["finished"]):
            if not sc["tallies"]:
                bad.append(f"{rd.name}/{wd.name}: no leak tally (search_leaks) in out.log: the leak monitor's "
                           "coverage is unknown")
            else:
                r["leak_tallies"] += 1
                leaks, windows = map(sum, zip(*sc["tallies"], strict=True))
                r["search_leaks"] += leaks
                r["leak_windows"] += windows
                # a game that crashes between the leak check and its row's write leaves one window without a row
                crashed = sum(1 for g in sc["finished"].values() if g.get("status") not in CRASH_FREE)
                if not rows <= windows <= rows + crashed:
                    bad.append(f"{rd.name}/{wd.name}: the leak tally covers {windows} searched windows, the labels hold {rows} search rows ({crashed} crashed game(s))")
    if extra := sorted(set(finisher) - want):
        bad.append(f"{rd.name}: workers finished games outside the range or skipped: {extra[:5]}")
    for i in sorted(want):
        who = finisher.get(i, [])
        if len(who) != 1:
            bad.append(f"{rd.name}: game {i} is finished by {len(who)} invocations {who[:3]}, not one")
            continue
        r["games_finished"] += 1
        sc = scans[who[0]]
        g, mg = sc["finished"][i], merged_by_i.get(i) or {}
        if any(g.get(k) != mg.get(k) for k in ("seed", "status", "winner")):
            bad.append(f"{rd.name}: game {i}'s merged outcome is not {who[0]}'s")
        if i not in sc["start"]:
            bad.append(f"{rd.name}/{who[0]}: game {i} has no census start")
        if g.get("status") not in CRASH_FREE:
            continue
        r["games_crash_free"] += 1
        frame = sc["obs"].get(i)
        if frame is None or frame[0] < 0 or frame[1] <= 0 or frame[0] + frame[1] > sc["obs_size"]:
            bad.append(f"{rd.name}/{who[0]}: game {i} has no complete observation frame")
        else:
            r["obs_frames"] += 1
        if i in sc["end"]:
            r["census_closed"] += 1
        elif i in sc["cap"]:
            r["census_capped"] += 1
        else:
            bad.append(f"{rd.name}/{who[0]}: game {i}'s census is not closed")
        if search:
            if sc["rows"][i]:
                r["games_with_rows"] += 1
            else:
                bad.append(f"{rd.name}/{who[0]}: game {i} has no search or allocation rows")
    if bad and len(bad) > 40:
        bad = bad[:40] + [f"{rd.name}: and {len(bad) - 40} more"]
    return bad, dict(r)


def run_manifest_problems(rd: Path, m: dict, search: bool, want: dict) -> list[str]:
    """How a run's manifest (`run.json`) departs from its stage's manifest (`want`): the search flags (none on a
    plain arm), the jar and the schedule by content, the seed base, the counts, the labels, the census, the
    observation frames, the re-ask, a clean fork and the GPU yield."""
    fa = m.get("forge_args") or []
    checks = {
        "forge_args": (fa, list(want["search_flags"]) if search else []),
        "jar_sha256": (m.get("jar_sha256"), want["jar_sha256"]),
        "pairs_sha256": (m.get("pairs_sha256"), want["pairs_sha256"]),
        "seed_base": (m.get("seed_base"), want["seed_base"]),
        "games": (m.get("games"), want["games_per_seat"]),
        "games_per_pair": (m.get("games_per_pair"), want["games_per_pair"]),
        "start_index": (m.get("start_index", 0), 0),
        "labels": (bool(m.get("labels")), search),
        "census": (bool(m.get("census")), True), "obs": (bool(m.get("obs")), True),
        "reask": (bool(m.get("reask")), True), "fork_dirty": (bool(m.get("fork_dirty")), False),
    }
    if "yield_gpu" in want:
        checks["yield_gpu"] = (bool(m.get("yield_gpu")), bool(want["yield_gpu"]))
    bad = [f"{rd.name}: {k} {got}, not {exp}" for k, (got, exp) in checks.items() if got != exp]
    if on := [f for f in fa if f in ANSWER_FLAGS]:
        bad.append(f"{rd.name}: answer-search flags {on}")
    return bad


def verify_arm(run_dirs: list[Path], search: bool, want: dict, logs: list[Path] | None) -> tuple[list[str], dict]:
    """Every way the arm differs from its manifest (`want`: jar, jar_sha256, pairs_sha256, seed_base,
    games_per_seat, games_per_pair, ckpt, abilities, search_flags, jvm_opts, yield_gpu, workers, servers), as
    messages, and its reconciliation (reconcile_run per run; the server segments). Empty messages when it is
    the manifest's arm with all its evidence on file."""
    bad: list[str] = []
    rec: dict = {"runs": {}}
    if len(run_dirs) != 2:
        bad.append(f"{len(run_dirs)} run directories, not one per seat")
    seats = []
    jar = want.get("jar")
    for rd in run_dirs:
        m = _manifest(rd)
        seats.append(m.get("bridge_seats"))
        bad += run_manifest_problems(rd, m, search, want)
        for wd in sorted((rd / "workers").glob("inv-*")):
            cmd = (wd / "cmd.txt").read_text().split() if (wd / "cmd.txt").exists() else []
            if not cmd:
                bad.append(f"{rd.name}/{wd.name}: no cmd.txt")
                continue
            for opt in want.get("jvm_opts") or []:
                if opt not in cmd:
                    bad.append(f"{rd.name}/{wd.name}: the worker ran without {opt}")
            if jar and str(Path(jar).resolve()) not in {str(Path(x).resolve()) for x in cmd if x.endswith(".jar")}:
                bad.append(f"{rd.name}/{wd.name}: the worker ran another jar")
        b, r = reconcile_run(rd, search, m)
        bad += b
        rec["runs"][rd.name] = r
        if search and r["search_rows"] == 0:
            bad.append(f"{rd.name}: no search rows")
        if not search and r["search_rows"]:
            bad.append(f"{rd.name}: the plain arm has {r['search_rows']} search rows")
        bad += [f"{rd.name}: {r[k]} {what}" for k, what in ROW_PROBLEMS if r.get(k)]
        if r.get("scan_mis_natural", 0) > SCAN_MIS_NATURAL_MAX * max(r.get("search_rows", 0), 1):
            bad.append(f"{rd.name}: {r['scan_mis_natural']} search rows whose option scan mismatched where the natural "
                       f"choice was played, over {SCAN_MIS_NATURAL_MAX:.1%} of {r.get('search_rows', 0)} search rows")
        if r["invocations"] == 0:
            bad.append(f"{rd.name}: no worker invocations on file")
    if sorted(str(s) for s in seats) != ["0", "1"]:
        bad.append(f"the runs bridge seats {seats}, not one each of 0 and 1")
    if logs is not None:
        from anvil.bridge.fleet import servers_for

        fleet = servers_for(int(want["workers"]), int(want.get("servers") or 0)) if want.get("workers") else None
        b, srv = verify_servers(logs, want.get("ckpt"), want.get("abilities"), search, fleet)
        bad += b
        rec["servers"] = srv
    rec["ok"] = not bad
    rec["problems"] = bad
    return bad, rec


IDENTITY_KEYS = ("tranche", "role", "pairs_file", "pairs_sha256", "seed_base", "games_per_seat", "games_per_pair",
                 "jar", "jar_sha256", "ckpt", "ckpt_sha256", "abilities", "abilities_sha256", "search_flags",
                 "server_args", "jvm_opts", "workers", "servers", "yield_gpu", "fork_commit")


def table_hashes(stem: str) -> dict[str, str]:
    p = Path(stem)
    return {f.name: sha256(f) for f in sorted(p.parent.glob(p.name + "*")) if f.is_file()}


def build_manifest(a) -> dict:
    ab = table_hashes(a.abilities)
    if not ab:
        raise SystemExit(f"manifest: no ability table files at {a.abilities}*")
    return {
        "doc": "docs/design/v2-lookahead-pilot.md; written by scripts/lookahead_reads.py manifest",
        "tranche": a.tranche, "role": a.role, "pairs_file": a.pairs, "pairs_sha256": sha256(Path(a.pairs)),
        "seed_base": a.seed_base, "games_per_seat": a.games, "games_per_pair": a.games_per_pair, "jar": a.jar,
        "jar_sha256": sha256(Path(a.jar)), "ckpt": a.ckpt, "ckpt_sha256": sha256(Path(a.ckpt)),
        "abilities": a.abilities, "abilities_sha256": ab, "search_flags": a.search_flags.split(),
        "server_args": a.server_args, "jvm_opts": a.jvm_opts.split(), "workers": a.workers, "servers": a.servers,
        "yield_gpu": a.yield_gpu == "on", "fork_commit": a.fork_commit, "anvil_commit": a.anvil_commit,
        "seeds": {"seed_base": a.seed_base, "pairs": a.pairs},
        "written": datetime.datetime.now().isoformat(timespec="seconds"),
    }


# the stages the arm file's `seeds` block freezes, by the name a driver gives them
PRODUCTION = {"gen": "generation", "t2": "tranche2", "shakedown": "shakedown", "strength": "strength",
              "doubling": "doubling", "precon": "precon"}
GENERATION = ("gen", "t2")


def _rel(path: str) -> str:
    p = Path(path)
    return os.path.relpath(p.resolve(), Path.cwd().resolve()) if p.is_absolute() else os.path.normpath(path)


def expected_recipe(seeds: dict, stage: str, role: str) -> dict:
    """The complete recipe the arm file's seed manifest names for a production stage and arm role: its own
    pairs file and hash, seed bases, counts, ability table, search flags, serving, JVM options (the census
    cap on the generation and the shakedown), the GPU yield off, the jar and its commit, and for the teacher's
    role the teacher's content. A dose's checkpoint is the fit's selection, bound by its own manifest."""
    st = seeds[PRODUCTION[stage]]
    if st["pairs"] == "schedule":
        pairs, pairs_sha = seeds["schedule"]["pairs"], seeds["schedule"]["sha256"]
    else:
        pairs, pairs_sha = st["pairs"], st["sha256"]
    abil = seeds["precon_abilities"] if stage == "precon" else seeds["abilities"]
    jvm = ["-Danvil.crash.trace=true"]
    if stage in (*GENERATION, "shakedown"):
        jvm.append(f"-Danvil.census.rawcap={seeds['census_rawcap']}")
    want = {"pairs_file": _rel(pairs), "pairs_sha256": pairs_sha,
            "seed_bases": st.get("seed_bases") or [st["seed_base"]], "games_per_pair": st["games_per_pair"],
            "games_per_seat": st["games_per_seat"], "abilities": _rel(abil["path"]),
            "abilities_sha256": abil["sha256"],
            "search_flags": seeds["search_flags"].split() if stage in GENERATION else [],
            "server_args": f"--abilities {abil['path']} --no-carry", "jvm_opts": jvm, "yield_gpu": False,
            "jar_sha256": seeds["jar"]["sha256"], "fork_commit": seeds["jar"]["fork_commit"]}
    for k in ("workers", "servers"):
        if k in st:
            want[k] = st[k]
    if role == "teacher":
        want["ckpt_sha256"] = seeds["teacher"]["sha256"]
    return want


def recipe_problems(man: dict, arm_file: Path, seeds: dict | None = None) -> list[str]:
    """How a production stage's manifest departs from the recipe its stage and role resolve to
    (expected_recipe): every field compared exactly, the teacher by content whatever its path."""
    import yaml

    seeds = seeds if seeds is not None else yaml.safe_load(arm_file.read_text())["seeds"]
    assert seeds is not None
    if man["tranche"] not in PRODUCTION:
        return [f"stage {man['tranche']} is not one the arm file freezes"]
    if man["role"] not in ("teacher", "dose"):
        return [f"role {man['role']} is neither the teacher's nor a dose's"]
    if man["tranche"] in GENERATION and man["role"] != "teacher":
        return ["the generation plays the teacher alone"]
    want = expected_recipe(seeds, man["tranche"], man["role"])
    got = {**man, "pairs_file": _rel(man["pairs_file"]), "abilities": _rel(man["abilities"])}
    bad = []
    for k, v in want.items():
        if k == "seed_bases":
            if man["seed_base"] not in v:
                bad.append(f"seed base {man['seed_base']} is not the stage's {v}")
        elif k == "fork_commit":
            have, frozen = str(man.get("fork_commit") or ""), str(v)
            if not have or not (have.startswith(frozen) or frozen.startswith(have)):
                bad.append(f"the jar's commit {have or '(none)'} is not the frozen {frozen}")
        elif got.get(k) != v:
            bad.append(f"{k} is {got.get(k)!r}, the stage's recipe is {v!r}")
    return bad


def frozen_problems(man: dict, arm_file: Path) -> list[str]:
    """A smoke's looser check against the arm file's frozen hashes: the jar, a frozen ability table, a
    frozen pairs file, and the teacher by content when the checkpoint is the teacher's path. Only a smoke
    (TRANCHE=smoke) is checked this way; every production stage takes recipe_problems."""
    import yaml

    seeds = yaml.safe_load(arm_file.read_text())["seeds"]
    bad = []
    if man["jar_sha256"] != seeds["jar"]["sha256"]:
        bad.append(f"the jar's hash {man['jar_sha256'][:12]} is not the frozen {seeds['jar']['sha256'][:12]}")
    tables = {_rel(v["path"]): v["sha256"] for v in seeds.values()
              if isinstance(v, dict) and isinstance(v.get("sha256"), dict) and "path" in v}
    ab = _rel(man["abilities"])
    if ab not in tables:
        bad.append(f"the ability table {man['abilities']} is not one the arm file freezes")
    elif man["abilities_sha256"] != tables[ab]:
        bad.append(f"the ability table {man['abilities']}'s files are not the frozen ones")
    if _rel(man["ckpt"]) == _rel(seeds["teacher"]["path"]) and man["ckpt_sha256"] != seeds["teacher"]["sha256"]:
        bad.append("the teacher's hash is not the frozen one")
    pairs = {_rel(v["pairs"]): v["sha256"] for v in seeds.values()
             if isinstance(v, dict) and "pairs" in v and isinstance(v.get("sha256"), str)}
    pairs.setdefault(_rel(seeds["schedule"]["pairs"]), seeds["schedule"]["sha256"])
    rel = _rel(man["pairs_file"])
    if rel not in pairs:
        bad.append(f"the pairs file {man['pairs_file']} is not one the arm file freezes")
    elif man["pairs_sha256"] != pairs[rel]:
        bad.append(f"the pairs file {rel} is not the frozen one")
    return bad


# ---- completion records ----

RUNS = Path("data/runs")


def done_binding(key: Path, manifest: Path, ckpt: Path, name: str, role: str, runs: list[str],
                 verify: Path) -> dict:
    """What a stage's completion record binds: the manifest's digest, the checkpoint's, the arm's role and
    read name, the queue the read's identity launched, both run ids, and the verify report's digest. Refuses
    (SystemExit) when the evidence does not agree: a run of another queue or read, a report of other runs or
    another role, or a report with problems."""
    ident = RUNS / f"{name}-read.identity.json"
    if not ident.exists():
        raise SystemExit(f"done: no identity record {ident}: the read was not resumable")
    queue = json.loads(ident.read_text()).get("queue")
    if len(runs) != 2:
        raise SystemExit(f"done: {len(runs)} runs, not one a seat")
    for k, run in enumerate(runs):
        m = _manifest(Path(run))
        if (m.get("queue") or {}).get("group") != queue:
            raise SystemExit(f"done: {run} is not of the read's queue {queue}")
        if not str(m.get("purpose", "")).startswith(f"{name}arm-s"):
            raise SystemExit(f"done: {run} is not an arm of the read {name}")
    rep = json.loads(verify.read_text())
    if rep.get("ok") is not True or rep.get("problems"):
        raise SystemExit(f"done: {verify} does not pass")
    if sorted(rep.get("runs") or {}) != sorted(Path(r).name for r in runs):
        raise SystemExit(f"done: {verify} is of other runs")
    if rep.get("arm") != role:
        raise SystemExit(f"done: {verify} checks the {rep.get('arm')} arm, not the {role}")
    return {"key": key.name, "manifest": str(manifest), "manifest_sha256": sha256(manifest),
            "ckpt_sha256": sha256(ckpt), "name": name, "role": role, "queue": queue, "runs": list(runs),
            "verify": str(verify), "verify_sha256": sha256(verify)}


def done_mark(key: Path, manifest: Path, ckpt: Path, name: str, role: str, runs: list[str], verify: Path) -> None:
    """Publish a stage's completion: its binding (`<key>.done.json`), then its marker (`<key>.done`, the runs),
    each atomically. A failure raises before the marker exists."""
    rec = done_binding(key, manifest, ckpt, name, role, runs, verify)
    write_json(key.with_name(key.name + ".done.json"), rec)
    tmp = key.with_name(key.name + ".done.tmp")
    tmp.write_text(",".join(runs) + "\n")
    os.replace(tmp, key.with_name(key.name + ".done"))


def done_check(key: Path, manifest: Path, ckpt: Path, name: str, role: str) -> bool:
    """Whether a stage is done under this manifest, checkpoint, read and role: False when it has no marker;
    True when its binding still holds (the same digests, the same queue and runs, the verify report
    unchanged); SystemExit when a marker stands that does not bind to them."""
    marker, bound = key.with_name(key.name + ".done"), key.with_name(key.name + ".done.json")
    if not marker.exists():
        return False
    if not bound.exists():
        raise SystemExit(f"done: {marker} has no binding {bound.name}: move it aside")
    rec = json.loads(bound.read_text())
    runs = [r for r in marker.read_text().strip().split(",") if r]
    if runs != rec.get("runs"):
        raise SystemExit(f"done: {marker} names other runs than its binding")
    verify = Path(rec["verify"])
    if not verify.exists() or sha256(verify) != rec.get("verify_sha256"):
        raise SystemExit(f"done: {key.name}'s verify report changed or is gone")
    now = done_binding(key, manifest, ckpt, name, role, runs, verify)
    # the manifest and the report are named by path as their driver gave them: alike by real path, bound by digest
    same = {k: (os.path.realpath(now[k]) == os.path.realpath(str(rec.get(k) or "")) if k in ("manifest", "verify")
                else now[k] == rec.get(k)) for k in now}
    if diff := [k for k in now if not same[k]]:
        raise SystemExit(f"done: {key.name} was done under another {', '.join(diff)}: move its marker aside or "
                         "use a new directory")
    return True


# ---- the evidence of the pilot's decisions, each stage bound to the one before it ----

ARM_FILE = Path(__file__).resolve().parents[1] / "docs/data/arms/v2-lookahead-pilot.yaml"
PILOT = Path("data/runs/lookahead-pilot")
GEN_NAME, T2_NAME = "lagen", "lat2"  # scripts/v2_lookahead_gen.sh's reads: <name>s searched, <name>p plain
SHAKE_BASE = 20270510
# the production fit (scripts/lookahead_fit_grid.py's contract, "grid"): a finished exploratory grid is not it
FIT_CONTRACT_VERSION = "lookahead-fit-grid-v2"
FIT_GRID = {"doses": [0.05, 0.025], "lrs": [3e-6, 1e-5, 3e-5], "fit_type": "dose", "steps": 4000,
            "save_every": 500, "warmup": 150, "batch": 256}
FIT_CHECKPOINTS = sorted({0, *range(FIT_GRID["save_every"], FIT_GRID["steps"] + 1, FIT_GRID["save_every"]),
                          FIT_GRID["steps"]})


def pilot_seeds(arm_file: Path = ARM_FILE) -> dict:
    import yaml

    return yaml.safe_load(arm_file.read_text())["seeds"]


def canonical_digest(obj) -> str:
    """The sha256 of an object's canonical JSON (anvil.training.lookahead_inputs.digest: the fit's contract)."""
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


def _real(p) -> str:
    return os.path.realpath(str(p))


def _load(path: Path, what: str) -> dict:
    if not Path(path).is_file():
        raise SystemExit(f"{what}: {path} is not there")
    try:
        return json.loads(Path(path).read_text())
    except json.JSONDecodeError as e:
        raise SystemExit(f"{what}: {path} does not parse ({e})") from None


def _same_runs(x, y) -> bool:
    return sorted(_real(r) for r in x) == sorted(_real(r) for r in y)


GEN_FILES = ("manifest.json", "search.done.json", "plain.done.json", "lift.json", "recall.json")
T2_FILES = (*GEN_FILES, "lift-pooled.json")
GEN_BASE, T2_BASE = 20270501, 20270502


def stage_files(d: Path) -> set[str]:
    """The files a stage's DONE must name, by the stage its directory holds: the generation's (and a smoke's)
    manifest, both completion records, the lift and the recall, with the pooled lift on the second tranche;
    the shakedown's doses and the report of each dose it played."""
    d = Path(d)
    if (d / "doses.json").is_file():
        doses = _load(d / "doses.json", "done")
        return {"doses.json"} | {f"{t}.json" for t in doses.get("order") or []
                                 if "dropped" not in (doses.get("doses") or {}).get(t, {"dropped": 1})}
    if (d / "manifest.json").is_file():
        tranche = _load(d / "manifest.json", "done").get("tranche")
        if tranche == "t2":
            return set(T2_FILES)
        if tranche in ("gen", "smoke"):
            return set(GEN_FILES)
    raise SystemExit(f"done: {d} holds no stage whose completion names its files")


def done_digests(d: Path, done: str = "DONE", files: "set[str] | None" = None) -> dict[str, str]:
    """A driver's completion file (`<d>/DONE`: one `<file> <sha256>` a line, written last and atomically), each
    file still the one it names, and the files exactly its stage's (`files`, or stage_files). Refused when it
    is gone, empty or malformed, names other files than its stage's, or when a file changed since."""
    path = Path(d) / done
    if not path.is_file():
        raise SystemExit(f"done: {path} is not there: the stage is not done")
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2 or not re.fullmatch(r"[0-9a-f]{64}", parts[1]) or parts[0] in out:
            raise SystemExit(f"done: {path} has a line that is not one file and its sha256: {line!r}")
        out[parts[0]] = parts[1]
    if not out:
        raise SystemExit(f"done: {path} names no file")
    want = stage_files(Path(d)) if files is None else set(files)
    if set(out) != want:
        raise SystemExit(f"done: {path} names {sorted(out)}, its stage's files are {sorted(want)}")
    for name, h in out.items():
        f = Path(d) / name
        if not f.is_file() or sha256(f) != h:
            raise SystemExit(f"done: {f} is gone or changed since {path} was written")
    return out


def arm_runs(key: Path, ckpt: Path, name: str, role: str, stage: str, m_role: str, base: int,
             manifest: Path | None = None) -> list[str]:
    """A read's two run directories through its completion record (`done_check` on `<key>.done.json`): the
    record still binds to the manifest (`<key>.manifest.json` unless named), the checkpoint, the read's name
    and the arm's role (searched or plain); the manifest is of the stage, the manifest's role (teacher or
    dose) and the seed base, and is the recipe the arm file registers for them; and each run's manifest as it
    is now is the stage manifest's, one run a bridged seat."""
    manifest = manifest or key.with_name(key.name + ".manifest.json")
    if not done_check(key, manifest, ckpt, name, role):
        raise SystemExit(f"bound: {key.name} ({name}) is not done")
    m = _load(manifest, "bound")
    if (m.get("tranche"), m.get("role"), m.get("seed_base")) != (stage, m_role, base):
        raise SystemExit(f"bound: {manifest} is the {m.get('role')} arm of {m.get('tranche')} at "
                         f"{m.get('seed_base')}, not the {m_role} arm of {stage} at {base}")
    if bad := recipe_problems(m, ARM_FILE, pilot_seeds()):
        raise SystemExit(f"bound: {manifest} is not the registered recipe of {stage}: " + "; ".join(bad))
    rec = _load(key.with_name(key.name + ".done.json"), "bound")
    runs = list(rec["runs"])
    seats, bad = [], []
    for r in runs:
        rm = _manifest(Path(r))
        seats.append(str(rm.get("bridge_seats")))
        bad += run_manifest_problems(Path(r), rm, role == "searched", m)
    if sorted(seats) != ["0", "1"]:
        bad.append(f"its runs bridge seats {seats}, not one each of 0 and 1")
    if bad:
        raise SystemExit(f"bound: {key.name}'s runs are not its manifest's as they are now: " + "; ".join(bad))
    return runs


def tranche_arms(d: Path, name: str, stage: str, base: int, teacher: Path) -> tuple[list[str], list[str]]:
    """A tranche's searched and plain arms of the teacher, each through its completion record under the
    tranche's one manifest (scripts/v2_lookahead_gen.sh: `<d>/search`, `<d>/plain`, the reads <name>s and
    <name>p)."""
    man = d / "manifest.json"
    return (arm_runs(d / "search", teacher, f"{name}s", "searched", stage, "teacher", base, man),
            arm_runs(d / "plain", teacher, f"{name}p", "plain", stage, "teacher", base, man))


def _lift_read(path: Path, a: list[str], b: list[str], bases: list[int], pooled: bool) -> dict:
    """A stored lift (`lift.json`, `lift-pooled.json`) against its arms: the same runs on each side, and the
    line as it recomputes from the paired population."""
    stored = _load(path, "lift")
    if not (_same_runs(stored.get("a") or [], a) and _same_runs(stored.get("b") or [], b)):
        raise SystemExit(f"lift: {path} is not of the tranche's searched and plain arms")
    t = paired_table([Path(r) for r in a], [Path(r) for r in b], bases)
    line = lift_line(t["pooled"].get("t"), pooled)[0]
    if stored.get("line") != line:
        raise SystemExit(f"lift: {path} reads {stored.get('line')!r}; its arms recompute {line!r}")
    return {"line": line, "t": t["pooled"].get("t"), "delta_pp": t["pooled"].get("delta_pp"), "n": t["pooled"].get("n")}


def lift_state(gen: Path = PILOT / "gen", t2: Path = PILOT / "t2", teacher: Path | None = None) -> dict:
    """Line 1 from the generation's evidence: its DONE holding its stage's files, both arms through their
    completion records, and the line recomputed from the paired population (after a near miss, the second
    tranche's likewise and the pooled line). Returns the state (confirmed, unconfirmed, awaiting-t2) and the
    searched runs the fit is to train on (the generation's, with the second tranche's when the pooled lift
    confirms)."""
    teacher = teacher or Path(pilot_seeds()["teacher"]["path"])
    done_digests(gen, files=set(GEN_FILES))
    gs, gp = tranche_arms(gen, GEN_NAME, "gen", GEN_BASE, teacher)
    lift = _lift_read(gen / "lift.json", gs, gp, [GEN_BASE], False)
    out: dict = {"gen_done_sha256": sha256(gen / "DONE"), "line": lift["line"], "lift": lift, "pooled": None,
                 "searched": [], "gen": {"search": gs, "plain": gp}}
    if out["line"] == "near-miss":
        if not (t2 / "DONE").exists():
            return {**out, "state": "awaiting-t2"}
        done_digests(t2, files=set(T2_FILES))
        ts, tp = tranche_arms(t2, T2_NAME, "t2", T2_BASE, teacher)
        pooled = _lift_read(t2 / "lift-pooled.json", gs + ts, gp + tp, [GEN_BASE, T2_BASE], True)
        out.update(pooled=pooled["line"], pooled_lift=pooled, t2_done_sha256=sha256(t2 / "DONE"),
                   t2={"search": ts, "plain": tp})
        out["state"] = "confirmed" if out["pooled"] == "confirmed" else "unconfirmed"
        if out["state"] == "confirmed":
            out["searched"] = gs + ts
    elif out["line"] == "confirmed":
        out.update(state="confirmed", searched=gs)
    elif out["line"] == "unconfirmed":
        out["state"] = "unconfirmed"
    else:
        raise SystemExit(f"lift: {gen / 'lift.json'} reads line {out['line']!r}")
    return out


def _position(t: float, lr: float | None, step: int | None) -> dict:
    # lookahead_distill.grid_position for a dose's fit
    return {"dose": t, "fit_type": "dose", "lr": lr, "step": step}


# the fields under which the fit grid publishes its chosen evaluation's and checkpoint's sha256, on the selection,
# the manifest's entry and the entry's chosen record (scripts/lookahead_fit_grid.py)
SELECTION_EVAL_KEY = "chosen_eval_sha256"
SELECTION_CKPT_KEY = "chosen_ckpt_sha256"


def plan_anchor_stores() -> list[tuple[str, int | None]]:
    """The plan's anchor population: the scorer pilot's 32 `iter-405` stores under data/trajectories, by real
    path and seat (anvil.training.lookahead_data.default_anchor_stores)."""
    from anvil.training.lookahead_data import default_anchor_stores

    root = Path("data/trajectories")
    return [(_real(spec), seat) for spec, seat in default_anchor_stores(root)] if root.is_dir() else []


def fit_contract(fit: Path, teacher_sha: str | None, searched: list[str] | None) -> tuple[str, dict]:
    """The fit grid's contract (`<fit>/contract.json`, its digest the grid's name), refused unless it is the
    production fit: its version, the plan's grid (both doses, the three rates, the schedule, the warm-up and the
    batch), the plan's rule, this directory as its output, the frozen teacher by content, and the searched runs
    the lift's line names as its training runs."""
    contract = _load(fit / "contract.json", "fit")
    cdigest = canonical_digest(contract)
    bad = []
    if contract.get("version") != FIT_CONTRACT_VERSION:
        bad.append(f"version {contract.get('version')!r}")
    grid = contract.get("grid") or {}
    bad += [f"grid.{k} {grid.get(k)!r}, not {v!r}" for k, v in FIT_GRID.items() if grid.get(k) != v]
    if grid.get("checkpoints") != FIT_CHECKPOINTS:
        bad.append(f"grid.checkpoints {grid.get('checkpoints')}")
    if (contract.get("rule") or {}).get("name") != "plan":
        bad.append(f"rule {(contract.get('rule') or {}).get('name')!r}")
    if _real((contract.get("paths") or {}).get("out") or "") != _real(fit):
        bad.append(f"its output is {(contract.get('paths') or {}).get('out')}, not {fit}")
    inputs = contract.get("inputs") or {}
    if teacher_sha is not None and (inputs.get("teacher") or {}).get("sha256") != teacher_sha:
        bad.append("its teacher is not the frozen teacher")
    if searched is not None and sorted(r.get("path", "") for r in inputs.get("runs") or []) != sorted(_real(r) for r in searched):
        bad.append("its runs are not the searched runs the lift's line names")
    anchors = [(st.get("spec"), st.get("seat")) for st in inputs.get("anchor_stores") or []]
    plan = plan_anchor_stores()
    if not plan or anchors != plan:
        bad.append(f"its anchor stores ({len(anchors)}) are not the plan's {len(plan)} (the scorer pilot's iter-405 stores)")
    abil = pilot_seeds()["abilities"]
    stem = _real(abil["path"])
    got_ab = inputs.get("abilities") or {}
    want_ab = {suf: abil["sha256"].get(Path(stem).name + suf) for suf in (".json", ".safetensors")}
    if got_ab.get("stem") != stem or any(got_ab.get(suf) != h or h is None for suf, h in want_ab.items()):
        bad.append(f"its ability table is not the frozen {abil['path']}")
    if bad:
        raise SystemExit(f"fit: {fit / 'contract.json'} is not the production fit's contract: " + "; ".join(bad))
    return cdigest, contract


def fit_doses(fit: Path, teacher_sha: str | None = None, searched: list[str] | None = None) -> dict:
    """Each of the plan's doses as the production fit left it (scripts/lookahead_fit_grid.py, its `--out` =
    `fit`). The contract is the production fit's (`fit_contract`); the run state is finished under it, with one
    published selection a dose, each unchanged since (its sha256) and of the contract, the dose, the plan's rule
    and the grid's expected schedule. A dropped selection gives its reason. A served one names its chosen
    evaluation, which must be the grid's file at the chosen position (dose, rate, step) under the contract, of
    the chosen step, rate and G, inside the limits; its checkpoint is the fit's own file at that step, whose
    sha256 is the evaluation's and the fit's completion record's. Any other state refuses."""
    cdigest, _ = fit_contract(fit, teacher_sha, searched)
    man = _load(fit / "manifest.json", "doses")
    if man.get("state") != "finished" or not isinstance(man.get("selections"), dict):
        raise SystemExit(f"doses: the grid at {fit} is not finished (state {man.get('state')!r}): no selection stands")
    if man.get("contract_digest") != cdigest:
        raise SystemExit(f"doses: {fit / 'manifest.json'} is the run state of another contract")
    want = {f"{t:g}": tag for tag, t in PILOT_DOSES.items()}
    if sorted(man["selections"]) != sorted(want):
        raise SystemExit(f"doses: the grid published selections for {sorted(man['selections'])}, the plan's doses "
                         f"are {sorted(want)}")
    out: dict = {"fit": _real(fit), "contract_digest": cdigest, "contract_sha256": sha256(fit / "contract.json"),
                 "order": list(PILOT_DOSES), "doses": {}}
    for t_key, tag in want.items():
        t = PILOT_DOSES[tag]
        pub = man["selections"][t_key]
        sel_path = fit / f"selection-T{t_key}.json"
        if not sel_path.exists() or _real(pub.get("path", "")) != _real(sel_path) or sha256(sel_path) != pub.get("sha256"):
            raise SystemExit(f"doses: {sel_path} is gone or is not the selection the grid published")
        sel = _load(sel_path, "doses")
        expect = {"temperature": t, "fit_type": "dose", "lrs": FIT_GRID["lrs"], "steps": FIT_CHECKPOINTS,
                  "contract_digest": cdigest}
        if (sel.get("contract_digest") != cdigest or sel.get("label") != f"T{t_key}" or sel.get("rule") != "plan"
                or not str(sel.get("mode") or "").startswith("grid") or sel.get("expect") != expect):
            raise SystemExit(f"doses: {sel_path} is not the production grid's selection of T {t:g}")
        if bool(sel.get("dropped")) != bool(pub.get("dropped")):
            raise SystemExit(f"doses: {sel_path} and the grid's manifest disagree on whether {tag} is dropped")
        ch = sel.get("chosen")
        pch = pub.get("chosen")
        if (ch is None) != (pch is None) or (ch and (ch.get("step"), ch.get("lr")) != (pch.get("step"), pch.get("lr"))):
            raise SystemExit(f"doses: {sel_path}'s choice is not the one the grid's manifest published")
        rec = {"temperature": t, "selection": _real(sel_path), "selection_sha256": pub["sha256"]}
        if sel.get("dropped"):
            if not str(sel.get("dropped_why") or "").strip():
                raise SystemExit(f"doses: {sel_path} drops {tag} and gives no reason")
            if ch is not None and ch.get("step") != 0:
                raise SystemExit(f"doses: {sel_path} drops {tag} and chooses step {ch.get('step')}")
            out["doses"][tag] = {**rec, "dropped": sel["dropped_why"]}
            continue
        step, lr = ch.get("step"), ch.get("lr")
        if not isinstance(step, int) or step <= 0 or step not in FIT_CHECKPOINTS or lr not in FIT_GRID["lrs"]:
            raise SystemExit(f"doses: {sel_path} serves step {step} at rate {lr}, not a trained checkpoint of the grid")
        if ch.get("temperature") != t or ch.get("placebo_seed") is not None or ch.get("inside_limits") is not True:
            raise SystemExit(f"doses: {sel_path}'s choice is not a dose of T {t:g} inside the limits")
        fdir = fit / f"fit-T{t:g}-lr{lr:g}"
        ev_path = fdir / f"eval-{step}.json"
        if _real(ch.get("path") or "") != _real(ev_path):
            raise SystemExit(f"doses: {sel_path} chose {ch.get('path')}, not the grid's evaluation {ev_path}")
        ev = _load(ev_path, "doses")
        fitrec = ev.get("fit") or {}
        if (ev.get("contract_digest") != cdigest or ev.get("grid_position") != _position(t, lr, step)
                or ev.get("step") != step or fitrec.get("temperature") != t or fitrec.get("lr") != lr
                or fitrec.get("placebo_seed") is not None or ev.get("inside_limits") is not True
                or ((ev.get("tilted") or {}).get("G") or {}).get("mean") != ch.get("G")):
            raise SystemExit(f"doses: {ev_path} is not the evaluation {sel_path} chose (contract, position, step, "
                             "rate, limits or G differ)")
        ck = fdir / f"step-{step}.pt"
        if _real(ev.get("ckpt") or "") != _real(ck):
            raise SystemExit(f"doses: {ev_path} read {ev.get('ckpt')}, not the fit's checkpoint {ck}")
        if not ck.is_file() or sha256(ck) != ev.get("ckpt_sha256"):
            raise SystemExit(f"doses: {tag}'s checkpoint {ck} is gone or is not the one its evaluation read")
        # the selection, the manifest's entry and its chosen record each publish the chosen evaluation's and
        # checkpoint's digests (the fit grid's chosen_eval_sha256 / chosen_ckpt_sha256); all must hold
        for where, src in (("selection", sel), ("manifest entry", pub), ("manifest chosen", pch or {})):
            if src.get(SELECTION_EVAL_KEY) != sha256(ev_path):
                raise SystemExit(f"doses: {ev_path} is not the evaluation the {where} published ({SELECTION_EVAL_KEY})")
            if src.get(SELECTION_CKPT_KEY) != ev["ckpt_sha256"]:
                raise SystemExit(f"doses: {ck} is not the checkpoint the {where} published ({SELECTION_CKPT_KEY})")
        done = _load(fdir / "done.json", "doses")
        if (done.get("contract_digest") != cdigest or done.get("grid_position") != _position(t, lr, None)
                or done.get("step") != FIT_GRID["steps"]
                or (done.get("checkpoints") or {}).get(str(step)) != ev["ckpt_sha256"]):
            raise SystemExit(f"doses: {fdir / 'done.json'} does not bind {ck} as this contract's completed fit")
        out["doses"][tag] = {**rec, "ckpt": _real(ck), "ckpt_sha256": ev["ckpt_sha256"], "step": step, "lr": lr,
                             "grid_position": ev["grid_position"], "evaluation": _real(ev_path),
                             "evaluation_sha256": sha256(ev_path), "fit_done_sha256": sha256(fdir / "done.json")}
    return out


def shakedown_outcomes(shake: Path, doses: dict, teacher: Path) -> dict:
    """Each dose's shakedown as its driver left it: its DONE still holds (the doses it read and every verdict's
    report, by digest), it read these very doses, the teacher's arms and each played dose's arms are done for
    their checkpoints, and each report is of those arms and checkpoints with its verdict the verdict file's.
    Returns {tag: {"outcome": go | stopped | dropped, "reason"}} with the evidence's digests."""
    played = [t for t in doses["order"] if "dropped" not in doses["doses"][t]]
    digests = done_digests(shake, files={"doses.json", *(f"{t}.json" for t in played)})
    if _load(shake / "doses.json", "shakedown").get("doses") != doses["doses"]:
        raise SystemExit(f"shakedown: the fit's doses are not the ones the shakedown in {shake} read")
    tsha = sha256(teacher)
    t_runs = arm_runs(shake / "405", teacher, "lash405", "plain", "shakedown", "teacher", SHAKE_BASE) if played else []
    out: dict = {"done_sha256": sha256(shake / "DONE"), "teacher_sha256": tsha, "teacher_runs": t_runs, "doses": {}}
    for tag in doses["order"]:
        d = doses["doses"][tag]
        if "dropped" in d:
            out["doses"][tag] = {"outcome": "dropped", "reason": d["dropped"]}
            continue
        runs = arm_runs(shake / tag, Path(d["ckpt"]), f"lash{tag}", "plain", "shakedown", "dose", SHAKE_BASE)
        if f"{tag}.json" not in digests:
            raise SystemExit(f"shakedown: {shake / 'DONE'} does not cover {tag}.json")
        rep = _load(shake / f"{tag}.json", "shakedown")
        ident = rep.get("identity") or {}
        if (ident.get("tag") != tag or ident.get("ckpt_sha256") != d["ckpt_sha256"] or ident.get("teacher_sha256") != tsha
                or not _same_runs(ident.get("dose") or [], runs) or not _same_runs(ident.get("teacher") or [], t_runs)
                or ident.get("seed_bases") != [SHAKE_BASE]):
            raise SystemExit(f"shakedown: {shake / f'{tag}.json'} is not the read of {tag}'s and the teacher's arms")
        vf = shake / f"{tag}.verdict"
        if not vf.is_file() or vf.read_text().strip() != rep.get("verdict"):
            raise SystemExit(f"shakedown: {vf} is not the verdict {shake / f'{tag}.json'} gives")
        if rep["verdict"] == "go":
            out["doses"][tag] = {"outcome": "go", "reason": "", "reasons": [], "report_sha256": digests[f"{tag}.json"]}
        elif rep["verdict"] == "stopped" and rep.get("reasons"):
            out["doses"][tag] = {"outcome": "stopped", "reason": ", ".join(rep["reasons"]), "reasons": list(rep["reasons"]),
                                 "report_sha256": digests[f"{tag}.json"]}
        else:
            raise SystemExit(f"shakedown: {tag} reads {rep['verdict']!r}: no strength read without a go or a stop")
    return out


def strength_runs(reads: Path, tag: str, ckpt: Path, bases) -> list[str]:
    """A side's strength arms at `bases`, each through its completion record: `<reads>/<tag>-<base>`, the read
    `lard<tag>-<last two digits>`, the stage strength or doubling by base, the teacher's role for tag 405."""
    runs: list[str] = []
    for b in bases:
        stage = "doubling" if b in DOUBLING_BASES else "strength"
        runs += arm_runs(reads / f"{tag}-{b}", ckpt, f"lard{tag}-{str(b)[-2:]}", "plain", stage,
                         "teacher" if tag == "405" else "dose", b)
    return runs


def h2h_evidence(report: Path, dose: str, a_ckpt: Path, teacher: Path, seeds: dict) -> dict:
    """Line 5 from the full head to head report (scripts/h2h_read.py), refused unless it is the frozen recipe's
    read of this dose's checkpoint (A) against the teacher (B), by content: the seed base, 5,000 games a seating,
    five games a pair, the schedule, the jar, the serving and its ability table, its queue's two seat arms each
    complete on the scheduled games with the seeds their base gives, the routing of every server segment, and
    its figures as they recompute from the arms' games."""
    import h2h_read
    from h2h_read import score as h2h_score_all

    rep = _load(report, "h2h")
    ident = rep.get("identity") or {}
    hh = seeds["head_to_head"]
    want = {"a_sha256": sha256(a_ckpt), "b_sha256": sha256(teacher), "seed_base": hh["seed_base"],
            "games_per_seat": hh["games_per_seating"], "games_per_pair": hh["games_per_pair"],
            "pairs_sha256": seeds["schedule"]["sha256"], "jar_sha256": seeds["jar"]["sha256"],
            "server_args": f"--abilities {seeds['abilities']['path']} --no-carry",
            "abilities_sha256": seeds["abilities"]["sha256"], "complete": True}
    if want["b_sha256"] != seeds["teacher"]["sha256"]:
        raise SystemExit("h2h: the teacher's checkpoint is not the frozen teacher")
    if bad := [k for k, v in want.items() if ident.get(k) != v]:
        raise SystemExit(f"h2h: {report} is not the frozen head to head of {dose} against the teacher: {bad} differ")
    if _real(rep.get("a") or "") != _real(a_ckpt) or _real(rep.get("b") or "") != _real(teacher):
        raise SystemExit(f"h2h: {report} is of {rep.get('a')} against {rep.get('b')}")
    name, queue = ident.get("name"), ident.get("queue")
    # the read's identity record as its launch wrote it: the same file, the same queue and segments, the same
    # launch hashes, the queue's two arms the report's
    rec_path = h2h_read.RUNS_DIR / f"{name}-h2h.identity.json"
    if not name or not rec_path.is_file() or sha256(rec_path) != ident.get("identity_sha256"):
        raise SystemExit(f"h2h: {report}'s identity record {rec_path.name} is gone or changed since the report")
    record = json.loads(rec_path.read_text())
    launch = record.get("identity") or {}
    if record.get("queue") != queue or record.get("segments") != ident.get("segments"):
        raise SystemExit(f"h2h: {report} names queue {queue} of {ident.get('segments')} segments, its record "
                         f"{record.get('queue')} of {record.get('segments')}")
    if bad := [k for k in ("a_sha256", "b_sha256", "jar_sha256", "pairs_sha256", "abilities_sha256")
               if launch.get(k) != ident.get(k)]:
        raise SystemExit(f"h2h: {report}'s {bad} are not its launch's")
    members = h2h_read.h2h_identity_runs(record, launch)
    if members is None or [_real(d) for d in members] != [_real((ident.get("arm_dirs") or {}).get(str(s)) or "")
                                                           for s in (0, 1)]:
        raise SystemExit(f"h2h: {report}'s arms are not its record's queue {queue}")
    # every segment's routing, from the counts files as they are, against the record and the report
    files = h2h_read.counts_files(name)
    if {s: {f.name: sha256(f) for f in fs} for s, fs in files.items()} != ident.get("counts_sha256"):
        raise SystemExit(f"h2h: {report}'s routing counts are not the files of its segments")
    parts = {s: [json.loads(f.read_text()) for f in fs] for s, fs in files.items()}
    if bad := h2h_read.segment_problems(record, parts):
        raise SystemExit("h2h: the routing is unproven: " + "; ".join(bad))
    arms: dict[int, list[dict]] = {}
    for seat in (0, 1):
        rd = Path((ident.get("arm_dirs") or {}).get(str(seat)) or "")
        m = _load(rd / "run.json", "h2h")
        if (not str(m.get("purpose", "")).startswith(f"{name}arm-s{seat}") or (m.get("queue") or {}).get("group") != queue
                or m.get("bridge_seats") is not None or m.get("games") != want["games_per_seat"]
                or m.get("games_per_pair") != want["games_per_pair"] or m.get("seed_base") != want["seed_base"]
                or m.get("pairs_sha256") != want["pairs_sha256"] or m.get("jar_sha256") != want["jar_sha256"]):
            raise SystemExit(f"h2h: {rd} is not seat {seat}'s arm of the head to head's queue {queue}")
        arms[seat] = list(run_games(rd, m, schedule=True, strict=True).values())
    got = h2h_score_all(arms)
    for k in ("a_score", "se", "t_vs_half"):
        if not (finite(got[k]) and finite(rep.get(k)) and math.isclose(got[k], rep[k], rel_tol=1e-9, abs_tol=1e-12)):
            raise SystemExit(f"h2h: {report}'s {k} {rep.get(k)} does not recompute from its arms ({got[k]})")
    if got["games_scored"] != rep.get("games_scored"):
        raise SystemExit(f"h2h: {report} scores {rep.get('games_scored')} games, its arms {got['games_scored']}")
    out = {**h2h_line(rep), "dose": dose, "report": str(report), "report_sha256": sha256(report),
           "identity_sha256": ident["identity_sha256"], "games_scored": got["games_scored"],
           "seed_base": rep["seed_base"], "a_sha256": ident["a_sha256"], "b_sha256": ident["b_sha256"]}
    se_m = h2h_matchup_se(rep)
    out["se_matchup"] = se_m
    out["t_matchup"] = (rep["a_score"] - 0.5) / se_m if finite(se_m) and se_m else None
    return out


def precon_extension(out_dir: Path, source: Path, version: str, names: Path) -> dict:
    """An extended card table's record (`<out>/extension.json`): the source checkpoint and the extended file by
    content, the table version, the names file and the script that built it. Refused unless it holds now."""
    rec = _load(out_dir / "extension.json", "precon")
    ext = out_dir / f"ckpt-{version}-idnull.pt"
    want = {"source_sha256": sha256(source), "version": version, "names_sha256": sha256(names),
            "script_sha256": sha256(Path(__file__).resolve().parent / "m13_precon_table.py")}
    if bad := [k for k, v in want.items() if rec.get(k) != v]:
        raise SystemExit(f"precon: {out_dir / 'extension.json'} is not of {source} as it is now: {bad} differ")
    if not ext.is_file() or sha256(ext) != rec.get("output_sha256"):
        raise SystemExit(f"precon: {ext} is gone or is not the file its extension record names")
    # the external files the server loads beside the extended checkpoint, by content as the record names them
    pool, embed = rec.get("pool_manifest") or {}, rec.get("embedding") or {}
    if not pool.get("path") or not Path(pool["path"]).is_file() or sha256(Path(pool["path"])) != pool.get("sha256"):
        raise SystemExit(f"precon: the pool manifest {pool.get('path')} of {ext} is gone, changed or not recorded")
    files = embed.get("sha256") or {}
    if not embed.get("stem") or sorted(files) != sorted(Path(embed["stem"] + suf).name for suf in (".json", ".safetensors")) \
            or any(not (Path(embed["stem"]).parent / f).is_file() or sha256(Path(embed["stem"]).parent / f) != h
                   for f, h in files.items()):
        raise SystemExit(f"precon: the embedding table {embed.get('stem')} of {ext} is gone, changed or not recorded")
    return rec


DOUBLING_RECORD = "doubled.json"


def decide_lines(reads: Path, shake: Path, fit: Path, teacher: Path, gen: Path = PILOT / "gen",
                 t2: Path = PILOT / "t2", seeds: dict | None = None) -> dict:
    """Lines 2 to 4 from verified evidence: the lift's line (recomputed from its arms) and the fit's training
    runs, the production fit's doses, each dose's shakedown, and the strength arms of each dose that went on
    (through their completion records) paired anew with the teacher's. No dose read is an outcome: the
    teacher's strength arms are not needed then."""
    seeds = seeds or pilot_seeds()
    tsha = sha256(teacher)
    if tsha != seeds["teacher"]["sha256"]:
        raise SystemExit(f"decide: {teacher} is not the frozen teacher")
    lift = lift_state(gen, t2, teacher)
    if lift["state"] != "confirmed":
        raise SystemExit(f"decide: the lift reads {lift['state']}: nothing is fitted")
    doses = fit_doses(fit, tsha, lift["searched"])
    sk = shakedown_outcomes(shake, doses, teacher)
    deltas: dict[str, float] = {}
    not_read: dict[str, dict] = {}
    paired: dict[str, dict] = {}
    for tag in doses["order"]:
        o = sk["doses"][tag]
        if o["outcome"] == "dropped":
            not_read[tag] = {"why": "dropped at the fit's selection", "reason": o["reason"]}
        elif o["outcome"] == "stopped":
            not_read[tag] = {"why": "stopped at its shakedown", "reason": o["reason"]}
        else:
            a = strength_runs(reads, tag, Path(doses["doses"][tag]["ckpt"]), STRENGTH_BASES)
            b = strength_runs(reads, "405", teacher, STRENGTH_BASES)
            t = paired_table([Path(r) for r in a], [Path(r) for r in b], list(STRENGTH_BASES))
            if not finite(t["pooled"].get("t")):
                raise SystemExit(f"decide: {tag}'s paired read has no finite difference")
            deltas[tag] = t["pooled"]["delta_pp"]
            paired[tag] = {"a": a, "b": b, "pooled": t["pooled"], "by_base": t["by_base"]}
    lines = strength_lines(deltas, not_read)
    lines.update(lift=lift, doses=doses, shakedown=sk, teacher_sha256=tsha, paired=paired)
    return _clean(lines)


def doubling_evidence(reads: Path) -> list[str]:
    """What of a doubling stands in the reads' directory: any arm's file at a doubling base, and the doubled
    pairing. Evidence without its record (`doubled.json`) is refused, never read as no doubling."""
    return sorted({f.name for b in DOUBLING_BASES for f in reads.glob(f"*-{b}.*")}
                  | {f.name for f in (reads / "doubled.paired.json", reads / "doubled.tag") if f.exists()})


def doubling_record(reads: Path, lines: dict, tag: str | None = None) -> dict | None:
    """The one doubling's record, bound to the lines it was chosen on: they read unclear, the tag is their
    better dose, and they are the same lines (their digest) as they recompute now. None when no doubling was
    chosen and none of its evidence stands. With `tag`, the record must be of that dose."""
    path = reads / DOUBLING_RECORD
    if not path.exists():
        if found := doubling_evidence(reads):
            raise SystemExit(f"decide: doubling evidence stands with no record {DOUBLING_RECORD} ({', '.join(found)}): "
                             "move it aside or restore the record")
        return None
    rec = _load(path, "decide")
    if tag is not None and rec.get("tag") != tag:
        raise SystemExit(f"decide: {path} doubled {rec.get('tag')}; there is no second doubling")
    if lines["verdict"] != "unclear" or rec.get("tag") != lines.get("better"):
        raise SystemExit(f"decide: {path} doubles {rec.get('tag')}, and the lines read {lines['verdict']} with "
                         f"{lines.get('better')} the better dose: the doubling is not eligible")
    if rec.get("lines_sha256") != canonical_digest(lines):
        raise SystemExit(f"decide: {path} was chosen on other lines than the ones that recompute now")
    return rec


def decide(reads: Path, shake: Path, fit: Path, teacher: Path, gen: Path = PILOT / "gen", t2: Path = PILOT / "t2",
           seeds: dict | None = None) -> tuple[dict, dict]:
    """The pilot's decision, reconstructed from verified evidence and from nothing a stage wrote about it: the
    lines (decide_lines), the one doubling its record binds to those lines (its arms all done), and line 5 from
    the full head to head report (`<reads>/h2h-report.json`) where one stands. Returns (lines, final)."""
    seeds = seeds or pilot_seeds()
    lines = decide_lines(reads, shake, fit, teacher, gen, t2, seeds)
    doses = lines["doses"]
    doubled = doubled_dose = None
    if (rec := doubling_record(reads, lines)) is not None:
        doubled_dose = rec["tag"]
        bases = [*STRENGTH_BASES, *DOUBLING_BASES]
        a = strength_runs(reads, doubled_dose, Path(doses["doses"][doubled_dose]["ckpt"]), bases)
        b = strength_runs(reads, "405", teacher, bases)
        doubled = paired_table([Path(r) for r in a], [Path(r) for r in b], bases)
    h2h = None
    if (reads / "h2h-report.json").exists():
        if not lines.get("h2h"):
            raise SystemExit("decide: a head to head stands where none is due")
        better = lines["better"]
        h2h = h2h_evidence(reads / "h2h-report.json", better, Path(doses["doses"][better]["ckpt"]), teacher, seeds)
    final = final_decision(lines, doubled, doubled_dose, h2h)
    if doubled is not None:
        final["doubled"] = {"a": doubled["a"], "b": doubled["b"], "pooled": doubled["pooled"],
                            "by_base": doubled["by_base"], "record_sha256": sha256(reads / DOUBLING_RECORD)}
    final["lines_sha256"] = canonical_digest(lines)
    return lines, _clean(final)


def precon_runs(reads: Path, final: dict, doses: dict, teacher: Path, seeds: dict | None = None) -> tuple[list, list]:
    """The precon read's arms (line 6) on a decision that calls for it: the passing dose's and the teacher's
    extended tables, each bound by its extension record to the checkpoint the decision names, and each arm
    through its completion record."""
    seeds = seeds or pilot_seeds()
    if not final.get("precon"):
        raise SystemExit("precon: the decision does not call for the precon read")
    pc = seeds["precon"]
    version, base = pc["pool_version"], pc["seed_base"]
    names = Path(pc["pairs"]).parent / "precon-names.txt"
    sides = []
    for tag, src in (("pc" + final["dose"], Path(doses["doses"][final["dose"]]["ckpt"])), ("pc405", teacher)):
        out = reads / f"precon-{tag[2:]}"
        precon_extension(out, src, version, names)
        ext = out / f"ckpt-{version}-idnull.pt"
        sides.append(arm_runs(reads / f"{tag}-{base}", ext, f"lard{tag}-{str(base)[-2:]}", "plain", "precon", "dose", base))
    return sides[0], sides[1]


# the arm file's reads, as the plan registers them: each read's kind and, for a paired read, its seed bases
REGISTERED_READS: dict[str, dict] = {
    "la-lift": {"kind": "paired", "seed_bases": [GEN_BASE]},
    "la-lift-pooled": {"kind": "paired", "seed_bases": [GEN_BASE, T2_BASE]},
    "la-gen-recall": {"kind": "report"},
    "la-t2-recall": {"kind": "report"},
    **{f"la-{t}-shakedown": {"kind": "report"} for t in PILOT_DOSES},
    **{f"la-{t}-plain": {"kind": "paired", "seed_bases": list(STRENGTH_BASES)} for t in PILOT_DOSES},
    "la-h2h": {"kind": "h2h"},
    "la-precon": {"kind": "paired", "seed_bases": [20270516]},
    **{f"la-{t}-doubled": {"kind": "paired", "seed_bases": [*STRENGTH_BASES, *DOUBLING_BASES]} for t in PILOT_DOSES},
}
# the statistics a shakedown report may leave unread (an incomplete census), and only after an outcome stop
CENSUS_STATS = ("first_veto_pct", "pass_gap_pp")
OUTCOME_STOPS = ("capped", "crash")


def pilot_applicability(reads: Path = PILOT / "reads", shake: Path = PILOT / "shakedown", fit: Path = PILOT / "fit",
                        teacher: Path | None = None, gen: Path = PILOT / "gen", t2: Path = PILOT / "t2") -> dict:
    """Which of the registered reads (REGISTERED_READS) the evidence calls for ({read id: (required, why)}),
    and for each read it calls for what it must be: `expect` (a paired read's runs of each side, their roles
    and checkpoints; a report's identity), `digests` (the report file the decision verified, by sha256) and
    `outcomes` (a shakedown's verified outcome). Read from the stages' completions (lift_state, decide), never
    from the arm file."""
    seeds = pilot_seeds()
    teacher = teacher or Path(seeds["teacher"]["path"])
    tsha = sha256(teacher)
    lift = lift_state(gen, t2, teacher)
    req: dict[str, tuple[bool, str]] = {}
    expect: dict[str, dict] = {}
    digests: dict[str, str] = {}
    outcomes: dict[str, dict] = {}
    gd = done_digests(gen, files=set(GEN_FILES))
    g_s, g_p = lift["gen"]["search"], lift["gen"]["plain"]
    req["la-lift"] = (True, "line 1 is always read")
    expect["la-lift"] = {"a": g_s, "b": g_p, "a_role": "searched", "b_role": "plain",
                         "a_ckpt_sha256": tsha, "b_ckpt_sha256": tsha, "line": lift["line"]}
    req["la-gen-recall"] = (True, "the generation's recall is always read")
    expect["la-gen-recall"] = {"runs": g_s, "seed_bases": [GEN_BASE]}
    digests["la-gen-recall"] = gd["recall.json"]
    near = lift["line"] == "near-miss"
    for rid in ("la-lift-pooled", "la-t2-recall"):
        req[rid] = (near, "the lift was a near miss" if near else f"the lift read {lift['line']}, not a near miss")
    if near and lift["state"] != "awaiting-t2":
        td = done_digests(t2, files=set(T2_FILES))
        t_s, t_p = lift["t2"]["search"], lift["t2"]["plain"]
        expect["la-lift-pooled"] = {"a": g_s + t_s, "b": g_p + t_p, "a_role": "searched", "b_role": "plain",
                                    "a_ckpt_sha256": tsha, "b_ckpt_sha256": tsha, "line": lift["pooled"]}
        expect["la-t2-recall"] = {"runs": t_s, "seed_bases": [T2_BASE]}
        digests["la-t2-recall"] = td["recall.json"]
    later = [f"la-{t}-{k}" for t in PILOT_DOSES for k in ("shakedown", "plain", "doubled")] + ["la-h2h", "la-precon"]
    if lift["state"] != "confirmed":
        for rid in later:
            req[rid] = (False, f"the lift reads {lift['state']}: nothing is fitted")
        return {"required": req, "expect": expect, "digests": digests, "outcomes": outcomes}
    lines, final = decide(reads, shake, fit, teacher, gen, t2, seeds)
    doses, sk = lines["doses"], lines["shakedown"]
    for tag in PILOT_DOSES:
        d, o = doses["doses"][tag], sk["doses"][tag]
        served = "dropped" not in d
        req[f"la-{tag}-shakedown"] = (served, "the fit serves it" if served else f"dropped at the fit's selection ({d.get('dropped')})")
        if served:
            expect[f"la-{tag}-shakedown"] = {"tag": tag, "seed_bases": [SHAKE_BASE], "ckpt_sha256": d["ckpt_sha256"],
                                             "teacher_sha256": tsha, "dose": _load(shake / f"{tag}.done.json", "close")["runs"],
                                             "teacher": sk["teacher_runs"]}
            digests[f"la-{tag}-shakedown"] = o["report_sha256"]
            outcomes[f"la-{tag}-shakedown"] = {"outcome": o["outcome"], "reasons": o["reasons"]}
        went = o["outcome"] == "go"
        req[f"la-{tag}-plain"] = (went, "its shakedown reads go" if went else f"{o['outcome']} ({o['reason']})")
        if went:
            expect[f"la-{tag}-plain"] = {"a": lines["paired"][tag]["a"], "b": lines["paired"][tag]["b"], "a_role": "plain",
                                         "b_role": "plain", "a_ckpt_sha256": d["ckpt_sha256"], "b_ckpt_sha256": tsha}
        dbl = "doubled" in final and final.get("by") == "doubling" and final.get("dose") == tag
        req[f"la-{tag}-doubled"] = (dbl, "its doubling was chosen and played" if dbl else "no doubling of it was chosen")
        if dbl:
            expect[f"la-{tag}-doubled"] = {"a": final["doubled"]["a"], "b": final["doubled"]["b"], "a_role": "plain",
                                           "b_role": "plain", "a_ckpt_sha256": d["ckpt_sha256"], "b_ckpt_sha256": tsha}
    due = bool(lines.get("h2h"))
    req["la-h2h"] = (due, "the better dose reads +0.3pp or more" if due else "no dose reads +0.3pp or more")
    if due and "h2h" in final:
        expect["la-h2h"] = {"a_sha256": doses["doses"][lines["better"]]["ckpt_sha256"], "b_sha256": tsha,
                            "seed_base": H2H_BASE}
        digests["la-h2h"] = final["h2h"]["report_sha256"]
    pcr = bool(final.get("precon"))
    req["la-precon"] = (pcr, "the decision is a pass" if pcr else f"the decision is {final['verdict']}"
                        + ("; awaiting the head to head" if final.get("awaiting_h2h") else ""))
    if pcr:
        a, b = precon_runs(reads, final, doses, teacher, seeds)
        ext = {t: _load(reads / f"precon-{t}" / "extension.json", "close")["output_sha256"] for t in (final["dose"], "405")}
        expect["la-precon"] = {"a": a, "b": b, "a_role": "plain", "b_role": "plain",
                               "a_ckpt_sha256": ext[final["dose"]], "b_ckpt_sha256": ext["405"]}
    if sorted(req) != sorted(REGISTERED_READS):
        raise SystemExit(f"close: the evidence names {sorted(req)}, the registered reads are {sorted(REGISTERED_READS)}")
    return {"required": req, "expect": expect, "digests": digests, "outcomes": outcomes}


# ---- the command line ----

def _dirs(s: str) -> list[Path]:
    return [Path(p) for p in s.split(",") if p]


def _bases(s: str | None) -> list[int] | None:
    return [int(b) for b in s.split(",") if b] if s else None


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("paired")
    p.add_argument("--a", required=True, help="side A's run dirs, comma list")
    p.add_argument("--b", required=True, help="side B's run dirs, comma list")
    p.add_argument("--bases", required=True, help="the seed bases the read must be on, comma list")
    p.add_argument("--line", choices=("lift", "dose", "doubled", "none"), default="none")
    p.add_argument("--pooled", action="store_true", help="with --line lift: the generation and the tranche pooled")
    p.add_argument("--title", default="A minus B")
    p.add_argument("--out")
    p = sub.add_parser("doses")
    p.add_argument("--fit", required=True, type=Path, help="the fit grid's --out (scripts/lookahead_fit_grid.py)")
    p.add_argument("--teacher-ckpt", required=True, type=Path, help="the frozen teacher, the fit's by content")
    p.add_argument("--gen", type=Path, default=PILOT / "gen", help="the generation's directory (line 1)")
    p.add_argument("--t2", type=Path, default=PILOT / "t2", help="the second tranche's directory")
    p.add_argument("--out")
    p = sub.add_parser("shakedown-check")
    p.add_argument("--shake", required=True, type=Path)
    p.add_argument("--doses", required=True, type=Path, help="the fit's doses now (lookahead_reads.py doses --out)")
    p.add_argument("--teacher-ckpt", required=True, type=Path)
    p = sub.add_parser("decide")
    p.add_argument("--reads", required=True, type=Path, help="the strength reads' directory")
    p.add_argument("--shake", required=True, type=Path)
    p.add_argument("--fit", required=True, type=Path)
    p.add_argument("--teacher-ckpt", required=True, type=Path)
    p.add_argument("--gen", type=Path, default=PILOT / "gen")
    p.add_argument("--t2", type=Path, default=PILOT / "t2")
    p.add_argument("--check", action="store_true",
                   help="refuse (exit 1) unless the stored lines.json and final.json are the decision as it recomputes")
    p = sub.add_parser("double-mark")
    p.add_argument("--reads", required=True, type=Path)
    p.add_argument("--shake", required=True, type=Path)
    p.add_argument("--fit", required=True, type=Path)
    p.add_argument("--teacher-ckpt", required=True, type=Path)
    p.add_argument("--gen", type=Path, default=PILOT / "gen")
    p.add_argument("--t2", type=Path, default=PILOT / "t2")
    p.add_argument("--tag", required=True, help="the dose to double: the unclear lines' better dose")
    p = sub.add_parser("h2h")
    p.add_argument("--report", required=True, type=Path)
    p.add_argument("--dose", required=True, help="the dose's tag")
    p.add_argument("--a", required=True, type=Path, help="the dose's checkpoint, which must be the report's A")
    p.add_argument("--b", required=True, type=Path, help="the teacher's checkpoint, which must be the report's B")
    p.add_argument("--out")
    p = sub.add_parser("done-digests")
    p.add_argument("--dir", required=True, type=Path, help="a driver's directory whose DONE names its files' digests")
    p = sub.add_parser("extension-mark")
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--version", required=True)
    p.add_argument("--names", required=True, type=Path)
    p = sub.add_parser("extension-check")
    p.add_argument("--out-dir", required=True, type=Path)
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--version", required=True)
    p.add_argument("--names", required=True, type=Path)
    p = sub.add_parser("precon")
    p.add_argument("--reads", required=True, type=Path)
    p.add_argument("--shake", required=True, type=Path)
    p.add_argument("--fit", required=True, type=Path)
    p.add_argument("--teacher-ckpt", required=True, type=Path)
    p.add_argument("--gen", type=Path, default=PILOT / "gen")
    p.add_argument("--t2", type=Path, default=PILOT / "t2")
    p.add_argument("--out")
    p = sub.add_parser("recall")
    p.add_argument("--runs", required=True)
    p.add_argument("--bar", type=float, default=ACT_BAR)
    p.add_argument("--floor", type=float, default=FLOOR)
    p.add_argument("--out")
    p = sub.add_parser("shakedown")
    p.add_argument("--dose", required=True, help="the dose's run dirs")
    p.add_argument("--teacher", required=True, help="the teacher's run dirs on the same seeds")
    p.add_argument("--tag", default="dose")
    p.add_argument("--ckpt", help="the dose's checkpoint, recorded with its hash")
    p.add_argument("--teacher-ckpt", help="the teacher's checkpoint, recorded with its hash")
    p.add_argument("--verdict", help="write the verdict (go, stopped or no-read) to this file")
    p.add_argument("--out")
    p = sub.add_parser("verify")
    p.add_argument("--runs", required=True)
    p.add_argument("--plain", action="store_true", help="the plain arm: no search flags and no search rows")
    p.add_argument("--manifest", required=True, type=Path, help="the stage's manifest (lookahead_reads.py manifest)")
    p.add_argument("--ckpt", help="the arm's checkpoint, when it is not the manifest's")
    p.add_argument("--server-log", type=Path, help="the arm server's log; its shelved segments are read too")
    p.add_argument("--out")
    p = sub.add_parser("manifest")
    p.add_argument("--out", required=True)
    p.add_argument("--frozen", type=Path, help="the arm file whose `seeds` block freezes the hashes")
    for k in ("tranche", "pairs", "jar", "ckpt", "abilities", "search-flags", "server-args", "jvm-opts",
              "fork-commit", "anvil-commit"):
        p.add_argument(f"--{k}", required=True)
    for k in ("seed-base", "games", "games-per-pair", "workers", "servers"):
        p.add_argument(f"--{k}", type=int, required=True)
    p.add_argument("--role", choices=("teacher", "dose"), required=True, help="whose checkpoint the stage serves")
    p.add_argument("--yield-gpu", choices=("on", "off"), required=True, help="the harness's GPU yield")
    for cmd in ("done-mark", "done-check"):
        p = sub.add_parser(cmd)
        p.add_argument("--key", required=True, type=Path)
        p.add_argument("--manifest", required=True, type=Path)
        p.add_argument("--ckpt", required=True, type=Path)
        p.add_argument("--name", required=True, help="the read's name (final_read --name)")
        p.add_argument("--role", required=True, choices=("searched", "plain"))
        if cmd == "done-mark":
            p.add_argument("--runs", required=True)
            p.add_argument("--verify", required=True, type=Path)
    p = sub.add_parser("decks")
    p.add_argument("--pairs", required=True)
    p.add_argument("--source-dir", type=Path,
                   help="the decks' source copies by file name (the held-out precons' data/runs/m13-precon/decks): "
                        "each deck of the pairs file, installed under its whole identifier, must be its copy")
    return ap


def _cmd_paired(a) -> None:
    t = paired_table(_dirs(a.a), _dirs(a.b), _bases(a.bases))
    print(f"## {a.title}")
    for base, s in t["by_base"].items():
        print(f"seed base {base}: {fmt(s)}")
    print(f"pooled: {fmt(t['pooled'])}")
    pt = t["pooled"].get("t")
    pd = t["pooled"].get("delta_pp") if finite(pt) else None
    if a.line == "lift":
        t["line"], t["say"] = lift_line(pt, a.pooled)
    elif a.line == "dose":
        t["line"] = dose_line(pd)
        t["say"] = {"pass": "line 2: +1.0pp or more", "below-fail-line": "under +0.3pp (line 3 if every dose is)",
                    "unclear": "+0.3pp to under +1.0pp (line 4 unless another dose passes)",
                    "no-read": "no finite paired difference: no verdict"}[t["line"]]
    elif a.line == "doubled":
        t["line"] = doubled_line(pd)
        t["say"] = f"the doubled read, judged on lines 2 and 3: {t['line']}"
    if a.line != "none":
        print(f"line: {t['line']}: {t['say']}")
    write_json(a.out, t)
    if a.line != "none" and t["line"] == "no-read":
        raise SystemExit(4)


def _cmd_h2h(a) -> None:
    out = h2h_evidence(a.report, a.dose, a.a, a.b, pilot_seeds())
    se_m = out["se_matchup"]
    print(f"line 5: {out['say']}" + (f"; ± {se_m:.4f} by matchup" if finite(se_m) else ""))
    write_json(a.out, out)


def _cmd_recall(a) -> None:
    runs = _dirs(a.runs)
    out = recall_report(runs, a.bar, a.floor)
    # what the report is of: its runs, their seed bases and the reads they are arms of
    out["identity"] = {"runs": [str(d) for d in runs], "seed_bases": sorted({int(_manifest(d)["seed_base"]) for d in runs}),
                       "purposes": sorted({str(_manifest(d).get("purpose")) for d in runs})}
    rec = out["weighted_recall"]
    print(f"rows by allocation {out['rows']}; positives (margin >= {a.bar}) {out['positives']}; acts {out['acts']}; "
          f"skip rows {out['skip_rows']}; no margin {out['no_margin_by_verdict']}; unserved rows "
          f"{out['unserved_rows']} ({out['unserved_positives']} positives)")
    if rec is None:
        print("weighted recall: no positive, not read")
    else:
        se, est = out.get("se_by_game"), out.get("acts_recall_estimate")
        print(f"weighted recall {rec:.4f}" + (f" ± {se:.4f} by game" if se is not None else "")
              + (f"; the acts' estimate {est:.4f}" if est is not None else "")
              + ("; UNDER 80%: talked over (the plan)" if out["under_80"] else ""))
    write_json(a.out, out)
    if rec is None:
        raise SystemExit(4)


def _cmd_shakedown(a) -> None:
    dose, teacher = _dirs(a.dose), _dirs(a.teacher)
    out = {"tag": a.tag, "identity": {"tag": a.tag, "ckpt": a.ckpt, "dose": [str(d) for d in dose],
                                      "ckpt_sha256": sha256(Path(a.ckpt)) if a.ckpt else None,
                                      "teacher_sha256": sha256(Path(a.teacher_ckpt)) if a.teacher_ckpt else None,
                                      "teacher": [str(d) for d in teacher],
                                      "seed_bases": sorted({int(_manifest(d)["seed_base"]) for d in dose})},
           **shakedown_read(dose, teacher)}
    for who in ("dose", "teacher"):
        s = out[who]
        veto, pr = s.get("first_veto_rate"), s.get("first_ask_pass_rate")
        print(f"{a.tag} {who}: {s['games']} games, {s['capped']} capped, {s['crashes']} crashed, {s['skipped']} "
              f"skipped, {s['yield_voided']} voided by a GPU yield"
              + (f", first-attempt veto {100 * veto:.2f}%" if veto is not None else "")
              + (f", first-ask pass {100 * pr:.2f}%" if pr is not None else "")
              + f" on {s['first_asks_real']} asks with a choice")
    gap = out.get("pass_gap_pp")
    print(f"{a.tag}: " + (f"pass rate {gap:+.2f} points from the teacher's; " if gap is not None else "")
          + "stops " + ", ".join(f"{k} {'STOP' if v else 'clear'}" for k, v in out["stops"].items())
          + (f"; not read: {'; '.join(out['no_read'])}" if out["no_read"] else "") + f"; verdict {out['verdict']}")
    write_json(a.out, out)
    if a.verdict:
        tmp = Path(a.verdict + ".tmp")
        tmp.write_text(out["verdict"] + "\n")
        os.replace(tmp, a.verdict)
    if out["verdict"] == "no-read":
        raise SystemExit(4)


def _cmd_verify(a) -> None:
    want = json.loads(a.manifest.read_text())
    if a.ckpt:
        want["ckpt"] = a.ckpt
    bad, rec = verify_arm(_dirs(a.runs), not a.plain, want, server_logs(a.server_log) if a.server_log else None)
    rec["arm"] = "plain" if a.plain else "searched"
    write_json(a.out, rec)
    for r, c in rec["runs"].items():
        print(f"verify: {r}: {c['invocations']} invocations ({c['quarantined']} moved out unfinished), "
              f"{c['search_rows']} search rows, search_leaks {c['search_leaks']} of {c['leak_windows']} searched "
              f"windows, {c['leak_census_rows']} searchLeak rows, {c['census_caps']} census truncations")
    for b in bad:
        print(f"verify: {b}", file=sys.stderr)
    if bad:
        raise SystemExit(1)
    print(f"verify: {a.runs}: the manifest's {'plain' if a.plain else 'searched'} arm")


def _cmd_manifest(a) -> None:
    new = build_manifest(a)
    if a.tranche in PRODUCTION:
        # a production stage plays exactly its recipe; only a smoke is free to play elsewhere
        if not a.frozen:
            raise SystemExit(f"manifest: stage {a.tranche} is checked against the arm file: pass --frozen")
        bad = recipe_problems(new, a.frozen)
    elif a.tranche == "smoke":
        bad = frozen_problems(new, a.frozen) if a.frozen else []
    else:
        bad = [f"stage {a.tranche} is neither a production stage {sorted(PRODUCTION)} nor smoke"]
    if bad:
        raise SystemExit(f"manifest: stage {a.tranche} ({a.role}) is not its recipe: " + "; ".join(bad))
    out = Path(a.out)
    if out.exists():
        old = json.loads(out.read_text())
        if diff := [k for k in IDENTITY_KEYS if old.get(k) != new.get(k)]:
            raise SystemExit(f"manifest: {out} names another stage ({', '.join(diff)} differ); "
                             "relaunch with the same identity or into a new directory")
        print(f"manifest: {out} matches")
        return
    write_json(out, new)
    print(f"manifest: wrote {out}")


def _cmd_decks(a) -> None:
    from anvil.pool import forge_user_decks, verify_installed_decks

    names = sorted({d for line in Path(a.pairs).read_text().splitlines() if line.strip() for d in line.split()})
    if a.source_dir is None:
        bad = verify_installed_decks(names)
    else:
        # a deck installed under its whole identifier (a subdirectory of the deck store) against its source copy
        bad = []
        for name in names:
            src, inst = a.source_dir / Path(name).name, forge_user_decks() / name
            if not src.is_file():
                bad.append(f"{name}: no source copy in {a.source_dir}")
            elif not inst.is_file():
                bad.append(f"{name}: not installed in {forge_user_decks()}")
            elif sha256(src) != sha256(inst):
                bad.append(f"{name}: the installed copy differs from its source")
    for b in bad:
        print(f"decks: {b}", file=sys.stderr)
    if bad:
        raise SystemExit(1)
    print(f"decks: the {len(names)} decks of {a.pairs} are installed as "
          + ("the pool built them" if a.source_dir is None else f"their copies in {a.source_dir}"))


def _cmd_doses(a) -> None:
    tsha = sha256(a.teacher_ckpt)
    if tsha != pilot_seeds()["teacher"]["sha256"]:
        raise SystemExit(f"doses: {a.teacher_ckpt} is not the frozen teacher")
    lift = lift_state(a.gen, a.t2, a.teacher_ckpt)
    if lift["state"] != "confirmed":
        raise SystemExit(f"doses: the lift reads {lift['state']}: nothing is fitted")
    out = fit_doses(a.fit, tsha, lift["searched"])
    for tag in out["order"]:
        d = out["doses"][tag]
        print(f"dropped {tag} {d['dropped']}" if "dropped" in d else f"read {tag} {d['ckpt']}")
    write_json(a.out, out)


def _cmd_shakedown_check(a) -> None:
    doses = _load(a.doses, "shakedown")
    out = shakedown_outcomes(a.shake, doses, a.teacher_ckpt)
    for tag in doses["order"]:
        o = out["doses"][tag]
        rest = doses["doses"][tag]["ckpt"] if o["outcome"] == "go" else o["reason"]
        print(f"{o['outcome']} {tag} {rest}")


# the files that stand on the decision: withdrawn before it is recomputed, so a refusal leaves none standing
DECISION_FILES = ("lines.json", "final.json", "precon.paired.json")


def _cmd_decide(a) -> None:
    paths = {"lines": a.reads / "lines.json", "final": a.reads / "final.json"}
    if a.check:
        lines, final = decide(a.reads, a.shake, a.fit, a.teacher_ckpt, a.gen, a.t2)
        for k, obj in (("lines", lines), ("final", final)):
            if not paths[k].is_file() or json.loads(paths[k].read_text()) != _clean(obj):
                raise SystemExit(f"decide: {paths[k]} is not the decision as it recomputes from its evidence")
        print(f"decide: {paths['final']} stands: {final['verdict']}")
        return
    for f in DECISION_FILES:
        (a.reads / f).unlink(missing_ok=True)
    lines, final = decide(a.reads, a.shake, a.fit, a.teacher_ckpt, a.gen, a.t2)
    write_json(paths["lines"], lines)
    write_json(paths["final"], final)
    print(f"lines: {lines['verdict']}: {lines['say']}")
    if lines.get("better") is not None:
        print(f"better-reading dose {lines['better']} ({lines['better_pp']:+.2f}pp); head to head "
              f"{'due' if lines['h2h'] else 'not due'}")
    print(f"final: {final['verdict']}: {final['say']}; precon {'runs' if final['precon'] else 'does not run'}")


def _cmd_double_mark(a) -> None:
    """The one doubling's record, bound to the lines as they recompute: written once, before any doubling game,
    when the lines read unclear with this dose the better; on every later launch checked to still hold."""
    lines = decide_lines(a.reads, a.shake, a.fit, a.teacher_ckpt, a.gen, a.t2)
    path = a.reads / DOUBLING_RECORD
    if path.exists():
        doubling_record(a.reads, lines, a.tag)
        print(f"double: {path} stands: {a.tag} on the lines it was chosen on")
        return
    if found := doubling_evidence(a.reads):
        raise SystemExit(f"double: doubling evidence stands with no record ({', '.join(found)}): move it aside")
    if lines["verdict"] != "unclear" or lines.get("better") != a.tag:
        raise SystemExit(f"double: the lines read {lines['verdict']} with {lines.get('better')} the better dose; "
                         f"{a.tag} is not eligible for the one doubling")
    write_json(path, {"tag": a.tag, "lines_sha256": canonical_digest(lines), "lines_verdict": lines["verdict"],
                      "written": datetime.datetime.now().isoformat(timespec="seconds")})
    print(f"double: {a.tag} chosen on lines {canonical_digest(lines)[:12]}")


def _cmd_done_digests(a) -> None:
    got = done_digests(a.dir)
    print(f"done: {a.dir / 'DONE'} holds for {len(got)} files")


def _extension_want(a) -> dict:
    """The record of an extended table: the source and output by content, and the pool manifest and the
    embedding table the output's config names (scripts/m13_precon_table.py), each by content."""
    import torch

    ext = a.out_dir / f"ckpt-{a.version}-idnull.pt"
    cfg = (torch.load(ext, map_location="cpu", weights_only=False) or {}).get("config") or {}
    pool, stem = cfg.get("pool_manifest"), cfg.get("embed")
    if not pool or not stem:
        raise SystemExit(f"precon: {ext}'s config names no pool manifest or embedding table")
    if _real(pool) != _real(a.out_dir / f"pool-{a.version}.json"):
        raise SystemExit(f"precon: {ext} names the pool manifest {pool}, not the table's own")
    files = [Path(stem + suf) for suf in (".json", ".safetensors")]
    if not Path(pool).is_file() or not all(f.is_file() for f in files):
        raise SystemExit(f"precon: the pool manifest or embedding table {ext} names is not there")
    return {"source": str(a.source), "source_sha256": sha256(a.source), "output": str(ext),
            "output_sha256": sha256(ext), "version": a.version, "names": str(a.names),
            "names_sha256": sha256(a.names), "script_sha256": sha256(Path(__file__).resolve().parent / "m13_precon_table.py"),
            "pool_manifest": {"path": _real(pool), "sha256": sha256(Path(pool))},
            "embedding": {"stem": _real(stem), "sha256": {f.name: sha256(f) for f in files}}}


def _cmd_extension_mark(a) -> None:
    write_json(a.out_dir / "extension.json", _extension_want(a))


def _cmd_extension_check(a) -> None:
    # exit 0 bound, 2 no record, 1 a record of another source or output
    if not (a.out_dir / "extension.json").exists():
        raise SystemExit(2)
    precon_extension(a.out_dir, a.source, a.version, a.names)


def _cmd_precon(a) -> None:
    # the decision recomputed from its evidence, never read from a file a stage wrote
    lines, final = decide(a.reads, a.shake, a.fit, a.teacher_ckpt, a.gen, a.t2)
    a_runs, b_runs = precon_runs(a.reads, final, lines["doses"], a.teacher_ckpt)
    t = paired_table([Path(r) for r in a_runs], [Path(r) for r in b_runs], [pilot_seeds()["precon"]["seed_base"]])
    print(f"## {final['dose']} minus iter-405 on held-out precons")
    print(f"pooled: {fmt(t['pooled'])}")
    write_json(a.out, t)


def _cmd_done_mark(a) -> None:
    done_mark(a.key, a.manifest, a.ckpt, a.name, a.role, [r for r in a.runs.split(",") if r], a.verify)


def _cmd_done_check(a) -> None:
    # exit 0 done, 2 not done; a marker that does not bind exits 1 (SystemExit with its message)
    if not done_check(a.key, a.manifest, a.ckpt, a.name, a.role):
        raise SystemExit(2)


def main() -> None:
    a = _parser().parse_args()
    {"paired": _cmd_paired, "h2h": _cmd_h2h, "recall": _cmd_recall, "shakedown": _cmd_shakedown,
     "verify": _cmd_verify, "manifest": _cmd_manifest, "decks": _cmd_decks, "done-mark": _cmd_done_mark,
     "done-check": _cmd_done_check, "doses": _cmd_doses, "shakedown-check": _cmd_shakedown_check,
     "decide": _cmd_decide, "double-mark": _cmd_double_mark, "done-digests": _cmd_done_digests, "extension-mark": _cmd_extension_mark,
     "extension-check": _cmd_extension_check, "precon": _cmd_precon}[a.cmd](a)


if __name__ == "__main__":
    main()
