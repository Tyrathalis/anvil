"""An arm's closeout packet from its record and its run artifacts (a utility; docs/data/README.md).

Reads docs/data/arms/<arm>.yaml (the arm's pre-registered reads and rules), recomputes every read from the
runs' games.jsonl, writes one record per read to docs/data/reads/<id>.json, evaluates every rule, and writes
docs/generated/arms/<arm>.md: the reads, each rule's outcome, the battery's anomalies and the in-loop table.

A paired read prints two counts: the arm's scored games, which its score is taken on, and the pairs, which its
difference is taken on (a game scored on both sides). A game the harness skipped is in no `games.jsonl`; it is
read from the run's `skips.json` and named under the table, for a paired read's two sides and for a head to
head's two seat runs. A rule is tested on the unrounded statistic.

A rule that is TRIGGERED and has no resolution (acted or waived) in the arm's file makes the exit code 3, so a close cannot pass it
by silence. A read whose runs are not on disk is reported as MISSING and its rules as NOT READ.

Usage:
  uv run python scripts/arm_close_report.py --arm m13-control2
  uv run python scripts/arm_close_report.py --arm m13-control2 --check   # write nothing; exit 3 on an open rule
  uv run python scripts/arm_close_report.py --arm m13-control2 --dry-run # the same, and print the packet
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import re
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
# a read's seat arm is <name>arm-s<seat>-<stamp>; scripts/final_read.py writes its battery to <name>-analysis
ARM_DIR = re.compile(r"^(?P<name>.+)arm-s\d+-\d{8}-\d{6}$")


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


def skipped_games(run_dir: Path) -> list[int]:
    """The games the harness gave up on (each killed its worker twice), from the run's skips.json."""
    path = run_dir / "skips.json"
    return sorted(json.loads(path.read_text())["indices"]) if path.exists() else []


def paired_read(spec: dict) -> dict | None:
    a_dirs, b_dirs = [REPO / p for p in spec["a"]], [REPO / p for p in spec["b"]]
    # a read not yet run has no directories
    if not a_dirs or not b_dirs or not all((d / "games.jsonl").exists() for d in a_dirs + b_dirs):
        return None
    diffs, a_all, kinds_a, meta, skipped = [], [], Counter(), {}, {}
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
        for side, d in (("a", ad), ("b", bd)):
            if got := skipped_games(d):
                skipped.setdefault(side, {})[d.name] = got
    score = sum(a_all) / len(a_all)
    delta, se = _paired(diffs)
    if se == 0:
        raise SystemExit(f"{spec['id']}: the paired differences have no variance, so the read has no t")
    return {
        "n_scored": len(a_all), "score": round(score, 4),
        "se": round(math.sqrt(score * (1 - score) / len(a_all)), 4),
        "paired_n": len(diffs), "paired_delta": round(delta, 4), "paired_se": round(se, 4),
        "t": round(delta / se, 2), "caps": kinds_a[CAP], "voids": kinds_a[VOID],
        "scoring_rule": "win 1, rules draw 0.5, cap 0, void out", "source": spec["a"], **meta,
        # a read with no skipped game carries no key
        **({"skipped": skipped} if skipped else {}),
        "_delta": delta, "_t": delta / se,
    }


def h2h_read(spec: dict) -> dict | None:
    report = REPO / spec["report"]
    if not report.exists():
        return None
    j = json.loads(report.read_text())
    # the report's arm_dirs: the run with the read's checkpoint in seat 0, and the one with it in seat 1
    skipped = {}
    for seat, d in sorted((j.get("arm_dirs") or {}).items()):
        if got := skipped_games(REPO / d):
            skipped[f"s{seat}"] = {Path(d).name: got}
    return {
        "n_scored": j["games_scored"], "score": round(j["a_score"], 4), "se": round(j["se"], 4),
        "paired_delta": round(j["a_score"] - 0.5, 4), "paired_se": round(j["se"], 4), "t": round(j["t_vs_half"], 2),
        "caps": j.get("draws"), "voids": j.get("crashes", 0) + j.get("yield_voided", 0),
        "scoring_rule": "win 1, draw or cap 0.5, void out", "seed_base": j.get("seed_base"),
        "source": [spec["report"]],
        **({"skipped": skipped} if skipped else {}),
        "_delta": j["a_score"] - 0.5, "_t": j["t_vs_half"],
    }


def rule_outcome(rule: dict, read: dict | None, waivers: dict, exact: tuple[float, float] | None = None) -> tuple[str, str]:
    """A rule's outcome and the test as printed. `exact` is the read's unrounded paired difference and t; the
    rule is tested on them, and on the record's rounded figures only where a caller has none."""
    if read is None:
        return "NOT READ", ""
    name = "t" if rule["stat"] == "t" else "the paired difference in points"
    delta, t = exact if exact is not None else (read["paired_delta"], read["t"])
    v = t if rule["stat"] == "t" else delta * 100
    x = abs(v) if rule.get("abs") else v
    lo, hi = rule.get("min", -math.inf), rule.get("max", math.inf)
    # two decimals, unless they would print the statistic as equal to a bound it is not equal to
    nd = 4 if any(round(x, 2) == round(b, 2) and x != b for b in (lo, hi) if math.isfinite(b)) else 2
    test = f"|{name}| = {x:.{nd}f}" if rule.get("abs") else f"{name} = {x:+.{nd}f}"
    if not lo <= x < hi:
        return "not triggered", test
    if rule["id"] in waivers:
        w = waivers[rule["id"]]
        return w["action"].upper(), f"{test}; {w['action']} ({w['by']}, {w['date']}): {w['note']}"
    return "TRIGGERED", test


