"""Resuming a lookahead pilot read at the game (scripts/final_read.py --resume): an invocation that started a game
it did not finish is found and moved out of the run whole (anvil.training.selfplay.quarantine_unfinished), so no
reader of `workers/` sees it; a read's identity is bound to the queue it launched, and a queue whose runs differ
from it is refused; a merged record is complete only when it holds every index of the range once."""

import json
import sys
from argparse import Namespace
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import final_read  # noqa: E402
import lookahead_reads as lr  # noqa: E402
from _pilot_runs import pilot_run, worker  # noqa: E402

from anvil.training.selfplay import quarantine_unfinished, unfinished_invocations  # noqa: E402


def test_an_unfinished_invocation_is_found_and_moved_out_whole(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WWW")
    worker(run, "inv-000", 7, {0: "W"}, started=(1,))  # killed in game 1, after finishing game 0
    worker(run, "inv-001", 7, {1: "W", 2: "W"})  # the harness's re-queue of the rest
    # a record cut off by the stop is not a finished game
    with open(run / "workers/inv-001/games.jsonl", "a") as fh:
        fh.write('{"i": 3, "seed": 1, "status": "won"')
    w = run / "workers/inv-001/labels.jsonl"
    w.write_text('{"ev":"search","i":3,"seed":1}\n')
    assert unfinished_invocations(run) == {"inv-000": [1], "inv-001": [3]}
    moved = quarantine_unfinished([run])
    assert moved == {"invocations": 2, "games_unfinished": 2}
    assert not list((run / "workers").glob("inv-*")) and unfinished_invocations(run) == {}
    log = [json.loads(x) for x in (run / "quarantine.jsonl").read_text().splitlines()]
    assert [x["inv"] for x in log] == ["inv-000", "inv-001"] and log[0]["unfinished"] == [1]
    assert all((run / x["to"] / "games.jsonl").exists() for x in log)
    # no reader of the workers sees a moved invocation's games
    assert list(lr.read_games([run]))[:0] == [] and all(keep == set() for _, _, keep in lr.read_games([run]))
    assert quarantine_unfinished([run]) == {"invocations": 0, "games_unfinished": 0}


def test_a_finished_invocation_stays(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WC")
    worker(run, "inv-000", 7, {0: "W", 1: "C"})  # a crash the worker caught is a finished game
    assert unfinished_invocations(run) == {} and quarantine_unfinished([run])["invocations"] == 0


def test_a_merged_record_is_complete_only_with_every_index_once(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WW-W", skips=(2,))
    assert final_read.merged_complete(run)
    rows = (run / "games.jsonl").read_text()
    (run / "games.jsonl").write_text(rows + rows.splitlines(keepends=True)[0])
    assert not final_read.merged_complete(run)  # a duplicate
    (run / "games.jsonl").write_text("".join(rows.splitlines(keepends=True)[1:]))
    assert not final_read.merged_complete(run)  # a missing index
    (run / "games.jsonl").unlink()
    assert not final_read.merged_complete(run)


def _identity(tmp_path: Path, **over) -> tuple[dict, list]:
    for f in ("ck.pt", "j.jar", "pairs.txt", "abil.json"):
        if not (tmp_path / f).exists():
            (tmp_path / f).write_text(f)
    a = Namespace(**{"ckpt": str(tmp_path / "ck.pt"), "jar": str(tmp_path / "j.jar"),
                     "pairs_file": str(tmp_path / "pairs.txt"), "server_args": f"--abilities {tmp_path / 'abil'} --no-carry",
                     "workers": 24, "servers": 0, "port": 50330, "quiet": False, "resume": True, "name": "x", "games": 3,
                     "seed_base": 7, **over})
    members = [(f"xarm-s{s}", ["--pairs-file", a.pairs_file, "--format", "Commander", "--games", "3",
                               "--games-per-pair", "1", "--bridge", f"grpc:localhost:{a.port}", "--census", "--obs",
                               "--purpose", f"xarm-s{s}", "--seed-base", "7", "--pool-version", "cf2ca6ba",
                               "--bridge-seats", str(s), "--reask", "--forge-args=-search -searchrate 1", "--labels",
                               "--no-yield-gpu"], None) for s in (0, 1)]
    return final_read.read_identity(a, members, ["--no-carry"]), members


def _queue_runs(runs: Path, ident: dict, tmp_path: Path) -> None:
    (runs / "queues").mkdir(parents=True)
    (runs / "queues/q.queue.json").write_text(json.dumps({"runs": ["xarm-s0-1", "xarm-s1-1"]}))
    for s in (0, 1):
        rd = pilot_run(runs, f"xarm-s{s}-1", 7, s, "WWW", purpose=f"xarm-s{s}", queue={"group": "q"},
                       jar_sha256=ident["jar_sha256"], pairs_sha256=ident["pairs_sha256"], labels=True,
                       forge_args=["-search", "-searchrate", "1"], bridge="grpc:localhost:50330", census=True,
                       obs=True, yield_gpu=False, n_pairs=3)
        (rd / "pairs.txt").write_text((tmp_path / "pairs.txt").read_text())


def test_a_reads_identity_binds_its_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(final_read, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(final_read, "fleet_size", lambda a: 2)
    monkeypatch.setattr(final_read, "fleet_bridge", lambda a: f"grpc:localhost:{a.port}")
    ident, _ = _identity(tmp_path)
    # the port is part of it: a resumed queue's workers dial the bridge its runs name
    assert _identity(tmp_path, port=50340)[0] != ident
    (tmp_path / "ck.pt").write_text("another")
    other, _ = _identity(tmp_path)
    assert other["ckpt_sha256"] != ident["ckpt_sha256"]
    monkeypatch.setenv("ANVIL_EXTRA_JVM_OPTS", "-Dx=1")
    assert _identity(tmp_path)[0]["env"] == {"ANVIL_EXTRA_JVM_OPTS": "-Dx=1"}
    monkeypatch.delenv("ANVIL_EXTRA_JVM_OPTS")
    ident, _ = _identity(tmp_path)
    # a record of another identity, or of a queue never created, resumes nothing
    assert final_read.identity_runs({"identity": other, "queue": "q"}, ident) is None
    assert final_read.identity_runs({"identity": ident, "queue": "q"}, ident) is None
    runs = tmp_path / "runs"
    _queue_runs(runs, ident, tmp_path)
    assert [d.name for d in final_read.identity_runs({"identity": ident, "queue": "q"}, ident)] == ["xarm-s0-1", "xarm-s1-1"]
    # a run that is not what the identity names refuses: its flags, its counts, its bridge, its copy of the pairs
    m = json.loads((runs / "xarm-s1-1/run.json").read_text())
    for change, what in (({"forge_args": ["-search"]}, "forge_args"), ({"seed_base": 8}, "seed_base"),
                         ({"games_per_pair": 5}, "games_per_pair"), ({"bridge": "grpc:localhost:9"}, "bridge"),
                         ({"format": "Brawl"}, "format"), ({"reask": False}, "reask"), ({"yield_gpu": True}, "yield_gpu"),
                         ({"pool_version": "x"}, "pool_version"), ({"obs": False}, "obs")):
        (runs / "xarm-s1-1/run.json").write_text(json.dumps({**m, **change}))
        with pytest.raises(SystemExit, match=what):
            final_read.identity_runs({"identity": ident, "queue": "q"}, ident)
    (runs / "xarm-s1-1/run.json").write_text(json.dumps(m))
    (runs / "xarm-s1-1/pairs.txt").write_text("other")
    with pytest.raises(SystemExit, match="pairs_copy_sha256"):
        final_read.identity_runs({"identity": ident, "queue": "q"}, ident)


def test_no_recovery_under_a_live_writer(tmp_path, monkeypatch):
    import socket
    import subprocess

    runs = tmp_path / "runs"
    rd = pilot_run(runs, "xarm-s0-20991231-000000", 7, 0, "W", bridge="grpc:localhost:1")
    assert final_read.live_writers([rd], "x-q-20991231-000000") == []
    # a process whose command line names the run (a harness or a worker the dead supervisor left)
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", str(rd)])
    try:
        assert any(f"pid {proc.pid}" in w for w in final_read.live_writers([rd], "x-q-20991231-000000"))
    finally:
        proc.kill()
        proc.wait()
    # a server still listening on the runs' bridge
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        sk.listen()
        port = sk.getsockname()[1]
        m = json.loads((rd / "run.json").read_text())
        (rd / "run.json").write_text(json.dumps({**m, "bridge": f"grpc:localhost:{port}"}))
        assert final_read.live_writers([rd], "x-q-20991231-000000") == [f"a server listening on port {port}"]


def test_quarantine_takes_the_merged_outcomes_with_it_and_refuses_a_yield_void(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WW")
    (run / "summary.json").write_text("{}")
    worker(run, "inv-000", 7, {0: "W"}, started=(1,))
    worker(run, "inv-001", 7, {1: "W"})
    assert final_read.merged_complete(run)  # the merge the harness wrote before the move
    assert quarantine_unfinished([run])["invocations"] == 1
    assert not (run / "games.jsonl").exists() and not (run / "summary.json").exists()
    assert not final_read.merged_complete(run)  # the harness rebuilds it from the invocations that stay
    # two moves in one second do not collide
    worker(run, "inv-000", 7, {0: "W"}, started=(1,))
    assert quarantine_unfinished([run])["invocations"] == 1 and len(list((run / "quarantine").iterdir())) == 2
    worker(run, "inv-002", 7, {}, started=(0,))
    (run / "yield-draws.jsonl").write_text('{"i": 0, "ms": 900000}\n')
    with pytest.raises(SystemExit, match="GPU-yield voids"):
        quarantine_unfinished([run])
    assert (run / "workers/inv-002").exists()  # nothing was moved


def test_a_torn_merge_is_not_complete(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WW")
    rows = (run / "games.jsonl").read_text()
    (run / "games.jsonl").write_text(rows[:-5])  # a kill mid-merge
    assert not final_read.merged_complete(run)
    (run / "games.jsonl").write_text(rows.replace('"i": 1', '"i": "x"'))
    assert not final_read.merged_complete(run)


def test_the_unfinished_scan_reads_spaced_json(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WW")
    w = worker(run, "inv-000", 7, {0: "W"})
    (w / "obs.idx.jsonl").write_text(json.dumps({"g": 0}) + "\n" + json.dumps({"g": 1}) + "\n")
    assert unfinished_invocations(run) == {"inv-000": [1]}


def test_resume_is_refused_outside_a_generation_only_read(tmp_path, monkeypatch, capsys):
    for argv in (["--resume"], ["--resume", "--skip-ante"], ["--resume", "--jar", "j.jar"],
                 ["--resume", "--skip-ante", "--jar", "j.jar", "--cells"]):
        monkeypatch.setattr(sys, "argv", ["final_read.py", "--ckpt", "c.pt", "--name", "x", *argv])
        with pytest.raises(SystemExit) as e:
            final_read.main()
        assert e.value.code == 2 and "--resume resumes one queue" in capsys.readouterr().err


def test_a_searched_worker_killed_between_games_is_unfinished(tmp_path):
    """A searched invocation that finished every game it started but never wrote its leak tally (killed between
    games) is replayed whole; with the tally, or on a plain arm, it is finished."""
    import json as _json

    run = tmp_path / "run"
    w = run / "workers" / "inv-000"
    w.mkdir(parents=True)
    (run / "run.json").write_text(_json.dumps({"labels": True, "forge_args": "-search -searchrate 1"}))
    (w / "games.jsonl").write_text(_json.dumps({"i": 3, "status": "won"}) + "\n")
    (w / "obs.idx.jsonl").write_text(_json.dumps({"g": 3}) + "\n")
    assert unfinished_invocations(run) == {"inv-000": [3]}
    (w / "out.log").write_text("search_leaks 0 of 5 searched windows\n")
    assert unfinished_invocations(run) == {}
    (w / "out.log").unlink()
    (run / "run.json").write_text(_json.dumps({"labels": False, "forge_args": ""}))
    assert unfinished_invocations(run) == {}
