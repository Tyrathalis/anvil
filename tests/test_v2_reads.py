"""v2's reads keep score through `anvil.outcome` (`O-093`, `O-078`)."""

from __future__ import annotations

import math

import pytest

from anvil import outcome
from anvil.v2 import reads, store

END_WON = {"k": "end", "cause": "win"}


def game(g: int, seed: int, decks: tuple[str, str], model_seat: int | None, end: dict | None) -> reads.GameEnd:
    players = [{"deck": d, "ans": "model" if i == model_seat else "stock", "ckpt": None}
               for i, d in enumerate(decks)]
    recs = [{"k": "game", "sv": 4, "iv": 4, "g": g, "seed": seed, "players": players}]
    if end is not None:
        recs.append(end)
    return reads.game_end(store.Frame("r", "w", g, recs))


def won(seat: int) -> dict:
    return {**END_WON, "winner": seat}


def test_a_game_is_scored_by_its_end_record_through_the_outcome_module():
    g = game(0, 1, ("a", "b"), 0, won(0))
    assert g.outcome == outcome.classify_end(won(0)) and g.outcome.scores == (1.0, 0.0)
    assert g.matchup == ("a", "b") == game(1, 1, ("b", "a"), 0, won(0)).matchup
    assert game(2, 1, ("a", "b"), 0, None).outcome.kind == outcome.VOID


def test_the_report_prints_games_by_kind_caps_by_reason_and_voids_by_cause():
    games = [game(0, 1, ("a", "b"), 0, won(0)), game(1, 2, ("a", "b"), 1, won(0)),
             game(2, 3, ("a", "c"), 0, {"k": "end", "cause": "cap", "reason": "turn"}),
             game(3, 4, ("a", "c"), 0, {"k": "end", "cause": "rules_draw"}),
             game(4, 5, ("a", "c"), 0, None),
             game(5, 6, ("a", "c"), None, won(1))]
    s = reads.seat_scores(games, "model")
    assert s["tally"]["games"] == 6 and s["tally"]["scored"] == 5
    assert s["tally"]["kinds"] == {"win": 3, "rules_draw": 1, "cap": 1, "void": 1, "stop": 0}
    assert s["tally"]["caps"] == {"turn": 1} and s["tally"]["voids"] == {"no_record": 1}
    # a cap scores nothing for either seat, a rules draw a half, a void is not in the figure
    assert s["n"] == 4 and s["mean"] == pytest.approx((1.0 + 0.0 + 0.0 + 0.5) / 4)
    assert s["no_single_seat"] == 1 and s["matchups"] == 2


def test_the_clustered_error_is_the_sandwich_over_matchups():
    values = [1.0, 1.0, 0.0, 0.0, 1.0, 0.0]
    clusters = ["x", "x", "y", "y", "z", "z"]
    mean = 0.5
    sums = [1.0, -1.0, 0.0]
    want = math.sqrt(3 / 2 * sum(s * s for s in sums)) / 6
    assert reads.clustered_se(values, clusters) == pytest.approx(want)
    assert reads.standard_error(values) == pytest.approx(math.sqrt(sum((v - mean) ** 2 for v in values) / 5 / 6))
    assert math.isnan(reads.clustered_se(values, ["x"] * 6))
    # games that move together within a matchup are fewer draws than they look
    assert reads.clustered_se(values, clusters) > reads.standard_error(values)


def test_a_paired_read_joins_on_seed_decks_and_seat_and_leaves_out_what_one_run_voided():
    a = [game(0, 1, ("a", "b"), 0, won(0)), game(1, 2, ("a", "b"), 0, won(0)),
         game(2, 3, ("a", "c"), 1, won(1)), game(3, 4, ("a", "c"), 0, None),
         game(4, 9, ("a", "c"), 0, won(0))]
    b = [game(7, 2, ("a", "b"), 0, won(1)), game(8, 1, ("a", "b"), 0, won(0)),
         game(9, 3, ("a", "c"), 1, {"k": "end", "cause": "cap", "reason": "turn"}),
         game(10, 4, ("a", "c"), 0, won(0)), game(11, 3, ("a", "c"), 0, won(0))]
    p = reads.paired(a, b, "model")
    assert p["joined"] == 4 and p["n"] == 3 and p["unscored_in"] == {"a": 1}
    assert p["only_a"] == 1 and p["only_b"] == 1
    assert p["mean"] == pytest.approx((0.0 + 1.0 + 1.0) / 3)          # seeds 1, 2 and 3
    assert p["matchups"] == 2 and p["tally_b"]["caps"] == {"turn": 1}
    with pytest.raises(ValueError, match="share the pairing key"):
        reads.paired(a + [game(5, 1, ("a", "b"), 0, won(1))], b, "model")
