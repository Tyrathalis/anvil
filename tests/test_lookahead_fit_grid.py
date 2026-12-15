"""The lookahead pilot's fit-grid driver (scripts/lookahead_fit_grid.py) and its input manifest
(anvil/training/lookahead_inputs.py): the schedule, what the grid takes as a finished fit or
evaluation when it resumes and what it refuses, the cache it may delete, and the manifest's
sensitivity to the files and code it records. The end-to-end run is the toy grid of 12-14
(data/runs/build-2026-12-14)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import lookahead_fit_grid as grid  # noqa: E402

from anvil.training import lookahead_inputs as li  # noqa: E402
from anvil.training.lookahead_distill import DevCache, grid_position, sha256_file  # noqa: E402

DIGEST = "c" * 64


def args(tmp_path: Path, **over) -> argparse.Namespace:
    base = dict(steps=100, save_every=50, warmup=10, batch=256, seed=0, precision="bf16", doses=[0.05],
                lrs=[1e-5], out=tmp_path / "out", cache=tmp_path / "out" / "devcache")
    return argparse.Namespace(**{**base, **over})


def test_the_schedule_and_the_names():
    assert grid.schedule(4000, 500) == [0, 500, 1000, 1500, 2000, 2500, 3000, 3500, 4000]
    assert grid.schedule(120, 50) == [0, 50, 100, 120]
    d = grid.fit_dir(Path("/o"), 0.025, 3e-6)
    assert d.name == "fit-T0.025-lr3e-06"
    # the log sits beside the fit directory, the dose's decimals kept
    assert grid.fit_log(d) == Path("/o/fit-T0.025-lr3e-06.log")
    assert grid.eval_log(d) == Path("/o/fit-T0.025-lr3e-06-eval.log")


def test_the_arguments_are_guarded(tmp_path):
    base = ["--runs", str(tmp_path / "r"), "--out", str(tmp_path / "o")]
    for extra in (["--lrs", "1e-5,1e-5"], ["--doses", "0.05,0.05"], ["--save-every", "0"], ["--batch", "128"],
                  ["--group", "9"], ["--group", "0"], ["--lrs", "-1e-5"]):
        with pytest.raises(SystemExit):
            grid.parse_args(base + extra)
    a = grid.parse_args(base + ["--out", str(tmp_path / "o" / ".." / "o2")])
    assert a.out == (tmp_path / "o2").resolve() and a.cache == a.out / "devcache"


def write_fit(d: Path, a: argparse.Namespace, t: float, lr: float, done: bool = True, **over) -> dict:
    d.mkdir(parents=True, exist_ok=True)
    pos = grid_position(t, None, lr, None)
    (d / "config.json").write_text(json.dumps({"contract_digest": DIGEST, "grid_position": pos}))
    shas = {}
    for s in grid.schedule(a.steps, a.save_every):
        (d / f"step-{s}.pt").write_bytes(f"weights {s}".encode())
        shas[str(s)] = sha256_file(d / f"step-{s}.pt")
    rec = {"contract_digest": DIGEST, "grid_position": pos, "step": a.steps, "steps_expected": a.steps,
           "checkpoints": shas, **over}
    if done:
        (d / "done.json").write_text(json.dumps(rec))
    return rec


def test_a_fit_is_done_only_when_its_completion_record_binds_every_checkpoint(tmp_path):
    a = args(tmp_path)
    d = tmp_path / "fit"
    assert grid.fit_state(d, a, 0.05, 1e-5, DIGEST)[0] == "absent"
    write_fit(d, a, 0.05, 1e-5, done=False)
    assert grid.fit_state(d, a, 0.05, 1e-5, DIGEST)[0] == "interrupted"  # killed mid-fit: begun again
    (d / "step-50.tmp").write_bytes(b"half")  # a temporary file of the killed fit is removed
    assert grid.fit_state(d, a, 0.05, 1e-5, DIGEST)[0] == "interrupted" and not (d / "step-50.tmp").exists()
    (d / "step-50.pt.tmp").write_bytes(b"half")  # a temporary file the fit does not write is refused, and kept
    with pytest.raises(SystemExit, match="does not write"):
        grid.fit_state(d, a, 0.05, 1e-5, DIGEST)
    assert (d / "step-50.pt.tmp").exists()
    (d / "step-50.pt.tmp").unlink()
    write_fit(d, a, 0.05, 1e-5)
    assert grid.fit_state(d, a, 0.05, 1e-5, DIGEST)[0] == "done"
    # a fit of another contract or position is never taken nor overwritten
    for t, lr, dg in ((0.025, 1e-5, DIGEST), (0.05, 3e-5, DIGEST), (0.05, 1e-5, "d" * 64)):
        with pytest.raises(SystemExit, match="refused"):
            grid.fit_state(d, a, t, lr, dg)
    # a replaced checkpoint, a short completion record, a truncated one and a stray file are refused
    (d / "step-50.pt").write_bytes(b"other weights")
    with pytest.raises(SystemExit, match="replaced"):
        grid.fit_state(d, a, 0.05, 1e-5, DIGEST)
    write_fit(d, a, 0.05, 1e-5, step=50)
    with pytest.raises(SystemExit, match="completed fit"):
        grid.fit_state(d, a, 0.05, 1e-5, DIGEST)
    write_fit(d, a, 0.05, 1e-5)
    (d / "done.json").write_text('{"contract_digest": ')
    with pytest.raises(SystemExit, match="does not read as JSON"):
        grid.fit_state(d, a, 0.05, 1e-5, DIGEST)
    write_fit(d, a, 0.05, 1e-5)
    (d / "notes.txt").write_text("mine")
    with pytest.raises(SystemExit, match="does not write"):
        grid.fit_state(d, a, 0.05, 1e-5, DIGEST)


def test_an_evaluation_is_kept_only_when_it_is_this_checkpoints_under_this_contract(tmp_path):
    pos = grid_position(0.05, None, 1e-5, 50)
    ref = {"population": "p", "teacher": "t", "abilities": {".json": "j", ".safetensors": "s"}, "fold": "f",
           "anchor_holdout": "h", "limit_config": {"version": "v"}, "precision": "bf16", "inputs": "i"}
    ev = {"contract_digest": DIGEST, "grid_position": pos, "ckpt_sha256": "k", "precision": "bf16",
          "population": {"sha256": "p"}, "teacher_sha256": "t", "abilities_sha256": {".json": "j", ".safetensors": "s"},
          "fold": {"sha256": "f", "anchor_holdout": {"sha256": "h"}}, "limit_config": {"version": "v"},
          "inputs_sha256": "i"}
    path = tmp_path / "eval-50.json"
    kw: dict = dict(position=pos, ckpt_sha="k", cdigest=DIGEST, ref=ref, precision="bf16")
    assert not grid.eval_state(path, **kw)  # absent: read it
    path.write_text(json.dumps(ev))
    assert grid.eval_state(path, **kw)
    for over in ({"contract_digest": "d"}, {"grid_position": grid_position(0.05, None, 1e-5, 100)},
                 {"ckpt_sha256": "other"}, {"precision": "fp32"}, {"population": {"sha256": "q"}},
                 {"inputs_sha256": "x"}, {"abilities_sha256": {".json": "z", ".safetensors": "s"}}):
        path.write_text(json.dumps({**ev, **over}))
        with pytest.raises(SystemExit, match="refused"):
            grid.eval_state(path, **kw)
    path.write_text("{not json")
    with pytest.raises(SystemExit, match="does not read as JSON"):
        grid.eval_state(path, **kw)


def test_the_grid_refuses_what_it_cannot_explain_in_its_directory(tmp_path):
    a = args(tmp_path)
    a.out.mkdir()
    for n in ("supervisor.log", "memory.jsonl", "run.log", "grid.lock"):
        (a.out / n).write_text("")
    grid.scan_out(a, first=True)  # what anvil.runs writes is not the grid's to refuse
    (a.out / "results.json").write_text("{}")
    with pytest.raises(SystemExit, match="does not write"):
        grid.scan_out(a, first=True)
    (a.out / "results.json").unlink()
    (a.out / "contract.json.tmp").write_text("{")  # a kill mid-way through the first write of the contract
    grid.scan_out(a, first=True, clean=True)
    assert not (a.out / "contract.json.tmp").exists()
    (a.out / "contract.json").write_text("{}")
    (a.out / "manifest.json.tmp").write_text("{")
    (grid.fit_dir(a.out, 0.05, 1e-5)).mkdir()
    (a.out / "fit-T0.05-lr1e-05.log").write_text("")
    (a.out / "selection-T0.05.json").write_text("{}")
    grid.scan_out(a, first=False)
    assert (a.out / "manifest.json.tmp").exists()  # removed only with clean, once nothing is refused
    grid.scan_out(a, first=False, clean=True)
    assert not (a.out / "manifest.json.tmp").exists()
    (grid.fit_dir(a.out, 0.05, 3e-5)).mkdir()  # a fit the grid does not have
    with pytest.raises(SystemExit, match="does not write"):
        grid.scan_out(a, first=False)
    (grid.fit_dir(a.out, 0.05, 3e-5)).rmdir()
    # a temporary file of a name the grid does not write is refused like any other, and never deleted
    (a.out / "notes.txt.tmp").write_text("keep")
    with pytest.raises(SystemExit, match="does not write"):
        grid.scan_out(a, first=False, clean=True)
    assert (a.out / "notes.txt.tmp").exists()
    (a.out / "notes.txt.tmp").unlink()
    # the files anvil.runs and its watchdog own in a run's directory are not the grid's to refuse
    for n in ("WATCHDOG-TRIP", "heartbeat.json"):
        (a.out / n).write_text("")
    grid.scan_out(a, first=False)


def test_drop_cache_deletes_only_the_grids_own_cache(tmp_path):
    a = args(tmp_path)
    a.out.mkdir()
    DevCache.claim(a.cache, "grid X")
    (a.cache / "batch-000000.pt").write_bytes(b"x")
    assert not grid.drop_cache(a, "grid Y") and a.cache.exists()  # another grid's marker
    elsewhere = args(tmp_path, cache=tmp_path / "mine")
    DevCache.claim(elsewhere.cache, "grid X")
    assert not grid.drop_cache(elsewhere, "grid X") and elsewhere.cache.exists()  # not <out>/devcache
    (a.cache / "precious.txt").write_text("keep")
    assert not grid.drop_cache(a, "grid X") and (a.cache / "precious.txt").exists()
    (a.cache / "precious.txt").unlink()
    assert grid.drop_cache(a, "grid X") and not a.cache.exists()


def test_the_output_may_not_overlap_the_sources(tmp_path):
    run = tmp_path / "runs" / "gen"
    con = {"inputs": {"runs": [{"path": str(run)}], "anchor_stores": []}}
    a = args(tmp_path, out=run / "grid", cache=run / "grid" / "devcache", teacher=str(tmp_path / "t" / "last.pt"),
             abilities=str(tmp_path / "abil" / "x"))
    with pytest.raises(SystemExit, match="overlap"):
        grid.check_overlap(a, con)
    grid.check_overlap(args(tmp_path, teacher=str(tmp_path / "t" / "last.pt"), abilities=str(tmp_path / "ab" / "x"),
                            out=tmp_path / "grid", cache=tmp_path / "grid" / "devcache"), con)


# ---------------------------------------------------------------- the input manifest


def test_the_code_closure_holds_the_modules_the_figures_depend_on():
    code = li.code_closure()
    for f in ("anvil/training/lookahead_distill.py", "anvil/training/lookahead_loss.py",
              "anvil/training/lookahead_data.py", "anvil/policy/model.py", "scripts/lookahead_fit_grid.py"):
        assert f in code, f
    assert all(len(v) == 64 for v in code.values())


def test_the_manifest_names_what_changed(tmp_path):
    run = tmp_path / "run"
    w = run / "workers" / "inv-0"
    w.mkdir(parents=True)
    for f in ("run.json", "games.jsonl"):
        (run / f).write_text("{}\n")
    for f in ("games.jsonl", "obs.zst", "obs.idx.jsonl", "labels.jsonl", "census.jsonl"):
        (w / f).write_text("x\n")
    store = tmp_path / "store"
    store.mkdir()
    (store / "manifest.json").write_text("{}")
    for stem in ("abil", "embed"):
        for suf in (".json", ".safetensors"):
            (tmp_path / f"{stem}{suf}").write_text(stem)
    teacher = tmp_path / "t.pt"
    teacher.write_bytes(b"t")
    kw: dict = dict(runs=[str(run)], stores=f"{store}:0", anchor_root=None, teacher=str(teacher),
              abilities=str(tmp_path / "abil"), tcfg={"embed": str(tmp_path / "embed")}, device="cpu",
              precision="bf16", code_roots=("anvil/training/lookahead_inputs.py",))
    m = li.input_manifest(**kw)
    assert m["runs"][0]["files"] == 7 and m["anchor_stores"][0]["members"][0]["files"] == 1
    assert li.differences(m, li.input_manifest(**kw)) == [] and li.digest(m) == li.digest(li.input_manifest(**kw))
    (w / "labels.jsonl").write_text("y\n")  # same size, other bytes
    assert li.differences(m, li.input_manifest(**kw)) == ["runs[0].sha256"]
    (w / "labels.jsonl").write_text("x\n")
    (tmp_path / "abil.json").write_text("other")
    assert li.differences(m, li.input_manifest(**kw)) == ["abilities..json"]  # the table's key-to-row map
    (tmp_path / "abil.json").write_text("abil")
    assert li.differences(m, li.input_manifest(**{**kw, "precision": "fp32"})) == ["environment.precision"]
    # a store named through a symlink is the same store
    (tmp_path / "link").symlink_to(store)
    assert li.differences(m, li.input_manifest(**{**kw, "stores": f"{tmp_path / 'link'}:0"})) == []
    # a table the manifest names and cannot find is refused, not recorded as missing
    (tmp_path / "embed.json").unlink()
    with pytest.raises(FileNotFoundError, match="lacks"):
        li.input_manifest(**kw)
    with pytest.raises(FileNotFoundError, match="pool manifest"):
        li.input_manifest(**{**kw, "tcfg": {"pool_manifest": str(tmp_path / "nope.json")}})


# ---------------------------------------------------------------- the grid's main, its subprocesses faked


POP = {"sha256": "p" * 64, "windows": 10, "tilt_on_windows": 4}
FOLD = {"sha256": "f" * 64, "anchor_holdout": {"sha256": "h" * 64, "games": 1}, "dev_matchups": [0]}


def fake_grid(tmp_path: Path, monkeypatch, fail_dose: "float | None" = None) -> dict:
    """Wires `grid.main` to fake subprocesses that write what the trainer and evaluate-many write,
    and returns what the fakes saw."""
    import torch

    from anvil.training.lookahead_distill import CACHE_VERSION, OWNER_FILE, Limits, limit_config

    teacher = tmp_path / "teacher" / "last.pt"
    teacher.parent.mkdir(exist_ok=True)
    torch.save({"config": {}}, teacher)
    run_dir = tmp_path / "runs" / "gen"
    run_dir.mkdir(parents=True, exist_ok=True)
    inputs = {"runs": [{"path": str(run_dir)}], "anchor_stores": [], "teacher": {"sha256": "t" * 64}, "x": 1}
    frozen = limit_config(Limits(), ())

    def contract_of(a, tcfg, device):
        return {"version": "test", "inputs": inputs, "grid": {"doses": a.doses, "lrs": a.lrs},
                "limit_config": frozen, "paths": {"out": str(a.out), "cache": str(a.cache)}}

    seen: dict = {"cmds": []}
    from anvil.training.lookahead_inputs import digest as dg

    def ev(cdigest, pos, sha, g, fit):
        return {"contract_digest": cdigest, "grid_position": pos, "ckpt_sha256": sha, "precision": "bf16",
                "population": POP, "teacher_sha256": "t" * 64,
                "abilities_sha256": {".json": "j" * 64, ".safetensors": "s" * 64}, "fold": FOLD,
                "limit_config": frozen, "served": [], "inputs_sha256": dg(inputs), "step": pos["step"], "fit": fit,
                "inside_limits": True, "inside_limits_why_not": [], "limits": [], "by_stream": {},
                "tilted": {"G": {"mean": g, "se": 0.0 if pos["step"] == 0 else 0.001}}, "seconds": 1.0}

    def run(cmd, log):
        seen["cmds"].append(cmd)
        arg = {cmd[i]: cmd[i + 1] for i in range(len(cmd) - 1) if cmd[i].startswith("--")}
        cdigest = dg(json.loads(Path(arg["--contract"]).read_text()))
        if "evaluate-many" in cmd and "--build-only" in cmd:
            c = Path(arg["--cache"])
            c.mkdir(parents=True, exist_ok=True)
            (c / OWNER_FILE).write_text(json.dumps({"kind": "lookahead-devcache", "owner": arg["--cache-owner"]}))
            (c / "manifest.json").write_text(json.dumps({"version": CACHE_VERSION, "inputs_sha256": dg(inputs),
                                                         "population": POP, "fold": FOLD, "batches": 1}))
        elif "evaluate-many" in cmd and "--teacher-eval" in cmd:
            Path(arg["--teacher-eval"]).write_text(json.dumps(
                ev(cdigest, grid_position(None, None, None, 0), "t" * 64, 0.0, {"lr": None})))
        elif "evaluate-many" in cmd:
            for ck in arg["--ckpts"].split(","):
                p = Path(ck)
                cfg = json.loads((p.parent / "config.json").read_text())
                t, lr = cfg["grid_position"]["dose"], cfg["grid_position"]["lr"]
                st = int(p.stem.split("-")[1])
                (p.parent / f"eval-{st}.json").write_text(json.dumps({**ev(
                    cdigest, grid_position(t, None, lr, st), sha256_file(p), st * lr,
                    {"lr": lr, "temperature": t, "placebo_seed": None}), "ckpt": str(p)}))
        else:
            t, lr, d = float(arg["--temperature"]), float(arg["--lr"]), Path(arg["--out"])
            if t == fail_dose:
                raise SystemExit("[grid] failed (rc 1): a fit")
            d.mkdir(parents=True, exist_ok=True)
            pos = grid_position(t, None, lr, None)
            (d / "config.json").write_text(json.dumps({"contract_digest": cdigest, "grid_position": pos}))
            steps = int(arg["--steps"])
            shas = {}
            for s in grid.schedule(steps, int(arg["--save-every"])):
                (d / f"step-{s}.pt").write_bytes(f"{t} {lr} {s}".encode())
                shas[str(s)] = sha256_file(d / f"step-{s}.pt")
            (d / "done.json").write_text(json.dumps({
                "contract_digest": cdigest, "grid_position": pos, "step": steps, "steps_expected": steps,
                "checkpoints": shas, "tilted": 1, "nonfinite": 0, "steps_per_s": 1.0}))

    monkeypatch.setattr(grid, "contract_of", contract_of)
    monkeypatch.setattr(grid, "run", run)
    monkeypatch.setattr(grid, "git_state", lambda: {})
    seen["argv"] = ["--runs", str(run_dir), "--teacher", str(teacher), "--abilities", str(tmp_path / "abil" / "x"),
                    "--anchor-root", str(tmp_path / "anchors"), "--doses", "0.05,0.025", "--lrs", "1e-5,3e-5",
                    "--steps", "100", "--save-every", "50", "--device", "cpu"]
    return seen


def tree(d: Path) -> list[str]:
    return sorted(str(p.relative_to(d)) for p in d.rglob("*")) if d.exists() else []


def test_the_grid_writes_nothing_before_its_paths_are_accepted(tmp_path, monkeypatch):
    seen = fake_grid(tmp_path, monkeypatch)
    out = tmp_path / "out"
    # a cache directory that is someone else's: refused, and neither it nor the output is touched
    foreign = tmp_path / "theirs"
    foreign.mkdir()
    (foreign / "notes.tmp").write_text("keep")
    with pytest.raises(SystemExit, match="refused: the cache"):
        grid.main(seen["argv"] + ["--out", str(out), "--cache", str(foreign)])
    assert tree(foreign) == ["notes.tmp"] and not out.exists()
    # an output inside a source, or a cache inside the output that is not <out>/devcache
    run_dir = Path(seen["argv"][1])
    with pytest.raises(SystemExit, match="overlap"):
        grid.main(seen["argv"] + ["--out", str(run_dir / "grid")])
    assert tree(run_dir) == []
    with pytest.raises(SystemExit, match="overlap"):
        grid.main(seen["argv"] + ["--out", str(out), "--cache", str(out / "sub" / "devcache")])
    assert not out.exists()
    # an output holding a file the grid does not write, a temporary one included: refused, not deleted
    out.mkdir()
    (out / "precious.tmp").write_text("keep")
    with pytest.raises(SystemExit, match="does not write"):
        grid.main(seen["argv"] + ["--out", str(out)])
    assert tree(out) == ["precious.tmp"]
    assert seen["cmds"] == []


def test_the_grid_publishes_every_selection_together_and_keeps_its_dropped_cache(tmp_path, monkeypatch):
    out = tmp_path / "out"
    seen = fake_grid(tmp_path, monkeypatch, fail_dose=0.025)
    with pytest.raises(SystemExit, match="failed"):
        grid.main(seen["argv"] + ["--out", str(out)])
    # dose 0.05 is fitted, read and selectable, but nothing is published while 0.025 is not done
    assert (out / "fit-T0.05-lr3e-05" / "eval-100.json").exists()
    assert not list(out.glob("selection-T*")) and json.loads((out / "manifest.json").read_text())["state"] == "running"
    seen = fake_grid(tmp_path, monkeypatch)
    grid.main(seen["argv"] + ["--out", str(out), "--drop-cache"])
    m = json.loads((out / "manifest.json").read_text())
    assert m["state"] == "finished" and sorted(m["selections"]) == ["0.025", "0.05"] and m["cache_dropped"]
    assert sorted(p.name for p in out.glob("selection-T*")) == ["selection-T0.025.json", "selection-T0.05.json"]
    assert not (out / "devcache").exists()
    # a relaunch of the finished grid reads everything again, rebuilds no cache, and it stays dropped
    n = len(seen["cmds"])
    grid.main(seen["argv"] + ["--out", str(out), "--drop-cache"])
    m = json.loads((out / "manifest.json").read_text())
    assert len(seen["cmds"]) == n and m["cache_dropped"] and m["state"] == "finished" and len(m["launches"]) == 3


def test_a_selection_binds_its_evaluation_and_checkpoint_and_a_relaunch_refuses_a_substitute(tmp_path, monkeypatch):
    out = tmp_path / "out"
    seen = fake_grid(tmp_path, monkeypatch)
    grid.main(seen["argv"] + ["--out", str(out)])
    m = json.loads((out / "manifest.json").read_text())
    sel = json.loads((out / "selection-T0.05.json").read_text())
    d = out / "fit-T0.05-lr3e-05"  # the chosen: step 100 at the higher rate
    assert sel["chosen"]["step"] == 100 and sel["chosen"]["lr"] == 3e-05
    assert sel["chosen_eval_sha256"] == sha256_file(d / "eval-100.json")
    assert sel["chosen_ckpt_sha256"] == sha256_file(d / "step-100.pt")
    for entry in (m["selections"]["0.05"], m["selections"]["0.05"]["chosen"], m["first_published"]["0.05"]):
        assert entry["chosen_eval_sha256"] == sel["chosen_eval_sha256"]
        assert entry["chosen_ckpt_sha256"] == sel["chosen_ckpt_sha256"]
    # a relaunch of the untouched grid publishes the same
    grid.main(seen["argv"] + ["--out", str(out)])
    assert json.loads((out / "selection-T0.05.json").read_text()) == sel
    # the checkpoint replaced, its completion record and its evaluation rewritten to match: every
    # file agrees with the others, and the relaunch refuses at the handoff
    (d / "step-100.pt").write_bytes(b"other weights")
    done = json.loads((d / "done.json").read_text())
    done["checkpoints"]["100"] = sha256_file(d / "step-100.pt")
    (d / "done.json").write_text(json.dumps(done))
    ev = json.loads((d / "eval-100.json").read_text())
    ev["ckpt_sha256"] = done["checkpoints"]["100"]
    (d / "eval-100.json").write_text(json.dumps(ev))
    with pytest.raises(SystemExit, match="first published"):
        grid.main(seen["argv"] + ["--out", str(out)])
    assert not list(out.glob("selection-T*"))


STUB_PARENT = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import lookahead_fit_grid as grid
from anvil.runs import hold_dir_lock
out, pidfile = Path(sys.argv[2]), sys.argv[3]
grid._held.append(hold_dir_lock(out, "grid.lock"))
# the grid's own runner, with a stub for the trainer: it names itself, then outlives its parent
grid.run([sys.executable, "-c", "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(120)",
          pidfile], Path(sys.argv[4]))
"""


