"""The training sources against the losses they replace (contracts 4.4.13).

Each adapter's weighted direction, under the same reduction, is minus the
gradient on the scores of the loss it replaces: with the student moved off
the reference, with negative advantages, with closed candidates, at a
yes-or-no ask and over games of unequal length. v2 has no single-score ask:
a yes-or-no ask is a pick between two candidates, and the tests hold a step
with exactly two open. Rule 10's constant, a deliberate difference, has its
own test.
"""

from __future__ import annotations

import collections

import pytest
import torch

from anvil.v2 import sources as S
from anvil.v2 import store
from tests._v2_runs import records

CONSTANT = 37.0


def case(seed: int = 0, steps: int = 9, width: int = 7):
    """Scores in single precision as the network gives them, with closed
    candidates, a yes-or-no step with two open and a step with one open."""
    g = torch.Generator().manual_seed(seed)
    scores = torch.randn(steps, width, generator=g) * 2.0
    open_ = torch.rand(steps, width, generator=g) > 0.3
    open_[:, 0] = True
    open_[1] = False
    open_[1, :2] = True                       # a yes-or-no ask
    open_[2] = False
    open_[2, 3] = True                        # one candidate left
    label = torch.stack([torch.multinomial(o.float(), 1, generator=g)[0] for o in open_])
    return scores.requires_grad_(True), open_, label, g


def minus_grad(loss: torch.Tensor, scores: torch.Tensor) -> torch.Tensor:
    (g,) = torch.autograd.grad(loss, scores)
    return -g.double()


def masked(scores: torch.Tensor, open_: torch.Tensor) -> torch.Tensor:
    return scores.double().masked_fill(~open_, float("-inf"))


def check_direction(direction: torch.Tensor, weight: torch.Tensor, open_: torch.Tensor):
    assert direction.dtype == torch.float64 and not direction.requires_grad
    assert torch.all(direction[~open_] == 0.0)
    assert torch.allclose(direction.sum(-1), torch.zeros(len(direction), dtype=torch.float64), atol=1e-12)
    assert torch.all(weight >= 0.0) and not weight.requires_grad


def check_replaces(scores, open_, direction, weight, replaced: torch.Tensor):
    """The adapter's weighted direction over the constant is minus the replaced
    loss's gradient, and it is what the one policy loss sends to the scores."""
    want = minus_grad(replaced, scores)
    got = weight.unsqueeze(-1) * direction / CONSTANT
    assert torch.allclose(got, want, atol=1e-10)
    sent = minus_grad(S.policy_loss(scores, direction, weight, CONSTANT), scores)
    assert torch.allclose(sent, want, atol=1e-7)          # the scores are single precision
    assert torch.all(sent[~open_] == 0.0)


# --- imitation ---------------------------------------------------------------------------


def test_imitation_of_one_answer_is_the_cross_entropy():
    scores, open_, label, _ = case()
    direction, weight = S.imitation(scores, open_, label)
    check_direction(direction, weight, open_)
    replaced = torch.nn.functional.cross_entropy(masked(scores, open_), label, reduction="sum") / CONSTANT
    check_replaces(scores, open_, direction, weight, replaced)


def test_imitation_of_a_distribution_is_the_divergence_from_the_teacher():
    scores, open_, _, g = case(1)
    teacher = torch.randn(scores.shape, generator=g)
    direction, weight = S.imitation(scores, open_, teacher, teacher_scores=True)
    check_direction(direction, weight, open_)
    t = S.log_policy(teacher, open_)
    kl = (t.exp() * (t - S.log_policy(scores, open_)).masked_fill(~open_, 0.0)).sum() / CONSTANT
    check_replaces(scores, open_, direction, weight, kl)


def test_imitation_of_a_set_is_the_surprise_at_any_pick_that_is_left():
    scores, open_, label, g = case(3)
    right = torch.rand(scores.shape, generator=g) > 0.6           # a closed one that is marked counts for nothing
    right[torch.arange(len(label)), label] = True
    direction, weight = S.imitation(scores, open_, label, right=right)
    check_direction(direction, weight, open_)
    any_ = S.log_policy(scores, open_).masked_fill(~(right & open_), float("-inf")).logsumexp(1)
    check_replaces(scores, open_, direction, weight, -any_.sum() / CONSTANT)
    alone = torch.nn.functional.one_hot(label, scores.shape[1]).bool()
    assert torch.allclose(S.imitation(scores, open_, label, right=alone)[0], S.imitation(scores, open_, label)[0], atol=1e-12)


def test_a_sets_drawn_order_keeps_its_picks_and_the_asks_limits():
    ask = {"form": "set", "min": 0, "max": 5, "opts": [{}] * 6}
    orders = {tuple(S.set_order(ask, [0, 2, 3, 5], (0, g, 0, 7))) for g in range(40)}
    assert len(orders) > 10 and {tuple(sorted(o)) for o in orders} == {(0, 2, 3, 5)}
    assert S.set_order(ask, [0, 2, 3, 5], (0, 1, 0, 7)) == S.set_order(ask, [0, 2, 3, 5], (0, 1, 0, 7))


