"""An arm's closeout packet from its record and its run artifacts (a utility; docs/data/README.md).

Reads docs/data/arms/<arm>.yaml (the arm's pre-registered reads and rules), recomputes every read from the
runs' games.jsonl, writes one record per read to docs/data/reads/<id>.json, evaluates every rule, and writes
docs/generated/arms/<arm>.md: the reads, each rule's outcome, the battery's anomalies and the in-loop table.

A paired read prints two counts: the arm's scored games, which its score is taken on, and the pairs, which its
difference is taken on (a game scored on both sides). A game the harness skipped is in no `games.jsonl`; it is
read from the run's `skips.json` and named under the table, for a paired read's two sides and for a head to
head's two seat runs. A rule is tested on the unrounded statistic.

A paired read may span several seed bases; one that declares them (`seed_bases`) is paired by
paired_arms.validated_pairs, the lookahead pilot's live pairing: one run per (seed base, bridged seat) on each
side, both seats, exactly the declared bases, complete ranges, and each game's seed and ordered decks the same on
both sides. It prints each base apart beside the pooled figure, with the matchup-clustered standard error beside
the by-game one. A read that declares no bases keeps the older positional pairing. A `report` read takes named
statistics (`stats`) from a JSON file a read script wrote (a shakedown's counts, the allocation's recall); its
rules test them by name. A report read's `expect` (and a head to head's) names fields the report must carry
(in its `identity` block, or at its top level), so a stale report at the path is refused. A read with
`omitted: <reason>` was not run on purpose (a conditional read whose condition did not hold); its rules print
OMITTED with the reason.

`--strict` is the close, and it publishes nothing (no read record, no packet) unless it holds nothing and leaves
no rule open. Every read is on file or omitted on purpose with a reason (a MISSING read holds the close, its rules
NOT READ and open; an empty reason holds it). A report or head to head carries an identity (a report's runs and
seed bases, a head to head's checkpoints, schedule and jar by content and its completion), and its `expect` names
every field of it. A paired read that declares its bases names the completion records of its arms
(`verified: {a: [...], b: [...]}`, the drivers' `<stage>.done.json`): each still binds its manifest and its verify
report, the report is of the record's runs, the records' runs are exactly the read's, each side's records are of
one role (`expect`'s `a_role`, `b_role`: searched or plain) and serve one checkpoint (`a_ckpt_sha256`,
`b_ckpt_sha256`). The lookahead pilot's arm (EVIDENCE_ARMS, by its name) is checked against its stages' own
completion evidence (scripts/lookahead_reads.py pilot_applicability): its reads are exactly the registered ones,
each paired read on its registered bases with its completion records named; a read the evidence does not call
for must be omitted and one it calls for must not be; each read is what the evidence says it is (a paired read's
runs side by side, so a reversed lift is refused; a report's identity); and each report is the very file the
decision verified, by sha256. A statistic that is not finite is written as null and its read's
rules are UNREADABLE. A report may name statistics it does not read and why (`stats_unread`), whose rules print
NOT APPLICABLE, only for a shakedown's census rates (UNREAD_OK) on a report whose dose an outcome stop settled;
any other is not honoured, and holds the strict close.

A rule's band is `min <= stat < max`; `min_exclusive` makes the lower bound strict and `max_inclusive` the upper
bound inclusive (a line "at or under one half", "more than 2 points").

A rule that is TRIGGERED and has no resolution (acted or waived) in the arm's file makes the exit code 3, so a close cannot pass it
by silence; so does a rule that is UNREADABLE (its read exists, and the statistic it tests is missing or not
finite). A read whose runs are not on disk is reported as MISSING and its rules as NOT READ.

The arm's `seeds` block, when present, is a mapping of mappings, each with a seed base or bases, a `sha256` that
is 64 hex digits, or a path; a `pairs` file named with its `sha256` must hash to it when it is on disk.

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
from paired_arms import (  # noqa: E402
    CAP,
    VOID,
    _paired,
    _scores,
    clustered_se,
    exact_t,
    matchups_of,
    validated_pairs,
)

REPO = Path(__file__).resolve().parents[1]
ARM_KEYS = {"arm", "loop", "adr", "verdict_ckpt", "reference_ckpt", "seeds", "reads", "rules", "resolutions"}
# the arms whose stages leave their own completion evidence, by the arm's name: the strict close of one reads
# from that evidence which reads are called for and what each must be (scripts/lookahead_reads.py
# pilot_applicability), whatever the arm file says
EVIDENCE_ARMS = ("v2-lookahead-pilot",)
# the statistics a report may leave unread, and only after a stop of the outcomes (capped games, a crash) settled
# it: a shakedown's census rates on an incomplete census (scripts/lookahead_reads.py CENSUS_STATS, OUTCOME_STOPS)
UNREAD_OK = ("first_veto_pct", "pass_gap_pp")
OUTCOME_STOPS = ("capped", "crash")
# the identity a report read of the strict close must carry, by kind
REPORT_IDENTITY = {"report": ("runs|dose", "seed_bases"), "h2h": ("a_sha256", "b_sha256", "pairs_sha256",
                                                                  "jar_sha256", "complete")}
READ_KEYS = {"id", "kind", "ckpt", "opponent", "a", "b", "ref", "report", "note", "seed_bases", "expect", "omitted",
             "verified"}
HEX64 = re.compile(r"[0-9a-f]{64}")
RULE_KEYS = {"id", "source", "read", "stat", "abs", "min", "max", "min_exclusive", "max_inclusive", "then"}
PAIRED_STATS = ("t", "delta_pp")
# keys a record gained after records began: a record on file without one keeps its date when the new one has it
ADDED_KEYS = ("skipped", "seed_bases", "by_base", "paired_se_matchup", "t_matchup")
RESOLUTION_KEYS = {"rule", "action", "by", "date", "note"}
SEED_KEYS = ("seed_base", "pairs_sha256", "n_pairs", "games_per_pair")
# a read's seat arm is <name>arm-s<seat>-<stamp>; scripts/final_read.py writes its battery to <name>-analysis
ARM_DIR = re.compile(r"^(?P<name>.+)arm-s\d+-\d{8}-\d{6}$")


def check_keys(what: str, row: dict, allowed: set[str], required: set[str]) -> None:
    extra, missing = set(row) - allowed, required - set(row)
    if extra or missing:
        raise SystemExit(f"{what}: unknown keys {sorted(extra)}, missing keys {sorted(missing)}")


def check_seeds(name: str, seeds) -> None:
    """The `seeds` block's shape, and each frozen pairs file's hash where the file is on disk."""
    import hashlib

    if not isinstance(seeds, dict):
        raise SystemExit(f"arm {name}: seeds is a mapping")
    for k, v in seeds.items():
        if not isinstance(v, dict):
            if isinstance(v, (str, int)):
                continue  # a flag string or a number recorded beside the entries
            raise SystemExit(f"arm {name}: seeds.{k} is a mapping, a string or a number")
        if "seed_base" in v and not isinstance(v["seed_base"], int):
            raise SystemExit(f"arm {name}: seeds.{k}.seed_base is an integer")
        if "seed_bases" in v and not (isinstance(v["seed_bases"], list) and all(isinstance(b, int) for b in v["seed_bases"])):
            raise SystemExit(f"arm {name}: seeds.{k}.seed_bases is a list of integers")
        if "sha256" in v:
            sha = v["sha256"]
            # one file's hash, or a table's: each of its files' hashes
            vals = list(sha.values()) if isinstance(sha, dict) and sha else [sha]
            if not all(isinstance(x, str) and HEX64.fullmatch(x) for x in vals):
                raise SystemExit(f"arm {name}: seeds.{k}.sha256 is 64 hex digits, or a mapping of files to them")
        if isinstance(v.get("pairs"), str) and isinstance(v.get("sha256"), str) and (REPO / v["pairs"]).exists():
            if hashlib.sha256((REPO / v["pairs"]).read_bytes()).hexdigest() != v["sha256"]:
                raise SystemExit(f"arm {name}: seeds.{k}: {v['pairs']} does not hash to its frozen sha256")


def load_arm(name: str) -> dict:
    arm = yaml.safe_load((REPO / "docs/data/arms" / f"{name}.yaml").read_text())
    check_keys(f"arm {name}", arm, ARM_KEYS, {"arm", "adr", "reads", "rules"})
    if arm["arm"] != name:
        raise SystemExit(f"arm {name}: its file names the arm {arm['arm']!r}")
    if "seeds" in arm:
        check_seeds(name, arm["seeds"])
    kinds = {}
    for r in arm["reads"]:
        check_keys(f"read {r.get('id')}", r, READ_KEYS, {"id", "kind", "ckpt", "ref"})
        if r["kind"] not in ("paired", "h2h", "report"):
            raise SystemExit(f"read {r['id']}: kind is paired, h2h or report")
        if r["kind"] == "report" and "report" not in r:
            raise SystemExit(f"read {r['id']}: a report read names its report file")
        kinds[r["id"]] = r["kind"]
    for rule in arm["rules"]:
        check_keys(f"rule {rule.get('id')}", rule, RULE_KEYS, {"id", "source", "read", "stat", "then"})
        if rule["read"] not in kinds:
            raise SystemExit(f"rule {rule['id']}: no read {rule['read']}")
        if "min" not in rule and "max" not in rule:
            raise SystemExit(f"rule {rule['id']}: a rule has min, max or both")
        if kinds[rule["read"]] != "report" and rule["stat"] not in PAIRED_STATS:
            raise SystemExit(f"rule {rule['id']}: stat is t or delta_pp on a {kinds[rule['read']]} read")
    for w in arm.get("resolutions") or []:
        check_keys(f"resolution of {w.get('rule')}", w, RESOLUTION_KEYS, RESOLUTION_KEYS)
        if w["action"] not in ("acted", "waived"):
            raise SystemExit(f"resolution of {w['rule']}: action is acted or waived")
    return arm


def skipped_games(run_dir: Path) -> list[int]:
    """The games the harness gave up on (each killed its worker twice), from the run's skips.json."""
    path = run_dir / "skips.json"
    return sorted(json.loads(path.read_text())["indices"]) if path.exists() else []


