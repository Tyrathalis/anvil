"""The scorer pilot's drift instrument (anvil.training.scorer_drift; registry O-084) and the
evaluation path that feeds it."""

from __future__ import annotations

import json
import math

import pytest
import torch

from anvil.policy.model import AnvilNet
from anvil.policy.scorer import ScorerNet
from anvil.training import scorer_distill
from anvil.training.dataset import cand_keys, collate
from anvil.training.scorer_drift import (
    difference,
    format_summary,
    game_rows,
    priority_windows,
    ratio,
    summarize_drift,
)
from anvil.training.scorer_loss import _served_number, _teacher_served_number, distill_loss
from tests._tiny import example
from tests.test_scorer_net import _net

A, B = (7, "cast a"), (9, "cast b")


def _w(s, turn, tt, st, lab, t_play=None, l_play=None, store=0, g=0, p=0, mp=0.5, ml=2.0, kl=0.1, merged=False):
    return (store, g, p, s, turn, tt, st, lab, t_play, l_play, mp, ml, kl, merged)


def test_a_play_asked_again_is_counted_once():
    # The teacher wants play A at three windows of turn 2 and the stored game passes each time (the
    # student's own game: it passes too). Turn 3: asked again, and this time the game makes it.
    # Turn 4: the teacher wants A once more after it was made (an ability used again), and B.
    ws = [
        _w(1, 2, 1, 0, 0, A),
        _w(2, 2, 1, 0, 0, A),
        _w(3, 2, 1, 0, 0, A),
        _w(4, 2, 0, 0, 0),  # both pass
        _w(5, 3, 1, 1, 1, A, A),  # asked again and made
        _w(6, 4, 2, 2, 2, A, A),  # wanted again after it was made: not a repeat of a refusal
        _w(7, 4, 1, 2, 2, B, A),  # both act, on different plays
        _w(8, 4, 0, 1, 1, None, B),  # the teacher passes and the student acts
    ]
    (r,) = game_rows(reversed(ws))  # the order windows arrive in does not matter
    assert (r["n"], r["t_act"], r["t_pass"]) == (8, 6, 2)
    assert [r[k] for k in ("both_pass", "t_act_s_pass", "t_pass_s_act", "act_same", "act_other")] == [1, 3, 1, 2, 1]
    # by game: A once (its first window, a miss) and B once (a miss)
    assert r["first_game"] == {"n": 2, "same": 0, "s_pass": 1}
    # by turn: A in turns 2, 3 and 4, and B in turn 4
    assert r["first_turn"] == {"n": 4, "same": 2, "s_pass": 1}
    # by ask: windows 2, 3 and 5 repeat the refusal of window 1; window 6 follows the play being made
    assert r["first_ask"] == {"n": 3, "same": 1, "s_pass": 1}
    assert r["first_diff"] == {"i": 0, "s": 1, "turn": 2, "kind": "t_act_s_pass"}
    assert math.isclose(r["kl"], 0.8) and math.isclose(r["kl_act"], 0.6)


def test_a_stored_pick_that_is_not_the_teachers_leaves_the_play_unmade_and_seats_are_apart():
    ws = [
        _w(1, 1, 1, 1, 2, A, B),  # the game made B; the teacher wanted A and the student agrees
        _w(2, 1, 1, 1, 0, A),  # A again: a repeat by every rule
        _w(1, 1, 1, 0, 0, A, p=1),  # the other seat's A is its own play
    ]
    r0, r1 = game_rows(ws)
    assert (r0["seat"], r1["seat"]) == (0, 1)
    assert r0["first_ask"]["n"] == r0["first_game"]["n"] == r0["first_turn"]["n"] == 1
    assert r0["act_same"] == 2 and r1["first_game"] == {"n": 1, "same": 0, "s_pass": 1}


def _one_repeatable_disagreement(own: bool) -> list[tuple]:
    """Ten one-shot plays the student agrees on and one repeatable ability it refuses, wanted on
    each of ten turns: the same student and the same teacher picks on a game the student played
    (`own`: the stored pick is the student's) and on one the teacher played (the stored pick is the
    teacher's, so the ability is made every turn)."""
    ws, s = [], 0
    ability = (99, "use")
    for turn in range(10):
        s += 1
        ws.append(_w(s, turn, 1, 1, 1, (turn, "cast"), (turn, "cast")))
        s += 1
        ws.append(_w(s, turn, 2, 0, 0 if own else 2, ability, None if own else ability))
    return ws


