"""The lookahead pilot's target (anvil.training.lookahead_target; docs/design/v2-lookahead-pilot.md,
"The target" and build item 3). Every expected value is computed by hand in probability space,
apart from the function under test."""

import math

import numpy as np
import pytest
import torch

from anvil.training.lookahead_target import (
    IDENTITY_VOID,
    IN_S,
    ONE_ROLL,
    REPEATED,
    UNSEARCHED,
    UNVALUED,
    VOID,
    clustered_mean,
    cross_roll_gain,
    movement,
    shuffle_in_s,
    tilt,
    tilt_batch,
    window_values,
)

NAN = float("nan")


def _hand(p, q, s, t):
    """The plan's definition, written out: p outside S; inside S, p's mass on S in proportion to
    p * exp(Q / T)."""
    members = [i for i in range(len(p)) if s[i]]
    mass = sum(p[i] for i in members)
    w = {i: p[i] * math.exp(q[i] / t) for i in members}
    z = sum(w.values())
    return [mass * w[i] / z if i in w else p[i] for i in range(len(p))]


def _logp(p):
    return np.log(np.asarray(p, dtype=np.float64))


def _p(lp):
    """The teacher's probabilities as the target module reads them from log-probabilities."""
    return torch.exp(torch.as_tensor(np.asarray(lp, dtype=np.float64))).numpy()


# ------------------------------------------------------------------ the tilt


def test_pass_is_a_member_like_any_other():
    p, q, s = [0.5, 0.3, 0.2], [0.4, 0.5, NAN], [True, True, False]
    y = tilt(_logp(p), q, s, 0.1)
    # 0.5 e^4 : 0.3 e^5 = 27.2991 : 44.5239, of a mass of 0.8
    assert np.allclose(y, [0.8 * 27.29907502 / 71.82303092, 0.8 * 44.52395590 / 71.82303092, 0.2], atol=1e-9)
    assert np.allclose(y, _hand(p, q, s, 0.1), atol=1e-15)
    assert y[2] == 0.2  # outside S: the teacher's own probability, bit for bit
    assert y[0] < p[0] and y[1] > p[1]  # the search rated the play above the pass


def test_equal_values_give_the_teacher_exactly():
    p = np.array([0.37, 0.21, 0.19, 0.23])
    lp = np.log(p)
    y = tilt(lp, [0.431, 0.431, 0.431, NAN], [True, True, True, False], 0.01)
    assert np.array_equal(y, _p(lp))


def test_fewer_than_two_members_is_no_tilt():
    lp = _logp([0.6, 0.3, 0.1])
    assert np.array_equal(tilt(lp, [0.9, NAN, NAN], [True, False, False], 0.01), _p(lp))
    assert np.array_equal(tilt(lp, [NAN, NAN, NAN], [False, False, False], 0.01), _p(lp))


def test_zero_mass_on_s_is_no_tilt():
    lp = np.array([0.0, -np.inf, -np.inf])
    y = tilt(lp, [NAN, 0.2, 0.9], [False, True, True], 0.025)
    assert np.array_equal(y, [1.0, 0.0, 0.0]) and not np.isnan(y).any()


def test_a_masked_member_takes_no_part():
    # candidate 2 is in S by its values and masked by the teacher: the tilt is among 0 and 1
    lp = np.array([math.log(0.75), math.log(0.25), -np.inf, -np.inf])
    q, s = [0.2, 0.3, 0.99, NAN], [True, True, True, False]
    y = tilt(lp, q, s, 0.05)
    hand = _hand([0.75, 0.25], [0.2, 0.3], [True, True], 0.05)
    assert np.allclose(y[:2], hand, atol=1e-15) and y[2] == 0.0 and y[3] == 0.0
    # with one unmasked member left there is nothing to redistribute
    lp1 = np.array([math.log(0.6), -np.inf, math.log(0.4)])
    assert np.array_equal(tilt(lp1, [0.1, 0.9, NAN], [True, True, False], 0.05), _p(lp1))


def test_extreme_logits_and_values_stay_finite():
    lp = torch.log_softmax(torch.tensor([[800.0, -800.0, 0.0, 790.0]], dtype=torch.float64), -1)
    q = torch.tensor([[0.0, 1.0, 0.5, 1.0]], dtype=torch.float64)
    s = torch.tensor([[True, True, True, True]])
    for t in (1e-6, 0.01, 0.1):
        y = tilt_batch(lp, q, s, t)
        assert torch.isfinite(y).all() and abs(float(y.sum()) - 1.0) < 1e-12
    # at a tiny temperature the mass on S goes to the best-valued member the teacher gives most to
    y = tilt_batch(lp, q, s, 1e-6)[0]
    assert float(y[3]) > 1 - 1e-9 and float(y[0]) < 1e-9