# --- the outcome -------------------------------------------------------------------------


def test_the_outcome_is_the_policy_gradient_with_negative_advantages():
    scores, open_, label, g = case(2)
    advantage = torch.randn(len(scores), generator=g, dtype=torch.float64)
    assert (advantage < 0).any() and (advantage > 0).any()
    ratio = torch.rand(len(scores), generator=g, dtype=torch.float64)
    direction, weight = S.outcome(scores, open_, label, advantage, ratio)
    check_direction(direction, weight, open_)
    logp = S.log_policy(scores, open_).gather(1, label.unsqueeze(1)).squeeze(1)
    replaced = -(ratio * advantage * logp).sum() / CONSTANT
    check_replaces(scores, open_, direction, weight, replaced)
    # a negative advantage is a direction away from the pick
    away = advantage < 0
    more = open_.sum(-1) > 1
    assert torch.all(direction[away & more, label[away & more]] < 0)


def _game(seed: int, picks: list[int], width: int = 6):
    """One seat's game: `picks[t]` is how many picks decision t takes."""
    g = torch.Generator().manual_seed(seed)
    n = sum(picks)
    scores = (torch.randn(n, width, generator=g) * 1.5).requires_grad_(True)
    open_ = torch.rand(n, width, generator=g) > 0.25
    open_[:, 0] = True
    label = torch.stack([torch.multinomial(o.float(), 1, generator=g)[0] for o in open_])
    step_of = torch.tensor([t for t, k in enumerate(picks) for _ in range(k)])
    mu = S.log_policy(torch.randn(n, width, generator=g), open_).gather(1, label.unsqueeze(1)).squeeze(1)
    values = torch.rand(len(picks), generator=g, dtype=torch.float64)
    return scores, open_, label, step_of, mu, values


def _outcome_terms(game, score: float, lam: float):
    scores, open_, label, step_of, mu, values = game
    n_dec = len(values)
    log_ratio = S.decision_log_ratio(scores, open_, label, step_of, n_dec, mu)
    trace = S.vtrace(values, log_ratio, torch.ones(n_dec, dtype=torch.bool), score, lam)
    direction, weight = S.outcome(scores, open_, label, trace.advantage[step_of], trace.ratio[step_of])
    logp = S.log_policy(scores, open_).gather(1, label.unsqueeze(1)).squeeze(1)
    per_decision = torch.zeros(n_dec, dtype=torch.float64).index_add(0, step_of, logp)
    replaced_sum = -(trace.ratio * trace.advantage * per_decision).sum()
    return direction, weight, replaced_sum, log_ratio, trace


def test_the_outcome_over_whole_decisions_and_games_of_unequal_length():
    """Every pick of a decision takes the decision's one advantage and its one
    clipped ratio, the product over its picks; two games of unequal length
    under one constant are the replaced loss's gradient."""
    short = _game(3, [1, 3, 1])
    long = _game(4, [2, 1, 1, 4, 1, 1, 2, 1, 3])
    total = torch.zeros((), dtype=torch.float64)
    parts = []
    for game, score in ((short, 1.0), (long, 0.0)):
        direction, weight, replaced_sum, log_ratio, trace = _outcome_terms(game, score, 0.97)
        scores, open_, label, step_of, mu, _ = game
        check_direction(direction, weight, open_)
        lp = S.log_policy(scores, open_).gather(1, label.unsqueeze(1)).squeeze(1).detach()
        for t in range(len(log_ratio)):
            assert log_ratio[t].item() == pytest.approx((lp - mu)[step_of == t].sum().item(), abs=1e-12)
            assert trace.ratio[t].item() == pytest.approx(min(1.0, float(log_ratio[t].exp())), abs=1e-12)
        assert (trace.ratio < 1).any()                     # the clip and the unclipped ratio both occur
        assert (trace.advantage < 0).any()
        total = total + replaced_sum / CONSTANT
        parts.append((game, direction, weight))
    grads = torch.autograd.grad(total, [p[0][0] for p in parts])
    for (game, direction, weight), grad in zip(parts, grads):
        assert torch.allclose(weight.unsqueeze(-1) * direction / CONSTANT, -grad.double(), atol=1e-10)


