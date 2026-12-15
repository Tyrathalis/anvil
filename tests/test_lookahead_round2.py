"""The lookahead pilot's second round (docs/design/v2-lookahead-round2.md): the round is the arm file's to say
(LOOKAHEAD_ARM; the pilot by default), one round's command refuses the other's evidence, the fit's handoff under
the one-dose one-rate grid, lines 1 and 4 to 6 at their boundaries, the lines recomputed from verified evidence,
and the chain's stop at each line (scripts/v2_lookahead_round2.sh, run whole with every game, fit and read
stubbed)."""

import hashlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import arm_close_report as acr  # noqa: E402
import lookahead_reads as lr  # noqa: E402
from _pilot_world import sha  # noqa: E402
from _round2_world import ARM, Round2World, pilot_world, round2_seeds  # noqa: E402
from test_lookahead_reads import FAKE_PY, GOOD_LOG, WANT, _searched  # noqa: E402

STATE_DIGEST = lr.state_digest  # the real one: Round2World gives its text checkpoints stand-in digests
SERVING_CONFIG = lr.serving_config  # likewise


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.delenv(lr.ARM_ENV, raising=False)
    return pilot_world(tmp_path, monkeypatch)


@pytest.fixture
def world(pilot, monkeypatch):
    return Round2World(pilot, monkeypatch)


def real_round(monkeypatch) -> lr.Round:
    """The round of the real arm file. Its teacher's sha256 is the placeholder until the teacher's copy is
    written (`restore-alloc`) and filled in; until then the round is read here with a stand-in digest."""
    doc = lr.arm_doc(ARM)
    if doc["seeds"]["teacher"]["sha256"] == lr.UNFILLED_SHA:
        doc = {**doc, "seeds": {**doc["seeds"], "teacher": {**doc["seeds"]["teacher"], "sha256": "5" * 64}}}
        monkeypatch.setattr(lr, "arm_doc", lambda arm, real=lr.arm_doc: doc if arm == ARM else real(arm))
    monkeypatch.setenv(lr.ARM_ENV, ARM)
    return lr.the_round()


# ---- the selection: the pilot by default, the round from its own arm file ----

def test_the_default_arm_is_the_pilot_and_its_round_is_the_constants(monkeypatch):
    monkeypatch.delenv(lr.ARM_ENV, raising=False)
    assert lr.selected_arm() == lr.PILOT_ARM
    monkeypatch.setenv(lr.ARM_ENV, "")
    assert lr.selected_arm() == lr.PILOT_ARM
    rnd = lr.the_round()
    assert rnd.arm == lr.PILOT_ARM and rnd.dir == lr.PILOT and rnd.arm_file == lr.ARM_FILE
    assert rnd.names == {"generation": "lagen", "tranche2": "lat2", "shakedown": "lash", "strength": "lard",
                         "smoke": "lasmoke"}
    assert rnd.teacher_tag == "405" and rnd.doses == lr.PILOT_DOSES and list(rnd.doses) == ["T05", "T025"]
    assert rnd.fit_grid == lr.FIT_GRID and rnd.fit_checkpoints == lr.FIT_CHECKPOINTS
    assert (rnd.gen_base, rnd.t2_base, rnd.shake_base) == (20270501, 20270502, 20270510)
    assert rnd.strength_bases == (20270511, 20270512) and rnd.reference is None and rnd.first_step is None
    assert str(rnd.teacher) == "data/training/big-run/iter-405/train/last.pt"
    env = lr.round_env(rnd)
    assert env["LA_DIR"] == "data/runs/lookahead-pilot" and env["LA_GEN_NAME"] == "lagen" and env["LA_T2_SEED"] == "20270502"
    assert env["LA_DOSE_TAGS"] == "T05 T025" and env["LA_FIT_LRS"] == "3e-06,1e-05,3e-05" and env["LA_REFERENCE"] == ""
    monkeypatch.setenv(lr.ARM_ENV, "../x")
    with pytest.raises(SystemExit, match="not an arm's name"):
        lr.selected_arm()
    monkeypatch.setenv(lr.ARM_ENV, "v2-no-such-arm")
    with pytest.raises(SystemExit, match="no arm file"):
        lr.the_round()


def test_the_second_round_reads_its_own_seeds(monkeypatch):
    rnd = real_round(monkeypatch)
    assert rnd.arm == ARM and rnd.dir == Path("data/runs/lookahead-round2")
    assert rnd.arm_file == REPO / "docs/data/arms/v2-lookahead-round2.yaml"
    assert rnd.names == {"generation": "l2gen", "shakedown": "l2sh", "strength": "l2rd", "smoke": "l2smoke"}
    assert str(rnd.teacher) == "data/training/la-round2-teacher/last.pt"
    assert rnd.first_step is not None
    assert rnd.first_step["sha256"] == "3969719138e66bb1c23cbc96298cec22ac287160cd5ec433ad42e3806f84de4d"
    assert rnd.seeds["teacher"]["sha256"] != rnd.first_step["sha256"]  # a copy with the allocation fit restored
    assert rnd.teacher_tag == "T05" and rnd.doses == {"R2": 0.05}
    assert rnd.fit_grid == {"doses": [0.05], "lrs": [1e-5], "fit_type": "dose", "steps": 4000, "save_every": 500,
                            "warmup": 150, "batch": 256}
    assert rnd.fit_checkpoints == lr.FIT_CHECKPOINTS  # the pilot's schedule: every 500 steps to 4,000
    assert (rnd.gen_base, rnd.t2_base, rnd.shake_base, rnd.strength_bases) == (20270502, None, 20270519,
                                                                              (20270517, 20270518))
    assert rnd.reference is not None and rnd.reference["tag"] == "405" and rnd.first_step is not None
    env = lr.round_env(rnd)
    assert env["LA_GEN_PAIRS"] == "data/pool/lookahead-pilot/pairs-t2-20270502.txt" and env["LA_GEN_SEED"] == "20270502"
    assert (env["LA_GEN_GAMES"], env["LA_GEN_GPP"], env["LA_STRENGTH_GAMES"], env["LA_STRENGTH_GPP"]) == ("2500", "5", "2500", "5")
    assert env["LA_T2_SEED"] == env["LA_T2_NAME"] == "" and env["LA_DOSE_TAGS"] == "R2"
    assert env["LA_FIT_DOSES"] == "0.05" and env["LA_FIT_LRS"] == "1e-05" and env["LA_STRENGTH_BASES"] == "20270517 20270518"
    assert env["LA_REFERENCE"] == "data/training/big-run/iter-405/train/last.pt" and env["LA_SHAKE_NAME"] == "l2sh"
    # the assignments evaluate in a shell as they were written
    text = "".join(f"{k}={shlex.quote(v)}\n" for k, v in env.items())
    got = subprocess.run(["bash", "-c", text + 'printf "%s|%s" "$LA_SEARCH" "$LA_STRENGTH_BASES"'], capture_output=True, text=True)
    assert got.stdout == f"{rnd.seeds['search_flags']}|20270517 20270518"


def test_the_second_rounds_arm_file_is_the_pilots_recipe_on_new_seeds(monkeypatch):
    """What the plan holds fixed is copied from the pilot's arm file, and what it changes is on seeds no pilot
    read used."""
    import yaml

    r2 = yaml.safe_load((REPO / "docs/data/arms/v2-lookahead-round2.yaml").read_text())
    p = yaml.safe_load(lr.ARM_FILE.read_text())
    s2, sp = r2["seeds"], p["seeds"]
    for k in ("jar", "abilities", "schedule", "census_rawcap"):
        assert s2[k] == sp[k], k
    # the search flags are the pilot's but for the allocation's threshold, which is the teacher's own
    f2, fp = s2["search_flags"].split(), sp["search_flags"].split()
    at = fp.index("-searchalloc") + 1
    assert f2[:at] == fp[:at] and f2[at + 1:] == fp[at + 1:] and (f2[at], fp[at]) == ("0.0128", "0.01855")
    assert s2["teacher"]["alloc_tau"] == lr.flag_tau(s2["search_flags"]) == 0.0128 and "alloc_tau" not in sp["teacher"]
    # the generation is the matchups and seed base the pilot registered for a second tranche and never played
    assert all(s2["generation"][k] == sp["tranche2"][k]
               for k in ("seed_base", "pairs", "sha256", "matchups", "games_per_pair", "games_per_seat", "workers", "servers"))
    assert "tranche2" not in s2 and s2["generation"]["arms"] == ["searched", "plain"]
    assert all(r.get("omitted") for r in p["reads"] if r["id"] in ("la-lift-pooled", "la-t2-recall"))
    assert hashlib.sha256((REPO / s2["generation"]["pairs"]).read_bytes()).hexdigest() == s2["generation"]["sha256"]
    # the first step is the pilot's served T 0.05 checkpoint, the teacher a file of its own that names it as
    # the source of its weights and the reference as the source of its allocation fit; the reference is the
    # pilot's teacher
    first = next(r for r in p["reads"] if r["id"] == s2["first_step"]["read"])
    assert s2["first_step"]["sha256"] == first["expect"]["a_ckpt_sha256"] != s2["teacher"]["sha256"]
    assert s2["teacher"]["path"] == "data/training/la-round2-teacher/last.pt"
    assert s2["teacher"]["weights_of"] == "data/runs/lookahead-pilot/fit/fit-T0.05-lr1e-05/step-2000.pt"
    assert s2["teacher"]["alloc_fit_of"] == s2["reference"]["path"]
    assert lr.HEX64.fullmatch(s2["teacher"]["sha256"])
    assert s2["reference"]["sha256"] == sp["teacher"]["sha256"] == first["expect"]["b_ckpt_sha256"]
    assert s2["reference"]["path"] == sp["teacher"]["path"]
    assert {k: s2["shakedown"][k] for k in ("pairs", "games_per_pair", "games_per_seat")} == \
        {k: sp["shakedown"][k] for k in ("pairs", "games_per_pair", "games_per_seat")}
    assert {k: s2["strength"][k] for k in ("pairs", "games_per_pair", "games_per_seat")} == \
        {k: sp["strength"][k] for k in ("pairs", "games_per_pair", "games_per_seat")}
    used = {sp["generation"]["seed_base"], sp["shakedown"]["seed_base"], *sp["strength"]["seed_bases"],
            *sp["doubling"]["seed_bases"], sp["head_to_head"]["seed_base"], sp["precon"]["seed_base"]}
    assert not used & {s2["generation"]["seed_base"], s2["shakedown"]["seed_base"], *s2["strength"]["seed_bases"]}
    # the pooled read is on the pilot's bases and the round's
    pooled = next(r for r in r2["reads"] if r["id"] == "la2-T05-over-405-pooled")
    assert pooled["seed_bases"] == sorted([*first["seed_bases"], *s2["strength"]["seed_bases"]])


def test_a_rounds_seeds_are_refused_when_they_could_meet_the_pilots(pilot):
    good = round2_seeds(pilot)
    assert lr.round_of("x", good).names["strength"] == "l2rd"

    def refused(match: str, **change) -> None:
        seeds = {**good, **change}
        with pytest.raises(SystemExit, match=match):
            lr.round_of("x", seeds)

    with pytest.raises(SystemExit, match="no `names`"):
        lr.round_of("x", {k: v for k, v in good.items() if k != "names"})
    refused("not a directory of its own", dir="data/runs/lookahead-pilot")
    refused("not a directory of its own", dir="data/runs/lookahead-round2/deeper")
    refused("not a directory of its own", dir="/abs/data/runs/x")
    # a name that a glob of the pilot's would match, or that matches the pilot's, either way round
    for name in ("la", "lagen2", "lard", "lash", "lat"):
        refused("is a prefix of, or begins with", names={**good["names"], "generation": name})
    refused("is a prefix of, or begins with", names={**good["names"], "shakedown": "l2rdx"})
    refused("not a prefix for each of", names={**good["names"], "tranche2": "l2t2"})
    refused("tags .* are not distinct", fit={**good["fit"], "doses": {"T05": 0.05}})
    refused("tags .* are not distinct", fit={**good["fit"], "doses": {"405": 0.05}})
    refused("write 1.0e-5", fit={**good["fit"], "lrs": ["1e-5"]})  # YAML reads 1e-5 as a string
    refused("write 5.0e-2", fit={**good["fit"], "doses": {"R2": "5e-2"}})
    refused("share a temperature", fit={**good["fit"], "doses": {"R2": 0.05, "R3": 0.05}})
    refused("fit names no doses", fit={**good["fit"], "steps": 0})
    refused("teacher names no path", teacher={"path": "x.pt", "sha256": "0" * 64})
    # a checkpoint's digest is a file's sha256; the placeholder of a file not written yet names what writes it
    refused("teacher.sha256 is the placeholder.*restore-alloc", teacher={**good["teacher"], "sha256": lr.UNFILLED_SHA})
    refused("teacher.sha256 .* is not a file's sha256", teacher={**good["teacher"], "sha256": "FILL-ME"})
    refused("reference.sha256 .* is not a file's sha256", reference={**good["reference"], "sha256": "A" * 64})
    refused("first_step.sha256 .* is not a file's sha256", first_step={**good["first_step"], "sha256": lr.UNFILLED_SHA})
    # a teacher's threshold, where the round names one, is the tau its search flags play at
    flags = "-search -searchrate 1 -searchalloc 0.0128 -searchfloor 0.1"
    assert lr.round_of("x", {**good, "search_flags": flags, "teacher": {**good["teacher"], "alloc_tau": 0.0128}}).arm == "x"
    refused("teacher.alloc_tau 0.0128 is not the tau of -searchalloc", teacher={**good["teacher"], "alloc_tau": 0.0128})
    refused("teacher.alloc_tau 0.01855 is not the tau", search_flags=flags, teacher={**good["teacher"], "alloc_tau": 0.01855})
    refused("teacher.alloc_tau '0.0128' is not the tau", search_flags=flags, teacher={**good["teacher"], "alloc_tau": "0.0128"})
    assert lr.flag_tau(flags) == 0.0128 and lr.flag_tau("-search") is None and lr.flag_tau(["-searchalloc"]) is None
    refused("are the pilot's", shakedown={**good["shakedown"], "seed_base": 20270510})
    refused("are the pilot's", strength={**good["strength"], "seed_bases": [20270512, 20270518]})
    refused("are not distinct", strength={**good["strength"], "seed_bases": [20270519, 20270518]})
    refused("first_step names no", reference=None)


