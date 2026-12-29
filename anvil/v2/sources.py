"""The decision record and the training sources (contracts 4.4, `O-079`, `O-098`).

v2 trains its policy on one signal at a time, from sources built to be swapped.
**A source gives the trainer a direction on the scores, and one expression turns
every source's direction into the loss** (4.4.3):

    loss = - sum over picks of  weight * <direction, scores>  / constant

The direction and the weight are held constant. A direction is over a pick's
open candidates, sums to zero and is zero on a closed one; a weight is not
negative. The constant is the recipe's and never a game's own length (4.4.10).

- **Imitation** (4.4.7): the teacher minus the current policy.
- **The outcome** (4.4.4): the advantage times the pick taken minus the current
  policy, weighted by one clipped importance ratio for the whole decision. The
  advantage is V-trace's with an explicit lambda (4.4.11).
- **The engine** (4.4.5): a target minus the current policy, where the target
  is a fixed reference with its mass on the searched options redistributed
  among them by their values at a temperature (`tilt_batch`).
  A two-option comparison is its case with two searched options (4.4.6).

Everything here runs in double precision through one shared softmax
(`policy`), so a divergence source is exactly zero where the student equals
its target (4.4.13).

The decision record (4.4.1) is what every source reads: a seat's game as
`GameRecord`, each ask a `Decision` with the picks in order and the candidates
open at each. A fault, a forced ask, a handover and a coverage answer have
weight zero in every source (4.4.12).

A teacher's answer is in the record only if it stood (interface version 6,
point 16; `O-193`): one whose action was undone or rolled back, whose call a
`redo` closed, or that a `drop` marks inside an action that stood is no label.
**The model's own answers are all in it,** the undone ones with their mark
(`Decision.stood`; `O-237`). Only plays and payments can fail, so a record
without the failed ones would push the policy by what it leaves out. An
undone answer has the advantage of what came of it, about the same position
again, and no penalty. The events such an ask caused stay in the history the
view gives later asks. The record counts the
seat's rows by who answered them, the `fault` rows before an answerless one
is dropped, and what did not stand by its mark (`GameRecord.counts`); it gives
the seat's share of fallbacks (fault rows) and of handovers, and says whether
the game gives an outcome (`gives_outcome`: a void game, a stop and a cap made
by the heuristic's payability probes give none, ADR-0147; nor does a game
whose fallbacks and handovers are over the shares the recipe allows,
`outcome_void`).

An answer that stood and teaches nothing (`Position.unlearned`, interface
version 7) is a weightless decision: its events, its place in the trace and
its counts stay, and no source learns from it.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2.store import Frame, Position, SeatGame

NEG = -1e9
TEACHERS = ("stock",)             # the answerers whose answers an imitation source may learn from
MODEL = "model"


# --- the decision record -------------------------------------------------------------


@dataclass
class Decision:
    """One ask of a seat with what was answered (contracts 4.4.1).

    `steps` are the decoder's steps of the applied answer, each with the
    candidates open at it. `mu_logp` is the generating network's log
    probability of each step, at its sampling temperature. `weightless` is
    true for an answer no source may learn from."""

    pos: Position
    index: int                               # the ask's place among the seat's asks
    by: str
    applied: dict[str, Any]
    tried: dict[str, Any] | None
    steps: list[B.Step]
    mu_logp: list[float] | None = None
    temperature: float | None = None
    greedy: bool = False

    @property
    def weightless(self) -> bool:
        return (self.by not in (MODEL,) + TEACHERS or not self.pos.decision
                or self.pos.unlearned is not None)

    @property
    def stood(self) -> bool:
        return self.pos.stood

    @property
    def on_policy_draw(self) -> bool:
        """Whether a model's answer was drawn from its policy as the trainer computes it: sampled, at
        temperature 1. The importance ratio of any other answer is not the one the outcome source needs."""
        return not self.greedy and self.temperature == 1.0

    @property
    def observed(self) -> bool:
        return "obs" in self.pos.ask


@dataclass
class GameRecord:
    """One seat's game as the sources read it: its decisions in order, its end
    kind and its score (ADR-0141), and the provenance the conventions ask for."""

    key: str
    seat: int
    decisions: list[Decision]
    end_kind: str
    end_cause: str
    score: float | None
    provenance: dict[str, Any] = field(default_factory=dict)
    # the seat's rows: `rows`, `by:<answerer>` for each answered row, `answerless` (a fault that applied no
    # answer), `unstood:<mark>` for each row of what did not stand, `unlearned:<why>` for each kept row that
    # gives no label, and `decisions` the rows kept
    counts: Counter = field(default_factory=Counter)

    @property
    def gives_outcome(self) -> bool:
        """Whether the game's end scores the seat: not a void game, not a stop, and not a probe cap."""
        return self.score is not None

    def share(self, by: str) -> float:
        """The share of the seat's choices (asks with more than one answer) that `by` answered."""
        n = self.counts["choices"]
        return self.counts[f"choice_by:{by}"] / n if n else 0.0

    @property
    def fallback_share(self) -> float:
        """The share of the seat's choices the heuristic answered after a fault."""
        return self.share("fault")

    @property
    def handover_share(self) -> float:
        return self.share("handover")

    def outcome_void(self, max_fallback: float, max_handover: float) -> str | None:
        """Why the game's end says nothing of the network that played it, or None (`O-193`): it has no score,
        or the heuristic answered too large a share of the seat's choices, after faults (`fallback`) or by a
        handover (`handover`). A share at its limit is allowed."""
        if not self.gives_outcome:
            return f"end:{self.end_kind}"
        if self.fallback_share > max_fallback:
            return "fallback"
        if self.handover_share > max_handover:
            return "handover"
        return None