def test_mass_outside_s_is_kept_exactly_and_mass_on_s_is_conserved():
    rng = np.random.default_rng(7)
    for _ in range(50):
        c = int(rng.integers(3, 12))
        lp = np.log(rng.dirichlet(np.ones(c)))
        s = rng.random(c) < 0.6
        q = np.where(s, rng.random(c), np.nan)
        y = tilt(lp, q, s, 0.025)
        p = _p(lp)
        assert np.array_equal(y[~s], p[~s])
        assert abs(y[s].sum() - p[s].sum()) < 1e-14
        assert abs(y.sum() - p.sum()) < 1e-14
        if s.sum() >= 2:
            assert np.allclose(y, _hand(p, np.nan_to_num(q), s, 0.025), atol=1e-13)


def test_temperature_to_infinity_gives_the_teacher():
    lp = _logp([0.1, 0.2, 0.3, 0.4])
    q, s = [0.9, 0.1, 0.5, NAN], [True, True, True, False]
    assert np.array_equal(tilt(lp, q, s, float("inf")), _p(lp))
    assert np.allclose(tilt(lp, q, s, 1e12), _p(lp), atol=1e-12)
    # and a low temperature moves more than a high one
    tv = [0.5 * np.abs(tilt(lp, q, s, t) - _p(lp)).sum() for t in (0.01, 0.025, 0.05, 0.1)]
    assert tv == sorted(tv, reverse=True) and tv[-1] > 0


def test_tilt_batch_is_tilt_row_by_row_with_padding():
    lp = torch.tensor([[math.log(0.5), math.log(0.3), math.log(0.2), -math.inf],
                       [math.log(0.25), math.log(0.75), -math.inf, -math.inf]], dtype=torch.float64)
    q = torch.tensor([[0.4, 0.5, 0.0, 0.0], [0.6, 0.2, 0.0, 0.0]], dtype=torch.float64)
    s = torch.tensor([[True, True, False, False], [True, True, False, False]])
    y = tilt_batch(lp, q, s, 0.1)
    for b in range(2):
        assert np.array_equal(y[b].numpy(), tilt(lp[b].numpy(), q[b].numpy(), s[b].numpy(), 0.1))
    assert float(y[0, 3]) == 0.0 and float(y[1, 2]) == 0.0
    # float32 log-probabilities are read as they are and the arithmetic is float64
    y32 = tilt_batch(lp.float(), q.float(), s, 0.1)
    assert y32.dtype == torch.float64 and torch.allclose(y32, y, atol=1e-6)


# ------------------------------------------------------------------ S, by label


def _opt(o, label, v, **kw):
    return {"o": o, "label": label, "v": v, **kw}


def _dec_opts(*pairs):
    return [{"e": e, "sa": sa, "ak": f"ak{e}"} for e, sa in pairs]


def test_values_are_the_raw_first_stage_rolls_and_one_roll_and_void_stay_out():
    dec = _dec_opts((10, "Cast Bolt"), (11, "Cast Shock"), (12, "Cast Opt"), (13, "{T}: Add {G}."))
    row = {"opts": [_opt(0, "pass", [0.40, 0.42]), _opt(1, "Cast Bolt", [0.50, 0.54], lifted=[0.9, 0.9]),
                    _opt(2, "Cast Shock", [0.61, None]), _opt(3, "Cast Opt", [None, None])],
           "lifted": True}
    o_to_dec = {1: 0, 2: 1, 3: 2}
    opt_to_cand = {0: 1, 1: 2, 2: 3, 3: 4}
    w = window_values(row, 5, o_to_dec, opt_to_cand, dec)
    assert w.s.tolist() == [True, True, False, False, False]
    assert w.v[0].tolist() == [0.40, 0.42] and w.v[1].tolist() == [0.50, 0.54]  # never the lifted values
    assert np.isnan(w.v[2:]).all() and np.isnan(w.q[2:]).all()
    assert abs(w.q[0] - 0.41) < 1e-15 and abs(w.q[1] - 0.52) < 1e-15
    assert w.info["options_two_rolls"] == 1 and w.info["options_one_roll"] == 1 and w.info["options_unvalued"] == 1
    # why each candidate is where it is: in S, in S, one roll, no value and no void kind, not searched
    assert w.why.tolist() == [IN_S, IN_S, ONE_ROLL, UNVALUED, UNSEARCHED] and not w.void.any()
    row["opts"][3]["kind"] = ["void", "skip"]
    w = window_values(row, 5, o_to_dec, opt_to_cand, dec)
    assert w.why.tolist() == [IN_S, IN_S, ONE_ROLL, VOID, UNSEARCHED] and w.void.tolist() == [False] * 3 + [True, False]
    assert w.info["options_void"] == 1
    # the one-roll option, the void option and the unsearched mana ability keep the teacher's probability
    p = [0.2, 0.2, 0.3, 0.2, 0.1]
    y = tilt(_logp(p), w.q, w.s, 0.05)
    assert np.array_equal(y[2:], _p(_logp(p))[2:])
    assert np.allclose(y[:2], _hand(p[:2], [0.41, 0.52], [True, True], 0.05), atol=1e-15)