def _base_figures(diffs: list[float], clusters: list) -> dict:
    if len(diffs) < 2:
        # a base with one scored pair or none has no error
        return {"paired_n": len(diffs), "paired_delta": _r4(diffs[0]) if diffs else None, "paired_se": None, "t": None,
                "paired_se_matchup": None, "t_matchup": None}
    delta, se = _paired(diffs)
    se_m = clustered_se(diffs, clusters)
    return {"paired_n": len(diffs), "paired_delta": round(delta, 4), "paired_se": round(se, 4),
            "t": round(delta / se, 2) if se else None, "paired_se_matchup": _r4(se_m),
            "t_matchup": _r2(delta / se_m) if se_m and math.isfinite(se_m) else None}


def validated_read(spec: dict, a_dirs: list[Path], b_dirs: list[Path]) -> dict:
    """A paired read that declares its seed bases, through the pilot's one pairing (validated_pairs)."""
    got = validated_pairs(a_dirs, b_dirs, spec["seed_bases"])
    rows = got["rows"]
    diffs, clusters = [r["d"] for r in rows], [r["matchup"] for r in rows]
    if len(diffs) < 2:
        raise SystemExit(f"{spec['id']}: fewer than two pairs")
    delta, se = _paired(diffs)
    if se == 0:
        raise SystemExit(f"{spec['id']}: the paired differences have no variance, so the read has no t")
    se_m = clustered_se(diffs, clusters)
    by_base = {}
    if len(got["bases"]) > 1:
        for b in got["bases"]:
            idx = [k for k, r in enumerate(rows) if r["base"] == b]
            by_base[str(b)] = _base_figures([diffs[k] for k in idx], [clusters[k] for k in idx])
    if len(got["fork_commit"]) != 1:
        raise SystemExit(f"{spec['id']}: side a's runs are on several fork commits {got['fork_commit']}")
    score = sum(got["a_scores"]) / len(got["a_scores"])
    return {
        "n_scored": len(got["a_scores"]), "score": round(score, 4),
        "se": round(math.sqrt(score * (1 - score) / len(got["a_scores"])), 4),
        "paired_n": len(diffs), "paired_delta": round(delta, 4), "paired_se": round(se, 4),
        "t": round(delta / se, 2), "caps": got["kinds"]["a"][CAP], "voids": got["kinds"]["a"][VOID],
        "scoring_rule": "win 1, rules draw 0.5, cap 0, void out", "source": spec["a"],
        "seed_base": got["bases"][0] if len(got["bases"]) == 1 else None, "fork_commit": got["fork_commit"][0],
        "seed_bases": got["bases"], "paired_se_matchup": _r4(se_m), "t_matchup": _r2(delta / se_m) if se_m else None,
        **({"by_base": by_base} if by_base else {}),
        **({"skipped": got["skipped"]} if got["skipped"] else {}),
        # the t a rule's band is tested on: exact at the lines' bounds, as the chain's lines read it
        "_delta": delta, "_t": exact_t(diffs, delta / se),
    }