# ---- the lines ----

def test_line_1_with_no_second_tranche_has_no_near_miss():
    assert lr.lift_line(0.999, tranche2=False)[0] == "unconfirmed"
    assert lr.lift_line(1.0, tranche2=False)[0] == "confirmed"
    assert lr.lift_line(1.999, tranche2=False)[0] == "confirmed"
    assert lr.lift_line(-3.0, tranche2=False)[0] == "unconfirmed"
    assert lr.lift_line(float("nan"), tranche2=False)[0] == "no-read" and lr.lift_line(None, tranche2=False)[0] == "no-read"
    with pytest.raises(SystemExit, match="no second tranche"):
        lr.lift_line(2.5, True, tranche2=False)
    # the pilot's line 1 is as it was
    assert [lr.lift_line(t)[0] for t in (0.999, 1.0, 1.999, 2.0)] == ["unconfirmed", "near-miss", "near-miss", "confirmed"]


def test_lines_4_to_6_at_their_boundaries():
    assert lr.second_step_line(2.0)[:2] == ("adds", 4)
    assert lr.second_step_line(7.5)[:2] == ("adds", 4)
    assert lr.second_step_line(1.9999)[:2] == ("unclear", 6)
    assert lr.second_step_line(1.0)[:2] == ("unclear", 6)
    assert lr.second_step_line(0.9999)[:2] == ("does-not-add", 5)
    assert lr.second_step_line(0.0)[:2] == ("does-not-add", 5) and lr.second_step_line(-4.0)[:2] == ("does-not-add", 5)
    for t in (float("nan"), float("inf"), None):
        assert lr.second_step_line(t)[:2] == ("no-read", None)
    assert all(f"line {n}" in lr.second_step_line(t)[2] for t, n in ((2.0, 4), (0.5, 5), (1.5, 6)))


def test_the_arm_files_rules_trigger_one_a_line_at_the_boundaries(monkeypatch):
    monkeypatch.setattr(acr, "REPO", REPO)
    arm = acr.load_arm(ARM)

    def outcomes(read: str, t: float, delta_pp: float = 0.4) -> set[str]:
        return {r["id"] for r in arm["rules"] if r["read"] == read
                and acr.rule_outcome(r, {"paired_delta": 0, "t": 0}, {}, exact=(delta_pp / 100, t))[0] == "TRIGGERED"}

    for t, want in ((0.9999, "lift-unconfirmed"), (1.0, "lift-confirmed"), (3.2, "lift-confirmed")):
        assert outcomes("la2-lift", t) == {want}, t
    for t, want in ((0.9999, "step-does-not-add"), (1.0, "step-unclear"), (1.9999, "step-unclear"), (2.0, "step-adds"),
                    (-2.5, "step-does-not-add")):
        assert outcomes("la2-R2-over-T05", t) == {want}, t
        # the code's line and the arm file's rule are one reading
        assert lr.second_step_line(t)[0] == want.removeprefix("step-"), t
    # line 7 decides nothing: each read is reported whatever it reads
    for read, rule in (("la2-R2-over-405", "both-steps-reported"), ("la2-T05-over-405", "first-step-reported"),
                       ("la2-T05-over-405-pooled", "first-step-pooled-reported")):
        assert outcomes(read, -3.0, -5.0) == {rule} == outcomes(read, 3.0, 5.0)
    fit = next(r for r in arm["rules"] if r["id"] == "fit-step-zero")
    assert acr.rule_outcome(fit, {"stats": {"served_step": 0}}, {})[0] == "TRIGGERED"
    assert acr.rule_outcome(fit, {"stats": {"served_step": 500}}, {})[0] == "not triggered"
    shake = {r["id"]: r for r in arm["rules"] if r["read"] == "la2-R2-shakedown"}

    def stops(**stats):
        base = {"capped": 9, "crashes": 0, "first_veto_pct": 3.49, "pass_gap_pp": 2.0}
        return {k for k, r in shake.items() if acr.rule_outcome(r, {"stats": {**base, **stats}}, {})[0] == "TRIGGERED"}
    assert stops() == set() and len(shake) == 4
    assert stops(capped=10) == {"R2-shakedown-capped"} and stops(crashes=1) == {"R2-shakedown-crash"}
    assert stops(first_veto_pct=3.5) == {"R2-shakedown-veto"} and stops(pass_gap_pp=-2.01) == {"R2-shakedown-pass"}


# the round's arm file as it stood at its launch (commit c1c7dcf), every read unfilled: the close (12-15) filled
# the real file
PRERUN = REPO / "tests/fixtures/v2-lookahead-round2.prerun.yaml"
CLOSED = REPO / "docs/data/arms/v2-lookahead-round2.yaml"


def test_the_second_rounds_fixture_is_the_closed_arm_file_before_its_fill():
    import yaml

    pre, closed = yaml.safe_load(PRERUN.read_text()), yaml.safe_load(CLOSED.read_text())
    assert pre["seeds"] == closed["seeds"] and pre["rules"] == closed["rules"]
    assert [r["id"] for r in pre["reads"]] == [r["id"] for r in closed["reads"]]
    assert all(r["kind"] == c["kind"] and r.get("seed_bases") == c.get("seed_bases")
               for r, c in zip(pre["reads"], closed["reads"], strict=True))


def test_the_second_rounds_arm_file_reads_nothing_before_its_runs(tmp_path, monkeypatch, capsys):
    (tmp_path / "docs/data/arms").mkdir(parents=True)
    (tmp_path / "docs/data/arms" / CLOSED.name).write_text(PRERUN.read_text())
    monkeypatch.setattr(acr, "REPO", tmp_path)
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", ARM, "--dry-run"])
    acr.main()
    out = capsys.readouterr().out
    arm = acr.load_arm(ARM)
    rows = [line for line in out.splitlines() if line.startswith("| `") and " on `" in line]
    assert len(rows) == len(arm["rules"]) == 14 and all("**NOT READ**" in line for line in rows)
    assert all(r.get("a") == [] and r.get("b") == [] for r in arm["reads"] if r["kind"] == "paired")


def test_the_second_rounds_arm_file_as_closed():
    """The round closed 12-15, so the arm file names its runs. The file is read alone here: the runs it names are
    under data/, which a checkout does not carry."""
    arm = acr.load_arm(ARM)
    assert len(arm["rules"]) == 14
    paired = [r for r in arm["reads"] if r["kind"] == "paired"]
    assert all(r["a"] and r["b"] and r["verified"]["a"] and r["verified"]["b"] for r in paired)
    # the pooled first-step read's side a is one network in two files: the pilot's and the round's teacher copy
    pooled = next(r for r in paired if r["id"] == "la2-T05-over-405-pooled")
    assert sorted(pooled["expect"]["a_ckpt_sha256"]) == sorted(
        [arm["seeds"]["first_step"]["sha256"], arm["seeds"]["teacher"]["sha256"]])
    # the five rules the round triggered are resolved, each once
    assert sorted(r["rule"] for r in arm["resolutions"]) == sorted(
        ["lift-confirmed", "step-does-not-add", "both-steps-reported", "first-step-reported",
         "first-step-pooled-reported"])
    assert all(r["action"] == "acted" and r["note"] for r in arm["resolutions"])
    # one rule or more a line of the plan
    lines = {r["source"].split("line ")[1][0] for r in arm["rules"] if "line " in r["source"]}
    assert lines == {"1", "2", "3", "4", "5", "6", "7"}


# ---- the fit's handoff under the one-dose, one-rate grid ----

def test_the_fit_hands_over_the_rounds_one_dose(world):
    world.generation()
    world.fit_grid({"R2": 1500})
    lift = lr.lift_state()
    assert lift["state"] == "confirmed" and lift["searched"] == world.searched
    assert all(Path(r).name.startswith("l2gens") for r in lift["searched"])
    doses = lr.fit_doses(world.fit, sha(world.teacher), lift["searched"])
    assert doses["order"] == ["R2"] and doses["doses"]["R2"]["step"] == 1500 and doses["doses"]["R2"]["lr"] == 1e-5
    assert Path(doses["doses"]["R2"]["ckpt"]) == world.ckpt["R2"]
    assert Path(doses["doses"]["R2"]["ckpt"]).parent.name == "fit-T0.05-lr1e-05"
    # the command, with the round's directories by default
    lr._cmd_doses(SimpleNamespace(fit=world.fit, teacher_ckpt=world.teacher, gen=None, t2=None, out=None))
    with pytest.raises(SystemExit, match="not the frozen teacher"):
        lr._cmd_doses(SimpleNamespace(fit=world.fit, teacher_ckpt=world.reference, gen=None, t2=None, out=None))
    # a grid of another shape in the round's directory is not the round's fit: the pilot's three rates, a second dose
    con = json.loads((world.fit / "contract.json").read_text())
    for change, match in (({"lrs": lr.FIT_GRID["lrs"]}, "grid.lrs"), ({"doses": [0.05, 0.025]}, "grid.doses"),
                          ({"steps": 2000}, "grid.steps")):
        lr.write_json(world.fit / "contract.json", {**con, "grid": {**con["grid"], **change}})
        with pytest.raises(SystemExit, match=match):
            lr.fit_doses(world.fit, sha(world.teacher), lift["searched"])
    lr.write_json(world.fit / "contract.json", con)
    assert lr.fit_doses(world.fit, sha(world.teacher), lift["searched"])["order"] == ["R2"]


def test_the_fit_report_reads_line_2(world):
    world.generation()
    world.fit_grid({"R2": 2000})
    rep = lr.fit_report()
    assert rep["verdict"] == "served" and rep["stats"] == {"served_step": 2000, "G": 0.01, "G_se": 0.001, "lr": 1e-5}
    assert rep["identity"]["tag"] == "R2" and rep["identity"]["seed_bases"] == [20270502]
    assert rep["identity"]["ckpt_sha256"] == sha(world.ckpt["R2"]) and rep["say"].startswith("line 2: the fit serves R2")
    # the first step's G is the pilot's own fit's, read under the pilot's round
    assert rep["first_step"] == {"arm": lr.PILOT_ARM, "dose": "T05", "G": 0.01, "G_se": 0.001, "step": 2000, "lr": 1e-5}
    json.dumps(rep, allow_nan=False)
    world.fit_grid({"R2": None})
    rep = lr.fit_report()
    assert rep["verdict"] == "dropped" and rep["stats"] == {"served_step": 0}
    assert "line 2: the checkpoint rule picked step zero" in rep["say"] and "the round stops" in rep["say"]


def test_the_chains_reports_print_what_the_chain_reads(world, capsys):
    """`lift-state` and `fit-report` print the lines scripts/v2_lookahead_round2.sh takes its decisions from."""
    world.generation()
    world.fit_grid({"R2": 2000})
    lr._cmd_lift_state(SimpleNamespace(gen=None, t2=None, out=str(world.root / "lift-state.json")))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "state confirmed" and out[1].startswith("say line 1: lookahead's lift on T05 reads +")
    assert out[1].endswith(": confirmed") and out[2] == "searched " + ",".join(world.searched)
    # the pilot's own lift is printed beside, recomputed from the pilot's generation
    assert out[3].startswith("beside the first step's (v2-lookahead-pilot) lift +") and "on 240 pairs" in out[3]
    assert " by game (t +" in out[3] and "pp ± " in out[3] and "pp ± " in out[1]  # each lift with its error
    # the recall, which has no line, beside the first step's
    assert out[4] == "recall the allocation's weighted recall on T05's searched games reads 0.900; the first step's read 0.900"
    # each recall is named at its own threshold where the round's flags name one
    assert lr.recall_line("T05", {"round": {"weighted_recall": 0.8712, "se_by_game": 0.0108}, "tau": 0.0128, "first_step_tau": 0.01855,
                                  "first_step": {"weighted_recall": 0.90804, "se_by_game": 0.0098}}) == (
        "the allocation's weighted recall on T05's searched games reads 0.871 ± 0.011 at tau 0.0128; the first step's "
        "read 0.908 ± 0.010 at tau 0.01855")
    stored = json.loads((world.root / "lift-state.json").read_text())
    assert stored["state"] == "confirmed" and stored["recall"]["round"]["weighted_recall"] == 0.9
    assert lr.recall_figure(world.root / "nowhere").keys() == {"not_read"}
    assert lr._recall_text({"weighted_recall": 0.90804, "se_by_game": 0.0098}) == "0.908 ± 0.010"
    lr._cmd_fit_report(SimpleNamespace(fit=None, gen=None, out=str(world.root / "fit-report.json")))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"read R2 {world.ckpt['R2']}" and out[1].startswith("say line 2: the fit serves R2 at step 2000")
    assert out[2].startswith("beside the first step's (v2-lookahead-pilot, T05) G +0.01000")
    rep = json.loads((world.root / "fit-report.json").read_text())
    # the report is one the arm file's read la2-fit takes: its statistics, and the identity its `expect` names
    assert rep["stats"]["served_step"] == 2000 and rep["identity"]["tag"] == "R2"
    world.fit_grid({"R2": None})
    lr._cmd_fit_report(SimpleNamespace(fit=None, gen=None, out=None))
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("dropped R2 ") and "the round stops" in out[1]


