"""The lookahead pilot's loss: an AnvilNet student anchored to a frozen AnvilNet
teacher at every policy factor, with the priority choice tilted toward the
search's values where a window carries a tilt (docs/design/v2-lookahead-pilot.md).

Teacher and student are the same architecture and run teacher-forced on one
batch, both forced along the stored game's own picks, both without the carry.
At every decision factor the loss is the forward divergence from a target
distribution to the student's over the same legal candidates. The target is
the teacher's distribution, except at the priority choice of a tilted window,
where it is the batch's `tilt_y`. A window's factors are summed and the batch
is averaged over windows, each window at equal weight.

The factors, and the rows each is read on:

    choose     the priority pick                    priority windows without a tilt, with choice_on
               (choose_act: those where the teacher's top candidate is not
               pass; a read-out of the same term, not an added term)
    tilt       the priority pick against tilt_y     priority windows with a tilt
               (tilt_teacher: the same windows against the teacher; a read-out)
    target     each target slot up to and with stop casts with a resolved label
    tuck       the mulligan tuck's slots            tuck windows
    x          the X class                          casts that carry an X
    mull_keep  the mulligan keep                    keep windows
    trigger    the optional trigger, both callbacks trigger windows
    binary     the binary ask                       binary windows
    number     the number ask                       unforced number windows
    atk        whether a row attacks                every attack row
    atk_cnt    how many of a row's group attack     rows that attacked
    atk_tgt    the defender                         rows that attacked
    blk        which attacker a row blocks          every block row
    blk_cnt    how many of a row's group block      rows that blocked
    surf_*     each option-set slot, by shape       surface windows

The masks follow the stored path, as the served net reads its heads: the count
and the defender of a row are read only when the row attacks, the block count
only when it blocks. A factor is read on real choices only: an element with
one open candidate agrees by construction and is left out of the loss and the
counts. The value head and the allocation head carry no loss; `value_abs` and
`alloc_abs` read out how far their outputs moved.

The gradient at equality. The objective this module returns is a surrogate:
the sum over elements of the student's logit times the detached residual
(the student's probability minus the target's), so its gradient with respect
to the student's logits is that residual. Both probabilities come from one
function (`_probs`, `torch.sigmoid`) on the two nets' logits, so when the
logits are bitwise equal the residual is exactly zero, every gradient behind
it is exactly zero, and Adam takes no step. An ordinary differentiable
divergence leaves rounding residue near 2e-8 there, which Adam's
normalisation turns into a step of most of the learning rate
(docs/ops/neon-lookahead-plan2-review-2026-12-13.md, finding 2). `exact=False`
computes that ordinary form; the identity test uses it to measure the
movement the surrogate removes. The divergences in the returned stats are
computed apart from the surrogate, in float64, and carry no gradient.

The equality holds only when both nets run one numerical path: the same
training mode, the same autocast setting and the same attention path
(`lookahead_distill.same_path`).

The tilt (the contract with anvil.training.lookahead_data). A batch may carry
`tilt_on` (bool, [B]), `tilt_s` (bool, [B, C], the members of S) and `tilt_y`
(float, [B, C]: a full distribution over the collated candidate axis, valid
where `tilt_on`, filled by `attach_tilt`). A batch without `tilt_on` is all
anchor. `tilt_y` is read only when the caller says it was filled
(`need_tilt_y`); a `tilt_y` nothing filled is never read. Outside S the
target is the teacher's own distribution, so with `tilt_s` in the batch the
loss takes it there from `_probs` on the teacher's logits, the function the
student's side uses, and `tilt_y` gives only the shape inside S, scaled to the
teacher's mass on S. The residual outside S on a tilted window is then exactly
zero at equality, as it is on every anchored factor. A `tilt_y` that departs
from the teacher's distribution outside S by more than 1e-5 is refused.

The choice (`choice_on`, bool [B]; every window when the key is absent). A
priority window with `choice_on` false (an answered forced ask or veto retry)
carries no priority-choice term; its target, X and every other factor are
anchored as on any window. A tilted window must have `choice_on`.

`per_window`, when given a dict, receives each factor's divergence, real
choices and agreements a window (float64 [B] each), for errors clustered by
matchup, and the factor's effective mask (bool, the factor's own shape: the
real choices it was read on), which the evaluator's population fingerprint
hashes.
"""

