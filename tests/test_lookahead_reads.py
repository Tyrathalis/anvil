"""The lookahead pilot's read scripts (scripts/lookahead_reads.py): the lines' verdicts at their boundaries and on
missing evidence, the decision after one doubling, the paired read through validated_pairs, the allocation's
weighted recall, the shakedown's counts and exact stops, the arm check and its reconciliation, and the manifest's
frozen hashes and its refusal of a relaunch that differs."""

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lookahead_reads as lr  # noqa: E402
from _pilot_runs import PAIRS_SHA, game, pilot_run, worker  # noqa: E402

NAN = float("nan")


# ---- the lines ----

def test_the_lift_line_at_its_boundaries():
    assert lr.lift_line(0.999)[0] == "unconfirmed"
    assert lr.lift_line(1.0)[0] == "near-miss"  # t = 1 is the second tranche's, not unconfirmed
    assert lr.lift_line(1.999)[0] == "near-miss"
    assert lr.lift_line(2.0)[0] == "confirmed"  # t = 2 confirms at the first read
    assert lr.lift_line(1.999, pooled=True)[0] == "unconfirmed"
    assert lr.lift_line(2.0, pooled=True)[0] == "confirmed"
    for t in (NAN, None, float("inf")):
        assert lr.lift_line(t)[0] == "no-read" and lr.lift_line(t, pooled=True)[0] == "no-read"


def test_the_dose_lines_at_their_boundaries():
    assert lr.dose_line(0.2999) == "below-fail-line"
    assert lr.dose_line(0.3) == "unclear"
    assert lr.dose_line(0.9999) == "unclear"
    assert lr.dose_line(1.0) == "pass"
    assert lr.dose_line(NAN) == "no-read" and lr.dose_line(None) == "no-read"
    assert lr.doubled_line(1.0) == "pass" and lr.doubled_line(0.29) == "fail" and lr.doubled_line(0.5) == "unclear"
    assert lr.doubled_line(NAN) == "no-read"


def test_the_strength_lines_over_two_doses():
    got = lr.strength_lines({"T05": 1.0, "T025": -1.0})
    assert (got["verdict"], got["better"], got["h2h"], got["precon"]) == ("pass", "T05", True, True)
    # both pass: the better is the precon's and the head to head's; a tie goes to the dose given first
    assert lr.strength_lines({"T05": 1.2, "T025": 1.5})["better"] == "T025"
    assert lr.strength_lines({"T05": 0.5, "T025": 0.5})["better"] == "T05"
    assert lr.strength_lines({"T025": 0.5, "T05": 0.5})["better"] == "T025"
    got = lr.strength_lines({"T05": 0.29, "T025": 0.1})
    assert (got["verdict"], got["h2h"], got["precon"]) == ("fail", False, False) and "interpretation" not in got
    # +0.3pp exactly is unclear, and the head to head runs at it
    got = lr.strength_lines({"T05": 0.3, "T025": 0.1})
    assert (got["verdict"], got["h2h"], got["precon"]) == ("unclear", True, False)


def test_a_dose_not_read_is_named_and_is_not_a_measured_loss():
    stopped = {"T025": {"why": "stopped at its shakedown", "reason": "capped, first_veto"}}
    got = lr.strength_lines({"T05": 0.29}, stopped)
    assert got["verdict"] == "fail" and got["not_read"] == stopped
    assert "the user agreed 12-14" in got["interpretation"]
    assert "not a measured loss" in got["say"] and "T025 stopped at its shakedown (capped, first_veto)" in got["say"]
    assert lr.strength_lines({"T05": 1.1}, stopped)["verdict"] == "pass"
    none = lr.strength_lines({}, {**stopped, "T05": {"why": "dropped at the fit's selection", "reason": "step 0"}})
    assert none["verdict"] == "no-dose-read" and not none["precon"] and "T05 dropped" in none["say"]
    # a read dose with no finite difference stops the lines; a dose cannot be both read and not
    with pytest.raises(SystemExit, match="no finite"):
        lr.strength_lines({"T05": NAN, "T025": 1.2})
    with pytest.raises(SystemExit, match="both read and not read"):
        lr.strength_lines({"T025": 0.5}, stopped)
    # both of the plan's doses are accounted for, each one not read with its reason
    with pytest.raises(SystemExit, match="each of"):
        lr.strength_lines({"T05": 1.3})
    with pytest.raises(SystemExit, match="each of"):
        lr.strength_lines({"T05": 1.3, "T025": 0.2, "T01": 0.1})
    with pytest.raises(SystemExit, match="give no reason"):
        lr.strength_lines({"T05": 1.3}, {"T025": {"why": "dropped at the fit's selection", "reason": ""}})


def _doubled(delta_pp: float, bases=(20270511, 20270512, 20270514, 20270515)) -> dict:
    return {"seed_bases": list(bases), "pooled": {"delta_pp": delta_pp, "t": 3.0}}


def test_the_decision_after_one_doubling():
    unclear = lr.strength_lines({"T05": 0.5, "T025": 0.7})
    got = lr.final_decision(unclear)
    assert (got["verdict"], got["by"], got["precon"]) == ("unclear", "lines", False)
    got = lr.final_decision(unclear, _doubled(1.05), "T025")
    # the better dose read +0.3pp or more, so its head to head is due: the precon read waits for line 5
    assert (got["verdict"], got["by"], got["dose"], got["precon"], got["awaiting_h2h"]) == ("pass", "doubling", "T025", False, True)
    h2h025 = {"dose": "T025", **lr.h2h_line({"a_score": 0.52, "se": 0.01, "t_vs_half": 2.0})}
    got = lr.final_decision(unclear, _doubled(1.05), "T025", h2h025)
    assert (got["precon"], got["awaiting_h2h"], got["suspended"]) == (True, False, False)
    assert lr.final_decision(unclear, _doubled(0.2), "T025")["verdict"] == "fail"
    assert lr.final_decision(unclear, _doubled(0.6), "T025")["say"].startswith("unclear after the one doubling")
    # only the better dose is doubled, only after an unclear read, only on the four bases, only on a finite read
    for args, match in (((_doubled(1.0), "T05"), "better dose"), ((_doubled(1.0, (20270511, 20270514)), "T025"), "seed bases"),
                        (({"seed_bases": [20270511, 20270512, 20270514, 20270515], "pooled": {"t": NAN}}, "T025"), "no finite")):
        with pytest.raises(SystemExit, match=match):
            lr.final_decision(unclear, *args)
    with pytest.raises(SystemExit, match="only an unclear read"):
        lr.final_decision(lr.strength_lines({"T05": 1.5, "T025": 0.2}), _doubled(1.0), "T05")
    # line 5 rides along, of the better dose; a loss at t under -2 marks a pass suspended
    passed = lr.strength_lines({"T05": 1.5, "T025": 0.2})
    h2h = {"dose": "T05", **lr.h2h_line({"a_score": 0.47, "se": 0.01, "t_vs_half": -3.0})}
    got = lr.final_decision(passed, h2h=h2h)
    assert got["verdict"] == "pass" and got["suspended"] and got["precon"] and "suspended by line 5" in got["say"]
    with pytest.raises(SystemExit, match="not the better dose"):
        lr.final_decision(passed, h2h={**h2h, "dose": "T025"})