def analysis_sources(loop: str | None, specs: list[dict]) -> list[tuple[Path, str | None, list[str]]]:
    """Every battery report the arm should have: (path under the repo, read name, the read's run directories).
    The loop's comes first, with no read name. Then one for each read that scripts/final_read.py ran, found
    from the names of the read's own run directories (side a)."""
    out: list[tuple[Path, str | None, list[str]]] = [(Path("data/training") / loop / "analysis/analysis.md", None, [])] if loop else []
    by_name: dict[tuple[Path, str], list[str]] = {}
    for spec in specs:
        for d in spec.get("a") or []:
            m = ARM_DIR.match(Path(d).name)
            if m and d not in by_name.setdefault((Path(d).parent, m["name"]), []):
                by_name[(Path(d).parent, m["name"])].append(d)
    return out + [(parent / f"{name}-analysis" / "analysis.md", name, dirs) for (parent, name), dirs in by_name.items()]


def analysis_is_of(rel: Path, name: str, dirs: list[str]) -> str:
    """Why the battery report at `rel` is not shown to be of these runs, or "" when it is. The directory is
    named for the read and a later read of the same name writes over it; the read's own report, written beside
    it by the same launch, names the runs the battery read."""
    report = REPO / rel.parent.parent / f"{name}-arms-report.json"
    if not report.exists():
        return f"no `{report.name}` beside it names its runs"
    runs = json.loads(report.read_text()).get(name, {}).get("runs", [])
    if sorted(runs) != sorted(dirs):
        return f"`{report.name}` names other runs ({', '.join(Path(r).name for r in runs) or 'none'})"
    return ""


def battery_anomalies(loop: str | None, specs: list[dict]) -> list[str]:
    """The anomalies of each battery report, one block per file. A file that is missing, one that is another
    read's, one older than its read's report, one with no ANOMALIES section and one that reports none each
    print their own line."""
    out = []
    for rel, name, dirs in analysis_sources(loop, specs):
        if not (REPO / rel).exists():
            out += [f"`{rel}`: no analysis file on disk.", ""]
            continue
        if name is not None and (why := analysis_is_of(rel, name, dirs)):
            out += [f"`{rel}`: not read, because it is not shown to be this read's: {why}.", ""]
            continue
        # scripts/final_read.py writes the read's report and then the battery, and a battery that fails leaves the
        # file of an earlier read of the same name in place
        if name is not None and (REPO / rel).stat().st_mtime < (REPO / rel.parent.parent / f"{name}-arms-report.json").stat().st_mtime:
            out += [f"`{rel}`: not read, because it is older than the read's report.", ""]
            continue
        found, on, seen = [], False, False
        for line in (REPO / rel).read_text().splitlines():
            if line.startswith("## "):
                on = line.strip() == "## ANOMALIES"
                seen = seen or on
            elif on and line.startswith("- "):
                found.append(line)
        if not seen:
            out += [f"`{rel}`: the file has no ANOMALIES section.", ""]
        elif not found or [f.strip().lower() for f in found] == ["- none"]:
            out += [f"`{rel}`: no anomalies reported.", ""]
        else:
            out += [f"`{rel}`:", "", *found, ""]
    return out[:-1] if out else ["(the arm has no battery report: no loop, and no read that scripts/final_read.py ran)"]


def record_date(old: dict, got: dict, today: str) -> str:
    """The date of a read's record: the day a figure in it last changed. It stays when the record on file equals
    the new one, and when the two differ only in that the new one has `skipped` and the old had no such key."""
    if not old:
        return today
    new = {k: v for k, v in got.items() if k != "date" and (k != "skipped" or "skipped" in old)}
    return old.get("date", today) if new == {k: v for k, v in old.items() if k != "date"} else today


def skipped_lines(specs: list[dict], reads: dict[str, dict | None]) -> list[str]:
    """One line per read that lost a game to a skip, naming the run, the side or seat and the game indices."""
    sides = {"a": "", "b": " (the reference side)", "s0": " (the checkpoint in seat 0)", "s1": " (the checkpoint in seat 1)"}
    out = []
    for spec in specs:
        for side, runs in ((reads[spec["id"]] or {}).get("skipped") or {}).items():
            for run, idx in runs.items():
                where = sides[side]
                out.append(f"- `{spec['id']}`: `{run}`{where} skipped game{'s' if len(idx) > 1 else ''} "
                           f"{', '.join(map(str, idx))}")
    if not out:
        return []
    return ["", "A skipped game killed its worker twice and was left out. It is in no `games.jsonl`, so no column "
            "but the last counts it. That column counts the arm's own runs: side a of a paired read, both seat runs of "
            "a head to head.", "", *out]


