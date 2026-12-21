"""The outcome contract (ADR-0141): one end kind for a game, one score for each seat, from one module."""

import json
import re
from pathlib import Path

import pytest

from anvil.outcome import (
    CAP,
    RULES_DRAW,
    STOP,
    VOID,
    WIN,
    classify,
    classify_end,
    score_difference,
    seat_score,
    tally,
)

REPO = Path(__file__).resolve().parents[1]

WON_0 = {"status": "won", "winner": "Anvil(1)-dc-863946", "draw_clock": False, "cap": None}
WON_1 = {"status": "won", "winner": "Heur(2)-dc-864920", "draw_clock": False, "cap": None}
DRAWN = {"status": "draw", "winner": None, "draw_clock": False, "cap": None}
TURN = {"status": "draw", "winner": None, "draw_clock": False, "cap": "turn"}
WINDOWS = {"status": "draw", "winner": None, "draw_clock": False, "cap": "windows"}
LOOP = {"status": "draw", "winner": None, "cap": "loop:chooseCardsForConvokeOrImprovise"}
CLOCK = {"status": "draw", "winner": None, "draw_clock": True, "cap": None}
CRASH = {"status": "crash_or_hang:StackOverflowError", "winner": None, "cap": None}
YIELD = {"status": "yield_clock", "winner": None, "draw_clock": True}


def test_a_win_scores_one_for_the_winner_and_zero_for_the_other_seat():
    assert (
        classify(WON_0).kind == WIN
        and classify(WON_0).winner == 0
        and classify(WON_0).scores == (1.0, 0.0)
    )
    assert classify(WON_1).winner == 1 and classify(WON_1).scores == (0.0, 1.0)
    assert seat_score(WON_1, 1) == 1.0 and seat_score(WON_1, 0) == 0.0


def test_a_rules_draw_scores_a_half_for_each_seat():
    assert classify(DRAWN).kind == RULES_DRAW and classify(DRAWN).scores == (0.5, 0.5)


@pytest.mark.parametrize("row, reason", [(TURN, "turn"), (WINDOWS, "windows"), (LOOP, "loop")])
def test_a_count_cap_scores_zero_for_every_seat(row, reason):
    o = classify(row)
    assert o.kind == CAP and o.scores == (0.0, 0.0) and o.cause.split(":")[0] == reason
    assert (
        o.scores is not None and sum(o.scores) == 0.0
    )  # the seats' scores do not sum to one at a cap


def test_a_cap_the_heuristics_payability_probes_made_is_void_and_keeps_its_reason():
    """ADR-0147: no player chose a cap whose streak was only the heuristic's probes."""
    probe = "loop:probe:canPlayAndPayFor"
    o = classify({"status": "draw", "winner": None, "cap": probe})
    assert o.kind == VOID and o.cause == probe and not o.scored
    end = {"cause": "cap", "reason": probe, "loop": {"cb": "canPlayAndPayFor", "streak": 256}}
    assert classify_end(end) == o
    # any other loop cap stays a cap that scores 0
    other = classify_end({"cause": "cap", "reason": "loop:chooseNumber"})
    assert other.kind == CAP and other.scores == (0.0, 0.0)


@pytest.mark.parametrize(
    "row, cause",
    [
        (CLOCK, "clock"),
        (CRASH, "crash_or_hang:StackOverflowError"),
        (YIELD, "yield_clock"),
        ({"status": "no_outcome"}, "no_outcome"),
        ({"status": "drill_skip"}, "drill_skip"),
        (None, "no_record"),
        ({}, "no_record"),
        ({"winner": "Anvil(1)-x"}, "no_status"),
        ({"status": "won", "winner": None}, "winner_unreadable"),
        ({"status": "won", "winner": "Anvil(3)-x"}, "winner_unreadable"),
        ({"status": "draw", "winner": "Anvil(1)-x"}, "draw_with_winner"),
        ({"status": "draw", "cap": "mystery"}, "unknown_cap:mystery"),
        ({"status": "draw", "cap": True}, "unknown_cap"),
    ],
)
def test_everything_else_is_void_with_its_cause_and_has_no_score(row, cause):
    o = classify(row)
    assert o.kind == VOID and o.cause == cause and o.scores is None
    assert seat_score(row, 0) is None and score_difference(row, 0) is None


def test_precedence():
    # a void cause wins over a cap: the row cannot say which came first
    assert classify(dict(TURN, draw_clock=True)).kind == VOID
    # a cap wins over the survivors the engine marks as winners
    assert classify(dict(WON_0, cap="windows")).kind == CAP
    # a clock that fired after the game was won changes nothing
    assert classify(dict(WON_0, draw_clock=True)).kind == WIN