def test_line_five_at_its_boundaries():
    rep = {"a_score": 0.5, "se": 0.0037, "t_vs_half": -2.0}
    got = lr.h2h_line(rep)
    assert not got["suspends_pass"] and got["at_or_under_half"]  # t under -2 is strict; a half is at or under
    got = lr.h2h_line({**rep, "t_vs_half": -2.0001, "a_score": 0.5001})
    assert got["suspends_pass"] and not got["at_or_under_half"]
    for bad in ({**rep, "t_vs_half": NAN}, {**rep, "se": 0.0}, {"a_score": 0.5}):
        with pytest.raises(SystemExit, match="line 5 is not read"):
            lr.h2h_line(bad)


def test_the_json_has_no_nan(tmp_path):
    lr.write_json(tmp_path / "x.json", {"t": NAN, "rows": [float("inf"), 1.0], "ok": {"d": 2.0}})
    assert json.loads((tmp_path / "x.json").read_text()) == {"t": None, "rows": [None, 1.0], "ok": {"d": 2.0}}
    assert not (tmp_path / "x.json.tmp").exists()


# ---- the paired read ----

def _arms(root: Path, side: str, bases, results) -> list[Path]:
    return [pilot_run(root, f"{side}arm-s{seat}-{base}", base, seat, results[seat]) for base in bases for seat in (0, 1)]


def test_a_paired_read_by_base_and_clustered_by_matchup(tmp_path):
    a = _arms(tmp_path, "a", (11, 12), ("WWC", "WLW"))
    b = _arms(tmp_path, "b", (11, 12), ("LWW", "LLL"))
    t = lr.paired_table(a, b, [11, 12])
    assert set(t["by_base"]) == {"11", "12"} and t["seed_bases"] == [11, 12]
    # a crash leaves its pair: 5 pairs a base
    assert t["by_base"]["11"]["n"] == 5 and t["pooled"]["n"] == 10 and t["skipped"] == {}
    assert t["pooled"]["matchups"] == 3 and t["pooled"]["se_matchup_pp"] > 0 and t["pooled"]["se_index_pp"] > 0
    # the runs pair by seed base and seat, not by their order
    assert lr.paired_table(a, list(reversed(b)), [11, 12])["pooled"] == t["pooled"]
    with pytest.raises(SystemExit, match="declares"):
        lr.paired_table(a, b, [11])
    with pytest.raises(SystemExit, match="lacks a seat"):
        lr.paired_table(a[:1] + a[2:], b[:1] + b[2:], [11, 12])
    # one pair has no t: the line says no read
    one = lr.summarize([{"d": 1.0, "matchup": "m", "base": 1, "i": 0}])
    assert one == {"n": 1} and lr.lift_line(one.get("t"))[0] == "no-read"


# ---- the allocation's weighted recall ----

def _row(i: int, base: int, by: str, margin, verdict: str = "natural", **extra) -> dict:
    return {"ev": "search", "i": i, "seed": game(base, i, "W")["seed"], "alloc": {"by": by, "p": 0.1},
            "margin": margin, "by": verdict, "scan_mis": 0, **extra}


def test_the_weighted_recall_credits_the_head_alone(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "WWCY")
    worker(run, "inv-000", 7, {0: "W", 1: "W", 2: "C", 3: "W"}, labels=[
        _row(0, 7, "head", 0.2, "search"), _row(0, 7, "head", 0.10, "search"), _row(0, 7, "head", 0.0999),
        _row(1, 7, "floor", 0.3, "search"), _row(1, 7, "head", None, "nat_unvalued"),
        _row(1, 7, "unserved", 0.4, "search"), _row(1, 7, "unserved", 0.01),
        _row(2, 7, "floor", 0.5, "search"),  # a crashed game: left out
        _row(3, 7, "floor", 0.5, "search"),  # voided by a GPU yield in the merged record: left out
    ])
    # the same game played again in a later invocation: read once, from the first that finished it
    worker(run, "inv-001", 7, {0: "W"}, labels=[_row(0, 7, "floor", 0.9, "search")])
    (run / "workers/inv-000/labels.jsonl").open("a").write(
        json.dumps({"ev": "alloc", "i": 0, "seed": game(7, 0, "W")["seed"], "alloc": {"by": "skip"}}, separators=(",", ":")) + "\n")
    got = lr.recall_report([run])
    assert got["positives"] == {"head": 2, "floor": 1, "unserved": 1}
    # a floor positive stands for ten; an unserved positive is one the head did not take
    assert got["weighted_recall"] == pytest.approx(2 / (2 + 10 + 1))
    assert got["unserved_rows"] == 2 and got["unserved_positives"] == 1
    assert got["no_margin_by_verdict"] == {"nat_unvalued": 1}
    assert got["skip_rows"] == 1 and got["under_80"] and got["stats"] == {"weighted_recall": got["weighted_recall"]}
    assert got["identity"]["seed_bases"] == [7]
    # beside the recall: seven rows searched of eight candidate windows, four of them the head's, and the
    # positive weight (2 + 10 + 1) over the eight
    assert got["windows"] == {"candidate_windows": 8, "searched_share": 7 / 8, "head_share": 4 / 8, "positive_rate": 13 / 8}


def test_no_positive_is_no_recall(tmp_path):
    run = pilot_run(tmp_path, "r", 7, 0, "W")
    worker(run, "inv-000", 7, {0: "W"}, labels=[_row(0, 7, "head", 0.01)])
    got = lr.recall_report([run])
    assert got["weighted_recall"] is None and got["stats"] == {} and not got["under_80"] and "not read" in got["say"]


def test_the_windows_searched_and_the_positive_rate_read_from_a_reports_counts(tmp_path):
    """The pilot's own recall report, by its counts: it was written before these figures were printed."""
    pilot = {"rows": {"head": 97098, "floor": 12826}, "positives": {"floor": 78, "head": 7702}, "skip_rows": 113579,
             "floor": 0.1, "stats": {"weighted_recall": 0.90804}, "se_by_game": 0.0098}
    w = lr.window_figures(pilot)
    assert w["candidate_windows"] == 223503
    assert w["searched_share"] == pytest.approx(0.49182, abs=1e-5) and w["head_share"] == pytest.approx(0.43444, abs=1e-5)
    assert w["positive_rate"] == pytest.approx((7702 + 78 / 0.1) / 223503)
    lr.write_json(tmp_path / "recall.json", pilot)
    fig = lr.recall_figure(tmp_path)
    assert fig["weighted_recall"] == 0.90804 and fig["windows"] == w and "windows" not in pilot
    line = lr.recall_line("T05", {"round": fig, "first_step": fig, "tau": 0.0128, "first_step_tau": 0.01855})
    assert line.count("searched 0.492 of 223503 candidate windows (the head 0.434), 0.0380 weighted positives a window") == 2
    assert "reads 0.908 ± 0.010 at tau 0.0128 (searched" in line
    # a report with no counts says nothing of its windows, and one with no candidate window has no share
    assert lr.window_figures({"stats": {"weighted_recall": 0.9}}) == {}
    assert lr.window_figures({"rows": {}, "positives": {}, "skip_rows": 0, "floor": 0.1}) == {}


# ---- the by-game t at the lines' bounds ----

def _diff_rows(up: int, down: int, n: int, half: int = 0) -> list[dict]:
    d = [1.0] * up + [-1.0] * down + [0.5] * half + [0.0] * (n - up - down - half)
    return [{"d": x, "matchup": i % 200, "base": 1, "i": i} for i, x in enumerate(d)]