def test_first_game_does_not_move_with_who_played_the_game_and_first_ask_does():
    own = summarize_drift(game_rows(_one_repeatable_disagreement(True)))
    teacher = summarize_drift(game_rows(_one_repeatable_disagreement(False)))
    assert own["lead"] == "agree_first_game"
    for name, want in (("agree_first_game", 10 / 11), ("agree_first_turn", 0.5), ("agree_teacher_acts", 0.5)):
        assert math.isclose(own["rates"][name]["rate"], want) and math.isclose(teacher["rates"][name]["rate"], want)
    # the refusal is counted once where the student played and every turn where the teacher did:
    # a difference of 0.41 between two readings of one student, which is why it is kept apart
    assert "agree_first_ask" not in own["rates"]
    assert math.isclose(own["within_store"]["agree_first_ask"]["rate"], 10 / 11)
    assert math.isclose(teacher["within_store"]["agree_first_ask"]["rate"], 0.5)


def test_a_vetoed_pick_and_an_unmatched_pick_are_not_made():
    ws = [
        _w(1, 1, 1, 1, 0, A),  # the student picked A and the engine refused it: the record reads pass
        _w(2, 1, 1, 1, 0, A),  # asked again
        _w(3, 2, 1, 1, -1, A),  # made, but the loader could not match the stored pick
        _w(4, 2, 1, 1, 1, A, A),
    ]
    (r,) = game_rows(ws)
    assert r["first_ask"]["n"] == 1 and r["first_game"]["n"] == 1 and r["first_turn"]["n"] == 2
    assert r["stored_unmatched"] == 1 and r["act_same"] == 4
    assert summarize_drift([r])["stored_unmatched"] == 1


def test_a_candidate_that_stands_for_two_entities_names_the_first_and_is_counted():
    opts = [{"e": 37, "sa": "{T}: Add {U}."}, {"e": 50, "sa": "Cast (X=2)"}, {"e": 38, "sa": "{T}: Add {U}."}]
    keys = cand_keys(opts, [[], [0, 2], [1]])  # the loader folded entities 37 and 38 into one candidate
    assert keys == [None, [37, "{T}: Add {U}.", 2], [50, "Cast", 1]]
    ex = _prio(1, 3, 1)
    ex["meta_cand_keys"] = keys
    batch = scorer_distill.collate_ids([ex])
    t = torch.tensor([[0.0, 2.0, 1.0]])
    (w,) = priority_windows(t, t, batch, batch)
    assert w[8] == (37, "{T}: Add {U}.") and w[13] is True
    (r,) = game_rows([w])
    assert r["t_pick_merged"] == 1 and summarize_drift([r])["teacher_pick_merged"] == 1
    # when entity 37 leaves, the same candidate comes back under 38: a new play to every count
    (r2,) = game_rows([w, _w(2, 1, 1, 1, 1, (38, "{T}: Add {U}."), (38, "{T}: Add {U}."))])
    assert r2["first_game"]["n"] == 2


def test_margin_bins_and_first_difference_kinds():
    ws = [
        _w(1, 1, 1, 1, 1, A, A, mp=0.05, ml=0.2),
        _w(2, 1, 1, 2, 2, A, B, mp=0.35, ml=1.6),
        _w(3, 1, 1, 1, 1, A, A, mp=0.95, ml=6.0),
    ]
    rows = game_rows(ws) + game_rows([_w(1, 1, 0, 0, 0, g=1)])
    r = rows[0]
    assert [b["n"] for b in r["margin_p"]] == [1, 0, 1, 1] and [b["same"] for b in r["margin_p"]] == [1, 0, 0, 1]
    assert [b["n"] for b in r["margin_logit"]] == [1, 0, 1, 1]
    s = summarize_drift(rows)
    assert s["games"] == 2 and s["clusters"] == 2 and s["cluster"] == "game" and s["windows"] == 4
    assert s["first_diff"] == {"none": 1, "t_act_s_pass": 0, "t_pass_s_act": 0, "act_other": 1}
    assert s["rates"]["agree_margin_p_0.3"]["rate"] == 0.0 and s["rates"]["agree_margin_p_0.6"]["rate"] == 1.0
    assert s["rates"]["agree_margin_p_0.1"]["rate"] is None
    # one game with windows in a bin gives a rate and no standard error
    assert s["rates"]["agree_margin_p_0.6"]["se"] is None and s["rates"]["agree_margin_p_0.6"]["game_mean_se"] is None