from __future__ import annotations

import torch
from torch.nn import functional as F

from anvil.training.dataset import TASKS
from anvil.training.scorer_loss import merge_stats, summarize

__all__ = ["ANCHORED", "DIVERGENCES", "NOT_DIVERGENCES", "READ_OUTS", "lookahead_loss", "merge_stats",
           "served_factors", "summarize"]

_TASK_NAME = {v: k for k, v in TASKS.items()}
_SURF_IDS = [v for k, v in TASKS.items() if k.startswith("surf_")]
_YESNO = ("mull_keep", "trigger", "binary")
_OPEN = -1e8  # a logit above this is an open candidate
_OUTSIDE_S_TOL = 1e-5  # how far tilt_y may sit from the teacher's distribution outside S

_BASE = ("choose", "target", "tuck", "x", *_YESNO, "number", "atk", "atk_cnt", "atk_tgt", "blk", "blk_cnt")
# every factor the loss can train toward the teacher, by its name in the stats; a checkpoint
# serves the surfaces its config names (`served_factors`), and the others have no windows
ANCHORED = (*_BASE, *(k for k in TASKS if k.startswith("surf_")))
# stats that are read out and never trained on, or that are not a factor's divergence
READ_OUTS = ("choose_act", "tilt_teacher", "value_abs", "alloc_abs", "loss", "win_tilt", "win_anchor",
             "gnorm_tilt", "gnorm_anchor")
# the stats that are one factor's divergence a real choice, and those that are not
DIVERGENCES = (*ANCHORED, "tilt", "choose_act", "tilt_teacher")
NOT_DIVERGENCES = ("value_abs", "alloc_abs", "loss", "win_tilt", "win_anchor", "gnorm_tilt", "gnorm_anchor")


def served_factors(surface_tasks: "str | None") -> tuple[str, ...]:
    """The anchored factors a checkpoint serves: every factor but the surfaces, and the surfaces its
    config's `surface_tasks` names."""
    names = {t for t in str(surface_tasks or "").split(",") if t}
    return (*_BASE, *(k for k in ANCHORED if k.startswith("surf_") and k in names))


def _probs(lg: torch.Tensor) -> torch.Tensor:
    """The one softmax both nets' logits pass through; float64 in, float64 out."""
    return torch.softmax(lg, -1)