def test_a_label_repeated_on_one_candidate_is_one_member_with_the_first_values():
    # two copies of one land fold into one candidate: both copies forced the first match
    dec = _dec_opts((20, "Play land"), (20, "Play land"), (11, "Cast Shock"))
    row = {"opts": [_opt(0, "pass", [0.40, 0.40]), _opt(1, "Play land", [0.50, 0.52]),
                    _opt(2, "Play land", [0.48, 0.51]), _opt(3, "Cast Shock", [0.3, 0.3])]}
    w = window_values(row, 3, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 1, 2: 2}, dec)
    assert w.s.tolist() == [True, True, True]
    assert w.v[1].tolist() == [0.50, 0.52]  # the first's, not the mean and not the best
    assert w.info["labels_repeated"] == 1 and w.info["labels_repeated_same"] == 1
    assert w.info["labels_repeated_cross"] == 0
    # the plan's older rule drops the label whichever candidates it stands for
    older = window_values(row, 3, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 1, 2: 2}, dec, rule="all")
    assert older.s.tolist() == [True, False, True] and older.why.tolist() == [IN_S, REPEATED, IN_S]
    assert w.why.tolist() == [IN_S, IN_S, IN_S]


def test_a_label_shared_by_two_candidates_leaves_both_out():
    dec = _dec_opts((20, "Play land"), (21, "Play land"), (11, "Cast Shock"))
    row = {"opts": [_opt(0, "pass", [0.40, 0.40]), _opt(1, "Play land", [0.50, 0.52]),
                    _opt(2, "Play land", [0.48, 0.51]), _opt(3, "Cast Shock", [0.3, 0.3])]}
    for rule in ("cross", "all"):
        w = window_values(row, 4, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 2, 2: 3}, dec, rule=rule)
        assert w.s.tolist() == [True, False, False, True]
        assert w.why.tolist() == [IN_S, REPEATED, REPEATED, IN_S]
        assert np.isnan(w.v[1:3]).all()
        assert w.info["labels_repeated_cross"] == 1 and w.info["labels_repeated_same"] == 0
    # with pass alone left beside them there is no tilt
    row2 = {"opts": row["opts"][:3]}
    w2 = window_values(row2, 3, {1: 0, 2: 1}, {0: 1, 1: 2}, dec[:2])
    assert w2.n == 1
    p = [0.2, 0.5, 0.3]
    assert np.array_equal(tilt(_logp(p), w2.q, w2.s, 0.01), _p(_logp(p)))


def test_a_label_shared_with_an_unsearched_option_of_another_candidate_is_left_out():
    # the forced match scans the whole option list: the mana ability that prints the same 60
    # characters comes first, so the copies of option 1 did not play option 1's candidate
    long = "{T}, Sacrifice this artifact: Add one mana of any color. Then " + "draw a card."
    dec = [{"e": 30, "sa": long[:60] + " (mana)"}, {"e": 31, "sa": long}, {"e": 11, "sa": "Cast Shock"}]
    row = {"opts": [_opt(0, "pass", [0.4, 0.4]), _opt(1, long[:60], [0.5, 0.5]), _opt(2, "Cast Shock", [0.3, 0.3])]}
    w = window_values(row, 4, {1: 1, 2: 2}, {0: 1, 1: 2, 2: 3}, dec)
    assert w.s.tolist() == [True, False, False, True]
    assert w.info["labels_shared_with_unsearched"] == 1
    # the older rule reads the row's own options only
    assert window_values(row, 4, {1: 1, 2: 2}, {0: 1, 1: 2, 2: 3}, dec, rule="all").s.tolist() == [True, False, True, True]