def _rows(counts, store="a", seat=0, seed_base=7):
    return [{"si": 0, "store": store, "store_id": store, "seed_base": seed_base, "g": g, "seat": seat,
             "act_same": y, "t_act": x} for g, (y, x) in enumerate(counts)]


def test_ratio_standard_error_is_clustered_by_game():
    rows = _rows([(8, 10), (1, 10), (5, 5), (0, 0)])
    r = ratio(rows, "act_same", "t_act")
    rate = 14 / 25
    assert math.isclose(r["rate"], rate) and r["clusters"] == 4 and r["clusters_with_den"] == 3
    res = [8 - rate * 10, 1 - rate * 10, 5 - rate * 5, 0.0]
    assert math.isclose(r["se"], math.sqrt(4 / 3 * sum(v * v for v in res)) / 25)
    assert math.isclose(r["se_iid"], math.sqrt(rate * (1 - rate) / 25))
    own = [0.8, 0.1, 1.0]
    m = sum(own) / 3
    assert math.isclose(r["game_mean"], m)
    assert math.isclose(r["game_mean_se"], math.sqrt(sum((v - m) ** 2 for v in own) / 2 / 3))
    # both seats of one stored game are one cluster
    both = ratio(rows + [{**rows[0], "seat": 1}], "act_same", "t_act")
    assert both["clusters"] == 4 and both["den"] == 35
    # a game repeated is a game that agrees with itself: the clustered error is far above the iid one
    sticky = ratio(_rows([(40, 40), (0, 40), (40, 40), (0, 40)]), "act_same", "t_act")
    assert sticky["se"] > 5 * sticky["se_iid"]
    # one game with a denominator among several games: a rate, and no standard error
    lone = ratio(_rows([(1, 2), (0, 0), (0, 0)]), "act_same", "t_act")
    assert lone["rate"] == 0.5 and lone["se"] is None and lone["game_mean_se"] is None


def test_a_read_given_as_two_seat_stores_clusters_by_index():
    # two seeds, each with the same result from both seats: seed 0 agrees, seed 1 does not
    rows = _rows([(1, 1), (0, 1)], store="s0", seat=0) + _rows([(1, 1), (0, 1)], store="s1", seat=1)
    by_game = ratio(rows, "act_same", "t_act", cluster="game")
    by_index = ratio(rows, "act_same", "t_act", cluster="index")
    assert by_game["clusters"] == 4 and math.isclose(by_game["se"], 0.2887, abs_tol=1e-4)
    assert by_index["clusters"] == 2 and math.isclose(by_index["se"], 0.5)
    full = _full([(1, 1), (0, 1)], store="s0", seat=0) + _full([(1, 1), (0, 1)], store="s1", seat=1)
    s = summarize_drift(full, cluster="index")
    assert (s["cluster"], s["clusters"], s["games"], s["seat_games"]) == ("index", 2, 4, 4)
    assert math.isclose(s["rates"]["agree_teacher_acts"]["se"], 0.5)
    assert summarize_drift(full)["clusters"] == 4
    # the index means nothing across stores of different seeds, or twice for one seat
    with pytest.raises(ValueError, match="one seed base"):
        summarize_drift(full[:2] + _full([(1, 1)], store="s1", seat=1, seed_base=8), cluster="index")
    with pytest.raises(ValueError, match="one seed base"):
        summarize_drift(_full([(1, 1)], seed_base=None), cluster="index")
    with pytest.raises(ValueError, match="at most one row"):
        summarize_drift(full[:2] + _full([(1, 1)], store="other", seat=0), cluster="index")