def test_the_constant_is_the_recipes_and_never_a_games_length():
    """Rule 10's deliberate difference from the loss replaced. The old trainer
    divides a trajectory's loss by its own length times the trajectories in
    the step; the constant gives every pick the same weight, so the two differ
    by exactly a game's length over the constant, game by game."""
    games = [_game(5, [1, 2, 1]), _game(6, [1] * 11)]
    n_traj = len(games)
    for game, score in zip(games, (1.0, 0.0)):
        direction, weight, replaced_sum, _, _ = _outcome_terms(game, score, 0.97)
        scores, open_ = game[0], game[1]
        length = len(game[5])
        old = minus_grad(replaced_sum / (length * n_traj), scores)
        new = minus_grad(S.policy_loss(scores, direction, weight, CONSTANT), scores)
        assert torch.allclose(new * CONSTANT, old * length * n_traj, atol=1e-5)
        assert not torch.allclose(new, old, atol=1e-6)
    # one pick with one advantage has one gradient, however many picks stand beside it
    scores, open_, label, g = case(7)
    adv = torch.randn(len(scores), generator=g, dtype=torch.float64)
    rho = torch.ones(len(scores), dtype=torch.float64)
    direction, weight = S.outcome(scores, open_, label, adv, rho)
    whole = minus_grad(S.policy_loss(scores, direction, weight, CONSTANT), scores)
    alone = minus_grad(S.policy_loss(scores[:1], direction[:1], weight[:1], CONSTANT), scores)
    assert torch.equal(whole[0], alone[0]) and torch.all(alone[1:] == 0.0)


# --- the engine --------------------------------------------------------------------------


def _engine_case(seed: int = 8):
    scores, open_, _, g = case(seed)
    reference = torch.randn(scores.shape, generator=g) * 1.5
    values = torch.rand(scores.shape, generator=g, dtype=torch.float64)
    searched = (torch.rand(scores.shape, generator=g) > 0.4) & open_
    searched[0] = False                                    # a stored pick with no search
    searched[3] = False
    pair = torch.nonzero(open_[4])[:2, 0]                  # a two-option comparison
    searched[4] = False
    searched[4, pair] = True
    return scores, open_, reference, values, searched, pair


def test_the_engine_is_the_divergence_from_the_tilted_reference():
    scores, open_, reference, values, searched, _ = _engine_case()
    direction, weight = S.engine(scores, open_, reference, searched, values, 0.05)
    check_direction(direction, weight, open_)
    target = S.engine_target(reference, open_, searched, values, 0.05)
    assert torch.allclose(target.sum(-1), torch.ones(len(target), dtype=torch.float64), atol=1e-12)
    logt = torch.where(target > 0, target.clamp_min(1e-300).log(), torch.zeros_like(target))
    kl = (target * (logt - S.log_policy(scores, open_).masked_fill(~open_, 0.0))).sum() / CONSTANT
    check_replaces(scores, open_, direction, weight, kl)


def test_the_engines_target_tilts_the_searched_and_keeps_the_reference_elsewhere():
    scores, open_, reference, values, searched, pair = _engine_case()
    ref = S.policy(reference, open_)
    target = S.engine_target(reference, open_, searched, values, 0.05)
    assert torch.all(target[~open_] == 0.0)
    assert torch.equal(target[~searched], ref[~searched])            # every other candidate
    for row in (0, 3):                                               # no search: the reference itself
        assert torch.equal(target[row], ref[row])
    many = searched.sum(-1) >= 2
    assert many.sum() >= 3
    mass_t = (target * searched).sum(-1)
    mass_r = (ref * searched).sum(-1)
    assert torch.allclose(mass_t[many], mass_r[many], atol=1e-12)    # redistributed among them
    assert not torch.allclose(target[many], ref[many], atol=1e-6)
    # a two-option comparison: the step's tilt is scaled by the mass the reference gives the pair
    a, b = pair.tolist()
    better, worse = (a, b) if values[4, a] > values[4, b] else (b, a)
    assert target[4, better] > ref[4, better] and target[4, worse] < ref[4, worse]
    step = target[4] - ref[4]
    assert step[better].item() == pytest.approx(-step[worse].item(), abs=1e-12)
    assert abs(step[better].item()) <= mass_r[4].item()


def test_a_divergence_source_is_exactly_zero_where_the_student_equals_its_target():
    """Exactly, not nearly: one softmax in double precision for both sides,
    from scores the network gives in single precision."""
    scores, open_, _, g = case(9, steps=64, width=33)
    direction, weight = S.imitation(scores, open_, scores.detach().clone(), teacher_scores=True)
    assert torch.all(direction == 0.0)
    assert torch.all(minus_grad(S.policy_loss(scores, direction, weight, CONSTANT), scores) == 0.0)
    # the engine at its reference, where the search finds its options equal or searches none
    values = torch.full(scores.shape, 0.5, dtype=torch.float64)
    for searched in (torch.zeros_like(open_), open_, open_ & (torch.rand(open_.shape, generator=g) > 0.5)):
        direction, weight = S.engine(scores, open_, scores.detach().clone(), searched, values, 0.05)
        assert torch.all(direction == 0.0)
    # and not zero once the student has moved off it
    moved = (scores.detach() + torch.randn(scores.shape, generator=g) * 1e-3).requires_grad_(True)
    direction, _ = S.imitation(moved, open_, scores.detach(), teacher_scores=True)
    assert (direction != 0.0).any()


