"""The critic's multi-step target (`finetune_value --td-weight`), its successor windows and `--cap-as-loss`."""

import glob
import json
import random
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from anvil.training import critic_data as cd
from anvil.training import finetune_value as fv
from anvil.training.dataset import PriorityWindows


class _Net:
    """A value whose logit is the batch's `x` column: a forward the tests can read."""

    def __call__(self, batch):
        return {"value_logit": batch["x"]}

    def eval(self):
        return self


def _logit(p):
    p = torch.as_tensor(p, dtype=torch.float32)
    return torch.log(p / (1 - p))


def test_lambda_return_on_a_toy_sequence():
    v = torch.tensor([[0.2, 0.4, 0.6, 1.0]])
    # (1 - 0.5) * (0.2 + 0.5 * 0.4 + 0.25 * 0.6) + 0.125 * 1.0
    assert fv.lambda_return(v, 0.5).item() == pytest.approx(0.4)
    assert fv.lambda_return(v, 0.0).item() == pytest.approx(0.2)  # the one-step target
    assert fv.lambda_return(v, 1.0).item() == pytest.approx(1.0)  # the K-step target
    assert fv.lambda_return(v[:, :1], 0.9).item() == pytest.approx(0.2)  # K = 1
    # the weights sum to 1: a constant value is its own return
    assert fv.lambda_return(torch.full((3, 8), 0.37), 0.9).tolist() == pytest.approx([0.37] * 3)


def test_an_index_past_the_seats_last_window_takes_the_outcome():
    succ_n = torch.tensor([2, 0, 3])
    won = torch.tensor([1, 0, 1])
    v = fv.successor_values(torch.tensor([0.1, 0.2, 0.3, 0.4, 0.5]), succ_n, won, 3)
    assert torch.allclose(v, torch.tensor([[0.1, 0.2, 1.0], [0.0, 0.0, 0.0], [0.3, 0.4, 0.5]]))
    # no successor anywhere in the batch: every target is the outcome
    assert fv.successor_values(None, torch.zeros(3, dtype=torch.int64), won, 4).tolist() == [[1.0] * 4, [0.0] * 4, [1.0] * 4]


def test_the_td_target_mixes_the_outcome_with_the_target_networks_return():
    batch = {"won": torch.tensor([1, 0, 1]), "has_outcome": torch.tensor([1, 1, 1])}
    succ_n = torch.tensor([2, 0, 3])
    succ = {"x": _logit([0.1, 0.2, 0.3, 0.4, 0.5])}
    t = fv.td_target(_Net(), batch, succ, succ_n, "cpu", weight=0.5, lam=0.5, k=3)
    g0 = 0.5 * (0.1 + 0.5 * 0.2) + 0.25 * 1.0  # the third index is past the end: the outcome, 1
    g2 = 0.5 * (0.3 + 0.5 * 0.4) + 0.25 * 0.5
    assert t.tolist() == pytest.approx([0.5 * 1 + 0.5 * g0, 0.0, 0.5 * 1 + 0.5 * g2], abs=2e-3)  # bfloat16 forward
    assert not t.requires_grad
    # W = 0: the target is the outcome, to the bit
    t0 = fv.td_target(_Net(), batch, succ, succ_n, "cpu", weight=0.0, lam=0.9, k=3)
    assert torch.equal(t0, batch["won"].float())


