"""The closeout packet's counts, skips, rule test and battery lookup, and the read scripts' helpers.

The packet prints a read's scored games and its pairs, names every skipped game, and tests a rule on the
unrounded statistic. `scripts/read_arms.py` resolves a launch's own run directories and refuses an incomplete
one. `scripts/read_lib.sh` makes a failed report step fail the script.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import arm_close_report as acr  # noqa: E402
import lookahead_reads as lr  # noqa: E402
import read_arms  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _pilot_runs import pilot_run  # noqa: E402

SEEDS = {"seed_base": 7, "pairs_sha256": "x", "n_pairs": 2, "games_per_pair": 3, "fork_commit": "abcdef0123456789"}


def _run_dir(root: Path, name: str, wins: dict[int, bool | None], skips: list[int] | None = None, **manifest) -> str:
    """A run directory under root/data/runs: a game per index, won by the model (True), lost (False) or crashed (None)."""
    d = root / "data/runs" / name
    d.mkdir(parents=True)
    rows = []
    for i, won in wins.items():
        if won is None:
            rows.append({"i": i, "status": "crash_or_hang:StackOverflowError", "winner": None})
        else:
            rows.append({"i": i, "status": "won", "winner": "Anvil(1)" if won else "Heuristic(2)"})
    (d / "games.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    index: list[int] = sorted([*wins, *(skips or [])])
    (d / "run.json").write_text(json.dumps({**SEEDS, "purpose": name.rsplit("-", 2)[0], "created": "2026-12-13T06:00:00",
                                            "start_index": index[0], "games": index[-1] - index[0] + 1, **manifest}))
    if skips:
        (d / "skips.json").write_text(json.dumps({"indices": skips}))
    return f"data/runs/{name}"


def test_game_rows_score_as_the_test_assumes():
    from anvil.evals.game_score import game_score

    assert game_score({"i": 0, "status": "won", "winner": "Anvil(1)"}) == 1
    assert game_score({"i": 0, "status": "won", "winner": "Heuristic(2)"}) == 0
    assert game_score({"i": 0, "status": "crash_or_hang:StackOverflowError", "winner": None}) is None


def test_a_paired_read_counts_pairs_and_names_skipped_games(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    # side a: game 3 was skipped (not in the file) and game 4 crashed; side b: game 5 crashed
    a = _run_dir(tmp_path, "xarm-s0-20261213-060000", {0: True, 1: False, 2: True, 4: None, 5: True}, skips=[3])
    b = _run_dir(tmp_path, "yarm-s0-20261213-070000", {0: False, 1: False, 2: True, 3: True, 4: True, 5: None})
    r = acr.paired_read({"id": "x-over-y", "a": [a], "b": [b]})
    assert r["n_scored"] == 4  # games 0, 1, 2 and 5
    assert r["paired_n"] == 3  # games 0, 1 and 2: scored on both sides
    assert r["voids"] == 1
    assert r["skipped"] == {"a": {"xarm-s0-20261213-060000": [3]}}
    assert r["_delta"] == pytest.approx(1 / 3) and r["_t"] == pytest.approx(r["_delta"] / (1 / 3))
    lines = acr.skipped_lines([{"id": "x-over-y"}], {"x-over-y": r})
    assert lines[-1] == "- `x-over-y`: `xarm-s0-20261213-060000` skipped game 3"
    # the same runs the other way round: the skip is the reference side's
    r2 = acr.paired_read({"id": "y-over-x", "a": [b], "b": [a]})
    assert "(the reference side)" in acr.skipped_lines([{"id": "y-over-x"}], {"y-over-x": r2})[-1]


def test_a_read_without_a_skip_carries_no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a = _run_dir(tmp_path, "xarm-s0-20261213-060000", {0: True, 1: False, 2: True})
    b = _run_dir(tmp_path, "yarm-s0-20261213-070000", {0: False, 1: False, 2: True})
    r = acr.paired_read({"id": "x-over-y", "a": [a], "b": [b]})
    assert r is not None and "skipped" not in r
    assert acr.skipped_lines([{"id": "x-over-y"}], {"x-over-y": r}) == []


def test_a_rule_is_tested_on_the_unrounded_statistic():
    rule = {"id": "below", "stat": "delta_pp", "max": -1.0}
    read = {"paired_delta": -0.01, "t": -1.5}  # the record's figures, rounded to four places
    # -0.996 points rounds to -1.00 on file, which is not under the line, and the exact figure is not either
    assert acr.rule_outcome(rule, read, {}, exact=(-0.00996, -1.5)) == ("not triggered", "the paired difference in points = -0.9960")
    # -1.004 points also rounds to -1.00 on file; the exact figure is under the line
    assert acr.rule_outcome(rule, read, {}, exact=(-0.01004, -1.5))[0] == "TRIGGERED"
    # away from a bound the test prints two places, as before
    assert acr.rule_outcome(rule, read, {}, exact=(-0.0091, -1.3))[1] == "the paired difference in points = -0.91"
    t_rule = {"id": "gain", "stat": "t", "min": 1}
    assert acr.rule_outcome(t_rule, {"paired_delta": 0.0, "t": 1.0}, {}, exact=(0.0067, 0.996))[0] == "not triggered"


def test_the_battery_reports_of_the_reads_are_found_and_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    dirs = ["data/runs/promo-xarm-s0-20261213-055554", "data/runs/promo-xarm-s1-20261213-055555"]
    specs = [{"id": "r1", "a": dirs}, {"id": "r2", "report": "data/runs/h2h/report.json"}]
    rel = Path("data/runs/promo-x-analysis/analysis.md")
    assert acr.analysis_sources(None, specs) == [(rel, "promo-x", dirs)]
    assert acr.battery_anomalies(None, specs) == [f"`{rel}`: no analysis file on disk."]
    assert acr.battery_anomalies(None, specs[1:])[0].startswith("(the arm has no battery report")
    (tmp_path / rel.parent).mkdir(parents=True)
    (tmp_path / rel).write_text("# x\n\n## ANOMALIES\n\n- seed halves differ\n\n## Exploratory\n\n- not an anomaly\n")
    # no report beside it says whose runs the battery read
    assert "no `promo-x-arms-report.json` beside it" in acr.battery_anomalies(None, specs)[0]
    report = tmp_path / "data/runs/promo-x-arms-report.json"
    # a later read of the same name wrote over the directory: the report names its runs, not this read's
    report.write_text(json.dumps({"promo-x": {"runs": ["data/runs/promo-xarm-s0-20261214-010101", dirs[1]]}}))
    got = acr.battery_anomalies(None, specs)
    assert len(got) == 1 and "names other runs (promo-xarm-s0-20261214-010101, promo-xarm-s1-20261213-055555)" in got[0]
    report.write_text(json.dumps({"promo-x": {"runs": dirs}}))
    # the report is written before the battery: an analysis older than it is an earlier read's, left in place
    os.utime(report, (time.time() + 60, time.time() + 60))
    assert acr.battery_anomalies(None, specs) == [f"`{rel}`: not read, because it is older than the read's report."]
    os.utime(report, (time.time() - 60, time.time() - 60))
    assert acr.battery_anomalies(None, specs) == [f"`{rel}`:", "", "- seed halves differ"]
    (tmp_path / rel).write_text("# x\n\n## ANOMALIES\n\n- none\n\n## Exploratory\n")
    assert acr.battery_anomalies(None, specs) == [f"`{rel}`: no anomalies reported."]
    (tmp_path / rel).write_text("# x\n\n## Exploratory\n\n- a line\n")
    assert acr.battery_anomalies(None, specs) == [f"`{rel}`: the file has no ANOMALIES section."]


def test_a_head_to_head_names_its_skipped_games_by_seat(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    s0 = _run_dir(tmp_path, "h2h-xarm-s0-20261213-060000", {0: True, 1: False, 3: True}, skips=[2])
    s1 = _run_dir(tmp_path, "h2h-xarm-s1-20261213-060001", {0: True, 1: False, 2: True})
    report = {"arm_dirs": {"0": s0, "1": s1}, "games_scored": 6, "a_score": 0.55, "se": 0.05, "t_vs_half": 1.0,
              "draws": 0, "crashes": 0, "yield_voided": 0, "seed_base": 7}
    (tmp_path / "data/runs/h2h-x.json").write_text(json.dumps(report))
    spec = {"id": "x-h2h", "kind": "h2h", "report": "data/runs/h2h-x.json"}
    r = acr.h2h_read(spec)
    assert r["skipped"] == {"s0": {"h2h-xarm-s0-20261213-060000": [2]}}
    assert acr.skipped_lines([spec], {"x-h2h": r})[-1] == (
        "- `x-h2h`: `h2h-xarm-s0-20261213-060000` (the checkpoint in seat 0) skipped game 2")
    # both seats' skips are the read's own; a report with no skip, or none of the run names, carries no key
    (tmp_path / s1 / "skips.json").write_text(json.dumps({"indices": [9, 4]}))
    assert acr.h2h_read(spec)["skipped"]["s1"] == {"h2h-xarm-s1-20261213-060001": [4, 9]}
    (tmp_path / "data/runs/h2h-x.json").write_text(json.dumps({k: v for k, v in report.items() if k != "arm_dirs"}))
    assert "skipped" not in (acr.h2h_read(spec) or {})


def test_the_packet_counts_a_head_to_heads_skips(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    s0 = _run_dir(tmp_path, "h2h-xarm-s0-20261213-060000", {0: True, 1: False, 3: True}, skips=[2])
    s1 = _run_dir(tmp_path, "h2h-xarm-s1-20261213-060001", {0: True, 2: True}, skips=[1, 3])
    (tmp_path / "data/runs/h2h-x.json").write_text(json.dumps(
        {"arm_dirs": {"0": s0, "1": s1}, "games_scored": 5, "a_score": 0.55, "se": 0.05, "t_vs_half": 1.0, "draws": 0}))
    (tmp_path / "docs/data/arms").mkdir(parents=True)
    (tmp_path / "docs/data/arms/x.yaml").write_text(
        "arm: x\nadr: ADR-0\nreads:\n  - {id: x-h2h, kind: h2h, ckpt: c, ref: r, report: data/runs/h2h-x.json}\nrules: []\n")
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "x", "--dry-run"])
    acr.main()
    out = capsys.readouterr().out
    assert "| +1.00 | 5 |  | 0 | 0 | 3 |" in out  # scored, no pair count, caps, void, skipped
    assert "`h2h-xarm-s1-20261213-060001` (the checkpoint in seat 1) skipped games 1, 3" in out
    assert not (tmp_path / "docs/generated").exists() and not (tmp_path / "docs/data/reads").exists()


def test_a_records_date_moves_with_its_figures():
    old = {"id": "r", "score": 0.5, "date": "2026-12-01"}
    assert acr.record_date({}, {"id": "r", "score": 0.5}, "2026-12-13") == "2026-12-13"
    assert acr.record_date(old, {"id": "r", "score": 0.5}, "2026-12-13") == "2026-12-01"
    assert acr.record_date(old, {"id": "r", "score": 0.6}, "2026-12-13") == "2026-12-13"
    # a record on file with no skip list gains the key and keeps its date
    skip = {"a": {"run": [3]}}
    assert acr.record_date(old, {"id": "r", "score": 0.5, "skipped": skip}, "2026-12-13") == "2026-12-01"
    # a skip list that was on file and changed, or went away, moves the date; so does any other new key
    with_skip = {**old, "skipped": skip}
    assert acr.record_date(with_skip, {"id": "r", "score": 0.5, "skipped": skip}, "2026-12-13") == "2026-12-01"
    assert acr.record_date(with_skip, {"id": "r", "score": 0.5, "skipped": {"a": {"run": [3, 4]}}}, "2026-12-13") == "2026-12-13"
    assert acr.record_date(with_skip, {"id": "r", "score": 0.5}, "2026-12-13") == "2026-12-13"
    assert acr.record_date(old, {"id": "r", "score": 0.5, "pairs": 3}, "2026-12-13") == "2026-12-13"


def _read_on_file(root: Path, name: str, created: str = "2026-12-13T06:00:00") -> list[str]:
    dirs = [_run_dir(root, f"{name}arm-s{s}-20261213-06000{s}", {0: True}, created=created) for s in (0, 1)]
    (root / "data/runs" / f"{name}-arms-report.json").write_text(json.dumps({name: {"runs": dirs}}))
    return dirs


def test_read_arms_names_the_runs_the_read_reported(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dirs = _read_on_file(tmp_path, "promo-x")
    # a later directory under the same prefix, which the newest-first listing would have taken
    _run_dir(tmp_path, "promo-xarm-s0-20261214-090000", {0: False})
    assert [str(d) for d in read_arms.read_arms("promo-x", None, 7)] == dirs
    with pytest.raises(SystemExit, match="seed base"):
        read_arms.read_arms("promo-x", None, 8)
    with pytest.raises(SystemExit, match="did not finish"):
        read_arms.read_arms("promo-y", None, None)
    stamp = tmp_path / "start"
    stamp.touch()
    os.utime(stamp, (time.time() + 60, time.time() + 60))
    with pytest.raises(SystemExit, match="older than"):
        read_arms.read_arms("promo-x", stamp, None)


def test_read_arms_refuses_a_report_that_names_another_reads_runs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dirs = _read_on_file(tmp_path, "promo-x")
    (tmp_path / "data/runs/promo-z-arms-report.json").write_text(json.dumps({"promo-z": {"runs": dirs}}))
    with pytest.raises(SystemExit, match="purpose"):
        read_arms.read_arms("promo-z", None, None)


def test_purpose_run_takes_the_one_run_since_the_stamp(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stamp = tmp_path / "start"
    stamp.touch()
    at = time.mktime(time.strptime("2026-12-13T06:00:00", "%Y-%m-%dT%H:%M:%S"))
    os.utime(stamp, (at, at))
    _run_dir(tmp_path, "drift-20261212-010000", {0: True}, created="2026-12-12T01:00:00", purpose="drift")
    with pytest.raises(SystemExit, match="0 runs"):
        read_arms.purpose_run("drift", stamp)
    new = _run_dir(tmp_path, "drift-20261213-060000", {0: True}, created="2026-12-13T06:00:00", purpose="drift")
    # a longer purpose that shares the prefix is not this purpose's run
    _run_dir(tmp_path, "drift-b-20261213-070000", {0: True}, created="2026-12-13T07:00:00", purpose="drift-b")
    assert str(read_arms.purpose_run("drift", stamp)) == new
    _run_dir(tmp_path, "drift-20261213-080000", {0: True}, created="2026-12-13T08:00:00", purpose="drift")
    with pytest.raises(SystemExit, match="2 runs"):
        read_arms.purpose_run("drift", stamp)


def test_an_incomplete_run_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    stamp = tmp_path / "start"
    stamp.touch()
    at = time.mktime(time.strptime("2026-12-13T06:00:00", "%Y-%m-%dT%H:%M:%S"))
    os.utime(stamp, (at, at))
    d = tmp_path / _run_dir(tmp_path, "gen-20261213-060000", {480: True, 481: False, 482: True}, purpose="gen")
    assert read_arms.purpose_run("gen", stamp, seed_base=7, start_index=480, games=3) == Path("data/runs/gen-20261213-060000")
    with pytest.raises(SystemExit, match="seed base"):
        read_arms.purpose_run("gen", stamp, seed_base=8)
    with pytest.raises(SystemExit, match="not 3 from 0"):
        read_arms.purpose_run("gen", stamp, start_index=0, games=3)
    # the harness was stopped with a game outstanding and exited 0: the manifest asks for four
    (d / "run.json").write_text(json.dumps({**json.loads((d / "run.json").read_text()), "games": 4}))
    with pytest.raises(SystemExit, match="1 of 4 games neither played nor skipped"):
        read_arms.purpose_run("gen", stamp)
    # a game the harness gave up on is accounted for
    (d / "skips.json").write_text(json.dumps({"indices": [483]}))
    assert read_arms.purpose_run("gen", stamp).name == "gen-20261213-060000"
    # the workers' own files, where on disk, must agree (the resume check)
    inv = d / "workers/inv-0000"
    inv.mkdir(parents=True)
    (inv / "games.jsonl").write_text('{"i": 480}\n{"i": 481}\n')
    with pytest.raises(SystemExit, match="still to play"):
        read_arms.purpose_run("gen", stamp)
    (inv / "games.jsonl").write_text('{"i": 480}\n{"i": 481}\n{"i": 482}\n')
    assert read_arms.purpose_run("gen", stamp).name == "gen-20261213-060000"
    (d / "games.jsonl").unlink()
    with pytest.raises(SystemExit, match="no games.jsonl"):
        read_arms.purpose_run("gen", stamp)


def test_a_reads_arms_are_checked_complete(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    dirs = _read_on_file(tmp_path, "promo-x")
    man = tmp_path / dirs[1] / "run.json"
    man.write_text(json.dumps({**json.loads(man.read_text()), "games": 2}))
    with pytest.raises(SystemExit, match="not complete"):
        read_arms.read_arms("promo-x", None, 7)


def _bash(script: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", f"cd {REPO}; source scripts/read_lib.sh\n{script}"], capture_output=True, text=True,
                          env={**os.environ, "PY": sys.executable})


def test_a_failed_pairing_fails_the_script(tmp_path):
    a = tmp_path / _run_dir(tmp_path, "xarm-s0-20261213-060000", {0: True, 1: False, 2: True})
    b = tmp_path / _run_dir(tmp_path, "yarm-s0-20261213-070000", {0: False, 1: False, 2: True})
    c = tmp_path / _run_dir(tmp_path, "zarm-s0-20261213-080000", {0: False, 1: False, 2: True}, seed_base=8)
    out = tmp_path / "paired.txt"
    got = _bash(
        "set -e\n"  # pair_into returns 0 on a failure, so a caller under set -e goes on to the gate
        f'pair_into {out} "x minus y" {a} {b}\n'
        "pairs_ok || exit 9\n"
        f'pair_into {out} "x minus z" {a} {c}\n'
        f'pair_into {out} "x minus nothing" {a} ""\n'
        f'pair_into {out} "x minus itself" {a} {a}\n'
        f'pair_into {tmp_path}/no-such-dir/paired.txt "x minus y, nowhere to write" {a} {b}\n'
        f'pair_into {out} "x minus y again" {a} {b}\n'
        "echo the stages after a failed pairing still run\n"
        "pairs_ok || exit 1\n"
        "echo not reached\n"
    )
    assert got.returncode == 1
    assert "still run" in got.stdout and "not reached" not in got.stdout
    assert "FAILED pairing (exit status 1): x minus z" in got.stderr and "x minus nothing" in got.stderr
    assert "FAILED pairing (t is not finite): x minus itself" in got.stderr
    assert "FAILED pairing (could not write" in got.stderr and "nowhere to write" in got.stderr
    assert "4 report step(s) did not read" in got.stderr and "x minus y again" not in got.stderr
    text = out.read_text()
    assert "## x minus y\npaired games: 3" in text and "seed_base mismatch" in text


def test_a_report_cell_reads_or_fails(tmp_path):
    a = tmp_path / _run_dir(tmp_path, "xarm-s0-20261213-060000", {0: True, 1: False, 2: True})
    b = tmp_path / _run_dir(tmp_path, "yarm-s0-20261213-070000", {0: False, 1: False, 2: True})
    got = _bash(f'paired_cell {tmp_path}/p.txt {a} {b}; echo "rc=$?"')
    assert got.stdout.startswith("A - B: +33.33pp") and "rc=0" in got.stdout
    assert "paired games: 3" in (tmp_path / "p.txt").read_text()
    for bad in (f"paired_cell {tmp_path}/p.txt {a} {a}",              # no variance: t is not finite
                f"paired_cell {tmp_path}/p.txt {a} {tmp_path}/none",  # the producer fails
                f"paired_cell {tmp_path}/none/p.txt {a} {b}",         # the comparison reads and cannot be written
                f"winrate_cell x {tmp_path}/none {tmp_path}/w.json {tmp_path}/w.err"):
        got = _bash(f'{bad}; echo "rc=$?"')
        assert got.stdout == "rc=1\n", bad


def test_the_promotion_read_is_done_only_when_its_reports_read(tmp_path):
    """The script with stand-ins for its helpers: a Monte Carlo stage whose report fails is not marked done and
    is run again on relaunch, and a report file that cannot be written fails the script."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    for name in ("m13_promo_read.sh", "read_lib.sh"):
        (repo / "scripts" / name).write_text((REPO / "scripts" / name).read_text())
    # the child stage: its games are "on disk" at once; its report fails while $OUT_DIR/fail-report exists
    (repo / "scripts/m13_mc.sh").write_text(
        'mkdir -p "$OUT_DIR"; rm -f "$OUT_DIR/DONE"; echo call >> "$OUT_DIR/calls"\n'
        'echo "data/runs/mc-s0,data/runs/mc-s1" > "$OUT_DIR/$TAG.done"\n'
        '[[ -f "$OUT_DIR/fail-report" ]] && exit 4\necho OK > "$OUT_DIR/DONE"\n')
    py = tmp_path / "py"
    py.write_text('case "$1" in *paired_arms.py) echo "A - B: +1.00pp ± 0.50 (t=2.00, 1 up / 0 down)";; '
                  '*) echo "winrate 0.5000 ± 0.0100";; esac\n')
    ckpt = tmp_path / "x.pt"
    ckpt.touch()
    out = tmp_path / "out"
    (out / "mc").mkdir(parents=True)
    (out / "mc/fail-report").touch()
    env = {**os.environ, "REPO": str(repo), "OUT_DIR": str(out), "STAGES": "mc", "PY": f"bash {py}"}

    def run() -> int:
        return subprocess.run(["bash", str(repo / "scripts/m13_promo_read.sh"), "t", str(ckpt)], capture_output=True, env=env).returncode

    assert run() == 4 and not (out / "mc.done").exists() and not (out / "DONE").exists()
    assert run() == 4 and (out / "mc/calls").read_text().count("call") == 2  # the relaunch came back to the stage
    (out / "mc/fail-report").unlink()
    assert run() == 0 and (out / "DONE").exists() and (out / "mc.done").exists()
    assert "| mc | winrate 0.5000 ± 0.0100 | winrate 0.5000 ± 0.0100 | A - B: +1.00pp" in (out / "promo.md").read_text()
    assert run() == 0 and (out / "mc/calls").read_text().count("call") == 3  # both markers: the stage is skipped
    # the arms marker without the child's DONE is not done
    (out / "mc/DONE").unlink()
    assert run() == 0 and (out / "mc/calls").read_text().count("call") == 4
    # a report that cannot be written
    (out / "promo.md").unlink()
    (out / "promo.md").mkdir()
    assert run() == 4 and not (out / "DONE").exists()


