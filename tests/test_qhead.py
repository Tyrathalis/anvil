"""The action-value gate (M13 running record, 12-09; ADR-0125): targets, the loss mask, the truth set's
join and the scoring statistics."""

import json
import math
import types
from typing import Any

import numpy as np
import pytest
import torch
from torch import nn

from anvil.store.trajectories import GameTrajectory
from anvil.training import qhead as Q

# one game, two seats: seat 0 at windows 0, 2, 3, 6; seat 1 at windows 1, 4, 5
SEAT = np.array([0, 1, 0, 0, 1, 1, 0])
TURN = np.array([1, 1, 1, 2, 2, 3, 3])
VAL = np.array([0.50, 0.40, 0.60, 0.70, 0.30, 0.20, 0.90])


def test_outcome_target_is_the_seats_result_and_zero_for_both_without_a_winner():
    assert Q.build_targets(SEAT, TURN, VAL, 0, "outcome").tolist() == [1, 0, 1, 1, 0, 0, 1]
    assert Q.build_targets(SEAT, TURN, VAL, 1, "outcome").tolist() == [0, 1, 0, 0, 1, 1, 0]
    assert Q.build_targets(SEAT, TURN, VAL, -1, "outcome").tolist() == [0] * 7


def test_next_target_is_the_same_seats_next_value_and_the_outcome_after_the_last_window():
    got = Q.build_targets(SEAT, TURN, VAL, 1, "next")
    # seat 0: 0 -> 2, 2 -> 3, 3 -> 6, 6 -> its outcome (a loss); seat 1: 1 -> 4, 4 -> 5, 5 -> its outcome (a win)
    assert got.tolist() == pytest.approx([0.60, 0.30, 0.70, 0.90, 0.20, 1.0, 0.0])


def test_eot_target_is_the_seats_first_window_of_a_later_turn():
    got = Q.build_targets(SEAT, TURN, VAL, 0, "eot")
    # seat 0's windows are in turns 1, 1, 2, 3; seat 1's in turns 1, 2, 3
    assert got.tolist() == pytest.approx([0.70, 0.30, 0.70, 0.90, 0.20, 0.0, 1.0])


def test_lambda_return_truncates_at_the_horizon_and_reads_the_outcome_past_the_last_window():
    lam = 0.5
    got = Q.build_targets(SEAT, TURN, VAL, 0, "lam", lam=lam, horizon=3)
    # window 0 (seat 0): u = 0.6, 0.7, 0.9 -> 0.5*0.6 + 0.25*0.7 + 0.25*0.9
    assert got[0] == pytest.approx(0.5 * 0.6 + 0.25 * 0.7 + 0.25 * 0.9)
    # window 3 (seat 0): one window follows, then the outcome (a win) twice
    assert got[3] == pytest.approx(0.5 * 0.9 + 0.25 * 1.0 + 0.25 * 1.0)
    # the last window of each seat reads its outcome alone
    assert got[6] == pytest.approx(1.0) and got[5] == pytest.approx(0.0)
    # lam = 0 is the next-window target; lam = 1 is the value H windows on
    assert Q.build_targets(SEAT, TURN, VAL, 0, "lam", lam=0.0, horizon=5) == pytest.approx(
        Q.build_targets(SEAT, TURN, VAL, 0, "next"))
    assert Q.build_targets(SEAT, TURN, VAL, 0, "lam", lam=1.0, horizon=2)[0] == pytest.approx(0.70)
    # a horizon of one is the next-window target at any lam
    assert Q.build_targets(SEAT, TURN, VAL, 0, "lam", lam=0.9, horizon=1) == pytest.approx(
        Q.build_targets(SEAT, TURN, VAL, 0, "next"))


def test_targets_stay_in_the_unit_interval_and_successors_can_be_restricted():
    for t in Q.TARGETS:
        got = Q.build_targets(SEAT, TURN, VAL, 1, t)
        assert got.min() >= 0.0 and got.max() <= 1.0
    # only windows 3 and 5 count as successors: window 0 (seat 0) skips window 2
    counts = np.array([False, False, False, True, False, True, False])
    got = Q.build_targets(SEAT, TURN, VAL, 0, "next", counts=counts)
    assert got.tolist() == pytest.approx([0.70, 0.20, 0.70, 1.0, 0.20, 0.0, 1.0])
    with pytest.raises(ValueError):
        Q.build_targets(SEAT, TURN, VAL, 0, "td")