def _r4(x: float) -> float | None:
    return round(x, 4) if math.isfinite(x) else None


def _r2(x: float) -> float | None:
    return round(x, 2) if math.isfinite(x) else None


def paired_read(spec: dict) -> dict | None:
    a_dirs, b_dirs = [REPO / p for p in spec["a"]], [REPO / p for p in spec["b"]]
    # a read not yet run has no directories
    if not a_dirs or not b_dirs or not all((d / "games.jsonl").exists() for d in a_dirs + b_dirs):
        return None
    if "seed_bases" in spec:
        return validated_read(spec, a_dirs, b_dirs)
    diffs, clusters, bases, a_all, kinds_a, meta, skipped = [], [], [], [], Counter(), {}, {}
    for ad, bd in zip(a_dirs, b_dirs, strict=True):
        aw, _ah, ka = _scores(ad)
        bw, _bh, _kb = _scores(bd)
        ra, rb = json.loads((ad / "run.json").read_text()), json.loads((bd / "run.json").read_text())
        for key in SEED_KEYS:
            if ra.get(key) != rb.get(key):
                raise SystemExit(f"{spec['id']}: {ad.name} and {bd.name} differ in {key}; not paired")
        meta = {"seed_base": int(ra["seed_base"]), "fork_commit": ra.get("fork_commit", "")[:10]}
        mu = matchups_of(ad)
        kinds_a += Counter(ka.values())
        a_all += list(aw.values())
        common = sorted(set(aw) & set(bw))
        diffs += [aw[i] - bw[i] for i in common]
        clusters += [mu.get(i) for i in common]
        bases += [int(ra["seed_base"])] * len(common)
        for side, d in (("a", ad), ("b", bd)):
            if got := skipped_games(d):
                skipped.setdefault(side, {})[d.name] = got
    on = sorted(set(bases))
    score = sum(a_all) / len(a_all)
    delta, se = _paired(diffs)
    if se == 0:
        raise SystemExit(f"{spec['id']}: the paired differences have no variance, so the read has no t")
    se_m = clustered_se(diffs, clusters)
    by_base = {}
    if len(on) > 1:
        for b in on:
            idx = [k for k, x in enumerate(bases) if x == b]
            by_base[str(b)] = _base_figures([diffs[k] for k in idx], [clusters[k] for k in idx])
    if len(on) > 1:
        # a read on several bases names no single one
        meta["seed_base"] = None
    return {
        "n_scored": len(a_all), "score": round(score, 4),
        "se": round(math.sqrt(score * (1 - score) / len(a_all)), 4),
        "paired_n": len(diffs), "paired_delta": round(delta, 4), "paired_se": round(se, 4),
        "t": round(delta / se, 2), "caps": kinds_a[CAP], "voids": kinds_a[VOID],
        "scoring_rule": "win 1, rules draw 0.5, cap 0, void out", "source": spec["a"], **meta,
        "seed_bases": on, "paired_se_matchup": _r4(se_m),
        "t_matchup": _r2(delta / se_m) if se_m and math.isfinite(se_m) else None,
        **({"by_base": by_base} if by_base else {}),
        # a read with no skipped game carries no key
        **({"skipped": skipped} if skipped else {}),
        # the t a rule's band is tested on: exact at the lines' bounds, as the chain's lines read it
        "_delta": delta, "_t": exact_t(diffs, delta / se),
    }