# ---- the lookahead pilot's additions: bounds, reads on several bases, report reads, the pilot's arm file ----

def test_a_strict_max_and_its_inclusive_form_at_the_bound():
    # the plan's line 5: "a loss at t under -2"; t = -2 exactly is not under it
    rule = {"id": "loss", "stat": "t", "max": -2}
    assert acr.rule_outcome(rule, {"paired_delta": 0.0, "t": 0.0}, {}, exact=(-0.01, -2.0))[0] == "not triggered"
    assert acr.rule_outcome(rule, {"paired_delta": 0.0, "t": 0.0}, {}, exact=(-0.01, -2.0001))[0] == "TRIGGERED"
    # "at or under one half": the bound itself triggers with max_inclusive, and the test prints it
    half = {"id": "half", "stat": "delta_pp", "max": 0, "max_inclusive": True}
    assert acr.rule_outcome(half, {}, {}, exact=(0.0, 0.0)) == ("TRIGGERED", "the paired difference in points = +0.00")
    assert acr.rule_outcome(half, {}, {}, exact=(0.000001, 1.0))[0] == "not triggered"
    assert acr.rule_band(half) == "≤ 0" and acr.rule_band(rule) == "< -2"


def test_a_strict_min_on_a_magnitude():
    # "more than 2 points" from the teacher's pass rate, either way
    rule = {"id": "gap", "stat": "pass_gap_pp", "abs": True, "min": 2, "min_exclusive": True}
    read = {"stats": {"pass_gap_pp": -2.0}}
    assert acr.rule_outcome(rule, read, {}) == ("not triggered", "\\|pass_gap_pp\\| = 2.00")  # a table cell
    assert acr.rule_outcome(rule, {"stats": {"pass_gap_pp": -2.01}}, {})[0] == "TRIGGERED"
    assert acr.rule_outcome(rule, {"stats": {"pass_gap_pp": 2.01}}, {})[0] == "TRIGGERED"
    assert acr.rule_band(rule) == "magnitude > 2"
    assert acr.rule_band({"min": float("-inf")}) == "any"