def test_only_the_taken_candidate_gets_a_gradient():
    logits = torch.zeros(3, 4, requires_grad=True)
    label = torch.tensor([2, -1, 0])
    target = torch.tensor([1.0, 1.0, 0.25])
    loss, n = Q.taken_loss(logits, label, target)
    loss.backward()
    assert n == 2
    g = logits.grad
    nz = (g != 0).nonzero().tolist()
    assert nz == [[0, 2], [2, 0]]  # row 1 has no taken candidate; no other column moves
    # the loss is the soft-target cross-entropy of the two taken logits
    want = (math.log(2) + (math.log(2))) / 2  # at logit 0 the cross-entropy is log 2 for any target
    assert float(loss.detach()) == pytest.approx(want)
    loss0, n0 = Q.taken_loss(torch.zeros(2, 3, requires_grad=True), torch.tensor([-1, -1]), torch.zeros(2))
    assert n0 == 0 and float(loss0.detach()) == 0.0


def _toy_net(d=8):
    net = types.SimpleNamespace()
    net.sa_emb = nn.Embedding(5, 6)
    net.kind_emb = nn.Embedding(4, 2)
    net.sa_proj = nn.Linear(8, d)
    net.ptr_query = nn.Linear(d, d)
    net.ptr_key = nn.Linear(d, d)
    net.pass_head = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, 1))
    net._cand_abil = lambda idx: 0
    return net


def _toy_batch(d=8):
    torch.manual_seed(0)
    return {
        "cand_rows": torch.tensor([[-1, 0, 2, -1], [-1, 1, 1, 0]]),
        "cand_sa": torch.tensor([[-1, 3, 1, -1], [-1, 0, 2, 4]]),
        "cand_kind": torch.tensor([[-1, 1, 2, -1], [-1, 1, 1, 0]]),
        "cand_mask": torch.tensor([[True, True, True, False], [True, True, True, True]]),
    }, torch.randn(2, d), torch.randn(2, 3, d)


def test_pointer_init_reproduces_the_pointer_and_fresh_init_does_not():
    torch.manual_seed(1)
    net = _toy_net()
    batch, state, ent_out = _toy_batch()
    # the pointer's formula (AnvilNet._pointer_logits without the payment branches)
    k = net.ptr_key(ent_out).gather(1, batch["cand_rows"].clamp(min=0).unsqueeze(-1).expand(-1, -1, 8))
    desc = torch.cat([net.sa_emb(batch["cand_sa"].clamp(min=0)), net.kind_emb(batch["cand_kind"].clamp(min=0))], -1)
    k = k + net.sa_proj(desc) * (batch["cand_sa"] >= 0).unsqueeze(-1)
    want = (net.ptr_query(state).unsqueeze(1) * k).sum(-1) / 8**0.5
    want = torch.cat([net.pass_head(state), want[:, 1:]], 1).masked_fill(~batch["cand_mask"], -1e9)
    got = Q.QHead.for_net(net, "pointer")(net, state, ent_out, batch)
    assert torch.allclose(got, want, atol=1e-6)
    assert got[0, 3] == -1e9
    fresh = Q.QHead.for_net(net, "fresh")(net, state, ent_out, batch)
    assert not torch.allclose(fresh, want, atol=1e-3)


def test_training_the_head_leaves_the_frozen_net_without_gradients():
    net = _toy_net()
    for m in (net.sa_emb, net.kind_emb, net.sa_proj, net.ptr_query, net.ptr_key, net.pass_head):
        m.requires_grad_(False)
    batch, state, ent_out = _toy_batch()
    head = Q.QHead.for_net(net, "pointer")
    loss, _ = Q.taken_loss(head(net, state, ent_out, batch), torch.tensor([1, 0]), torch.tensor([1.0, 0.0]))
    loss.backward()
    assert all(p.grad is not None for p in head.query.parameters())
    assert all(p.grad is None for m in (net.sa_emb, net.kind_emb, net.sa_proj, net.ptr_key) for p in m.parameters())