def check_expect(spec: dict, j: dict) -> None:
    """Refuse a report that does not carry the fields the read expects (in its `identity` block, or at its top
    level): a stale report at the read's path, or another read's."""
    ident = {**j, **(j.get("identity") or {})}
    for k, want in (spec.get("expect") or {}).items():
        if ident.get(k) != want:
            raise SystemExit(f"{spec['id']}: {spec['report']} has {k} {ident.get(k)!r}, the read expects {want!r}: "
                             "another read's report")


def identity_problems(spec: dict, j: dict) -> list[str]:
    """For the strict close: a report with no identity, or without the fields its kind's identity carries
    (`REPORT_IDENTITY`), and the fields of its identity its read's `expect` does not name."""
    ident = j.get("identity") or {}
    if not ident:
        return [f"{spec['id']}: {spec.get('report')} carries no identity"]
    out = [f"{spec['id']}: its report's identity has no {k}" for k in REPORT_IDENTITY[spec["kind"]]
           if not any(x in ident for x in k.split("|"))]
    if spec["kind"] == "h2h" and ident.get("complete") is not True:
        out.append(f"{spec['id']}: its report does not record both arms complete")
    return out + [f"{spec['id']}: its expect does not name the report's {k}" for k in ident
                  if k not in (spec.get("expect") or {})]


def verified_problems(spec: dict) -> list[str]:
    """For the strict close: a paired read's arms against their completion records (`verified`)."""
    import hashlib

    v = spec.get("verified")
    if not isinstance(v, dict) or not v.get("a") or not v.get("b"):
        return [f"{spec['id']}: no completion records (verified: {{a: [...], b: [...]}}) name its arms"]
    def sha(p: Path) -> str:
        return hashlib.sha256(p.read_bytes()).hexdigest()

    out = []
    for side in ("a", "b"):
        runs, shas, roles, files = set(), set(), set(), {}
        for rec_path in v[side]:
            path = REPO / rec_path
            if not path.exists():
                out.append(f"{spec['id']}: {rec_path} is not on disk")
                continue
            rec = json.loads(path.read_text())
            ver = REPO / rec.get("verify", "")
            man = REPO / rec.get("manifest", "")
            if not ver.is_file() or sha(ver) != rec.get("verify_sha256"):
                out.append(f"{spec['id']}: {rec_path}'s verify report changed or is gone")
            elif (vr := json.loads(ver.read_text())).get("ok") is not True:
                out.append(f"{spec['id']}: {rec_path}'s verify report does not pass")
            elif sorted(vr.get("runs") or {}) != sorted(Path(r).name for r in rec.get("runs") or []):
                out.append(f"{spec['id']}: {rec_path}'s verify report is of other runs than the record's")
            elif vr.get("arm") != rec.get("role"):
                out.append(f"{spec['id']}: {rec_path}'s verify report checks the {vr.get('arm')} arm, not its {rec.get('role')}")
            if not man.is_file() or sha(man) != rec.get("manifest_sha256"):
                out.append(f"{spec['id']}: {rec_path}'s manifest changed or is gone")
            runs |= {_runpath(r) for r in rec.get("runs") or []}
            shas.add(rec.get("ckpt_sha256"))
            if man.is_file():
                files.setdefault(rec.get("ckpt_sha256"), json.loads(man.read_text()).get("ckpt"))
            roles.add(rec.get("role"))
        if runs != {_runpath(r) for r in spec[side]}:
            out.append(f"{spec['id']}: side {side}'s completion records name other runs than the read's")
        exp = spec.get("expect") or {}
        want = exp.get(f"{side}_ckpt_sha256")
        if want is None:
            out.append(f"{spec['id']}: its expect does not name side {side}'s checkpoint ({side}_ckpt_sha256)")
        elif shas != (set(want) if isinstance(want, list) else {want}):
            out.append(f"{spec['id']}: side {side}'s arms serve {sorted(map(str, shas))}, not {want}")
        elif len(shas) > 1:
            # a list names the files of one network a pooled side played under (the pilot's first-step file and
            # the second round's teacher copy): the files themselves are read here and must be one network
            out += one_network_problems(f"{spec['id']}: side {side}", files)
        role = exp.get(f"{side}_role")
        if role is None:
            out.append(f"{spec['id']}: its expect does not name side {side}'s role ({side}_role)")
        elif roles != {role}:
            out.append(f"{spec['id']}: side {side}'s arms are {sorted(map(str, roles))}, not {role}")
    return out


