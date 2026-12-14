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
import read_arms  # noqa: E402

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