@pytest.mark.parametrize("up,down,n,k,floated", [
    (435, 406, 5000, 1.0, 0.9999999999999999),  # the reviewers' case: the float quotient falls under the bound
    (595, 561, 10000, 1.0, 0.9999999999999999),
    (6, 3, 1000, 1.0, 1.0000000000000002),      # and over it
    (200, 162, 1083, 2.0, 1.9999999999999996),
    (338, 288, 1875, 2.0, 2.0000000000000004),
])
def test_an_exact_t_at_a_lines_bound_reads_as_the_bound(up, down, n, k, floated):
    import paired_arms

    rows = _diff_rows(up, down, n)
    d = [r["d"] for r in rows]
    mean, se = paired_arms._paired(d)
    # What the quotient alone gives: a float beside the bound, on either side. `floated` is its value where
    # sum() over floats is compensated (Python 3.12 on); a plain sum lands a few hundred units in the last
    # place away, so the bit pattern is checked only there and the nearness everywhere.
    assert mean / se != k and abs(mean / se - k) < 1e-9
    if sys.version_info >= (3, 12):
        assert mean / se == floated
    got = lr.summarize(rows)
    assert got["t"] == k and got["delta_pp"] == 100 * mean and got["se_pp"] == 100 * se
    if k == 1.0:
        assert lr.lift_line(got["t"], tranche2=False)[0] == "confirmed" and lr.second_step_line(got["t"])[1] == 6
    else:
        assert lr.second_step_line(got["t"])[:2] == ("adds", 4) and lr.lift_line(got["t"])[0] == "confirmed"


def test_every_other_t_is_the_quotient_bit_for_bit():
    import paired_arms

    for up, down, n, half in ((434, 406, 5000, 0), (436, 406, 5000, 0), (860, 774, 9997, 0), (30, 20, 480, 7), (5, 5, 100, 0),
                              (406, 435, 5000, 0)):  # the last: a negative sum, t = -1, is left as the quotient gives it
        rows = _diff_rows(up, down, n, half)
        d = [r["d"] for r in rows]
        mean, se = paired_arms._paired(d)
        assert lr.summarize(rows)["t"] == mean / se and paired_arms.exact_t(d, mean / se) == mean / se
    # differences that are not halves, and a t that is not finite, are returned as given
    assert paired_arms.exact_t([0.3, -0.1, 0.2], 1.0) == 1.0
    assert paired_arms.exact_t([1.0, 1.0], float("inf")) == float("inf")
    # a float on the wrong side of a bound is moved to its own side, and no further
    just_under = [1.0] * 435 + [-1.0] * 407 + [0.0] * 4158
    assert paired_arms.exact_t(just_under, 1.0) < 1.0 and paired_arms.exact_t(just_under, 1.0) == pytest.approx(1.0, abs=1e-15)


def test_the_close_and_the_lines_read_one_t(monkeypatch):
    """The rule bands of scripts/arm_close_report.py are tested on the same exact t the chain's lines read."""
    import arm_close_report as acr

    for up, down, n, k, rule, hit in ((435, 406, 5000, 1.0, {"min": 1.0}, True), (435, 406, 5000, 1.0, {"max": 1.0}, False),
                                      (200, 162, 1083, 2.0, {"min": 2.0}, True), (200, 162, 1083, 2.0, {"min": 1.0, "max": 2.0}, False)):
        rows = _diff_rows(up, down, n)
        monkeypatch.setattr(acr, "validated_pairs", lambda a, b, bases, rows=rows: {
            "rows": rows, "bases": [1], "fork_commit": ["abc"], "a_scores": [0.5] * len(rows), "skipped": {},
            "kinds": {"a": {acr.CAP: 0, acr.VOID: 0}}})
        read = acr.validated_read({"id": "x", "seed_bases": [1], "a": []}, [], [])
        assert read["_t"] == k == lr.summarize(rows)["t"]
        got = acr.rule_outcome({"id": "r", "read": "x", "stat": "t", **rule}, read, {}, exact=(read["_delta"], read["_t"]))
        assert (got[0] == "TRIGGERED") is hit, (rule, got)


# ---- the shakedown ----

P = lr.PRIORITY


def _asks(g: int, real: int, passes: int, veto: int = 0, extra: tuple = ()) -> list[str]:
    rows = [{"s": k, "g": g, "m": P, "by": "bridge", "options": 0, "pick": "pass"} for k in range(3)]  # forced passes
    rows += [{"s": 10 + k, "g": g, "m": P, "by": "bridge", "options": 2, "pick": "pass"} for k in range(passes)]
    rows += [{"s": 100 + k, "g": g, "m": P, "by": "bridge", "options": 2, "pick": "Cast X"} for k in range(real - passes - veto)]
    rows += [{"s": 200 + k, "g": g, "m": P, "by": "bridge", "options": 2, "pick": "Cast Y", "veto": "unpayable"} for k in range(veto)]
    # a re-ask and a copy are not first attempts, and the heuristic's asks are not the bridged seat's
    rows += [{"s": 300, "g": g, "m": P, "by": "bridge", "options": 1, "pick": "pass", "reask": True},
             {"s": 301, "g": g, "m": P, "by": "bridge", "options": 3, "pick": "Cast Z", "copy": True},
             {"s": 302, "g": g, "m": P, "options": 3, "pick": "pass"}]
    return [json.dumps(r, separators=(",", ":")) for r in rows] + list(extra)


def _shake(root: Path, side: str, per_seat, results=("W", "W")) -> list[Path]:
    runs = []
    for seat in (0, 1):
        real, passes, veto, extra = per_seat[seat]
        rd = pilot_run(root, f"{side}arm-s{seat}", 10, seat, results[seat])
        worker(rd, "inv-000", 10, {0: results[seat]}, census=_asks(0, real, passes, veto, extra))
        runs.append(rd)
    return runs


def test_the_shakedown_counts_and_its_exact_stops(tmp_path):
    # the dose passes 43 of 50 asks with a choice (86%), the teacher 42 of 50 (84%): exactly 2 points, which is
    # not more than 2 (in floats 0.86 - 0.84 is 0.0200000000000000018 and would stop)
    teacher = _shake(tmp_path, "t", [(25, 21, 0, ()), (25, 21, 0, ())])
    dose = _shake(tmp_path, "d", [(25, 22, 0, ()), (25, 21, 0, ())])
    got = lr.shakedown_read(dose, teacher)
    assert got["dose"]["first_asks_real"] == 50 and got["dose"]["first_ask_pass_rate"] == pytest.approx(0.86)
    assert got["stops"] == {"capped": False, "crash": False, "first_veto": False, "pass_gap": False}
    assert got["verdict"] == "go" and got["stats"]["pass_gap_pp"] == pytest.approx(2.0)
    assert got["dose"]["first_asks"] == 56  # three forced passes a game count among the asks, not the real ones
    # one more pass: 88% against 84% stops
    dose2 = _shake(tmp_path / "x", "d", [(25, 23, 0, ()), (25, 21, 0, ())])
    got = lr.shakedown_read(dose2, teacher)
    assert got["verdict"] == "stopped" and got["reasons"] == ["pass_gap"]


def test_the_shakedown_veto_and_crash_stops(tmp_path):
    teacher = _shake(tmp_path, "t", [(25, 21, 0, ()), (25, 21, 0, ())])
    # 2 vetoes of 8 first attempts that cast or were vetoed: 25%
    dose = _shake(tmp_path / "v", "d", [(25, 21, 2, ()), (25, 21, 0, ())])
    got = lr.shakedown_read(dose, teacher)
    assert got["stops"]["first_veto"] and got["stats"]["first_veto_pct"] == pytest.approx(25.0)
    crashed = _shake(tmp_path / "c", "d", [(25, 21, 0, ()), (25, 21, 0, ())], results=("W", "C"))
    got = lr.shakedown_read(crashed, teacher)
    assert got["stops"]["crash"] and got["stats"]["crashes"] == 1 and got["verdict"] == "stopped"