def test_value_cache_round_trip(tmp_path):
    per_game = {
        7: {"s": [5, 3, 9], "p": [1, 0, 0], "t": [1, 1, 2], "task": [0, 0, 6], "v": [0.2, 0.4, 0.8]},
        3: {"s": [1], "p": [0], "t": [1], "task": [0], "v": [0.5]},
    }
    Q.ValueCache.write_store(tmp_path, "store-a", per_game, {7: 1, 3: -1})
    vc = Q.ValueCache(tmp_path)
    assert vc.games("store-a") == [3, 7] and vc.games("store-b") == []
    g = vc.game("store-a", 7)
    assert g["winner"] == 1 and g["s"].tolist() == [3, 5, 9]  # rows are held in decision order
    assert g["p"].tolist() == [0, 1, 0] and g["v"].tolist() == pytest.approx([0.4, 0.2, 0.8])
    assert vc.game("store-a", 3)["winner"] == -1


class _PW:
    """Four priority windows a game: decisions 10, 11, 12, 13 for seats 0, 1, 0, 1; the taken candidate is
    PASS, candidate 1, unmatched, PASS; the second window has PASS as its only candidate."""

    def __init__(self, *a, **k):
        self.emit_meta = False

    def _examples(self, store, g):
        for j, (label, n_cand) in enumerate([(0, 3), (1, 1), (-1, 3), (0, 2)]):
            yield {"meta_s": 10 + j, "label": torch.tensor(label), "cand_rows": torch.zeros(n_cand), "g": g}


def _cached_store(tmp_path, monkeypatch, games):
    monkeypatch.setattr(Q, "PriorityWindows", _PW)
    monkeypatch.setattr(Q, "TrajectoryStore", lambda root: None)
    store = tmp_path / "loop-i000-20260101-000000"
    store.mkdir()
    (store / "manifest.json").write_text(json.dumps({"obs_schema": 3, "pool_version": "p"}))
    (store / "index.jsonl").write_text("".join(json.dumps({"g": g}) + "\n" for g in games))
    rows = {"s": [10, 11, 12, 13], "p": [0, 1, 0, 1], "t": [1, 1, 1, 1], "task": [0, 0, 0, 0], "v": [0.5, 0.4, 0.7, 0.2]}
    Q.ValueCache.write_store(tmp_path / "cache", store.name, {g: rows for g in games}, {g: 0 for g in games})
    return [str(store)], str(tmp_path / "cache")


def test_the_training_stream_joins_targets_by_decision_and_filters_windows(tmp_path, monkeypatch):
    stores, cache = _cached_store(tmp_path, monkeypatch, [1])
    kw: dict[str, Any] = dict(embedding_stem="e", methods=None, abilities_stem=None, split=None, shuffle=False)
    got = list(Q.QTrainWindows(stores, cache, target="next", **kw))
    # decision 11 has one candidate and decision 12 no matched action; 10 reads seat 0's next value and
    # 13, seat 1's last window, reads its outcome (seat 0 won)
    assert [(x["meta_s"], float(x["q_target"])) for x in got] == [(10, pytest.approx(0.7)), (13, 0.0)]
    got = list(Q.QTrainWindows(stores, cache, target="outcome", min_cands=1, **kw))
    assert [(x["meta_s"], float(x["q_target"])) for x in got] == [(10, 1.0), (11, 0.0), (13, 0.0)]


def test_pass_keep_thins_taken_passes_only_and_repeats_under_a_seed(tmp_path, monkeypatch):
    stores, cache = _cached_store(tmp_path, monkeypatch, range(200))
    kw: dict[str, Any] = dict(embedding_stem="e", methods=None, abilities_stem=None, split=None, shuffle=False, min_cands=1,
              target="outcome")
    full = list(Q.QTrainWindows(stores, cache, **kw))
    thin = list(Q.QTrainWindows(stores, cache, pass_keep=0.25, seed=5, **kw))
    again = list(Q.QTrainWindows(stores, cache, pass_keep=0.25, seed=5, **kw))
    acts = lambda xs: sum(int(x["label"]) > 0 for x in xs)  # noqa: E731
    passes = lambda xs: sum(int(x["label"]) == 0 for x in xs)  # noqa: E731
    assert acts(full) == acts(thin) == 200 and passes(full) == 400
    assert 60 <= passes(thin) <= 140
    assert [(x["g"], x["meta_s"]) for x in thin] == [(x["g"], x["meta_s"]) for x in again]


