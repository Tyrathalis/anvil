"""The scorer pilot's distillation loss (docs/design/v2-scorer-pilot.md).

The teacher (AnvilNet) and the student (ScorerNet) run teacher-forced on one
batch, both forced along the stored game's own picks. At every decision factor
the loss is the divergence from the teacher's distribution to the student's
over the same legal candidates. A window's factors are summed, which is the
divergence between the two nets' distributions over the whole answer along the
stored path, and the batch is averaged over windows.

The factors, and the rows each is read on:

    choose    the priority pick                      priority windows
              (choose_act: those where the teacher's top candidate is not
              pass; a read-out of the same term, not an added term)
    target    each target slot up to and with stop   casts with a resolved label
    tuck      the mulligan tuck's slots              tuck windows
    x         the X class                            casts that carry an X
    yesno     mulligan keep, optional trigger, binary
    number    the number ask                         unforced number windows
    atk_n     how many of a row's group attack       every attack row
              (atk_n_served, in evaluation only: the same term with
              agreement read as each net is served, attack or not and then
              how many; atk_n's agreement compares the modes of the joint
              number)
    atk_tgt   the defender                           rows that attacked
    blk       which attacker a row blocks            every block row
    blk_n     how many of a blocking group block     blocking groups above one
    surf_*    each option-set slot, by answer shape  surface windows
    value     the win probability                    every window

Every factor is read on real choices only: an element with one open candidate
(a pass-only window, the stop after a surface's last allowed pick, the one
legal defender) agrees by construction and adds nothing to the loss, so it is
left out of the counts as well.

AnvilNet has an attack head and a count head; `teacher_attack_number` joins
them into the one distribution the scorer's attack number answers.
"""

from __future__ import annotations

import math

import torch
from torch.nn import functional as F

from anvil.policy.scorer import teacher_attack_number
from anvil.training.dataset import TASKS

_TASK_NAME = {v: k for k, v in TASKS.items()}
_SURF_IDS = [v for k, v in TASKS.items() if k.startswith("surf_")]
_OPEN = -1e8  # a logit above this is an open candidate


def _kl(t_lp: torch.Tensor, s_lp: torch.Tensor) -> torch.Tensor:
    """sum_k p_t (log p_t - log p_s) over the last dim; a candidate the
    teacher gives no mass adds nothing."""
    p = t_lp.exp()
    return (p * (t_lp - s_lp)).masked_fill(p <= 0, 0.0).sum(-1)