def test_an_unconfirmed_lift_prints_its_stop(world, capsys):
    world.generation(wins_s=(49, 50))
    lr._cmd_lift_state(SimpleNamespace(gen=None, t2=None, out=None))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "state unconfirmed" and out[1].endswith(": unconfirmed; nothing is fitted") and out[2] == "searched "


def test_line_1_stands_when_the_first_steps_arm_does_not_read(world, capsys):
    world.generation()
    world.seeds["first_step"] = {**world.seeds["first_step"], "arm": "v2-no-such-arm"}
    lr._cmd_lift_state(SimpleNamespace(gen=None, t2=None, out=str(world.root / "lift-state.json")))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "state confirmed" and out[2] == "searched " + ",".join(world.searched)
    assert out[3].startswith("beside the first step's lift is not read: round: no arm file")
    assert out[4].startswith("recall the allocation's weighted recall on T05's searched games reads 0.900; the first "
                             "step's read not read (round: no arm file")
    stored = json.loads((world.root / "lift-state.json").read_text())
    assert stored["state"] == "confirmed" and stored["recall"]["first_step_tau"] is None


def test_a_first_step_whose_lift_was_pooled_is_printed_beside(tmp_path, monkeypatch, capsys):
    """A first step that needed its second tranche: the lift beside line 1 is the pooled one, on both tranches."""
    from _pilot_world import World

    w = World(tmp_path, monkeypatch)
    w.generation(wins_s=(51, 51))  # two games up in 240: a near miss
    w.second_tranche()
    w.fit_grid({"T05": 2000, "T025": 2000})
    w.shakedown({"T05": "go", "T025": "go"})
    w.strength("405", (60, 60))
    w.strength("T05", (64, 64))
    assert lr.lift_state()["pooled"] == "confirmed"
    world = Round2World(w, monkeypatch)
    world.generation()
    lr._cmd_lift_state(SimpleNamespace(gen=None, t2=None, out=None))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "state confirmed"
    assert out[3].startswith("beside the first step's (v2-lookahead-pilot) lift +") and out[3].endswith("on 480 pairs")
    fl = lr.first_step_lift(world.rnd)
    assert fl["line"] == "confirmed" and fl["n"] == 480 and fl["se_pp"] > 0


# ---- one round's command refuses the other's evidence ----

def test_a_pilot_command_refuses_the_second_rounds_runs(world, monkeypatch):
    world.played()
    pilot = world.pilot
    monkeypatch.delenv(lr.ARM_ENV)  # the pilot's commands, as they were before the round
    assert lr.the_round().arm == lr.PILOT_ARM
    assert lr.lift_state()["searched"] == pilot.searched  # the pilot's own evidence reads as it did
    # by the read's name first (its queue), and by the registered recipe whatever a file is called
    with pytest.raises(SystemExit, match="not of the read's queue lagens"):
        lr.lift_state(world.gen, world.t2, pilot.teacher)
    with pytest.raises(SystemExit, match="not of the read's queue lagens"):
        lr.lift_state(world.gen, world.t2, world.teacher)
    with pytest.raises(SystemExit, match="not the registered recipe"):
        lr.arm_runs(world.gen / "search", world.teacher, "l2gens", "searched", "gen", "teacher", 20270502,
                    world.gen / "manifest.json")
    with pytest.raises(SystemExit, match="not the production fit's contract"):
        lr.fit_doses(world.fit, sha(pilot.teacher), pilot.searched)
    with pytest.raises(SystemExit, match="not the production fit's contract"):
        lr.fit_doses(world.fit)
    for tag, ck in (("R2", world.ckpt["R2"]), ("T05", world.teacher), ("405", world.reference)):
        with pytest.raises(SystemExit):
            lr.strength_runs(world.reads, tag, ck, [20270517])
        with pytest.raises(SystemExit):
            lr.strength_runs(world.reads, tag, ck, lr.STRENGTH_BASES)
    # the pilot's decision is unmoved by the round beside it
    pilot.strength("T025", (61, 60))
    lines, final = pilot.decide()
    text = json.dumps([lines, final])
    assert lines["verdict"] == "pass" and final["dose"] == "T05"
    assert "lardT05-11" in text and "l2rd" not in text and "lookahead-round2" not in text
    with pytest.raises(SystemExit, match="not a second step"):
        lr.round2_lines()
    with pytest.raises(SystemExit, match="not a second step"):
        lr.fit_report()


def test_a_second_round_command_refuses_the_pilots_runs(world):
    world.played()
    pilot = world.pilot
    with pytest.raises(SystemExit, match="not of the read's queue l2gens"):
        lr.lift_state(pilot.gen, pilot.t2, pilot.teacher)
    with pytest.raises(SystemExit, match="not the registered recipe"):
        lr.arm_runs(pilot.gen / "search", pilot.teacher, "lagens", "searched", "gen", "teacher", 20270501,
                    pilot.gen / "manifest.json")
    with pytest.raises(SystemExit, match="not the production fit's contract"):
        lr.fit_doses(pilot.fit, sha(pilot.teacher), pilot.searched)
    with pytest.raises(SystemExit, match="not the production fit's contract"):
        lr.fit_doses(pilot.fit)
    # the pilot's T05 arms are the round's teacher by content, and still not the round's reads
    with pytest.raises(SystemExit):
        lr.strength_runs(pilot.reads, "T05", world.teacher, lr.STRENGTH_BASES)
    with pytest.raises(SystemExit):
        lr.strength_runs(pilot.reads, "405", world.reference, lr.STRENGTH_BASES)
    with pytest.raises(SystemExit, match="R2-20270517 .l2rdR2-17. is not done"):
        lr.round2_lines(reads=pilot.reads)
    # the pilot's own decision, head to head, precon read and doubling are not a second round's
    for what, call in (("decide", lambda: pilot.decide()),
                       ("h2h", lambda: lr._cmd_h2h(SimpleNamespace())),
                       ("precon", lambda: lr._cmd_precon(SimpleNamespace()))):
        with pytest.raises(SystemExit, match=f"{what}: this is the pilot's"):
            call()
    with pytest.raises(SystemExit, match="this is the pilot's"):
        pilot.double_mark("T05")
    # nothing of the pilot's was written by any of it
    assert not list(pilot.reads.glob("lines.json")) and sorted(p.name for p in (world.root / "data/runs").iterdir()
                                                                if p.name.startswith("lookahead")) == [
        "lookahead-pilot", "lookahead-round2"]


def test_a_refused_command_withdraws_nothing_of_another_round(world, monkeypatch, capsys):
    """A command run under one round's selector with the other round's directory removes and writes nothing
    there: the selector and the destination are checked before any withdrawal."""
    world.played()
    pilot = world.pilot
    theirs = {f: pilot.reads / f for f in lr.DECISION_FILES}
    for f in theirs.values():
        f.write_text("the pilot's decision")
    decide = SimpleNamespace(reads=pilot.reads, shake=pilot.shake, fit=pilot.fit, teacher_ckpt=pilot.teacher,
                             gen=pilot.gen, t2=pilot.t2, check=False)
    # the second round selected: the pilot's `decide` is refused before it withdraws the pilot's decision
    with pytest.raises(SystemExit, match="this is the pilot's"):
        lr._cmd_decide(decide)
    with pytest.raises(SystemExit, match="this is the pilot's"):
        lr._cmd_double_mark(SimpleNamespace(**vars(decide), tag="T05"))
    # and the round's own lines, pointed at the pilot's reads, remove no lines.json there
    for args in ({"reads": pilot.reads, "out": None}, {"reads": None, "out": pilot.reads / "lines.json"}):
        with pytest.raises(SystemExit, match="is in the directory of v2-lookahead-pilot"):
            lr._cmd_round2_lines(SimpleNamespace(shake=None, fit=None, gen=None, check=False, **args))
    assert all(f.read_text() == "the pilot's decision" for f in theirs.values())
    # the pilot selected: its `decide`, pointed at the round's reads, removes nothing of the round's
    lr._cmd_round2_lines(SimpleNamespace(reads=None, shake=None, fit=None, gen=None, out=None, check=False))
    lines = (world.reads / "lines.json").read_text()
    (world.reads / "final.json").write_text("the round's")
    monkeypatch.delenv(lr.ARM_ENV)
    with pytest.raises(SystemExit, match=f"is in the directory of {ARM}"):
        lr._cmd_decide(SimpleNamespace(**{**vars(decide), "reads": world.reads}))
    assert (world.reads / "lines.json").read_text() == lines and (world.reads / "final.json").read_text() == "the round's"
    capsys.readouterr()


def test_the_fence_refuses_another_rounds_directory_and_names(world, monkeypatch, tmp_path_factory):
    rounds = lr.registered_rounds()
    assert rounds[lr.PILOT_ARM] == (lr.PILOT, ("lagen", "lat2", "lash", "lard", "la-h2h", "lasmoke"))
    assert rounds[ARM] == (Path("data/runs/lookahead-round2"), ("l2gen", "l2sh", "l2rd", "l2smoke"))
    scratch = tmp_path_factory.mktemp("scratch")
    # the second round selected: its own directory and names, and a directory of no round, are free
    lr.fence("x", [world.reads, world.reads / "lines.json", scratch / "out.json", None, "relative.json"],
             ["l2gens", "l2rdT05-17", "l2smokep", "anything", None, ""])
    for dest in (world.pilot.reads, world.pilot.reads / "lines.json", Path("data/runs/lookahead-pilot"),
                 REPO / "data/runs/lookahead-pilot/gen/recall.json", "data/runs/lookahead-pilot/../lookahead-pilot/x"):
        with pytest.raises(SystemExit, match="nothing is written or withdrawn there"):
            lr.fence("x", [dest])
    for name in ("lagens", "lard405-11", "la-h2h-abc", "lasmokes"):
        with pytest.raises(SystemExit, match="under v2-lookahead-pilot's prefix"):
            lr.fence("x", names=[name])
    # the pilot selected: the other direction
    monkeypatch.delenv(lr.ARM_ENV)
    lr.fence("x", [world.pilot.reads, scratch / "out.json"], ["lagens", "lasmokes"])
    with pytest.raises(SystemExit, match=f"is in the directory of {ARM}"):
        lr.fence("x", [world.reads / "doses.json"])
    with pytest.raises(SystemExit, match=f"under {ARM}'s prefix l2smoke"):
        lr.fence("x", names=["l2smokes"])
    # every command makes the check on its destinations before it runs: `--out`, and what else it writes to
    for argv in (["paired", "--a", "x", "--b", "y", "--bases", "1", "--out", str(world.reads / "lift.json")],
                 ["recall", "--runs", "x", "--out", str(world.root / world.rnd.dir / "gen/recall.json")],
                 ["shakedown", "--tag", "R2", "--dose", "x", "--teacher", "y", "--verdict", str(world.shake / "R2.verdict")],
                 ["done-mark", "--key", str(world.reads / "405-1"), "--manifest", "m", "--ckpt", "c", "--name", "lard405-11",
                  "--role", "plain", "--runs", "r", "--verify", "v"],
                 ["done-mark", "--key", str(scratch / "k"), "--manifest", "m", "--ckpt", "c", "--name", "l2rd405-17",
                  "--role", "plain", "--runs", "r", "--verify", "v"],
                 ["fence", "--dest", str(world.reads)], ["fence", "--name", "l2gen"]):
        monkeypatch.setattr(sys, "argv", ["lookahead_reads.py", *argv])
        with pytest.raises(SystemExit, match=f"{ARM}"):
            lr.main()
    monkeypatch.setattr(sys, "argv", ["lookahead_reads.py", "fence", "--dest", str(scratch), "--name", "lagen"])
    lr.main()
    # a round whose smoke would share the pilot's queue, or another of its own names, is refused
    for smoke in ("lasmoke", "l2gen", "lasmokex"):
        seeds = {**world.seeds, "names": {**world.seeds["names"], "smoke": smoke}}
        with pytest.raises(SystemExit, match="is a prefix of, or begins with"):
            lr.round_of(ARM, seeds)
    assert lr.round_env(lr.round_of(ARM, {**world.seeds, "names": {**world.seeds["names"], "smoke": "l2smoke"}}))["LA_SMOKE_NAME"] == "l2smoke"
    assert lr.round_env(lr.round_of(ARM, world.seeds))["LA_SMOKE_NAME"] == ""


def test_the_two_rounds_runs_share_no_name(world):
    world.played()
    names = [p.name for p in world.runs.iterdir() if "arm-s" in p.name]
    ours = [n for n in names if n.startswith("l2")]
    theirs = [n for n in names if not n.startswith("l2")]
    assert len(ours) == 2 * (2 + 2 + 6) and all(n.startswith(("lagen", "lash", "lard")) for n in theirs)
    import fnmatch

    for pat in ("lagen*", "lat2*", "lash*", "lard*", "la-h2h*"):
        assert not fnmatch.filter(ours, pat), pat
    assert not fnmatch.filter(theirs, "l2*")


# ---- lines 4 to 6 from verified evidence ----

