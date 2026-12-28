"""v2's reads keep score through `anvil.outcome` (`O-093`, `O-078`)."""

from __future__ import annotations

import math

import pytest

from anvil import outcome
from anvil.v2 import contract as C
from anvil.v2 import reads, store

END_WON = {"k": "end", "cause": "win"}


def game(g: int, seed: int, decks: tuple[str, str], model_seat: int | None, end: dict | None) -> reads.GameEnd:
    players = [{"deck": d, "ans": "model" if i == model_seat else "stock", "ckpt": None}
               for i, d in enumerate(decks)]
    recs = [{"k": "game", "sv": C.STORE_SCHEMA, "iv": C.INTERFACE_VERSION, "g": g, "seed": seed, "players": players}]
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


# --- faults, old-bridge references, the restatement and the split ------------------------------------

from tests import _v2_runs as R  # noqa: E402


def test_a_games_faults_are_read_from_its_end_record_and_counted():
    faults = [{"cb": "x()", "why": "unfit", "n": 2}, {"cb": "y()", "why": "memory", "n": 1},
              {"cb": "z()", "why": "unfit", "n": 1}]
    g = game(0, 1, ("a", "b"), 0, {**won(0), "faults": faults})
    assert g.faults == (("memory", 1),) and g.faulted == 1
    assert g.handed == (("x()", 2), ("z()", 1)), "an ask of a task the fit record withholds is a handover"
    t = reads.tally([g, game(1, 2, ("a", "b"), 0, won(1))])
    assert t["faulted_games"] == 1 and t["faults"] == {"memory": 1}
    assert t["handed_games"] == 1 and t["handed"] == {"x()": 2, "z()": 1}


def test_a_game_with_an_ask_handed_to_the_heuristic_is_not_restated_as_lost():
    def one(why):
        a = [game(0, 1, ("a", "b"), 0, {**won(0), "faults": [{"cb": "x()", "why": why, "n": 1}]}),
             game(1, 2, ("a", "b"), 0, won(0))]
        b = [game(0, 1, ("a", "b"), 0, won(1)), game(1, 2, ("a", "b"), 0, won(1))]
        return reads.paired(a, b, "model")["restated"]
    assert one("unfit")["mean"] == 1.0 and not one("unfit")["counted_against"]
    assert one("memory")["mean"] == 0.5 and one("memory")["counted_against"] == {"a_faulted": 1}


def test_a_run_is_read_from_its_frames_or_from_its_rows_by_one_module(tmp_path):
    """The same four games as frames and as an old-bridge run's rows: the
    same outcomes, decks, seats and identity, so either side of a read can
    be either."""
    decks = ("dc-1", "dc-2")
    frames = R.write_frames(tmp_path / "frames", [
        [R.header(0, 11, decks, 0), R.end("win", 0)],
        [R.header(1, 12, decks, 0), R.end("win", 1)],
        [R.header(2, 13, decks, 0), R.end("cap", reason="turn")],
        [R.header(3, 14, decks, 0)],                                     # no end record
    ])
    rows = R.write_rows(tmp_path / "rows", [
        R.row(0, 11, decks, 0), R.row(1, 12, decks, 1),
        R.row(2, 13, decks, None, status="draw", cap="turn"),
        R.row(3, 14, decks, None, status="crash"),
    ])
    assert reads.has_frames(frames) and not reads.has_frames(rows)
    a, b = list(reads.run_ends(frames)), list(reads.run_ends(rows))
    assert [g.outcome.kind for g in a] == [g.outcome.kind for g in b] == ["win", "win", "cap", "void"]
    assert [g.outcome.scores for g in a] == [g.outcome.scores for g in b]
    assert all(x.decks == y.decks == decks and x.answerers == y.answerers == ("model", "stock") and x.seed == y.seed
               for x, y in zip(a, b))
    assert reads.identity(a) == reads.identity(b) == {"fork_commit": [R.FORK], "pool": ["cf2ca6ba"],
                                                      "fmt": ["Commander"]}
    assert a[3].outcome.cause == "no_record" and b[3].outcome.cause == "crash"
    p = reads.paired(a, b, "model")
    assert p["n"] == 3 and p["mean"] == 0.0 and p["unscored_in"] == {"both": 1}
    # a run that bridged both seats has no model seat, and a source is frames or rows
    both = R.write_rows(tmp_path / "both", [R.row(0, 11, decks, 0)], bridged="2")
    assert next(reads.run_ends(both)).answerers == ("stock", "stock")
    with pytest.raises(ValueError, match="frames or rows"):
        reads.run_ends(rows, "guess")


