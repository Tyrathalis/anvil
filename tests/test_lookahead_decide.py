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


def test_the_doubling_and_its_refusals(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (61, 60))
    w.strength("T025", (60, 61))
    lines, final = w.decide()
    assert lines["verdict"] == "unclear" and lines["better"] == "T05"
    (w.reads / "doubled.tag").write_text("T05\n")
    with pytest.raises(SystemExit, match="is not done|has no binding"):
        w.decide()  # a doubling half played gives no decision
    w.strength("405", (60, 60), bases=lr.DOUBLING_BASES)
    w.strength("T05", (64, 64), bases=lr.DOUBLING_BASES)
    lines2, final2 = w.decide()
    assert final2["by"] == "doubling" and final2["verdict"] == "pass" and final2["dose"] == "T05"
    (w.reads / "doubled.tag").write_text("T025\n")
    with pytest.raises(SystemExit):
        w.decide()


# ---- 3. line 5 from the full report ----

@pytest.mark.parametrize("change,match", [
    ({"games_per_seat": 60}, "differ"),
    ({"complete": False}, "differ"),
    ({"pairs_sha256": "0" * 64}, "differ"),
    ({"segments": 2}, "routing for 1 of 2"),
    ({"routing": {"0": [{"seat_requests": {"0": 5}, "seat_unrouted": 0}],
                  "1": [{"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0}]}}, "did not route both"),
    ({"queue": "another-q"}, "is not seat 0's arm"),
])
def test_line_five_reads_only_the_frozen_head_to_head(tmp_path, monkeypatch, change, match):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
    w.h2h("T05", **change)
    with pytest.raises(SystemExit, match=match):
        w.decide()


def test_line_five_recomputes_its_figures(tmp_path, monkeypatch):
    w = _world(tmp_path, monkeypatch)
    w.strength("405", (60, 60))
    w.strength("T05", (62, 61))
    w.strength("T025", (61, 60))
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


# ---- 5. the precon extensions ----

def test_a_precon_extension_is_bound_to_its_source(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    out = tmp_path / "precon-405"
    out.mkdir()
    (out / "ckpt-precon-v-idnull.pt").write_text("extended")
    names = tmp_path / "names.txt"
    names.write_text("x\n")

    from types import SimpleNamespace

    lr._cmd_extension_mark(SimpleNamespace(out_dir=out, source=w.teacher, version="precon-v", names=names))
    assert lr.precon_extension(out, w.teacher, "precon-v", names)["source_sha256"] == sha(w.teacher)
    other = tmp_path / "other.pt"
    other.write_text("another teacher")
    with pytest.raises(SystemExit, match="source_sha256"):
        lr.precon_extension(out, other, "precon-v", names)
    (out / "ckpt-precon-v-idnull.pt").write_text("extended from elsewhere")
    with pytest.raises(SystemExit, match="not the file its extension record names"):
        lr.precon_extension(out, w.teacher, "precon-v", names)


# ---- 6. the completion files and the pairing's provenance ----

def test_a_done_file_holds_only_with_its_digests(tmp_path):
    (tmp_path / "a.json").write_text("{}")
    with pytest.raises(SystemExit, match="is not there"):
        lr.done_digests(tmp_path)
    (tmp_path / "DONE").write_text(f"a.json {sha(tmp_path / 'a.json')}\n")
    assert lr.done_digests(tmp_path) == {"a.json": sha(tmp_path / "a.json")}
    (tmp_path / "a.json").write_text('{"changed": 1}')
    with pytest.raises(SystemExit, match="changed since"):
        lr.done_digests(tmp_path)
    (tmp_path / "DONE").write_text("a.json\n")
    with pytest.raises(SystemExit, match="not one file and its sha256"):
        lr.done_digests(tmp_path)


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


# ---- 3. the head to head bound to its queue ----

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
    (runs[1] / "run.json").write_text(json.dumps({**m, "games_per_pair": 5}))
    with pytest.raises(SystemExit, match="games_per_pair differ"):
        h2h_read.h2h_identity_runs(record, ident)