def test_the_lines_recompute_from_every_stages_evidence(world):
    world.played(r2=(70, 70), t05=(64, 64), ref=(60, 60))
    out = world.lines()
    assert (out["verdict"], out["line"], out["dose"], out["teacher"], out["reference"]) == ("adds", 4, "R2", "T05", "405")
    assert out["seed_bases"] == [20270517, 20270518] and out["n"] == 480 and out["t"] >= 2
    assert out["interval95_pp"][0] < out["delta_pp"] < out["interval95_pp"][1] and out["not_read"] == []
    p = out["paired"]
    assert set(p) == {"step", "both_steps", "first_step", "first_step_pooled"}
    assert p["step"]["a"] == world.strength_arms["R2"] and p["step"]["b"] == world.strength_arms["T05"]
    assert p["both_steps"]["b"] == p["first_step"]["b"] == world.strength_arms["405"]
    assert p["step"]["pooled"]["delta_pp"] == pytest.approx(100 * 12 / 240)
    assert p["both_steps"]["pooled"]["delta_pp"] == pytest.approx(100 * 20 / 240)
    assert p["first_step"]["pooled"]["delta_pp"] == pytest.approx(100 * 8 / 240)
    # the pooled read takes the pilot's own arms, read and not written, with the round's
    pooled = p["first_step_pooled"]
    assert pooled["seed_bases"] == [20270511, 20270512, 20270517, 20270518] and pooled["pooled"]["n"] == 960
    assert pooled["a"] == world.pilot.strength_arms["T05"] + world.strength_arms["T05"]
    assert pooled["b"] == world.pilot.strength_arms["405"] + world.strength_arms["405"]
    assert set(pooled["by_base"]) == {"20270511", "20270512", "20270517", "20270518"}
    # the pilot's arms are bound by the file they served, the round's by the teacher's, and the two files hold
    # one state dict
    b = pooled["binding"]
    assert sha(world.first) in b["first_step_arms"] and sha(world.teacher) in b["round_arms"]
    assert b["same_file"] is False and b["state_dict_sha256"] == "w" * 64 and "one digest" in b["say"]
    assert out["fit_G"]["round"]["step"] == 2000 and out["fit_G"]["first_step"]["dose"] == "T05"
    d = out["digests"]
    assert d["gen_DONE"] == sha(world.gen / "DONE") and d["shakedown_DONE"] == sha(world.shake / "DONE")
    assert d["dose_ckpt"] == sha(world.ckpt["R2"]) and d["R2-20270517.done.json"] == sha(world.reads / "R2-20270517.done.json")
    assert f"{lr.PILOT_ARM}:T05-20270511.done.json" in d and len(d) == 7 + 6 + 4
    json.dumps(out, allow_nan=False)


@pytest.mark.parametrize("r2,verdict,line", [((70, 70), "adds", 4), ((65, 64), "unclear", 6), ((62, 64), "does-not-add", 5),
                                             ((64, 64), "no-read", None)])
def test_each_line_reads_on_the_by_game_t(world, r2, verdict, line):
    world.played(r2=r2, t05=(64, 64))
    out = world.lines()
    assert (out["verdict"], out["line"]) == (verdict, line)
    if verdict == "unclear":
        assert 1 <= out["t"] < 2  # two games up in 480 pairs
    if verdict == "no-read":
        assert "t" not in out  # no pair differs: no variance, no verdict, never a clear one


def test_the_lines_refuse_a_round_a_line_ended(world):
    world.generation(wins_s=(49, 50))  # under the plain arms' 50: the lift is unconfirmed
    assert lr.lift_state()["state"] == "unconfirmed" and lr.lift_state()["searched"] == []
    with pytest.raises(SystemExit, match="the lift reads unconfirmed: line 1 ended the round"):
        world.lines()
    with pytest.raises(SystemExit, match="nothing is fitted"):
        lr.fit_report()


@pytest.mark.parametrize("step,verdict,match", [(None, "go", "R2 is dropped .*line 2 ended the round"),
                                                (2000, "stopped", "R2 is stopped .*line 3 ended the round")])
def test_the_lines_refuse_a_dose_that_did_not_go_on(world, step, verdict, match):
    world.played(step=step, verdict=verdict)
    with pytest.raises(SystemExit, match=match):
        world.lines()


def test_the_lines_refuse_arms_that_are_not_the_rounds(world):
    world.played()
    good = world.lines()
    # an arm missing; an arm of another checkpoint; the shakedown's report changed after its DONE
    done = world.reads / "T05-20270518.done.json"
    text = done.read_text()
    done.unlink()
    with pytest.raises(SystemExit):
        world.lines()
    done.write_text(text)
    assert world.lines() == good
    ck = world.ckpt["R2"]
    ck.write_text("another network")
    with pytest.raises(SystemExit):
        world.lines()
    ck.write_text("R2 step 2000")
    assert world.lines() == good
    rep = world.shake / "R2.json"
    lr.write_json(rep, {**json.loads(rep.read_text()), "note": 1})
    with pytest.raises(SystemExit, match="shakedown"):
        world.lines()


def test_a_pooled_read_that_does_not_read_leaves_the_lines_standing(world, capsys):
    world.played()
    read = world.docs[lr.PILOT_ARM]["reads"][0]
    read["a"] = read["a"][:-1]  # the pilot's arm file lists other runs than the completion records
    out = world.lines()
    assert out["verdict"] == "adds" and out["not_read"] == ["first_step_pooled"]
    assert "name other runs" in out["paired"]["first_step_pooled"]["not_read"]
    # the command writes the lines and exits 4 for the read beside them
    path = world.reads / "lines.json"
    args = SimpleNamespace(reads=None, shake=None, fit=None, gen=None, out=None, check=False)
    with pytest.raises(SystemExit) as e:
        lr._cmd_round2_lines(args)
    assert e.value.code == 4 and json.loads(path.read_text())["verdict"] == "adds"
    assert "lines: adds: line 4" in capsys.readouterr().out
    # a first step served by other bytes, or on other bases, is not pooled either
    for change in ({"sha256": "1" * 64}, {"read": "la-T025-plain"}, {"arm": ARM}):
        world.seeds["first_step"] = {**world.seeds["first_step"], **change}
        world.rnd = lr.the_round()
        out = world.lines()
        # a first step's G that does not read is a read beside the lines too, and is named with the rest
        g = ["first_step_G"] if "not_read" in out["fit_G"]["first_step"] else []
        assert out["verdict"] == "adds" and out["not_read"] == ["first_step_pooled", *g], change
        assert g or "sha256" not in change


def test_the_line_stands_on_its_own_two_arms(world, capsys):
    """The reference's arms, the first step's arms and the first step's G are beside the line: none of them
    keeps la-R2 minus la-T05 from being read and written."""
    world.played()
    whole = world.lines()
    assert whole["not_read"] == [] and whole["reference_sha256"] == sha(world.reference)
    # one of the reference's completion records gone: every read against the reference is named, the line stands
    key = world.reads / f"405-{world.rnd.strength_bases[0]}.done"
    key.unlink()
    out = world.lines()
    assert out["verdict"] == "adds" and out["t"] == whole["t"] and out["paired"]["step"] == whole["paired"]["step"]
    assert out["not_read"] == ["both_steps", "first_step", "first_step_pooled"]
    assert all("the reference's arms do not read" in out["paired"][k]["not_read"] for k in out["not_read"])
    assert not any(k.startswith("405-") for k in out["digests"])
    args = SimpleNamespace(reads=None, shake=None, fit=None, gen=None, out=None, check=False)
    with pytest.raises(SystemExit) as e:
        lr._cmd_round2_lines(args)
    got = capsys.readouterr()
    assert e.value.code == 4 and json.loads((world.reads / "lines.json").read_text())["verdict"] == "adds"
    assert got.err.strip() == "beside the lines, not read: both_steps, first_step, first_step_pooled"
    # the line's own arms are not beside it: without one of them nothing is written
    (world.reads / f"T05-{world.rnd.strength_bases[0]}.done").unlink()
    with pytest.raises(SystemExit, match="done"):
        lr._cmd_round2_lines(args)
    assert not (world.reads / "lines.json").exists()


def test_the_verdicts_sentence_is_in_the_file_and_on_one_line_of_the_output(world, capsys):
    """The chain takes the verdict's sentence from lines.json (`sentence`). In the read's output the one line that
    begins `lines: ` is that sentence, whatever order the two streams reach a file in."""
    world.played()
    read = world.docs[lr.PILOT_ARM]["reads"][0]
    read["a"] = read["a"][:-1]  # the pooled read does not read: exit 4, and a line on the error stream
    with pytest.raises(SystemExit) as e:
        lr._cmd_round2_lines(SimpleNamespace(reads=None, shake=None, fit=None, gen=None, out=None, check=False))
    got = capsys.readouterr()
    stored = json.loads((world.reads / "lines.json").read_text())
    assert e.value.code == 4 and stored["sentence"].startswith("adds: line 4: the second step adds (t = 2 or more); R2 minus T05 reads +")
    assert " by game (t +" in stored["sentence"] and stored["sentence"].endswith(f"on {stored['n']} pairs")
    marked = [line for line in (got.out + got.err).splitlines() if line.startswith("lines: ")]
    assert marked == ["lines: " + stored["sentence"]]
    assert got.err.startswith("beside the lines, not read: first_step_pooled")


def test_the_lines_command_writes_checks_and_withdraws(world, capsys):
    world.played(r2=(65, 64))
    path = world.reads / "lines.json"
    args = SimpleNamespace(reads=None, shake=None, fit=None, gen=None, out=None, check=False)
    lr._cmd_round2_lines(args)
    out = capsys.readouterr().out
    stored = json.loads(path.read_text())
    assert stored["verdict"] == "unclear" and "lines: unclear: line 6" in out and "95% interval" in out
    assert "## R2 minus T05 (the line)" in out and "pooled" in out and "the fit's G" in out
    check = SimpleNamespace(**{**vars(args), "check": True})
    lr._cmd_round2_lines(check)
    path.write_text(json.dumps({**stored, "verdict": "adds"}))
    with pytest.raises(SystemExit, match="not the lines as they recompute"):
        lr._cmd_round2_lines(check)
    # evidence that no longer reads withdraws the stored lines
    (world.shake / "DONE").unlink()
    with pytest.raises(SystemExit):
        lr._cmd_round2_lines(args)
    assert not path.exists()


def test_the_first_steps_arms_are_checked_before_anything_plays(world, capsys):
    lr._cmd_first_step_check(SimpleNamespace())
    out = capsys.readouterr().out
    assert "la-T05-plain stands for the pooled read: 4 and 4 runs" in out and "state dicts have one digest" in out
    # a teacher whose weights are not the first step's is refused, and the pooled read is then not read
    world.weights[sha(world.teacher)] = "v" * 64
    with pytest.raises(SystemExit, match="does not hold the weights of the first step's checkpoint"):
        lr._cmd_first_step_check(SimpleNamespace())
    world.played()
    out = world.lines()
    assert out["verdict"] == "adds" and out["not_read"] == ["first_step_pooled"]
    assert "does not hold the weights" in out["paired"]["first_step_pooled"]["not_read"]
    world.weights[sha(world.teacher)] = "w" * 64
    assert world.lines()["not_read"] == []
    (world.pilot.reads / "405-20270512.done.json").unlink()
    with pytest.raises(SystemExit):
        lr._cmd_first_step_check(SimpleNamespace())


# ---- the allocation's fit, before a searched arm plays ----

def test_a_searched_arm_needs_the_allocation_fit_its_flags_name():
    flags: list[str] = "-search -searchrate 1 -searchalloc 0.01855 -searchfloor 0.1".split()
    assert lr.alloc_problems({"alloc_fit": {"tau": 0.01855, "floor": 0.1}}, flags) == []
    assert lr.alloc_problems({}, ["-search", "-searchrate", "1"]) == []  # no allocation asked: nothing to serve
    assert "no alloc_fit record" in lr.alloc_problems({}, flags)[0]
    assert "no alloc_fit record" in lr.alloc_problems({"alloc_fit": None}, flags)[0]
    assert "tau is 0.02" in lr.alloc_problems({"alloc_fit": {"tau": 0.02}}, flags)[0]
    assert "names no tau" in lr.alloc_problems({"alloc_fit": {"tau": 0.02}}, ["-searchalloc"])[0]


def test_the_alloc_check_reads_a_checkpoints_config(tmp_path):
    import torch

    flags = "-search -searchalloc 0.01855"
    for name, cfg in (("fit.pt", {"lookahead_distill": {}}), ("teacher.pt", {"alloc_fit": {"tau": 0.01855}})):
        torch.save({"config": cfg, "model": {}}, tmp_path / name)
    lr._cmd_alloc_check(SimpleNamespace(ckpt=tmp_path / "teacher.pt", search_flags=flags))
    with pytest.raises(SystemExit, match="cannot play this searched arm"):
        lr._cmd_alloc_check(SimpleNamespace(ckpt=tmp_path / "fit.pt", search_flags=flags))


# ---- the teacher's copy with the allocation fit restored, and the pre-check ----

def _toy(path: Path, config: dict, bias: float = 0.0, trunk: float = 1.0) -> Path:
    import torch

    state = {"trunk.weight": torch.full((2, 3), trunk), "trunk.steps": torch.tensor(7), "trunk.empty": torch.zeros(0),
             "alloc_head.weight": torch.ones(1, 3), "alloc_head.bias": torch.tensor([bias])}
    torch.save({"step": 2000, "model": state, "config": config}, path)
    return path