def test_a_read_with_no_finite_statistic_is_unreadable_and_holds_the_close():
    rule = {"id": "gap", "stat": "pass_gap_pp", "min": 2}
    for stats in ({}, {"pass_gap_pp": None}, {"pass_gap_pp": float("nan")}, {"pass_gap_pp": "2"}):
        assert acr.rule_outcome(rule, {"stats": stats}, {})[0] == "UNREADABLE", stats
    t_rule = {"id": "t", "stat": "t", "max": -2}
    assert acr.rule_outcome(t_rule, {"paired_delta": 0, "t": 0}, {}, exact=(0.0, float("nan")))[0] == "UNREADABLE"
    # an absent read is not unreadable: it was not run
    assert acr.rule_outcome(rule, None, {})[0] == "NOT READ"
    assert acr.rule_outcome(rule, {"omitted": "the lift was confirmed"}, {}) == ("OMITTED", "the lift was confirmed")


def _arm(root: Path, text: str, name: str = "x") -> None:
    (root / "docs/data/arms").mkdir(parents=True, exist_ok=True)
    (root / "docs/data/arms" / f"{name}.yaml").write_text(text)


def test_an_unreadable_rule_fails_the_close_and_an_omitted_one_does_not(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    (tmp_path / "data/runs").mkdir(parents=True)
    (tmp_path / "data/runs/q.json").write_text(json.dumps({"stats": {}, "verdict": "no-read"}))
    _arm(tmp_path, "arm: x\nadr: ADR-0\nreads:\n"
         "  - {id: q, kind: report, ckpt: c, ref: r, report: data/runs/q.json}\n"
         "  - {id: o, kind: report, ckpt: c, ref: r, report: data/runs/o.json, omitted: the tranche was not needed}\n"
         "rules:\n  - {id: r1, source: s, read: q, stat: capped, min: 1, then: x}\n"
         "  - {id: r2, source: s, read: o, stat: capped, min: 1, then: x}\n")
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "x", "--dry-run"])
    with pytest.raises(SystemExit) as e:
        acr.main()
    assert e.value.code == 3
    out, err = capsys.readouterr()
    assert "**UNREADABLE**" in out and "**OMITTED**" in out and "OMITTED: the tranche was not needed" in out
    assert "r1" in err and "r2" not in err


