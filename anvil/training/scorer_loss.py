"""The scorer pilot's distillation loss (docs/design/v2-scorer-pilot.md).

The teacher (AnvilNet) and the student (ScorerNet) run teacher-forced on one
batch, both forced along the stored game's own picks. At every decision factor
the loss is the divergence from the teacher's distribution to the student's
over the same legal candidates. A window's factors are summed, which is the
divergence between the two nets' distributions over the whole answer along the
stored path, and the batch is averaged over windows.

The factors, and the rows each is read on:

    choose    the priority pick                      priority windows
              (choose_multi: those with more than one legal candidate;
              choose_act: those where the teacher's top candidate is not
              pass. Both are read-outs of the same term, not added terms.)
    target    each target slot up to and with stop   casts with a resolved label
    tuck      the mulligan tuck's slots              tuck windows
    x         the X class                            casts that carry an X
    yesno     mulligan keep, optional trigger, binary
    number    the number ask                         unforced number windows
    atk_n     how many of a row's group attack       every attack row
    atk_tgt   the defender                           rows that attacked
    blk       which attacker a row blocks            every block row
    blk_n     how many of a blocking group block     blocking groups above one
    surf_*    each option-set slot, by answer shape  surface windows
    value     the win probability                    every window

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


def _kl(t_lp: torch.Tensor, s_lp: torch.Tensor) -> torch.Tensor:
    """sum_k p_t (log p_t - log p_s) over the last dim; a candidate the
    teacher gives no mass adds nothing."""
    p = t_lp.exp()
    return (p * (t_lp - s_lp)).masked_fill(p <= 0, 0.0).sum(-1)


def _bern_kl(t: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
    p = torch.sigmoid(t)
    return p * (F.logsigmoid(t) - F.logsigmoid(s)) + (1 - p) * (F.logsigmoid(-t) - F.logsigmoid(-s))


def distill_loss(t_out: dict, s_out: dict, batch: dict, value_weight: float = 1.0) -> tuple[torch.Tensor, dict]:
    """Returns (loss, stats). stats[factor] = (divergence sum, elements,
    elements where the two nets' top candidates agree), as floats."""
    b = batch["task"].shape[0]
    task = batch["task"]
    dev = task.device
    stats: dict[str, tuple[float, float, float]] = {}
    total = torch.zeros((), device=dev)

    def add(name: str, kl: torch.Tensor, agree: torch.Tensor, mask: torch.Tensor) -> None:
        nonlocal total
        m = mask.to(kl.dtype)
        total = total + (kl * m).sum()
        stats[name] = (float((kl.detach() * m).sum()), float(m.sum()), float((agree & mask).sum()))

    def cat(name: str, t_lg: torch.Tensor, s_lg: torch.Tensor, mask: torch.Tensor) -> None:
        t_lg, s_lg = t_lg.float(), s_lg.float()
        # a row with no legal candidate carries no decision
        mask = mask & (t_lg.max(-1).values > -1e8)
        add(name, _kl(torch.log_softmax(t_lg, -1), torch.log_softmax(s_lg, -1)),
            t_lg.argmax(-1) == s_lg.argmax(-1), mask)

    prio = task == TASKS["priority"]
    cat("choose", t_out["policy_logits"], s_out["policy_logits"], prio)
    # the honest basis: a window with one legal candidate agrees by construction
    multi = prio & (batch["cand_mask"].sum(1) > 1)
    with torch.no_grad():
        tl, sl_ = t_out["policy_logits"].float(), s_out["policy_logits"].float()
        kl_c = _kl(torch.log_softmax(tl, -1), torch.log_softmax(sl_, -1))
        ok = tl.argmax(-1) == sl_.argmax(-1)
        stats["choose_multi"] = (float((kl_c * multi).sum()), float(multi.sum()), float((ok & multi).sum()))
        act = multi & (tl.argmax(-1) > 0)  # the teacher's top candidate is not pass
        stats["choose_act"] = (float((kl_c * act).sum()), float(act.sum()), float((ok & act).sum()))

    slots = batch["tgt_labels"] >= 0
    tuck = (task == TASKS["mull_tuck"]).unsqueeze(-1)
    cat("target", t_out["tgt_logits"], s_out["tgt_logits"], slots & prio.unsqueeze(-1))
    cat("tuck", t_out["tgt_logits"], s_out["tgt_logits"], slots & tuck)
    cat("x", t_out["x_logits"], s_out["x_logits"], batch["x_val"] >= 0)

    tb, sb = t_out["bool_logit"].float(), s_out["bool_logit"].float()
    add("yesno", _bern_kl(tb, sb), (tb > 0) == (sb > 0), batch["bool_label"] >= 0)
    cat("number", t_out["num_logits"], s_out["num_logits"],
        (batch["num_label"] >= 0) & (batch["forced"] == 0))

    if "atk_n_logits" in s_out:
        k = s_out["atk_n_logits"].shape[-1] - 1
        real = batch["cmb_rows"] >= 0
        atk_rows = real & (task == TASKS["attack"]).unsqueeze(-1)
        blk_rows = real & (task == TASKS["block"]).unsqueeze(-1)
        t_n = teacher_attack_number(t_out["atk_logits"], t_out["cmb_count_logits"], batch["cmb_count"], k)
        s_n = torch.log_softmax(s_out["atk_n_logits"].float(), -1)
        add("atk_n", _kl(t_n, s_n), t_n.argmax(-1) == s_n.argmax(-1), atk_rows)
        cat("atk_tgt", t_out["atk_tgt_logits"], s_out["atk_tgt_logits"], atk_rows & (batch["atk_label"] == 1))
        cat("blk", t_out["blk_logits"], s_out["blk_logits"], blk_rows)
        t_c = torch.log_softmax(t_out["cmb_count_logits"].float(), -1)[..., :k]
        t_c = torch.cat([torch.full_like(t_c[..., :1], -math.inf), t_c], dim=-1)
        s_c = torch.log_softmax(s_out["blk_n_logits"].float(), -1)
        add("blk_n", _kl(t_c, s_c), t_c.argmax(-1) == s_c.argmax(-1),
            blk_rows & (batch["cmb_count_label"] >= 0))

    if "surf_logits" in s_out:
        sl = batch["surf_labels"] >= 0
        t_lg, s_lg = t_out["surf_logits"].float(), s_out["surf_logits"].float()
        kl = _kl(torch.log_softmax(t_lg, -1), torch.log_softmax(s_lg, -1))
        agree = t_lg.argmax(-1) == s_lg.argmax(-1)
        for tid in _SURF_IDS:
            m = sl & (task == tid).unsqueeze(-1)
            if bool(m.any()):
                add(_TASK_NAME[tid], kl, agree, m)

    tv, sv = t_out["value_logit"].float(), s_out["value_logit"].float()
    vkl = _bern_kl(tv, sv)
    stats["value"] = (float(vkl.detach().sum()), float(b), float(((tv > 0) == (sv > 0)).sum()))
    stats["value_abs"] = (float((torch.sigmoid(tv) - torch.sigmoid(sv)).detach().abs().sum()), float(b), 0.0)
    loss = total / b + value_weight * vkl.mean()
    stats["policy"] = (float(total.detach()), float(b), 0.0)
    return loss, stats


def merge_stats(acc: dict, stats: dict) -> None:
    for k, (a, n, c) in stats.items():
        pa, pn, pc = acc.get(k, (0.0, 0.0, 0.0))
        acc[k] = (pa + a, pn + n, pc + c)


def summarize(acc: dict) -> dict:
    """{factor: {"kl": mean divergence, "agree": top-candidate agreement, "n": elements}}."""
    out = {}
    for k, (a, n, c) in sorted(acc.items()):
        if n > 0:
            out[k] = {"kl": a / n, "agree": c / n, "n": int(n)}
    return out