class _Acc:
    """Collects the surrogate, each factor's (divergence, real choices, agreements) and each
    window's divergence."""

    def __init__(self, b: int, dev, exact: bool, only: "set[str] | None" = None,
                 per_window: "dict | None" = None):
        self.b, self.exact, self.only, self.per_window = b, exact, only, per_window
        self.objective = torch.zeros((), device=dev)
        self.window = torch.zeros(b, dtype=torch.float64, device=dev)
        self.gsq = {"anchor": torch.zeros((), dtype=torch.float64, device=dev),
                    "tilt": torch.zeros((), dtype=torch.float64, device=dev)}
        self.names: list[str] = []
        self.rows: list[torch.Tensor] = []

    def _add(self, name: str, kl: torch.Tensor, agree: torch.Tensor, mask: torch.Tensor, train: bool) -> None:
        kl = (kl.detach() * mask).reshape(self.b, -1).sum(1)
        if train:
            self.window = self.window + kl
        self.names.append(name)
        self.rows.append(torch.stack([kl.sum(), mask.sum().double(), (agree & mask).sum().double()]))
        if self.per_window is not None:
            self.per_window[name] = (kl, mask.reshape(self.b, -1).sum(1).double(),
                                     (agree & mask).reshape(self.b, -1).sum(1).double(), mask.detach())

    def _train(self, s_lg: torch.Tensor, resid: torch.Tensor, weight: torch.Tensor, closed, stratum: str) -> None:
        """Adds logit x residual. `weight` is the mask as float64, already at the residual's shape."""
        w = resid * weight / self.b
        self.gsq[stratum] = self.gsq[stratum] + (w * w).sum()
        s = s_lg.float()
        if closed is not None:
            s = s.masked_fill(closed, 0.0)  # a closed logit is a constant; its residual is zero
        self.objective = self.objective + (s * w.to(s.dtype)).sum()

    def cat(self, name: str, t_lg: torch.Tensor, s_lg: torch.Tensor, mask: torch.Tensor, train: bool = True,
            target: "torch.Tensor | None" = None, stratum: str = "anchor") -> None:
        """A categorical factor over the last dim. `target` (float64 probabilities) stands in for
        the teacher's distribution; the teacher's logits still say which candidates are open."""
        t64, s64 = t_lg.detach().double(), s_lg.detach().double()
        is_open = t64 > _OPEN
        mask = mask & (is_open.sum(-1) > 1)  # a real choice
        s_lp = torch.log_softmax(s64, -1)
        if target is None:
            y = _probs(t64)
            kl = (y * (torch.log_softmax(t64, -1) - s_lp)).masked_fill(y <= 0, 0.0).sum(-1)
            agree = t_lg.argmax(-1) == s_lg.argmax(-1)
        else:
            y = target
            kl = (torch.xlogy(y, y) - y * s_lp).masked_fill(y <= 0, 0.0).sum(-1)
            agree = y.argmax(-1) == s_lg.argmax(-1)
        train = train and (self.only is None or name in self.only)
        self._add(name, kl, agree, mask, train)
        if not train:
            return
        if self.exact:
            self._train(s_lg, _probs(s64) - y, mask.unsqueeze(-1).double(), ~is_open, stratum)
        else:
            # the ordinary differentiable form, in the student's own precision
            lp = torch.log_softmax(s_lg.float(), -1)
            yf = y.float()
            term = (torch.xlogy(yf, yf) - yf * lp).masked_fill(yf <= 0, 0.0).sum(-1)
            self.objective = self.objective + (term * mask).sum() / self.b

    def bern(self, name: str, t: torch.Tensor, s: torch.Tensor, mask: torch.Tensor, train: bool = True) -> None:
        """A yes/no factor from one logit a net."""
        t64, s64 = t.detach().double(), s.detach().double()
        p = torch.sigmoid(t64)
        kl = p * (F.logsigmoid(t64) - F.logsigmoid(s64)) + (1 - p) * (F.logsigmoid(-t64) - F.logsigmoid(-s64))
        train = train and (self.only is None or name in self.only)
        self._add(name, kl, (t > 0) == (s > 0), mask, train)
        if not train:
            return
        if self.exact:
            self._train(s, torch.sigmoid(s64) - p, mask.double(), None, "anchor")
        else:
            tf, sf = t.detach().float(), s.float()
            pf = torch.sigmoid(tf)
            term = pf * (F.logsigmoid(tf) - F.logsigmoid(sf)) + (1 - pf) * (F.logsigmoid(-tf) - F.logsigmoid(-sf))
            self.objective = self.objective + (term * mask).sum() / self.b

    def stats(self) -> dict[str, tuple[float, float, float]]:
        vals = torch.stack(self.rows).tolist() if self.rows else []
        return {n: (v[0], v[1], v[2]) for n, v in zip(self.names, vals)}