def test_the_policy_loss_holds_its_direction_and_weight_constant():
    scores, open_, label, _ = case(10)
    leaf = torch.ones(len(scores), dtype=torch.float64, requires_grad=True)
    direction, weight = S.outcome(scores, open_, label, leaf * 0.3, leaf)
    assert not direction.requires_grad and not weight.requires_grad
    loss = S.policy_loss(scores, direction * leaf.unsqueeze(-1), leaf, CONSTANT)
    (g_scores, g_leaf) = torch.autograd.grad(loss, [scores, leaf], allow_unused=True)
    assert g_leaf is None and g_scores.abs().sum() > 0


# --- the outcome's return ----------------------------------------------------------------


def _reference_vtrace(v, rho, c, score):
    """V-trace by its definition: v_t = V_t + sum_k (prod_{i<k} c_{t+i}) rho_{t+k} delta_{t+k}."""
    n = len(v)
    nxt = v[1:] + [score]
    delta = [nxt[t] - v[t] for t in range(n)]
    out = []
    for t in range(n):
        acc, coef = 0.0, 1.0
        for k in range(t, n):
            acc += coef * rho[k] * delta[k]
            coef *= c[k]
        out.append(v[t] + acc)
    return out


@pytest.mark.parametrize("lam", [0.0, 0.5, 0.97, 1.0])
@pytest.mark.parametrize("length", [1, 2, 9])
def test_vtrace_on_policy_is_the_lambda_return(lam, length):
    g = torch.Generator().manual_seed(length)
    values = torch.rand(length, generator=g, dtype=torch.float64)
    acted = torch.ones(length, dtype=torch.bool)
    for score in (0.0, 0.5, 1.0):
        trace = S.vtrace(values, torch.zeros(length, dtype=torch.float64), acted, score, lam)
        ret = torch.tensor(S.lambda_return(values.tolist(), score, lam), dtype=torch.float64)
        assert torch.allclose(trace.target, ret, atol=1e-12)
        assert torch.allclose(trace.advantage, ret - values, atol=1e-12)
        assert torch.all(trace.ratio == 1.0)
        if lam == 1.0:                                     # the Monte Carlo return
            assert torch.allclose(trace.target, torch.full_like(values, score), atol=1e-12)
        if lam == 0.0:                                     # one step
            nxt = torch.cat([values[1:], torch.tensor([score], dtype=torch.float64)])
            assert torch.allclose(trace.advantage, nxt - values, atol=1e-12)


def test_vtrace_off_policy_clips_the_two_ratios_apart():
    g = torch.Generator().manual_seed(11)
    n, lam, score = 12, 0.97, 1.0
    values = torch.rand(n, generator=g, dtype=torch.float64)
    log_ratio = torch.randn(n, generator=g, dtype=torch.float64)
    acted = torch.rand(n, generator=g) > 0.3
    assert (~acted).any() and (log_ratio[acted] > 0).any() and (log_ratio[acted] < 0).any()
    for rho_clip, c_clip in ((1.0, 1.0), (2.0, 1.0), (1.0, 0.5)):
        trace = S.vtrace(values, log_ratio, acted, score, lam, rho_clip, c_clip)
        ratio = [float(r.exp()) if a else 1.0 for r, a in zip(log_ratio, acted)]
        rho = [min(rho_clip, r) for r in ratio]
        c = [lam * min(c_clip, r) for r in ratio]
        want = _reference_vtrace(values.tolist(), rho, c, score)
        assert torch.allclose(trace.target, torch.tensor(want, dtype=torch.float64), atol=1e-12)
        assert torch.allclose(trace.ratio, torch.tensor(rho, dtype=torch.float64), atol=1e-12)
        nxt_t, nxt_v = want[1:] + [score], values.tolist()[1:] + [score]
        adv = [lam * a + (1 - lam) * b - v for a, b, v in zip(nxt_t, nxt_v, values.tolist())]
        assert torch.allclose(trace.advantage, torch.tensor(adv, dtype=torch.float64), atol=1e-12)
    # a step of the environment has no ratio, whatever the record holds for it
    wild = log_ratio.clone()
    wild[~acted] = 50.0
    a, b = S.vtrace(values, log_ratio, acted, score, lam), S.vtrace(values, wild, acted, score, lam)
    assert torch.equal(a.target, b.target) and torch.equal(a.advantage, b.advantage)