def test_the_shakedown_fails_closed_on_missing_evidence(tmp_path):
    teacher = _shake(tmp_path, "t", [(25, 21, 0, ()), (25, 21, 0, ())])
    cap = ('{"ev":"census_cap","g":0,"bytes":268435456}',)
    dose = _shake(tmp_path / "k", "d", [(25, 21, 0, cap), (25, 21, 0, ())])
    got = lr.shakedown_read(dose, teacher)
    assert got["verdict"] == "no-read" and got["stats"] == {} and "byte cap" in got["no_read"][0]
    empty = _shake(tmp_path / "e", "d", [(0, 0, 0, ()), (25, 21, 0, ())])
    for f in (tmp_path / "e").glob("darm-s0/workers/inv-000/census.jsonl"):
        f.write_text('{"ev":"start","g":0}\n')
    got = lr.shakedown_read(empty, teacher)
    assert got["verdict"] == "no-read" and "no census asks" in got["no_read"][0]
    # a census that is not one closed block, opened with its seed: cut after its first ask, opened twice, or
    # opened with another seed
    def edit(root: Path, fn) -> None:
        f = next(root.glob("darm-s0/workers/inv-000/census.jsonl"))
        f.write_text(fn(f.read_text()))

    for name, fn in (("cut", lambda t: "".join(t.splitlines(keepends=True)[:2])),
                     ("twice", lambda t: t.splitlines(keepends=True)[0] + t),
                     ("seed", lambda t: t.replace('"seed":', '"seed":1', 1))):
        d = _shake(tmp_path / name, "d", [(25, 21, 0, ()), (25, 21, 0, ())])
        edit(tmp_path / name, fn)
        got = lr.shakedown_read(d, teacher)
        assert got["verdict"] == "no-read" and any("one census opened" in w for w in got["no_read"]), name
    # a census stop on incomplete census evidence is no stop, and no read; an outcome's stop still stops
    gap = _shake(tmp_path / "g", "d", [(25, 25, 0, ()), (25, 25, 0, ())])
    edit(tmp_path / "g", lambda t: "".join(x for x in t.splitlines(keepends=True) if '"ev":"end"' not in x))
    got = lr.shakedown_read(gap, teacher)
    assert got["verdict"] == "no-read" and "pass_gap" not in got["stops"]
    crash = _shake(tmp_path / "gc", "d", [(25, 25, 0, ()), (25, 25, 0, ())], results=("W", "C"))
    edit(tmp_path / "gc", lambda t: "".join(x for x in t.splitlines(keepends=True) if '"ev":"end"' not in x))
    got = lr.shakedown_read(crash, teacher)
    assert got["verdict"] == "stopped" and got["reasons"] == ["crash"]
    # on an incomplete census no rate is reported, and a stopped dose names the statistics it does not read
    assert got["dose"]["first_veto_rate"] is None and got["teacher"]["first_ask_pass_rate"] is None
    # Astra's counterexample: the auxiliary rate over every ask survived the incomplete census
    assert got["dose"]["first_ask_pass_rate_all_asks"] is None and got["teacher"]["first_ask_pass_rate_all_asks"] is None
    assert "first_veto_pct" not in got["stats"] and "pass_gap_pp" not in got["stats"]
    assert set(got["stats_unread"]) == {"first_veto_pct", "pass_gap_pp"}
    # the dose's runs must be the teacher's games
    other = [pilot_run(tmp_path / "o", f"darm-s{s}", 11, s, "W") for s in (0, 1)]
    with pytest.raises(SystemExit, match="runs are on"):
        lr.shakedown_read(other, teacher)


# ---- verify ----

WANT = {"jar": "/x/forge.jar", "jar_sha256": "j" * 64, "pairs_sha256": PAIRS_SHA, "seed_base": 7, "games_per_seat": 1,
        "games_per_pair": 1, "ckpt": "ck.pt", "abilities": "data/embeddings/abil", "search_flags": lr.SEARCH_FLAGS,
        "jvm_opts": ["-Danvil.crash.trace=true", "-Danvil.census.rawcap=268435456"], "workers": 1, "servers": 0,
        "yield_gpu": False}
CMD = "java -Danvil.crash.trace=true -Danvil.census.rawcap=268435456 -jar /x/forge.jar sim"
GOOD_LOG = ("[server] model ck.pt step=1 pass_delta=0.0 device=cuda sample=False temperature=1.0 target_mask=True "
            "prune_unfit=False sched_binding=n/a micro\n"
            "[server] ability table /r/data/embeddings/abil (override)\n"
            "[server] alloc head: fitted on 3 rows — anvil.alloc served\n")


def _opt(o, label="Cast X", **k):
    return {"o": o, "label": label, **({} if label == "pass" else {"e": 10, "ak": "a", "oi": 0}), **k}


def _searched(root: Path, name: str, rows=None, census=(), out="search_leaks 0 of 1 searched windows\n",
              cmd=CMD, results="W", **manifest) -> list[Path]:
    runs = []
    for seat in (0, 1):
        rd = pilot_run(root, f"{name}-s{seat}", 7, seat, results,
                       **{"forge_args": lr.SEARCH_FLAGS, "labels": True, "census": True, "obs": True, "fork_dirty": False,
                          "yield_gpu": False, **manifest})
        rws = rows if rows is not None else [_row(0, 7, "head", 0.2, "search", opts=[_opt(0, "pass"), _opt(1)])]
        w = worker(rd, "inv-000", 7, {0: results[0]}, labels=rws, census=list(census), cmd=cmd)
        (w / "out.log").write_text(out)
        runs.append(rd)
    return runs


def test_verify_passes_the_plans_arm_and_reconciles_it(tmp_path):
    log = tmp_path / "s.log"
    log.write_text(GOOD_LOG)
    bad, rec = lr.verify_arm(_searched(tmp_path, "good"), True, WANT, [log])
    assert bad == [] and rec["ok"]
    r = rec["runs"]["good-s0"]
    assert (r["search_rows"], r["search_leaks"], r["leak_windows"], r["census_caps"], r["quarantined"]) == (1, 0, 1, 0, 0)


def test_verify_names_every_departure_from_the_plan(tmp_path):
    log = tmp_path / "s.log"
    log.write_text(GOOD_LOG)
    rows = [_row(0, 7, "head", 0.1, "search", sub=[], opts=[_opt(1)]), {"ev": "search", "i": 0, "seed": 1},
            _row(0, 7, "head", 0.1, scan_mis=2, opts=[{"o": 1, "label": "Cast X"}])]
    census = ['{"s":5,"g":0,"m":"searchLeak","n":1}', '{"ev":"census_cap","g":0}']
    arms = _searched(tmp_path, "bad", rows=rows, census=census, out="search_leaks 2 of 3 searched windows\n",
                     cmd="java -Danvil.crash.trace=true -jar /y/other.jar", reask=False, fork_dirty=True)
    bad, rec = lr.verify_arm(arms, True, WANT, [log])
    got = " ".join(bad)
    for what in ("reask False, not True", "fork_dirty True, not False", "without -Danvil.census.rawcap", "another jar",
                 "answer stage's fields", "without option identity (no scan_mis)", "scan mismatched",
                 "without a host and an index", "searched windows leaked", "searchLeak rows"):
        assert what in got, what
    assert rec["runs"]["bad-s0"]["census_caps"] == 1 and not rec["ok"]
    # an unfinished invocation, and seats that are not one each
    arms = _searched(tmp_path / "u", "unf")
    worker(arms[0], "inv-001", 7, {}, started=(0,), cmd=CMD)
    bad, _ = lr.verify_arm([arms[0], arms[0]], True, WANT, None)
    assert any("started a game they did not finish" in b for b in bad) and any("not one each" in b for b in bad)
    plain = _searched(tmp_path / "p", "plain")
    assert any("the plain arm has 1 search rows" in b for b in lr.verify_arm(plain, False, WANT, None)[0])