def _full(counts, store="a", seat=0, seed_base: int | None = 7, pairs=None):
    """Game rows with every field `measures` reads, from (agreements, teacher-acts windows)."""
    ws = []
    for g, (y, x) in enumerate(counts):
        ws += [_w(i, i, 1, 1 if i < y else 0, 0, (g, i), g=g, p=seat) for i in range(x)]
    return game_rows(ws, [{"store": store, "store_id": store, "seed_base": seed_base, "pairs_sha256": pairs}])


def test_unpaired_difference_adds_the_two_sides_variances():
    a, b = _full([(8, 10), (1, 10), (5, 5)]), _full([(6, 10), (2, 10), (4, 5)], store="b")
    none = difference(a, b, "none")
    r = none["rates"]["agree_teacher_acts"]
    sa, sb = ratio(a, "act_same", "t_act"), ratio(b, "act_same", "t_act")
    assert math.isclose(r["diff"], sa["rate"] - sb["rate"]) and math.isclose(r["se"], math.hypot(sa["se"], sb["se"]))
    assert none["pair"] == "none" and none["cluster"] == "game" and "agree_first_ask" not in none["rates"]
    # a side with one game has no variance to estimate: a difference and no standard error
    lone = difference(_full([(1, 1)]), _full([(0, 1), (1, 1)], store="b"), "none")["rates"]["agree_teacher_acts"]
    assert lone["diff"] == 0.5 and lone["se"] is None
    one_each = difference(_full([(1, 1)]), _full([(0, 1)], store="b"), "none")["rates"]["agree_teacher_acts"]
    assert one_each["diff"] == 1.0 and one_each["se"] is None


def test_paired_difference_is_over_matched_clusters_of_one_identity():
    a, b = _full([(8, 10), (1, 10), (5, 5)]), _full([(6, 10), (2, 10), (4, 5)])
    same = difference(a, a, "game")
    assert same["matched"] == 3 and same["unmatched_a"] == same["unmatched_b"] == 0
    assert same["rates"]["agree_teacher_acts"]["diff"] == 0 and same["rates"]["agree_teacher_acts"]["se"] == 0
    assert "agree_first_ask" in same["rates"]  # two students on the same stored games
    paired = difference(a, b, "game")["rates"]["agree_teacher_acts"]
    assert paired["se"] < difference(a, b, "none")["rates"]["agree_teacher_acts"]["se"]  # the games move together

    # the same position in the list and another store: nothing to pair by game
    other = _full([(6, 10), (2, 10), (4, 5)], store="b")
    with pytest.raises(ValueError, match="no cluster is on both sides"):
        difference(a, other, "game")
    # by index the two reads pair, on one seed base only
    by_index = difference(a, other, "index")
    assert by_index["matched"] == 3 and "agree_first_ask" not in by_index["rates"]
    with pytest.raises(ValueError, match="different seed bases"):
        difference(a, _full([(6, 10)], store="b", seed_base=8), "index")
    with pytest.raises(ValueError, match="one seed base"):
        difference(a, _full([(6, 10)], store="b", seed_base=None), "index")

    # a game missing on one side, and an index read from one seat against both, are left out by side
    short = difference(a, other[:2], "index")
    assert (short["matched"], short["unmatched_a"], short["unmatched_b"]) == (2, 1, 0)
    want = ratio(a[:2], "act_same", "t_act")["rate"] - ratio(other[:2], "act_same", "t_act")["rate"]
    assert math.isclose(short["rates"]["agree_teacher_acts"]["diff"], want)
    two_seats = a + _full([(3, 4)], store="a1", seat=1)
    mixed = difference(two_seats, other, "index")
    assert (mixed["matched"], mixed["unmatched_a"], mixed["unmatched_b"]) == (2, 1, 1)