def _pilot_pair(root: Path, bases=(11, 12), a_res=("WLWW", "WWLW"), b_res=("LLWL", "LWWL")):
    a, b = [], []
    for base in bases:
        for seat in (0, 1):
            a.append(str(pilot_run(root, f"data/runs/xarm-s{seat}-{base}0613-060000", base, seat, a_res[seat]).relative_to(root)))
            b.append(str(pilot_run(root, f"data/runs/yarm-s{seat}-{base}0613-070000", base, seat, b_res[seat]).relative_to(root)))
    return a, b


def test_a_read_on_two_bases_records_both_and_prints_each_apart(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b = _pilot_pair(tmp_path)
    spec = {"id": "two", "kind": "paired", "a": a, "b": b, "seed_bases": [11, 12]}
    r = acr.paired_read(spec)
    assert r is not None
    assert r["seed_bases"] == [11, 12] and r["seed_base"] is None and set(r["by_base"]) == {"11", "12"}
    # seat 0: W-L, L-L, W-W, W-L; seat 1: W-L, W-W, L-W, W-L: 3 of 8 up
    assert r["by_base"]["11"]["paired_n"] == 8 and r["by_base"]["11"]["paired_delta"] == pytest.approx(0.375)
    assert r["paired_n"] == 16 and r["paired_se_matchup"] > 0
    lines = acr.base_lines([spec], {"two": r})
    assert lines[-1].startswith("- `two`: 11: +37.50") and "; 12: " in lines[-1] and "; pooled: " in lines[-1]
    # the runs in another order pair the same way: they pair by (seed base, seat), not by position
    again = acr.paired_read({**spec, "b": list(reversed(b))})
    assert again is not None and again["paired_delta"] == r["paired_delta"] and again["paired_se"] == r["paired_se"]
    # one base: no by-base block, the base named in the line
    one = acr.paired_read({**spec, "a": a[:2], "b": b[:2], "seed_bases": [11]})
    assert one is not None and "by_base" not in one and one["seed_base"] == 11
    assert acr.base_lines([{**spec, "seed_bases": [11]}], {"two": one})[-1].startswith("- `two`: 11: +37.50 ± ")
    # the keys added since records began leave a record's date where it was
    old = {k: v for k, v in one.items() if k not in acr.ADDED_KEYS}
    assert acr.record_date({**old, "date": "2026-12-01"}, one, "2026-12-14") == "2026-12-01"


def test_a_declared_read_refuses_every_pairing_but_the_right_one(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b = _pilot_pair(tmp_path)
    spec = {"id": "two", "kind": "paired", "a": a, "b": b, "seed_bases": [11, 12]}
    for bad, match in (({"seed_bases": [11, 13]}, "declares"),
                       ({"a": a + a[:1]}, "both seed base 11, seat 0"),
                       ({"a": a[:3], "b": b[:3]}, "lacks a seat"),
                       ({"a": a[:2], "b": b[2:]}, "other \\(seed base, seat\\) keys")):
        with pytest.raises(SystemExit, match=match):
            acr.paired_read({**spec, **bad})
    # a game missing from a range, a wrong seed, other decks, another jar
    games = tmp_path / a[0] / "games.jsonl"
    keep = games.read_text()
    games.write_text("".join(keep.splitlines(keepends=True)[1:]))
    with pytest.raises(SystemExit, match="neither played nor skipped"):
        acr.paired_read(spec)
    rows = [json.loads(x) for x in keep.splitlines()]
    games.write_text("".join(json.dumps({**r, "seed": r["seed"] + (r["i"] == 1)}) + "\n" for r in rows))
    with pytest.raises(SystemExit, match="not seed base 11's"):
        acr.paired_read(spec)
    games.write_text("".join(json.dumps({**r, "decks": list(reversed(r["decks"]))}) + "\n" for r in rows))
    with pytest.raises(SystemExit, match="not its scheduled row"):
        acr.paired_read(spec)
    games.write_text("".join(json.dumps({k: v for k, v in r.items() if k != "seed"}) + "\n" for r in rows))
    with pytest.raises(SystemExit, match="has no seed"):
        acr.paired_read(spec)
    games.write_text(keep)
    m = json.loads((tmp_path / b[0] / "run.json").read_text())
    (tmp_path / b[0] / "run.json").write_text(json.dumps({**m, "jar_sha256": "k" * 64}))
    with pytest.raises(SystemExit, match="jar_sha256"):
        acr.paired_read(spec)


def test_a_report_read_and_its_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    spec = {"id": "rec", "kind": "report", "report": "data/runs/r.json", "expect": {"seed_bases": [20270501]}}
    assert acr.report_read(spec) is None
    (tmp_path / "data/runs").mkdir(parents=True)
    rep = {"stats": {"weighted_recall": 0.79}, "rows": {}, "identity": {"seed_bases": [20270501]}}
    (tmp_path / "data/runs/r.json").write_text(json.dumps(rep))
    r = acr.report_read(spec)
    assert r is not None and r["stats"] == {"weighted_recall": 0.79}
    rule = {"id": "under", "stat": "weighted_recall", "max": 0.8}
    assert acr.rule_outcome(rule, r, {}) == ("TRIGGERED", "weighted_recall = +0.79")
    # a stale report at the path (a smoke's, on another base) is refused
    (tmp_path / "data/runs/r.json").write_text(json.dumps({**rep, "identity": {"seed_bases": [20270590]}}))
    with pytest.raises(SystemExit, match="another read's report"):
        acr.report_read(spec)
    (tmp_path / "data/runs/r.json").write_text(json.dumps({"rows": {}}))
    with pytest.raises(SystemExit, match="no stats"):
        acr.report_read(spec)


def test_a_head_to_heads_report_must_be_the_expected_one(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    (tmp_path / "data/runs").mkdir(parents=True)
    rep = {"a": "dose.pt", "b": "teacher.pt", "seed_base": 20270513, "games_scored": 10, "a_score": 0.55, "se": 0.02,
           "t_vs_half": 2.5, "draws": 0, "crashes": 0, "arm_dirs": {}}
    (tmp_path / "data/runs/h.json").write_text(json.dumps(rep))
    spec = {"id": "h", "kind": "h2h", "report": "data/runs/h.json", "expect": {"seed_base": 20270513, "b": "teacher.pt"}}
    assert acr.h2h_read(spec)["score"] == 0.55
    (tmp_path / "data/runs/h.json").write_text(json.dumps({**rep, "seed_base": 20261115}))
    with pytest.raises(SystemExit, match="seed_base"):
        acr.h2h_read(spec)


def test_the_seed_manifest_is_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    (tmp_path / "data/pool").mkdir(parents=True)
    (tmp_path / "data/pool/p.txt").write_text("a.dck\tb.dck\n")
    import hashlib

    good = hashlib.sha256(b"a.dck\tb.dck\n").hexdigest()
    acr.check_seeds("x", {"gen": {"seed_base": 1, "pairs": "data/pool/p.txt", "sha256": good}, "flags": "-search"})
    for bad, match in (({"gen": {"seed_base": "1"}}, "integer"), ({"gen": {"sha256": "abc"}}, "64 hex"),
                       ({"gen": {"seed_bases": [1, "2"]}}, "list of integers"), ([], "mapping"),
                       ({"gen": {"pairs": "data/pool/p.txt", "sha256": "0" * 64}}, "does not hash")):
        with pytest.raises(SystemExit, match=match):
            acr.check_seeds("x", bad)


def test_a_paired_reads_rule_names_t_or_the_difference(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    arm = ("arm: x\nadr: ADR-0\nreads:\n  - {id: p, kind: paired, ckpt: c, ref: r, a: [], b: []}\n"
           "  - {id: q, kind: report, ckpt: c, ref: r, report: data/runs/q.json}\n"
           "rules:\n  - {id: r1, source: s, read: p, stat: capped, min: 1, then: x}\n")
    _arm(tmp_path, arm)
    with pytest.raises(SystemExit, match="t or delta_pp"):
        acr.load_arm("x")
    _arm(tmp_path, arm.replace("read: p,", "read: q,"))
    assert acr.load_arm("x")["rules"][0]["stat"] == "capped"
    _arm(tmp_path, arm.replace(", report: data/runs/q.json", ""))
    with pytest.raises(SystemExit, match="names its report file"):
        acr.load_arm("x")


# the pilot's arm file as it stood before its close, every read unfilled: the close (12-14) filled the real file
PILOT = REPO / "tests/fixtures/v2-lookahead-pilot.prerun.yaml"
PILOT_CLOSED = REPO / "docs/data/arms/v2-lookahead-pilot.yaml"


def test_the_pilots_fixture_is_the_closed_arm_file_before_its_fill():
    import yaml

    pre, closed = yaml.safe_load(PILOT.read_text()), yaml.safe_load(PILOT_CLOSED.read_text())
    assert pre["seeds"] == closed["seeds"] and pre["rules"] == closed["rules"]
    assert [r["id"] for r in pre["reads"]] == [r["id"] for r in closed["reads"]]
    assert all(r["kind"] == c["kind"] and r.get("seed_bases") == c.get("seed_bases")
               for r, c in zip(pre["reads"], closed["reads"], strict=True))


def test_the_pilots_arm_file_reads_nothing_before_its_runs(tmp_path, monkeypatch, capsys):
    (tmp_path / "docs/data/arms").mkdir(parents=True)
    (tmp_path / "docs/data/arms" / PILOT_CLOSED.name).write_text(PILOT.read_text())
    monkeypatch.setattr(acr, "REPO", tmp_path)
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "v2-lookahead-pilot", "--dry-run"])
    acr.main()
    out = capsys.readouterr().out
    arm = acr.load_arm("v2-lookahead-pilot")
    rows = [line for line in out.splitlines() if line.startswith("| `") and " on `" in line]
    assert len(rows) == len(arm["rules"]) >= 30 and all("**NOT READ**" in line for line in rows)
    # every paired read records its seed bases
    assert all(r.get("seed_bases") for r in arm["reads"] if r["kind"] == "paired")


def _outcomes(arm: dict, read: str, delta_pp: float, t: float) -> set[str]:
    return {r["id"] for r in arm["rules"] if r["read"] == read
            and acr.rule_outcome(r, {"paired_delta": 0, "t": 0}, {}, exact=(delta_pp / 100, t))[0] == "TRIGGERED"}


def test_the_pilots_lines_trigger_one_rule_each_at_their_boundaries(monkeypatch):
    monkeypatch.setattr(acr, "REPO", REPO)
    arm = acr.load_arm("v2-lookahead-pilot")
    # line 1: t = 1 is the near miss, t = 2 the confirmation; exactly one rule a value
    for t, want in ((0.999, "lift-unconfirmed"), (1.0, "lift-near-miss"), (1.999, "lift-near-miss"), (2.0, "lift-confirmed")):
        assert _outcomes(arm, "la-lift", 1.0, t) == {want}, t
    for t, want in ((1.999, "lift-pooled-unconfirmed"), (2.0, "lift-pooled-confirmed")):
        assert _outcomes(arm, "la-lift-pooled", 1.0, t) == {want}, t
    # lines 2 to 4 on each dose, and on its doubling
    for dose in ("T05", "T025"):
        for d, want in ((0.2999, "under-fail-line"), (0.3, "unclear"), (0.9999, "unclear"), (1.0, "pass")):
            assert _outcomes(arm, f"la-{dose}-plain", d, 1.0) == {f"{dose}-{want}"}, (dose, d)
        for d, want in ((0.2999, "fail"), (0.3, "unclear"), (1.0, "pass")):
            assert _outcomes(arm, f"la-{dose}-doubled", d, 1.0) == {f"{dose}-doubled-{want}"}, (dose, d)
    # line 5: a score of one half exactly is said aloud and does not suspend; t under -2 suspends
    assert _outcomes(arm, "la-h2h", 0.0, -2.0) == {"h2h-at-or-under-half"}
    assert _outcomes(arm, "la-h2h", -0.5, -2.0001) == {"h2h-at-or-under-half", "h2h-clear-loss"}
    assert _outcomes(arm, "la-h2h", 0.01, 0.1) == set()
    # line 6 decides nothing, so it triggers on every read: its resolution names where it was reported
    assert _outcomes(arm, "la-precon", -5.0, -3.0) == {"precon-reported"}
    # the shakedown's stops and the recall, on their reports
    shake = {r["id"]: r for r in arm["rules"] if r["read"] == "la-T05-shakedown"}

    def stops(**stats):
        base = {"capped": 9, "crashes": 0, "first_veto_pct": 3.49, "pass_gap_pp": 2.0}
        return {k for k, r in shake.items() if acr.rule_outcome(r, {"stats": {**base, **stats}}, {})[0] == "TRIGGERED"}
    assert stops() == set()
    assert stops(capped=10) == {"T05-shakedown-capped"} and stops(crashes=1) == {"T05-shakedown-crash"}
    assert stops(first_veto_pct=3.5) == {"T05-shakedown-veto"} and stops(pass_gap_pp=-2.01) == {"T05-shakedown-pass"}
    assert stops(pass_gap_pp=None) == set()  # unreadable, which holds the close: never a clear stop
    assert {r["id"] for r in shake.values() if acr.rule_outcome(r, {"stats": {}}, {})[0] == "UNREADABLE"} == set(shake)
    recall = next(r for r in arm["rules"] if r["id"] == "gen-recall-under-80")
    assert acr.rule_outcome(recall, {"stats": {"weighted_recall": 0.8}}, {})[0] == "not triggered"
    assert acr.rule_outcome(recall, {"stats": {"weighted_recall": 0.7999}}, {})[0] == "TRIGGERED"


def test_an_omitted_paired_read_and_a_missing_clustered_error_print(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b = _pilot_pair(tmp_path)
    spec = {"id": "two", "kind": "paired", "a": a, "b": b, "seed_bases": [11, 12]}
    r = acr.paired_read(spec)
    assert r is not None
    # an omitted paired read that declares its bases prints nothing here, and does not stop the packet
    omitted = {"id": "o", "kind": "paired", "a": [], "b": [], "seed_bases": [11]}
    assert acr.base_lines([omitted, spec], {"o": {"omitted": "not needed"}, "two": r})[-1].startswith("- `two`:")
    # a read whose clustered error is not available prints it as n/a
    r2 = {**r, "paired_se_matchup": None, "t_matchup": None,
          "by_base": {k: {**v, "paired_se_matchup": None} for k, v in r["by_base"].items()}}
    assert "± n/a by matchup" in acr.base_lines([spec], {"two": r2})[-1]
    # a base with one scored pair, or none, has no error and does not divide by it
    assert acr._base_figures([0.5], [("a", "b")]) == {"paired_n": 1, "paired_delta": 0.5, "paired_se": None, "t": None,
                                                       "paired_se_matchup": None, "t_matchup": None}
    assert acr._base_figures([], [])["paired_delta"] is None


def test_a_legacy_paired_read_writes_no_nan(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    # records with no decks: every game in one cluster, so the clustered error is not finite
    a = _run_dir(tmp_path, "xarm-s0-20261213-060000", {0: True, 1: False, 2: True, 3: True})
    b = _run_dir(tmp_path, "yarm-s0-20261213-070000", {0: False, 1: False, 2: True, 3: False})
    r = acr.paired_read({"id": "p", "kind": "paired", "a": [a], "b": [b]})
    assert r is not None and r["paired_se_matchup"] is None and r["t_matchup"] is None
    r.pop("_delta")
    r.pop("_t")
    json.dumps(r, allow_nan=False)


def test_a_record_that_is_not_finite_is_written_null_and_holds_the_close(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    (tmp_path / "data/runs").mkdir(parents=True)
    (tmp_path / "docs/data/reads").mkdir(parents=True)
    (tmp_path / "data/runs/h.json").write_text(json.dumps({"a_score": float("nan"), "se": 0.01, "t_vs_half": float("nan"),
                                                           "games_scored": 10, "seed_base": 5}))
    _arm(tmp_path, "arm: x\nadr: ADR-0\nreads:\n  - {id: h, kind: h2h, ckpt: c, ref: r, report: data/runs/h.json}\n"
         "rules:\n  - {id: r1, source: s, read: h, stat: t, max: -2, then: x}\n")
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "x"])
    with pytest.raises(SystemExit) as e:
        acr.main()
    assert e.value.code == 3
    rec = json.loads((tmp_path / "docs/data/reads/h.json").read_text())
    assert rec["score"] is None and "score" in rec["nonfinite"]
    out = capsys.readouterr().out
    assert "UNREADABLE: " in out and "**UNREADABLE**" in out


def test_the_seed_manifest_checks_a_tables_hashes(tmp_path, monkeypatch):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    acr.check_seeds("x", {"abilities": {"path": "p", "sha256": {"a.json": "0" * 64}}})
    with pytest.raises(SystemExit, match="64 hex digits"):
        acr.check_seeds("x", {"abilities": {"path": "p", "sha256": {"a.json": "nothex"}}})
    with pytest.raises(SystemExit, match="64 hex digits"):
        acr.check_seeds("x", {"abilities": {"path": "p", "sha256": {}}})


def _pilot_close(tmp_path: Path, keep: set[str], fill=None) -> dict:
    """The pilot's arm file under tmp_path with every read but `keep` omitted, and `fill` applied to the reads."""
    import yaml

    arm = yaml.safe_load(PILOT.read_text())
    for r in arm["reads"]:
        if r["id"] not in keep:
            r["omitted"] = "its condition did not hold"
        if fill and r["id"] in fill:
            r.update(fill[r["id"]])
    (tmp_path / "docs/data/arms").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs/data/arms" / PILOT_CLOSED.name).write_text(yaml.safe_dump(arm, sort_keys=False))
    return arm


def _close(monkeypatch, *flags) -> int:
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "v2-lookahead-pilot", "--dry-run", *flags])
    try:
        acr.main()
    except SystemExit as e:
        return int(e.code or 0)
    return 0


def _verified(root: Path, runs: list[str], sha: str, name: str, role: str = "plain") -> str:
    """A completion record, as the drivers write it, over `runs`: its manifest, and a passing verify report of
    those runs in `role`."""
    import hashlib

    ver = root / f"data/runs/{name}.verify.json"
    ver.write_text(json.dumps({"ok": True, "problems": [], "arm": role, "runs": {Path(r).name: {} for r in runs}}))
    man = root / f"data/runs/{name}.manifest.json"
    man.write_text(json.dumps({"tranche": "gen", "role": "teacher"}))
    rec = root / f"data/runs/{name}.done.json"
    rec.write_text(json.dumps({"runs": runs, "ckpt_sha256": sha, "role": role,
                               "verify": str(ver.relative_to(root)), "verify_sha256": hashlib.sha256(ver.read_bytes()).hexdigest(),
                               "manifest": str(man.relative_to(root)),
                               "manifest_sha256": hashlib.sha256(man.read_bytes()).hexdigest()}))
    return str(rec.relative_to(root))


def _applicable(monkeypatch, required: dict[str, bool], expect: dict, digests: dict | None = None) -> None:
    """The pilot's evidence, as lookahead_reads.pilot_applicability reads it, replaced for a close test: the recall
    the decision verified is the file on disk as it is when the close reads it, unless `digests` names another."""
    import hashlib

    import yaml

    ids = [r["id"] for r in yaml.safe_load(PILOT.read_text())["reads"]]

    def ev(*a, **k):
        recall = acr.REPO / "data/runs/recall.json"
        d = digests if digests is not None else (
            {"la-gen-recall": hashlib.sha256(recall.read_bytes()).hexdigest()} if recall.exists() else {})
        return {"required": {i: (required.get(i, False), "its condition held" if required.get(i)
                                 else "its condition did not hold") for i in ids},
                "expect": expect, "digests": d, "outcomes": {}}

    monkeypatch.setattr(lr, "pilot_applicability", ev)


def _lift_fill(tmp_path: Path):
    a, b = _pilot_pair(tmp_path, bases=(20270501,))
    va, vb = _verified(tmp_path, a, "a" * 64, "search", "searched"), _verified(tmp_path, b, "a" * 64, "plain")
    rec = {"stats": {"weighted_recall": 0.95}, "identity": {"runs": a, "seed_bases": [20270501]}}
    (tmp_path / "data/runs/recall.json").write_text(json.dumps(rec))
    exp = {"a_ckpt_sha256": "a" * 64, "b_ckpt_sha256": "a" * 64, "a_role": "searched", "b_role": "plain"}
    fill = {"la-lift": {"a": a, "b": b, "verified": {"a": [va], "b": [vb]}, "expect": exp},
            "la-gen-recall": {"report": "data/runs/recall.json", "expect": {"seed_bases": [20270501], "runs": a}}}
    evidence = {"la-lift": {"a": a, "b": b, **exp}, "la-gen-recall": {"runs": a, "seed_bases": [20270501]}}
    return a, b, va, vb, fill, evidence


def _held(capsys) -> list[str]:
    return [x for x in capsys.readouterr().err.splitlines() if x.startswith("HELD")]


def test_the_pilots_packet_with_every_conditional_read_omitted(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b = _pilot_pair(tmp_path, bases=(20270501,))
    _pilot_close(tmp_path, {"la-lift"}, {"la-lift": {"a": a, "b": b}})
    assert _close(monkeypatch) == 3  # one of the lift's lines triggers, with no resolution yet
    out = capsys.readouterr().out
    assert "- `la-lift`: 20270501:" in out and out.count("**OMITTED**") >= 20
    # the strict close holds a read whose arms no completion record names, and one that is missing
    assert _close(monkeypatch, "--strict") == 3
    err = capsys.readouterr().err
    assert "la-lift: no completion records" in err
    _pilot_close(tmp_path, {"la-lift", "la-gen-recall"}, {"la-lift": {"a": a, "b": b}})
    assert _close(monkeypatch, "--strict") == 3
    assert "la-gen-recall: MISSING" in capsys.readouterr().err


def test_the_strict_close_pins_each_reads_identity(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b, va, vb, fill, evidence = _lift_fill(tmp_path)
    _applicable(monkeypatch, {"la-lift": True, "la-gen-recall": True}, evidence)
    keep = {"la-lift", "la-gen-recall"}
    _pilot_close(tmp_path, keep, {**fill, "la-gen-recall": {**fill["la-gen-recall"], "expect": {"seed_bases": [20270501]}}})
    _close(monkeypatch, "--strict")
    err = capsys.readouterr().err
    assert "la-gen-recall: its expect does not name the report's runs" in err and "la-lift" not in err.split("OPEN")[0]
    # a record naming other runs, another checkpoint, another role: each holds the close
    for change, match in (({"verified": {"a": [va], "b": [va]}}, "side b's completion records name other runs"),
                          ({"expect": {**fill["la-lift"]["expect"], "a_ckpt_sha256": "b" * 64}}, "side a's arms serve"),
                          ({"expect": {**fill["la-lift"]["expect"], "b_role": "searched"}}, "side b's arms are ['plain']"),
                          # a list names every file a side played under: one too many holds it, the exact set passes
                          ({"expect": {**fill["la-lift"]["expect"], "a_ckpt_sha256": ["a" * 64, "b" * 64]}},
                           "side a's arms serve"),
                          ({}, None)):
        _pilot_close(tmp_path, keep, {**fill, "la-lift": {**fill["la-lift"], **change}})
        _close(monkeypatch, "--strict")
        held = _held(capsys)
        assert held == [] if match is None else any(match in x for x in held), (match, held)
    # a list that is exactly the files a side played under passes the check of its arms (a pooled side over two
    # files of one network: the second round's first-step read)
    listed = {**fill["la-lift"]["expect"], "a_ckpt_sha256": ["a" * 64]}
    assert acr.verified_problems({"id": "la-lift", **fill["la-lift"], "expect": listed}) == []
    # two files on one side pass only as one network: read from disk, one state dict and one serving config
    import hashlib

    import torch

    def ckpt(name, w, alloc, arch="x"):
        path = tmp_path / name
        torch.save({"model": {"w": torch.tensor([w])}, "config": {"arch": arch, "alloc_fit": alloc}}, path)
        return hashlib.sha256(path.read_bytes()).hexdigest(), str(path)

    first, copy, other, served = ckpt("first.pt", 1.0, None), ckpt("copy.pt", 1.0, 0.0128), ckpt("other.pt", 2.0, None), \
        ckpt("served.pt", 1.0, None, arch="y")
    assert first[0] != copy[0]
    assert acr.one_network_problems("r: side a", dict([first, copy])) == []
    assert "not one network" in acr.one_network_problems("r: side a", dict([first, other]))[0]
    assert "serving configs differ" in acr.one_network_problems("r: side a", dict([first, served]))[0]
    assert "is gone, or is not" in acr.one_network_problems("r: side a", {"f" * 64: first[1]})[0]
    assert "is gone, or is not" in acr.one_network_problems("r: side a", {first[0]: None})[0]
    # the strict close reaches that check: a side whose records name two files that are not on disk is held
    vb2 = _verified(tmp_path, a, "b" * 64, "search2", "searched")
    two = {"id": "la-lift", **fill["la-lift"], "verified": {"a": [va, vb2], "b": [vb]},
           "expect": {**fill["la-lift"]["expect"], "a_ckpt_sha256": ["a" * 64, "b" * 64]}}
    assert any("is gone, or is not" in x for x in acr.verified_problems(two))
    # a verify report changed since its record, or a manifest: each holds it
    for f in ("search.verify.json", "plain.manifest.json"):
        old = (tmp_path / "data/runs" / f).read_text()
        (tmp_path / "data/runs" / f).write_text(json.dumps({"ok": False}))
        _pilot_close(tmp_path, keep, fill)
        _close(monkeypatch, "--strict")
        assert any("changed or is gone" in x for x in _held(capsys)), f
        (tmp_path / "data/runs" / f).write_text(old)


def test_the_strict_close_refuses_what_the_evidence_does_not_say(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b, va, vb, fill, evidence = _lift_fill(tmp_path)
    keep = {"la-lift", "la-gen-recall"}
    _applicable(monkeypatch, {"la-lift": True, "la-gen-recall": True}, evidence)
    # the lift's sides swapped, records and roles with them: the evidence's searched side is a
    rev = {"a": b, "b": a, "verified": {"a": [vb], "b": [va]},
           "expect": {**fill["la-lift"]["expect"], "a_role": "plain", "b_role": "searched"}}
    _pilot_close(tmp_path, keep, {**fill, "la-lift": rev})
    _close(monkeypatch, "--strict")
    held = _held(capsys)
    assert any("la-lift: side a is not the evidence's a side" in x for x in held)
    assert any("its expect's a_role is 'plain', the evidence's 'searched'" in x for x in held)
    # a recall without an identity, and one of other runs
    (tmp_path / "data/runs/recall.json").write_text(json.dumps({"stats": {"weighted_recall": 0.95}}))
    _pilot_close(tmp_path, keep, {**fill, "la-gen-recall": {"report": "data/runs/recall.json", "expect": {}}})
    _close(monkeypatch, "--strict")
    assert any("la-gen-recall: data/runs/recall.json carries no identity" in x for x in _held(capsys))
    (tmp_path / "data/runs/recall.json").write_text(json.dumps({"stats": {"weighted_recall": 0.95},
                                                                "identity": {"runs": b, "seed_bases": [20270501]}}))
    _pilot_close(tmp_path, keep, {**fill, "la-gen-recall": {**fill["la-gen-recall"], "expect": {"seed_bases": [20270501], "runs": b}}})
    _close(monkeypatch, "--strict")
    assert any("la-gen-recall: its report's identity has runs" in x for x in _held(capsys))
    # an empty omission, a read omitted that the evidence calls for, and one on file it does not
    _pilot_close(tmp_path, keep, {**fill, "la-lift-pooled": {"omitted": " "}})
    (tmp_path / "data/runs/recall.json").write_text(json.dumps({"stats": {"weighted_recall": 0.95},
                                                                "identity": {"runs": a, "seed_bases": [20270501]}}))
    _close(monkeypatch, "--strict")
    assert any("la-lift-pooled: omitted with no reason" in x for x in _held(capsys))
    _applicable(monkeypatch, {"la-lift": True, "la-gen-recall": True, "la-t2-recall": True}, evidence)
    _pilot_close(tmp_path, keep, fill)
    _close(monkeypatch, "--strict")
    assert any("la-t2-recall: omitted, and the evidence calls for it" in x for x in _held(capsys))
    _applicable(monkeypatch, {"la-lift": True}, evidence)
    _close(monkeypatch, "--strict")
    assert any("la-gen-recall: on file, and the evidence does not call for it" in x for x in _held(capsys))


def test_a_held_strict_close_publishes_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(acr, "REPO", tmp_path)
    a, b, va, vb, fill, evidence = _lift_fill(tmp_path)
    _applicable(monkeypatch, {"la-lift": True, "la-gen-recall": True}, evidence)
    keep = {"la-lift", "la-gen-recall"}
    _pilot_close(tmp_path, keep, {**fill, "la-lift-pooled": {"omitted": ""}})
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", "v2-lookahead-pilot", "--strict"])
    with pytest.raises(SystemExit):
        acr.main()
    assert "no read record and no packet were written" in capsys.readouterr().err
    assert not (tmp_path / "docs/data/reads").exists() or not list((tmp_path / "docs/data/reads").iterdir())
    assert not (tmp_path / "docs/generated/arms/v2-lookahead-pilot.md").exists()


def test_the_strict_close_on_the_pilots_own_evidence(tmp_path, monkeypatch, capsys):
    """The close against pilot_applicability on evidence as the drivers leave it: no dose read, its reads omitted
    with the evidence's reasons; a stopped dose's census statistics the report does not read print NOT APPLICABLE."""
    from _pilot_world import World

    w = World(tmp_path, monkeypatch)
    monkeypatch.setattr(acr, "REPO", tmp_path)
    monkeypatch.setattr(lr, "pilot_seeds", lambda *a, **k: w.seeds)
    w.generation()
    w.fit_grid({"T05": 1500, "T025": None})
    w.shakedown({"T05": "stopped"})
    rep = json.loads((w.shake / "T05.json").read_text())
    rep["stats_unread"] = {"first_veto_pct": "the census is incomplete; the dose stopped on capped",
                           "pass_gap_pp": "the census is incomplete; the dose stopped on capped"}
    lr.write_json(w.shake / "T05.json", rep)
    w.done(w.shake, ["doses.json", "T05.json"])
    ev = lr.pilot_applicability(w.reads, w.shake, w.fit, None, w.gen, w.t2)
    need = sorted(k for k, (v, _) in ev["required"].items() if v)
    assert need == ["la-T05-shakedown", "la-gen-recall", "la-lift"]
    assert "dropped at the fit's selection" in ev["required"]["la-T025-shakedown"][1]
    rel = lambda rs: [str(Path(r)) for r in rs]  # noqa: E731
    g_s, g_p = (json.loads((w.gen / f).read_text()) for f in ("search.done.json", "plain.done.json"))
    tsha = w.seeds["teacher"]["sha256"]
    pilot = "data/runs/lookahead-pilot"
    fill = {"la-lift": {"a": rel(g_s["runs"]), "b": rel(g_p["runs"]),
                        "verified": {"a": [f"{pilot}/gen/search.done.json"], "b": [f"{pilot}/gen/plain.done.json"]},
                        "expect": {k: ev["expect"]["la-lift"][k] for k in ("a_role", "b_role", "a_ckpt_sha256", "b_ckpt_sha256")}},
            "la-gen-recall": {"expect": ev["expect"]["la-gen-recall"]},
            "la-T05-shakedown": {"expect": rep["identity"]}}
    arm = _pilot_close(tmp_path, set(fill), fill)
    for r in arm["reads"]:
        if r["id"] not in fill:
            r["omitted"] = ev["required"][r["id"]][1]
    import yaml

    (tmp_path / "docs/data/arms" / PILOT_CLOSED.name).write_text(yaml.safe_dump(arm, sort_keys=False))
    _close(monkeypatch, "--strict")
    out, err = capsys.readouterr()
    assert [x for x in err.splitlines() if x.startswith("HELD")] == [], err
    assert "**NOT APPLICABLE**" in out and "the census is incomplete" in out
    assert tsha in json.dumps(ev["expect"]["la-lift"])


def _evidence_close(w, ev: dict, tmp_path: Path) -> dict:
    """The pilot's arm file filled from its evidence as the closing session fills it: each read the evidence
    calls for with its runs, completion records and whole identity, every other omitted with the evidence's
    reason."""
    import yaml

    pilot = "data/runs/lookahead-pilot"
    rel = lambda p: str(Path(p).resolve().relative_to(tmp_path.resolve()))  # noqa: E731
    recs = {"la-lift": ([f"{pilot}/gen/search.done.json"], [f"{pilot}/gen/plain.done.json"])}
    for t in ("T05", "T025"):
        recs[f"la-{t}-plain"] = ([f"{pilot}/reads/{t}-{b}.done.json" for b in lr.STRENGTH_BASES],
                                 [f"{pilot}/reads/405-{b}.done.json" for b in lr.STRENGTH_BASES])
        recs[f"la-{t}-precon"] = ([f"{pilot}/reads/pc{t}-20270516.done.json"], [f"{pilot}/reads/pc405-20270516.done.json"])
    arm = yaml.safe_load(PILOT.read_text())
    for r in arm["reads"]:
        rid = r["id"]
        need, why = ev["required"][rid]
        if not need:
            r["omitted"] = why
            continue
        want = ev["expect"][rid]
        if r["kind"] == "paired":
            key = f"la-{w.decide()[1]['dose']}-precon" if rid == "la-precon" else rid
            r.update(a=want["a"], b=want["b"], verified={"a": recs[key][0], "b": recs[key][1]},
                     expect={k: want[k] for k in ("a_role", "b_role", "a_ckpt_sha256", "b_ckpt_sha256")})
        else:
            path = (w.reads / "h2h-report.json") if rid == "la-h2h" else (
                w.gen / "recall.json" if rid == "la-gen-recall" else w.shake / f"{rid.split('-')[1]}.json")
            r.update(report=rel(path), expect=json.loads(path.read_text())["identity"])
    (tmp_path / "docs/data/arms").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs/data/arms" / PILOT_CLOSED.name).write_text(yaml.safe_dump(arm, sort_keys=False))
    return arm


def _write_arm(tmp_path: Path, arm: dict) -> None:
    import yaml

    (tmp_path / "docs/data/arms" / PILOT_CLOSED.name).write_text(yaml.safe_dump(arm, sort_keys=False))


def test_the_strict_close_stands_on_the_decisions_own_evidence(tmp_path, monkeypatch, capsys):
    """Astra's counterexamples on a pass with its head to head and its precon read: each held."""
    import copy

    from _pilot_world import World

    w = World(tmp_path, monkeypatch)
    monkeypatch.setattr(acr, "REPO", tmp_path)
    w.generation()
    w.fit_grid({"T05": 1500, "T025": 2000})
    w.shakedown({"T05": "go", "T025": "go"})
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
    w.h2h("T05")
    w.precon("T05")
    ev = lr.pilot_applicability(w.reads, w.shake, w.fit, None, w.gen, w.t2)
    assert sorted(k for k, (v, _) in ev["required"].items() if v) == [
        "la-T025-plain", "la-T025-shakedown", "la-T05-plain", "la-T05-shakedown", "la-gen-recall", "la-h2h",
        "la-lift", "la-precon"]
    arm = _evidence_close(w, ev, tmp_path)
    _close(monkeypatch, "--strict")
    assert _held(capsys) == []
    # an alternate head to head report of the same identity, zero games scored at 0.99: not the verified file
    alt = json.loads((w.reads / "h2h-report.json").read_text())
    lr.write_json(tmp_path / "alt-h2h.json", {**alt, "games_scored": 0, "a_score": 0.99, "se": 0.0, "t_vs_half": 9.0})
    bad = copy.deepcopy(arm)
    next(r for r in bad["reads"] if r["id"] == "la-h2h")["report"] = "alt-h2h.json"
    _write_arm(tmp_path, bad)
    _close(monkeypatch, "--strict")
    assert any("la-h2h: alt-h2h.json is not the report the decision verified" in x for x in _held(capsys))
    # an alternate recall of 0.01 that leaves its statistic unread
    rec = json.loads((w.gen / "recall.json").read_text())
    lr.write_json(tmp_path / "alt-recall.json", {**rec, "stats": {}, "stats_unread": {"weighted_recall": "x"}})
    bad = copy.deepcopy(arm)
    next(r for r in bad["reads"] if r["id"] == "la-gen-recall")["report"] = "alt-recall.json"
    _write_arm(tmp_path, bad)
    _close(monkeypatch, "--strict")
    held = _held(capsys)
    assert any("leaves ['weighted_recall'] unread" in x for x in held)
    assert any("la-gen-recall: alt-recall.json is not the report the decision verified" in x for x in held)
    # every read omitted with a reason
    bad = copy.deepcopy(arm)
    for r in bad["reads"]:
        r["omitted"] = "not run"
    _write_arm(tmp_path, bad)
    _close(monkeypatch, "--strict")
    assert any("la-lift: omitted, and the evidence calls for it" in x for x in _held(capsys))
    # the lift without its bases and its records: the legacy pairing is not the registered read
    bad = copy.deepcopy(arm)
    lift = next(r for r in bad["reads"] if r["id"] == "la-lift")
    lift.pop("seed_bases")
    lift.pop("verified")
    _write_arm(tmp_path, bad)
    _close(monkeypatch, "--strict")
    held = _held(capsys)
    assert any("la-lift: its seed bases None are not the registered [20270501]" in x for x in held)
    assert any("la-lift: it names no completion records" in x for x in held)
    # a generation run's queue changed after its completion
    _write_arm(tmp_path, arm)
    rd = Path(w.searched[0])
    m = json.loads((rd / "run.json").read_text())
    (rd / "run.json").write_text(json.dumps({**m, "queue": {"group": "another"}}))
    _close(monkeypatch, "--strict")
    assert any("the pilot's evidence does not read" in x for x in _held(capsys))


def test_the_packet_names_each_arms_crashes_and_its_servers_model_errors(tmp_path, monkeypatch):
    """Two closes in two days left the crashes and a model error out of the record: the packet's columns count a
    crash as a void and a model error nowhere. The section names both by arm, once an arm."""
    monkeypatch.setattr(acr, "REPO", tmp_path)
    runs = tmp_path / "data/runs"
    runs.mkdir(parents=True)

    def run(name, games):
        (runs / name).mkdir()
        (runs / name / "games.jsonl").write_text("".join(json.dumps(g) + "\n" for g in games))
        return f"data/runs/{name}"

    won = {"i": 0, "status": "won"}
    a0 = run("xrdA-17arm-s0-20261215-072909", [won, {"i": 989, "status": "crash_or_hang:StackOverflowError"},
                                               {"i": 2290, "status": "crash_or_hang:StackOverflowError"}])
    a1 = run("xrdA-17arm-s1-20261215-072909", [won, {"i": 7, "status": "yield_clock"}])
    b0 = run("xrdB-17arm-s0-20261215-034217", [won, {"i": 3, "status": "capped"}])
    (runs / "xrdA-17-arm-server.log").write_text(
        "[server] ready\n[server] MODEL ERROR on mtg.surface.damage seq=537: ValueError('nothing to decide')\n"
        "  FALLBACK mtg.surface.damage: 1\n")
    (runs / "xrdA-17-arm-server.seg1.log").write_text(
        "[server] MODEL ERROR on mtg.surface.damage seq=9: ValueError('nothing to decide')\n")
    specs = [{"id": "r1", "kind": "paired", "a": [a0, a1], "b": [b0]},
             {"id": "r2", "kind": "paired", "a": [a0, a1], "b": [b0]},  # the same arms in a second read: once each
             {"id": "r3", "kind": "paired", "a": [], "b": [], "omitted": "not run"},
             {"id": "r4", "kind": "report", "report": "x.json"}]
    out = acr.trouble_lines(specs)
    assert "## Crashes and model errors" in out
    rows = [x for x in out if x.startswith("- `")]
    assert rows == [
        "- `xrdA-17`: `StackOverflowError` in s0 games 989, 2290; `yield_clock` in s1 game 7; its server logged "
        "2 model errors on `mtg.surface.damage: ValueError('nothing to decide')`",
        "- `xrdB-17`: no game crashed or voided; no server log on disk"]
    (runs / "xrdB-17-arm-server.log").write_text("[server] ready\n")
    assert acr.trouble_lines(specs)[-1] == "- `xrdB-17`: no game crashed or voided; no model error in its server log"
    assert acr.trouble_lines([specs[3]]) == []