def test_the_loss_without_a_td_target_is_the_outcome_loss():
    torch.manual_seed(0)
    lin = torch.nn.Linear(4, 1)

    class Net(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.lin = lin

        def forward(self, batch):
            return {"value_logit": self.lin(batch["x"]).squeeze(-1)}

    net = Net()
    batch = {"x": torch.randn(6, 4), "won": torch.tensor([1, 0, 1, 1, 0, 0]), "has_outcome": torch.tensor([1, 1, 0, 1, 1, 1])}
    plain = fv._train_batch(net, batch, "cpu", 5)
    assert lin.weight.grad is not None
    g_plain = lin.weight.grad.clone()
    lin.zero_grad()
    same = fv._train_batch(net, {**batch, "td_target": batch["won"].float()}, "cpu", 5)
    assert same == plain and torch.equal(lin.weight.grad, g_plain)
    lin.zero_grad()
    soft = fv._train_batch(net, {**batch, "td_target": torch.full((6,), 0.5)}, "cpu", 5)
    assert soft != plain


def test_the_target_network_averages_only_the_trainable_parameters():
    net, tgt = torch.nn.Linear(2, 1), torch.nn.Linear(2, 1)
    tgt.load_state_dict(net.state_dict())
    net.bias.requires_grad = False
    with torch.no_grad():
        net.weight.add_(1.0)
        net.bias.add_(1.0)
    w0, b0 = tgt.weight.clone(), tgt.bias.clone()
    fv.ema_update(tgt, net, 0.9)
    assert torch.allclose(tgt.weight, w0 + 0.1) and torch.equal(tgt.bias, b0)


# ---- the successor windows ----


def _pw(decs, late=(), **attrs):
    """A PriorityWindows with the featurizer stubbed out: every decision gives a window but those of
    task None, and a window in `late` is dropped while it is built."""
    pw = object.__new__(PriorityWindows)
    pw.only_seats, pw.window_keep, pw.keep_rng, pw.lazy_obs = None, 1.0, None, False
    pw.successors, pw.succ_seqs, pw.no_winner_is_loss = 0, None, False
    for k, v in attrs.items():
        setattr(pw, k, v)
    pw._task_of = lambda dec: dec.get("task", "priority")  # type: ignore[method-assign]
    pw._window = lambda traj, i, task, prior, g, has, win, dec=1: (  # type: ignore[method-assign]
        None if i in late else {"i": i, "p": decs[i]["p"], "prior": len(prior), "has": has})
    store = SimpleNamespace(game=lambda g, lazy_obs=False: SimpleNamespace(decisions=decs),
                            winner_seat=lambda g: 0, outcomes={})
    return pw, store


def _decs(seats, no_task=()):
    return [{"s": 10 + i, "p": p, **({"task": None} if i in no_task else {})} for i, p in enumerate(seats)]


def test_successors_are_the_seats_next_windows_in_order():
    decs = _decs([0, 1, 0, 0, 1, 0, 1, 0], no_task={3})
    pw, store = _pw(decs, late={5}, successors=2)
    got = {x["i"]: [s["i"] for s in x["succ"]] for x in pw._examples(store, 0)}
    # decision 3 gives no window and window 5 is dropped while built: neither is a window or a successor
    assert got == {0: [2, 7], 1: [4, 6], 2: [7], 4: [6], 6: [], 7: []}
    assert all(s["p"] == x["p"] for x in pw._examples(store, 0) for s in x["succ"])
    # a window's history is every decision before it, a successor's too
    assert all(x["prior"] == x["i"] and all(s["prior"] == s["i"] for s in x["succ"]) for x in pw._examples(store, 0))


def test_successors_follow_the_mu_records_when_given():
    decs = _decs([0, 0, 0, 0, 0])
    # only sequences 12 and 14 (decisions 2 and 4) have a behaviour-policy record
    pw, store = _pw(decs, successors=3, succ_seqs=(1 << 12) | (1 << 14))
    got = {x["i"]: [s["i"] for s in x["succ"]] for x in pw._examples(store, 0)}
    assert got == {0: [2, 4], 1: [2, 4], 2: [4], 3: [4], 4: []}  # every window still trains


def test_the_windows_and_keep_draws_do_not_depend_on_the_successors():
    decs = _decs([i % 2 for i in range(400)], no_task=set(range(0, 400, 7)))
    for seats in (None, {1}):
        base, store = _pw(decs, late={9, 30}, only_seats=seats, window_keep=0.2, keep_rng=random.Random("a"))
        with_succ, _ = _pw(decs, late={9, 30}, only_seats=seats, window_keep=0.2, keep_rng=random.Random("a"), successors=4)
        a = list(base._examples(store, 0))
        b = list(with_succ._examples(store, 0))
        assert 20 < len(a) < 120
        assert a == [{k: v for k, v in x.items() if k != "succ"} for x in b]
        assert all(len(x["succ"]) == 4 for x in b[:-6])
        # the two generators consumed the same number of draws
        assert base.keep_rng.random() == with_succ.keep_rng.random()


def test_a_game_without_an_outcome_carries_no_successors():
    pw, store = _pw(_decs([0, 0, 0]), successors=2)
    store.winner_seat = lambda g: None
    got = list(pw._examples(store, 0))
    assert [x["succ"] for x in got] == [[], [], []] and all(x["has"] == 0 for x in got)


# ---- --cap-as-loss ----


def test_cap_as_loss_keeps_a_game_without_a_winner_as_a_loss_for_both_seats():
    outcomes = {1: {"status": "won", "winner": "x"}, 2: {"status": "draw", "winner": None},
                3: {"status": "crash", "winner": None}, 4: {"status": "yield_clock", "winner": None}}
    store = SimpleNamespace(outcomes=outcomes, winner_seat=lambda g: 1 if g == 1 else None)
    pw, _ = _pw([])
    # default: a game without a winner has no outcome
    assert [pw._outcome(store, g) for g in (1, 2, 3, 4, 5)] == [(1, 1, 1), (0, -1, 0), (0, -1, 0), (0, -1, 0), (0, -1, 0)]
    pw.no_winner_is_loss = True
    # (has_outcome, winner, decisive): the draw is kept, no seat is its winner; rl.py's other statuses stay out
    assert [pw._outcome(store, g) for g in (1, 2, 3, 4, 5)] == [(1, 1, 1), (1, -1, 0), (0, -1, 0), (0, -1, 0), (0, -1, 0)]


def test_eval_reports_all_games_decisive_games_and_the_one_step_change():
    p = [0.9, 0.2, 0.6, 0.3]
    batch = {"x": _logit(p), "won": torch.tensor([1, 0, 0, 0]), "has_outcome": torch.tensor([1, 1, 1, 1]),
             "decisive": torch.tensor([1, 1, 0, 0]),
             # windows 0 and 2 have a following window; window 0 has two and only the first is read
             "succ_n": torch.tensor([2, 0, 1, 0]), "succ.x": _logit([0.8, 0.1, 0.9])}
    ev = fv.eval_value(_Net(), [batch], "cpu", 10)
    assert ev["n_value"] == 4 and ev["decisive"]["n_value"] == 2
    assert ev["decisive"]["value_auc"] == 1.0 and ev["value_auc"] == 1.0
    y = np.array([1, 0, 0, 0.0])
    assert ev["value_bce"] == pytest.approx(float(-(y * np.log(p) + (1 - y) * np.log(1 - np.array(p))).mean()), abs=5e-3)
    assert ev["n_step"] == 2
    assert ev["step_mean"] == pytest.approx(((0.8 - 0.9) + (0.9 - 0.6)) / 2, abs=5e-3)
    assert ev["step_abs"] == pytest.approx((0.1 + 0.3) / 2, abs=5e-3)
    # a plain batch gives the four statistics of before and nothing else
    plain = {k: v for k, v in batch.items() if k in ("x", "won", "has_outcome")}
    assert set(fv.eval_value(_Net(), [plain], "cpu", 10)) == {"value_bce", "value_auc", "n_value", "pred_std"}


# ---- the store set ----


def test_mu_seqs_reads_a_stores_own_games_as_bitmasks(tmp_path):
    rows = [{"k": "meta", "ckpt": "c"}, {"g": 5, "s": 3, "task": "priority"}, {"g": 5, "s": 70, "task": "attack"},
            {"g": 6, "s": 1, "task": "priority"}, {"task": "priority", "s": 4, "g": 5}]  # the last: another key order
    (tmp_path / "mu.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert cd.mu_seqs(tmp_path, [5, 7]) == {5: (1 << 3) | (1 << 70) | (1 << 4)}
    assert cd.mu_seqs(tmp_path / "nowhere", [5]) is None


class _PW:
    """The store set's featurizer, stubbed: four windows a game, each with its seat's later ones."""

    def __init__(self, *a, **k):
        self.only_seats, self.window_keep, self.keep_rng = None, 1.0, None
        self.successors, self.succ_seqs, self.no_winner_is_loss = 0, None, False

    def _examples(self, store, g):
        for w in range(4):
            if self.window_keep < 1.0 and self.keep_rng is not None and self.keep_rng.random() >= self.window_keep:
                continue
            ex = {"store": store.name, "g": g, "w": w}
            if self.successors:
                ex["succ"] = [{"g": g, "w": v} for v in range(w + 2, 4, 2)][: self.successors]
                ex["seqs"] = self.succ_seqs
            yield ex


class _TS:
    def __init__(self, root):
        self.name = str(root).rsplit("/", 1)[-1]

    def game_indices(self):
        return list(range(60))


def test_the_store_set_yields_the_same_windows_with_and_without_successors(tmp_path, monkeypatch):
    monkeypatch.setattr(cd, "PriorityWindows", _PW)
    monkeypatch.setattr(cd, "TrajectoryStore", _TS)
    roots = []
    for name in ("a-i000", "a-i001"):
        d = tmp_path / name
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({"obs_schema": 3, "pool_version": "p"}))
        (d / "index.jsonl").write_text("".join(json.dumps({"g": g}) + "\n" for g in range(60)))
        roots.append(str(d))
    # the second store has behaviour-policy records, the first none
    (tmp_path / "a-i001" / "mu.jsonl").write_text(json.dumps({"g": 3, "s": 2}) + "\n")
    kw: dict = dict(split=None, seed=4, keep=0.5, buffer=32)
    plain = list(cd.StoreSetWindows(roots, "stem", **kw))
    td = list(cd.StoreSetWindows(roots, "stem", successors=1, **kw))
    key = lambda x: (x["store"], x["g"], x["w"])  # noqa: E731
    assert [key(x) for x in plain] == [key(x) for x in td] and len(plain) > 100
    assert all("succ" not in x for x in plain) and all(len(x["succ"]) <= 1 for x in td)
    # a store without mu.jsonl bootstraps over every window; one with it, over the game's recorded ones
    assert {x["seqs"] for x in td if x["store"] == "a-i000"} == {None}
    assert {x["seqs"] for x in td if x["store"] == "a-i001"} == {0, 1 << 2}
    assert {x["seqs"] for x in td if x["store"] == "a-i001" and x["g"] == 3} <= {1 << 2}


# ---- on a real store, when one is on the box ----

CKPT = Path("data/training/big-run/iter-405/train/last.pt")
STORES = sorted(glob.glob("data/trajectories/m13-nosearch-i170-*"))


@pytest.mark.skipif(not (CKPT.exists() and STORES), reason="needs the local big-run checkpoint and an m13-nosearch store")
def test_real_batches_at_zero_weight_are_the_batches_without_successors():
    from anvil.training.dataset import collate, default_methods

    embed = torch.load(CKPT, map_location="cpu", weights_only=False)["config"]["embed"]
    kw: dict = dict(split="train", seed=0, full_vis=True, keep=0.05, buffer=0, max_games=3)
    plain = list(cd.StoreSetWindows(STORES[:1], embed, default_methods(), **kw))
    td = list(cd.StoreSetWindows(STORES[:1], embed, default_methods(), successors=4, **kw))
    assert len(plain) == len(td) > 4
    a = collate(plain)
    main, succ, succ_n = cd.split_successors(cd.collate_successors(td))
    assert a.keys() == main.keys() and all(torch.equal(a[k], main[k]) for k in a)
    assert succ_n is not None and int(succ_n.sum()) == succ["entities"].shape[0] and int(succ_n.max()) == 4
    target = fv.successor_values(torch.rand(int(succ_n.sum())), succ_n, main["won"], 4)
    assert torch.equal((1.0 - 0.0) * main["won"].float() + 0.0 * fv.lambda_return(target, 0.9), a["won"].float())