SOURCE_RECORD = {"source": "loop", "tau": 0.01855, "bar": 0.1, "floor": 0.1, "floor_weight": 10.0, "recall_pin": 0.9,
                 "n": 4000, "recall": 0.9227, "prev_tau": 0.02887}


def _evidence(path: Path, fitted: Path, source: Path, taus=(0.01855, 0.0128), **change) -> Path:
    """An `alloc-precheck` report of the two files, the source the one that played, at the given thresholds."""
    def at(t: float) -> dict:
        return {"tau": t, "networks": {tag: {"recall": {"value": 0.85 + 4 * (0.02 - t), "se_by_game": 0.01},
                                             "windows_share": {"value": 0.3 + 15 * (0.02 - t), "se_by_game": 0.005}}
                                       for tag in ("405", "T05")}}

    ev = {"checkpoints": {"405": {"path": str(source), "sha256": sha(source)}, "T05": {"path": str(fitted), "sha256": sha(fitted)}},
          "served": "405", "max_games": None, "bar": 0.1, "floor": 0.1, "rows": 1000, "positives": 80, "games": 50,
          "runs": ["data/runs/s0", "data/runs/s1"], "scores_sha256": "5" * 64, "networks": {"T05": {"tau_at_pin": 0.01282}},
          "at_taus": [at(t) for t in taus], **change}
    path.write_text(json.dumps(ev))
    return path


def test_restore_alloc_writes_the_fitted_weights_with_a_refitted_record(tmp_path, capsys):
    import torch

    fitted = _toy(tmp_path / "fitted.pt", {"embed": "e", "lookahead_distill": {"step": 2000}}, trunk=2.0)
    source = _toy(tmp_path / "source.pt", {"embed": "e", "alloc_fit": SOURCE_RECORD})
    ev = _evidence(tmp_path / "evidence.json", fitted, source)
    out = tmp_path / "copy/last.pt"
    lr._cmd_restore_alloc(SimpleNamespace(fitted=fitted, alloc_from=source, out=out, tau=0.0128, evidence=ev))
    printed = capsys.readouterr().out
    assert "an allocation fit at tau 0.0128 (the tau of" in printed and "was 0.01855)" in printed
    assert "1000 rows, 80 positives; at tau 0.0128: recall 0.8788 ± 0.0100, windows allocated 0.4080 ± 0.0050; at tau 0.01855: recall 0.8558" in printed
    said = dict(line.split(" ", 1) for line in printed.splitlines())
    assert said["sha256"] == sha(out) != sha(fitted) and said["fitted_sha256"] == sha(fitted)
    assert said["evidence_sha256"] == sha(ev) and said["alloc_fit_from_sha256"] == sha(source)
    # one digest for the fitted file's state dict and the copy's, and another for the source's
    assert said["state_dict"].split()[0] == lr.state_digest(fitted) == lr.state_digest(out) != lr.state_digest(source)
    ck, was = (torch.load(p, map_location="cpu", weights_only=False) for p in (out, fitted))
    assert lr.state_differences(ck["model"], was["model"]) == [] and ck["step"] == 2000
    fit = ck["config"].pop("alloc_fit")
    assert ck["config"] == was["config"]  # nothing of the config changes but the record
    prov = fit.pop("provenance")
    # the record: the given tau, the source's definitions, the source's tau as the one before, the evidence's figures
    assert fit == {"source": "restore-alloc", "tau": 0.0128, "bar": 0.1, "floor": 0.1, "floor_weight": 10.0,
                   "recall_pin": 0.9, "prev_tau": 0.01855, "n": 1000, "n_pos": 80, "recall": 0.8788, "windows_share": 0.408}
    assert (prov["fitted_sha256"], prov["alloc_fit_from_sha256"], prov["evidence_sha256"]) == (sha(fitted), sha(source), sha(ev))
    assert prov["state_dict_sha256"] == lr.state_digest(fitted) and prov["scores_sha256"] == "5" * 64
    assert (prov["rows"], prov["positives"], prov["games"], prov["tau_at_pin"]) == (1000, 80, 50, 0.01282)
    assert prov["at_tau"]["tau"] == 0.0128 and prov["at_tau"]["recall"] == {"value": pytest.approx(0.8788), "se_by_game": 0.01}
    assert prov["at_prev_tau"]["tau"] == 0.01855 and prov["at_prev_tau"]["windows_share"]["value"] == pytest.approx(0.32175)
    assert prov["alloc_fit_from_record"] == SOURCE_RECORD
    assert "that network's search margins on that network's games, not this one's" in prov["statement"]
    assert list(out.parent.iterdir()) == [out]  # the temporary copy is gone
    # the copy plays a searched arm at its own tau, and at no other; the fitted file plays none
    lr._cmd_alloc_check(SimpleNamespace(ckpt=out, search_flags="-search -searchalloc 0.0128"))
    with pytest.raises(SystemExit, match="tau is 0.0128, the search flags name 0.01855"):
        lr._cmd_alloc_check(SimpleNamespace(ckpt=out, search_flags="-search -searchalloc 0.01855"))
    with pytest.raises(SystemExit, match="cannot play this searched arm"):
        lr._cmd_alloc_check(SimpleNamespace(ckpt=fitted, search_flags="-search -searchalloc 0.0128"))
    # refused: an output that exists, a fitted file with a record, a source without one, another head
    before, b = sha(out), tmp_path / "b.pt"
    for args, match in (((fitted, source, out, 0.0128, ev), "exists"),
                        ((out, source, b, 0.0128, ev), "already carries an alloc_fit record"),
                        ((fitted, fitted, b, 0.0128, ev), "carries no alloc_fit record"),
                        ((_toy(tmp_path / "other.pt", {}, bias=0.5), source, b, 0.0128, ev), "allocation heads .* are not the same tensors"),
                        ((fitted, source, b, 1.5, ev), "not a threshold on a probability")):
        with pytest.raises(SystemExit, match=match):
            lr.restore_alloc(*args)
    assert sha(out) == before and not b.exists() and not list(tmp_path.glob("*.tmp.*"))


def test_restore_alloc_refuses_evidence_that_is_not_of_its_checkpoints_at_its_tau(tmp_path):
    fitted = _toy(tmp_path / "fitted.pt", {"embed": "e"}, trunk=2.0)
    source = _toy(tmp_path / "source.pt", {"embed": "e", "alloc_fit": SOURCE_RECORD})
    third = _toy(tmp_path / "third.pt", {"embed": "e"}, trunk=3.0)
    out, e = tmp_path / "last.pt", tmp_path / "e.json"
    good = json.loads(_evidence(e, fitted, source).read_text())

    def refused(match: str, tau: float = 0.0128, **kw) -> None:
        with pytest.raises(SystemExit, match=match):
            lr.restore_alloc(fitted, source, out, tau, _evidence(e, fitted, source, **kw))
        assert not out.exists() and not list(tmp_path.glob("*.tmp.*"))

    refused("does not report T05 at tau 0.014", tau=0.014)  # a threshold the evidence was not read at
    refused("does not report T05 at tau 0.01855", taus=(0.0128,))  # the source's own tau is reported beside
    refused("does not report T05 at tau 0.0128", at_taus=[{**t, "networks": {"405": t["networks"]["405"]}} for t in good["at_taus"]])
    # other checkpoints, by content: another fitted file, another source, no sha256 at all
    other = {"path": str(third), "sha256": sha(third)}
    refused("is not a pre-check of", checkpoints={**good["checkpoints"], "T05": other})
    refused("is not a pre-check of", checkpoints={**good["checkpoints"], "405": other})
    refused("is not a pre-check of", checkpoints=None)
    refused("is not a pre-check of", served="T05")  # the rows are the fitted network's own games
    refused("is a smoke of 40 games", max_games=40)
    refused("reads positives at bar 0.2", bar=0.2)
    refused("and floor 0.5", floor=0.5)
    with pytest.raises(SystemExit):
        lr.restore_alloc(fitted, source, out, 0.0128, tmp_path / "nowhere.json")
    lr.restore_alloc(fitted, source, out, 0.0128, _evidence(e, fitted, source))
    assert out.is_file()


def test_the_alloc_check_reads_the_rounds_own_teacher_and_flags(world, capsys):
    """With no arguments: the frozen teacher, by content, against the tau the round's search flags name."""
    world.seeds["search_flags"] = "-search -searchrate 1 -searchalloc 0.0128 -searchfloor 0.1"
    _toy(world.teacher, {"embed": "e", "alloc_fit": {"tau": 0.0128}})
    world.seeds["teacher"] = {**world.seeds["teacher"], "sha256": sha(world.teacher), "alloc_tau": 0.0128}
    none = SimpleNamespace(ckpt=None, search_flags=None)
    lr._cmd_alloc_check(none)
    assert f"alloc: {world.teacher} serves the allocation the search flags name (tau 0.0128)" in capsys.readouterr().out
    # a record at the first step's tau is not the round's
    _toy(world.teacher, {"embed": "e", "alloc_fit": {"tau": 0.01855}})
    with pytest.raises(SystemExit, match="is not the frozen teacher"):
        lr._cmd_alloc_check(none)
    world.seeds["teacher"]["sha256"] = sha(world.teacher)
    with pytest.raises(SystemExit, match="tau is 0.01855, the search flags name 0.0128"):
        lr._cmd_alloc_check(none)
    lr._cmd_alloc_check(SimpleNamespace(ckpt=None, search_flags="-search -searchalloc 0.01855"))


def test_a_scores_file_is_read_only_as_the_scores_of_its_checkpoints(tmp_path):
    cks = {"405": tmp_path / "a.pt", "T05": tmp_path / "b.pt"}
    for tag, f in cks.items():
        f.write_text(tag)
    runs = [Path("data/runs/s0"), Path("data/runs/s1")]
    h = lr.scores_header(runs, cks, "data/embeddings/abil", "bf16", None)
    assert h["checkpoints"]["T05"] == {"path": str(cks["T05"]), "sha256": sha(cks["T05"])} and h["max_games"] is None
    scores = tmp_path / "scores.jsonl"
    scores.write_text(json.dumps({"header": h}) + "\n" + json.dumps({"seed": 1}) + "\n")
    assert lr.read_scores(scores, h) == [{"seed": 1}]
    # the same files and runs under other spellings of their paths are the same scores
    assert lr.read_scores(scores, lr.scores_header([Path("/abs/data/runs/s0"), Path("x/s1")], cks, "abil", "bf16", None)) == [{"seed": 1}]
    cks["T05"].write_text("another checkpoint")
    for other in (lr.scores_header(runs, cks, "data/embeddings/abil", "bf16", None),  # a checkpoint's content
                  {**h, "runs": ["data/runs/s0"]}, {**h, "precision": "fp32"}, {**h, "max_games": 40},
                  {**h, "abilities": "data/embeddings/other"}):
        with pytest.raises(SystemExit, match="is not the scores of these checkpoints on these runs"):
            lr.read_scores(scores, other)
    scores.write_text(json.dumps({"seed": 1}) + "\n")  # a file with no header
    with pytest.raises(SystemExit, match="is not the scores"):
        lr.read_scores(scores, h)


def test_verify_holds_a_searched_arms_checkpoint_to_the_rounds_threshold(world, tmp_path, monkeypatch, capsys):
    """A round that names its teacher's threshold: after the play, the served checkpoint's record carries the tau
    the arm's flags name. The pilot names none, and its verify reads no checkpoint."""
    import torch

    runs = ",".join(str(r) for r in _searched(tmp_path / "v", "good"))
    log, man = tmp_path / "s.log", tmp_path / "manifest.json"
    log.write_text(GOOD_LOG)
    man.write_text(json.dumps(WANT))
    monkeypatch.chdir(tmp_path)
    args = SimpleNamespace(runs=runs, plain=False, manifest=man, ckpt=None, server_log=log, out=str(tmp_path / "verify.json"))
    tau = lr.flag_tau(WANT["search_flags"])
    world.seeds["search_flags"] = " ".join(WANT["search_flags"])
    world.seeds["teacher"] = {**world.seeds["teacher"], "alloc_tau": tau}
    torch.save({"model": {}, "config": {"alloc_fit": {"tau": tau}}}, tmp_path / "ck.pt")
    lr._cmd_verify(args)
    assert json.loads((tmp_path / "verify.json").read_text())["alloc_record_is_the_flags"] is True
    for cfg, why in (({"alloc_fit": {"tau": 0.0128}}, "tau is 0.0128, the search flags name 0.01855"), ({}, "no alloc_fit record")):
        torch.save({"model": {}, "config": cfg}, tmp_path / "ck.pt")
        with pytest.raises(SystemExit):
            lr._cmd_verify(args)
        rec = json.loads((tmp_path / "verify.json").read_text())
        assert rec["ok"] is False and rec["alloc_record_is_the_flags"] is False and why in rec["problems"][-1]
        assert "the checkpoint ck.pt" in capsys.readouterr().err
    # the pilot's verify is as it was: the same arm reads with no checkpoint on file
    (tmp_path / "ck.pt").unlink()
    monkeypatch.delenv(lr.ARM_ENV)
    lr._cmd_verify(args)
    assert "alloc_record_is_the_flags" not in json.loads((tmp_path / "verify.json").read_text())