def test_verify_reconciles_every_game_against_its_files(tmp_path):
    log = tmp_path / "s.log"
    log.write_text(GOOD_LOG)

    def problems(mutate, **kw) -> str:
        root = tmp_path / str(len(list(tmp_path.iterdir())))
        arms = _searched(root, "r", **kw)
        mutate(arms[0], arms[0] / "workers/inv-000")
        bad, rec = lr.verify_arm(arms, True, WANT, [log])
        assert not rec["ok"]
        return " ".join(bad)

    def edit(path: Path, old: str, new: str) -> None:
        path.write_text(path.read_text().replace(old, new))

    cases = (
        (lambda rd, w: (w / "obs.zst").write_bytes(b"\0" * 50), "no complete observation frame"),
        (lambda rd, w: (w / "obs.idx.jsonl").write_text(""), "no complete observation frame"),
        (lambda rd, w: edit(w / "census.jsonl", '{"ev":"end"', '{"ev":"x"'), "census is not closed"),
        (lambda rd, w: edit(w / "census.jsonl", '{"ev":"start"', '{"ev":"x"'), "has no census start"),
        (lambda rd, w: (w / "out.log").write_text(""), "no leak tally"),
        (lambda rd, w: (w / "out.log").write_text("search_leaks 0 of 4 searched windows\n"), "covers 4 searched windows"),
        (lambda rd, w: (w / "labels.jsonl").write_text(""), "no search or allocation rows"),
        (lambda rd, w: (rd / "games.jsonl").write_text(""), "a merge is missing or stale"),
        (lambda rd, w: edit(rd / "games.jsonl", '"winner": "Anvil(1)"', '"winner": "Heuristic(2)"'), "merged outcome is not"),
        (lambda rd, w: worker(rd, "inv-001", 7, {0: "W"}, cmd=CMD, labels=[_row(0, 7, "head", 0.2, "search", opts=[_opt(1)])]),
         "finished by 2 invocations"),
        (lambda rd, w: (rd / "yield-draws.jsonl").write_text('{"i": 0, "ms": 1}\n'), "GPU-yield voids"),
        (lambda rd, w: edit(rd / "run.json", '"yield_gpu": false', '"yield_gpu": true'), "yield_gpu True, not False"),
    )
    for mutate, what in cases:
        assert what in problems(mutate), what
    # a census cut at its byte cap is closed by the cap marker, and counted
    root = tmp_path / "cap"
    arms = _searched(root, "r", census=['{"ev":"census_cap","g":0}'])
    edit(arms[0] / "workers/inv-000/census.jsonl", '{"ev":"end"', '{"ev":"x"')
    bad, rec = lr.verify_arm(arms, True, WANT, [log])
    assert bad == [] and rec["runs"]["r-s0"]["census_capped"] == 1
    # the fleet: one model line a server in each segment
    two = tmp_path / "two.log"
    two.write_text(GOOD_LOG * 2)
    assert "2 servers served, not the fleet's 1" in " ".join(lr.verify_arm(_searched(tmp_path / "f", "r"), True, WANT, [two])[0])


def test_verify_reads_every_server_segment(tmp_path):
    arms = _searched(tmp_path, "good")
    main, seg = tmp_path / "x-arm-server.log", tmp_path / "x-arm-server.seg00.log"
    main.write_text(GOOD_LOG)
    seg.write_text(GOOD_LOG.replace("model ck.pt", "model other.pt").replace("sample=False", "sample=True")
                   .replace("sched_binding=n/a", "sched_binding=ctx").replace("pass_delta=0.0", "pass_delta=0.5"))
    logs = lr.server_logs(main)
    assert logs == [seg, main]
    got = " ".join(lr.verify_arm(arms, True, WANT, logs)[0])
    for what in ("served other.pt", "samples", "pass_delta=0.5", "carry is on"):
        assert what in got, what
    seg.write_text(GOOD_LOG.split("[server] ability")[0])  # a server with no ability table and no allocation head
    got = " ".join(lr.verify_arm(arms, True, WANT, logs)[0])
    assert "1 with the ability table" not in got and "0 with the ability table" in got and "0 serving the allocation" in got


# ---- the manifest ----

def _manifest_argv(tmp_path: Path, out: Path, frozen: Path | None = None, tranche: str = "smoke", base: str = "1",
                   **kw) -> list[str]:
    a = {"search-flags": "-search -searchrate 1", "server-args": "--no-carry", "jvm-opts": "-Dx=1", "fork-commit": "f",
         "workers": "24", "servers": "0", "role": "teacher", "yield-gpu": "off", "games": "2", **kw}
    return ["lookahead_reads.py", "manifest", "--out", str(out), "--tranche", tranche, "--pairs", str(tmp_path / "pairs.txt"),
            "--jar", str(tmp_path / "jar.jar"), "--ckpt", str(tmp_path / "ck.pt"), "--abilities", str(tmp_path / "abil"),
            *[f"--{k}={v}" for k, v in a.items()], "--anvil-commit", "a", "--seed-base", base, "--games-per-pair", "5",
            *(["--frozen", str(frozen)] if frozen else [])]


def _files(tmp_path: Path) -> None:
    for f in ("pairs.txt", "jar.jar", "ck.pt", "abil.json", "abil.safetensors"):
        (tmp_path / f).write_text(f)


def test_the_manifest_refuses_a_relaunch_that_differs(tmp_path, monkeypatch, capsys):
    _files(tmp_path)
    out = tmp_path / "manifest.json"
    argv = _manifest_argv(tmp_path, out)
    monkeypatch.setattr(sys, "argv", argv)
    lr.main()
    m = json.loads(out.read_text())
    assert m["search_flags"] == ["-search", "-searchrate", "1"] and set(m["abilities_sha256"]) == {"abil.json", "abil.safetensors"}
    lr.main()  # the same identity: it matches
    assert "matches" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", _manifest_argv(tmp_path, out, base="2"))
    with pytest.raises(SystemExit, match="seed_base"):
        lr.main()
    (tmp_path / "ck.pt").write_text("another")
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit, match="ckpt_sha256"):
        lr.main()
    (tmp_path / "abil.json").write_text("")
    for f in tmp_path.glob("abil*"):
        f.unlink()
    monkeypatch.setattr(sys, "argv", _manifest_argv(tmp_path, tmp_path / "m2.json"))
    with pytest.raises(SystemExit, match="no ability table"):
        lr.main()