def main() -> None:
    ap = argparse.ArgumentParser(description="an arm's closeout packet from its record and its run artifacts")
    ap.add_argument("--arm", required=True)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 3 if a triggered rule has no resolution")
    ap.add_argument("--dry-run", action="store_true", help="as --check, and print the packet a full run would write")
    a = ap.parse_args()
    a.check = a.check or a.dry_run
    arm = load_arm(a.arm)
    waivers = {w["rule"]: w for w in arm.get("resolutions") or []}
    today = datetime.date.today().isoformat()

    reads: dict[str, dict | None] = {}
    exact: dict[str, tuple[float, float]] = {}
    for spec in arm["reads"]:
        got = paired_read(spec) if spec["kind"] == "paired" else h2h_read(spec)
        if got is not None:
            exact[spec["id"]] = (got.pop("_delta"), got.pop("_t"))
            got = {"id": spec["id"], "arm": arm["arm"], "kind": spec["kind"], "ckpt": spec["ckpt"], "ref": spec["ref"],
                   "opponent": spec.get("opponent"), "note": spec.get("note"), **got,
                   "generated_by": "scripts/arm_close_report.py"}
            if not a.check:
                out = REPO / "docs/data/reads" / f"{spec['id']}.json"
                old = json.loads(out.read_text()) if out.exists() else {}
                got["date"] = record_date(old, got, today)
                out.write_text(json.dumps(got, indent=1) + "\n")
        reads[spec["id"]] = got

    lines = [
        f"<!-- GENERATED by scripts/arm_close_report.py from docs/data/arms/{arm['arm']}.yaml. Do not edit. -->",
        f"# Closeout packet: {arm['arm']}", "",
        f"Decision record: {arm['adr']}. Verdict checkpoint: `{arm.get('verdict_ckpt', '')}`. "
        "Differences are in points with one standard error.", "",
        "## Reads", "",
        "| read | checkpoint | against | score | difference | t | scored | pairs | caps | void | skipped |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for spec in arm["reads"]:
        r = reads[spec["id"]]
        if r is None:
            lines.append(f"| `{spec['id']}` | `{spec['ckpt']}` | `{spec['ref']}` | MISSING | | | | | | | |")
            continue
        note = f" ({r['note']})" if r.get("note") else ""
        # a head to head has one count: its score and its distance from a half are on the same games
        pairs = r["paired_n"] if spec["kind"] == "paired" else ""
        # the arm's own runs: side a of a paired read, both seat runs of a head to head
        n_skip = sum(len(v) for side, runs in r.get("skipped", {}).items() if side != "b" for v in runs.values())
        lines.append(
            f"| `{r['id']}`{note} | `{r['ckpt']}` | `{r['ref']}`{', ' + r['opponent'] if r.get('opponent') else ''} "
            f"| {r['score']:.4f} ± {r['se']:.4f} | {100 * r['paired_delta']:+.2f} ± {100 * r['paired_se']:.2f} "
            f"| {r['t']:+.2f} | {r['n_scored']} | {pairs} | {r['caps']} | {r['voids']} | {n_skip} |"
        )
    lines += skipped_lines(arm["reads"], reads)
    lines += ["", "## Pre-registered rules", "", "| rule | source | outcome | test | if triggered |", "|---|---|---|---|---|"]
    open_rules = []
    for rule in arm["rules"]:
        outcome, test = rule_outcome(rule, reads[rule["read"]], waivers, exact.get(rule["read"]))
        if outcome == "TRIGGERED":
            open_rules.append(rule["id"])
        lo, hi = rule.get("min"), rule.get("max")
        band = " and ".join(x for x in (f"≥ {lo}" if lo is not None else "", f"< {hi}" if hi is not None else "") if x)
        lines.append(f"| `{rule['id']}` on `{rule['read']}` ({band}) | {rule['source']} | **{outcome}** | {test} | {rule['then']} |")
    lines += ["", "A TRIGGERED rule gets a resolution in the arm's file (acted or waived, by whom and why) before the close is written.", "",
              "## The battery's anomalies", ""] + battery_anomalies(arm.get("loop"), arm["reads"])
    if arm.get("loop") and (REPO / "data/training" / arm["loop"]).exists():
        table = subprocess.run([sys.executable, str(REPO / "scripts/inloop_reads.py"), "--name", arm["loop"]],
                               capture_output=True, text=True, check=False).stdout
        lines += ["", "## In-loop reads", ""] + [ln for ln in table.splitlines() if not ln.startswith("# ")]
    text = "\n".join(lines) + "\n"
    if not a.check:
        out = REPO / "docs/generated/arms" / f"{arm['arm']}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    if not a.check or a.dry_run:
        print(text, end="")
    if open_rules:
        print(f"OPEN: triggered with no resolution: {', '.join(open_rules)}", file=sys.stderr)
        raise SystemExit(3)


if __name__ == "__main__":
    main()