def test_a_state_dicts_digest_tells_names_dtypes_shapes_and_bytes_apart():
    import torch

    base = {"a.w": torch.tensor([1.0, 2.0]), "b": torch.tensor(3)}
    same = {"b": torch.tensor(3), "a.w": torch.tensor([1.0, 2.0])}  # the order of the entries is not the weights
    assert lr.state_dict_digest(base) == lr.state_dict_digest(same) and lr.state_differences(base, same) == []
    for other, why in (({**base, "a.w": torch.tensor([1.0, 2.5])}, "differs in its bytes"),
                       ({**base, "a.w": torch.tensor([1.0, 2.0], dtype=torch.float64)}, "torch.float64"),
                       ({**base, "a.w": torch.tensor([[1.0, 2.0]])}, "(1, 2)"),
                       ({"a.v": base["a.w"], "b": base["b"]}, "in one of them only"),
                       ({**base, "c": torch.zeros(0)}, "c is in one of them only")):
        assert lr.state_dict_digest(other) != lr.state_dict_digest(base)
        assert any(why in d for d in lr.state_differences(base, other)), why
    with pytest.raises(SystemExit, match="is not a tensor"):
        lr.state_dict_digest({"a": 1})


def test_the_first_steps_weights_are_read_from_the_files(world, monkeypatch):
    """Without the world's stand-in digests: two torch files with one state dict are one network, and a file
    with another tensor is not."""
    monkeypatch.setattr(lr, "state_digest", STATE_DIGEST)
    monkeypatch.setattr(lr, "serving_config", SERVING_CONFIG)
    _toy(world.first, {"embed": "e"})
    _toy(world.teacher, {"embed": "e", "alloc_fit": {"tau": 0.1}})
    world.seeds["teacher"]["sha256"], world.seeds["first_step"]["sha256"] = sha(world.teacher), sha(world.first)
    got = lr.first_step_weights(lr.the_round())
    assert got["same_file"] is False and got["state_dict_sha256"] == lr.state_digest(world.first)
    assert got["config_equal_but_alloc_fit"] is True and lr.serving_config(world.teacher) == {"embed": "e"}
    # the same weights under another config are served another way: a key a server reads changed, added or gone
    for cfg in ({"embed": "other"}, {"embed": "e", "pay_fit": {"x": 1}}, {}):
        _toy(world.teacher, {**cfg, "alloc_fit": {"tau": 0.1}})
        world.seeds["teacher"]["sha256"] = sha(world.teacher)
        with pytest.raises(SystemExit, match="configs of .* differ beside the allocation fit"):
            lr.first_step_weights(lr.the_round())
    _toy(world.teacher, {"embed": "e", "alloc_fit": {"tau": 0.1}}, trunk=1.5)
    world.seeds["teacher"]["sha256"] = sha(world.teacher)
    with pytest.raises(SystemExit, match="does not hold the weights of the first step's checkpoint"):
        lr.first_step_weights(lr.the_round())
    # one file for both is one network with nothing to compare
    world.seeds["teacher"] = {**world.seeds["teacher"], "path": str(world.first), "sha256": sha(world.first)}
    assert lr.first_step_weights(lr.the_round())["same_file"] is True


def test_a_teacher_served_another_way_is_not_pooled_with_the_first_steps_arms(world):
    world.played()
    assert world.lines()["paired"]["first_step_pooled"]["binding"]["config_equal_but_alloc_fit"] is True
    world.configs[sha(world.teacher)] = {"embed": "abil", "arch": 2}
    out = world.lines()
    assert out["verdict"] == "adds" and out["not_read"] == ["first_step_pooled"]
    assert "differ beside the allocation fit (arch)" in out["paired"]["first_step_pooled"]["not_read"]
    with pytest.raises(SystemExit, match="differ beside the allocation fit"):
        lr._cmd_first_step_check(SimpleNamespace())


def test_the_precheck_reads_each_networks_recall_and_share_at_the_threshold():
    """Ten head rows and two floor rows of one network (A), scored under it and under a second (B) whose scores
    are lower: a floor row weighs ten, a positive is a margin at the bar or over."""
    def row(seed, by, margin, a, b, served=None):
        return {"run": "r", "seed": seed, "seat": 0, "sw": 0, "by": by, "p_served": a if served is None else served,
                "margin": margin, "p": {"A": a, "B": b}}

    recs = ([row(i, "head", 0.2, 0.5, 0.3) for i in range(6)]            # positives both take
            + [row(6, "head", 0.2, 0.2, 0.05), row(7, "head", 0.15, 0.2, 0.01)]  # positives B drops
            + [row(8, "head", 0.0, 0.3, 0.2), row(9, "head", None, 0.12, 0.02)]  # negatives; B drops one
            + [row(10, "floor", 0.3, 0.02, 0.01), row(11, "floor", 0.0, 0.05, 0.11, served=0.0501)])
    out = lr.precheck_stats(recs, tau=0.1, served="A", taus=[0.1, 0.015])
    assert (out["rows"], out["positives"], out["games"], out["rows_by"]) == (12, 9, 12, {"head": 10, "floor": 2})
    # A: 8 of the positive weight 8 + 10; its offline scores are the served ones, so this is the recall read's
    assert out["recorded"]["recall"]["value"] == out["networks"]["A"]["recall"]["value"] == pytest.approx(8 / 18)
    assert out["networks"]["B"]["recall"]["value"] == pytest.approx(6 / 18)
    assert lr.weighted_recall((("r", {"alloc": {"by": r["by"]}, "margin": r["margin"], "seed": r["seed"]}) for r in recs),
                              0.1, 0.1)["weighted_recall"] == pytest.approx(8 / 18)
    # the windows each would search: head rows weigh 1, floor rows 10
    assert out["networks"]["A"]["windows_share"]["value"] == pytest.approx(10 / 30)
    assert out["networks"]["B"]["windows_share"]["value"] == pytest.approx((7 + 10) / 30)
    assert out["networks"]["A"]["searched_rows_at_or_over_tau"] == pytest.approx(10 / 12)
    # the highest threshold with nine tenths of the positive weight: the floor positive's score
    assert out["networks"]["A"]["tau_at_pin"] == 0.02 and out["networks"]["B"]["tau_at_pin"] == 0.01
    assert out["networks"]["A"]["windows_share_at_pin"]["value"] == pytest.approx(1.0)
    ag = out["agreement"]["A:B"]
    assert ag["rows_only"] == {"A": 3, "B": 1} and ag["searched_rows"] == pytest.approx(8 / 12)
    assert ag["windows"]["value"] == pytest.approx((7 + 10) / 30) and ag["positives"]["value"] == pytest.approx(16 / 18)
    m = out["served_match"]
    assert m["rows"] == 12 and m["decision_is_the_recorded"] == 1.0 and m["max_abs"] == pytest.approx(0.0001)
    assert m["head_rows_under_tau"] == m["floor_rows_at_or_over_tau"] == 0
    assert all(v["se_by_game"] is not None for v in (out["networks"]["B"]["recall"], ag["windows"]))
    # the requested thresholds, the played one first and once: at 0.015 A takes every window, B all but one head row and the floor positive
    assert [e["tau"] for e in out["at_taus"]] == [0.1, 0.015]
    assert out["at_taus"][0]["networks"] == {t: {k: n[k] for k in ("recall", "windows_share")} for t, n in out["networks"].items()}
    low = out["at_taus"][1]["networks"]
    assert low["A"]["recall"]["value"] == 1.0 and low["A"]["windows_share"]["value"] == 1.0
    assert low["B"]["recall"]["value"] == pytest.approx(7 / 18) and low["B"]["windows_share"]["value"] == pytest.approx(19 / 30)
    json.dumps(out, allow_nan=False)


# ---- the chain, whole, with every game, fit and read stubbed ----

# the new commands; anything else is the pilot drivers' stub (tests/test_lookahead_reads.py FAKE_PY)
R2_FAKE = r'''
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
env = os.environ
script = Path(args[0]).name if args and args[0] != "-c" else ""
cmd = args[1] if len(args) > 1 else ""
def arg(k):
    return args[args.index(k) + 1]
def note():
    with open(env["FAKE_LOG"], "a") as fh:
        fh.write(" ".join(args) + "\n")
def out(text="{}"):
    if "--out" in args:
        Path(arg("--out")).write_text(text)
first = env.get("FAKE_DOSE_LINES", "").splitlines()[0] if env.get("FAKE_DOSE_LINES") else ""
if script == "lookahead_fit_grid.py":
    note()
    fit = Path(arg("--out")); fit.mkdir(parents=True, exist_ok=True)
    state = env.get("FAKE_GRID_STATE", "finished")
    if env.get("FAKE_GRID_SLEEPS"):  # a fit that runs until it is signalled
        Path(env["FAKE_GRID_SLEEPS"]).write_text(str(os.getpid()))
        time.sleep(120)
    if env.get("FAKE_GRID_WAITS"):  # a pause of the round arrives while the fit runs
        (fit.parent / "STOP").write_text("paused\n")
        for _ in range(200):
            if (fit / "STOP").exists():
                state = "paused"
                break
            time.sleep(0.05)
    (fit / "manifest.json").write_text(json.dumps({"state": state}))
    sys.exit(int(env.get("FAKE_GRID_RC", "0")))
elif script == "lookahead_reads.py" and cmd == "round-env":
    sys.stdout.write(Path(env["FAKE_ROUND_ENV"]).read_text())
elif script == "lookahead_reads.py" and cmd == "fence":
    # the real fence, on the box's paths and the registered rounds' directories and prefixes
    import subprocess
    note()
    if env.get("FAKE_FENCE_FAIL"):
        sys.exit(1)
    sys.exit(subprocess.run([sys.executable, env["FAKE_REAL_READS"], *args[1:]]).returncode)
elif script == "lookahead_reads.py" and cmd in ("first-step-check", "alloc-check"):
    note()
    sys.exit(1 if env.get("FAKE_" + cmd.split("-")[0].upper() + "_FAIL") else 0)
elif script == "lookahead_reads.py" and cmd == "lift-state":
    note()
    if env.get("FAKE_LIFT_FAIL"):
        sys.exit(1)
    state = env.get("FAKE_LIFT", "confirmed")
    if env.get("FAKE_LIFT_STOPS"):  # a pause of the round arrives while line 1 is read
        (Path(arg("--gen")).parent / "STOP").write_text("paused\n")
    print(f"state {state}")
    print(f"say line 1: lookahead's lift on T05 reads +0.50pp: {state}" + ("; nothing is fitted" if state == "unconfirmed" else ""))
    print("searched " + ("data/runs/sA,data/runs/sB" if state == "confirmed" else ""))
    print("beside the first step's (v2-lookahead-pilot) lift +1.72pp ± 0.53 by game (t +3.22) on 4998 pairs")
    print("recall the allocation's weighted recall on T05's searched games reads 0.871 ± 0.011 at tau 0.0128; the first step's read 0.908 ± 0.010 at tau 0.01855")
    out()
elif script == "lookahead_reads.py" and cmd == "fit-report":
    note()
    print(first)
    print("say line 2: " + ("the checkpoint rule picked step zero for R2 (step zero): no checkpoint inside the limits "
                             "learned the ranking, and the round stops" if first.startswith("dropped") else "the fit serves R2 at step 2000"))
    out()
elif script == "lookahead_reads.py" and cmd in ("recall", "manifest"):
    note()
    out()
elif script == "lookahead_reads.py" and cmd == "done-mark":
    note()
    Path(arg("--key") + ".done").write_text(arg("--runs") + "\n")
    Path(arg("--key") + ".done.json").write_text("{}")
elif script == "lookahead_reads.py" and cmd == "round2-lines":
    note()
    rc = int(env.get("FAKE_LINES_RC", "0"))
    if env.get("FAKE_LINES_STOPS"):  # a pause of the round arrives while the lines are read
        (Path(arg("--reads")).parent / "STOP").write_text("paused\n")
    if rc in (0, 4) and not env.get("FAKE_LINES_NONE"):
        say = "adds: line 4: the second step adds (t = 2 or more); R2 minus T05 reads +1.00pp"
        if rc == 4:  # an unbuffered stderr line reaches the redirected output before a block-buffered stdout
            print("beside the lines, not read: first_step_pooled", file=sys.stderr, flush=True)
        out(json.dumps({"verdict": "adds", "sentence": say}))
        print("lines: " + say)
    sys.exit(rc)
elif script == "lookahead_reads.py" and cmd == "doses" and "--fit" in args and (
        (Path(arg("--fit")) / "manifest.json").exists() and json.loads((Path(arg("--fit")) / "manifest.json").read_text())["state"] != "finished"):
    note()
    print("doses: the grid is not finished", file=sys.stderr)
    sys.exit(1)
else:
    exec(compile(Path(env["FAKE_BASE"]).read_text(), "fake.py", "exec"))
'''
DRIVERS = ("v2_lookahead_lib.sh", "v2_lookahead_gen.sh", "v2_lookahead_shakedown.sh", "v2_lookahead_reads.sh",
           "v2_lookahead_round2_reads.sh", "v2_lookahead_round2.sh")