def _seeds(tmp_path: Path) -> dict:
    sha = {f: lr.sha256(tmp_path / f) for f in ("pairs.txt", "jar.jar", "ck.pt", "abil.json", "abil.safetensors")}
    abil = {"path": "abil", "sha256": {"abil.json": sha["abil.json"], "abil.safetensors": sha["abil.safetensors"]}}
    return {"jar": {"path": "jar.jar", "sha256": sha["jar.jar"], "fork_commit": "f00d"},
            "teacher": {"path": str(tmp_path / "ck.pt"), "sha256": sha["ck.pt"]},
            "abilities": abil, "precon_abilities": {"path": "pabil", "sha256": {}},
            "search_flags": "-search -searchrate 1", "census_rawcap": 7,
            "schedule": {"pairs": "other.txt", "sha256": "0" * 64},
            "generation": {"seed_base": 1, "pairs": "pairs.txt", "sha256": sha["pairs.txt"], "games_per_pair": 5,
                           "games_per_seat": 2, "workers": 24, "servers": 0}}


def test_a_smoke_is_checked_against_the_frozen_hashes(tmp_path, monkeypatch):
    import yaml

    _files(tmp_path)
    monkeypatch.chdir(tmp_path)
    seeds = _seeds(tmp_path)
    arm = tmp_path / "arm.yaml"

    def run(seeds_, **kw):
        arm.write_text(yaml.safe_dump({"seeds": seeds_}))
        out = tmp_path / "m.json"
        out.unlink(missing_ok=True)
        monkeypatch.setattr(sys, "argv", _manifest_argv(tmp_path, out, frozen=arm, **kw))
        lr.main()

    run(seeds, base="2")  # a smoke plays at any seed base
    for change, match in (({"jar": {**seeds["jar"], "sha256": "1" * 64}}, "jar's hash"),
                          ({"teacher": {**seeds["teacher"], "sha256": "1" * 64}}, "teacher's hash"),
                          ({"abilities": {**seeds["abilities"], "sha256": {"abil.json": "x"}}}, "not the frozen ones"),
                          ({"generation": {**seeds["generation"], "sha256": "1" * 64}}, "not the frozen one"),
                          ({"generation": {**seeds["generation"], "pairs": "elsewhere.txt"}}, "not one the arm file freezes")):
        with pytest.raises(SystemExit, match=match):
            run({**seeds, **change})
    with pytest.raises(SystemExit, match="neither a production stage"):
        run(seeds, tranche="gen2")


def test_the_generation_plays_exactly_its_recipe(tmp_path, monkeypatch):
    import yaml

    _files(tmp_path)
    (tmp_path / "other.pt").write_text("other")
    (tmp_path / "t2.txt").write_text("t2")
    (tmp_path / "pabil.json").write_text("p")
    monkeypatch.chdir(tmp_path)
    arm = tmp_path / "arm.yaml"
    seeds = _seeds(tmp_path)
    seeds["tranche2"] = {**seeds["generation"], "seed_base": 2, "pairs": "t2.txt", "sha256": lr.sha256(tmp_path / "t2.txt")}
    arm.write_text(yaml.safe_dump({"seeds": seeds}))
    good = {"tranche": "gen", "frozen": arm, "search-flags": "-search -searchrate 1", "fork-commit": "f00d",
            "server-args": "--abilities abil --no-carry", "jvm-opts": "-Danvil.crash.trace=true -Danvil.census.rawcap=7"}

    def run(**kw):
        out = tmp_path / "m.json"
        out.unlink(missing_ok=True)
        a = {**good, **kw}
        monkeypatch.setattr(sys, "argv", _manifest_argv(tmp_path, out, **a))
        lr.main()

    run()
    # the teacher by content at any path: a copy passes, another checkpoint does not
    (tmp_path / "copy.pt").write_text("ck.pt")
    run(ckpt=str(tmp_path / "copy.pt"))
    for change, match in (({"ckpt": str(tmp_path / "other.pt")}, "ckpt_sha256"),
                          ({"pairs": str(tmp_path / "t2.txt")}, "pairs_file"),
                          ({"pairs": str(tmp_path / "other.txt")}, "pairs_file"),
                          ({"abilities": str(tmp_path / "pabil")}, "abilities"),
                          ({"search-flags": "-search"}, "search_flags"),
                          ({"jvm-opts": "-Danvil.crash.trace=true"}, "jvm_opts"),
                          ({"jvm-opts": "-Danvil.crash.trace=true -Danvil.census.rawcap=8"}, "jvm_opts"),
                          ({"server-args": "--no-carry"}, "server_args"),
                          ({"base": "2"}, "seed base 2"), ({"games": "3"}, "games_per_seat"),
                          ({"workers": "12"}, "workers"), ({"yield-gpu": "on"}, "yield_gpu"),
                          ({"fork-commit": "beef"}, "the jar's commit"), ({"role": "dose"}, "the teacher alone"),
                          ({"frozen": None}, "pass --frozen")):
        (tmp_path / "other.txt").write_text("x")
        with pytest.raises(SystemExit, match=match):
            run(**change)
    # the second tranche takes its own pairs and seed base, and the generation's are refused there
    run(tranche="t2", pairs=str(tmp_path / "t2.txt"), base="2")
    with pytest.raises(SystemExit, match="pairs_file"):
        run(tranche="t2", base="2")


# ---- the drivers' shared shell ----

def _lib(tmp_path: Path, body: str) -> int:
    import subprocess

    script = f'set -u; D={tmp_path}; PY=false; source {REPO}/scripts/v2_lookahead_lib.sh\n{body}\n'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True).returncode


def test_the_drivers_stop_between_stages(tmp_path):
    assert _lib(tmp_path, "stop_check here; exit 0") == 0
    (tmp_path / "STOP").write_text("")
    assert _lib(tmp_path, "stop_check here; exit 0") == 3
    assert "a STOP stands" in (tmp_path / "queue.log").read_text()
    # a hash that cannot be taken fails, and the completion's failure stops the driver
    assert _lib(tmp_path, f"sha_of {tmp_path}/none && exit 9; exit 0") == 0
    assert _lib(tmp_path, f"mark_done {tmp_path}/k r0,r1 ck n searched m; exit 0") == 1


def _done_fixture(tmp_path: Path, monkeypatch) -> dict:
    runs = tmp_path / "runs"
    monkeypatch.setattr(lr, "RUNS", runs)
    arms = {}
    for name, q in (("las", "las-q-1"), ("lap", "lap-q-1")):
        arms[name] = [pilot_run(runs, f"{name}arm-s{s}-1", 7, s, "W", queue={"group": q}, purpose=f"{name}arm-s{s}") for s in (0, 1)]
        (runs / f"{name}-read.identity.json").write_text(json.dumps({"queue": q}))
    for f in ("m.json", "ck.pt"):
        (tmp_path / f).write_text(f)
    for name, role in (("las", "searched"), ("lap", "plain")):
        lr.write_json(tmp_path / f"{name}.verify.json",
                      {"ok": True, "problems": [], "arm": role, "runs": {r.name: {} for r in arms[name]}})
    return {k: [str(r) for r in v] for k, v in arms.items()}


