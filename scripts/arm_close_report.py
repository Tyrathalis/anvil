"""An arm's closeout packet from its record and its run artifacts (a utility; docs/data/README.md).

Reads docs/data/arms/<arm>.yaml (the arm's pre-registered reads and rules), recomputes every read from the
runs' games.jsonl, writes one record per read to docs/data/reads/<id>.json, evaluates every rule, and writes
docs/generated/arms/<arm>.md: the reads, each rule's outcome, the battery's anomalies and the in-loop table.

A rule that is TRIGGERED and has no resolution (acted or waived) in the arm's file makes the exit code 3, so a close cannot pass it
by silence. A read whose runs are not on disk is reported as MISSING and its rules as NOT READ.

Usage:
  uv run python scripts/arm_close_report.py --arm m13-control2
  uv run python scripts/arm_close_report.py --arm m13-control2 --check   # write nothing; exit 3 on an open rule
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paired_arms import CAP, VOID, _paired, _scores  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
ARM_KEYS = {"arm", "loop", "adr", "verdict_ckpt", "reference_ckpt", "reads", "rules", "resolutions"}
READ_KEYS = {"id", "kind", "ckpt", "opponent", "a", "b", "ref", "report", "note"}
RULE_KEYS = {"id", "source", "read", "stat", "abs", "min", "max", "then"}
RESOLUTION_KEYS = {"rule", "action", "by", "date", "note"}
SEED_KEYS = ("seed_base", "pairs_sha256", "n_pairs", "games_per_pair")


def check_keys(what: str, row: dict, allowed: set[str], required: set[str]) -> None:
    extra, missing = set(row) - allowed, required - set(row)
    if extra or missing:
        raise SystemExit(f"{what}: unknown keys {sorted(extra)}, missing keys {sorted(missing)}")


def load_arm(name: str) -> dict:
    arm = yaml.safe_load((REPO / "docs/data/arms" / f"{name}.yaml").read_text())
    check_keys(f"arm {name}", arm, ARM_KEYS, {"arm", "adr", "reads", "rules"})
    ids = set()
    for r in arm["reads"]:
        check_keys(f"read {r.get('id')}", r, READ_KEYS, {"id", "kind", "ckpt", "ref"})
        if r["kind"] not in ("paired", "h2h"):
            raise SystemExit(f"read {r['id']}: kind is paired or h2h")
        ids.add(r["id"])
    for rule in arm["rules"]:
        check_keys(f"rule {rule.get('id')}", rule, RULE_KEYS, {"id", "source", "read", "stat", "then"})
        if rule["read"] not in ids:
            raise SystemExit(f"rule {rule['id']}: no read {rule['read']}")
        if rule["stat"] not in ("t", "delta_pp") or ("min" not in rule and "max" not in rule):
            raise SystemExit(f"rule {rule['id']}: stat is t or delta_pp, with min, max or both")
    for w in arm.get("resolutions") or []:
        check_keys(f"resolution of {w.get('rule')}", w, RESOLUTION_KEYS, RESOLUTION_KEYS)
        if w["action"] not in ("acted", "waived"):
            raise SystemExit(f"resolution of {w['rule']}: action is acted or waived")
    return arm


def paired_read(spec: dict) -> dict | None:
    a_dirs, b_dirs = [REPO / p for p in spec["a"]], [REPO / p for p in spec["b"]]
    # a read not yet run has no directories
    if not a_dirs or not b_dirs or not all((d / "games.jsonl").exists() for d in a_dirs + b_dirs):
        return None
    diffs, a_all, kinds_a, meta = [], [], Counter(), {}
    for ad, bd in zip(a_dirs, b_dirs, strict=True):
        aw, _ah, ka = _scores(ad)
        bw, _bh, _kb = _scores(bd)
        ra, rb = json.loads((ad / "run.json").read_text()), json.loads((bd / "run.json").read_text())
        for key in SEED_KEYS:
            if ra.get(key) != rb.get(key):
                raise SystemExit(f"{spec['id']}: {ad.name} and {bd.name} differ in {key}; not paired")
        meta = {"seed_base": int(ra["seed_base"]), "fork_commit": ra.get("fork_commit", "")[:10]}
        kinds_a += Counter(ka.values())
        a_all += list(aw.values())
        diffs += [aw[i] - bw[i] for i in sorted(set(aw) & set(bw))]
    score = sum(a_all) / len(a_all)
    delta, se = _paired(diffs)
    return {
        "n_scored": len(a_all), "score": round(score, 4),
        "se": round(math.sqrt(score * (1 - score) / len(a_all)), 4),
        "paired_n": len(diffs), "paired_delta": round(delta, 4), "paired_se": round(se, 4),
        "t": round(delta / se, 2), "caps": kinds_a[CAP], "voids": kinds_a[VOID],
        "scoring_rule": "win 1, rules draw 0.5, cap 0, void out", "source": spec["a"], **meta,
    }


def h2h_read(spec: dict) -> dict | None:
    report = REPO / spec["report"]
    if not report.exists():
        return None
    j = json.loads(report.read_text())
    return {
        "n_scored": j["games_scored"], "score": round(j["a_score"], 4), "se": round(j["se"], 4),
        "paired_delta": round(j["a_score"] - 0.5, 4), "paired_se": round(j["se"], 4), "t": round(j["t_vs_half"], 2),
        "caps": j.get("draws"), "voids": j.get("crashes", 0) + j.get("yield_voided", 0),
        "scoring_rule": "win 1, draw or cap 0.5, void out", "seed_base": j.get("seed_base"),
        "source": [spec["report"]],
    }


def rule_outcome(rule: dict, read: dict | None, waivers: dict) -> tuple[str, str]:
    if read is None:
        return "NOT READ", ""
    name = "t" if rule["stat"] == "t" else "the paired difference in points"
    v = read["t"] if rule["stat"] == "t" else read["paired_delta"] * 100
    x = abs(v) if rule.get("abs") else v
    lo, hi = rule.get("min", -math.inf), rule.get("max", math.inf)
    test = f"|{name}| = {x:.2f}" if rule.get("abs") else f"{name} = {x:+.2f}"
    if not lo <= x < hi:
        return "not triggered", test
    if rule["id"] in waivers:
        w = waivers[rule["id"]]
        return w["action"].upper(), f"{test}; {w['action']} ({w['by']}, {w['date']}): {w['note']}"
    return "TRIGGERED", test


def battery_anomalies(loop: str | None) -> list[str]:
    path = REPO / "data/training" / (loop or "") / "analysis/analysis.md"
    if not loop or not path.exists():
        return ["(no analysis.md on disk)"]
    out, on = [], False
    for line in path.read_text().splitlines():
        if line.startswith("## "):
            on = line.strip() == "## ANOMALIES"
        elif on and line.startswith("- "):
            out.append(line)
    return out or ["- none"]


def main() -> None:
    ap = argparse.ArgumentParser(description="an arm's closeout packet from its record and its run artifacts")
    ap.add_argument("--arm", required=True)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 3 if a triggered rule has no resolution")
    a = ap.parse_args()
    arm = load_arm(a.arm)
    waivers = {w["rule"]: w for w in arm.get("resolutions") or []}
    today = datetime.date.today().isoformat()

    reads: dict[str, dict | None] = {}
    for spec in arm["reads"]:
        got = paired_read(spec) if spec["kind"] == "paired" else h2h_read(spec)
        if got is not None:
            got = {"id": spec["id"], "arm": arm["arm"], "kind": spec["kind"], "ckpt": spec["ckpt"], "ref": spec["ref"],
                   "opponent": spec.get("opponent"), "note": spec.get("note"), **got,
                   "generated_by": "scripts/arm_close_report.py"}
            if not a.check:
                out = REPO / "docs/data/reads" / f"{spec['id']}.json"
                old = json.loads(out.read_text()) if out.exists() else {}
                got["date"] = old.get("date", today) if {**old, "date": 0} == {**got, "date": 0} else today
                out.write_text(json.dumps(got, indent=1) + "\n")
        reads[spec["id"]] = got

    lines = [
        f"<!-- GENERATED by scripts/arm_close_report.py from docs/data/arms/{arm['arm']}.yaml. Do not edit. -->",
        f"# Closeout packet: {arm['arm']}", "",
        f"Decision record: {arm['adr']}. Verdict checkpoint: `{arm.get('verdict_ckpt', '')}`. "
        "Differences are in points with one standard error.", "",
        "## Reads", "",
        "| read | checkpoint | against | score | difference | t | games | caps | void |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for spec in arm["reads"]:
        r = reads[spec["id"]]
        if r is None:
            lines.append(f"| `{spec['id']}` | `{spec['ckpt']}` | `{spec['ref']}` | MISSING | | | | | |")
            continue
        note = f" ({r['note']})" if r.get("note") else ""
        lines.append(
            f"| `{r['id']}`{note} | `{r['ckpt']}` | `{r['ref']}`{', ' + r['opponent'] if r.get('opponent') else ''} "
            f"| {r['score']:.4f} ± {r['se']:.4f} | {100 * r['paired_delta']:+.2f} ± {100 * r['paired_se']:.2f} "
            f"| {r['t']:+.2f} | {r['n_scored']} | {r['caps']} | {r['voids']} |"
        )
    lines += ["", "## Pre-registered rules", "", "| rule | source | outcome | test | if triggered |", "|---|---|---|---|---|"]
    open_rules = []
    for rule in arm["rules"]:
        outcome, test = rule_outcome(rule, reads[rule["read"]], waivers)
        if outcome == "TRIGGERED":
            open_rules.append(rule["id"])
        lo, hi = rule.get("min"), rule.get("max")
        band = " and ".join(x for x in (f"≥ {lo}" if lo is not None else "", f"< {hi}" if hi is not None else "") if x)
        lines.append(f"| `{rule['id']}` on `{rule['read']}` ({band}) | {rule['source']} | **{outcome}** | {test} | {rule['then']} |")
    lines += ["", "A TRIGGERED rule gets a resolution in the arm's file (acted or waived, by whom and why) before the close is written.", "",
              "## The battery's anomalies", ""] + battery_anomalies(arm.get("loop"))
    if arm.get("loop") and (REPO / "data/training" / arm["loop"]).exists():
        table = subprocess.run([sys.executable, str(REPO / "scripts/inloop_reads.py"), "--name", arm["loop"]],
                               capture_output=True, text=True, check=False).stdout
        lines += ["", "## In-loop reads", ""] + [ln for ln in table.splitlines() if not ln.startswith("# ")]
    text = "\n".join(lines) + "\n"
    if not a.check:
        out = REPO / "docs/generated/arms" / f"{arm['arm']}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        print(text, end="")
    if open_rules:
        print(f"OPEN: triggered with no resolution: {', '.join(open_rules)}", file=sys.stderr)
        raise SystemExit(3)


if __name__ == "__main__":
    main()