def test_the_trace_does_not_advance_on_an_ask_with_one_answer():
    """Interface version 7, point 17: forced asks put anywhere among the decisions change no decision's target,
    advantage or ratio, whatever their values are. Without the rule each one decays the trace by lambda."""
    g = torch.Generator().manual_seed(5)
    n, lam, score = 8, 0.9, 1.0
    values = torch.rand(n, generator=g, dtype=torch.float64)
    ratio, acted = torch.randn(n, generator=g, dtype=torch.float64), torch.rand(n, generator=g) > 0.3
    want = S.vtrace(values, ratio, acted, score, lam)
    for forced in ([0], [3, 4, 5], [8], list(range(0, 12, 3))):
        total = n + len(forced)
        chosen = torch.ones(total, dtype=torch.bool)
        chosen[forced] = False
        v, r = torch.rand(total, generator=g, dtype=torch.float64), torch.zeros(total, dtype=torch.float64)
        a = torch.zeros(total, dtype=torch.bool)
        v[chosen], r[chosen], a[chosen] = values, ratio, acted
        got = S.vtrace(v, r, a, score, lam, chosen=chosen)
        assert torch.equal(got.target[chosen], want.target) and torch.equal(got.advantage[chosen], want.advantage)
        assert torch.equal(got.ratio[chosen], want.ratio) and torch.all(got.advantage[~chosen] == 0.0)
        for i in forced:                    # a forced ask's target is the next decision's, or the score
            later = [j for j in range(i, total) if chosen[j]]
            assert got.target[i] == (got.target[later[0]] if later else score)
        if 0 not in forced or len(forced) > 1:      # a forced ask before every decision decays nothing
            assert not torch.allclose(S.vtrace(v, r, a, score, lam).advantage[chosen], want.advantage)
    none = S.vtrace(values, ratio, acted, score, lam, chosen=torch.zeros(n, dtype=torch.bool))
    assert torch.all(none.target == score) and torch.all(none.advantage == 0.0)


def test_vtrace_passes_no_gradient():
    values = torch.rand(5, dtype=torch.float64, requires_grad=True)
    log_ratio = torch.zeros(5, dtype=torch.float64, requires_grad=True)
    trace = S.vtrace(values, log_ratio, torch.ones(5, dtype=torch.bool), 1.0, 0.97)
    assert not trace.target.requires_grad and not trace.advantage.requires_grad and not trace.ratio.requires_grad


def test_the_pull_is_the_squared_gap_of_neighbouring_choices_however_a_game_is_cut():
    z = torch.randn(9, dtype=torch.float64, requires_grad=True)
    chosen = torch.tensor([0, 1, 1, 0, 0, 1, 1, 1, 0], dtype=torch.bool)
    near = S.neighbours(z, chosen)
    assert near[~chosen].isnan().all() and near[1, 0].isnan() and near[7, 1].isnan()
    assert near[2, 1] == z[5] and near[5, 0] == z[2]          # over the forced asks between them
    c = z[chosen]
    want = torch.autograd.grad((c[1:] - c[:-1]).square().sum() / 4.0, z)[0]
    whole = S.value_pull(z, near, 4.0)
    assert torch.isclose(whole, 2 * (c[1:] - c[:-1]).square().sum() / 4.0)
    for size in (9, 2, 1):
        got = torch.autograd.grad(torch.stack([S.value_pull(z[a:a + size], near[a:a + size], 4.0) for a in range(0, 9, size)]).sum(), z)[0]
        assert torch.allclose(got, want)


def test_the_value_loss_is_the_cross_entropy_to_the_score():
    logit = torch.tensor([0.3, -1.2, 2.0], requires_grad=True)
    target = torch.tensor([1.0, 0.5, 0.0], dtype=torch.float64)
    weight = torch.tensor([1.0, 1.0, 0.0], dtype=torch.float64)
    loss = S.value_loss(logit, target, weight, 2.0)
    (g,) = torch.autograd.grad(loss, logit)
    want = (torch.sigmoid(logit.detach().double()) - target) * weight / 2.0
    assert torch.allclose(g.double(), want, atol=1e-7)


def test_entropy_is_over_the_open_candidates():
    scores, open_, _, _ = case(12)
    h = S.entropy(scores, open_)
    assert h[2].item() == 0.0                              # one candidate left
    assert torch.all(h <= torch.log(open_.sum(-1).double()) + 1e-12) and torch.all(h >= 0)
    flat = S.entropy(torch.zeros_like(scores), open_)
    assert torch.allclose(flat, torch.log(open_.sum(-1).double()), atol=1e-12)


# --- the decision record -----------------------------------------------------------------


def _frame() -> store.Frame:

    recs = records()
    return store.Frame("fixture", "w", 0, recs)


def test_the_decision_record_holds_each_ask_its_picks_and_its_provenance():
    frame = _frame()
    for seat in (0, 1):
        game = store.read_seat(frame, seat)
        rec = S.game_record(frame, game, span=64)
        assert rec.seat == seat and rec.end_kind == game.outcome.kind and rec.score == game.score
        answered = [p for p in game.positions if p.answer is not None and "ans" in p.answer]
        assert [d.pos for d in rec.decisions] == [p for p in answered if p.stood or p.answered_by == "model"]
        assert len(answered) == len(game.positions) - (1 if seat == 0 else 0)     # the fault with no answer
        assert [d.index for d in rec.decisions] == sorted(d.index for d in rec.decisions)
        for key in ("source", "game", "seed", "fork_commit", "pool", "answerer", "interface", "store_schema"):
            assert key in rec.provenance
        for d in rec.decisions:
            assert d.by == d.pos.answer["by"]
            for step in d.steps:                           # the candidates open at each pick
                assert step.label in step.open
            if d.by == "model":
                assert d.mu_logp is not None and d.temperature is not None
            else:
                assert d.mu_logp is None