def set_order(ask: dict[str, Any], picks: list[int], draw: Sequence[int]) -> list[int]:
    """A teacher's set in an order drawn from the seed `draw`, or in the view's where the ask's own limits close
    the drawn one."""
    drawn = [picks[i] for i in np.random.default_rng(draw).permutation(len(picks))]
    try:
        B.pick_steps(ask, drawn)
    except B.IllegalAnswer:
        return picks
    return drawn


def game_record(frame: Frame, game: SeatGame, span: int, salt: int | None = None) -> GameRecord:
    """A seat's decision record from its read game. A teacher's set has no
    order of its own: its picks are put in the order of the view's places, or,
    with a `salt`, in one drawn for the answer (`Recipe.any_order`)."""
    g = frame.game
    decisions = []
    counts: Counter = Counter()
    for i, pos in enumerate(game.positions):
        counts["rows"] += 1
        by = pos.answered_by
        if by is not None:
            counts[f"by:{by}"] += 1                 # a fault is counted before an answerless one is dropped
            if pos.decision:
                counts["choices"] += 1
                counts[f"choice_by:{by}"] += 1
        if not pos.stood:
            counts[f"unstood:{pos.unstood}"] += 1
            if by != MODEL:                         # what the engine undid is no label (point 16)
                continue
        if by is None or pos.answer is None or "ans" not in pos.answer:
            # A stopped game's open ask, or a fault that applied no answer the ask could hold:
            # neither is a row a source learns from.
            counts["answerless"] += 1
            continue
        ans = pos.answer["ans"]
        if by in TEACHERS and pos.ask["form"] == "set" and "picks" in ans:
            ans = {"picks": sorted(ans["picks"])}
            if salt is not None and len(ans["picks"]) > 1:
                ans = {"picks": set_order(pos.ask, ans["picks"], (salt, frame.g, game.seat, i))}
        if pos.unlearned is not None:
            counts[f"unlearned:{pos.unlearned}"] += 1
        mdl = pos.mdl or {}
        decisions.append(Decision(
            pos, i, by, ans, pos.tried, B.answer_steps(pos.ask, ans, span),
            mdl.get("logp"), mdl.get("temp"), bool(mdl.get("greedy"))))
    counts["decisions"] = len(decisions)
    seat = g["players"][game.seat]
    return GameRecord(
        game.frame_key, game.seat, decisions, game.outcome.kind, game.outcome.cause, game.score,
        {"source": frame.run, "worker": frame.worker, "game": frame.g, "seed": g.get("seed"),
         "fork_commit": g.get("fork_commit"), "pool": g.get("pool"), "fmt": g.get("fmt"),
         "answerer": seat.get("ans"), "deck": seat.get("deck"),
         "answerers": [p.get("ans") for p in g["players"]], "handover": g.get("handover"),
         "interface": g.get("iv"), "store_schema": g.get("sv")}, counts)


# --- one shared softmax ------------------------------------------------------------------