def one_network_problems(what: str, files: dict) -> list[str]:
    """Two or more checkpoint files one side of a paired read played under, by sha256 (each from its arms'
    manifests): each is on disk with that sha256, their state dicts have one digest and their serving configs
    are equal (`lookahead_reads.state_digest`, `serving_config`). Anything else is two networks pooled as one."""
    import hashlib

    import lookahead_reads

    out, paths = [], {}
    for want, ck in sorted(files.items(), key=lambda kv: str(kv[0])):
        path = Path(str(ck or ""))
        path = path if path.is_absolute() else REPO / path
        if not ck or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != want:
            out.append(f"{what}: the checkpoint {ck} its arms' manifest names is gone, or is not {want}")
        else:
            paths[want] = path
    if out:
        return out
    try:
        digests = {lookahead_reads.state_digest(p) for p in paths.values()}
        configs = [lookahead_reads.serving_config(p) for p in paths.values()]
    except SystemExit as e:
        return [f"{what}: {e}"]
    if len(digests) != 1 or any(c != configs[0] for c in configs[1:]):
        out.append(f"{what}: its arms serve {len(paths)} files that are not one network (state dicts "
                   f"{sorted(d[:12] for d in digests)}; serving configs "
                   f"{'equal' if all(c == configs[0] for c in configs[1:]) else 'differ'})")
    return out


def _runpath(r) -> str:
    import os

    p = Path(r)
    return os.path.realpath(p if p.is_absolute() else REPO / p)


def _same(x, y) -> bool:
    """Two identity values alike: run lists by real path, anything else exactly."""
    if isinstance(x, list) and isinstance(y, list) and all(isinstance(v, str) for v in [*x, *y]) and \
            any("/" in v for v in [*x, *y]):
        return sorted(_runpath(v) for v in x) == sorted(_runpath(v) for v in y)
    return x == y


def evidence_problems(arm: dict) -> list[str]:
    """For the strict close of an arm in EVIDENCE_ARMS: its reads against the registered set and against what
    its stages' completion evidence calls for and says they are (scripts/lookahead_reads.py
    pilot_applicability), each report the file the decision verified."""
    import hashlib
    import os

    import lookahead_reads

    out = []
    specs = {r["id"]: r for r in arm["reads"]}
    reg = lookahead_reads.REGISTERED_READS
    if sorted(specs) != sorted(reg):
        out.append(f"the arm's reads {sorted(set(specs) ^ set(reg))} are not the registered set's")
    for rid, spec in specs.items():
        want = reg.get(rid)
        if want is None:
            continue
        if spec["kind"] != want["kind"]:
            out.append(f"{rid}: kind {spec['kind']}, registered {want['kind']}")
        if want["kind"] == "paired" and spec.get("seed_bases") != want["seed_bases"]:
            out.append(f"{rid}: its seed bases {spec.get('seed_bases')} are not the registered {want['seed_bases']}")
        if want["kind"] == "paired" and "omitted" not in spec and not spec.get("verified"):
            out.append(f"{rid}: it names no completion records of its arms (verified)")
    # the stages' paths are the drivers', relative to the repository (lookahead_reads.PILOT, RUNS)
    here, pilot = os.getcwd(), lookahead_reads.PILOT
    try:
        os.chdir(REPO)
        ev = lookahead_reads.pilot_applicability(pilot / "reads", pilot / "shakedown", pilot / "fit", None,
                                                 pilot / "gen", pilot / "t2")
    except (SystemExit, OSError, ValueError, KeyError, TypeError) as e:
        return out + [f"the pilot's evidence does not read: {e}"]
    finally:
        os.chdir(here)
    for rid, spec in specs.items():
        if rid not in ev["required"]:
            continue
        need, why = ev["required"][rid]
        if need and "omitted" in spec:
            out.append(f"{rid}: omitted, and the evidence calls for it ({why})")
        if not need and "omitted" not in spec:
            out.append(f"{rid}: on file, and the evidence does not call for it ({why}): omit it with that reason")
        if not need or "omitted" in spec:
            continue
        want = ev["expect"].get(rid)
        if want is None:
            out.append(f"{rid}: the evidence it is called for by is not complete")
            continue
        if spec["kind"] == "paired":
            exp = spec.get("expect") or {}
            for k in ("a", "b"):
                if not _same(list(spec.get(k) or []), list(want[k])):
                    out.append(f"{rid}: side {k} is not the evidence's {k} side (its runs, in their roles)")
            for k in ("a_role", "b_role", "a_ckpt_sha256", "b_ckpt_sha256"):
                if exp.get(k) != want[k]:
                    out.append(f"{rid}: its expect's {k} is {exp.get(k)!r}, the evidence's {want[k]!r}")
            continue
        path = REPO / spec["report"]
        if not path.is_file():
            continue  # MISSING holds it
        if hashlib.sha256(path.read_bytes()).hexdigest() != ev["digests"].get(rid):
            out.append(f"{rid}: {spec['report']} is not the report the decision verified (its sha256)")
        j = json.loads(path.read_text())
        ident = j.get("identity") or {}
        for k, v in want.items():
            if not _same(ident.get(k), v):
                out.append(f"{rid}: its report's identity has {k} {ident.get(k)!r}, the evidence's {v!r}")
        if j.get("stats_unread") is not None:
            o = ev["outcomes"].get(rid) or {}
            if o.get("outcome") != "stopped" or not o.get("reasons") or not set(o["reasons"]) <= set(OUTCOME_STOPS):
                out.append(f"{rid}: its report leaves statistics unread, and the verified outcome is {o or 'none'}")
    return out