def _tilt_target(batch: dict, t_lg: torch.Tensor, tilt_on: torch.Tensor) -> torch.Tensor:
    """The target as float64 probabilities over the collated candidate axis: the teacher's own
    distribution on windows without a tilt; on a tilted window `tilt_y`, checked. With `tilt_s`
    the target outside S is the teacher's `_probs` itself and inside S `tilt_y`'s shape at the
    teacher's mass on S (the module docstring); without it `tilt_y` is brought to sum one."""
    if "tilt_y" not in batch:
        raise ValueError("a batch with tilted windows carries no tilt_y (lookahead_data.attach_tilt fills it)")
    t64 = t_lg.detach().double()
    is_open = t64 > _OPEN
    y = batch["tilt_y"].double()
    if y.shape != t64.shape:
        raise ValueError(f"tilt_y is {tuple(y.shape)} and the candidate axis is {tuple(t64.shape)}")
    rows = y[tilt_on]
    open_rows = is_open[tilt_on]
    total = rows.sum(-1)
    bad = (~torch.isfinite(rows).all(-1) | (rows < 0).any(-1) | (rows.masked_fill(open_rows, 0.0).sum(-1) > 1e-6)
           | ((total - 1).abs() > 1e-3))
    if bool(bad.any()):
        raise ValueError(f"tilt_y is not a distribution over the open candidates on {int(bad.sum())} of "
                         f"{int(tilt_on.sum())} tilted windows")
    p = _probs(t64)
    y = y.masked_fill(~is_open, 0.0)
    s = batch.get("tilt_s")
    if s is None:
        y = y / y.sum(-1, keepdim=True).clamp(min=1e-300)
    else:
        s = s.bool() & is_open
        if s.shape != y.shape:
            raise ValueError(f"tilt_s is {tuple(s.shape)} and the candidate axis is {tuple(y.shape)}")
        off = ((y - p).abs() * (~s & tilt_on.unsqueeze(-1))).amax() if bool(tilt_on.any()) else y.new_zeros(())
        if float(off) > _OUTSIDE_S_TOL:
            raise ValueError(f"tilt_y departs from the teacher's distribution outside S by {float(off):.3g}")
        mass = (p * s).sum(-1, keepdim=True)
        in_s = (y * s).sum(-1, keepdim=True)
        y = torch.where(s, y * (mass / in_s.clamp(min=1e-300)), p)
    return torch.where(tilt_on.unsqueeze(-1), y, p)