def test_a_paired_read_is_restated_with_every_lost_game_against_the_first_side():
    faulted = {**won(0), "faults": [{"cb": "x()", "why": "memory", "n": 1}]}
    a = [game(0, 1, ("a", "b"), 0, won(0)),            # won; b lost: +1
         game(1, 2, ("a", "b"), 0, faulted),           # won with a fault: counted as 0 against b's win: -1
         game(2, 3, ("a", "b"), 0, None),              # void: 0 against b's 0: 0
         game(3, 4, ("a", "b"), 0, won(0)),            # b is void: b scores 1: 0
         game(4, 5, ("a", "b"), 0, won(0))]            # b never played it: b scores 1: 0
    b = [game(0, 1, ("a", "b"), 0, won(1)), game(1, 2, ("a", "b"), 0, won(0)),
         game(2, 3, ("a", "b"), 0, won(1)), game(3, 4, ("a", "b"), 0, None),
         game(5, 6, ("a", "b"), 0, won(1))]            # a never played it: a scores 0 against b's 0: 0
    p = reads.paired(a, b, "model")
    # the figure: seeds 1 and 2, the fault's game scored as it was played
    assert p["n"] == 2 and p["mean"] == pytest.approx(0.5) and p["unscored_in"] == {"a": 1, "b": 1}
    r = p["restated"]
    assert r["n"] == 6 and r["mean"] == pytest.approx((1 - 1 + 0 + 0 + 0 + 0) / 6)
    assert r["counted_against"] == {"a_faulted": 1, "a_missing": 1, "a_unscored": 1, "b_missing": 1, "b_unscored": 1}
    worst, clusters, keys = reads.restated_rows(a, b, "model")
    assert sorted(worst) == [-1.0, 0.0, 0.0, 0.0, 0.0, 1.0] and set(clusters) == {("a", "b")}
    assert len(set(keys)) == 6 and all(k[1] == ("a", "b") for k in keys)
    # with nothing lost the restatement is the figure
    clean = reads.paired(a[:1], b[:1], "model")
    assert clean["restated"]["mean"] == clean["mean"] and clean["restated"]["counted_against"] == {}
    assert math.isnan(reads.t_of(clean)) and reads.t_of({"mean": 0.02, "se": 0.01}) == pytest.approx(2.0)


def test_the_split_groups_a_game_by_the_read_seats_deck_and_shares_seeds_across_runs():
    def fit(wins: dict[int, int]) -> list[reads.GameEnd]:
        return [game(i, seed, ("a", "b") if seed % 2 else ("c", "d"), seed % 2, won(w))
                for i, (seed, w) in enumerate(sorted(wins.items()))]

    one = fit({1: 1, 2: 0, 3: 0, 4: 1, 5: 1, 6: 0})
    two = fit({1: 1, 2: 0, 3: 1, 4: 0, 5: 0, 6: 0})
    rows = {name: reads.seat_rows(g, "model")[0] for name, g in (("one", one), ("two", two))}
    s = reads.variance_split(rows)
    # odd seeds seat the model second with deck b, even seeds first with deck c
    assert s["unit"] == "deck" and s["decks"] == 2 and s["runs"] == 2 and s["seeds"] == 6
    assert s["pairs"]["other_run_same_seed"] == 6
    assert reads.variance_split(rows, "matchup")["decks"] == 2
    assert reads.deck_unit(one[0], 1, "opponent") == ("a",) and reads.deck_unit(one[0], 1, "deck") == "b"
    # one run shares no seed with another, so the split has no seed source
    alone = reads.variance_split({"one": rows["one"]})
    assert alone["seeds"] is None and alone["components"]["seed"] is None
    pooled = reads.pooled(rows)
    assert pooled["n"] == 12 and set(pooled["by_run"]) == {"one", "two"} and pooled["split"]["runs"] == 2
    with pytest.raises(ValueError, match="matchup, deck or opponent"):
        reads.deck_unit(one[0], 0, "pile")