def report_read(spec: dict) -> dict | None:
    """A read script's report: its named statistics (`stats`) and the counts beside them."""
    path = REPO / spec["report"]
    if not path.exists():
        return None
    j = json.loads(path.read_text())
    if not isinstance(j.get("stats"), dict):
        raise SystemExit(f"{spec['id']}: {spec['report']} has no stats")
    check_expect(spec, j)
    problems = identity_problems(spec, j)
    unread = j.get("stats_unread")
    if unread is not None:
        reasons = j.get("reasons") or []
        if not (isinstance(unread, dict) and unread and set(unread) <= set(UNREAD_OK) and j.get("verdict") == "stopped"
                and reasons and set(reasons) <= set(OUTCOME_STOPS)):
            problems.append(f"{spec['id']}: its report leaves {sorted(unread) if isinstance(unread, dict) else unread} "
                            "unread, which only a shakedown's census rates may be after an outcome stop")
            unread = None
    return {"stats": j["stats"], "source": [spec["report"]], "_identity": problems,
            **({"verdict": j["verdict"]} if isinstance(j.get("verdict"), str) else {}),
            **({"stats_unread": unread} if unread else {})}


def h2h_read(spec: dict) -> dict | None:
    report = REPO / spec["report"]
    if not report.exists():
        return None
    j = json.loads(report.read_text())
    check_expect(spec, j)
    ident = identity_problems(spec, j)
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
        "_delta": j["a_score"] - 0.5, "_t": j["t_vs_half"], "_identity": ident,
    }