def log_policy(scores: torch.Tensor, open_: torch.Tensor) -> torch.Tensor:
    """The log of a policy over each step's open candidates, in double
    precision. The current policy, a teacher's and a reference's all come
    through here, so two that are equal are equal to the last bit."""
    s = scores.double().masked_fill(~open_, float("-inf"))
    return torch.log_softmax(s, -1)


def policy(scores: torch.Tensor, open_: torch.Tensor) -> torch.Tensor:
    """The current policy, held constant; zero on a closed candidate. (S, C)."""
    return log_policy(scores.detach(), open_).exp()


def one_hot(label: torch.Tensor, width: int) -> torch.Tensor:
    return torch.nn.functional.one_hot(label, width).double()


# --- the sources' directions -------------------------------------------------------------


def imitation(scores: torch.Tensor, open_: torch.Tensor, teacher: torch.Tensor,
              teacher_scores: bool = False, right: torch.Tensor | None = None) -> tuple[torch.Tensor, torch.Tensor]:
    """The teacher minus the current policy (4.4.7). `teacher` is the
    teacher's one answer as labels (S,), or, with `teacher_scores`, its own
    scores over the candidates (S, C), read through the shared softmax. With
    `right` (S, C) every candidate marked is as right as any other, as the
    picks of a set are: the target is the policy's own shares among them, so
    the direction is the gradient of the log of their summed probability. The
    weight is one for every pick."""
    if right is not None:
        target = policy(scores, open_ & right)
    elif teacher_scores:
        target = log_policy(teacher.detach(), open_).exp()
    else:
        target = one_hot(teacher, scores.shape[1])
    direction = (target - policy(scores, open_)).masked_fill(~open_, 0.0)
    return direction, torch.ones(scores.shape[0], dtype=torch.float64, device=scores.device)