def test_a_completion_binds_its_manifest_checkpoint_queue_runs_role_and_report(tmp_path, monkeypatch):
    arms = _done_fixture(tmp_path, monkeypatch)
    key, m, ck, ver = tmp_path / "search", tmp_path / "m.json", tmp_path / "ck.pt", tmp_path / "las.verify.json"
    assert lr.done_check(key, m, ck, "las", "searched") is False
    # another read's runs, the other arm's report, a failing report: nothing is marked
    for runs_, verify, role, match in ((arms["lap"], ver, "searched", "not of the read's queue"),
                                       (arms["las"], tmp_path / "lap.verify.json", "searched", "of other runs"),
                                       (arms["las"], ver, "plain", "checks the searched arm")):
        with pytest.raises(SystemExit, match=match):
            lr.done_mark(key, m, ck, "las", role, runs_, verify)
        assert not (tmp_path / "search.done").exists()
    lr.done_mark(key, m, ck, "las", "searched", arms["las"], ver)
    assert (tmp_path / "search.done").read_text().strip() == ",".join(arms["las"])
    assert lr.done_check(key, m, ck, "las", "searched") is True
    # a reuse under another checkpoint, manifest, read or role, or after its report changed, is refused
    ck.write_text("another")
    with pytest.raises(SystemExit, match="ckpt_sha256"):
        lr.done_check(key, m, ck, "las", "searched")
    ck.write_text("ck.pt")
    m.write_text("another")
    with pytest.raises(SystemExit, match="manifest_sha256"):
        lr.done_check(key, m, ck, "las", "searched")
    m.write_text("m.json")
    with pytest.raises(SystemExit, match="checks the searched arm"):
        lr.done_check(key, m, ck, "las", "plain")
    (tmp_path / "search.done").write_text(",".join(arms["lap"]) + "\n")  # a marker swapped for the other arm's
    with pytest.raises(SystemExit, match="other runs than its binding"):
        lr.done_check(key, m, ck, "las", "searched")
    (tmp_path / "search.done").write_text(",".join(arms["las"]) + "\n")
    lr.write_json(ver, {**json.loads(ver.read_text()), "note": 1})
    with pytest.raises(SystemExit, match="verify report changed"):
        lr.done_check(key, m, ck, "las", "searched")
    (tmp_path / "search.done.json").unlink()
    with pytest.raises(SystemExit, match="has no binding"):
        lr.done_check(key, m, ck, "las", "searched")


FAKE_PY = r'''
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args[0] == "-c":
    import subprocess
    sys.exit(subprocess.run([sys.executable, *args]).returncode)
with open(os.environ["FAKE_LOG"], "a") as fh:
    fh.write(" ".join(args) + "\n")
def arg(k):
    return args[args.index(k) + 1]
script = Path(args[0]).name
cmd = args[1] if len(args) > 1 else ""
env = os.environ
if script == "lookahead_reads.py":
    if cmd == "done-check":
        sys.exit(0 if os.path.exists(arg("--key") + ".done") else 2)
    if cmd == "done-mark":
        open(arg("--key") + ".done", "w").write(arg("--runs") + "\n")
    elif cmd == "doses":
        if env.get("FAKE_DOSES_FAIL"):
            sys.exit(1)
        open(arg("--out"), "w").write("{}")
        print(env.get("FAKE_DOSE_LINES", ""))
    elif cmd == "shakedown-check":
        if env.get("FAKE_SHAKE_FAIL"):
            sys.exit(1)
        print(env["FAKE_OUTCOMES"].replace(";", "\n"))
    elif cmd == "decide":
        reads = Path(arg("--reads"))
        if env.get("FAKE_DECIDE_FAIL"):
            print("decide: refused", file=sys.stderr)
            sys.exit(1)
        key = "FAKE_FINAL"
        if (reads / "doubled.json").exists():
            key = "FAKE_FINAL_DOUBLED"
        elif (reads / "h2h-report.json").exists():
            key = "FAKE_FINAL_H2H"
        (reads / "lines.json").write_text(env["FAKE_LINES"])
        (reads / "final.json").write_text(env.get(key) or env["FAKE_FINAL"])
        print("decided " + key)
    elif cmd == "double-mark":
        lines, tag, rec = json.loads(env["FAKE_LINES"]), arg("--tag"), Path(arg("--reads")) / "doubled.json"
        if rec.exists():
            if json.loads(rec.read_text())["tag"] != tag:
                print("double: there is no second doubling", file=sys.stderr)
                sys.exit(1)
        elif lines["verdict"] != "unclear" or lines["better"] != tag:
            print(f"double: the lines read {lines['verdict']} with {lines['better']} the better dose", file=sys.stderr)
            sys.exit(1)
        else:
            rec.write_text(json.dumps({"tag": tag}))
    elif cmd == "shakedown":
        open(arg("--out"), "w").write("{}")
        open(arg("--verdict"), "w").write("go\n")
    elif cmd in ("paired", "h2h", "precon"):
        open(arg("--out"), "w").write("{}")
    elif cmd == "extension-check":
        sys.exit(0 if (Path(arg("--out-dir")) / "extension.json").exists() else 2)
    elif cmd == "extension-mark":
        (Path(arg("--out-dir")) / "extension.json").write_text("{}")
elif script == "read_arms.py":
    print("arms-" + arg("--read"))
elif script == "h2h_read.py":
    rc = int(env.get("FAKE_H2H_RC", "0"))
    if rc == 0:
        Path(f"data/runs/{arg('--name')}-h2h.json").write_text("{}")
    sys.exit(rc)
elif script == "m13_precon_table.py":
    Path(arg("--out-dir"), "ckpt-precon-620a4be5-idnull.pt").write_text("extended")
'''


def driver_box(tmp_path: Path) -> Path:
    """What every driver reads beside its scripts: a run directory, a jar, and the two repositories whose commits
    it names (its own, and the fork's, which is returned)."""
    import subprocess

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
    return forge


def _driver(tmp_path: Path, script: str, env_extra: dict) -> tuple[int, str, str]:
    """A pilot driver with every game, check and read stubbed (FAKE_PY): (exit code, its queue log, the calls)."""
    import hashlib
    import os
    import subprocess

    (tmp_path / "fake.py").write_text(FAKE_PY)
    forge, jar = driver_box(tmp_path), tmp_path / "f.jar"
    for f in ("teacher.pt", "T05.pt", "T025.pt"):
        (tmp_path / f).write_text(f)
    out = tmp_path / "out"
    env = {**os.environ, "PY": f"{sys.executable} {tmp_path / 'fake.py'}", "FAKE_LOG": str(tmp_path / "calls"),
           "REPO": str(tmp_path), "OUT_DIR": str(out), "SHAKE_DIR": str(tmp_path / "shake"), "JAR": str(jar),
           "JAR_SHA": hashlib.sha256(b"jar").hexdigest(), "TEACHER": str(tmp_path / "teacher.pt"),
           "FORGE_DIR": str(forge), **env_extra}
    # the drivers source the lib beside them and cd to REPO: run a copy of the scripts there
    (tmp_path / "scripts").mkdir(exist_ok=True)
    for f in ("v2_lookahead_lib.sh", script):
        (tmp_path / "scripts" / f).write_text((REPO / "scripts" / f).read_text())
    r = subprocess.run(["bash", str(tmp_path / "scripts" / script)], env=env, capture_output=True, text=True)
    log = (out / "queue.log").read_text() if (out / "queue.log").exists() else r.stderr
    calls = (tmp_path / "calls").read_text() if (tmp_path / "calls").exists() else ""
    return r.returncode, log, calls


def _lines(verdict: str, better: str | None, h2h: bool) -> str:
    return json.dumps({"verdict": verdict, "better": better, "h2h": h2h})


def _final(verdict: str, dose: str | None, precon: bool) -> str:
    return json.dumps({"verdict": verdict, "dose": dose, "precon": precon})


def _reads(tmp_path: Path, stages: str, outcomes: str, lines: str, final: str, **extra) -> tuple[int, str, str]:
    return _driver(tmp_path, "v2_lookahead_reads.sh", {"STAGES": stages, "FAKE_OUTCOMES": outcomes,
                                                       "FAKE_LINES": lines, "FAKE_FINAL": final, **extra})


