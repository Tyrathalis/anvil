"""The undo point's report reads where the aimed refusals landed (interface version 6, point 13; O-192).

The proof's `at` lines are written by the fork's `V2Controller.Proof.landing`, whose keys the fork test
`V2AimedRefusalTest.theProofsRecordNamesWhereARefusalLanded` holds. These tests hold the report's reading of
them: a refusal counts toward an aimed kind's bar only where it followed the answer to an ask of that kind.
"""

from __future__ import annotations

import importlib.util
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("b1_ctl_proof_report", ROOT / "scripts" / "b1_ctl_proof_report.py")
assert spec and spec.loader
R = importlib.util.module_from_spec(spec)
sys.modules["b1_ctl_proof_report"] = R
spec.loader.exec_module(R)

COST = "getCostDecisionMaker(Player,SpellAbility,boolean,String)"
PAY = "payManaCost(ManaCost,CostPartMana,SpellAbility,String,ManaConversionMatrix,boolean)"


def test_the_cost_decisions_callback_is_one_the_model_answers():
    assert COST in R.asked_callbacks()
    assert PAY in R.asked_callbacks()


def test_a_cost_part_reads_a_cancel():
    """The seat's cost part is declined at its step, so an arm aimed at it owes cancels as well as throws."""
    assert "getCostDecisionMaker" in R.CANCELLABLE


def test_landings_are_counted_by_what_they_followed():
    at = Counter({
        f"throw {COST}": 40, f"cancel {COST}": 38,
        f"after {COST}": 37, "landed at the action's end": 30, "landed at cost:CostPartMana": 7,
        f"cancel after {COST}": 35,
        f"no ask before throw {COST}": 3, f"no ask before cancel {COST}": 3,
        "throw chooseSingleEntity(x)": 9, "depth 1": 87,
    })
    mine, mixed, landed = R.at_model_asks(at, Counter())
    assert mine == Counter({COST: 78})
    assert not mixed
    assert landed["throw"] == Counter({COST: 37})
    assert landed["cancel"] == Counter({COST: 35})
    assert landed["none"] == Counter({COST: 6})


def test_a_callback_the_heuristic_also_answered_counts_for_neither():
    at = Counter({f"throw {PAY}": 5, f"after {PAY}": 5})
    mine, mixed, landed = R.at_model_asks(at, Counter({PAY: 2}))
    assert not mine and mixed == Counter({PAY: 5})
    assert not landed["throw"]


def test_an_aimed_arm_passes_on_refusals_after_the_answer():
    at = Counter({f"throw {COST}": 30, f"cancel {COST}": 30, f"after {COST}": 28, f"cancel after {COST}": 27,
                  f"no ask before throw {COST}": 2, f"no ask before cancel {COST}": 3})
    mine, _, landed = R.at_model_asks(at, Counter())
    lines, bad = R.read_kinds(mine, landed, {"getCostDecisionMaker"}, 50)
    assert not bad, bad
    assert len(lines) == 2 and "28 throws" in lines[1] and "27 cancels" in lines[1] and "5 at a step" in lines[1]


def test_refusals_that_followed_no_ask_do_not_meet_the_bar():
    """The defect of 12-21: a cancel returned before any ask was written. Sixty planned and none after an answer
    is a miss, whatever was planned."""
    at = Counter({f"throw {COST}": 30, f"cancel {COST}": 30,
                  f"no ask before throw {COST}": 30, f"no ask before cancel {COST}": 30})
    mine, _, landed = R.at_model_asks(at, Counter())
    _, bad = R.read_kinds(mine, landed, {"getCostDecisionMaker"}, 50)
    assert any("0 refusals landed after the answer" in b for b in bad), bad


def test_an_aimed_arm_with_no_cancel_after_an_answer_misses():
    """The other defect of 12-21: the proof's name met only the ask, where no cancel is read, so every plan was
    a throw. Throws alone past the floor still miss where the kind's step reads a cancel."""
    at = Counter({f"throw {COST}": 78, f"after {COST}": 78})
    mine, _, landed = R.at_model_asks(at, Counter())
    _, bad = R.read_kinds(mine, landed, {"getCostDecisionMaker"}, 50)
    assert bad == ["inject: 78 throws and 0 cancels landed after the answer to an ask of a cost part, and the bar "
                   "needs one of each"]


def test_an_arm_by_depth_is_read_for_every_kind_and_barred_on_the_plans_alone():
    at = Counter({f"throw {COST}": 2, f"throw {PAY}": 3})
    mine, _, landed = R.at_model_asks(at, Counter())
    lines, bad = R.read_kinds(mine, landed, set(), 1)
    assert len(lines) == 6
    assert bad == ["inject: 0 injections were planned at an ask of a target, and the bar needs 1"]