def test_an_option_without_a_candidate_is_left_out_and_picks_map_to_candidates():
    dec = _dec_opts((10, "Cast Bolt"), (99, "Cast Ghost"))
    row = {"opts": [_opt(0, "pass", [0.4, 0.4]), _opt(1, "Cast Bolt", [0.5, 0.5]), _opt(2, "Cast Ghost", [0.9, 0.9])]}
    w = window_values(row, 2, {1: 0, 2: 1}, {0: 1}, dec, nat_opt=0, act_opt=-1, try_opt=1)
    assert w.s.tolist() == [True, True] and w.info["options_no_candidate"] == 1
    assert (w.nat, w.act, w.tried) == (1, 0, -1)
    assert window_values(row, 2, {1: 0, 2: 1}, {0: 1}, dec).nat == -1  # a pick the join did not identify
    # a pick that is one of several like options has a candidate when they all share one
    among = window_values(row, 3, {1: 0, 2: 1}, {0: 1, 1: 1, 2: 2}, dec, nat_among=[0, 1], act_among=[1, 2])
    assert (among.nat, among.act) == (1, -1)


# ------------------------------------------------------------------ S, by identity


def test_identity_two_lands_on_different_hosts_are_both_members():
    dec = [{"e": 70, "sa": "Play land", "ak": "a"}, {"e": 18, "sa": "Play land", "ak": "b"},
           {"e": 11, "sa": "Cast Shock", "ak": "c"}]
    row = {"opts": [_opt(0, "pass", [0.40, 0.42]),
                    _opt(1, "Play land", [0.50, 0.54], e=70, ak="a", oi=0),
                    _opt(2, "Play land", [0.30, 0.32], e=18, ak="b", oi=1),
                    _opt(3, "Cast Shock", [None, None], e=11, ak="c", oi=2)]}
    w = window_values(row, 4, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 2, 2: 3}, dec)
    assert w.s.tolist() == [True, True, True, False]
    assert w.v[1].tolist() == [0.50, 0.54] and w.v[2].tolist() == [0.30, 0.32]
    assert w.info["labels_repeated"] == 0  # no label rule in this form
    # the rule argument does not apply to the identity form
    assert window_values(row, 4, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 2, 2: 3}, dec, rule="all").s.tolist() == w.s.tolist()
    p = [0.1, 0.4, 0.4, 0.1]
    y = tilt(_logp(p), w.q, w.s, 0.05)
    assert np.allclose(y, _hand(p, [0.41, 0.52, 0.31, 0.0], w.s, 0.05), atol=1e-15)
    assert y[1] > y[2] and y[3] == _p(_logp(p))[3]


def test_identity_a_candidate_takes_its_first_served_options_value():
    """Serving a candidate executes its first option of the decision's list, so that option's
    value is the candidate's: no mean over the options the encoder folds into it."""
    dec = [{"e": 70, "sa": "Play land", "ak": "a"}, {"e": 71, "sa": "Play land", "ak": "a"}]
    row = {"opts": [_opt(0, "pass", [0.40, 0.40]),
                    _opt(1, "Play land", [0.50, 0.60], e=70, ak="a", oi=0),
                    _opt(2, "Play land", [0.30, 0.20], e=71, ak="a", oi=1)]}
    w = window_values(row, 2, {1: 0, 2: 1}, {0: 1, 1: 1}, dec)
    assert w.s.tolist() == [True, True]
    assert w.v[1].tolist() == [0.50, 0.60] and abs(w.q[1] - 0.55) < 1e-15  # not 0.40, the mean of the two
    assert w.info["candidates_several_searched"] == 1 and w.info["candidates_several_keys"] == 0
    # the first option void and the second valued: the candidate is not tilted by a play serving cannot make
    row["opts"][1].update(v=[None, None], kind=["void", "skip"])
    w = window_values(row, 2, {1: 0, 2: 1}, {0: 1, 1: 1}, dec)
    assert w.s.tolist() == [True, False] and w.why.tolist() == [IN_S, VOID] and np.isnan(w.v[1]).all()
    assert w.info["candidates_first_unvalued_other_valued"] == 1
    # the first option with one roll
    row["opts"][1].update(v=[0.5, None], kind=["leaf", "void"])
    assert window_values(row, 2, {1: 0, 2: 1}, {0: 1, 1: 1}, dec).why.tolist() == [IN_S, ONE_ROLL]
    # the first option not searched at all (past the search's cap): the second's value is not read
    only_second = {"opts": [row["opts"][0], row["opts"][2]]}
    w = window_values(only_second, 2, {2: 1}, {0: 1, 1: 1}, dec)
    assert w.s.tolist() == [True, False] and w.why.tolist() == [IN_S, UNSEARCHED]
    assert w.info["candidates_first_unsearched"] == 1
    # the first served option is the one named, when the caller gives it
    w = window_values(only_second, 2, {2: 1}, {0: 1, 1: 1}, dec, cand_first={1: 1})
    assert w.s.tolist() == [True, True] and w.v[1].tolist() == [0.30, 0.20]