def test_a_paired_error_needs_two_clusters_with_windows_on_each_side():
    ident = [{"store": "a", "store_id": "a"}]
    act = lambda g, st: _w(1, 1, 1, st, 0, A, g=g)  # noqa: E731  the teacher acts; the student agrees or passes
    idle = lambda g: _w(1, 1, 0, 0, 0, g=g)  # noqa: E731  both pass: a game with no teacher-acts window

    def rate(a, b):
        return difference(game_rows(a, ident), game_rows(b, ident), "game")["rates"]["agree_teacher_acts"]

    # a's windows are all in game 0 and b's all in game 1: a difference, and nothing to estimate from
    r = rate([act(0, 1), idle(1)], [idle(0), act(1, 0)])
    assert r["diff"] == 1.0 and r["se"] is None
    assert rate([act(0, 1), act(1, 0)], [idle(0), act(1, 0)])["se"] is None  # two on one side only
    assert rate([act(0, 1), act(1, 0)], [act(0, 1), act(1, 0)])["se"] == 0.0


def test_index_modes_check_the_pairs_hash_and_name_stores_without_one():
    s0, s1 = _full([(1, 1), (0, 1)], store="s0", pairs="h"), _full([(1, 1), (0, 1)], store="s1", seat=1, pairs="h")
    s = summarize_drift(s0 + s1, cluster="index")
    assert s["pairs_sha256"] == ["h"] and s["stores_without_pairs_hash"] == []
    with pytest.raises(ValueError, match="pairs hashes"):
        summarize_drift(s0 + _full([(1, 1)], store="s1", seat=1, pairs="other"), cluster="index")
    bare = summarize_drift(s0 + _full([(1, 1)], store="s1", seat=1), cluster="index")
    assert bare["stores_without_pairs_hash"] == ["s1"] and "deck pairs unchecked: s1" in format_summary(bare)
    assert difference(s0, _full([(1, 1), (0, 1)], store="b", pairs="h"), "index")["stores_without_pairs_hash"] == []
    with pytest.raises(ValueError, match="different deck pairs"):
        difference(s0, _full([(1, 1), (0, 1)], store="b", pairs="other"), "index")
    with pytest.raises(ValueError, match="pairs hashes"):
        difference(s0 + _full([(1, 1)], store="s1", seat=1, pairs="other"), s0, "index")
    assert difference(s0, _full([(1, 1), (0, 1)], store="b"), "index")["stores_without_pairs_hash"] == ["b"]


def _prio(label, n_cand, s, g=0, p=0, turn=1):
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    rows = [-1] + list(range(n_cand - 1))
    return example("priority", cand_rows=i64(rows), cand_sa=i64([-1] + [1] * (n_cand - 1)),
                   cand_kind=i64([-1] + [1] * (n_cand - 1)), label=i64(label),
                   meta_store=0, meta_g=g, meta_p=p, meta_s=s, meta_t=turn,
                   meta_cand_keys=[None] + [[10 + r, "sa", 1] for r in rows[1:]])


def _examples():
    torch.manual_seed(2)
    exs = [_prio(1, 3, 1), _prio(0, 4, 2), _prio(2, 3, 3), _prio(0, 1, 4), _prio(1, 2, 1, g=1, p=1),
           _prio(0, 3, 2, g=1, p=1)]
    other = {"meta_store": 0, "meta_g": 0, "meta_p": 0, "meta_s": 9, "meta_t": 1, "meta_cand_keys": [None]}
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    return exs + [example("mull_keep", bool_label=i64(1), **other),
                  example("attack", cmb_rows=i64([0, 1]), cmb_count=i64([1, 2]), atk_label=i64([1, 0]),
                          cmb_count_label=i64([-1, -1]), atk_tgt_kind=i64([1, -1]), atk_tgt_idx=i64([1, -1]), **other)]