def test_the_record_keeps_a_models_undone_answers_and_no_other_seats():
    """Interface version 6, point 16 (`O-193`), as `O-237` left it: an ask of an undone or rolled-back action, of a
    call a `redo` closed, or of an attempt a `drop` marks is counted by its mark. It is a decision only where the
    model answered it, with its mark kept; the fault rows are counted before the answerless one is dropped."""
    frame = _frame()
    want = {0: {4: "undo", 5: "undo", 6: "undo", 7: "undo", 16: "redo", 17: "redo", 18: "redo", 19: "redo",
                20: "redo", 31: "undo", 32: "undo", 36: "drop:activation_refused"},
            1: {23: "rollback"}}
    for seat in (0, 1):
        game = store.read_seat(frame, seat)
        assert {p.s: p.unstood for p in game.positions if not p.stood} == want[seat]
        rec = S.game_record(frame, game, span=64)
        by = {p.s: p.answered_by for p in game.positions}
        undone = [d for d in rec.decisions if not d.stood]
        assert {d.pos.s for d in undone} == {s for s in want[seat] if by[s] == "model"}
        assert all(d.by == "model" and d.mu_logp for d in undone)
        mine = any(by[s] == "model" for s in want[seat])
        assert bool(undone) == mine and (seat == 1 or mine), "the fixture's first seat has a model's undone answers"
        unstood = {k[len("unstood:"):]: n for k, n in rec.counts.items() if k.startswith("unstood:")}
        assert unstood == dict(collections.Counter(want[seat].values()))
        assert rec.counts["rows"] == len(game.positions)
        assert rec.counts["decisions"] == len(rec.decisions)
        assert rec.counts["by:fault"] == sum(1 for p in game.positions if (p.answer or {}).get("by") == "fault")
        # the answerless fault is ask 20, of a call a redo closed: it is counted as a fault and as what did not
        # stand, and the record holds no row for it
        assert rec.counts["answerless"] == 0 and rec.counts["by:fault"] >= (1 if seat == 0 else 0)
        assert rec.gives_outcome == (rec.score is not None)
        assert 0.0 <= rec.fallback_share <= 1.0 and rec.handover_share == 0.0


def _with(frame, change):
    records = [dict(r) for r in frame.records]
    change(records)
    return store.Frame(frame.run, frame.worker, frame.g, records)


def _unstood(frame, seat=0):
    return {p.s: p.unstood for p in store.read_seat(frame, seat).positions if not p.stood}


def test_a_redo_takes_back_the_asks_of_the_calls_made_inside_its_call():
    """`O-193`, the reviews of 12-21: the colour ask 27 is of a call made inside the payment's call 22. A redo
    of the payment takes it back with the payment's own ask 26, and the record holds neither."""
    frame = _frame()
    child = next(r for r in frame.records if r["k"] == "dec" and r["s"] == 27)
    assert child["par"] == 22 and child["call"] != 22
    at = next(i for i, r in enumerate(frame.records) if r["k"] == "dec" and r["s"] == 28)
    redo = {"k": "mark", "m": "redo", "s": 27, "t": 1, "call": 22, "p": 0, "why": "refused"}
    refused = _with(frame, lambda rs: rs.insert(at, redo))
    base = _unstood(frame)
    assert _unstood(refused) == {**base, 26: "redo", 27: "redo"}
    rec = S.game_record(refused, store.read_seat(refused, 0), span=64)
    assert not any(d.stood for d in rec.decisions if d.pos.s in (26, 27))
    # the ask after the redo is given neither answer as one that stands
    later = next(p for p in store.read_seat(refused, 0).positions if p.s == 28)
    assert len(later.pending) == len(next(p for p in store.read_seat(frame, 0).positions if p.s == 28).pending) - 2


def test_a_payment_left_with_no_source_keeps_what_was_paid():
    """`O-193`: a redo that says `dead_end` is written where no action is marked, what was paid stays paid and the
    heuristic pays the rest. The source picks before it stood, and so do the asks under them."""
    frame = _frame()
    at = next(i for i, r in enumerate(frame.records) if r["k"] == "dec" and r["s"] == 28)
    redo = {"k": "mark", "m": "redo", "s": 27, "t": 1, "call": 22, "p": 0, "why": "dead_end"}
    dead = _with(frame, lambda rs: rs.insert(at, redo))
    assert _unstood(dead) == _unstood(frame)


def test_an_action_open_at_the_games_end_did_not_stand():
    """`O-193`: a game that ends inside an action (a cap, a void, a crash) writes no mark for it. Its asks are no
    decisions of the record. A pass, which no mark closes, stands."""
    frame = _frame()
    commit = next(r for r in frame.records if r["k"] == "mark" and r["m"] == "commit" and r["act"] == 7)
    cut = _with(frame, lambda rs: rs.remove(commit))
    base = _unstood(frame)
    assert 38 not in base       # the last ask is a pass of an action no mark closes
    assert _unstood(cut) == {**base, 33: "open", 34: "open", 35: "open", 37: "open"}
    rec = S.game_record(cut, store.read_seat(cut, 0), span=64)
    assert rec.counts["unstood:open"] == 4 and not any(d.stood for d in rec.decisions if d.pos.s in (33, 34, 35, 37))