def test_identity_one_host_with_two_ability_keys_is_counted():
    # an alternative cost on one card: one candidate (the host's row and one string), two keys
    dec = [{"e": 70, "sa": "Flow State", "ak": "full"}, {"e": 70, "sa": "Flow State", "ak": "alt"}]
    row = {"opts": [_opt(0, "pass", [0.40, 0.40]),
                    _opt(1, "Flow State", [0.50, 0.50], e=70, ak="full", oi=0),
                    _opt(2, "Flow State", [0.90, 0.90], e=70, ak="alt", oi=1)]}
    w = window_values(row, 2, {1: 0, 2: 1}, {0: 1, 1: 1}, dec)
    assert w.v[1].tolist() == [0.50, 0.50]
    assert w.info["candidates_several_searched"] == 1 and w.info["candidates_several_keys"] == 1


def test_identity_voids_are_counted_from_each_rolls_reason():
    """The fork does not skip a later roll after a copy that did not offer the indexed option
    (`vr` id_unresolved or no_option), so such an option can have one valued roll; its reasons
    are read from `vr` (roll 0) and `vr_r` (every roll, when a later roll voided with one)."""
    from anvil.training.lookahead_join import Fields

    assert Fields.void_reasons({"vr": "id_unresolved"}, 2) == ["id_unresolved", None]
    assert Fields.void_reasons({"vr_r": [None, "no_option"]}, 2) == [None, "no_option"]
    assert Fields.void_reasons({}, 2) == [None, None]
    # the row's own roll count, or the option's count of kinds: a run of four rolls keeps all four
    assert Fields.void_reasons({"vr_r": [None, None, None, "no_option"]}, 4) == [None, None, None, "no_option"]
    assert Fields.void_reasons({"vr_r": [None, None, "no_option"], "kind": ["leaf"] * 2 + ["void"] * 2}) == \
        [None, None, "no_option", None]
    assert Fields.void_reasons({"vr": "no_option", "kind": ["void", "void", "void"]}) == ["no_option", None, None]
    dec = [{"e": 70, "sa": "Play land", "ak": "a"}, {"e": 18, "sa": "Cast Shock", "ak": "c"}]
    row = {"opts": [_opt(0, "pass", [0.40, 0.40]),
                    _opt(1, "Play land", [None, 0.5], e=70, ak="a", oi=0, kind=["void", "leaf"], vr="id_unresolved"),
                    _opt(2, "Cast Shock", [0.3, None], e=18, ak="c", oi=1, kind=["leaf", "void"],
                         vr_r=[None, "no_option"])]}
    w = window_values(row, 3, {1: 0, 2: 1}, {0: 1, 1: 2}, dec)
    assert w.info["options_identity_void"] == 2 and w.why.tolist() == [IN_S, ONE_ROLL, ONE_ROLL] and w.n == 1