def rule_outcome(rule: dict, read: dict | None, waivers: dict, exact: tuple[float, float] | None = None) -> tuple[str, str]:
    """A rule's outcome and the test as printed. `exact` is the read's unrounded paired difference and t; the
    rule is tested on them, and on the record's rounded figures only where a caller has none."""
    if read is None:
        return "NOT READ", ""
    if "omitted" in read:
        return "OMITTED", read["omitted"]
    if "stats" in read:
        name = rule["stat"]
        if name in (read.get("stats_unread") or {}):
            # the report says why it does not read this statistic: a stop of another kind settled the read
            return "NOT APPLICABLE", read["stats_unread"][name]
        raw = read["stats"].get(name)
        if not isinstance(raw, (int, float)) or isinstance(raw, bool) or not math.isfinite(raw):
            # the read is there and the figure is not: fail closed, never "not triggered"
            return "UNREADABLE", f"the report has no finite {name}"
        v = float(raw)
    else:
        name = "t" if rule["stat"] == "t" else "the paired difference in points"
        delta, t = exact if exact is not None else (read["paired_delta"], read["t"])
        v = t if rule["stat"] == "t" else delta * 100
        if v is None or not math.isfinite(v):
            return "UNREADABLE", f"the read has no finite {name}"
    x = abs(v) if rule.get("abs") else v
    lo, hi = float(rule.get("min", -math.inf)), float(rule.get("max", math.inf))
    # two decimals, unless they would print the statistic as equal to a bound it is not equal to
    nd = 4 if any(round(x, 2) == round(b, 2) and x != b for b in (lo, hi) if math.isfinite(b)) else 2
    test = f"\\|{name}\\| = {x:.{nd}f}" if rule.get("abs") else f"{name} = {x:+.{nd}f}"
    above = x > lo if rule.get("min_exclusive") else x >= lo
    below = x <= hi if rule.get("max_inclusive") else x < hi
    if not (above and below):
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
    the new one, and when the two differ only in that the new one has keys the old had none of, of those added
    after records began (`ADDED_KEYS`: `skipped`, the bases and the matchup-clustered figures)."""
    if not old:
        return today
    new = {k: v for k, v in got.items() if k != "date" and (k not in ADDED_KEYS or k in old)}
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


ARM_RUN = re.compile(r"^(?P<arm>.+)arm-s\d+-\d{8}-\d{6}$")
MODEL_ERROR = re.compile(r"MODEL ERROR on (?P<tag>\S+) seq=\d+: (?P<what>.*)$")


def run_trouble(run_dir: Path) -> dict[str, list[int]]:
    """A run's games that were recorded and not played to an end, by cause: every status that is not a win, a
    rules draw or a cap (`crash_or_hang:<cause>`, a GPU-yield void), with the game indices."""
    out: dict[str, list[int]] = {}
    path = run_dir / "games.jsonl"
    if not path.exists():
        return out
    with path.open() as f:
        for line in f:
            g = json.loads(line)
            status = str(g.get("status") or "")
            if status.startswith("crash_or_hang") or status == "yield_clock":
                out.setdefault(status.split(":", 1)[-1], []).append(int(g["i"]))
    return out


def server_trouble(log: Path) -> dict[str, int] | None:
    """An arm server's model errors by decision tag and exception, over its log and every segment a resume
    shelved beside it. None when no log is on disk, which is never a clean read."""
    logs = sorted(log.parent.glob(log.stem + ".seg*.log")) + ([log] if log.exists() else [])
    if not logs:
        return None
    out: dict[str, int] = {}
    for path in logs:
        with path.open(errors="replace") as f:
            for line in f:
                if m := MODEL_ERROR.search(line):
                    key = f"{m['tag']}: {m['what'].strip()}"
                    out[key] = out.get(key, 0) + 1
    return out


def trouble_lines(specs: list[dict]) -> list[str]:
    """One line per arm of the paired reads on file (each seat-run pair of one name, once): the games recorded as
    crashed or voided, by cause, and the model errors its server logged. A close names these; the columns above
    count a crash as a void and do not count a model error at all."""
    arms: dict[str, list[Path]] = {}
    for spec in specs:
        if spec["kind"] != "paired" or "omitted" in spec:
            continue
        for p in [*spec.get("a", []), *spec.get("b", [])]:
            run = REPO / p
            m = ARM_RUN.match(run.name)
            runs = arms.setdefault(m["arm"] if m else run.name, [])
            if run not in runs:
                runs.append(run)
    out = []
    for name, runs in arms.items():
        games = []
        for run in runs:
            seat = re.search(r"arm-(s\d+)-", run.name)
            for cause, idx in sorted(run_trouble(run).items()):
                where = f"{seat[1]} " if seat else ""
                games.append(f"`{cause}` in {where}game{'s' if len(idx) > 1 else ''} {', '.join(map(str, sorted(idx)))}")
        srv = server_trouble(runs[0].parent / f"{name}-arm-server.log") if ARM_RUN.match(runs[0].name) else None
        if srv is None:
            server = "no server log on disk"
        elif not srv:
            server = "no model error in its server log"
        else:
            server = "its server logged " + "; ".join(f"{n} model error{'s' if n > 1 else ''} on `{k}`"
                                                      for k, n in sorted(srv.items()))
        out.append(f"- `{name}`: {'; '.join(games) if games else 'no game crashed or voided'}; {server}")
    if not out:
        return []
    return ["", "## Crashes and model errors", "",
            "A crashed game is recorded and voids its pair. A model error is a decision the server could not answer, "
            "which the engine's fallback then made; no column above counts one.", "", *out]


def rule_band(rule: dict) -> str:
    """A rule's band as printed: `≥ min and < max`, with `>` and `≤` where the rule makes the bound so; a rule
    with no finite bound prints `any`, and an absolute rule names its magnitude."""
    lo, hi = rule.get("min"), rule.get("max")
    if lo is not None and not math.isfinite(float(lo)):
        lo = None
    if hi is not None and not math.isfinite(float(hi)):
        hi = None
    if lo is None and hi is None:
        return "any"
    lo_s = f"{'>' if rule.get('min_exclusive') else '≥'} {lo}" if lo is not None else ""
    hi_s = f"{'≤' if rule.get('max_inclusive') else '<'} {hi}" if hi is not None else ""
    band = " and ".join(x for x in (lo_s, hi_s) if x)
    return f"magnitude {band}" if rule.get("abs") else band


def base_lines(specs: list[dict], reads: dict[str, dict | None]) -> list[str]:
    """For each paired read that declares its seed bases: each base apart, then the pooled figure, with the
    by-game and the matchup-clustered standard errors."""
    out = []
    def pp(x, sign: str = "") -> str:
        return "n/a" if x is None else f"{100 * x:{sign}.2f}"

    for spec in specs:
        r = reads[spec["id"]]
        if spec["kind"] != "paired" or "seed_bases" not in spec or r is None or "omitted" in r or "nonfinite" in r:
            continue
        parts = [f"{b}: {pp(f['paired_delta'], '+')} ± {pp(f['paired_se'])} by game, "
                 f"± {pp(f['paired_se_matchup'])} by matchup ({f['paired_n']} pairs)"
                 for b, f in (r.get("by_base") or {}).items()]
        pooled = (f"{'pooled' if parts else ', '.join(map(str, r['seed_bases']))}: {pp(r['paired_delta'], '+')} ± "
                  f"{pp(r['paired_se'])} by game (t {r['t']:+.2f}), ± {pp(r['paired_se_matchup'])} by matchup"
                  + (f" (t {r['t_matchup']:+.2f})" if r.get("t_matchup") is not None else ""))
        out.append(f"- `{spec['id']}`: " + "; ".join([*parts, pooled]))
    if not out:
        return []
    return ["", "By seed base, with the matchup-clustered error beside the by-game one (rules test the by-game t):", "", *out]


def report_lines(specs: list[dict], reads: dict[str, dict | None]) -> list[str]:
    """The report reads: their statistics, or MISSING."""
    rows = []
    for spec in specs:
        if spec["kind"] != "report":
            continue
        r = reads[spec["id"]]
        stats = ("MISSING" if r is None else f"OMITTED: {r['omitted']}" if "omitted" in r else ", ".join(
            f"{k} {v:.4g}" if isinstance(v, (int, float)) else f"{k} {v}" for k, v in r["stats"].items())
            or "no statistics")
        rows.append(f"| `{spec['id']}` | `{spec['ckpt']}` | `{spec['ref']}` | {stats} |")
    if not rows:
        return []
    return ["", "## Reports", "", "| read | checkpoint | against | statistics |", "|---|---|---|---|", *rows]


def nonfinite(obj, at: str = "") -> list[str]:
    """The paths of a record's numbers that are not finite."""
    if isinstance(obj, float):
        return [] if math.isfinite(obj) else [at or "."]
    if isinstance(obj, dict):
        return [p for k, v in obj.items() for p in nonfinite(v, f"{at}.{k}" if at else str(k))]
    if isinstance(obj, list):
        return [p for k, v in enumerate(obj) for p in nonfinite(v, f"{at}[{k}]")]
    return []


