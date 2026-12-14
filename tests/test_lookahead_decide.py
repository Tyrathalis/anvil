"""The lookahead pilot's one decision path (scripts/lookahead_reads.py decide), on evidence shaped as its drivers
leave it (tests/_pilot_world.py): the production fit's contract and its chosen evaluation and checkpoint, the
shakedown's completion and its teacher's arms, the outcome where no dose is read, the strength arms through their
completion records, the doubling and line 5 from the full head to head report, the precon extensions, and the
close's view of which reads the evidence calls for."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lookahead_reads as lr  # noqa: E402
from _pilot_world import World, sha  # noqa: E402


def _world(tmp_path, monkeypatch, served=None, verdicts=None, **shake) -> World:
    w = World(tmp_path, monkeypatch)
    w.generation()
    w.fit_grid(served if served is not None else {"T05": 1500, "T025": 2000})
    w.shakedown(verdicts if verdicts is not None else {"T05": "go", "T025": "go"}, **shake)
    return w


# ---- 1. the fit's handoff ----

def test_the_fits_doses_are_the_production_fits_choices(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch, served={"T05": 1500, "T025": None}, verdicts={"T05": "go"})
    got = lr.fit_doses(w.fit, sha(w.teacher), w.searched)
    assert got["order"] == ["T05", "T025"] and got["doses"]["T025"]["dropped"].startswith("step zero")
    assert got["doses"]["T05"]["ckpt_sha256"] == sha(w.ckpt["T05"]) and got["doses"]["T05"]["step"] == 1500


@pytest.mark.parametrize("change,match", [
    # the published selection unchanged, its chosen evaluation replaced by another of the grid's (step and rate)
    ("replace_eval", "not the grid's evaluation"),
    ("eval_contract", "is not the evaluation"),
    ("eval_step", "is not the evaluation"),
    ("ckpt", "not the one its evaluation read"),
    ("fit_done", "does not bind"),
    ("teacher", "not the frozen teacher"),
    ("runs", "not the searched runs"),
    ("grid", "grid.lrs"),
    ("running", "not finished"),
    ("missing_dose", "the plan's doses"),
    ("selection", "not the selection the grid published"),
])
def test_the_fits_handoff_refuses_what_the_grid_did_not_choose(tmp_path, monkeypatch, change, match):
    w = _world(tmp_path, monkeypatch, served={"T05": 1500, "T025": 2000})
    fit = w.fit
    t = 0.025
    fdir = fit / f"fit-T{t:g}-lr1e-05"
    teacher_sha, runs = sha(w.teacher), w.searched
    if change == "replace_eval":
        other = fit / "fit-T0.025-lr3e-05"
        other.mkdir()
        ck = other / "step-3500.pt"
        ck.write_text("another")
        ev = json.loads((fdir / "eval-2000.json").read_text())
        lr.write_json(other / "eval-3500.json", {**ev, "ckpt": str(ck), "ckpt_sha256": sha(ck), "step": 3500})
        sel = json.loads((fit / "selection-T0.025.json").read_text())
        sel["chosen"]["path"] = str(other / "eval-3500.json")
        # the selection rewritten and republished in the manifest: the choice still names step 2000 at 1e-5
        lr.write_json(fit / "selection-T0.025.json", sel)
        man = json.loads((fit / "manifest.json").read_text())
        man["selections"]["0.025"]["sha256"] = sha(fit / "selection-T0.025.json")
        lr.write_json(fit / "manifest.json", man)
    elif change in ("eval_contract", "eval_step"):
        ev = json.loads((fdir / "eval-2000.json").read_text())
        ev.update({"contract_digest": "0" * 64} if change == "eval_contract" else {"step": 2500})
        lr.write_json(fdir / "eval-2000.json", ev)
    elif change == "ckpt":
        (fdir / "step-2000.pt").write_text("retrained")
    elif change == "fit_done":
        done = json.loads((fdir / "done.json").read_text())
        done["checkpoints"]["2000"] = "0" * 64
        lr.write_json(fdir / "done.json", done)
    elif change == "teacher":
        teacher_sha = "0" * 64
    elif change == "runs":
        runs = runs[:1]
    elif change == "grid":
        c = json.loads((fit / "contract.json").read_text())
        c["grid"]["lrs"] = [1e-4]
        lr.write_json(fit / "contract.json", c)
    elif change == "running":
        man = json.loads((fit / "manifest.json").read_text())
        lr.write_json(fit / "manifest.json", {**man, "state": "running"})
    elif change == "missing_dose":
        man = json.loads((fit / "manifest.json").read_text())
        man["selections"].pop("0.025")
        lr.write_json(fit / "manifest.json", man)
    elif change == "selection":
        (fit / "selection-T0.05.json").write_text("{}")
    lr._SHA_MEMO.clear()
    with pytest.raises(SystemExit, match=match):
        lr.fit_doses(fit, teacher_sha, runs)


# ---- 2. the shakedown's evidence, no dose read, and a decision that does not recompute ----

def test_the_decision_is_rebuilt_from_its_evidence(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))   # +3 a base of 240 pairs: +1.25pp, a pass
    w.strength("T025", (61, 60))  # +0.42pp
    lines, final = w.decide()
    assert lines["verdict"] == "pass" and lines["better"] == "T05" and lines["h2h"]
    assert lines["paired"]["T05"]["pooled"]["delta_pp"] == pytest.approx(1.25)
    assert final["awaiting_h2h"] and not final["precon"]
    # line 5 from the full report: then the precon read is called for
    w.h2h("T05")
    lines2, final2 = w.decide()
    assert final2["h2h"]["a_score"] > 0.5 and final2["precon"] and not final2["awaiting_h2h"]
    assert lines2 == lines


def test_no_dose_read_is_an_outcome_without_reference_arms(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch, served={"T05": 1500, "T025": None}, verdicts={"T05": "stopped"},
               reasons={"T05": ["capped", "crash"]})
    lines, final = w.decide()
    assert lines["verdict"] == "no-dose-read" and final["verdict"] == "no-dose-read" and not final["precon"]
    assert lines["not_read"] == {"T05": {"why": "stopped at its shakedown", "reason": "capped, crash"},
                                 "T025": {"why": "dropped at the fit's selection",
                                          "reason": "step zero, the teacher, has the best G"}}
    # both dropped: the shakedown played nothing and the decision still reads
    w2 = World(tmp_path / "b", monkeypatch)
    w2.generation()
    w2.fit_grid({"T05": None, "T025": None})
    w2.shakedown({})
    assert w2.decide()[0]["verdict"] == "no-dose-read"


@pytest.mark.parametrize("change,match", [
    ("verdict_file", "is not the verdict"),
    ("report", "changed since"),
    ("done", "is not there"),
    ("teacher_arm", "is not done|has no binding"),
    ("doses", "not the ones the shakedown"),
])
def test_the_shakedowns_evidence_binds(tmp_path, monkeypatch, change, match):
    w = _world(tmp_path, monkeypatch, verdicts={"T05": "stopped", "T025": "go"})
    if change == "verdict_file":
        (w.shake / "T05.verdict").write_text("go\n")  # a stale go beside a stopped report
    elif change == "report":
        rep = json.loads((w.shake / "T05.json").read_text())
        lr.write_json(w.shake / "T05.json", {**rep, "verdict": "go"})
    elif change == "done":
        (w.shake / "DONE").unlink()
    elif change == "teacher_arm":
        (w.shake / "405.done.json").unlink()
    elif change == "doses":
        d = json.loads((w.shake / "doses.json").read_text())
        d["doses"]["T05"]["step"] = 500
        lr.write_json(w.shake / "doses.json", d)
        w.done(w.shake, ["doses.json", "T05.json", "T025.json"])
    with pytest.raises(SystemExit, match=match):
        w.decide()


def test_the_strength_arms_bind_through_their_records(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch, verdicts={"T05": "go", "T025": "stopped"})
    w.strength("405", (60, 60))
    w.strength("T05", (61, 59))
    lines, _ = w.decide()
    assert lines["verdict"] == "fail" and lines["paired"]["T05"]["pooled"]["delta_pp"] == pytest.approx(0.0)
    # a record removed, or a manifest of another stage: the decision is refused, never kept
    (w.reads / "T05-20270512.done.json").unlink()
    with pytest.raises(SystemExit, match="has no binding"):
        w.decide()


def _unclear(tmp_path, monkeypatch) -> World:
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (61, 60))
    w.strength("T025", (60, 61))
    return w


def test_the_doubling_is_bound_to_the_lines_it_was_chosen_on(tmp_path, monkeypatch):
    w = _unclear(tmp_path, monkeypatch)
    lines, final = w.decide()
    assert lines["verdict"] == "unclear" and lines["better"] == "T05"
    with pytest.raises(SystemExit, match="not eligible"):
        w.double_mark("T025")  # not the better dose
    w.double_mark("T05")
    with pytest.raises(SystemExit, match="is not done|has no binding"):
        w.decide()  # a doubling half played gives no decision
    w.strength("405", (60, 60), bases=lr.DOUBLING_BASES)
    w.strength("T05", (64, 64), bases=lr.DOUBLING_BASES)
    lines2, final2 = w.decide()
    assert final2["by"] == "doubling" and final2["verdict"] == "pass" and final2["dose"] == "T05"
    assert final2["doubled"]["record_sha256"] == sha(w.reads / lr.DOUBLING_RECORD)
    # a relaunch rechecks the record against the lines; there is no second doubling
    w.double_mark("T05")
    with pytest.raises(SystemExit, match="no second doubling"):
        w.double_mark("T025")
    # the record removed with its games on file: refused, never read as no doubling (Astra's reversion to unclear)
    rec = (w.reads / lr.DOUBLING_RECORD).read_text()
    (w.reads / lr.DOUBLING_RECORD).unlink()
    with pytest.raises(SystemExit, match="doubling evidence stands with no record"):
        w.decide()
    with pytest.raises(SystemExit, match="doubling evidence stands with no record"):
        lr.pilot_applicability(w.reads, w.shake, w.fit, None, w.gen, w.t2)
    # a record chosen on other lines
    lr.write_json(w.reads / lr.DOUBLING_RECORD, {**json.loads(rec), "lines_sha256": "0" * 64})
    with pytest.raises(SystemExit, match="chosen on other lines"):
        w.decide()


def test_a_doubling_record_is_refused_on_lines_that_are_not_unclear(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
    lines, _ = w.decide()
    assert lines["verdict"] == "pass"
    with pytest.raises(SystemExit, match="not eligible"):
        w.double_mark("T05")
    lr.write_json(w.reads / lr.DOUBLING_RECORD, {"tag": "T05", "lines_sha256": lr.canonical_digest(lines)})
    with pytest.raises(SystemExit, match="not eligible"):
        w.decide()


def test_decide_withdraws_the_decision_before_it_recomputes(tmp_path, monkeypatch):
    from types import SimpleNamespace

    w = _unclear(tmp_path, monkeypatch)
    args = SimpleNamespace(reads=w.reads, shake=w.shake, fit=w.fit, teacher_ckpt=w.teacher, gen=w.gen, t2=w.t2,
                           check=False)
    lr._cmd_decide(args)
    assert (w.reads / "final.json").exists()
    (w.reads / "precon.paired.json").write_text("{}")
    (w.reads / "T05-20270512.done.json").unlink()
    with pytest.raises(SystemExit, match="has no binding"):
        lr._cmd_decide(args)
    assert not any((w.reads / f).exists() for f in lr.DECISION_FILES)


# ---- 2. line 5 from the full report, its queue and every segment's routing ----

def _h2h_world(tmp_path, monkeypatch) -> World:
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
    return w


@pytest.mark.parametrize("change,match", [
    ({"games_per_seat": 60}, "differ"),
    ({"complete": False}, "differ"),
    ({"pairs_sha256": "0" * 64}, "differ"),
    ({"segments": 2}, "of 2 segments, its record"),
    ({"queue": "another-q"}, "names queue another-q"),
    ({"identity_sha256": "0" * 64}, "gone or changed since the report"),
])
def test_line_five_reads_only_the_frozen_head_to_head(tmp_path, monkeypatch, change, match):
    w = _h2h_world(tmp_path, monkeypatch)
    w.h2h("T05", **change)
    with pytest.raises(SystemExit, match=match):
        w.decide()


@pytest.mark.parametrize("counts,games,match", [
    # Astra's counterexample: an empty routing object a seating
    ({0: {}, 1: {}}, None, "no routing counters"),
    # a segment that finished games with no asks routed, or one seat's asks only
    ({0: {"seat_requests": {}, "seat_unrouted": 0}}, None, "routed no asks and is not recorded idle \\(its end finished"),
    ({1: {"seat_requests": {"0": 4}, "seat_unrouted": 0, "seat0_asks": 4}}, None, "seats \\[0\\] only"),
    # an idle segment needs its end recorded
    ({0: {"seat_requests": {}, "seat_unrouted": 0}, 1: {"seat_requests": {}, "seat_unrouted": 0}},
     [{"before": {"0": 0, "1": 0}}], "routed no asks and is not recorded idle \\(its end was never recorded"),
    # a fleet whose merged counts lack a child's
    ({0: {"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0, "seat1_asks": 5, "servers": 2, "fleet_parts": 1}},
     None, "counts of 1 of its 2 servers"),
])
def test_line_five_requires_every_segments_routing(tmp_path, monkeypatch, counts, games, match):
    w = _h2h_world(tmp_path, monkeypatch)
    w.h2h("T05", counts=counts, segment_games=games)
    with pytest.raises(SystemExit, match=match):
        w.decide()


def test_an_idle_segment_stands_on_explicit_evidence():
    import h2h_read

    served = {"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0}
    idle = {"seat_requests": {}, "seat_unrouted": 0}
    record = {"segments": 2, "segment_games": [{"before": {"0": 0, "1": 0}, "after": {"0": 0, "1": 0}},
                                               {"before": {"0": 0, "1": 0}, "after": {"0": 9, "1": 9}}]}
    parts = {"0": [idle, {**served, "seat1_x": 1}], "1": [idle, {**served, "seat0_x": 1}]}
    assert h2h_read.segment_problems(record, parts) == []
    # the idle segment's counts gone: unproven, whatever the other said
    assert "1 routing counts for 2" in h2h_read.segment_problems(record, {**parts, "0": parts["0"][1:]})[0]
    # a segment that routed asks stands on its routing, not on its games: one seat's asks only refuses
    loud = {"0": [{"seat_requests": {"0": 5}, "seat_unrouted": 0, "seat1_x": 1}, {**served, "seat1_x": 1}],
            "1": parts["1"]}
    assert any("seats [0] only" in x for x in h2h_read.segment_problems(record, loud))


def test_line_five_is_rechecked_when_the_decision_is_used(tmp_path, monkeypatch):
    w = _h2h_world(tmp_path, monkeypatch)
    rep = w.h2h("T05")
    _, final = w.decide()
    assert final["h2h"]["report_sha256"] == sha(rep) and final["h2h"]["games_scored"] == 2 * 120
    # the routing evidence changed after the decision: refused when the decision is read again
    (w.runs / "la-h2h-x-s0-server.counts.json").write_text(json.dumps(
        {"seat_requests": {"0": 9, "1": 9}, "seat_unrouted": 0, "seat1_asks": 9}))
    with pytest.raises(SystemExit, match="not the files of its segments"):
        w.decide()


def test_line_five_recomputes_its_figures(tmp_path, monkeypatch):
    w = _h2h_world(tmp_path, monkeypatch)
    rep = w.h2h("T05")
    j = json.loads(rep.read_text())
    lr.write_json(rep, {**j, "a_score": 0.9})
    with pytest.raises(SystemExit, match="does not recompute"):
        w.decide()
    # a head to head where none is due
    w2 = World(tmp_path / "b", monkeypatch)
    w2.generation()
    w2.fit_grid({"T05": 1500, "T025": 2000})
    w2.shakedown({"T05": "go", "T025": "go"})
    w2.strength("405", (60, 60))
    w2.strength("T05", (61, 59))
    w2.strength("T025", (60, 60 - 1))
    w2.h2h("T05")
    with pytest.raises(SystemExit, match="none is due"):
        w2.decide()


# ---- 1. the head to head under a changed identity ----

def _h2h_args(tmp_path: Path, **kw):
    from types import SimpleNamespace

    for f in ("a.pt", "b.pt", "f.jar", "pairs.txt"):
        (tmp_path / f).write_text(f)
    return SimpleNamespace(**{"a": str(tmp_path / "a.pt"), "b": str(tmp_path / "b.pt"), "name": "hx", "games": 4,
                              "games_per_pair": 1, "workers": 1, "chunk": 1, "port": 1, "servers": 1,
                              "pairs_file": str(tmp_path / "pairs.txt"), "seed_base": 7, "pool_version": "p",
                              "format": "Commander", "jar": str(tmp_path / "f.jar"), "server_args": None,
                              "pause_exit": 3, "resume": True, "cells": False, **kw})


class _Started(Exception):
    pass


def _plan(tmp_path: Path, a):
    def start():
        raise _Started

    return [(f"{a.name}arm-s{s}", tmp_path / f"{a.name}-s{s}-server.counts.json", start,
             ["--games", "4", "--purpose", f"{a.name}arm-s{s}", "--port", str(a.port)]) for s in (0, 1)]


def test_a_head_to_head_refuses_another_identity_under_its_name(tmp_path, monkeypatch):
    import itertools

    import final_read
    import h2h_read

    import anvil.training.selfplay as sp

    monkeypatch.setattr(h2h_read, "RUNS_DIR", tmp_path)
    ids = itertools.count()
    monkeypatch.setattr(sp, "queue_id", lambda group: f"{group}-{next(ids)}")
    a = _h2h_args(tmp_path)
    plan = _plan(tmp_path, a)
    # the first launch records its identity, then its servers start (here they fail, and its end is recorded)
    with pytest.raises(_Started):
        h2h_read._resume_queue(a, plan, 1)
    rec = json.loads((tmp_path / "hx-h2h.identity.json").read_text())
    assert rec["segments"] == 1 and rec["segment_games"] == [{"before": {"0": 0, "1": 0}, "after": {"0": 0, "1": 0}}]
    for s in (0, 1):
        (tmp_path / f"hx-s{s}-server.counts.json").write_text("{}")
    # Astra's counterexample: another port under the same name, no live-writer check, the counts deleted and the
    # identity replaced; now refused with every file kept
    b = _h2h_args(tmp_path, port=2)
    with pytest.raises(SystemExit, match="holds another read under the name hx"):
        h2h_read._resume_queue(b, _plan(tmp_path, b), 1)
    assert json.loads((tmp_path / "hx-h2h.identity.json").read_text()) == rec
    assert all((tmp_path / f"hx-s{s}-server.counts.json").exists() for s in (0, 1))
    # the same identity whose queue never came to be: a live writer of it refuses before anything is removed
    monkeypatch.setattr(final_read, "live_writers", lambda dirs, gid: [f"pid 1: {gid}"])
    with pytest.raises(SystemExit, match="is alive"):
        h2h_read._resume_queue(a, plan, 1)
    assert all((tmp_path / f"hx-s{s}-server.counts.json").exists() for s in (0, 1))
    monkeypatch.setattr(final_read, "live_writers", lambda dirs, gid: [])
    with pytest.raises(_Started):
        h2h_read._resume_queue(a, plan, 1)
    again = json.loads((tmp_path / "hx-h2h.identity.json").read_text())
    assert again["queue"] != rec["queue"] and again["segments"] == 1
    assert not any((tmp_path / f"hx-s{s}-server.counts.json").exists() for s in (0, 1))
    # counts with no record: another read's, never deleted
    (tmp_path / "hx-h2h.identity.json").unlink()
    (tmp_path / "hx-s0-server.counts.json").write_text("{}")
    with pytest.raises(SystemExit, match="stand with no identity record"):
        h2h_read._resume_queue(a, plan, 1)


def test_a_head_to_head_resumes_only_its_own_queue(tmp_path, monkeypatch):
    import hashlib

    import h2h_read
    from _pilot_runs import PAIRS_SHA, PAIRS_TXT, pilot_run

    monkeypatch.setattr(h2h_read, "RUNS_DIR", tmp_path)
    (tmp_path / "queues").mkdir()
    jar = "j" * 64
    argv = ["--games", "4", "--games-per-pair", "1", "--seed-base", str(lr.H2H_BASE), "--bridge", "local",
            "--format", "Commander", "--pool-version", "cf2ca6ba"]
    ident = {"jar_sha256": jar, "pairs_sha256": PAIRS_SHA,
             "members": [["la-h2h-xarm-s0", argv], ["la-h2h-xarm-s1", argv]]}
    q = "la-h2h-x-q-1"
    runs = [pilot_run(tmp_path, f"la-h2h-xarm-s{s}-20270101-00000{s}", lr.H2H_BASE, None, "WLWL",
                      queue={"group": q}, purpose=f"la-h2h-xarm-s{s}", census=True, obs=True, bridge="local")
            for s in (0, 1)]
    assert hashlib.sha256(PAIRS_TXT.encode()).hexdigest() == PAIRS_SHA
    (tmp_path / "queues" / f"{q}.queue.json").write_text(json.dumps({"runs": [r.name for r in runs]}))
    record = {"identity": ident, "queue": q}
    assert h2h_read.h2h_identity_runs(record, ident) == runs
    # another read's identity: a fresh queue, never these arms
    assert h2h_read.h2h_identity_runs(record, {**ident, "jar_sha256": "k" * 64}) is None
    assert h2h_read.h2h_identity_runs({**record, "queue": "la-h2h-x-q-2"}, ident) is None
    # the queue holding another run, or an arm of other flags, refuses
    (tmp_path / "queues" / f"{q}.queue.json").write_text(json.dumps({"runs": [runs[0].name]}))
    with pytest.raises(SystemExit, match="not one run per seat arm"):
        h2h_read.h2h_identity_runs(record, ident)
    (tmp_path / "queues" / f"{q}.queue.json").write_text(json.dumps({"runs": [r.name for r in runs]}))
    m = json.loads((runs[1] / "run.json").read_text())
    # Astra's counterexample: an arm turned searched and labelled; and the GPU yield
    for change, field in (({"forge_args": ["-search"]}, "forge_args"), ({"labels": True}, "labels"),
                          ({"games_per_pair": 5}, "games_per_pair"), ({"yield_gpu": True}, "yield_gpu")):
        (runs[1] / "run.json").write_text(json.dumps({**m, **change}))
        with pytest.raises(SystemExit, match=f"{field} differ"):
            h2h_read.h2h_identity_runs(record, ident)


# ---- 3. the evidence the decision and the close stand on ----

def test_line_one_is_recomputed_from_its_arms(tmp_path, monkeypatch):
    # Astra's counterexample: a stored unconfirmed line whose arms recompute t = +4.66
    w = World(tmp_path, monkeypatch)
    w.generation(line="unconfirmed")
    with pytest.raises(SystemExit, match="reads 'unconfirmed'; its arms recompute 'confirmed'"):
        lr.lift_state(w.gen, w.t2, w.teacher)
    # the near miss, then the pooled read of both tranches
    w2 = World(tmp_path / "b", monkeypatch)
    w2.generation(wins_s=(51, 51))
    assert lr.lift_state(w2.gen, w2.t2, w2.teacher)["state"] == "awaiting-t2"
    w2.second_tranche(wins_s=(53, 53))
    got = lr.lift_state(w2.gen, w2.t2, w2.teacher)
    assert got["state"] == "confirmed" and len(got["searched"]) == 4


# ---- 5. completion coverage and the registered recipes ----

def test_a_stage_done_holds_its_own_files(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch)
    # Astra's counterexample: a generation DONE of its manifest alone
    w.done(w.gen, ["manifest.json"])
    with pytest.raises(SystemExit, match="its stage's files are"):
        w.decide()
    with pytest.raises(SystemExit, match="its stage's files are"):
        lr.done_digests(w.gen)  # `done-digests --dir`, as the generation's driver calls it
    w.done(w.gen, list(lr.GEN_FILES))
    w.done(w.shake, ["doses.json"])
    with pytest.raises(SystemExit, match="its stage's files are"):
        w.decide()


@pytest.mark.parametrize("change,match", [
    # Astra's counterexample: every strength run's jar hash changed alike
    ("jar", "jar_sha256"),
    ("labels", "labels"),
    ("recipe", "not the registered recipe"),
])
def test_the_arms_are_their_registered_recipe_as_they_are_now(tmp_path, monkeypatch, change, match):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
    if change == "recipe":
        m = w.reads / "T05-20270511.manifest.json"
        lr.write_json(m, {**json.loads(m.read_text()), "games_per_pair": 2})
        # the record binds the manifest's digest: re-mark it as a driver would after a changed manifest
        rec = json.loads((w.reads / "T05-20270511.done.json").read_text())
        lr.done_mark(w.reads / "T05-20270511", m, Path(w.ckpt["T05"]), "lardT05-11", "plain", rec["runs"],
                     Path(rec["verify"]))
    else:
        for rd in w.runs.glob("lard*arm-s*"):
            m = json.loads((rd / "run.json").read_text())
            m.update(jar_sha256="k" * 64) if change == "jar" else m.update(labels=True)
            (rd / "run.json").write_text(json.dumps(m))
    with pytest.raises(SystemExit, match=match):
        w.decide()


# ---- §1: the fit's anchor population and ability table ----

@pytest.mark.parametrize("change,match", [
    ("anchors", "anchor stores"),
    ("abilities", "ability table"),
    ("published_ckpt", "not the checkpoint the selection published"),
    ("published_eval", "not the evaluation the manifest entry published"),
])
def test_the_fits_inputs_are_the_plans(tmp_path, monkeypatch, change, match):
    w = World(tmp_path, monkeypatch)
    w.generation()
    w.fit_grid({"T05": 1500, "T025": 2000})
    c = json.loads((w.fit / "contract.json").read_text())
    if change == "anchors":
        c["inputs"]["anchor_stores"] = []
    elif change == "abilities":
        c["inputs"]["abilities"][".json"] = "0" * 64
    if change in ("anchors", "abilities"):
        lr.write_json(w.fit / "contract.json", c)
    else:
        sel = json.loads((w.fit / "selection-T0.05.json").read_text())
        if change == "published_ckpt":
            sel["chosen_ckpt_sha256"] = "0" * 64
        lr.write_json(w.fit / "selection-T0.05.json", sel)
        man = json.loads((w.fit / "manifest.json").read_text())
        if change == "published_eval":
            man["selections"]["0.05"]["chosen_eval_sha256"] = "0" * 64
        man["selections"]["0.05"]["sha256"] = sha(w.fit / "selection-T0.05.json")
        lr.write_json(w.fit / "manifest.json", man)
    with pytest.raises(SystemExit, match=match):
        lr.fit_doses(w.fit, sha(w.teacher), w.searched)


# ---- 6. the precon extensions ----

def test_a_precon_extension_binds_its_source_and_the_files_it_loads(tmp_path, monkeypatch):
    w = _h2h_world(tmp_path, monkeypatch)
    w.h2h("T05")
    w.precon("T05")
    lines, final = w.decide()
    assert final["precon"] and final["dose"] == "T05"
    out, names = w.reads / "precon-405", Path("pc/precon-names.txt")
    assert lr.precon_extension(out, w.teacher, "precon-v", names)["source_sha256"] == sha(w.teacher)
    with pytest.raises(SystemExit, match="source_sha256"):
        lr.precon_extension(out, w.ckpt["T05"], "precon-v", names)
    # Astra's counterexample: the pool manifest the server loads, gone or changed
    (out / "pool-precon-v.json").write_text('{"pool": {}}')
    with pytest.raises(SystemExit, match="pool manifest"):
        lr.precon_extension(out, w.teacher, "precon-v", names)
    (out / "pool-precon-v.json").write_text("{}")
    Path("data/embeddings/precon-v-qwen3.safetensors").write_text("another table")
    with pytest.raises(SystemExit, match="embedding table"):
        lr.precon_extension(out, w.teacher, "precon-v", names)
    Path("data/embeddings/precon-v-qwen3.safetensors").write_text(".safetensors")
    (out / "ckpt-precon-v-idnull.pt").write_bytes(b"another")
    with pytest.raises(SystemExit, match="not the file its extension record names"):
        lr.precon_extension(out, w.teacher, "precon-v", names)


# ---- 6. the completion files and the pairing's provenance ----

def test_a_done_file_holds_only_with_its_digests(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    with pytest.raises(SystemExit, match="is not there"):
        lr.done_digests(tmp_path, files={"a.json"})
    (tmp_path / "DONE").write_text(f"a.json {sha(tmp_path / 'a.json')}\n")
    assert lr.done_digests(tmp_path, files={"a.json"}) == {"a.json": sha(tmp_path / "a.json")}
    with pytest.raises(SystemExit, match="holds no stage"):
        lr.done_digests(tmp_path)
    (tmp_path / "a.json").write_text('{"changed": 1}')
    with pytest.raises(SystemExit, match="changed since"):
        lr.done_digests(tmp_path, files={"a.json"})
    (tmp_path / "DONE").write_text("a.json\n")
    with pytest.raises(SystemExit, match="not one file and its sha256"):
        lr.done_digests(tmp_path, files={"a.json"})


def test_the_pilots_pairing_requires_its_provenance(tmp_path):
    from _pilot_runs import pilot_run
    from paired_arms import validated_pairs

    def side(tag, **m):
        return [pilot_run(tmp_path, f"{tag}arm-s{s}-1-1", 7, s, "WLW", **m) for s in (0, 1)]

    validated_pairs(side("a"), side("b"), [7])
    for m, match in (({"jar_sha256": None}, "name no jar_sha256"), ({"n_pairs": None}, "no pairs_sha256 or n_pairs"),
                     ({"games_per_pair": 0}, "not a positive count")):
        with pytest.raises(SystemExit, match=match):
            validated_pairs(side(f"c{len(match)}", **m), side(f"d{len(match)}", **m), [7])
    # decks compare whole: a directory-qualified deck is not the bare deck of the same name
    a = side("e")
    g = [json.loads(x) for x in (a[0] / "games.jsonl").read_text().splitlines()]
    g[0]["decks"] = ["sub/" + d for d in g[0]["decks"]]
    (a[0] / "games.jsonl").write_text("".join(json.dumps(x) + "\n" for x in g))
    with pytest.raises(SystemExit, match="not its scheduled row"):
        validated_pairs(a, side("f"), [7])


# ---- Neon's three defects of the segment evidence ----

def test_an_active_segment_that_finished_no_game_stands_on_its_routing():
    """Neon's defect 2: a resumed segment whose one game went to skips.json, or whose worker was lost before
    its game finished, routed asks cleanly from both seats and finished none; it is not refused as idle."""
    import h2h_read

    record = {"segments": 2, "segment_games": [{"before": {"0": 0, "1": 0}, "after": {"0": 3, "1": 4}},
                                               {"before": {"0": 3, "1": 4}, "after": {"0": 3, "1": 4}}]}
    s0 = {"seat_requests": {"0": 40, "1": 40}, "seat_unrouted": 0, "seat1_asks": 40}
    s1 = {"seat_requests": {"0": 40, "1": 40}, "seat_unrouted": 0, "seat0_asks": 40}
    assert h2h_read.segment_problems(record, {"0": [s0, s0], "1": [s1, s1]}) == []
    # routing from one seat only, or none from the B checkpoint, still refuses where no game finished
    one = {"seat_requests": {"0": 40}, "seat_unrouted": 0, "seat1_asks": 40}
    assert any("seats [0] only" in x for x in h2h_read.segment_problems(record, {"0": [s0, one], "1": [s1, s1]}))
    noB = {"seat_requests": {"0": 40, "1": 40}, "seat_unrouted": 0}
    assert any("seat-1 checkpoint" in x for x in h2h_read.segment_problems(record, {"0": [s0, noB], "1": [s1, s1]}))


def test_an_idle_segment_needs_every_fleet_childs_counts():
    """Neon's defect 3: an idle segment whose merged counts lack a dead fleet child's (its asks unknown)."""
    import h2h_read

    record = {"segments": 1, "segment_games": [{"before": {"0": 0, "1": 0}, "after": {"0": 0, "1": 0}}]}
    idle = {"seat_requests": {}, "seat_unrouted": 0, "servers": 2}
    assert h2h_read.segment_problems(record, {"0": [{**idle, "fleet_parts": 2}], "1": [{**idle, "fleet_parts": 2}]}) == []
    got = h2h_read.segment_problems(record, {"0": [{**idle, "fleet_parts": 1}], "1": [{**idle, "fleet_parts": 2}]})
    assert got == ["arm s0 segment 0: counts of 1 of its 2 servers"]


def test_a_segment_that_failed_records_its_end(tmp_path, monkeypatch):
    """Neon's defect 1: a harness error during a segment shuts its fleets down cleanly and leaves an untouched
    arm's counts empty; the segment's end is recorded in the same `finally`, so the untouched arm stands idle
    on evidence and the read publishes once its games are played, never refused for good."""
    import itertools
    import subprocess

    import final_read
    import h2h_read

    import anvil.training.selfplay as sp

    monkeypatch.setattr(h2h_read, "RUNS_DIR", tmp_path)
    ids = itertools.count()
    monkeypatch.setattr(sp, "queue_id", lambda group: f"{group}-{next(ids)}")
    a = _h2h_args(tmp_path)
    stopped: list = []
    monkeypatch.setattr(h2h_read, "_stop_server", lambda srv: stopped.append(srv))
    plan = [(p, c, (lambda s=s: f"srv{s}"), argv) for s, (p, c, _, argv) in enumerate(_plan(tmp_path, a))]
    # the first launch fails after its servers started and before its queue: the end is recorded all the same
    def fail(*args, **kw):
        raise subprocess.CalledProcessError(1, "harness")

    monkeypatch.setattr(h2h_read, "launch_queue", fail)
    with pytest.raises(subprocess.CalledProcessError):
        h2h_read._resume_queue(a, plan, 1)
    assert stopped == ["srv0", "srv1"]
    rec = json.loads((tmp_path / "hx-h2h.identity.json").read_text())
    assert rec["segment_games"] == [{"before": {"0": 0, "1": 0}, "after": {"0": 0, "1": 0}}]
    # a resumed segment whose harness fails while arm s0 plays and s1 is untouched: s1's end equals its start
    arms = [tmp_path / f"hxarm-s{s}" for s in (0, 1)]
    for d in arms:
        d.mkdir()
    done = {arms[0]: {"i": {0, 1}}, arms[1]: {"i": {0}}}
    monkeypatch.setattr(sp, "_games_done", lambda d: done[d])
    monkeypatch.setattr(h2h_read, "h2h_identity_runs", lambda record, ident: arms)
    monkeypatch.setattr(final_read, "live_writers", lambda dirs, gid: [])
    monkeypatch.setattr(final_read, "_stopped", lambda dirs: False)
    monkeypatch.setattr(sp, "yield_voids", lambda d: None)
    monkeypatch.setattr(sp, "quarantine_unfinished", lambda dirs: {"invocations": 0})
    monkeypatch.setattr(h2h_read, "batches_short", lambda dirs: True)
    monkeypatch.setattr(h2h_read, "_run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        h2h_read._resume_queue(a, plan, 1)
    rec = json.loads((tmp_path / "hx-h2h.identity.json").read_text())
    assert rec["segments"] == 2 and rec["segment_games"][1] == {"before": {"0": 2, "1": 1}, "after": {"0": 2, "1": 1}}
    # the routing such a failure leaves (s0 served before the error, s1 untouched) then a segment that finishes
    # s1: no segment is refused
    served = {"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0}
    idle = {"seat_requests": {}, "seat_unrouted": 0}
    rec["segments"] = 3
    rec["segment_games"].append({"before": {"0": 2, "1": 1}, "after": {"0": 2, "1": 2}})
    parts = {"0": [idle, {**served, "seat1_x": 1}, idle], "1": [idle, idle, {**served, "seat0_x": 1}]}
    assert h2h_read.segment_problems(rec, parts) == []
    # without the end recorded, as before the fix, the untouched arm's empty counts read unproven
    rec["segment_games"][1].pop("after")
    assert any("arm s1 segment 1 routed no asks and is not recorded idle" in x
               for x in h2h_read.segment_problems(rec, parts))