# ---- the truth set ----


def _labels_row(i, t, seat, o_act, o_hold, fp=0, pair=("A", "B"), k=8):
    return {"i": i, "t": t, "fp": fp, "k": k, "forced": True, "seat": f"Anvil({seat + 1})-deck",
            "o_act": o_act, "o_hold": o_hold, "pair": list(pair)}


def test_load_points_drops_unpaired_rolls_replays_and_thin_points(tmp_path):
    w = tmp_path / "run" / "workers" / "inv-0000"
    w.mkdir(parents=True)
    rows = [
        # seat index 1: A wins rolls 0 to 3, B wins roll 4; roll 5 is a draw and roll 6 a crash (both dropped)
        _labels_row(1, 4, 1, [1, 1, 1, 1, 0, -1, 1, 0], [0, 0, 0, 0, 1, 1, -2, 0]),
        _labels_row(1, 4, 1, [0] * 8, [0] * 8),  # the same game, turn and seat again: a replay
        _labels_row(2, 4, 0, [0, 0, 0, -3, -3, -3, -3, -3], [0, 0, 0, -3, -3, -3, -3, -3]),  # three paired rolls
        {"i": 3, "t": 4, "forced": True, "seat_skip": True},
    ]
    (w / "labels.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows) + "{truncated\n")
    pts, counts = Q.load_points([str(tmp_path / "run")])
    assert counts["fork_points"] == 2 and counts["min_pairs"] == 4 and counts["points"] == 1
    (p,) = pts
    assert p["seat"] == 1 and p["d"] == [1, 1, 1, 1, -1, 0]
    assert p["d_mean"] == pytest.approx(0.5)
    assert p["noise_var"] == pytest.approx(np.var(p["d"], ddof=1) / 6)


def test_served_probabilities_follow_the_reads_formula():
    pt = {"i": 5, "fp": 2, "pair": ["A", "B"]}
    forced = {
        (5, 2, "a"): [(1, {"label": "A", "n_cand": 1, "logp": 0.0}), (0, {"label": "A", "n_cand": 3, "logp": math.log(0.6)})],
        (5, 2, "h"): [(0, {"label": "B", "n_cand": 2, "logp": math.log(0.5)})],
    }
    pa, pb = Q.logged_probs(pt, forced)
    assert pa == pytest.approx(0.6) and pb == pytest.approx(0.5 * 0.4)  # B's ask had A removed
    forced[(5, 2, "h")] = [(0, {"label": "B", "n_cand": 2, "logp": -1.0, "retry": True})]
    assert Q.logged_probs(pt, forced) is None
    assert Q.logged_probs({"i": 6, "fp": 0, "pair": ["A", "B"]}, forced) is None


def test_fork_window_is_the_seats_first_priority_decision_after_the_mark():
    decs = [
        {"_pos": 3, "m": Q.PRIORITY, "p": 0, "s": 10, "obs": {}},
        {"_pos": 6, "m": Q.PRIORITY, "p": 1, "s": 11, "obs": {}},
        {"_pos": 7, "m": "payManaCost", "p": 0, "s": 12, "obs": {}},
        {"_pos": 8, "m": Q.PRIORITY, "p": 0, "s": 13, "obs": {}},
        {"_pos": 9, "m": Q.PRIORITY, "p": 0, "s": 14, "obs": {}},
    ]
    traj = GameTrajectory({}, decs, None, {}, [{"m": "shuffle", "_pos": 1}, {"m": "fork", "fp": 4, "_pos": 5}])
    assert Q.fork_window(traj, 4, 0)["s"] == 13
    assert Q.fork_window(traj, 4, 1)["s"] == 11
    assert Q.fork_window(traj, 5, 0) is None


def test_label_candidates_cut_at_sixty_skip_lands_and_report_shared_labels():
    long = "x" * 80
    opts = [
        {"kind": "land", "sa": "Play land"},
        {"kind": "spell", "sa": long},  # option 1 -> candidate 1
        {"kind": "spell", "sa": long},  # option 2: the same row and string, so the same candidate
        {"kind": "ability", "sa": "Draw a card."},  # option 3 -> candidate 2
        {"kind": "ability", "sa": "Draw a card."},  # option 4: another permanent's copy -> candidate 3
        {"kind": "spell", "sa": "Not featurized"},  # option 5 has no candidate
    ]
    cand_opts = [[], [1, 2], [3], [4], [0]]
    assert Q.label_candidates(opts, cand_opts, long[:60]) == [1]
    assert Q.label_candidates(opts, cand_opts, "Draw a card.") == [2, 3]  # the fork forces the first
    assert Q.label_candidates(opts, cand_opts, "Play land") == []
    assert Q.label_candidates(opts, cand_opts, "Not featurized") == []
    assert Q.label_candidates(opts, cand_opts, "absent") == []


# ---- the scoring statistics ----


def _synthetic(n_games=60, per=6, noise_sd=0.08, seed=0):
    rng = np.random.default_rng(seed)
    n = n_games * per
    true = rng.normal(0, 0.12, n)
    d = true + rng.normal(0, noise_sd, n)
    return true, d, np.full(n, noise_sd**2), np.repeat(np.arange(n_games), per)


def test_a_perfect_score_reaches_the_ceiling_and_not_beyond_it():
    true, d, nv, games = _synthetic()
    st = Q.point_stats(true, d, nv)
    assert st["pearson"] < 0.9  # the rollouts' noise caps the raw correlation
    assert st["ceiling"] == pytest.approx(math.sqrt(0.12**2 / (0.12**2 + 0.08**2)), abs=0.04)
    assert st["pearson_ceil"] == pytest.approx(1.0, abs=0.06)
    assert st["spearman_ceil"] == pytest.approx(1.0, abs=0.08)
    assert st["sign"] > 0.95 and st["n_big"] > 5
    anti = Q.point_stats(-true, d, nv)
    assert anti["pearson"] == pytest.approx(-st["pearson"]) and anti["sign"] == pytest.approx(1 - st["sign"])


def test_spearman_uses_mid_ranks_and_sign_counts_a_zero_score_as_half():
    assert Q._rank(np.array([3.0, 1.0, 3.0, 2.0])).tolist() == [2.5, 0.0, 2.5, 1.0]
    d = np.array([0.5, -0.5, 0.3, 0.1])
    st = Q.point_stats(np.array([1.0, 1.0, 0.0, -5.0]), d, np.zeros(4))
    assert st["n_big"] == 3 and st["sign"] == pytest.approx((1 + 0 + 0.5) / 3)
    mono = Q.point_stats(np.array([10.0, -3.0, 1.0, 0.5]), d, np.zeros(4))
    assert mono["spearman"] == pytest.approx(1.0) and mono["ceiling"] == pytest.approx(1.0)
    # noise larger than the observed spread leaves the ceiling undefined
    assert math.isnan(Q.point_stats(d, d, np.full(4, 1.0))["pearson_ceil"])


def test_the_bootstrap_is_over_games_and_repeats_under_a_seed():
    true, d, nv, games = _synthetic()
    a = Q.gate_stats(true, d, nv, games, boot=200, seed=3)
    b = Q.gate_stats(true, d, nv, games, boot=200, seed=3)
    c = Q.gate_stats(true, d, nv, games, boot=200, seed=4)
    assert a == b and a["pearson"]["se"] != c["pearson"]["se"]
    assert a["n"] == 360 and a["n_games"] == 60
    assert a["pearson"]["lo"] < a["pearson"]["est"] < a["pearson"]["hi"]
    # the same points as one game each give a narrower interval when points of a game move together
    rng = np.random.default_rng(0)
    shift = np.repeat(rng.normal(0, 0.3, 60), 6)  # a per-game shift in the score, shared by its points
    by_game = Q.gate_stats(true + shift, d, nv, games, boot=300, seed=0)
    by_point = Q.gate_stats(true + shift, d, nv, np.arange(360), boot=300, seed=0)
    assert by_game["pearson"]["se"] > by_point["pearson"]["se"]
    # every point in one game: each draw is the full set, so the spread is zero
    one = Q.gate_stats(true, d, nv, np.zeros(360), boot=20, seed=0)
    assert one["pearson"]["se"] == pytest.approx(0.0, abs=1e-12)