def outcome(scores: torch.Tensor, open_: torch.Tensor, label: torch.Tensor,
            advantage: torch.Tensor, ratio: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """The advantage times the pick taken minus the current policy (4.4.4).
    `advantage` and `ratio` are a step's decision's: every pick of a decision
    takes the decision's one advantage and its one clipped ratio. A negative
    advantage is a direction away from the pick; the weight is the ratio."""
    step = one_hot(label, scores.shape[1]) - policy(scores, open_)
    direction = (advantage.detach().double().unsqueeze(-1) * step).masked_fill(~open_, 0.0)
    return direction, ratio.detach().double()


def tilt_batch(logp: torch.Tensor, q: torch.Tensor, s: torch.Tensor, temperature: float) -> torch.Tensor:
    """A reference policy with its mass on the candidates of S redistributed among them by their values, float64
    [B, C] for a batch of picks.

    logp: the reference's log-probabilities [B, C]; -inf on a padded or closed candidate. q: the
    values [B, C]; read only where `s` is set. s: bool [B, C], the members of S. A member with no
    reference probability or no finite value takes no part; a pick with fewer than two members
    left returns exp(logp). The temperature must be positive (infinity gives exp(logp))."""
    if not float(temperature) > 0.0:
        raise ValueError(f"the temperature must be positive, not {temperature!r}")
    lp = logp.double()
    qd = q.double()
    eff = s.bool() & torch.isfinite(lp) & torch.isfinite(qd)
    neg = torch.full_like(lp, float("-inf"))
    qmax = torch.where(eff, qd, neg).max(dim=-1, keepdim=True).values
    # the member with the highest value has w = 0, so equal values give w = 0 everywhere and y = p
    w = torch.where(eff, (qd - qmax) / float(temperature), torch.zeros_like(lp))
    tilted = torch.logsumexp(torch.where(eff, lp + w, neg), dim=-1, keepdim=True)
    mass = torch.logsumexp(torch.where(eff, lp, neg), dim=-1, keepdim=True)
    on = eff.sum(dim=-1, keepdim=True) >= 2
    logy = torch.where(eff & on, lp + w - (tilted - mass), lp)
    return torch.exp(logy)


def engine_target(reference_scores: torch.Tensor, open_: torch.Tensor, searched: torch.Tensor,
                  values: torch.Tensor, temperature: float) -> torch.Tensor:
    """The engine source's target (4.4.5): the reference policy with its mass
    on the searched candidates redistributed among them by their values at the
    temperature; on every other candidate, and at a step with fewer than two
    searched candidates, the reference itself. The reference is given as its
    scores, in full precision, and is read through the shared softmax."""
    lp = log_policy(reference_scores.detach(), open_)
    return tilt_batch(lp, values.double(), searched & open_, temperature)


def engine(scores: torch.Tensor, open_: torch.Tensor, reference_scores: torch.Tensor,
           searched: torch.Tensor, values: torch.Tensor,
           temperature: float) -> tuple[torch.Tensor, torch.Tensor]:
    """A target minus the current policy (4.4.5). The reference is fixed for a
    round and is never the current policy."""
    target = engine_target(reference_scores, open_, searched, values, temperature)
    direction = (target - policy(scores, open_)).masked_fill(~open_, 0.0)
    return direction, torch.ones(scores.shape[0], dtype=torch.float64, device=scores.device)


def policy_loss(scores: torch.Tensor, direction: torch.Tensor, weight: torch.Tensor,
                constant: float) -> torch.Tensor:
    """The trainer's one policy loss (4.4.3). Its negative gradient on a
    pick's scores is the weight times the direction over the constant."""
    d = (weight.detach().double().unsqueeze(-1) * direction.detach().double())
    return -(d * scores.double().masked_fill(d == 0, 0.0)).sum() / constant


# --- the outcome's return ------------------------------------------------------------------


@dataclass
class Trace:
    """V-trace over one seat's positions (4.4.11): the value targets and the
    advantages, and the clipped ratio that weights each decision."""

    target: torch.Tensor          # (T,) the value head's target at each position
    advantage: torch.Tensor       # (T,)
    ratio: torch.Tensor           # (T,) the clipped ratio on the policy's step


def vtrace(values: torch.Tensor, log_ratio: torch.Tensor, acted: torch.Tensor, score: float,
           lam: float, rho_clip: float = 1.0, c_clip: float = 1.0,
           chosen: torch.Tensor | None = None) -> Trace:
    """V-trace with an explicit lambda over one seat's positions in order.

    `values` (T,) are the current value head's at each position. `log_ratio`
    (T,) is the log of the current policy's probability of the whole decision
    over the generating network's, the sum over its picks. `acted` (T,) marks
    the model's own decisions; anywhere else the transition is a step of the
    environment and has no ratio (a fault, a forced ask, a handover, a
    skipped priority ask). The only reward is the seat's score at the end
    (ADR-0141), and there is no discount.

    The trace coefficient is lambda times the clipped ratio, the ratio on the
    temporal-difference term is clipped apart from it, and the advantage
    bootstraps from the next value mixed with the next trace target by
    lambda, which on policy makes it the lambda-return minus the value.

    The trace does not advance on an ask with one answer (interface version
    7, point 17). `chosen` (T,) marks the asks with more than one: the trace
    runs over them alone, so how many forced asks stand between two decisions
    changes neither one's return. A forced ask takes the value target of the
    next decision, or the score after the last, and has no advantage."""
    if chosen is not None and not bool(chosen.all()):
        at = chosen.nonzero().squeeze(1)
        t = vtrace(values[at], log_ratio[at], acted[at], score, lam, rho_clip, c_clip)
        after = torch.cumsum(chosen.flip(0).long(), 0).flip(0)         # the decisions from each position on
        ends = torch.cat([t.target, t.target.new_tensor([score])])
        target = ends[len(at) - after]
        advantage, ratio = torch.zeros_like(target), torch.ones_like(target)
        advantage[at], ratio[at] = t.advantage, t.ratio
        return Trace(target, advantage, ratio)
    v = values.detach().double()
    n = v.shape[0]
    ratio = torch.where(acted, log_ratio.detach().double().exp(), torch.ones_like(v))
    rho = ratio.clamp(max=rho_clip)
    c = lam * ratio.clamp(max=c_clip)
    nxt = torch.cat([v[1:], v.new_tensor([score])])           # the value after each position
    delta = rho * (nxt - v)
    target = torch.empty_like(v)
    ahead = v.new_tensor(0.0)                                  # v_{t+1} - V_{t+1}; zero at the end
    for t in range(n - 1, -1, -1):
        ahead = delta[t] + c[t] * ahead
        target[t] = v[t] + ahead
    nxt_target = torch.cat([target[1:], v.new_tensor([score])])
    advantage = lam * nxt_target + (1.0 - lam) * nxt - v
    return Trace(target, advantage, rho)


def lambda_return(values: Sequence[float], score: float, lam: float) -> list[float]:
    """The lambda-return of each position by its definition, for the test
    that V-trace on policy is this: the last position's return is the score,
    and each earlier one mixes the next value with the next return by lambda."""
    n = len(values)
    out = [float(score)] * n
    for t in range(n - 2, -1, -1):
        out[t] = (1.0 - lam) * values[t + 1] + lam * out[t + 1]
    return out


def decision_log_ratio(scores: torch.Tensor, open_: torch.Tensor, label: torch.Tensor,
                       step_of: torch.Tensor, n_decisions: int,
                       mu_logp: torch.Tensor) -> torch.Tensor:
    """For each decision, the log of the current policy's probability of its
    whole answer over the generating network's: one ratio for the decision,
    the product over its picks (4.4.4). `step_of` (S,) names each step's
    decision and `mu_logp` (S,) is the generator's log probability of it."""
    lp = log_policy(scores.detach(), open_).gather(1, label.unsqueeze(1)).squeeze(1)
    out = torch.zeros(n_decisions, dtype=torch.float64, device=scores.device)
    return out.index_add(0, step_of, lp - mu_logp.double())


def value_loss(logit: torch.Tensor, target: torch.Tensor, weight: torch.Tensor,
               constant: float) -> torch.Tensor:
    """The value head's own loss (4.4.14): the cross-entropy between the
    seat's score target, a number from 0 to 1, and the head's sigmoid."""
    t = target.detach().double().clamp(0.0, 1.0)
    loss = torch.nn.functional.binary_cross_entropy_with_logits(logit.double(), t, reduction="none")
    return (loss * weight.double()).sum() / constant


def value_pull(logit: torch.Tensor, near: torch.Tensor, constant: float) -> torch.Tensor:
    """The pull that keeps the values of neighbouring choices together: the squared difference of their logits.
    `near` (B, 2) are the logits of the choice before and the one after, held constant, and NaN where there is none.
    Each pair is met from both its ends, so the gradient over a game is that of the sum over its pairs of the squared
    difference, however the game is cut into parts; the figure is twice that sum."""
    gap = logit.double().unsqueeze(1) - near.detach().double()
    return torch.where(near.isnan(), 0.0, gap).square().sum() / constant


def neighbours(logit: torch.Tensor, chosen: torch.Tensor) -> torch.Tensor:
    """`value_pull`'s `near` for a seat-game's positions in order: the logits of the asks with more than one answer
    just before and after each such ask. (T,) -> (T, 2)."""
    near = torch.full((len(logit), 2), float("nan"), dtype=torch.float64, device=logit.device)
    at = chosen.nonzero().squeeze(1)
    near[at[1:], 0], near[at[:-1], 1] = logit.detach()[at[:-1]].double(), logit.detach()[at[1:]].double()
    return near


def entropy(scores: torch.Tensor, open_: torch.Tensor) -> torch.Tensor:
    """Each step's entropy over its open candidates. (S,)."""
    lp = log_policy(scores, open_)
    return -(lp.exp() * lp.masked_fill(~open_, 0.0)).sum(-1)


# --- the gradient probe's positive control ---------------------------------------------------


def sharpening(scores: torch.Tensor, open_: torch.Tensor) -> torch.Tensor:
    """The direction on a step's scores that sharpens its policy: the scores
    less their mean under the policy, zero on a closed candidate. It is what
    scaling every score up by a little does to them. (S, C)."""
    p = policy(scores, open_)
    s = scores.detach().double().masked_fill(~open_, 0.0)
    return (s - (p * s).sum(-1, keepdim=True)).masked_fill(~open_, 0.0)


def sharpening_projection(scores: torch.Tensor, open_: torch.Tensor, direction: torch.Tensor,
                          weight: torch.Tensor) -> torch.Tensor:
    """Each step's weighted direction along the sharpening direction (`O-076`).

    For the outcome's direction with picks drawn from the policy, its mean is
    the covariance, under the policy, of the advantage with the scores: zero
    when the advantage tells the picks nothing, positive when the policy
    already leans the way the outcomes pay. It is the probe's positive
    control because it is one number a pick, with a known sign, where the
    whole gradient is a mean hidden in its own variance. (S,)."""
    return weight.double() * (direction.double() * sharpening(scores, open_)).sum(-1)