def test_a_cap_made_by_probes_gives_no_outcome_and_a_won_game_does():
    """Interface version 6, point 16: the record states which games give an outcome. A `loop:probe` cap is void
    (ADR-0147), and a cap of the seat's own loop scores 0 for each seat."""
    frame = _frame()
    won = S.game_record(frame, store.read_seat(frame, 0), span=64)
    assert won.gives_outcome and won.score == 1.0
    for reason, gives in (("loop:probe:chooseCardsForConvokeOrImprovise", False), ("loop:declareAttackers", True)):
        end = {**frame.records[-1], "cause": "cap", "reason": reason, "winner": -1}
        capped = store.Frame(frame.run, frame.worker, frame.g, frame.records[:-1] + [end])
        rec = S.game_record(capped, store.read_seat(capped, 0), span=64)
        assert rec.gives_outcome is gives and rec.score == (0.0 if gives else None), reason


def test_changing_what_did_not_stand_leaves_every_kept_target_unchanged():
    """The bar's line for Build 2's record: the answers of a dropped attempt or an undone action may be anything,
    and every position kept, its input, its answer's steps and its generator's probabilities, is the same."""
    import copy
    import json

    from anvil.v2 import encode

    frame = _frame()
    tables = encode.Tables({}, {})

    def kept(fr: store.Frame) -> list:
        out = []
        for seat in (0, 1):
            rec = S.game_record(fr, store.read_seat(fr, seat), span=64)
            enc = encode.Encoder(tables)
            for d in rec.decisions:
                if not d.stood:
                    continue
                e = enc.encode(d.pos) if d.observed else None
                out.append((seat, d.pos.s, d.by, json.dumps(d.applied, sort_keys=True), d.mu_logp,
                            json.dumps(d.pos.pending, sort_keys=True),
                            [(st.label, list(st.open)) for st in d.steps],
                            None if e is None else (e.leaf_tok.tolist(), e.leaf_kind.tolist(),
                                                    e.leaf_path.tolist(), e.leaf_num.tolist(),
                                                    e.leaf_row.tolist())))
        return out

    base = kept(frame)
    unstood = {p.s for seat in (0, 1) for p in store.read_seat(frame, seat).positions if not p.stood}
    decs = {r["s"]: r for r in frame.records if r["k"] == "dec"}
    recs = copy.deepcopy(frame.records)
    changed = 0
    for r in recs:
        if r["k"] != "ret" or r["s"] not in unstood or "ans" not in r:
            continue
        dec = decs[r["s"]]
        if "picks" in r["ans"] and len(dec.get("opts", ())) > 1 and dec["form"] == "one":
            r["ans"] = {"picks": [(r["ans"]["picks"][0] + 1) % len(dec["opts"])]}
            changed += 1
        elif "num" in r["ans"] and dec.get("hi", 0) > dec.get("lo", 0):
            r["ans"] = {"num": dec["lo"] if r["ans"]["num"] != dec["lo"] else dec["hi"]}
            changed += 1
        if "mdl" in r:
            r["mdl"] = {**r["mdl"], "logp": [x - 1.0 for x in r["mdl"]["logp"]]}
    assert changed >= 3, "the fixture has answers of what did not stand to change"
    assert kept(store.Frame("fixture", "w", 0, recs)) == base


def test_a_fault_a_forced_ask_a_handover_and_coverage_have_no_weight():
    frame = _frame()
    seen = set()
    for seat in (0, 1):
        rec = S.game_record(frame, store.read_seat(frame, seat), span=64)
        for d in rec.decisions:
            seen.add(d.by)
            assert d.weightless == (d.by in ("fault", "forced", "handover", "coverage") or not d.pos.decision
                                    or d.pos.unlearned is not None)
    assert {"fault", "forced", "model"} <= seen


def test_an_ask_the_fit_record_withholds_is_a_handover_and_another_fault_is_not():
    frame = _frame()
    before = S.game_record(frame, store.read_seat(frame, 0), span=64)
    assert before.counts["by:fault"] > 0 and not before.counts["by:handover"]
    unfit = _with(frame, lambda rs: [r.update(why="unfit") for r in rs if r["k"] == "ret" and r["by"] == "fault"])
    after = S.game_record(unfit, store.read_seat(unfit, 0), span=64)
    assert after.counts["by:handover"] == before.counts["by:fault"] and not after.counts["by:fault"]
    assert after.fallback_share == 0.0 and after.handover_share == before.fallback_share > 0.0
    assert all(d.weightless for d in after.decisions if d.by == "handover")


