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
  doses      the fit's outcome for each of the plan's two doses (scripts/lookahead_fit_grid.py's
             `selection-T<T>.json` under its `--out`, bound to the grid's finished manifest): the served
             checkpoint, by content, or the dose dropped with the selection's reason. The shakedown and the
             strength reads take their doses from it and from nothing else.
  lines      the strength lines over the doses: each dose's paired file, or the reason it was not read (stopped
             at its shakedown, dropped at the fit's selection); both of the plan's doses are accounted for, and
             with `--doses` and `--bindings` each paired file is bound to the arms of the dose's selected
             checkpoint and the teacher's. Pass, fail or unclear; the better-reading dose; whether the head to
             head runs (+0.3pp or more) and the precon read (on a pass, after the head to head where it runs).
  final      the decision after the lines, one doubling and the head to head, each bound to the lines (their
             doses, their paired files, the doubled read's arms and the head to head's checkpoints): the doubling
             is of the lines' better dose after an unclear verdict, on the two original seed bases and the two
             added ones, and is judged on lines 2 and 3; its decision is the one the precon stage reads.
  h2h        line 5 on a head to head report (scripts/h2h_read.py) checked against the dose and base it should
             be of, by its identity (both checkpoints by content, the schedule, the jar, its arms complete): t
             under -2 suspends a pass; a score at or under one half is said aloud. The matchup-clustered error is
             printed beside the report's own.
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
  decks      the pairs file's decks are installed as the pool built them (anvil.pool.verify_installed_decks).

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
        out["h2h"] = {k: h2h.get(k) for k in ("a_score", "t", "suspends_pass", "at_or_under_half", "say")}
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
    if veto is not None:
        stats["first_veto_pct"] = float(100 * veto)
    if pd is not None and pt is not None:
        stats["pass_gap_pp"] = out["pass_gap_pp"] = float(100 * (pd - pt))
    # incomplete evidence gives no clear verdict: with no stop met, the arm's rules find nothing to read
    out["stats"] = stats if out["verdict"] != "no-read" else {}
    return out


# ---- verify and manifest ----

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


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


ROW_PROBLEMS = (("answer_rows", "search rows carry the answer stage's fields"),
                ("scan_mis_missing", "search rows without option identity (no scan_mis)"),
                ("scan_mis_nonzero", "search rows whose option scan mismatched (scan_mis > 0)"),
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
                # a game that crashes between the leak check and its row's write leaves one window without a row,
                # so a crashed game may add one window; a row the tally does not cover is never allowed
                crashed = sum(1 for g in sc["finished"].values() if g.get("status") not in CRASH_FREE)
                if not rows <= windows <= rows + crashed:
                    bad.append(f"{rd.name}/{wd.name}: the leak tally covers {windows} searched windows, the "
                               f"labels hold {rows} search rows ({crashed} crashed game(s))")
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
        bad += [f"{rd.name}: {k} {got}, not {exp}" for k, (got, exp) in checks.items() if got != exp]
        if on := [f for f in fa if f in ANSWER_FLAGS]:
            bad.append(f"{rd.name}: answer-search flags {on}")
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


def recipe_problems(man: dict, arm_file: Path) -> list[str]:
    """How a production stage's manifest departs from the recipe its stage and role resolve to
    (expected_recipe): every field compared exactly, the teacher by content whatever its path."""
    import yaml

    seeds = yaml.safe_load(arm_file.read_text())["seeds"]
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
    if diff := [k for k in now if now[k] != rec.get(k)]:
        raise SystemExit(f"done: {key.name} was done under another {', '.join(diff)}: move its marker aside or "
                         "use a new directory")
    return True


# ---- the fit's doses, and the decisions bound to them ----

def fit_doses(fit: Path) -> dict:
    """Each of the plan's doses as the fit left it (scripts/lookahead_fit_grid.py under `--out` = `fit`): the
    grid's manifest finished, with one published selection a dose, its file unchanged since (`sha256`); a
    selection that dropped its dose gives the dose dropped, with the selection's reason; one that serves a
    checkpoint names the evaluation it chose, and that evaluation names the checkpoint and its content hash,
    which the file on disk must still have, at the dose's temperature. Any other state refuses."""
    man_path = fit / "manifest.json"
    if not man_path.exists():
        raise SystemExit(f"doses: no grid manifest {man_path}: the fit has not run there")
    man = json.loads(man_path.read_text())
    if man.get("state") != "finished" or not isinstance(man.get("selections"), dict):
        raise SystemExit(f"doses: the grid at {fit} is not finished (state {man.get('state')!r}): no selection stands")
    want = {f"{t:g}": tag for tag, t in PILOT_DOSES.items()}
    if sorted(man["selections"]) != sorted(want):
        raise SystemExit(f"doses: the grid published selections for {sorted(man['selections'])}, the plan's doses "
                         f"are {sorted(want)}")
    out: dict = {"fit": str(fit), "manifest_sha256": sha256(man_path), "order": list(PILOT_DOSES), "doses": {}}
    for t_key, tag in want.items():
        pub = man["selections"][t_key]
        sel_path = fit / f"selection-T{t_key}.json"
        if not sel_path.exists() or Path(pub.get("path", "")).name != sel_path.name or sha256(sel_path) != pub.get("sha256"):
            raise SystemExit(f"doses: {sel_path} is gone or is not the selection the grid published")
        sel = json.loads(sel_path.read_text())
        rec = {"temperature": PILOT_DOSES[tag], "selection": str(sel_path), "selection_sha256": pub["sha256"]}
        if sel.get("dropped"):
            if not str(sel.get("dropped_why") or "").strip():
                raise SystemExit(f"doses: {sel_path} drops {tag} and gives no reason")
            out["doses"][tag] = {**rec, "dropped": sel["dropped_why"]}
            continue
        ch = sel.get("chosen") or {}
        ev_path = Path(ch.get("path") or "")
        if not ev_path.is_file():
            raise SystemExit(f"doses: {sel_path} serves an evaluation {ev_path} that is not on disk")
        ev = json.loads(ev_path.read_text())
        ck = Path(ev.get("ckpt") or "")
        if not ck.is_file() or sha256(ck) != ev.get("ckpt_sha256"):
            raise SystemExit(f"doses: {tag}'s checkpoint {ck} is gone or is not the one its evaluation read")
        if (ev.get("fit") or {}).get("temperature") != PILOT_DOSES[tag] or ch.get("temperature") != PILOT_DOSES[tag]:
            raise SystemExit(f"doses: {sel_path}'s checkpoint is not of T {PILOT_DOSES[tag]:g}")
        if not ev.get("step"):
            raise SystemExit(f"doses: {sel_path} serves step zero, the teacher, without dropping {tag}")
        out["doses"][tag] = {**rec, "ckpt": str(ck), "ckpt_sha256": ev["ckpt_sha256"], "step": ev.get("step"),
                             "lr": ch.get("lr"), "evaluation": str(ev_path)}
    return out


def _binding(bindings: Path, key: str) -> dict:
    path = bindings / f"{key}.done.json"
    if not path.exists():
        raise SystemExit(f"bound: no completion record {path}")
    return json.loads(path.read_text())


def bound_runs(bindings: Path, tag: str, bases, ckpt_sha: str) -> list[str]:
    """The runs of `tag`'s reads at `bases` (each `<bindings>/<tag>-<base>.done.json`), each read of the
    checkpoint `ckpt_sha`."""
    runs: list[str] = []
    for b in bases:
        rec = _binding(bindings, f"{tag}-{b}")
        if rec.get("ckpt_sha256") != ckpt_sha:
            raise SystemExit(f"bound: {tag}'s read at {b} is of another checkpoint")
        runs += rec.get("runs") or []
    return runs


def _same_runs(x, y) -> bool:
    return sorted(str(Path(r)) for r in x) == sorted(str(Path(r)) for r in y)


def bind_lines(out: dict, doses: dict, doses_path: Path, files: dict[str, str], bindings: Path) -> None:
    """The lines bound to their evidence: the doses' file, each read dose's paired file and the arms it pairs
    (the dose's selected checkpoint's on side a, the teacher's on side b, at the strength bases)."""
    teacher = {_binding(bindings, f"405-{b}").get("ckpt_sha256") for b in STRENGTH_BASES}
    if len(teacher) != 1:
        raise SystemExit("lines: the teacher's strength reads are of more than one checkpoint")
    out["doses_sha256"] = sha256(doses_path)
    out["teacher_sha256"] = teacher.pop()
    out["paired"] = {}
    for tag, f in files.items():
        d = doses["doses"].get(tag) or {}
        if "ckpt_sha256" not in d:
            raise SystemExit(f"lines: {tag} is read and the fit serves it no checkpoint")
        pj = json.loads(Path(f).read_text())
        a = bound_runs(bindings, tag, STRENGTH_BASES, d["ckpt_sha256"])
        if not out["teacher_sha256"]:
            raise SystemExit("lines: the doses name no teacher checkpoint")
        b = bound_runs(bindings, "405", STRENGTH_BASES, out["teacher_sha256"])
        if not (_same_runs(pj.get("a") or [], a) and _same_runs(pj.get("b") or [], b)):
            raise SystemExit(f"lines: {f} does not pair {tag}'s selected checkpoint's arms with the teacher's")
        out["paired"][tag] = {"path": f, "sha256": sha256(Path(f)), "a": a, "b": b}
    for tag, d in doses["doses"].items():
        if "dropped" in d and (out["not_read"].get(tag) or {}).get("why") != "dropped at the fit's selection":
            raise SystemExit(f"lines: the fit dropped {tag}; the lines do not name it dropped")
        if "dropped" not in d and (out["not_read"].get(tag) or {}).get("why") == "dropped at the fit's selection":
            raise SystemExit(f"lines: the fit serves {tag}; the lines name it dropped")


def lines_problems(lines: dict, doses_path: Path) -> list[str]:
    """How the lines no longer stand on their evidence: the doses' file or a paired file changed since."""
    bad = []
    if "doses_sha256" not in lines:
        return ["the lines are not bound to the fit's doses"]
    if not doses_path.exists() or sha256(doses_path) != lines["doses_sha256"]:
        bad.append(f"{doses_path} changed since the lines were read")
    for tag, rec in (lines.get("paired") or {}).items():
        if not Path(rec["path"]).exists() or sha256(Path(rec["path"])) != rec["sha256"]:
            bad.append(f"{tag}'s paired file {rec['path']} changed since the lines were read")
    return bad


def bind_final(out: dict, lines: dict, doses: dict, doses_path: Path, doubled: dict | None, doubled_dose: str | None,
               h2h: dict | None, bindings: Path) -> None:
    """The decision bound to the lines' evidence: the lines still stand; a doubled read pairs the dose's
    original arms and its doubling arms (the same checkpoint) with the teacher's; line 5 is of the better
    dose's selected checkpoint against the teacher's."""
    if bad := lines_problems(lines, doses_path):
        raise SystemExit("final: " + "; ".join(bad))
    out["lines_doses_sha256"] = lines["doses_sha256"]
    if doubled is not None and doubled_dose is not None:
        orig = lines["paired"][doubled_dose]
        d = doses["doses"][doubled_dose]
        a = orig["a"] + bound_runs(bindings, doubled_dose, DOUBLING_BASES, d["ckpt_sha256"])
        b = orig["b"] + bound_runs(bindings, "405", DOUBLING_BASES, lines["teacher_sha256"])
        if not (_same_runs(doubled.get("a") or [], a) and _same_runs(doubled.get("b") or [], b)):
            raise SystemExit("final: the doubled read does not pair the dose's original and doubling arms with the "
                             "teacher's")
    if h2h is not None:
        d = doses["doses"].get(lines.get("better")) or {}
        if h2h.get("a_sha256") != d.get("ckpt_sha256") or h2h.get("b_sha256") != lines["teacher_sha256"]:
            raise SystemExit("final: the head to head is not of the better dose's selected checkpoint against the "
                             "teacher's")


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
    p.add_argument("--out")
    p = sub.add_parser("lines")
    p.add_argument("--dose", action="append", default=[], metavar="TAG=PAIRED.json|stopped:WHY|dropped:WHY",
                   help="a dose's paired file, or why it was not read; in the order that breaks a tie")
    p.add_argument("--doses", type=Path, help="the fit's doses (lookahead_reads.py doses --out), to bind the lines to")
    p.add_argument("--bindings", type=Path, help="the reads' directory of completion records (<tag>-<base>.done.json)")
    p.add_argument("--out")
    p = sub.add_parser("lines-check")
    p.add_argument("--lines", required=True, type=Path)
    p.add_argument("--doses", required=True, type=Path)
    p = sub.add_parser("final")
    p.add_argument("--lines", required=True)
    p.add_argument("--doubled", help="the doubled read's paired file")
    p.add_argument("--doubled-dose")
    p.add_argument("--h2h", help="line 5's file (lookahead_reads.py h2h --out)")
    p.add_argument("--doses", type=Path, help="the fit's doses, as the lines were bound to")
    p.add_argument("--bindings", type=Path, help="the reads' directory of completion records")
    p.add_argument("--out")
    p = sub.add_parser("h2h")
    p.add_argument("--report", required=True)
    p.add_argument("--dose", required=True, help="the dose's tag")
    p.add_argument("--a", required=True, help="the dose's checkpoint, which must be the report's A")
    p.add_argument("--b", required=True, help="the teacher's checkpoint, which must be the report's B")
    p.add_argument("--seed-base", type=int, default=H2H_BASE)
    p.add_argument("--games", type=int, help="the games a seating the report must have")
    p.add_argument("--pairs", help="the schedule the report must be on")
    p.add_argument("--jar-sha", help="the jar the report's arms must be on")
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


def _cmd_lines(a) -> None:
    doses: dict[str, float] = {}
    not_read: dict[str, dict] = {}
    files = {}
    for spec in a.dose:
        tag, _, val = spec.partition("=")
        if tag in doses or tag in not_read:
            raise SystemExit(f"lines: dose {tag} given twice")
        if val.startswith(("stopped:", "dropped:")):
            why, _, reason = val.partition(":")
            not_read[tag] = {"why": "stopped at its shakedown" if why == "stopped" else "dropped at the fit's selection",
                             "reason": reason or "no reason given"}
            continue
        pj = json.loads(Path(val).read_text())
        if pj.get("line") is None or pj["line"] == "no-read":
            raise SystemExit(f"lines: {val} has no dose line")
        doses[tag] = pj["pooled"]["delta_pp"]
        files[tag] = val
    out = strength_lines(doses, not_read)
    out["paired_files"] = files
    if a.doses or a.bindings:
        if not (a.doses and a.bindings):
            raise SystemExit("lines: --doses and --bindings go together")
        bind_lines(out, json.loads(a.doses.read_text()), a.doses, files, a.bindings)
    print(f"lines: {out['verdict']}: {out['say']}")
    if out.get("better") is not None:
        print(f"better-reading dose {out['better']} ({out['better_pp']:+.2f}pp); head to head "
              f"{'runs' if out['h2h'] else 'does not run'}; precon {'runs' if out['precon'] else 'does not run'}")
    write_json(a.out, out)


def _cmd_h2h(a) -> None:
    rep = json.loads(Path(a.report).read_text())
    want = [("a", a.a), ("b", a.b), ("seed_base", a.seed_base)] + ([("games_per_seat", a.games)] if a.games else [])
    for k, v in want:
        if rep.get(k) != v:
            raise SystemExit(f"h2h: {a.report} has {k} {rep.get(k)}, not {v}: another head to head's report")
    ident = rep.get("identity") or {}
    checks = [("a_sha256", sha256(Path(a.a))), ("b_sha256", sha256(Path(a.b)))]
    checks += [("pairs_sha256", sha256(Path(a.pairs)))] if a.pairs else []
    checks += [("jar_sha256", a.jar_sha)] if a.jar_sha else []
    for k, v in checks:
        if ident.get(k) != v:
            raise SystemExit(f"h2h: {a.report}'s {k} is {ident.get(k)}, not {v}: not this head to head")
    if ident.get("complete") is not True:
        raise SystemExit(f"h2h: {a.report} does not record both arms complete")
    out = {**h2h_line(rep), "dose": a.dose, "report": a.report, "report_sha256": sha256(Path(a.report)),
           "seed_base": rep["seed_base"], "a_sha256": ident["a_sha256"], "b_sha256": ident["b_sha256"]}
    se_m = h2h_matchup_se(rep)
    out["se_matchup"] = se_m
    out["t_matchup"] = (rep["a_score"] - 0.5) / se_m if finite(se_m) and se_m else None
    print(f"line 5: {out['say']}" + (f"; ± {se_m:.4f} by matchup" if finite(se_m) else ""))
    write_json(a.out, out)


def _cmd_recall(a) -> None:
    out = recall_report(_dirs(a.runs), a.bar, a.floor)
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
    from anvil.pool import verify_installed_decks

    names = sorted({d for line in Path(a.pairs).read_text().splitlines() if line.strip() for d in line.split()})
    bad = verify_installed_decks(names)
    for b in bad:
        print(f"decks: {b}", file=sys.stderr)
    if bad:
        raise SystemExit(1)
    print(f"decks: the {len(names)} decks of {a.pairs} are installed as the pool built them")


def _cmd_doses(a) -> None:
    out = fit_doses(a.fit)
    for tag in out["order"]:
        d = out["doses"][tag]
        print(f"dropped {tag} {d['dropped']}" if "dropped" in d else f"read {tag} {d['ckpt']}")
    write_json(a.out, out)


def _cmd_lines_check(a) -> None:
    if bad := lines_problems(json.loads(a.lines.read_text()), a.doses):
        raise SystemExit("lines-check: " + "; ".join(bad))
    print(f"lines-check: {a.lines} stands on {a.doses}")


def _cmd_final(a) -> None:
    lines = json.loads(Path(a.lines).read_text())
    doubled = json.loads(Path(a.doubled).read_text()) if a.doubled else None
    h2h = json.loads(Path(a.h2h).read_text()) if a.h2h else None
    out = final_decision(lines, doubled, a.doubled_dose, h2h)
    if a.doses or a.bindings:
        if not (a.doses and a.bindings):
            raise SystemExit("final: --doses and --bindings go together")
        bind_final(out, lines, json.loads(a.doses.read_text()), a.doses, doubled, a.doubled_dose, h2h, a.bindings)
    print(f"final: {out['verdict']}: {out['say']}; precon {'runs' if out['precon'] else 'does not run'}")
    write_json(a.out, out)


def _cmd_done_mark(a) -> None:
    done_mark(a.key, a.manifest, a.ckpt, a.name, a.role, [r for r in a.runs.split(",") if r], a.verify)


def _cmd_done_check(a) -> None:
    # exit 0 done, 2 not done; a marker that does not bind exits 1 (SystemExit with its message)
    if not done_check(a.key, a.manifest, a.ckpt, a.name, a.role):
        raise SystemExit(2)


def main() -> None:
    a = _parser().parse_args()
    {"paired": _cmd_paired, "lines": _cmd_lines, "h2h": _cmd_h2h, "recall": _cmd_recall,
     "shakedown": _cmd_shakedown, "verify": _cmd_verify, "manifest": _cmd_manifest, "decks": _cmd_decks,
     "final": _cmd_final, "done-mark": _cmd_done_mark, "done-check": _cmd_done_check, "doses": _cmd_doses,
     "lines-check": _cmd_lines_check}[a.cmd](a)


if __name__ == "__main__":
    main()