def test_the_drift_pass_leaves_the_evaluation_unchanged_and_counts_what_it_counts():
    exs = _examples()
    teacher, student = _net(AnvilNet), _net(ScorerNet, seed=3)
    plain = [collate(exs[:4]), collate(exs[4:])]
    with_ids = [scorer_distill.collate_ids(exs[:4]), scorer_distill.collate_ids(exs[4:])]
    for a, b in zip(plain, with_ids):  # the same tensors, and the identities beside them
        assert set(b) - set(a) == set(scorer_distill.META_KEYS)
        assert all(torch.equal(a[k], b[k]) for k in a)
    base = scorer_distill.evaluate(teacher, student, plain, "cpu")
    windows: list = []
    ev = scorer_distill.evaluate(teacher, student, with_ids, "cpu", windows=windows)
    assert ev == base
    # the fit's loss on a batch does not read the identities either
    with torch.no_grad():
        l0, _ = distill_loss(teacher(dict(plain[0])), student(dict(plain[0])), plain[0])
        tensors = {k: v for k, v in with_ids[0].items() if isinstance(v, torch.Tensor)}
        l1, _ = distill_loss(teacher(dict(tensors)), student(dict(tensors)), tensors)
    assert float(l0) == float(l1)

    # every priority window with more than one candidate, and no other window
    assert sorted((w[1], w[2], w[3]) for w in windows) == [(0, 0, 1), (0, 0, 2), (0, 0, 3), (1, 1, 1), (1, 1, 2)]
    assert len(windows) == ev["choose"]["n"]
    rows = game_rows(windows, [{"store": "path/a-store", "store_id": "a-store", "seed_base": 5, "pairs_sha256": "h"}])
    assert [(r["store_id"], r["seed_base"], r["pairs_sha256"], r["g"], r["seat"], r["n"]) for r in rows] == [
        ("a-store", 5, "h", 0, 0, 3), ("a-store", 5, "h", 1, 1, 2)]
    s = summarize_drift(rows)
    act = ev.get("choose_act", {"n": 0, "agree": 0.0})
    got = s["rates"]["agree_teacher_acts"]
    assert got["den"] == act["n"] and got["num"] == round(act["agree"] * act["n"])
    assert math.isclose(s["rates"]["kl"]["rate"], ev["choose"]["kl"], rel_tol=1e-5)
    for r in rows:
        assert r["both_pass"] + r["t_act_s_pass"] + r["t_pass_s_act"] + r["act_same"] + r["act_other"] == r["n"]
        assert r["t_act"] + r["t_pass"] == r["n"]
        assert sum(b["n"] for b in r["margin_p"]) == sum(b["n"] for b in r["margin_logit"]) == r["t_act"]


def test_priority_windows_reads_picks_plays_and_margins():
    exs = [_prio(2, 3, 5, g=4, p=1, turn=6), _prio(0, 1, 6, g=4, p=1)]  # the second is pass-only
    batch = scorer_distill.collate_ids(exs)
    t = torch.tensor([[0.0, 2.0, 1.0], [0.0, -1e9, -1e9]])
    s = torch.tensor([[3.0, 0.0, 1.0], [0.0, -1e9, -1e9]])
    (w,) = priority_windows(t, s, batch, batch)
    assert w[:8] == (0, 4, 1, 5, 6, 1, 0, 2)
    assert w[8] == (10, "sa") and w[9] == (11, "sa") and w[13] is False
    p = torch.softmax(t[0], -1)
    assert math.isclose(w[10], float(p[1] - p[2]), rel_tol=1e-5) and math.isclose(w[11], 1.0)
    assert w[12] > 0


def test_store_identity_reads_the_manifest(tmp_path):
    d = tmp_path / "promo-x-s0"
    d.mkdir()
    assert scorer_distill.store_identity(str(d)) == {
        "store": str(d), "store_id": "promo-x-s0", "seed_base": None, "pairs_sha256": None}
    (d / "manifest.json").write_text(json.dumps({"run_id": "run-1", "run": {"seed_base": 20261107, "pairs_sha256": "ab"}}))
    assert scorer_distill.store_identity(str(d)) == {
        "store": str(d), "store_id": "run-1", "seed_base": 20261107, "pairs_sha256": "ab"}


def test_served_attack_number_is_attack_or_not_and_then_how_many():
    lp = torch.tensor([[0.40, 0.35, 0.25], [0.55, 0.05, 0.40], [0.2, 0.3, 0.5]]).log()
    assert lp.argmax(-1).tolist() == [0, 0, 2]  # the joint mode holds back in the first row
    assert _served_number(lp).tolist() == [1, 0, 2]  # the server attacks there: 0.60 against 0.40
    closed = torch.tensor([[0.0, 1.0, -1e9], [2.0, 1.0, float("-inf")]])
    assert _served_number(closed).tolist() == [1, 0]