def _box(tmp_path: Path) -> dict:
    """A repository under tmp_path with the drivers, a jar at the fork checkout's commit, the three checkpoints
    and the round's values as `round-env` prints them; the environment a driver runs in."""
    (tmp_path / "fake.py").write_text(R2_FAKE)
    (tmp_path / "base.py").write_text(FAKE_PY)
    (tmp_path / "data/runs").mkdir(parents=True, exist_ok=True)
    (tmp_path / "f.jar").write_text("jar")
    forge = tmp_path / "forge"
    for repo in (tmp_path, forge):
        repo.mkdir(exist_ok=True)
        if not (repo / ".git").exists():
            git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    head = subprocess.run(["git", "-C", str(forge), "rev-parse", "HEAD"], capture_output=True, text=True).stdout
    (tmp_path / "f.commit").write_text(head)
    for f in ("T05.pt", "ref.pt", "R2.pt"):
        (tmp_path / f).write_text(f)
    digest = lambda name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()  # noqa: E731
    st = {"pairs": "schedule", "games_per_pair": 1, "games_per_seat": 2}
    rnd = lr.round_of(ARM, {
        "dir": "data/runs/lookahead-round2",
        "names": {"generation": "l2gen", "shakedown": "l2sh", "strength": "l2rd", "smoke": "l2smoke"},
        "jar": {"path": "f.jar", "sha256": digest("f.jar"), "fork_commit": head.strip()},
        "teacher": {"tag": "T05", "path": "T05.pt", "sha256": digest("T05.pt")},
        "reference": {"tag": "405", "path": "ref.pt", "sha256": digest("ref.pt")},
        "first_step": {"arm": lr.PILOT_ARM, "read": "la-T05-plain", "dose": "T05", "sha256": digest("T05.pt")},
        "abilities": {"path": "abil", "sha256": {}}, "schedule": {"pairs": "pairs.txt", "sha256": "x"},
        "generation": {"seed_base": 20270502, "pairs": "gen-pairs.txt", "sha256": "x", "games_per_pair": 1,
                       "games_per_seat": 2, "workers": 1, "servers": 0},
        "fit": {"doses": {"R2": 0.05}, "lrs": [1e-5], "steps": 4000, "save_every": 500, "warmup": 150, "batch": 256},
        "shakedown": {"seed_base": 20270519, **st}, "strength": {"seed_bases": [20270517, 20270518], **st},
        "search_flags": "-search -searchalloc 0.1", "census_rawcap": 1})
    (tmp_path / "round.env").write_text("".join(f"{k}={shlex.quote(v)}\n" for k, v in lr.round_env(rnd).items()))
    (tmp_path / "scripts").mkdir(exist_ok=True)
    for f in DRIVERS:
        (tmp_path / "scripts" / f).write_text((REPO / "scripts" / f).read_text())
    env = {k: v for k, v in os.environ.items() if k not in (lr.ARM_ENV, "STAGES", "OUT_DIR", "TRANCHE", "CHAIN_DIR")}
    return {**env, "PY": f"{sys.executable} {tmp_path / 'fake.py'}", "FAKE_BASE": str(tmp_path / "base.py"),
            "FAKE_LOG": str(tmp_path / "calls"), "FAKE_ROUND_ENV": str(tmp_path / "round.env"), "REPO": str(tmp_path),
            "FAKE_REAL_READS": str(REPO / "scripts/lookahead_reads.py"),
            "FORGE_DIR": str(forge), "POLL": "0.1",
            "FAKE_DOSE_LINES": f"read R2 {tmp_path / 'R2.pt'}", "FAKE_OUTCOMES": f"go R2 {tmp_path / 'R2.pt'}"}


def _run(tmp_path: Path, script: str = "v2_lookahead_round2.sh", **extra) -> tuple[int, str, str]:
    """A driver of the round in the box: (exit code, the round's log and the driver's output, the calls so far)."""
    env = {**_box(tmp_path), **extra}
    r = subprocess.run(["bash", str(tmp_path / "scripts" / script)], env=env, capture_output=True, text=True)
    d = tmp_path / "data/runs/lookahead-round2"
    log = "".join(p.read_text() for p in sorted(d.rglob("queue.log"))) if d.exists() else ""
    calls = (tmp_path / "calls").read_text() if (tmp_path / "calls").exists() else ""
    return r.returncode, log + r.stdout + r.stderr, calls


def _played(calls: str) -> list[str]:
    return [line.split("--name ")[1].split()[0] for line in calls.splitlines() if line.startswith("scripts/final_read.py")]


def test_the_chain_runs_the_round_and_a_relaunch_changes_nothing(tmp_path):
    rc, log, calls = _run(tmp_path)
    assert rc == 0, log
    d = tmp_path / "data/runs/lookahead-round2"
    # every read is the round's: its names, its seed bases, its arm file, the reference's role
    assert _played(calls) == ["l2gens", "l2genp", "l2shT05", "l2shR2", "l2rd405-17", "l2rd405-18", "l2rdT05-17",
                              "l2rdT05-18", "l2rdR2-17", "l2rdR2-18"]
    manifests = [line for line in calls.splitlines() if " manifest " in line]
    assert len(manifests) == 9 and all("--frozen docs/data/arms/v2-lookahead-round2.yaml" in m for m in manifests)
    assert sum("--role reference" in m for m in manifests) == 2 and sum("--tranche gen --role teacher" in m for m in manifests) == 1
    assert sum("--tranche strength --role teacher" in m for m in manifests) == 2
    assert any("--seed-base 20270502" in m and "--pairs gen-pairs.txt" in m for m in manifests)
    assert not any(n in calls for n in ("lagen", "lat2", "lash", "lard", "la-h2h", "lookahead-pilot"))
    grid = [line for line in calls.splitlines() if line.startswith("scripts/lookahead_fit_grid.py")]
    assert len(grid) == 1
    assert "--teacher T05.pt" in grid[0] and "--doses 0.05 --lrs 1e-05 --steps 4000 --save-every 500 --warmup 150 --batch 256" in grid[0]
    assert "--runs data/runs/sA,data/runs/sB" in grid[0] and grid[0].endswith(f"--out {d / 'fit'}")
    assert "alloc-check --ckpt T05.pt --search-flags=-search -searchalloc 0.1" in calls
    assert calls.index("first-step-check") < calls.index("final_read.py")
    for stage in ("gen/DONE", "shakedown/DONE", "reads/lines.json", "fit-report.json", "lift-state.json", "doses.json"):
        assert (d / stage).exists(), stage
    assert "line 4: the second step adds" in (d / "OUTCOME").read_text() and "round 2 done" in log
    assert "line 3: R2 goes on to the strength read" in log
    # the first step's lift is logged beside line 1 with its error, the fit running or not
    assert "beside line 1: the first step's (v2-lookahead-pilot) lift +1.72pp ± 0.53 by game (t +3.22) on 4998 pairs" in log
    # every driver was fenced before it made its directory, and nothing of the pilot's was touched
    assert calls.count("lookahead_reads.py fence --dest") == 3 and not (tmp_path / "data/runs/lookahead-pilot").exists()
    # the same command again: every stage's evidence stands, so nothing plays, fits or is decided anew
    before = calls
    rc, log, calls = _run(tmp_path)
    assert rc == 0, log
    new = calls[len(before):]
    assert "final_read.py" not in new and "lookahead_fit_grid.py" not in new and " done-mark " not in new
    assert log.count("done already") >= 3 and "line 4" in (d / "OUTCOME").read_text()


def test_the_chain_stops_at_line_1(tmp_path):
    rc, log, calls = _run(tmp_path, FAKE_LIFT="unconfirmed")
    d = tmp_path / "data/runs/lookahead-round2"
    assert rc == 0, log  # a stop at a line is a result: the round is done
    assert "line 1: lookahead's lift on T05 reads +0.50pp: unconfirmed; nothing is fitted, and the round stops there" in log
    assert "round 2 done: it ended at line 1" in log
    assert "beside line 1: the first step's (v2-lookahead-pilot) lift +1.72pp ± 0.53 by game (t +3.22) on 4998 pairs" in log
    assert ("recall (no line): the allocation's weighted recall on T05's searched games reads 0.871 ± 0.011 at tau 0.0128; "
            "the first step's read 0.908 ± 0.010 at tau 0.01855") in log
    assert (d / "OUTCOME").read_text().split(" ", 1)[1].startswith("line 1: ")
    assert _played(calls) == ["l2gens", "l2genp"] and "lookahead_fit_grid.py" not in calls and "l2sh" not in calls
    # a relaunch reads the line again and stops as it did, playing nothing
    rc, log, calls2 = _run(tmp_path, FAKE_LIFT="unconfirmed")
    assert rc == 0 and _played(calls2) == ["l2gens", "l2genp"] and "lookahead_fit_grid.py" not in calls2
    assert (d / "OUTCOME").read_text().split(" ", 1)[1].startswith("line 1: ")


def test_the_chain_stops_at_line_2(tmp_path):
    rc, log, calls = _run(tmp_path, FAKE_DOSE_LINES="dropped R2 step zero, the teacher, has the best G")
    d = tmp_path / "data/runs/lookahead-round2"
    assert rc == 0, log
    assert "line 2: the checkpoint rule picked step zero for R2" in log and "the round stops" in log
    assert "round 2 done: it ended at line 2" in log
    assert (d / "OUTCOME").read_text().split(" ", 1)[1].startswith("line 2: ")
    assert calls.count("lookahead_fit_grid.py") == 1 and _played(calls) == ["l2gens", "l2genp"]
    rc, _, calls2 = _run(tmp_path, FAKE_DOSE_LINES="dropped R2 step zero, the teacher, has the best G")
    assert rc == 0 and calls2.count("lookahead_fit_grid.py") == 1  # the finished grid is not run again


def test_the_chain_stops_at_line_3(tmp_path):
    rc, log, calls = _run(tmp_path, FAKE_OUTCOMES="stopped R2 capped, crash")
    d = tmp_path / "data/runs/lookahead-round2"
    assert rc == 0, log
    assert "line 3: R2 stopped at its shakedown (capped, crash); a stop is a stop, and the round ends with it" in log
    assert "round 2 done: it ended at line 3" in log
    assert (d / "OUTCOME").read_text().split(" ", 1)[1].startswith("line 3: ")
    assert _played(calls) == ["l2gens", "l2genp", "l2shT05", "l2shR2"] and "round2-lines" not in calls
    # the strength read alone, on a dose that did not go on, plays nothing and writes no lines
    rc, log, calls2 = _run(tmp_path, "v2_lookahead_round2_reads.sh", FAKE_OUTCOMES="stopped R2 capped, crash")
    assert rc == 0 and "line 3: R2 stopped at its shakedown" in log and not [n for n in _played(calls2) if n.startswith("l2rd")]
    assert not (d / "reads/lines.json").exists()


def test_the_chain_reports_lines_that_read_beside_a_read_that_did_not(tmp_path):
    rc, log, _ = _run(tmp_path, FAKE_LINES_RC="4")
    d = tmp_path / "data/runs/lookahead-round2"
    assert rc == 4, log
    assert "a read beside them did not read" in log and (d / "reads/lines.json").exists()
    # the error stream's line reached the read's output first; OUTCOME is the verdict's sentence all the same
    assert (d / "reads/lines.txt").read_text().splitlines()[0] == "beside the lines, not read: first_step_pooled"
    outcome = (d / "OUTCOME").read_text().split(" ", 1)[1]
    assert outcome == "adds: line 4: the second step adds (t = 2 or more); R2 minus T05 reads +1.00pp\n"


@pytest.mark.parametrize("extra,rc,say", [
    ({"FAKE_LINES_RC": "4", "FAKE_LINES_NONE": "1"}, 4, "the lines did not read from their evidence"),
    ({"FAKE_LINES_RC": "1"}, 1, "the lines did not read from their evidence"),
    ({"FAKE_GRID_RC": "1"}, 1, "fit FAILED"),
    ({"FAKE_GRID_STATE": "paused"}, 3, "fit stopped at a STOP before it finished"),
    ({"FAKE_FIRST_FAIL": "1"}, 1, "the first step's arms do not read for the pooled read"),
    ({"FAKE_ALLOC_FAIL": "1"}, 1, "cannot serve the allocation the search flags name"),
    ({"FAKE_DOSES_FAIL": "1"}, 4, "does not read as the round's production fit's"),
    ({"FAKE_SHAKE_FAIL": "1"}, 4, "line 3 did not read from the shakedown's completion"),
    ({"FAKE_LIFT_FAIL": "1"}, 4, "line 1 did not read from the generation's completion"),
    # a driver's usage error is passed on as one, and it refused before it played
    ({"FAKE_FENCE_FAIL": "1"}, 2, "generation refused its launch (a usage error, exit 2"),
    # a STOP that arrives while a line is read: the round is paused, and no OUTCOME says it ended
    ({"FAKE_LIFT_STOPS": "1", "FAKE_LIFT": "unconfirmed"}, 3, "stopped before line 1's outcome"),
    ({"FAKE_LINES_STOPS": "1"}, 3, "stopped before the round's outcome"),
])
def test_a_stage_that_fails_stops_the_chain_with_no_outcome(tmp_path, extra, rc, say):
    got, log, calls = _run(tmp_path, **extra)
    assert got == rc and say in log, log
    assert not (tmp_path / "data/runs/lookahead-round2/OUTCOME").exists()
    if "FAKE_FIRST_FAIL" in extra or "FAKE_ALLOC_FAIL" in extra or "FAKE_FENCE_FAIL" in extra:
        assert "final_read.py" not in calls  # before any game
    if "FAKE_LINES_STOPS" in extra:
        # the pause lifted, the same command ends the round on the evidence that stands
        (tmp_path / "data/runs/lookahead-round2/STOP").unlink()
        got, log, calls2 = _run(tmp_path)
        assert got == 0 and "line 4" in (tmp_path / "data/runs/lookahead-round2/OUTCOME").read_text(), log
        assert _played(calls2) == _played(calls)