def test_the_reads_play_the_doses_that_went_on_and_take_the_decision_from_decide(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    rc, log, calls = _reads(tmp_path, "ref dose lines h2h precon", f"go T05 {t05};stopped T025 capped, crash",
                            _lines("fail", "T05", False), _final("fail", "T05", False))
    assert rc == 0, log
    assert "lardT05-11" in calls and "lardT025" not in calls and "lard405-12" in calls
    assert "decks --pairs data/runs/d5arm" in calls and "shakedown-check" in calls
    assert "T025: stopped at its shakedown (capped, crash)" in log
    assert "h2h: the better dose reads under" in log and "h2h_read.py" not in calls
    assert "precon: the decision is not a pass" in log and "m13_precon_table" not in calls
    # the decision is recomputed at each stage that acts on it, never read from a stage's own file
    assert calls.count(" decide ") == 3


def test_no_dose_read_plays_no_reference(tmp_path):
    rc, log, calls = _reads(tmp_path, "ref dose lines", "stopped T05 capped;dropped T025 step zero",
                            _lines("no-dose-read", None, False), _final("no-dose-read", None, False))
    assert rc == 0, log
    assert "ref: no dose is read" in log and "lard" not in calls and " paired " not in calls
    assert "T025: dropped at the fit's selection (step zero)" in log


def test_the_head_to_head_and_the_precon_read_on_a_pass(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    extra = {"FAKE_FINAL_H2H": _final("pass", "T05", True)}
    rc, log, calls = _reads(tmp_path, "h2h precon", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                            _lines("pass", "T05", True), _final("pass", "T05", False), **extra)
    assert rc == 0, log
    h2h = next(c for c in calls.splitlines() if "h2h_read.py" in c)
    assert "--games 5000 --games-per-pair 5" in h2h and "--resume --pause-exit 3" in h2h
    assert (tmp_path / "out/h2h-report.json").exists()
    assert "decks --pairs data/runs/m13-precon/pairs.txt --source-dir data/runs/m13-precon/decks" in calls
    assert calls.count("extension-mark") == 2 and "lardpc405-16" in calls and "lardpcT05-16" in calls
    assert " precon --reads" in calls
    # a relaunch reuses each extension only under its record
    rc, log, calls = _reads(tmp_path, "precon", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                            _lines("pass", "T05", True), _final("pass", "T05", True))
    assert rc == 0 and calls.count("extension-check") == 2 and calls.count("extension-mark") == 2, log
    (tmp_path / "out/precon-405/extension.json").unlink()
    rc, log, _ = _reads(tmp_path, "precon", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                        _lines("pass", "T05", True), _final("pass", "T05", True))
    assert rc == 1 and "is not bound to" in log


def test_a_paused_head_to_head_leaves_no_line_five(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    (tmp_path / "out").mkdir()
    (tmp_path / "out/h2h-report.json").write_text("{}")  # an earlier line 5
    rc, log, _ = _reads(tmp_path, "h2h precon", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                        _lines("pass", "T05", True), _final("pass", "T05", False), FAKE_H2H_RC="3")
    assert rc == 3 and "h2h stopped with games to play" in log
    assert not (tmp_path / "out/h2h-report.json").exists()
    assert json.loads((tmp_path / "out/final.json").read_text())["precon"] is False


def test_the_doubling_withdraws_the_decision_and_plays_once(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    oc = f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}"
    rc, log, _ = _reads(tmp_path, "double", oc, _lines("fail", "T05", False), _final("fail", "T05", False), DOUBLE="T05")
    assert rc == 1 and "the lines read fail" in log and not (tmp_path / "out/doubled.json").exists()
    rc, log, _ = _reads(tmp_path, "double", oc, _lines("unclear", "T025", True), _final("unclear", "T025", False),
                        DOUBLE="T05")
    assert rc == 1 and "T025 the better dose" in log and "not eligible" in log
    rc, log, calls = _reads(tmp_path, "ref dose double", oc, _lines("unclear", "T05", True),
                            _final("unclear", "T05", False), DOUBLE="T05", FAKE_FINAL_DOUBLED=_final("pass", "T05", False))
    assert rc == 0, log
    assert "lardT05-14" in calls and "lard405-15" in calls
    assert json.loads((tmp_path / "out/final.json").read_text())["verdict"] == "pass"
    rc, log, _ = _reads(tmp_path, "double", oc, _lines("unclear", "T05", True), _final("unclear", "T05", False),
                        DOUBLE="T025")
    assert rc == 1 and "no second doubling" in log


def test_a_decision_that_does_not_recompute_stands_nowhere(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    (tmp_path / "out").mkdir()
    for f in ("lines.json", "final.json"):
        (tmp_path / "out" / f).write_text("{}")
    rc, log, _ = _reads(tmp_path, "ref dose lines", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                        _lines("pass", "T05", True), _final("pass", "T05", False), FAKE_DECIDE_FAIL="1")
    assert rc == 4 and "did not recompute" in log
    assert not (tmp_path / "out/lines.json").exists() and not (tmp_path / "out/final.json").exists()
    rc, log, _ = _reads(tmp_path, "lines", "", "", "", FAKE_SHAKE_FAIL="1")
    assert rc == 1 and "is not done on these doses" in log
    (tmp_path / "out/STOP").write_text("")
    rc, log, _ = _reads(tmp_path, "lines", f"go T05 {t05};go T025 {tmp_path / 'T025.pt'}",
                        _lines("pass", "T05", True), _final("pass", "T05", False))
    assert rc == 3 and "a STOP stands" in log


def test_the_shakedown_plays_the_fits_doses_and_names_a_dropped_one(tmp_path):
    t05 = str(tmp_path / "T05.pt")
    rc, log, calls = _driver(tmp_path, "v2_lookahead_shakedown.sh",
                             {"FAKE_DOSE_LINES": f"read T05 {t05}\ndropped T025 step zero is the best G"})
    assert rc == 0, log
    assert "decks --pairs" in calls and "--name lash405 " in calls and "--name lashT05 " in calls
    assert "lashT025" not in calls and "--teacher-ckpt" in calls
    assert "T025: dropped at the fit's selection (step zero is the best G): not played" in log
    # every dose dropped: nothing is played, the teacher included
    (tmp_path / "b").mkdir()
    rc, log, calls = _driver(tmp_path / "b", "v2_lookahead_shakedown.sh",
                             {"FAKE_DOSE_LINES": "dropped T05 x\ndropped T025 y"})
    assert rc == 0 and "every dose is dropped" in log and "final_read.py" not in calls


def test_a_scan_mismatch_where_the_natural_choice_was_played_is_counted_and_bounded(tmp_path):
    """A search row whose scan mismatched but whose natural choice was played leaves the game unaffected (the join
    sets the row aside), so verify counts it apart; over 0.1% of the search rows it is a problem."""
    log = tmp_path / "s.log"
    log.write_text(GOOD_LOG)
    rows = [_row(0, 7, "head", 0.1, scan_mis=15, applied="natural")]
    bad, rec = lr.verify_arm(_searched(tmp_path, "nat", rows=rows), True, WANT, [log])
    r = rec["runs"]["nat-s0"]
    assert r["scan_mis_natural"] == 1 and not r.get("scan_mis_nonzero")
    assert any("where the natural choice was played, over 0.1%" in b for b in bad)
    assert not any("where the search acted" in b for b in bad)
    assert lr.SCAN_MIS_NATURAL_MAX * 109_924 > 1  # the generation's one row in 109,924 is inside the bound