def test_the_teachers_served_attack_number_is_read_from_its_two_heads():
    cnt = torch.zeros(1, 3, 7)
    cnt[0, 1, 2] = 1.0
    atk = torch.tensor([[0.0, 0.5, -0.5]])
    # an attack logit of exactly zero holds back, where the joint number's odds would tie
    assert _teacher_served_number(atk, cnt, 3).tolist() == [[0, 3, 0]]
    assert _teacher_served_number(atk, cnt, 2).tolist() == [[0, 1, 0]]  # the count is read within the layout


def test_served_attack_agreement_is_read_in_evaluation_only():
    exs = _examples()
    teacher, student = _net(AnvilNet), _net(ScorerNet, seed=3)
    batch = collate(exs)
    with torch.no_grad():
        t_out, s_out = teacher(dict(batch)), student(dict(batch))
        free = student.combat_free(dict(batch))
        fit_loss, fit = distill_loss(t_out, s_out, batch, free_combat=free)
        loss, stats = distill_loss(t_out, s_out, batch, free_combat=free, served=True)
    assert not any(k.startswith("atk_n_served") for k in fit) and float(fit_loss) == float(loss)
    assert {k: v for k, v in stats.items() if not k.startswith("atk_n_served")} == fit
    for suffix in ("", "_free"):
        kl, n, same = stats["atk_n_served" + suffix]
        assert (kl, n) == stats["atk_n" + suffix][:2] and 0 <= same <= n
    assert "atk_n_served" in scorer_distill.evaluate(teacher, student, [batch], "cpu")


def test_drift_needs_eval_only(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["scorer_distill", "--teacher", "t", "--stores", "s", "--out", "o",
                                     "--abilities", "a", "--drift"])
    with pytest.raises(SystemExit):
        scorer_distill.main()
    assert "--eval-only" in capsys.readouterr().err


class _MuStore:
    """One game: decisions 1 to 8, seat 0 on the odd ones; decision 5's return is null."""

    def game(self, g):
        decs = [{"s": s, "p": (s + 1) % 2, "ret": None if s == 5 else [{}]} for s in range(1, 9)]
        return type("Traj", (), {"decisions": decs})()


class _MuWindows:
    def __init__(self, *args, **kwargs):
        self.only_seats = None

    def _epoch_games(self, store):
        return [0]

    def _examples(self, store, g):
        # a window for every decision but 6; the loader's pick is candidate 1, pass at the veto, and
        # at decision 8 a stored pick it could not match
        for s in (1, 2, 3, 4, 5, 8):
            if self.only_seats is None or (s + 1) % 2 in self.only_seats:
                yield _prio({5: 0, 8: -1}.get(s, 1), 3, s, p=(s + 1) % 2)