def test_a_fit_that_outlives_a_killed_grid_keeps_a_relaunch_refused(tmp_path, monkeypatch):
    import os
    import signal
    import subprocess
    import time

    from anvil.runs import DirLocked, hold_dir_lock

    out, pidfile = tmp_path / "out", tmp_path / "stub.pid"
    out.mkdir()
    parent = subprocess.Popen([sys.executable, "-c", STUB_PARENT, str(REPO / "scripts"), str(out), str(pidfile),
                               str(tmp_path / "stub.log")], cwd=REPO)
    stub = None
    try:
        for _ in range(600):
            if pidfile.exists() and pidfile.read_text().strip():
                break
            assert parent.poll() is None, "the stand-in grid ended before its fit started"
            time.sleep(0.05)
        stub = int(pidfile.read_text())
        # the grid dies alone (a SIGKILL reaches no handler), and its fit lives on
        parent.kill()
        parent.wait(30)
        os.kill(stub, 0)
        # an immediate relaunch is refused, and nothing of the fit's directory is reset or written
        seen = fake_grid(tmp_path, monkeypatch)
        with pytest.raises(SystemExit, match="another launch holds this grid, or a fit or evaluation"):
            grid.main(seen["argv"] + ["--out", str(out)])
        assert seen["cmds"] == [] and tree(out) == ["grid.lock"] and grid._held == []
    finally:
        if parent.poll() is None:
            parent.kill()
        if stub is not None:
            os.kill(stub, signal.SIGKILL)
    # once the fit has ended the lock is free, and the relaunch runs
    for _ in range(200):
        try:
            hold_dir_lock(out, "grid.lock").close()
            break
        except DirLocked:
            time.sleep(0.05)
    grid.main(seen["argv"] + ["--out", str(out)])
    assert (out / "manifest.json").is_file() and grid._held == []