def test_the_restatement_is_the_worst_mean_over_every_key_and_no_bound_on_the_plain_figure():
    """A key the arm lost restates at the arm's 0 against the reference's real
    score. Where the reference lost that game the key restates at 0, so a
    plain figure below zero restates higher (the Opus review of 12-17,
    finding 2): a rule that the arm is below is registered on the plain figure."""
    a = [game(i, i, ("a", "b"), 0, won(1)) for i in range(4)] + [game(4 + i, 4 + i, ("a", "b"), 0, None) for i in range(4)]
    b = [game(i, i, ("a", "b"), 0, won(0)) for i in range(4)] + [game(4 + i, 4 + i, ("a", "b"), 0, won(1)) for i in range(4)]
    p = reads.paired(a, b, "model")
    assert p["mean"] == -1.0 and p["restated"]["mean"] == -0.5
    assert p["restated"]["counted_against"] == {"a_unscored": 4}
    # a game of the reference a fault answered in is the reference's win, and one void on both sides is counted once
    fault = {**won(1), "faults": [{"why": "model_error", "n": 1}]}
    a = [game(0, 0, ("a", "b"), 0, won(0)), game(1, 1, ("a", "b"), 0, None)]
    b = [game(0, 0, ("a", "b"), 0, fault), game(1, 1, ("a", "b"), 0, None)]
    p = reads.paired(a, b, "model")
    assert p["n"] == 1 and p["mean"] == 1.0 and p["unscored_in"] == {"both": 1}
    assert p["restated"]["counted_against"] == {"a_unscored": 1, "b_faulted": 1, "b_unscored": 1}
    assert p["restated"]["mean"] == pytest.approx((0.0 + -1.0) / 2)


def test_fits_paired_with_one_reference_are_not_independent_rows():
    """Five fits against one reference share the reference's game on every
    key, so the per-row error is short by sqrt(3). The figure's error takes a
    key as one draw (the Opus review of 12-17, finding 1)."""
    import random

    rng = random.Random(5)
    fits, keys_n, means, ses, rows_ses = 5, 400, [], [], []
    pairs: dict = {}
    for _ in range(60):
        ref = [game(i, i, ("a", "b"), 0, won(int(rng.random() < 0.5))) for i in range(keys_n)]
        pairs = {}
        for f in range(fits):
            arm = [game(i, i, ("a", "b"), 0, won(int(rng.random() < 0.5))) for i in range(keys_n)]
            pairs[f"fit{f}"], _ = reads.paired_rows(arm, ref, "model")
        fig = reads.pooled(pairs)
        means.append(fig["mean"])
        ses.append(fig["se"])
        rows_ses.append(fig["se_rows"])
    spread = math.sqrt(sum(m * m for m in means) / len(means))          # the true mean is zero
    assert sum(ses) / len(ses) == pytest.approx(spread, rel=0.25)
    assert sum(rows_ses) / len(rows_ses) == pytest.approx(spread / math.sqrt(3), rel=0.25)
    # one fit has no key twice, and its error is the plain one
    one = reads.pooled({"fit0": pairs["fit0"]})
    assert "se_rows" not in one and one["se"] == reads.standard_error([v for v, _, _ in pairs["fit0"]])


def test_the_error_with_the_decks_as_a_sample_counts_a_deck_on_both_sides_of_the_table():
    """Every ordered pair of decks plays, and a deck's strength helps the seat
    that plays it and hurts the seat that faces it, so the strengths cancel in
    the mean. Clustering on the read seat's deck calls that mean several times
    less certain than it is; the dyadic error does not (finding 6)."""
    import random

    rng = random.Random(7)
    decks = [f"d{i}" for i in range(12)]
    means, dyadic, own = [], [], []
    for _ in range(150):
        strength = {d: rng.gauss(0, 0.25) for d in decks}
        values, pairs_, owners = [], [], []
        for x in decks:
            for y in decks:
                if x != y:
                    for _g in range(2):
                        values.append(float(rng.random() < min(1.0, max(0.0, 0.5 + strength[x] - strength[y]))))
                        pairs_.append((x, y))
                        owners.append(x)
        means.append(sum(values) / len(values))
        dyadic.append(reads.dyadic_se(values, pairs_))
        own.append(reads.clustered_se(values, owners))
    centre = sum(means) / len(means)
    spread = math.sqrt(sum((m - centre) ** 2 for m in means) / (len(means) - 1))
    got = [d for d in dyadic if not math.isnan(d)]
    assert len(got) > 100 and sum(got) / len(got) == pytest.approx(spread, rel=0.35)
    assert sum(own) / len(own) > 2.5 * spread
    assert math.isnan(reads.dyadic_se([1.0, 0.0], [("a", "b"), ("a", "b")]))


def test_a_run_with_nothing_to_read_is_refused_and_not_read_as_no_games(tmp_path):
    from tests import _v2_runs as R

    rows = R.write_rows(tmp_path / "rows", [R.row(0, 1, ("a", "b"), 0)])
    with pytest.raises(ValueError, match="no v2 frame"):
        list(reads.run_ends(rows, "frames"))
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="neither v2 frames nor"):
        list(reads.run_ends(tmp_path / "empty"))