def test_check_mu_reads_a_seat_at_a_time_and_names_what_it_leaves_out(tmp_path, monkeypatch):
    monkeypatch.setattr(scorer_distill, "PriorityWindows", _MuWindows)
    monkeypatch.setattr(scorer_distill, "open_store", lambda path: _MuStore())
    recs = [{"g": 0, "s": 1, "task": "priority", "c": 1, "lp": {"choice": -0.5}},
            {"g": 0, "s": 2, "task": "priority", "c": 1, "lp": {"choice": -0.5}},
            {"g": 0, "s": 3, "task": "priority", "c": 2, "lp": {"choice": -0.5}},  # not the loader's index
            {"g": 0, "s": 4, "task": "priority", "c": 1, "lp": {"choice": -0.5}},
            {"g": 0, "s": 5, "task": "priority", "c": 2, "lp": {"choice": -0.5}},  # sampled and vetoed
            {"g": 0, "s": 6, "task": "priority", "c": 1, "lp": {"choice": -0.5}},  # no window
            {"g": 0, "s": 7, "task": "mull_keep", "b": 1, "lp": {"bool": 0.0}},
            {"g": 0, "s": 8, "task": "priority", "c": 1, "lp": {"choice": -0.5}},  # the loader's pick is unresolved
            {"g": 9, "s": 1, "task": "priority", "c": 1, "lp": {"choice": -0.5}}]  # a game outside the sample
    (tmp_path / "mu.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    logits = torch.tensor([0.0, 1.0, 0.0])

    def teacher(batch):
        return {"policy_logits": logits.expand(batch["task"].shape[0], 3)}

    sd = str(tmp_path)
    out = scorer_distill.check_mu(teacher, [(sd, 0), (sd, 1), (sd, None)], {"embed": "e"}, "abil", "cpu", 1)
    assert set(out) == {f"{sd}:0", f"{sd}:1", sd}
    assert {k: out[f"{sd}:0"][k] for k in ("records", "seat_records", "joined", "vetoed", "mismatched", "n")} == {
        "records": 7, "seat_records": 3, "joined": 3, "vetoed": 1, "mismatched": 1, "n": 1}
    assert out[f"{sd}:0"]["unresolved"] == 0
    assert {k: out[f"{sd}:1"][k] for k in ("seat_records", "joined", "vetoed", "unresolved", "mismatched", "n")} == {
        "seat_records": 4, "joined": 3, "vetoed": 0, "unresolved": 1, "mismatched": 0, "n": 2}
    assert (out[sd]["seat_records"], out[sd]["joined"], out[sd]["unresolved"], out[sd]["n"]) == (7, 6, 1, 3)
    offline = float(torch.log_softmax(logits, -1)[1])
    assert math.isclose(out[sd]["mean_logp_gap"], -0.5 - offline, rel_tol=1e-5)
    assert out[sd]["offline_top_is_pick"] == 1.0 and out[sd]["se"] is None  # one game


class _FakeStore:
    def __init__(self, decs):
        self._decs = decs

    def game(self, g):
        return type("Traj", (), {"decisions": self._decs, "header": {}})()


class _FakePW:
    def _outcome(self, store, g):
        return 1, 0, 1

    def _task_of(self, dec):
        return dec.get("task")

    def _window(self, traj, i, task, prior, g, has_outcome, winner, decisive):
        assert prior == traj.decisions[:i]
        if dec_built := traj.decisions[i].get("built"):
            if dec_built == "raise":
                raise ValueError("chosen host not among candidate rows")
            return {}
        return None


def test_coverage_counts_built_windows_and_names_trivial_surfaces(monkeypatch):
    surf = {"surf": "entity_one"}
    decs = [
        {"m": "chooseSpellAbilityToPlay", "by": "bridge", "p": 0, "task": "priority", "built": True},
        {"m": "chooseSpellAbilityToPlay", "by": "bridge", "p": 0, "task": "priority", "built": "raise"},
        {"m": "chooseSpellAbilityToPlay", "by": None, "p": 0, "task": "priority", "built": True},  # the heuristic's
        {"m": "chooseSpellAbilityToPlay", "by": "bridge", "p": 1, "task": "priority", "built": True},  # other seat
        {"m": "chooseSingleEntityForEffect", "by": "bridge", "p": 0, "task": "surf_one", "built": True,
         "args": surf, "opts": [1, 2]},
        {"m": "chooseSingleEntityForEffect", "by": "bridge", "p": 0, "task": "surf_one", "args": surf, "opts": [1]},
        {"m": "chooseSingleEntityForEffect", "by": "bridge", "p": 0, "task": None, "args": surf, "opts": []},
        {"m": "chooseModeForAbility", "by": "bridge", "p": 0, "task": None, "args": {"surf": "mode"},
         "opts": [1, 2, 3]},  # a real ask with no answer on record
    ]
    monkeypatch.setattr(scorer_distill, "open_store", lambda path: _FakeStore(decs))
    ds = type("DS", (), {"games": [(0, 5)], "stores": [("a", 0)], "pw": _FakePW()})()
    res = scorer_distill.coverage(ds, 0)  # type: ignore[arg-type]
    assert res["chooseSpellAbilityToPlay"] == {"windows": 1, "dropped": 1, "none": 0, "trivial": 0}
    assert res["chooseSingleEntityForEffect"] == {"windows": 1, "dropped": 1, "none": 1, "trivial": 2}
    assert res["chooseModeForAbility"] == {"windows": 0, "dropped": 0, "none": 1, "trivial": 0}