def test_an_option_void_by_identity_alone_is_not_unplayable():
    """`void` means the option could not be played: every roll void, one at least for a reason other
    than its identity. An option whose voided rolls all failed to find the indexed option in the
    copy is `identity_void`, outside S as well, and says nothing of whether it can be played."""
    dec = [{"e": 70, "sa": "Play land", "ak": "a"}, {"e": 18, "sa": "Cast Shock", "ak": "c"},
           {"e": 19, "sa": "Cast Opt", "ak": "d"}]
    row = {"rolls": 2, "opts": [
        _opt(0, "pass", [0.40, 0.40]),
        _opt(1, "Play land", [None, None], e=70, ak="a", oi=0, kind=["void", "void"],
             vr_r=["id_unresolved", "no_option"]),
        _opt(2, "Cast Shock", [None, None], e=18, ak="c", oi=1, kind=["void", "void"], vr_r=["id_unresolved", None]),
        _opt(3, "Cast Opt", [None, None], e=19, ak="d", oi=2, kind=["void", "skip"])]}
    w = window_values(row, 4, {1: 0, 2: 1, 3: 2}, {0: 1, 1: 2, 2: 3}, dec)
    assert w.why.tolist() == [IN_S, IDENTITY_VOID, VOID, VOID]
    assert w.idvoid.tolist() == [False, True, False, False] and w.void.tolist() == [False, False, True, True]
    assert w.info["options_identity_void_only"] == 1 and w.info["options_void"] == 2
    assert w.info["options_identity_void"] == 2  # an identity void on any roll


def test_a_value_that_is_not_finite_never_enters():
    """The two reviews of the data path: `tilt` once zero-filled NaN and made infinity a huge
    number before `tilt_batch`, whose own guard then saw finite values."""
    p = [0.5, 0.3, 0.2]
    lp = _logp(p)
    s = [True, True, True]
    for bad in (NAN, float("inf"), float("-inf")):
        q = [0.4, bad, 0.8]
        y = tilt(lp, q, s, 0.05)
        yb = tilt_batch(torch.as_tensor(lp)[None], torch.tensor([q], dtype=torch.float64), torch.tensor([s]), 0.05)[0]
        assert np.array_equal(y, yb.numpy())
        assert y[1] == _p(lp)[1]  # the member without a finite value keeps the teacher's probability
        assert np.allclose([y[0], y[2]], _hand([0.5, 0.2], [0.4, 0.8], [True, True], 0.05), atol=1e-15)
    # with one finite member left there is no tilt
    assert np.array_equal(tilt(_logp([0.5, 0.5]), [0.5, NAN], [True, True], 0.05), _p(_logp([0.5, 0.5])))


@pytest.mark.parametrize("t", [0.0, -0.05, NAN])
def test_a_temperature_that_is_not_positive_raises(t):
    lp = torch.as_tensor(_logp([0.5, 0.5]))[None]
    q = torch.tensor([[0.2, 0.6]], dtype=torch.float64)
    s = torch.tensor([[True, True]])
    with pytest.raises(ValueError, match="temperature"):
        tilt_batch(lp, q, s, t)
    with pytest.raises(ValueError, match="temperature"):
        tilt(lp[0].numpy(), q[0].numpy(), s[0].numpy(), t)
    with pytest.raises(ValueError, match="temperature"):
        cross_roll_gain(lp, torch.zeros(1, 2, 2, dtype=torch.float64), s, t)


# ------------------------------------------------------------------ the dose table's measures


def test_cross_roll_gain_by_hand():
    p = [0.5, 0.5]
    lp = torch.as_tensor(_logp(p))[None]
    v = torch.tensor([[[0.2, 0.3], [0.6, 0.5]]], dtype=torch.float64)  # [window, candidate, roll]
    s = torch.tensor([[True, True]])
    t = 0.1
    y1 = _hand(p, [0.2, 0.6], [True, True], t)  # the target from roll one, valued under roll two
    y2 = _hand(p, [0.3, 0.5], [True, True], t)
    hand = 0.5 * (((y1[0] - 0.5) * 0.3 + (y1[1] - 0.5) * 0.5) + ((y2[0] - 0.5) * 0.2 + (y2[1] - 0.5) * 0.6))
    assert abs(float(cross_roll_gain(lp, v, s, t)[0]) - hand) < 1e-15 and hand > 0
    # rolls that disagree on the order give a loss
    v_bad = torch.tensor([[[0.2, 0.6], [0.6, 0.2]]], dtype=torch.float64)
    assert float(cross_roll_gain(lp, v_bad, s, t)[0]) < 0
    # the placebo's target is built from other values and valued under the true ones
    swapped = v[:, [1, 0]]
    assert abs(float(cross_roll_gain(lp, v, s, t, v_target=swapped)[0]) + hand) < 1e-15