def test_a_pause_of_the_round_reaches_the_fit_and_a_relaunch_resumes(tmp_path):
    d = tmp_path / "data/runs/lookahead-round2"
    rc, log, calls = _run(tmp_path, FAKE_GRID_WAITS="1")
    assert rc == 3, log
    assert "the round's STOP is passed on" in log and "fit stopped at a STOP before it finished" in log
    assert (d / "fit/STOP").exists() and not (d / "OUTCOME").exists() and "l2sh" not in calls
    # the pause stands: nothing runs
    rc, log, calls2 = _run(tmp_path)
    assert rc == 3 and "a STOP stands" in log and calls2.count("lookahead_fit_grid.py") == 1
    # `anvil.runs relaunch` removes the round's STOP; the one sent to the fit is stale and goes with it
    (d / "STOP").unlink()
    rc, log, calls3 = _run(tmp_path)
    assert rc == 0, log
    assert not (d / "fit/STOP").exists() and calls3.count("lookahead_fit_grid.py") == 2
    assert _played(calls3)[:2] == ["l2gens", "l2genp"] and _played(calls3).count("l2gens") == 1


def test_a_signal_to_the_chain_alone_reaches_the_fit_at_once(tmp_path):
    """The chain looks for a STOP every POLL seconds while the fit runs; a TERM to the chain's own process is
    passed on without waiting for the look to end."""
    import signal
    import time

    pidfile = tmp_path / "grid.pid"
    env = {**_box(tmp_path), "POLL": "60", "FAKE_GRID_SLEEPS": str(pidfile)}
    chain = subprocess.Popen(["bash", str(tmp_path / "scripts/v2_lookahead_round2.sh")], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        for _ in range(600):
            if pidfile.exists() and pidfile.read_text():
                break
            assert chain.poll() is None, chain.stdout.read()
            time.sleep(0.05)
        grid = int(pidfile.read_text())
        time.sleep(0.5)  # the chain is in its wait between looks
        t0 = time.time()
        chain.send_signal(signal.SIGTERM)
        out, _ = chain.communicate(timeout=20)
        assert time.time() - t0 < 15 and chain.returncode == 1, out
        assert "this chain was sent a signal and passed it on to the fit" in out and "the chain stops (exit 1)" in out
        with pytest.raises(ProcessLookupError):
            os.kill(grid, 0)
        assert not (tmp_path / "data/runs/lookahead-round2/OUTCOME").exists()
    finally:
        if chain.poll() is None:
            chain.kill()
        if pidfile.exists() and pidfile.read_text():
            try:
                os.kill(int(pidfile.read_text()), signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_the_chain_gives_its_drivers_no_counts_of_its_own(tmp_path):
    """WORKERS, SERVERS and PORT in the chain's environment reach no driver: the generation's are the arm file's
    (another count would be refused at its manifest), the other stages' the drivers' own."""
    rc, log, calls = _run(tmp_path, WORKERS="7", SERVERS="2", PORT="59999")
    assert rc == 0, log
    reads = [line for line in calls.splitlines() if line.startswith("scripts/final_read.py")]
    assert len(reads) == 10 and not any("--workers 7" in r or "59999" in r or "--servers 2" in r for r in reads)
    assert all("--workers 1 --port 50330 --servers 0" in r for r in reads[:2])  # the generation: the arm file's
    assert all("--workers 24 " in r and "--servers 0" in r for r in reads[2:])
    assert not any("--workers 7" in line or "--servers 2" in line for line in calls.splitlines() if " manifest " in line)
    text = (REPO / "scripts/v2_lookahead_round2.sh").read_text()
    assert "-u WORKERS -u SERVERS -u PORT" in text and "env: QUIET=1" in text and "env: WORKERS" not in text


def test_a_driver_refuses_another_rounds_directory_and_names(tmp_path):
    """Each direction, before the directory is made or a line is logged: the round's drivers given the pilot's
    directory or names, and the pilot's given the round's."""
    pilot, round2 = tmp_path / "data/runs/lookahead-pilot", tmp_path / "data/runs/lookahead-round2"
    for d in (pilot / "reads", pilot / "shakedown", round2 / "reads"):
        d.mkdir(parents=True)
        (d / "doses.json").write_text("theirs")
        (d / "lines.json").write_text("theirs")

    def untouched(d: Path) -> bool:
        return sorted(p.name for p in d.iterdir()) == ["doses.json", "lines.json"] and (d / "doses.json").read_text() == "theirs"

    # the round's strength read, shakedown and generation, pointed at the pilot's directory
    for script, sub, extra in (("v2_lookahead_round2_reads.sh", "reads", {}),
                               ("v2_lookahead_shakedown.sh", "shakedown", {"LOOKAHEAD_ARM": ARM}),
                               ("v2_lookahead_gen.sh", "reads", {"LOOKAHEAD_ARM": ARM})):
        rc, log, calls = _run(tmp_path, script, OUT_DIR=str(pilot / sub), **extra)
        assert rc == 2 and "is in the directory of v2-lookahead-pilot" in log and untouched(pilot / sub), (script, log)
        assert "final_read.py" not in calls and " doses " not in calls
        (tmp_path / "calls").unlink()
    # a run name of the pilot's under the round, and the chain's directory given as the pilot's
    rc, log, calls = _run(tmp_path, "v2_lookahead_gen.sh", LOOKAHEAD_ARM=ARM, NAME="lagen")
    assert rc == 2 and "under v2-lookahead-pilot's prefix lagen" in log and "final_read.py" not in calls
    rc, log, calls = _run(tmp_path, "v2_lookahead_round2_reads.sh", CHAIN_DIR=str(pilot))
    assert rc == 2 and "is in the directory of v2-lookahead-pilot" in log and "final_read.py" not in calls
    assert not (round2 / "gen").exists() and untouched(round2 / "reads")
    # the pilot's drivers (no arm selected), pointed at the round's directory or names
    (tmp_path / "calls").unlink()
    for script, extra in (("v2_lookahead_reads.sh", {"OUT_DIR": str(round2 / "reads")}),
                          ("v2_lookahead_shakedown.sh", {"OUT_DIR": str(round2 / "reads")}),
                          ("v2_lookahead_gen.sh", {"OUT_DIR": str(round2 / "reads")}),
                          ("v2_lookahead_gen.sh", {"NAME": "l2gen", "OUT_DIR": str(tmp_path / "elsewhere")})):
        rc, log, calls = _run(tmp_path, script, **extra)
        assert rc == 2 and ARM in log and untouched(round2 / "reads"), (script, log)
        assert "final_read.py" not in calls and not (tmp_path / "elsewhere").exists()
    # a directory of no round is free, and a smoke of the round's generation plays under the round's own name
    rc, log, calls = _run(tmp_path, "v2_lookahead_gen.sh", LOOKAHEAD_ARM=ARM, TRANCHE="smoke", PAIRS="gen-pairs.txt",
                          SEED="7", OUT_DIR=str(tmp_path / "scratch-smoke"))
    assert rc == 0, log
    assert _played(calls) == ["l2smokes", "l2smokep"] and "lasmoke" not in calls
    assert (tmp_path / "scratch-smoke/DONE").exists()


def test_the_strength_read_alone_reads_a_dropped_dose_before_any_shakedown(tmp_path):
    """Line 2 ends the round before a shakedown is played, so the strength driver run alone on a dropped dose
    asks for none: it says line 2 from the fit's selection and is done."""
    rc, log, calls = _run(tmp_path, "v2_lookahead_round2_reads.sh", FAKE_SHAKE_FAIL="1",
                          FAKE_DOSE_LINES="dropped R2 step zero, the teacher, has the best G")
    assert rc == 0, log
    assert "line 2: R2 was dropped at the fit's selection (step zero, the teacher, has the best G)" in log
    assert "shakedown-check" not in calls and "final_read.py" not in calls
    assert not (tmp_path / "data/runs/lookahead-round2/reads/lines.json").exists()


def test_the_allocation_check_is_the_generation_drivers(tmp_path):
    """Where the check runs, as the quickstart says it: in the generation's driver before its searched arm, not
    in the chain's own pre-check."""
    chain = (REPO / "scripts/v2_lookahead_round2.sh").read_text()
    gen = (REPO / "scripts/v2_lookahead_gen.sh").read_text()
    assert "lookahead_reads.py alloc-check" not in chain and "lookahead_reads.py alloc-check" in gen
    quick = " ".join((REPO / "docs/design/quickstart-custom-pool.md").read_text().split())
    assert "The generation's driver, which the chain runs first, checks before its searched arm plays" in quick
    assert "The chain makes both checks again" not in quick


def test_a_driver_under_the_chain_stops_at_the_chains_stop(tmp_path):
    chain = tmp_path / "chain"
    chain.mkdir()
    (chain / "STOP").write_text("")
    rc, log, calls = _run(tmp_path, "v2_lookahead_round2_reads.sh", CHAIN_DIR=str(chain))
    assert rc == 3 and f"a STOP stands in {chain}" in log and "final_read.py" not in calls
    rc, log, calls = _run(tmp_path, "v2_lookahead_gen.sh", CHAIN_DIR=str(chain), LOOKAHEAD_ARM=ARM)
    assert rc == 3 and "final_read.py" not in calls


def test_the_drivers_take_the_round_from_the_arm_and_refuse_the_others(tmp_path):
    # the generation under the round has no second tranche
    rc, log, _ = _run(tmp_path, "v2_lookahead_gen.sh", LOOKAHEAD_ARM=ARM, TRANCHE="t2")
    assert rc == 2 and "has no second tranche" in log
    # the pilot's strength reads, head to head, precon read and doubling are not another round's
    rc, log, calls = _run(tmp_path, "v2_lookahead_reads.sh", LOOKAHEAD_ARM=ARM)
    assert rc == 2 and "is the pilot's" in log and calls == ""
    # the round's shakedown plays the round's teacher under its tag, in the round's directory
    rc, log, calls = _run(tmp_path, "v2_lookahead_shakedown.sh", LOOKAHEAD_ARM=ARM)
    assert rc == 0, log
    assert _played(calls) == ["l2shT05", "l2shR2"] and "--seed-base 20270519" in calls and "lash" not in calls
    assert (tmp_path / "data/runs/lookahead-round2/shakedown/DONE").exists()
    # a dose that carries the teacher's tag would overwrite the teacher's arm
    rc, log, _ = _run(tmp_path, "v2_lookahead_shakedown.sh", LOOKAHEAD_ARM=ARM, FAKE_DOSE_LINES=f"read T05 {tmp_path / 'R2.pt'}")
    assert rc == 1 and "carries the teacher's tag" in log


def test_the_chains_header_names_its_launch():
    text = (REPO / "scripts/v2_lookahead_round2.sh").read_text()
    for part in ("anvil.runs launch --name la-round2 --dir data/runs/lookahead-round2 --quiet-box",
                 "--watch 'data/runs/l2*' --stall-min 120 --resume-on-gone", "-- bash scripts/v2_lookahead_round2.sh"):
        assert part in text
    for f in DRIVERS:
        assert subprocess.run(["bash", "-n", str(REPO / "scripts" / f)]).returncode == 0, f


def test_the_ordinary_close_reads_the_round_once_its_reads_are_filled_in(world, monkeypatch, capsys):
    """The arm file as it is closed: each paired read's run directories from lines.json, the reports where the
    chain writes them. `scripts/arm_close_report.py` pairs the reads itself, the pooled one over four bases."""
    import yaml

    world.played(r2=(70, 70), t05=(64, 64), ref=(60, 60))
    lr._cmd_fit_report(SimpleNamespace(fit=None, gen=None, out=str(world.root / world.rnd.dir / "fit-report.json")))
    lines = world.lines()
    arm = yaml.safe_load((REPO / "docs/data/arms/v2-lookahead-round2.yaml").read_text())
    del arm["seeds"]  # the test world's stand-ins are not the frozen files; the reads and rules are the arm file's
    sides = {"la2-lift": (world.searched, world.gen_plain),
             **{rid: (lines["paired"][k]["a"], lines["paired"][k]["b"])
                for rid, k in (("la2-R2-over-T05", "step"), ("la2-R2-over-405", "both_steps"),
                               ("la2-T05-over-405", "first_step"), ("la2-T05-over-405-pooled", "first_step_pooled"))}}
    arm.pop("resolutions", None)  # the closed file's resolutions and identities are the real runs', not the world's
    for r in arm["reads"]:
        r.pop("verified", None)
        if r["id"] in sides:
            r["a"], r["b"] = sides[r["id"]]
            r.pop("expect", None)
        else:
            r["expect"] = {k: v for k, v in r["expect"].items() if k in ("tag", "seed_bases")}
    (world.root / "docs/data/arms").mkdir(parents=True)
    (world.root / "docs/data/arms/v2-lookahead-round2.yaml").write_text(yaml.safe_dump(arm, sort_keys=False))
    monkeypatch.setattr(acr, "REPO", world.root)
    monkeypatch.setattr(sys, "argv", ["arm_close_report.py", "--arm", ARM, "--dry-run"])
    with pytest.raises(SystemExit) as e:  # the triggered rules are unresolved: the close is held, as it should be
        acr.main()
    assert e.value.code == 3
    out = capsys.readouterr().out
    rows = {line.split("`")[1]: line for line in out.splitlines() if line.startswith("| `") and " on `" in line}
    triggered = {k for k, v in rows.items() if "**TRIGGERED**" in v}
    assert triggered == {"lift-confirmed", "step-adds", "both-steps-reported", "first-step-reported",
                         "first-step-pooled-reported"}
    assert not any("NOT READ" in v or "UNREADABLE" in v for v in rows.values())
    assert "MISSING" not in out
    pooled = next(line for line in out.splitlines() if line.startswith("| `la2-T05-over-405-pooled`"))
    assert "| 960 |" in pooled  # the pilot's 480 pairs and the round's