def lookahead_loss(t_out: dict, s_out: dict, batch: dict, exact: bool = True, need_tilt_y: bool = True,
                   only: "set[str] | None" = None, per_window: "dict | None" = None) -> tuple[torch.Tensor, dict]:
    """Returns (objective, stats). The objective is what the trainer backpropagates; its value is
    not the loss. stats[name] = (sum, count, agreements) as floats, for
    `merge_stats` and `summarize`: a factor's divergence sum, its real choices and those where
    the top candidates agree; `loss`, the batch's divergence sum over its windows; `win_tilt`
    and `win_anchor`, the same split by whether the window carries a tilt; `gnorm_tilt` and
    `gnorm_anchor`, the norm of the gradient at the logits from the tilted factor and from every
    anchored one (exact form only; count one a batch).

    need_tilt_y says the batch's `tilt_y` was filled for its tilted windows. With it false (an
    evaluation without a temperature) `tilt_y` is not read, whatever the batch holds: the tilted
    windows are read against the teacher alone and add nothing. `only` names the factors that
    train, every other one being read out; the gradient-coverage test takes one factor at a time
    with it. `per_window` (the module docstring)."""
    task = batch["task"]
    b = task.shape[0]
    acc = _Acc(b, task.device, exact, only, per_window)

    prio = task == TASKS["priority"]
    t_pl, s_pl = t_out["policy_logits"], s_out["policy_logits"]
    tilt_on = batch.get("tilt_on")
    if tilt_on is None:
        tilt_on = torch.zeros_like(prio)
    tilt_on = tilt_on.bool()
    choice_on = batch.get("choice_on")
    choice_on = torch.ones_like(prio) if choice_on is None else choice_on.bool()
    if bool((tilt_on & ~prio).any()):
        raise ValueError("tilt_on marks a window that is not a priority window")
    if bool((tilt_on & ~choice_on).any()):
        raise ValueError("a tilted window has choice_on false: the tilt is a priority-choice loss")
    choice = prio & choice_on
    acc.cat("choose", t_pl, s_pl, choice & ~tilt_on)
    acc.cat("choose_act", t_pl, s_pl, choice & ~tilt_on & (t_pl.argmax(-1) > 0), train=False)
    if bool(tilt_on.any()):
        if need_tilt_y:
            acc.cat("tilt", t_pl, s_pl, tilt_on, target=_tilt_target(batch, t_pl, tilt_on), stratum="tilt")
        acc.cat("tilt_teacher", t_pl, s_pl, tilt_on, train=False)

    slots = batch["tgt_labels"] >= 0
    acc.cat("target", t_out["tgt_logits"], s_out["tgt_logits"], slots & prio.unsqueeze(-1))
    acc.cat("tuck", t_out["tgt_logits"], s_out["tgt_logits"], slots & (task == TASKS["mull_tuck"]).unsqueeze(-1))
    acc.cat("x", t_out["x_logits"], s_out["x_logits"], batch["x_val"] >= 0)

    asked = batch["bool_label"] >= 0
    for name in _YESNO:
        acc.bern(name, t_out["bool_logit"], s_out["bool_logit"], asked & (task == TASKS[name]))
    acc.cat("number", t_out["num_logits"], s_out["num_logits"], (batch["num_label"] >= 0) & (batch["forced"] == 0))

    # combat: the four heads, each on the rows the served net reads it on
    real = batch["cmb_rows"] >= 0
    atk_rows = real & (task == TASKS["attack"]).unsqueeze(-1)
    blk_rows = real & (task == TASKS["block"]).unsqueeze(-1)
    attacked = atk_rows & (batch["atk_label"] == 1)
    acc.bern("atk", t_out["atk_logits"], s_out["atk_logits"], atk_rows)
    acc.cat("atk_cnt", t_out["cmb_count_logits"], s_out["cmb_count_logits"], attacked)
    acc.cat("atk_tgt", t_out["atk_tgt_logits"], s_out["atk_tgt_logits"], attacked)
    acc.cat("blk", t_out["blk_logits"], s_out["blk_logits"], blk_rows)
    acc.cat("blk_cnt", t_out["cmb_count_logits"], s_out["cmb_count_logits"],
            blk_rows & (batch["cmb_count_label"] >= 0))

    if "surf_logits" in s_out:
        sl = batch["surf_labels"] >= 0
        for tid in _SURF_IDS:
            acc.cat(_TASK_NAME[tid], t_out["surf_logits"], s_out["surf_logits"], sl & (task == tid).unsqueeze(-1))

    stats = acc.stats()
    with torch.no_grad():
        n_tilt = tilt_on.sum().double()
        tail = torch.stack([
            acc.window.sum(), (acc.window * tilt_on).sum(), n_tilt, (acc.window * ~tilt_on).sum(),
            (torch.sigmoid(t_out["value_logit"].double()) - torch.sigmoid(s_out["value_logit"].double())).abs().sum(),
            (torch.sigmoid(t_out["alloc"].double()) - torch.sigmoid(s_out["alloc"].double())).abs().sum(),
            acc.gsq["tilt"].sqrt(), acc.gsq["anchor"].sqrt(),
        ]).tolist()
    stats["loss"] = (tail[0], float(b), 0.0)
    stats["win_tilt"] = (tail[1], tail[2], 0.0)
    stats["win_anchor"] = (tail[3], float(b) - tail[2], 0.0)
    stats["value_abs"] = (tail[4], float(b), 0.0)
    stats["alloc_abs"] = (tail[5], float(b), 0.0)
    if exact:
        stats["gnorm_tilt"] = (tail[6], 1.0, 0.0)
        stats["gnorm_anchor"] = (tail[7], 1.0, 0.0)
    return acc.objective, stats