@pytest.mark.parametrize("cap", ["leaf", "search_void"])
def test_a_stop_on_a_copy_is_not_a_cap_and_has_no_score(cap):
    o = classify({"status": "draw", "winner": None, "cap": cap})
    assert o.kind == STOP and o.cause == cap and o.scores is None


def test_a_comparison_is_a_difference_of_scores():
    assert [score_difference(g, 0) for g in (WON_0, WON_1, DRAWN, TURN)] == [1.0, -1.0, 0.0, 0.0]
    # the head to head's share, half of one plus the mean difference, puts a cap and a rules draw at a half
    rows = [WON_0, WON_0, WON_1, TURN, CRASH]
    d = [x for x in (score_difference(g, 0) for g in rows) if x is not None]
    assert (1 + sum(d) / len(d)) / 2 == 0.625


def test_tally_counts_every_game_by_kind_reason_and_cause():
    t = tally([WON_0, WON_1, DRAWN, TURN, WINDOWS, LOOP, CLOCK, CRASH, YIELD, None])
    assert t["games"] == 10 and t["scored"] == 6
    assert t["kinds"] == {WIN: 2, RULES_DRAW: 1, CAP: 3, VOID: 4, STOP: 0}
    assert t["caps"] == {"loop": 1, "turn": 1, "windows": 1}
    assert t["voids"] == {"clock": 1, "crash_or_hang": 1, "no_record": 1, "yield_clock": 1}


def test_real_rows_round_trip_through_json():
    line = json.dumps(
        {
            "i": 414,
            "status": "draw",
            "winner": None,
            "turns": 10,
            "draw_clock": False,
            "cap": "windows",
        }
    )
    assert classify(json.loads(line)).kind == CAP


# The files that interpreted a game's outcome fields before `anvil.outcome` existed (ADR-0141, point 8). Each
# keeps the convention it had, by the ADR's table; the ones that only reproduce M13's figures stay frozen, and
# the ones v2 keeps move to the module at v2's boundary and leave this list. A file may leave the list. A new
# file that interprets a game's end is not added here: it calls `anvil.outcome`.
LEGACY_READERS = frozenset(
    {
        "anvil/ante/certify.py",
        "anvil/ante/ledger.py",
        "anvil/bridge/featurize.py",
        "anvil/bridge/harness/orchestrator.py",
        "anvil/evals/battery.py",
        "anvil/evals/d8_report.py",
        "anvil/evals/game_score.py",
        "anvil/policy/model.py",
        "anvil/store/castplan.py",
        "anvil/store/trajectories.py",
        "anvil/training/dataset.py",
        "anvil/training/diagnose_value.py",
        "anvil/training/finetune_value.py",
        "anvil/training/lookahead_join.py",
        "anvil/training/qhead.py",
        "anvil/training/rl.py",
        "anvil/training/selfplay.py",
        "anvil/training/surface_distill.py",
        "anvil/training/train.py",
        "anvil/training/value_pretrain.py",
        "scripts/ante_remeasure.py",
        "scripts/arm_close_report.py",
        "scripts/arms_report.py",
        "scripts/baseline_reads.py",
        "scripts/bench_generation.py",
        "scripts/bench_labeler.py",
        "scripts/build0_smoke_read.py",
        "scripts/build2_read.py",
        "scripts/choice_read.py",
        "scripts/critic_lookahead_read.py",
        "scripts/critic_temperature.py",
        "scripts/early_doom.py",
        "scripts/h2h_read.py",
        "scripts/lookahead_reads.py",
        "scripts/m13_mc_report.py",
        "scripts/m13_precon_report.py",
        "scripts/m13_queue_pair.py",
        "scripts/m13_resume_proof.py",
        "scripts/migration_read.py",
        "scripts/paired_divergence.py",
        "scripts/payment_ceiling.py",
        "scripts/payment_certify.py",
        "scripts/precon_deck_analysis.py",
        "scripts/precon_strength_report.py",
        "scripts/sched_label_retest.py",
        "scripts/sched_paired_read.py",
        "scripts/sched_pins.py",
        "scripts/schedule_explore.py",
        "scripts/schedule_read.py",
        "scripts/search_wall_cost.py",
        "scripts/tape_replay.py",
    }
)
_FIELD = re.compile(r"""["'](won|draw_clock|yield_clock|winner)["']""")


def test_no_new_file_interprets_a_games_end():
    readers = set()
    for top in ("anvil", "scripts"):
        for path in (REPO / top).rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if rel != "anvil/outcome.py" and _FIELD.search(path.read_text()):
                readers.add(rel)
    new = sorted(readers - LEGACY_READERS)
    assert not new, (
        f"these files read a game's end fields; score a game through anvil.outcome instead: {new}"
    )