def _bern_kl(t: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
    p = torch.sigmoid(t)
    return p * (F.logsigmoid(t) - F.logsigmoid(s)) + (1 - p) * (F.logsigmoid(-t) - F.logsigmoid(-s))


class _Acc:
    def __init__(self, dev):
        self.total = torch.zeros((), device=dev)
        self.stats: dict[str, tuple[float, float, float]] = {}

    def add(self, name: str, kl: torch.Tensor, agree: torch.Tensor, mask: torch.Tensor, train: bool = True) -> None:
        m = mask.to(kl.dtype)
        if train:
            self.total = self.total + (kl * m).sum()
        self.stats[name] = (float((kl.detach() * m).sum()), float(m.sum()), float((agree & mask).sum()))

    def cat(self, name: str, t_lg: torch.Tensor, s_lg: torch.Tensor, mask: torch.Tensor, train: bool = True) -> None:
        t_lg, s_lg = t_lg.float(), s_lg.float()
        mask = mask & ((t_lg > _OPEN).sum(-1) > 1)  # a real choice
        self.add(name, _kl(torch.log_softmax(t_lg, -1), torch.log_softmax(s_lg, -1)),
                 t_lg.argmax(-1) == s_lg.argmax(-1), mask, train)

    def lp(self, name: str, t_lp: torch.Tensor, s_lg: torch.Tensor, mask: torch.Tensor, train: bool = True) -> None:
        """A teacher given as log-probabilities (closed candidates at -inf)."""
        s_lp = torch.log_softmax(s_lg.float(), -1)
        mask = mask & ((t_lp > _OPEN).sum(-1) > 1)
        self.add(name, _kl(t_lp, s_lp), t_lp.argmax(-1) == s_lp.argmax(-1), mask, train)


def _served_number(lg: torch.Tensor) -> torch.Tensor:
    """The scorer's attack number as ScorerNet.combat serves it: none unless the numbers above
    zero together outweigh zero, then the likeliest of them."""
    yes = torch.logsumexp(lg[..., 1:], dim=-1) > lg[..., 0]
    return torch.where(yes, lg[..., 1:].argmax(-1) + 1, torch.zeros_like(yes, dtype=torch.int64))


def _teacher_served_number(atk_logits: torch.Tensor, cnt_logits: torch.Tensor, k: int) -> torch.Tensor:
    """The teacher's attack number as AnvilNet.act serves it, from its two heads: none unless the
    attack logit is above zero, then the count head's likeliest of 1..k."""
    count = cnt_logits.float()[..., :k].argmax(-1) + 1
    return torch.where(atk_logits.float() > 0, count, torch.zeros_like(count))


def _combat(acc: _Acc, t_out: dict, logits: dict, batch: dict, suffix: str = "", train: bool = True,
            served: bool = False) -> None:
    """The combat factors of `logits` (the scorer's layouts) against the
    teacher's heads. A row's second factor is read only when it is there.
    `served` adds the read-out `atk_n_served`."""
    task = batch["task"]
    k = logits["atk_n_logits"].shape[-1] - 1
    real = batch["cmb_rows"] >= 0
    atk_rows = real & (task == TASKS["attack"]).unsqueeze(-1)
    blk_rows = real & (task == TASKS["block"]).unsqueeze(-1)
    t_n = teacher_attack_number(t_out["atk_logits"], t_out["cmb_count_logits"], batch["cmb_count"], k)
    acc.lp("atk_n" + suffix, t_n, logits["atk_n_logits"], atk_rows, train)
    if served:
        with torch.no_grad():
            kl_sum, n, _ = acc.stats["atk_n" + suffix]
            same = (_teacher_served_number(t_out["atk_logits"], t_out["cmb_count_logits"], k)
                    == _served_number(logits["atk_n_logits"].float()))
            acc.stats["atk_n_served" + suffix] = (
                kl_sum, n, float((same & atk_rows & ((t_n > _OPEN).sum(-1) > 1)).sum()))
    acc.cat("blk" + suffix, t_out["blk_logits"], logits["blk_logits"], blk_rows, train)
    if "atk_tgt_logits" not in logits:
        return
    acc.cat("atk_tgt" + suffix, t_out["atk_tgt_logits"], logits["atk_tgt_logits"],
            atk_rows & (batch["atk_label"] == 1), train)
    t_c = torch.log_softmax(t_out["cmb_count_logits"].float(), -1)[..., :k]
    t_c = t_c.masked_fill(t_c < _OPEN, -math.inf)
    t_c = torch.cat([torch.full_like(t_c[..., :1], -math.inf), t_c], dim=-1)
    # a group whose blockers split across attackers has no stored block pick:
    # its count would be asked after a pick the decode never made
    acc.lp("blk_n" + suffix, t_c, logits["blk_n_logits"],
           blk_rows & (batch["cmb_count_label"] >= 0) & (batch["blk_label"] >= 0), train)


def distill_loss(t_out: dict, s_out: dict, batch: dict, value_weight: float = 1.0,
                 free_combat: "dict | None" = None, served: bool = False) -> tuple[torch.Tensor, dict]:
    """Returns (loss, stats). stats[factor] = (divergence sum, real choices,
    real choices where the two nets' top candidates agree), as floats.
    free_combat = ScorerNet.combat_free's logits: read out under the names
    `<factor>_free` and never trained on. served: also read out `atk_n_served`
    (and `atk_n_served_free`), which an evaluation asks for and the fit does not."""
    b = batch["task"].shape[0]
    task = batch["task"]
    acc = _Acc(task.device)

    prio = task == TASKS["priority"]
    acc.cat("choose", t_out["policy_logits"], s_out["policy_logits"], prio)
    with torch.no_grad():
        tl = t_out["policy_logits"].float()
        acc.cat("choose_act", tl, s_out["policy_logits"], prio & (tl.argmax(-1) > 0), train=False)

    slots = batch["tgt_labels"] >= 0
    tuck = (task == TASKS["mull_tuck"]).unsqueeze(-1)
    acc.cat("target", t_out["tgt_logits"], s_out["tgt_logits"], slots & prio.unsqueeze(-1))
    acc.cat("tuck", t_out["tgt_logits"], s_out["tgt_logits"], slots & tuck)
    acc.cat("x", t_out["x_logits"], s_out["x_logits"], batch["x_val"] >= 0)

    tb, sb = t_out["bool_logit"].float(), s_out["bool_logit"].float()
    acc.add("yesno", _bern_kl(tb, sb), (tb > 0) == (sb > 0), batch["bool_label"] >= 0)
    acc.cat("number", t_out["num_logits"], s_out["num_logits"],
            (batch["num_label"] >= 0) & (batch["forced"] == 0))

    if "atk_n_logits" in s_out:
        _combat(acc, t_out, s_out, batch, served=served)
        if free_combat is not None:
            with torch.no_grad():
                _combat(acc, t_out, free_combat, batch, suffix="_free", train=False, served=served)

    if "surf_logits" in s_out:
        sl = batch["surf_labels"] >= 0
        for tid in _SURF_IDS:
            m = sl & (task == tid).unsqueeze(-1)
            if bool(m.any()):
                acc.cat(_TASK_NAME[tid], t_out["surf_logits"], s_out["surf_logits"], m)

    stats = acc.stats
    tv, sv = t_out["value_logit"].float(), s_out["value_logit"].float()
    vkl = _bern_kl(tv, sv)
    stats["value"] = (float(vkl.detach().sum()), float(b), float(((tv > 0) == (sv > 0)).sum()))
    stats["value_abs"] = (float((torch.sigmoid(tv) - torch.sigmoid(sv)).detach().abs().sum()), float(b), 0.0)
    loss = acc.total / b + value_weight * vkl.mean()
    stats["policy"] = (float(acc.total.detach()), float(b), 0.0)
    return loss, stats


def merge_stats(acc: dict, stats: dict) -> None:
    for k, (a, n, c) in stats.items():
        pa, pn, pc = acc.get(k, (0.0, 0.0, 0.0))
        acc[k] = (pa + a, pn + n, pc + c)


def summarize(acc: dict) -> dict:
    """{factor: {"kl": mean divergence, "agree": top-candidate agreement, "n": real choices}}."""
    out = {}
    for k, (a, n, c) in sorted(acc.items()):
        if n > 0:
            out[k] = {"kl": a / n, "agree": c / n, "n": int(n)}
    return out