def test_movement_by_hand():
    p, q, s = [0.5, 0.3, 0.2], [0.4, 0.5, 0.0], [True, True, False]
    lp = torch.as_tensor(_logp(p))[None]
    y = tilt_batch(lp, torch.tensor([q], dtype=torch.float64), torch.tensor([s]), 0.1)
    m = movement(lp, y)
    yh = _hand(p, q, s, 0.1)
    assert abs(float(m["kl"][0]) - sum(a * math.log(a / b) for a, b in zip(yh, p))) < 1e-15
    assert abs(float(m["tv"][0]) - 0.5 * sum(abs(a - b) for a, b in zip(yh, p))) < 1e-15
    assert float(m["top_changed"][0]) == 1.0  # 0.304 on pass against 0.496 on the play
    assert abs(float(m["d_pass"][0]) - (yh[0] - 0.5)) < 1e-15
    same = movement(lp, torch.exp(lp))
    assert float(same["kl"][0]) == 0.0 and float(same["tv"][0]) == 0.0 and float(same["top_changed"][0]) == 0.0


def test_shuffle_in_s_permutes_members_only_and_is_a_function_of_the_window():
    v = torch.tensor([[[0.1, 0.2], [0.3, 0.4], [NAN, NAN], [0.5, 0.6], [0.7, 0.8]]] * 3, dtype=torch.float64)
    s = torch.tensor([[True, True, False, True, True]] * 3)
    keys = torch.tensor([11, 12, 11])
    out, moved = shuffle_in_s(v, s, keys, seed=5)
    assert torch.isnan(out[:, 2]).all()
    v, out = torch.nan_to_num(v, nan=-1.0), torch.nan_to_num(out, nan=-1.0)
    assert torch.equal(out[0], out[2])  # the same window key, the same draw
    for b in range(3):
        rows = sorted(tuple(r) for r in out[b][s[b]].tolist())
        assert rows == [(0.1, 0.2), (0.3, 0.4), (0.5, 0.6), (0.7, 0.8)]  # the two rolls move together
        assert bool(moved[b]) == (not torch.equal(out[b][s[b]], v[b][s[b]]))
    again, _ = shuffle_in_s(v[[1, 0]], s[[1, 0]], keys[[1, 0]], seed=5)  # no NaN left in v here
    assert torch.equal(again[0], out[1]) and torch.equal(again[1], out[0])  # the order does not matter
    other, _ = shuffle_in_s(v, s, keys, seed=6)
    assert not torch.equal(other[s], out[s])
    # a key of several parts (a game id and a decision number) seeds on each part, whatever its size
    big = torch.tensor([[2**62 + 5, 713], [2**62 + 5, 714], [2**62 + 5, 713]])
    two, _ = shuffle_in_s(v, s, big, seed=20261213)
    assert torch.equal(two[0], two[2])
    draws = {tuple(map(tuple, shuffle_in_s(v[:1], s[:1], torch.tensor([[2**62 + 5, k]]), seed=1)[0][0].tolist()))
             for k in range(40)}
    assert len(draws) > 5  # the decision number changes the draw
    alt, _ = shuffle_in_s(v, s, torch.tensor([[2**62 + 6, 713]] * 3), seed=20261213)
    assert shuffle_in_s(v, s, torch.tensor([[-(2**62), 1]] * 3), seed=-1)[0].shape == v.shape  # negative parts seed too
    assert alt.shape == v.shape


def test_clustered_mean_by_hand():
    # clusters a: 1, 3; b: 5; c: 7 -> mean 4; deviations' cluster sums -4, 1, 3
    mean, se = clustered_mean(np.array([1.0, 3.0, 5.0, 7.0]), np.array([10, 10, 20, 30]))
    assert mean == 4.0
    assert abs(se - math.sqrt(3 / 2 * (16 + 1 + 9)) / 4) < 1e-15
    # every window its own cluster: the usual standard error with n / (n - 1)
    mean, se = clustered_mean(np.array([1.0, 3.0, 5.0, 7.0]), np.arange(4))
    assert abs(se - math.sqrt(4 / 3 * 20) / 4) < 1e-15
    # a cluster named by two columns: one seed index under two seed bases is two clusters
    x = np.array([1.0, 3.0, 5.0, 7.0])
    pair = np.array([[20261107, 0], [20261107, 0], [20270109, 0], [20270109, 1]])
    assert clustered_mean(x, pair)[1] == clustered_mean(x, np.array([10, 10, 20, 30]))[1]
    assert clustered_mean(x, pair[:, 1])[1] != clustered_mean(x, pair)[1]  # the index alone merges the tranches