def test_a_teachers_set_is_put_in_the_views_order():
    frame = _frame()
    for seat in (0, 1):
        rec = S.game_record(frame, store.read_seat(frame, seat), span=64)
        for d in rec.decisions:
            if d.by in S.TEACHERS and d.pos.ask["form"] == "set" and "picks" in d.applied:
                assert d.applied["picks"] == sorted(d.pos.answer["ans"]["picks"])


# --- the outcome's gradient probe: the sharpening projection as positive control (`O-076`) ----


def _sampled_picks(seed: int, steps: int = 6000, width: int = 6):
    g = torch.Generator().manual_seed(seed)
    scores = torch.randn(steps, width, generator=g)
    open_ = torch.rand(steps, width, generator=g) > 0.2
    open_[:, :2] = True
    label = torch.multinomial(S.policy(scores, open_), 1, generator=g).squeeze(1)     # on policy
    return scores, open_, label, g


def _t(x: torch.Tensor) -> float:
    return float(x.mean() / (x.std() / len(x) ** 0.5))


def test_the_sharpening_projection_detects_a_planted_signal_and_is_null_without_one():
    scores, open_, label, g = _sampled_picks(13)
    noise = torch.randn(len(scores), generator=g, dtype=torch.float64)
    ones = torch.ones(len(scores), dtype=torch.float64)
    centred = S.sharpening(scores, open_).gather(1, label.unsqueeze(1)).squeeze(1)

    def read(advantage: torch.Tensor) -> float:
        direction, weight = S.outcome(scores, open_, label, advantage, ones)
        return _t(S.sharpening_projection(scores, open_, direction, weight))

    # the outcomes pay the picks the policy already prefers, under noise four times the signal
    assert read(0.25 * centred + noise) > 5.0
    assert read(-0.25 * centred + noise) < -5.0
    # outcomes that tell the picks nothing: no mean, with or without a constant baseline left in
    assert abs(read(noise)) < 3.0
    assert abs(read(noise + 0.7)) < 3.0


def test_the_sharpening_projection_is_the_gradient_along_scaling_the_scores():
    scores, open_, label, g = _sampled_picks(14, steps=40)
    advantage = torch.randn(len(scores), generator=g, dtype=torch.float64)
    ratio = torch.rand(len(scores), generator=g, dtype=torch.float64)
    direction, weight = S.outcome(scores, open_, label, advantage, ratio)
    got = S.sharpening_projection(scores, open_, direction, weight).sum()
    # d/d(eps) of the replaced objective, sum of ratio * advantage * log pi(pick), at scores * (1 + eps)
    eps = torch.zeros((), dtype=torch.float64, requires_grad=True)
    logp = S.log_policy(scores.double() * (1.0 + eps), open_).gather(1, label.unsqueeze(1)).squeeze(1)
    (want,) = torch.autograd.grad((ratio * advantage * logp).sum(), eps)
    assert got.item() == pytest.approx(want.item(), abs=1e-9)
    assert torch.all(S.sharpening(scores, open_)[~open_] == 0.0)


# --- interface version 7 -----------------------------------------------------------------


def test_an_answer_that_gives_no_label_is_kept_with_no_weight_and_counted():
    """Point 16: the asks of a `replay_failed` play, an answer that read hidden cards and a cut menu."""
    frame = _frame()
    seen: collections.Counter = collections.Counter()
    for seat in (0, 1):
        rec = S.game_record(frame, store.read_seat(frame, seat), span=64)
        for d in rec.decisions:
            if d.pos.unlearned is not None:
                assert d.weightless
                seen[f"unlearned:{d.pos.unlearned}"] += 1
        assert {k: n for k, n in rec.counts.items() if k.startswith("unlearned:")} == {
            f"unlearned:{w}": n for w, n in collections.Counter(
                d.pos.unlearned for d in rec.decisions if d.pos.unlearned).items()}
    assert seen["unlearned:replay_failed:illegal"] == 1 and seen["unlearned:reads_hidden"] == 1
    assert any(k.startswith("unlearned:trunc:") for k in seen)
    # with the replay's mark one of a replay that ended alike, the same ask is a label
    good = _with(frame, lambda rs: [r.update(m="replay") or r.pop("why") for r in rs
                                    if r["k"] == "mark" and r["m"] == "replay_failed"])
    rec = S.game_record(good, store.read_seat(good, 1), span=64)
    assert next(d for d in rec.decisions if d.pos.s == 42).pos.unlearned is None


def test_a_game_the_heuristic_played_too_much_of_gives_no_outcome():
    """`O-193`'s void rule: a share at its limit is allowed, and either share over its own is not."""
    rec = S.GameRecord("k", 0, [], "win", "", 1.0, {}, collections.Counter(
        {"choices": 100, "choice_by:fault": 5, "choice_by:handover": 2}))
    assert rec.outcome_void(0.05, 0.02) is None
    assert rec.outcome_void(0.04, 1.0) == "fallback" and rec.outcome_void(1.0, 0.01) == "handover"
    rec.score = None
    assert rec.outcome_void(1.0, 1.0) == "end:win"