def nulled(obj):
    """The record with each number that is not finite written as null."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: nulled(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [nulled(v) for v in obj]
    return obj


def main() -> None:
    ap = argparse.ArgumentParser(description="an arm's closeout packet from its record and its run artifacts")
    ap.add_argument("--arm", required=True)
    ap.add_argument("--check", action="store_true", help="write nothing; exit 3 if a triggered rule has no resolution")
    ap.add_argument("--dry-run", action="store_true", help="as --check, and print the packet a full run would write")
    ap.add_argument("--strict", action="store_true",
                    help="the close: a MISSING read holds it, and every read's identity is pinned (the docstring)")
    a = ap.parse_args()
    a.check = a.check or a.dry_run
    arm = load_arm(a.arm)
    waivers = {w["rule"]: w for w in arm.get("resolutions") or []}
    today = datetime.date.today().isoformat()

    reads: dict[str, dict | None] = {}
    exact: dict[str, tuple[float, float]] = {}
    held: list[str] = []  # the strict close's open evidence
    records: list[tuple[Path, dict]] = []  # the read records, published once the close may be
    if a.strict and arm["arm"] in EVIDENCE_ARMS:
        held += evidence_problems(arm)
    for spec in arm["reads"]:
        if "omitted" in spec:
            if a.strict and not str(spec["omitted"] or "").strip():
                held.append(f"{spec['id']}: omitted with no reason")
            reads[spec["id"]] = {"omitted": spec["omitted"]}
            continue
        got = {"paired": paired_read, "h2h": h2h_read, "report": report_read}[spec["kind"]](spec)
        if a.strict:
            if got is None:
                held.append(f"{spec['id']}: MISSING (neither on file nor omitted)")
            else:
                held += got.get("_identity") or []
                if spec["kind"] == "paired" and "seed_bases" in spec:
                    held += verified_problems(spec)
        if got is not None:
            got.pop("_identity", None)
            if spec["kind"] != "report":
                exact[spec["id"]] = (got.pop("_delta"), got.pop("_t"))
            # a number that is not finite is written as null, and the read's rules cannot pass on it
            if bad := nonfinite(got) + [k for k, x in zip(("delta", "t"), exact.get(spec["id"], ())) if not math.isfinite(x)]:
                got = {**nulled(got), "nonfinite": bad}
                if spec["kind"] != "report":
                    exact[spec["id"]] = (math.nan, math.nan)
            got = {"id": spec["id"], "arm": arm["arm"], "kind": spec["kind"], "ckpt": spec["ckpt"], "ref": spec["ref"],
                   "opponent": spec.get("opponent"), "note": spec.get("note"), **got,
                   "generated_by": "scripts/arm_close_report.py"}
            if not a.check:
                out = REPO / "docs/data/reads" / f"{spec['id']}.json"
                old = json.loads(out.read_text()) if out.exists() else {}
                got["date"] = record_date(old, got, today)
                records.append((out, got))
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
        if spec["kind"] == "report":
            continue
        if r is None or "omitted" in r or "nonfinite" in r:
            what = ("MISSING" if r is None else f"OMITTED: {r['omitted']}" if "omitted" in r
                    else f"UNREADABLE: {', '.join(r['nonfinite'])} not finite")
            lines.append(f"| `{spec['id']}` | `{spec['ckpt']}` | `{spec['ref']}` | {what} | | | | | | | |")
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
    lines += trouble_lines(arm["reads"])
    lines += base_lines(arm["reads"], reads)
    lines += report_lines(arm["reads"], reads)
    lines += ["", "## Pre-registered rules", "", "| rule | source | outcome | test | if triggered |", "|---|---|---|---|---|"]
    open_rules = []
    for rule in arm["rules"]:
        outcome, test = rule_outcome(rule, reads[rule["read"]], waivers, exact.get(rule["read"]))
        if outcome in ("TRIGGERED", "UNREADABLE") or (a.strict and outcome == "NOT READ"):
            open_rules.append(rule["id"])
        band = rule_band(rule)
        lines.append(f"| `{rule['id']}` on `{rule['read']}` ({band}) | {rule['source']} | **{outcome}** | {test} | {rule['then']} |")
    lines += ["", "A TRIGGERED rule gets a resolution in the arm's file (acted or waived, by whom and why) before the close is written.", "",
              "## The battery's anomalies", ""] + battery_anomalies(arm.get("loop"), arm["reads"])
    if arm.get("loop") and (REPO / "data/training" / arm["loop"]).exists():
        table = subprocess.run([sys.executable, str(REPO / "scripts/inloop_reads.py"), "--name", arm["loop"]],
                               capture_output=True, text=True, check=False).stdout
        lines += ["", "## In-loop reads", ""] + [ln for ln in table.splitlines() if not ln.startswith("# ")]
    text = "\n".join(lines) + "\n"
    # the strict close publishes nothing it would have to withdraw: no record and no packet while anything holds
    publish = not a.check and not (a.strict and (held or open_rules))
    if publish:
        for out, got in records:
            out.write_text(json.dumps(got, indent=1, allow_nan=False) + "\n")
    elif not a.check:
        print("the strict close holds: no read record and no packet were written", file=sys.stderr)
    if publish:
        out = REPO / "docs/generated/arms" / f"{arm['arm']}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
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
