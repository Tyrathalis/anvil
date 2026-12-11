"""V-trace self-play learner machinery (M2 D6, docs/design/d6-vtrace-loop.md).

Core contract: the composite action logp is a pure sum over LABELED factors —
the inclusion rules (which factors are part of the action) live in the RL
loader's label construction and in the server's mu record, which must stay in
lockstep (see server._write_mu):
  priority: choice, + tgt slots/x iff choice > 0
  one-field: the single bool/num factor
  attack: every real row's yes/no, + cnt (group>1) / target for yes rows
  block: every real row's slot pick, + cnt for blocking group>1 rows

composite_logp(fwd, batch) therefore serves three jobs with one body:
  - recompute mu under the generating checkpoint (the standing drift
    tripwire: |recomputed - recorded| beyond tolerance = serve/loader skew)
  - compute pi under the training checkpoint (the V-trace ratios)
  - the policy-gradient term (differentiable when fwd came from grad mode)
"""

from __future__ import annotations

import contextlib
import json
import time
from collections import Counter
from pathlib import Path

import torch
import torch.nn.functional as F

from anvil.encoder.target_mask import MASK_FLAG, PRUNE_FLAG
from anvil.policy.model import ATK_TGT_MASK
from anvil.torch.utils import get_torch_device
from anvil.training.dataset import TASKS, collate, default_methods
from anvil.training.search_join import (
    FORCED_BY,
    acted_override,
    alloc_fields,
    cand_of_options,
    chain_between,
    derive_tau,
    forced_after,
    match_rows,
    natural_before,
    soft_values,
)

# bf16 autocast around every forward; --no-autocast clears it (a device
# without a bf16 path — the Mac users' mps / cpu train step).
# Module state: set once in main(), read by the two forwards.
AUTOCAST = True


def _amp(dev: str):
    return torch.autocast(dev, dtype=torch.bfloat16) if AUTOCAST else contextlib.nullcontext()


def _gather_lp(
    logits: torch.Tensor, labels: torch.Tensor, temperature: float = 1.0
) -> torch.Tensor:
    """log_softmax over the last dim gathered at labels; -1 labels -> 0."""
    ok = labels >= 0
    lp = torch.log_softmax(logits.float() / temperature, dim=-1)
    out = lp.gather(-1, labels.clamp(min=0).unsqueeze(-1)).squeeze(-1)
    return out * ok.float()


def composite_logp(fwd: dict, batch: dict, temperature: float = 1.0) -> dict:
    """Per-window composite action log-prob from forward() outputs.

    Every factor with a set label (>= 0 / != -1) contributes; the loader
    encodes the inclusion rules by which labels it sets. Returns per-head
    terms plus the total — the per-head split is what the mu tripwire
    compares record-by-record.
    """
    # pointer-choice tasks: priority + pay_class (M9 rung 3) — both label the
    # policy_logits choice; pay_class never sets tgt/x labels
    is_pointer = (batch["task"] == TASKS["priority"]) | (batch["task"] == TASKS["pay_class"])
    label = torch.where(is_pointer, batch["label"], torch.full_like(batch["label"], -1))
    lp_choice = _gather_lp(fwd["policy_logits"], label, temperature)

    # target slots: teacher-forced logits at labeled slots, cast windows only
    lp_tgt = _gather_lp(fwd["tgt_logits"], batch["tgt_labels"], temperature).sum(-1)
    lp_x = _gather_lp(fwd["x_logits"], batch["x_val"], temperature)

    b = fwd["bool_logit"].float() / temperature
    b_ok = batch["bool_label"] >= 0
    b_sign = torch.where(batch["bool_label"].clamp(min=0) > 0, b, -b)
    lp_bool = F.logsigmoid(b_sign) * b_ok.float()
    lp_num = _gather_lp(fwd["num_logits"], batch["num_label"], temperature)

    a = fwd["atk_logits"].float() / temperature
    a_ok = batch["atk_label"] >= 0
    a_sign = torch.where(batch["atk_label"].clamp(min=0) > 0, a, -a)
    lp_atk = (F.logsigmoid(a_sign) * a_ok.float()).sum(-1)
    lp_cnt = _gather_lp(fwd["cmb_count_logits"], batch["cmb_count_label"], temperature).sum(-1)
    lp_atgt = _gather_lp(fwd["atk_tgt_logits"], batch["atk_tgt_labels"], temperature).sum(-1)
    lp_blk = _gather_lp(fwd["blk_logits"], batch["blk_label"], temperature).sum(-1)

    total = lp_choice + lp_tgt + lp_x + lp_bool + lp_num + lp_atk + lp_cnt + lp_atgt + lp_blk
    return {
        "logp": total,
        "choice": lp_choice,
        "tgt": lp_tgt,
        "x": lp_x,
        "bool": lp_bool,
        "num": lp_num,
        "atk": lp_atk,
        "cnt": lp_cnt,
        "atgt": lp_atgt,
        "blk": lp_blk,
    }


def soft_target_kl(policy_logits, soft_q, temp: float, clip: float):
    """The soft-target term on one segment (ADR-0135). soft_q is [B, C] search
    values with NaN where a candidate has none; a window counts when at least
    two of its valued candidates are unmasked in the policy. The target is the
    policy's own distribution over those candidates, detached and tilted by
    the search's values: t ∝ pi · exp(q / temp). Equal values leave the policy
    where it is; the term moves mass toward the options the search ranks
    higher and carries no pull toward uniform (a softmax of the values alone
    did: its KL sat at the cap on a sharp policy). Returns (the mean per-window
    KL(t || pi), each window capped at `clip` nats; the window count), or
    (None, 0)."""
    logits = policy_logits.float()
    c = min(soft_q.shape[1], logits.shape[1])
    q, lg = soft_q[:, :c].float(), logits[:, :c]
    valid = ~torch.isnan(q) & (lg > -1e8)
    rows = valid.sum(1) >= 2
    if not rows.any():
        return None, 0
    q, lg, valid = q[rows], lg[rows], valid[rows]
    lp = torch.log_softmax(lg.masked_fill(~valid, -1e9), dim=1)
    lt = torch.log_softmax((lp.detach() + torch.nan_to_num(q) / temp).masked_fill(~valid, -1e9), dim=1)
    kl = (lt.exp() * (lt - lp)).masked_fill(~valid, 0.0).sum(1)
    return kl.clamp(max=clip).mean(), int(rows.sum())


def apply_mu_labels(ex: dict, rec: dict) -> dict:
    """Write the sampled action from a mu record into an example's label
    fields — the inclusion rules in label form (an unlabeled factor is -1 and
    contributes nothing to composite_logp). Inverse of sampling.mu_record;
    the two must stay in lockstep."""
    from anvil.training.dataset import T_MAX

    n_i = ex["entities"].shape[0]
    task = rec["task"]
    if task == "pay_class":
        # choice-only (M9 rung 3): the goal pick IS the whole answer
        ex["label"] = torch.tensor(rec["c"], dtype=torch.int64)
        return ex
    if task == "priority":
        c = rec["c"]
        ex["label"] = torch.tensor(c, dtype=torch.int64)
        if c > 0:
            tk = torch.full((T_MAX + 1,), -1, dtype=torch.int64)
            ti = torch.full((T_MAX + 1,), -1, dtype=torch.int64)
            for j, t in enumerate(rec.get("tgt", [])):
                tk[j], ti[j] = (0, t) if t < n_i else (1, t - n_i)
            j = len(rec.get("tgt", []))
            if j <= T_MAX:  # all-slots-filled samples carry no STOP factor
                tk[j], ti[j] = 2, 0
            ex["tgt_kind"], ex["tgt_idx"] = tk, ti
            if "x" in rec and rec["x"] is not None:
                ex["x_val"] = torch.tensor(rec["x"], dtype=torch.int64)
    elif task in ("mull_keep", "trigger", "binary"):
        ex["bool_label"] = torch.tensor(rec["b"], dtype=torch.int64)
    elif task == "number":
        ex["num_label"] = torch.tensor(rec["n"], dtype=torch.int64)
    elif task == "attack":
        a_i = ex["cmb_rows"].shape[0]
        ex["atk_label"] = torch.tensor(rec["atk"], dtype=torch.int64)
        cnt = torch.full((a_i,), -1, dtype=torch.int64)
        tk = torch.full((a_i,), -1, dtype=torch.int64)
        ti = torch.full((a_i,), -1, dtype=torch.int64)
        for i in range(a_i):
            if rec["atk"][i]:
                t = rec["atgt"][i]
                tk[i], ti[i] = (0, t) if t < n_i else (1, t - n_i)
                if int(ex["cmb_count"][i]) > 1:
                    cnt[i] = rec["cnt"][i] - 1
        ex["cmb_count_label"] = cnt
        ex["atk_tgt_kind"], ex["atk_tgt_idx"] = tk, ti
    elif task == "block":
        a_i = ex["cmb_rows"].shape[0]
        m_i = ex["blk_atk_rows"].shape[0]
        ex["blk_label"] = torch.tensor(rec["blk"], dtype=torch.int64)
        cnt = torch.full((a_i,), -1, dtype=torch.int64)
        for i in range(a_i):
            if rec["blk"][i] < m_i and int(ex["cmb_count"][i]) > 1:
                cnt[i] = rec["cnt"][i] - 1
        ex["cmb_count_label"] = cnt
    return ex


def composite_entropy_parts(fwd: dict, batch: dict) -> dict[str, torch.Tensor]:
    """Per-window entropy broken down by factor head plus `total` — lets
    telemetry expose dead or noisy heads (like unconditional x_head) while
    `composite_entropy()` returns the exact summed tensor."""

    def cat_ent(logits, ok):
        lp = torch.log_softmax(logits.float(), dim=-1)
        return (-(lp.exp() * lp).sum(-1)) * ok.float()

    is_pointer = (batch["task"] == TASKS["priority"]) | (batch["task"] == TASKS["pay_class"])
    e_choice = cat_ent(fwd["policy_logits"], is_pointer & (batch["label"] >= 0))
    e_tgt = cat_ent(fwd["tgt_logits"], batch["tgt_labels"] >= 0).sum(-1)
    e_x = cat_ent(fwd["x_logits"], batch["x_val"] >= 0)

    b = fwd["bool_logit"].float()
    p = torch.sigmoid(b)
    bent = -(p * F.logsigmoid(b) + (1 - p) * F.logsigmoid(-b))
    e_bool = bent * (batch["bool_label"] >= 0).float()
    e_num = cat_ent(fwd["num_logits"], batch["num_label"] >= 0)

    a = fwd["atk_logits"].float()
    pa = torch.sigmoid(a)
    aent = -(pa * F.logsigmoid(a) + (1 - pa) * F.logsigmoid(-a))
    e_atk = (aent * (batch["atk_label"] >= 0).float()).sum(-1)
    e_cnt = cat_ent(fwd["cmb_count_logits"], batch["cmb_count_label"] >= 0).sum(-1)
    e_atgt = cat_ent(fwd["atk_tgt_logits"], batch["atk_tgt_labels"] >= 0).sum(-1)
    e_blk = cat_ent(fwd["blk_logits"], batch["blk_label"] >= 0).sum(-1)
    total = e_choice + e_tgt + e_x + e_bool + e_num + e_atk + e_cnt + e_atgt + e_blk
    return {
        "total": total,
        "choice": e_choice,
        "tgt": e_tgt,
        "x": e_x,
        "bool": e_bool,
        "num": e_num,
        "atk": e_atk,
        "cnt": e_cnt,
        "atgt": e_atgt,
        "blk": e_blk,
    }


def composite_entropy(fwd: dict, batch: dict) -> torch.Tensor:
    """Per-window summed entropy over the LABELED factor heads (the sampled
    action's factors) — the exploration-collapse monitor and bonus term.
    Masked logits carry -1e9, so exp() underflows to exact 0 there."""
    return composite_entropy_parts(fwd, batch)["total"]


def load_opt_state_compat(opt: torch.optim.Optimizer, path: str | Path, device: str) -> bool:
    """Restore AdamW moment buffers from a previous iteration's `opt_state.pt`
    while keeping THIS invocation's configured per-group lr / weight_decay
    (so LR changes and rollback cuts take effect immediately). Returns True on
    restore, False on mismatch (falls back cleanly to fresh optimizer state)."""
    p = Path(path)
    if not p.exists():
        print(f"[rl] opt state not found at {p}; starting with fresh AdamW moments")
        return False
    saved = torch.load(p, map_location="cpu", weights_only=False)
    cur_groups = opt.param_groups
    sav_groups = saved.get("param_groups") or []
    if len(sav_groups) != len(cur_groups) or any(
        len(sg.get("params") or []) != len(cg["params"])
        for sg, cg in zip(sav_groups, cur_groups)
    ):
        print(
            f"[rl] opt state at {p} has incompatible param groups "
            f"({[len(g.get('params') or []) for g in sav_groups]} vs "
            f"{[len(g['params']) for g in cur_groups]}); starting fresh"
        )
        return False
    saved_lrs = [(g["lr"], g.get("weight_decay")) for g in cur_groups]
    try:
        opt.load_state_dict(saved)
    except Exception as e:  # noqa: BLE001
        print(f"[rl] opt state at {p} failed to load ({e!r}); starting fresh")
        return False
    for g, (lr, wd) in zip(opt.param_groups, saved_lrs):
        g["lr"] = lr
        if wd is not None:
            g["weight_decay"] = wd
    for st in opt.state.values():
        for k, v in st.items():
            if torch.is_tensor(v):
                st[k] = v.to(device)
    print(f"[rl] restored AdamW optimizer state from {p}")
    return True


def path_grad_norms(net: torch.nn.Module) -> dict[str, float]:
    """Lightweight post-backward L2 gradient norms by parameter family (zero
    extra autograd passes) so dead/orphaned or runaway heads are visible in
    metrics.jsonl."""
    buckets = {
        "cand_abil": ("cand_abil_proj",),
        "stack": ("assemble.stack_",),
        "surf": ("surf_", "opt_kind_emb"),
        "alloc": ("alloc_head.",),
        "x": ("x_head.",),
        "tgt": ("tgt_", "slot_emb"),
        "value": ("value_head.",),
        "trunk": ("trunk.",),
    }
    sq = {k: 0.0 for k in buckets}
    for name, param in net.named_parameters():
        if param.grad is None:
            continue
        for k, prefixes in buckets.items():
            if name.startswith(prefixes):
                sq[k] += float(param.grad.detach().float().pow(2).sum())
                break
    return {f"gn_path_{k}": round(v**0.5, 6) for k, v in sq.items()}


def vtrace_targets(
    values: torch.Tensor,
    logp_pi: torch.Tensor,
    logp_mu: torch.Tensor,
    reward: float,
    gamma: float = 1.0,
    rho_bar: float = 1.0,
    c_bar: float = 1.0,
    step_r: "torch.Tensor | None" = None,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """V-trace value targets + policy-gradient advantages for ONE trajectory
    (one seat's decision sequence in one game, time-ordered).

    values: (T,) V(x_t) under the current net (probabilities, [0,1]).
    reward: terminal only — 1 win, 0 otherwise (loss/draw/cap: the §3d
    cap-aware rule; a stalling leader forfeits the +1). The terminal state
    itself has value 0 (nothing follows); the reward rides the LAST
    transition — putting it in both places double-counts.
    step_r: (T,) optional per-step shaping rewards (§6c rejected-intent
    penalty); the terminal reward ADDS to step_r[-1].

    Returns (vs, pg_adv, rho): vs (T,) the value regression targets,
    pg_adv (T,) = rho_s (r_s + gamma vs_{s+1} - V(x_s)), rho (T,) clipped.
    """
    t_len = values.shape[0]
    rho = torch.exp(logp_pi - logp_mu)
    c = rho.clamp(max=c_bar)
    rho = rho.clamp(max=rho_bar)
    r = torch.zeros(t_len) if step_r is None else step_r.clone().float()
    r[-1] += reward
    v_next = torch.cat([values[1:], torch.zeros(1)])  # V(terminal) = 0
    delta = rho * (r + gamma * v_next - values)
    vs = torch.zeros(t_len)
    acc = torch.zeros(())
    for t in range(t_len - 1, -1, -1):
        acc = delta[t] + gamma * c[t] * acc
        vs[t] = values[t] + acc
    vs_next = torch.cat([vs[1:], torch.zeros(1)])
    pg_adv = rho * (r + gamma * vs_next - values)
    return vs, pg_adv, rho


def trainer_abilities(arg: "str | None", cfg: dict) -> "str | None":
    """The ability table the trainer loads: the one named on the command line, or none.

    A checkpoint's config also names a table (the one its build was served
    with), and it is not read here. big-run/iter-405's names the table of the
    jar before the upstream merge; loading it by default would train the text
    projections on a table the servers do not serve, in every arm."""
    if not arg and cfg.get("abilities"):
        print(f"[rl] no --abilities: the trainer loads no ability table (the checkpoint's config names "
              f"{cfg['abilities']}; it is not used)")
    return arg or None


def mu_matches(ex: dict, rec: dict) -> bool:
    """Structural bounds check of a mu record against its rebuilt window —
    the backstop for chimeric (g, s) joins (diverged re-issued games; the
    ingest-side conflict drop is the primary guard). An out-of-bounds label
    would crash the gather kernels mid-training; a mismatch means the record
    does not belong to this window, so the caller drops the whole game."""
    from anvil.training.dataset import COMBAT_COUNT_MAX, T_MAX, X_CLASSES

    n_i = ex["entities"].shape[0]
    p = ex["players"].shape[0]
    task = rec["task"]
    if task == "pay_class":
        return 0 <= rec["c"] < ex["cand_rows"].shape[0]
    if task == "priority":
        if not (0 <= rec["c"] < ex["cand_rows"].shape[0]):
            return False
        if rec["c"] > 0:
            tgt = rec.get("tgt", [])
            if len(tgt) > T_MAX + 1 or not all(0 <= t < n_i + p for t in tgt):
                return False
            # a cast whose option carries no X cost records no X (the X mask)
            if "x" in rec and not (0 <= rec["x"] < X_CLASSES):
                return False
    elif task == "number":
        if not (0 <= rec["n"] < X_CLASSES):
            return False
    elif task in ("attack", "block"):
        a_i = ex["cmb_rows"].shape[0]
        if len(rec["cnt"]) != a_i or not all(1 <= k <= COMBAT_COUNT_MAX for k in rec["cnt"]):
            return False
        if task == "attack":
            if len(rec["atk"]) != a_i or len(rec["atgt"]) != a_i:
                return False
            if not all(0 <= t < n_i + p for y, t in zip(rec["atk"], rec["atgt"]) if y):
                return False
        else:
            m_i = ex["blk_atk_rows"].shape[0]
            if len(rec["blk"]) != a_i or not all(0 <= b <= m_i for b in rec["blk"]):
                return False
    return True


def rejected_events(
    decs: list,
    i: int,
    dec: dict,
    rec: dict,
    aux: dict,
    mu: dict | None = None,
    grouping: str = "event",
) -> int:
    """Engine-rejected intent count for one mu-covered window (§6c pin;
    pricing superseded by ADR-0054 — see `grouping`).

    priority: 1 iff the mu pick was a cast (c > 0) and no SA realized
    (ret null) — the vetoed-attempt signature. grouping="event" counts
    every vetoed attempt (re-ask chains: each dec counts once — the
    original §6c pricing; scripts/validate_rejected_intent.py reconciles
    THIS basis against census). grouping="first" (ADR-0054 C3): one count
    per veto WINDOW — a chain continuation (the immediately preceding dec
    is a vetoed attempt by the same seat in the same turn; §6b re-asks
    adjacently, nothing intervenes — the scripts/rejected_chain_read.py
    inference) counts zero, because chain length is realizer walk-down
    machinery, not graded intent. Requires `mu` to classify the neighbor.
    attack: declared-but-not-realized attacker entities (per candidate row,
    intended count minus realized count), via the D5 bounded obs join.
    block: |declared - realized| blocker entities per row — dropped AND
    forced-add repairs both count (the engine modified the declaration).

    Combat bases come from the featurizer's aux (cmb_rows/cmb_members —
    the same rows mu was recorded against, skew-free by construction).
    Reader-side only; scripts/validate_rejected_intent.py reconciles these
    against census veto/drop counts per run — the gate before any penalty
    run trains (d6-vtrace-loop §6c)."""
    task = rec["task"]
    if task == "priority":
        if not (rec["c"] > 0 and dec.get("ret") is None):
            return 0
        if grouping == "first" and mu is not None and i > 0:
            prev = decs[i - 1]
            pr = mu.get(prev["s"])
            if (
                pr is not None
                and pr.get("task") == "priority"
                and pr.get("c", 0) > 0
                and prev.get("ret") is None
                and prev.get("p") == dec.get("p")
                and (prev.get("obs") or {}).get("glob", {}).get("turn")
                == (dec.get("obs") or {}).get("glob", {}).get("turn")
            ):
                return 0  # chain continuation: the window already paid
        return 1
    if task not in ("attack", "block"):
        return 0
    from anvil.training.dataset import _combat_label_window

    obs = dec["obs"]
    p = dec["p"]
    rows = aux.get("cmb_rows") or []
    members = aux.get("cmb_members") or {}
    if not rows:
        return 0
    turn = obs["glob"].get("turn")
    lw = _combat_label_window(decs, i, turn, "atk" if task == "attack" else "blk")
    flag = "atk" if task == "attack" else "blk"
    realized = (
        set() if lw is None else {e["e"] for e in lw["ents"] if flag in e and e.get("c") == p}
    )
    if task == "attack":
        n = 0
        for j, r in enumerate(rows):
            ids = members[r]
            want = min(rec["cnt"][j], len(ids)) if rec["atk"][j] else 0
            got = sum(1 for eid in ids if eid in realized)
            n += max(0, want - got)
        return n
    none_class = len(aux.get("blk_atk_rows") or [])
    n = 0
    for j, r in enumerate(rows):
        ids = members[r]
        want = min(rec["cnt"][j], len(ids)) if rec["blk"][j] != none_class else 0
        got = sum(1 for eid in ids if eid in realized)
        n += abs(want - got)
    return n


PLAN_DELTA_AXES = ("own_life", "opp_life", "own_hand", "own_board", "own_creatures", "own_power")
PLAN_DELTA_CLAMP = 20.0  # clips at birth (ADR-0056 genre)

# M10 v2 target-construction accounting (sched_targets.sched_annotate):
# emit / slots / unmatched — the learner logs it per flush; unmatched =
# realized actions absent from the emission window's candidate set (drawn
# mid-turn, untapped-later abilities), dropped from the decode target and
# COUNTED, never silent
SCHED_COUNTERS: dict = {}

PAY_TASK = TASKS["pay_class"]


def _plan_axes(obs: dict, seat: int) -> dict:
    """End-of-turn delta axes (m9-d6-plan-latent-spec §5, target c) — the
    plan_probe.py definitions, kept in lockstep with the R1 instrument."""
    pl = obs["players"]
    o = 1 - seat
    bf = [e for e in obs.get("ents") or [] if e.get("c") == seat and e.get("z") == "battlefield"]
    cr = [e for e in bf if e.get("pt")]
    return {
        "own_life": pl[seat].get("life", 0),
        "opp_life": pl[o].get("life", 0),
        "own_hand": pl[seat].get("hand", 0),
        "own_board": len(bf),
        "own_creatures": len(cr),
        "own_power": sum(e["pt"][0] for e in cr),
    }


def _plan_annotate(traj, by_seat: dict, feat) -> None:
    """D6 plan-latent marks + emission targets (m9-d6-plan-latent-spec §4/§5).

    Marks every mu-covered window with its turn and turn-first flag (the
    emission point = the first mu-covered window of a (seat, turn) group —
    the training-side mirror of the serve carry's first-answered-request);
    attaches the JOINT aux targets (ADR-0074) to emission windows: realized
    sa-vocab action ids + 3 summary bits, and same-seat next-turn delta
    axes. Keys are loader-private (underscored — collate never sees them)."""
    acts: dict[tuple, dict] = {}
    for dec in traj.decisions:
        p, t = dec.get("p"), dec.get("t", 0)
        if t < 1:
            continue
        a = acts.setdefault((p, t), {"ids": set(), "bits": [0.0, 0.0, 0.0]})
        if dec.get("m") == "chooseSpellAbilityToPlay" and dec.get("ret"):
            for r in dec["ret"]:
                kind = r.get("kind")
                if kind == "land":
                    a["bits"][0] = 1.0
                elif kind == "ability":
                    a["bits"][1] = 1.0
                if r.get("sa"):
                    a["ids"].add(feat.sa_vocab.id(r["sa"]))
        if dec.get("m") == "declareAttackers":
            a["bits"][2] = 1.0
    for p, items in by_seat.items():
        emis: dict[int, dict] = {}
        prev_t = None
        for ex, _rec, _rej, _fv in items:
            t = ex["_plan_turn"]
            ex["_plan_first"] = t != prev_t
            if t != prev_t:
                emis[t] = ex
            prev_t = t
        for t, ex in emis.items():
            a = acts.get((p, t), {"ids": set(), "bits": [0.0, 0.0, 0.0]})
            ex["_plan_act_ids"] = sorted(a["ids"])
            ex["_plan_bits"] = a["bits"]
            nxt = emis.get(t + 1)
            if nxt is not None and "_plan_axes" in ex and "_plan_axes" in nxt:
                ex["_plan_delta"] = [
                    max(-PLAN_DELTA_CLAMP, min(PLAN_DELTA_CLAMP,
                        nxt["_plan_axes"][k] - ex["_plan_axes"][k]))
                    for k in PLAN_DELTA_AXES
                ]


def game_trajectories(
    store, feat, g: int, full_vis: bool = False, penalty_grouping: str = "first",
    plan: bool = False, sched: bool = False, search: dict | None = None,
    counts: Counter | None = None,
):
    """Per-seat mu-covered trajectories of one stored game, serve-identical
    windows via the featurizer path (store_wire_hist -> Featurizer.example ->
    apply_mu_labels).

    Returns (trajs, skip_reason): trajs = [(seat, [(ex, rec), ...], reward,
    rej, exs_fv)]; reward per §3d — win 1, loss/draw/cap 0 (a stalling leader
    forfeits the +1); skip_reason set (and trajs empty) for crash/no-outcome
    games, whose returns are engine artifacts, for games without mu records,
    and "oversize" for a game whose frame is past the store reader's bound.
    full_vis (§6f): exs_fv = the asymmetric critic's windows (same
    decisions, info-set gate bypassed) — consumed ONLY by the frozen critic's
    value forward in pass A, never by the policy passes; [] when off."""
    from anvil.bridge.featurize import store_wire_hist
    from anvil.store.trajectories import OversizeFrame

    mu = store.mu_for_game(g)
    if not mu:
        return [], "no_mu"
    outcome = store.outcomes.get(g) if hasattr(store, "outcomes") else None
    if outcome is None and hasattr(store, "_store_of"):  # MultiStore
        outcome = store._store_of[g].outcomes.get(g)
    status = (outcome or {}).get("status")
    if status not in ("won", "draw"):
        return [], f"status:{status}"
    winner = store.winner_seat(g)
    try:
        traj = store.game(g)
    except OversizeFrame:
        # a frame past the reader's bound is counted and skipped, never fatal
        return [], "oversize"
    # The loop wiring (search_join; ADR-0113): the search directive's
    # rows joined to this game's priority decs. An acted window's TWO decs
    # (the natural ask + the forced re-ask) merge into one training window
    # under the search's behavior distribution; the forced dec is never a
    # window of its own. `counts` (caller-owned) takes the join census.
    row_at: dict[int, tuple[dict, dict]] = {}
    forced_of: dict[int, int] = {}
    skip_idx: set[int] = set()
    sc = counts if counts is not None else Counter()
    if search:
        srows = store.search_rows_for_game(g) if hasattr(store, "search_rows_for_game") else []
        if srows:
            matched, mc = match_rows(traj.decisions, srows)
            sc.update(mc)
            for i, r, o2d in matched:
                row_at[i] = (r, o2d)
                if r.get("applied") not in ("act", "act_void"):
                    continue
                f = forced_after(traj.decisions, i, r.get("act"))
                if f is not None:
                    forced_of[i] = f
                    skip_idx.add(f)
                    ch = chain_between(traj.decisions, i, f)
                    skip_idx.update(ch)  # the natural line's re-ask attempts
                    sc["acted_chain_dropped"] += len(ch)
        for i, d in enumerate(traj.decisions):
            if d.get("by") == FORCED_BY and i not in skip_idx:
                skip_idx.add(i)  # a forced re-ask without its natural: never a window
                sc["forced_orphan"] += 1
                # its natural ask was ACTED (the forced dec proves it) and has
                # no row to rewrite its mu — never train it under the policy's
                # own record; drop it too
                nb = natural_before(traj.decisions, i)
                if nb is not None and nb not in row_at:
                    ch = [nb] + chain_between(traj.decisions, nb, i)
                    skip_idx.update(ch)
                    sc["acted_unrowed_dropped"] += len(ch)
    by_seat: dict[int, list] = {}
    prior = []
    for idx, dec in enumerate(traj.decisions):
        rec = mu.get(dec["s"])
        if search and idx in skip_idx:
            prior.append(dec)  # stays in the wire history (serve parity)
            continue
        if rec is not None and dec.get("obs") is not None:
            wire = dict(dec)
            if "hist" not in dec:
                wire["hist"] = store_wire_hist(prior, dec["_pos"])
            # else: fork frames (M4 D3) store the serve-time wire hist
            # verbatim — the first windows' history includes parent-game
            # entries a reconstruction from this frame could never see
            ex, aux = feat.example(wire, traj.header, rec["task"])
            # ADR-0122: the serve's target-mask rule, read back from the mu
            # row — a pick sampled unmasked (an older server, --no-target-mask)
            # is recomputed unmasked; the prune is ANDed after the sched allow
            tm = int(rec.get("tm") or 0)
            cand_unfit = ex.pop("cand_unfit", None)
            if not tm & MASK_FLAG:
                ex.pop("tgt_allow", None)
            srow = None
            if search and idx in row_at and rec.get("task") == "priority":
                srow, o2d = row_at[idx]
                fi = forced_of.get(idx)
                frec = mu.get(traj.decisions[fi]["s"]) if fi is not None else None
                if frec is not None and (traj.decisions[fi].get("obs") or {}).get("ents") != dec["obs"].get("ents"):
                    # the forced ask's entity rows must be the natural
                    # ask's for its target indices to transfer
                    frec = None
                    sc["act_ents_mismatch"] += 1
                rec2, cls = acted_override(srow, rec, o2d, cand_of_options(dec, aux), frec)
                sc[f"class_{cls}"] += 1
                if rec2 is None:
                    sc["window_dropped"] += 1
                    prior.append(dec)
                    continue
                rec = rec2
            if not mu_matches(ex, rec):
                return [], "mu_mismatch"
            if ATK_TGT_MASK and rec["task"] == "attack" and "atk_tgt_ok" in ex:
                # ADR-0137: a game recorded before the mask may attack a row (or
                # self player column 0) the mask removes; its label would sit on
                # a masked logit
                n_ent = ex["entities"].shape[0]
                if any(
                    y and ((t < n_ent and not bool(ex["atk_tgt_ok"][t])) or t == n_ent)
                    for y, t in zip(rec["atk"], rec["atgt"])
                ):
                    return [], "atk_tgt_illegal"
            rej = rejected_events(
                traj.decisions, len(prior), dec, rec, aux, mu=mu, grouping=penalty_grouping
            )
            apply_mu_labels(ex, rec)
            ex_fv = (
                feat.example(wire, traj.header, rec["task"], full_vis=True)[0] if full_vis else None
            )
            if search:
                # loader-private marks -> the segs' side tensors: the acted
                # windows (mu = the search's; the tripwire / KL guard skip
                # them, the pick-distillation CE reads their label), the
                # allocation label + the unbiased-sample flag on every
                # searched window
                ex["_acted"] = bool(rec.get("acted"))
                ex["_search_mu"] = bool(rec.get("search_mu"))  # the mu is the search's (incl. act_void / natural_sampled)
                if srow is not None and search.get("soft") and cls == "natural":
                    # ADR-0135: the search's values at an un-acted window, by candidate
                    sq = soft_values(srow, o2d, cand_of_options(dec, aux), float(search.get("bar", 0.10)))
                    if sq:
                        ex["_soft_q"] = sq
                if srow is not None:
                    lab, wgt = alloc_fields(srow, float(search.get("bar", 0.10)), float(search.get("floor", 0.1)))
                    ex["_alloc_valid"], ex["_alloc_label"], ex["_alloc_weight"] = True, lab, wgt
                else:
                    ex["_alloc_valid"], ex["_alloc_label"], ex["_alloc_weight"] = False, 0, 0.0
            if plan:
                ex["_plan_turn"] = dec.get("t", 0)
                ex["_plan_axes"] = _plan_axes(dec["obs"], dec["p"])
            if sched:
                # M10 v2 (m10-build-spec §4): loader-private marks for the
                # target annotation pass + the discrete-carry conditioning,
                # read VERBATIM from the mu record (bit-exact by construction)
                from anvil.training.sched_targets import sched_cond_tensors

                ex["_sched_turn"] = dec.get("t", 0)
                ex["_dec_idx"] = len(prior)
                ex["_task_name"] = rec["task"]
                ex["_aux"] = aux
                if rec.get("sched", {}).get("slots"):
                    # conditioning = the FED part only; a pure-emission row
                    # (emit=1, nothing fed) matches serve's no-conditioning
                    # emission semantics
                    ex.update(sched_cond_tensors(rec["sched"], aux["row_of"]))
                    mark = rec["sched"].get("mark")
                    if mark is not None and mark < ex["cand_rows"].shape[0]:
                        pm = torch.zeros(ex["cand_rows"].shape[0])
                        pm[mark] = 1.0
                        ex["cand_paymark"] = pm  # serve-verbatim, loader parity
                allow = rec.get("sched", {}).get("allow")
                if allow is not None:
                    # ADR-0094 binding execution: the answerable set serve
                    # masked (land-first / forced NEXT / hold) — the logits
                    # mask the mu logp was sampled under; rides the row
                    # even at emission rows (no slots fed, a mask applied)
                    cw = ex["cand_rows"].shape[0]
                    am = torch.zeros(cw, dtype=torch.bool)
                    for i in allow:
                        if 0 <= i < cw:
                            am[i] = True
                    ex["cand_allow"] = am
            if tm & PRUNE_FLAG and cand_unfit is not None:
                base = ex.get("cand_allow")
                if base is None:
                    base = torch.ones_like(cand_unfit)
                ex["cand_allow"] = base & ~cand_unfit
            by_seat.setdefault(dec["p"], []).append((ex, rec, rej, ex_fv))
        prior.append(dec)
    if plan:
        _plan_annotate(traj, by_seat, feat)
    if sched:
        from anvil.training.sched_targets import sched_annotate

        sched_annotate(traj, by_seat, SCHED_COUNTERS)
    return [
        (
            p,
            [(e, r) for e, r, _, _ in items],
            1.0 if winner == p else 0.0,
            [rj for _, _, rj, _ in items],
            [fv for _, _, _, fv in items] if full_vis else [],
        )
        for p, items in sorted(by_seat.items())
    ], None


def seq_pass(
    net,
    seq_segs: list,
    forward_segments,
    w_seq: float,
    aux_w: float,
    grad: bool = True,
    margin: float = 0.0,
) -> tuple[float, float]:
    """One pass over the C-seq batch (ADR-0054): the sequence-contrastive
    term L_seq = −Â·[logp(cast*) − logp(pass)] (logp(cast*) = logsumexp over
    the candidates matching the act arm's modal first cast; the tmask is the
    all-nonpass mass fallback where agreement was low) + the C2a masked-head
    aux BCE toward wr_nat. margin > 0 hinges the contrast at ±margin: a
    window where the preferred action already wins by the margin contributes
    zero gradient, so L_seq is bounded (|L_seq| ≤ clip·margin) — the raw
    log-prob contrast is unbounded and runs away under a frozen w_seq
    (seq_raw −0.22 → −8.5 across three iterations, measured; the rule is
    clips at birth). Means are over the whole seq batch. grad=True backwards the
    weighted total into the current accumulation window; grad=False
    (calibration) just measures. Returns (raw L_seq, raw aux)."""
    n_total = sum(next(iter(s.values())).shape[0] for s in seq_segs)
    tot_l = tot_aux = 0.0
    for seg, fwd in forward_segments(net, seq_segs, grad=grad):
        lp = fwd["policy_logits"].float().log_softmax(1)
        contrast = lp.masked_fill(~seg["seq_tmask"], -1e9).logsumexp(1) - lp[:, 0]
        if margin > 0:
            contrast = contrast.clamp(-margin, margin)
        l_seq = -(seg["seq_adv"] * contrast).sum() / n_total
        aux = (
            F.binary_cross_entropy_with_logits(
                fwd["value_logit"].float(), seg["seq_wr"].clamp(0.0, 1.0), reduction="sum"
            )
            / n_total
        )
        if grad:
            (w_seq * l_seq + aux_w * aux).backward()
        tot_l += float(l_seq.detach())
        tot_aux += float(aux.detach())
    return tot_l, tot_aux


def entropy_hinge(ent: "torch.Tensor", floor: float, b: int, t_len: int):
    """ADR-0017 hinge floor: a penalty (ADDED to the loss) only when the
    segment's mean composite entropy sinks below `floor`; identically zero —
    zero gradient — above it. Replaces the always-on bonus, which was the
    sole persistent gradient under mirror-self-play ~zero advantages and runs
    away with lr. Weighted by the segment's share of the trajectory
    so multi-segment trajectories aggregate to a trajectory-level hinge."""
    return torch.relu(torch.as_tensor(floor, device=ent.device, dtype=ent.dtype) - ent.mean()) * (
        b / t_len
    )


def _identity(x):
    """DataLoader collate for trajectory items (module-level: py3.14
    forkserver workers must pickle it; a lambda can't)."""
    return x


class RlTrajectories(torch.utils.data.IterableDataset):
    """Streams (seat, windows, reward) trajectories from sampled-actor stores.

    stores/weights: replay mixing by expected pass count — the integer part
    repeats every game, the fractional part subsamples (weight 0.33 ≈ a third
    of the store's games per epoch, seeded-deterministic). Fresh 1.0 beside
    three old stores at 0.33 ≈ one extra store-scan, 50% fresh samples.
    Worker-sharded by game; schedule reshuffled per epoch from the seed.
    shuffle_seed: when given, the order is drawn from it and the subsample
    from `seed`, so the two can be varied apart; None keeps one stream for
    both (the subsample's draws, then the shuffle)."""

    def __init__(
        self,
        stores: list[str],
        weights: list[float],
        stem: str,
        methods: list[str],
        seed: int = 0,
        epochs: int = 1,
        full_vis: bool = False,
        seg: int = 256,
        shuffle_seed: int | None = None,
        penalty_grouping: str = "first",
        plan: bool = False,
        sched: bool = False,
        search: dict | None = None,
        abilities: str | Path | None = None,
    ):
        self.stores = stores
        self.weights = weights
        self.stem = stem
        self.methods = methods
        self.seed = seed
        self.shuffle_seed = shuffle_seed
        self.epochs = epochs
        self.full_vis = full_vis
        self.penalty_grouping = penalty_grouping
        self.plan = plan
        self.sched = sched
        self.search = search  # {"bar": the acting bar} or None
        self.abilities = abilities
        # Collate WORKER-SIDE at exactly the learner's seg size.
        # Yielding per-window example dicts shipped ~20 tensors x hundreds of
        # windows x2 (masked + fv) through the DataLoader's shm+pickle path for
        # the single main process to deserialize and collate: measured 87% of
        # the train phase in loader handoff, main process at 83% CPU while six
        # workers idled at 25% and the GPU sat ~10% busy. Chunking here at the
        # same boundaries the main process used keeps segmentation and padding
        # IDENTICAL, so the change is verifiable byte-for-byte rather than
        # to a tolerance.
        self.seg = seg

    def schedule(self, games: list, epoch: int) -> list[tuple[int, int]]:
        """One epoch's (store, game) visits in order: the subsample, then the shuffle."""
        import random as _random

        rng = _random.Random(self.seed + epoch)
        schedule = []
        for si, (gs, w) in enumerate(zip(games, self.weights)):
            for g in gs:
                reps = int(w) + (1 if rng.random() < w - int(w) else 0)
                schedule += [(si, g)] * reps
        if self.shuffle_seed is not None:
            rng = _random.Random(self.shuffle_seed + epoch)
        rng.shuffle(schedule)
        return schedule

    def __iter__(self):
        from anvil.bridge.featurize import Featurizer
        from anvil.store.trajectories import open_store

        info = torch.utils.data.get_worker_info()
        wid, nw = (info.id, info.num_workers) if info else (0, 1)
        feat = Featurizer(self.stem, self.methods, abilities=self.abilities)
        opened = [open_store(s) for s in self.stores]
        for epoch in range(self.epochs):
            schedule = self.schedule([o.game_indices() for o in opened], epoch)
            for si, g in schedule:
                if (g * 2654435761 + si) % nw != wid:
                    continue
                # SCHED_COUNTERS accumulates in THIS (worker) process; the
                # learner only sees what rides the item — ship per-game
                # deltas (--workers > 0 would otherwise leave the
                # learner-side dict empty)
                snap = dict(SCHED_COUNTERS) if self.sched else None
                search_counts: Counter | None = Counter() if self.search else None
                trajs, skip = game_trajectories(
                    opened[si],
                    feat,
                    g,
                    full_vis=self.full_vis,
                    penalty_grouping=self.penalty_grouping,
                    plan=self.plan,
                    sched=self.sched,
                    search=self.search,
                    counts=search_counts,
                )
                if skip is not None:
                    yield {"skip": skip, "g": g, **({"search_counts": dict(search_counts)} if search_counts else {})}
                    continue
                st = opened[si]
                store_of = getattr(st, "_store_of", None)
                if store_of is not None:
                    st = store_of[g]
                mu_meta = getattr(st, "mu_meta", None) or {}
                mu_step = mu_meta.get("step")
                # mu_tau: the GENERATION temperature — recorded mu logps are
                # tempered (act() reports the sampled distribution), so the
                # tripwire recompute must use it; per-store because replay
                # mixtures may span runs at different temperatures
                mu_tau = mu_meta.get("temperature", 1.0)
                sched_delta = (
                    {k: SCHED_COUNTERS.get(k, 0) - snap.get(k, 0) for k in SCHED_COUNTERS}
                    if self.sched
                    else None
                )
                for seat, exs, reward, rej, exs_fv in trajs:
                    plain = [e for e, _ in exs]
                    n = max(1, self.seg)
                    segs = [collate(plain[i : i + n]) for i in range(0, len(plain), n)]
                    if self.plan:
                        # D6 side tensors (the seqlabels post-collate pattern,
                        # aligned on dim 0 so OOM slicing keeps them in step);
                        # act-target width = sa vocab + OOV + 3 summary bits,
                        # the plan_act_head contract
                        width = len(feat.sa_vocab) + 1 + 3
                        for s, i in zip(segs, range(0, len(plain), n)):
                            chunk = plain[i : i + n]
                            T = len(chunk)
                            s["plan_turn"] = torch.tensor(
                                [e.get("_plan_turn", -1) for e in chunk], dtype=torch.int64
                            )
                            s["plan_first"] = torch.tensor(
                                [bool(e.get("_plan_first")) for e in chunk]
                            )
                            act = torch.zeros(T, width)
                            delta = torch.zeros(T, len(PLAN_DELTA_AXES))
                            dvalid = torch.zeros(T)
                            for j, e in enumerate(chunk):
                                if e.get("_plan_first"):
                                    for sid in e.get("_plan_act_ids", []):
                                        act[j, sid] = 1.0
                                    act[j, -3:] = torch.tensor(e.get("_plan_bits", [0.0] * 3))
                                    if "_plan_delta" in e:
                                        delta[j] = torch.tensor(e["_plan_delta"])
                                        dvalid[j] = 1.0
                            s["plan_act_tgt"] = act
                            s["plan_delta_tgt"] = delta
                            s["plan_delta_valid"] = dvalid
                    if self.sched:
                        # M10 v2 side tensors (the same post-collate pattern;
                        # m10-build-spec §4): sched_tgt rides IN the collated
                        # batch (forward's teacher-forced decode reads it),
                        # E/R targets ride beside
                        from anvil.training.dataset import SCHED_CAP

                        for s, i in zip(segs, range(0, len(plain), n)):
                            chunk = plain[i : i + n]
                            T = len(chunk)
                            emit = torch.tensor(
                                [bool(e.get("_sched_emit")) for e in chunk]
                            )
                            tgt_full = torch.full(
                                (T, SCHED_CAP + 1), -1, dtype=torch.int64
                            )
                            e_tgt = torch.zeros(T, 7)
                            e_valid = torch.zeros(T, dtype=torch.bool)
                            r_tgt = torch.zeros(T, SCHED_CAP, 2)
                            r_valid = torch.zeros(T, SCHED_CAP, dtype=torch.bool)
                            for j, e in enumerate(chunk):
                                if "_sched_tgt" in e:
                                    tgt_full[j] = e["_sched_tgt"]
                                if "_sched_e_tgt" in e:
                                    e_tgt[j] = torch.tensor(e["_sched_e_tgt"])
                                    e_valid[j] = True
                                if "_sched_r_tgt" in e:
                                    r_tgt[j] = e["_sched_r_tgt"]
                                    r_valid[j] = e["_sched_r_valid"]
                            s["sched_emit"] = emit
                            # forward()'s decode consumes the first CAP steps
                            s["sched_tgt"] = tgt_full[:, :SCHED_CAP]
                            s["sched_tgt_full"] = tgt_full
                            s["sched_e_tgt"] = e_tgt
                            s["sched_e_valid"] = e_valid
                            s["sched_r_tgt"] = r_tgt
                            s["sched_r_valid"] = r_valid
                    alloc_exs: list = []
                    if self.search:
                        # side tensors per seg (the sched pattern); the
                        # unbiased searched windows ride beside as plain
                        # examples for the post-epoch tau derivation
                        for s, i in zip(segs, range(0, len(plain), n)):
                            chunk = plain[i : i + n]
                            s["acted"] = torch.tensor([bool(e.get("_acted")) for e in chunk])
                            s["search_mu"] = torch.tensor([bool(e.get("_search_mu")) for e in chunk])
                            s["alloc_valid"] = torch.tensor([bool(e.get("_alloc_valid")) for e in chunk])
                            s["alloc_label"] = torch.tensor(
                                [float(e.get("_alloc_label", 0)) for e in chunk], dtype=torch.float32
                            )
                            s["alloc_weight"] = torch.tensor(
                                [float(e.get("_alloc_weight", 1.0)) for e in chunk], dtype=torch.float32
                            )
                            if self.search.get("soft"):
                                # ADR-0135: [T, C] search values, NaN = no value
                                cw = s["cand_mask"].shape[1]
                                sq = torch.full((len(chunk), cw), float("nan"))
                                for j, e in enumerate(chunk):
                                    for c, q in (e.get("_soft_q") or {}).items():
                                        if c < cw:
                                            sq[j, c] = q
                                s["soft_q"] = sq
                        for e in plain:
                            if e.get("_alloc_valid"):
                                alloc_exs.append(
                                    ({k: v for k, v in e.items() if torch.is_tensor(v)},
                                     int(e.get("_alloc_label", 0)), float(e.get("_alloc_weight", 1.0)))
                                )
                    yield {
                        "g": g,
                        "si": si,
                        "seat": seat,
                        "reward": reward,
                        "t_len": len(plain),
                        **(
                            {"search_counts": dict(search_counts)}
                            if search_counts is not None and seat == min(s for s, *_ in trajs)
                            else {}
                        ),
                        **({"alloc_exs": alloc_exs} if self.search else {}),
                        # per-game accounting delta rides the FIRST seat's
                        # item only (two seats per game — no double count)
                        **(
                            {"sched_counters": sched_delta}
                            if sched_delta is not None and seat == min(s for s, *_ in trajs)
                            else {}
                        ),
                        "segs": segs,
                        "segs_fv": [collate(exs_fv[i : i + n]) for i in range(0, len(exs_fv), n)],
                        # mu_step: which checkpoint generated these mu
                        # records — the recompute tripwire only applies
                        # when it matches the ref net (replay stores were
                        # sampled under older checkpoints)
                        "mu_step": mu_step,
                        "mu_tau": mu_tau,
                        "rej": torch.tensor(rej, dtype=torch.float32),
                        "mu_logp": torch.tensor([r["logp"] for _, r in exs], dtype=torch.float32),
                    }


class AuxShare:
    """ADR-0057 discipline for a per-trajectory aux term, in one object (the
    w_seq / w_plan / w_sched pattern): measured over the first `calib_steps`
    optimizer steps, then w = frac * mean|PG per trajectory| / mean raw,
    frozen and written to <name>_calibration.json; an explicit `w` skips
    calibration (the driver carries iteration-0's value). The live share
    w * raw / |PG| is the calibration identity, measured per log window."""

    def __init__(self, name: str, frac: float, w: float, calib_steps: int, out_dir: Path):
        self.name, self.frac, self.calib_steps, self.out_dir = name, frac, calib_steps, out_dir
        self.w: float | None = w if w else (None if frac else 0.0)
        self.calib_raw = self.calib_pg = 0.0
        self.calib_traj = self.calib_steps_seen = 0
        self.share_raw = self.share_pg = 0.0
        self.share_traj = 0

    @property
    def active(self) -> bool:
        return bool(self.w)

    def observe(self, raw: float, pg: float) -> None:
        if self.w is None:
            self.calib_raw += abs(raw)
            self.calib_pg += abs(pg)
            self.calib_traj += 1
        else:
            self.share_raw += abs(raw)
            self.share_pg += abs(pg)
            self.share_traj += 1

    def on_step(self) -> None:
        if self.w is not None or not self.calib_traj:
            return
        self.calib_steps_seen += 1
        if self.calib_steps_seen < self.calib_steps:
            return
        mean_pg = self.calib_pg / max(self.calib_traj, 1)
        raw = self.calib_raw / max(self.calib_traj, 1)
        self.w = self.frac * mean_pg / max(raw, 1e-4)
        cal = {
            f"w_{self.name}": self.w,
            f"{self.name}_frac": self.frac,
            "mean_abs_pg_per_traj": mean_pg,
            f"{self.name}_raw_at_calib": raw,
            "calib_steps": self.calib_steps_seen,
            "calib_traj": self.calib_traj,
        }
        (self.out_dir / f"{self.name}_calibration.json").write_text(json.dumps(cal, indent=1) + "\n")
        print(f"[rl] w_{self.name} calibrated: {cal}")

    def window(self) -> dict:
        row = {}
        if self.w is not None:
            row[f"w_{self.name}"] = round(self.w, 6)
        if self.w and self.share_traj and self.share_pg > 0:
            row[f"{self.name}_share"] = round(
                self.w * (self.share_raw / self.share_traj) / (self.share_pg / self.share_traj), 5
            )
        self.share_raw = self.share_pg = 0.0
        self.share_traj = 0
        return row


@torch.no_grad()
def plan_pass0(net, segs: list, dev: str) -> None:
    """D6 detached carry, the materialize-once answer to the two-pass loop
    (m9-d6-plan-latent-spec §4): recompute each turn's emission vector with
    `net` at the turn-first rows (has_plan absent there — serve parity) and
    attach plan_vec/has_plan to every segment. Segments are one seat's
    trajectory in order, so a turn spanning segments still finds its
    emission in the trajectory-wide dict. Attached tensors are dim-0
    aligned — OOM slicing in forward_segments keeps them in step."""
    d = net.assemble.plan_tok.shape[-1]
    vecs: dict[int, torch.Tensor] = {}
    for s in segs:
        idx = s["plan_first"].nonzero(as_tuple=True)[0]
        if not idx.numel():
            continue
        sub = {
            k: v[idx].to(dev)
            for k, v in s.items()
            if torch.is_tensor(v) and k not in ("plan_vec", "has_plan")
        }
        with _amp(dev):
            out = net(sub)
        for j, row in enumerate(idx.tolist()):
            vecs[int(s["plan_turn"][row])] = out["plan"][j].float().cpu()
    for s in segs:
        T = s["plan_turn"].shape[0]
        pv = torch.zeros(T, d)
        hp = torch.zeros(T)
        for row in range(T):
            t = int(s["plan_turn"][row])
            if not bool(s["plan_first"][row]) and t in vecs:
                pv[row] = vecs[t]
                hp[row] = 1.0
        s["plan_vec"] = pv
        s["has_plan"] = hp


def make_forward_segments(dev: str, seg: int):
    """Segmented GPU forward passes over a trajectory's examples.

    VRAM elasticity: seg is pure micro-batching — activation peak scales
    with it, semantics don't — so cotenant memory pressure (a resident
    ComfyUI job) is absorbed by halving it and retrying instead of
    crashing the iteration. At the halving floor the learner PARKS for
    the cotenant instead of raising (scale-to-zero), and after a quiet
    stretch a free-VRAM tier probe restores seg toward the launch size,
    so one squeeze does not stick for the run (anvil.training.vram)."""
    from anvil.training.vram import free_mb, park_for_cotenant, seg_tier

    seg_size = {"n": seg, "target": seg, "ok": 0}
    RESTORE_AFTER = 256  # clean segments before probing back up

    def forward_segments(model, segs, grad: bool):
        # GENERATOR, deliberately: with grad on, each yielded fwd holds a
        # ~GB-scale autograd graph — the caller must backward/drop it before
        # the next segment runs. Materializing the list OOM'd on the first
        # real store (grindy games reach 2K+ decisions/seat = 8+ segments).
        #
        # Segments arrive PRE-COLLATED from the loader worker at the same seg
        # size, so the common path is one forward per segment and the tensors
        # are already batch-first. OOM elasticity still works: halving splits
        # a collated segment by SLICING dim 0, which inherits the parent's
        # padding — marginally wasteful, but numerically identical to the
        # unsplit pass (padding is masked), where re-collating a sub-range
        # would change the padded width.
        for s in segs:
            # every collate() output is batch-first with the same leading dim,
            # so any entry answers "how many windows" and slicing dim 0 is
            # valid across all of them
            b = next(iter(s.values())).shape[0]
            i = 0
            while i < b:
                n = min(seg_size["n"], b - i)
                try:
                    seg = {k: (v if n == b else v[i : i + n]).to(dev) for k, v in s.items()}
                    ctx = torch.enable_grad() if grad else torch.no_grad()
                    with ctx, _amp(dev):
                        fwd = model(seg)
                except torch.cuda.OutOfMemoryError:
                    seg_size["ok"] = 0
                    torch.cuda.empty_cache()
                    if seg_size["n"] <= 8:
                        # scale-to-zero: below this the fixed footprint
                        # dominates. Park ONLY for genuine scarcity and
                        # retry; a floor OOM with VRAM free re-raises
                        # (fragmentation/bug — not parkable)
                        if park_for_cotenant("rl learner"):
                            continue
                        raise
                    seg_size["n"] //= 2
                    print(f"[rl] OOM at seg {n} -> retrying at {seg_size['n']}")
                    continue
                yield seg, fwd
                i += n
                # scale-back-up: after a quiet stretch, restore toward the
                # launch seg if the free-VRAM tier allows (no trial OOM —
                # the probe reads mem_get_info against the autotune tiers)
                seg_size["ok"] += 1
                if seg_size["n"] < seg_size["target"] and seg_size["ok"] >= RESTORE_AFTER:
                    seg_size["ok"] = 0
                    t = min(seg_size["target"], seg_tier(free_mb()))
                    if t > seg_size["n"]:
                        print(f"[rl] VRAM recovered -> seg {t}")
                        seg_size["n"] = t

    return forward_segments


def main() -> None:
    import argparse

    from anvil.training.train import build_net

    ap = argparse.ArgumentParser(description="V-trace self-play learner (M2 D6)")
    ap.add_argument("--store", required=True, help="csv of iteration store dirs")
    ap.add_argument(
        "--weights",
        default=None,
        help="csv of expected passes per store (replay mixing; fractions subsample); default all 1",
    )
    ap.add_argument("--ckpt", required=True, help="init/pi checkpoint (last.pt)")
    ap.add_argument(
        "--ref-ckpt", default=None, help="mu-recompute tripwire checkpoint (default: --ckpt)"
    )
    ap.add_argument(
        "--critic-ckpt",
        default=None,
        help="full-vis critic checkpoint (d6-vtrace-loop §6f): "
        "pass-A values (baseline + bootstrap) come from this "
        "frozen net on full-vis windows; the policy's own "
        "masked value head keeps training on the same vs "
        "targets. Off = v0 behavior (masked head values).",
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument(
        "--pay-lr",
        type=float,
        default=None,
        help="separate lr for the M9 §3c payment params (pay_ prefix). "
        "The loop takes one optimizer step per --traj-per-step "
        "trajectories (~417/iteration at loop volumes), so at the "
        "trunk lr a fresh head displaces <=0.03 across a whole probe "
        "run: pay_bias would sit at its +2.0 init and pay_kind_emb "
        "would never reach the ~0.1 per-element scale its neighbours "
        "carry. m9-plan D4 recipe pin 2. None = one group (v0).",
    )
    ap.add_argument("--wd", type=float, default=0.0)
    ap.add_argument("--traj-per-step", type=int, default=4)
    ap.add_argument("--seg", type=int, default=256, help="windows per GPU pass")
    ap.add_argument("--gamma", type=float, default=1.0)
    ap.add_argument("--rho-bar", type=float, default=1.0)
    ap.add_argument("--c-bar", type=float, default=1.0)
    ap.add_argument("--value-weight", type=float, default=0.5)
    # ADR-0118 / ADR-0119 step 1: the value anchor + the per-term trunk gradient-norm row
    ap.add_argument("--value-anchor", default=None, metavar="BANK_DIR",
                    help="the value anchor: the Build 1 fit's replay terms on the banked rollout "
                         "truth (bank-state.pt: RankNet + BCE on rollout win rates; bank-leaf.pt: "
                         "the full-vis critic's leaf values + the composite ranking), one mini-batch "
                         "per optimizer step, so the head that serves as the search's leaf stays on "
                         "rollout truth while V-trace trains it; off by default")
    ap.add_argument("--anchor-weight", type=float, default=0.5, help="the anchor term's weight (the value term's own scale)")
    ap.add_argument("--anchor-batch", type=int, default=96, help="state-bank rows per anchor step")
    ap.add_argument("--anchor-every", type=int, default=1,
                    help="ADR-0124: one anchor mini-batch every K optimizer steps — the draw budget. Size it so one "
                         "iteration's draws stay under a quarter pass of the bank (at 3.9 passes per iteration "
                         "the head memorizes an 8,403-row bank: all-rows rho 0.84 vs holdout 0.33); 1 = every "
                         "step, the pre-ADR-0124 recipe")
    ap.add_argument("--anchor-leaf-cap", type=int, default=96,
                    help="leaf rows per anchor step (one window's leaves, capped); 0 = the state bank only")
    ap.add_argument("--anchor-families", default="state,leaf", help="csv of state,leaf")
    ap.add_argument("--grad-norm-every", type=int, default=50,
                    help="every N optimizer steps, the per-term TRUNK gradient norms (gn_<term>: pg, v, ent, "
                         "plan, sched, distill, alloc on that step's first segment; anchor on its batch) — "
                         "which loss moves the trunk (ADR-0118 addendum); 0 = off")
    ap.add_argument("--trunk-lr", type=float, default=None,
                    help="lr group for everything upstream of the value head's detach (cards., assemble., trunk.; "
                         "the sched / plan assembler groups keep theirs); None = --lr. ADR-0119 rung 2 attribution")
    ap.add_argument("--value-head-lr", type=float, default=None,
                    help="lr group for value_head.*; None = --lr. ADR-0119 rung 2 attribution")
    ap.add_argument("--alloc-stopgrad-trunk", action="store_true",
                    help="the allocation head reads a detached [STATE] read-out: its loss trains the head alone "
                         "and gn_alloc reads 0. Off by default: the loop's term has trained the trunk since ADR-0112")
    ap.add_argument("--abil-lr", type=float, default=None,
                    help="lr group for cand_abil_proj.* (the candidate text projection, zero until the trainer "
                         "loads the ability table); None = --lr. The stack projections' text columns share a "
                         "weight with their other inputs and take no group of their own")
    ap.add_argument("--value-stopgrad-trunk", action="store_true",
                    help="ADR-0119 ladder rung 2: the value head reads a detached [STATE] read-out, so every "
                         "value-side term (V-trace, the anchor, the distill carry's value BCE) trains the head "
                         "alone and no value gradient reaches the trunk (gn_v / gn_anchor read 0); the trunk "
                         "is the policy's. Off by default")
    ap.add_argument(
        "--ent-weight",
        type=float,
        default=3e-3,
        help="weight on the hinge entropy-floor penalty (ADR-0017: "
        "the always-on bonus had no equilibrium and ran away)",
    )
    ap.add_argument(
        "--ent-floor",
        type=float,
        default=0.08,
        help="hinge target: penalize segments whose MEAN composite "
        "entropy falls below this; zero gradient above. Default "
        "~half the BC-init mean (~0.15) — a collapse guard, not "
        "a pin (pinning at init would forbid legitimate "
        "sharpening)",
    )
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--grad-probe", default=None,
                    help="write the gradient probe here and take no optimizer step (anvil.training.grad_probe); "
                         "--out is still required and gets no checkpoint")
    ap.add_argument("--grad-probe-buckets", type=int, default=8, help="buckets per store")
    ap.add_argument("--grad-probe-pool-stores", action="store_true",
                    help="bucket by game index alone, so the same index in every store (one seed played "
                         "several ways) shares a bucket")
    ap.add_argument("--grad-probe-adv-file", default=None,
                    help="JSON {'<store name>:<game>:<seat>': {'r': reward, 'adv': a}}: the probe's policy-gradient "
                         "advantage is the constant `adv` at every window of that trajectory, in place of "
                         "V-trace's; a trajectory without a row is skipped, and `r` is checked against the loader's. The table "
                         "carries no cast penalty: compare it with a V-trace probe run at --penalty 0")
    ap.add_argument("--grad-probe-save-sums", default=None, metavar="GROUP",
                    help="also write the bucket sums of one parameter group (e.g. trunk) beside the probe, so two "
                         "probes of the same games can be crossed (scripts/grad_probe_cross.py)")
    ap.add_argument("--grad-probe-lambda", type=float, default=None,
                    help="the probe's policy-gradient advantage is GAE(lambda) on the value head's own values "
                         "(1.0 is the outcome minus the value); for on-policy rows only, the ratios are not applied")
    ap.add_argument("--grad-probe-dump-values", default=None, metavar="JSONL",
                    help="append one row per probed trajectory: the head's value, the phase index and the "
                         "active-player flag at every window, and the reward (the input of a value-shift table)")
    ap.add_argument("--grad-probe-vshift-file", default=None, metavar="JSON",
                    help="JSON {'<phase>:<is_ap>': shift}: with --grad-probe-lambda, the shift of a window's cell is "
                         "subtracted from its value before the advantage. A shift is a function of the state alone, "
                         "so the lambda = 1 gradient's mean is unchanged; a lower lambda loses the cell-mean error")
    ap.add_argument("--grad-probe-term", choices=("total", "pg"), default="total",
                    help="pg: the policy-gradient term alone; total: the per-trajectory loss as trained "
                         "(the per-step terms, the value anchor among them, are not in the probe)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument(
        "--shuffle-seed",
        type=int,
        default=None,
        help="draw the batch order from this seed and the replay subsample from --seed (a diagnostic: "
        "vary one with the other fixed); unset, --seed draws both from one stream",
    )
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument(
        "--tripwire-every", type=int, default=25, help="mu-recompute check every Nth trajectory"
    )
    ap.add_argument(
        "--penalty",
        type=float,
        default=0.0,
        help="rejected-intent penalty lambda (d6-vtrace-loop §6c): "
        "negative reward on vetoed cast attempts and dropped/"
        "repaired combat declarations; 0 = off. ADR-0054 pricing "
        "= 0.01 with --penalty-grouping first (per-window "
        "exposure strictly below one held turn's measured cost). "
        "A reward change is an RL-chain boundary — never mix "
        "replay stores across different lambda values.",
    )
    ap.add_argument(
        "--penalty-grouping",
        choices=["first", "event"],
        default="first",
        help="§6c pricing basis (ADR-0054): first = one penalty per "
        "veto WINDOW (re-ask chain continuations free — chain "
        "length is realizer walk-down, not graded intent); "
        "event = the superseded per-attempt pricing (era "
        "reproduction only).",
    )
    # ---- C-seq + C2a policy-side aux (ADR-0054) ----
    ap.add_argument(
        "--seq-labels",
        default=None,
        help="csv of forced-seq labels.jsonl paths or campaign run dirs "
        "(ADR-0054 C-seq). With --seq-stores, enables the sequence-"
        "contrastive term L_seq = -A*[logp(cast*) - logp(pass)] and "
        "the C2a masked-head aux at the same fork windows. Labels "
        "are policy-conditional: pass only THIS iteration's fresh "
        "campaign output.",
    )
    ap.add_argument(
        "--seq-stores",
        default=None,
        help="csv of drill fork stores carrying the fork windows the "
        "seq labels join to (keyed header.fork.pg/fp = labels i/fp)",
    )
    ap.add_argument(
        "--seq-frac",
        type=float,
        default=0.1,
        help="target share of policy-gradient loss magnitude the seq "
        "term carries (w_seq calibrated over --seq-calib-steps, "
        "then frozen and logged)",
    )
    ap.add_argument("--seq-calib-steps", type=int, default=50)
    ap.add_argument(
        "--seq-w",
        type=float,
        default=0.0,
        help="explicit w_seq (skips calibration). ADR-0054 calibrates at "
        "RUN start, not per invocation: the driver calibrates in "
        "iteration 0 and carries the value forward via loop_state — "
        "otherwise every iteration's first --seq-calib-steps "
        "optimizer steps (~28%% of an iteration) run with the seq "
        "term silently off.",
    )
    ap.add_argument(
        "--seq-agree-min",
        type=float,
        default=0.5,
        help="act_first_agree threshold below which a point falls back "
        "to the cast-mass-vs-pass contrast (ADR-0054 pin 1)",
    )
    ap.add_argument("--seq-clip", type=float, default=0.25, help="advantage clip (at birth)")
    ap.add_argument(
        "--plan",
        action="store_true",
        help="D6 plan latent (m9-d6-plan-latent-spec): detached per-turn "
        "carry (pass-0 emission vectors fed to both passes) + the joint "
        "aux term at emission rows. Off = byte-identical to pre-D6.",
    )
    ap.add_argument(
        "--plan-frac",
        type=float,
        default=0.0,
        help="target share of PG loss magnitude for the plan-aux term "
        "(w_plan calibrated over --plan-calib-steps, then frozen and "
        "logged — the w_seq pattern; driver carries iteration-0's "
        "value forward via --plan-w)",
    )
    ap.add_argument(
        "--plan-w",
        type=float,
        default=0.0,
        help="explicit w_plan (skips calibration; the --seq-w lesson)",
    )
    ap.add_argument("--plan-calib-steps", type=int, default=50)
    ap.add_argument(
        "--plan-lr",
        type=float,
        default=None,
        help="separate lr for the D6 plan params (plan_ heads + "
        "assemble.plan_proj) — the --pay-lr rationale verbatim: at "
        "trunk lr the zero-init proj never leaves init and a clean "
        "negative is uninterpretable (spec §2 pins 1e-3)",
    )
    ap.add_argument(
        "--plan-proj-lr",
        type=float,
        default=None,
        help="separate (slower) lr for assemble.plan_proj — the consumption "
        "wire gets dense PG gradient every carried window and needs no "
        "starvation compensation; default = --plan-lr",
    )
    ap.add_argument(
        "--sched",
        action="store_true",
        help="M10 v2 schedule surface (m10-build-spec): discrete-carry slot "
        "tokens (read verbatim from mu sched fields when present) + the "
        "E/R aux term at emission rows (the own-emission decode CE was "
        "retired at ADR-0086; decode trains only on --seed-labels). "
        "Off = byte-identical to pre-M10.",
    )
    ap.add_argument(
        "--sched-frac",
        type=float,
        default=0.0,
        help="target share of PG loss magnitude for the sched-aux term "
        "(w_sched calibrated over --sched-calib-steps — the w_plan "
        "pattern verbatim)",
    )
    ap.add_argument(
        "--sched-w",
        type=float,
        default=0.0,
        help="explicit w_sched (skips calibration)",
    )
    ap.add_argument("--sched-calib-steps", type=int, default=50)
    ap.add_argument(
        "--sched-lr",
        type=float,
        default=None,
        help="separate lr for the sched heads (sched_ decode/E/R params) — "
        "the starved-fresh-param arithmetic (build spec pins 1e-3)",
    )
    ap.add_argument(
        "--sched-proj-lr",
        type=float,
        default=None,
        help="separate (slower) lr for the slot-token input path "
        "(assemble.sched_*) — dense PG gradient at every carried window; "
        "at the head's lr the kl guard binds at the first iteration (guard "
        "posture pin: 1e-4); default = --sched-lr",
    )
    ap.add_argument(
        "--pay-pg-mask",
        action="store_true",
        help="M10 PG staged mask: payment (pay_class) windows contribute no "
        "policy gradient — advantage-masked, labels untouched (tripwire-"
        "safe). ON in the sched recipe from birth; unmask is a recorded "
        "recipe event under the pre-registered condition.",
    )
    ap.add_argument(
        "--pay-labels",
        default=None,
        help="M10 R5 (ADR-0075/0082): certified payment evalset dir — "
        "class-CE supervised aux on the pay head at the banked observe "
        "windows (the seq-batch pattern; the ONLY pay training signal "
        "under --pay-pg-mask). NEVER point this at the holdout.",
    )
    ap.add_argument(
        "--pay-observe",
        default=None,
        help="observe-frames dir for --pay-labels (post-boundary sv=2 "
        "frames: observe-jobs.jsonl + observe-certout.jsonl + "
        "observe-lane-*.obs.zst)",
    )
    ap.add_argument("--paylab-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for the pay-label "
                    "term (w_paylab calibration, the w_seq pattern)")
    ap.add_argument("--paylab-w", type=float, default=0.0,
                    help="explicit w_paylab (skips calibration)")
    ap.add_argument("--paylab-calib-steps", type=int, default=50)
    ap.add_argument(
        "--seed-labels",
        default=None,
        help="M10 R5: minted best-arm seed labels (seed_sched_labels.py) — "
        "since ADR-0086 the PRIMARY (only) decode/emission supervision, "
        "certified sweep windows (era-asset)",
    )
    ap.add_argument(
        "--seed-store",
        default=None,
        help="the ceiling census store the seed labels rejoin against",
    )
    ap.add_argument("--seedlab-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for the seed term")
    ap.add_argument("--seedlab-w", type=float, default=0.0)
    ap.add_argument("--seedlab-calib-steps", type=int, default=50)
    ap.add_argument(
        "--lab-k", type=int, default=0,
        help="ADR-0088 fixed-batch subsampling: build the pay/seed label "
        "batches in k-window chunks and apply ONE chunk per optimizer step "
        "(epoch-shuffled, without replacement) instead of the full batch — "
        "the memorization-impulse fix. 0 = legacy full-batch "
        "(calibration always measures the full batch either way)")
    ap.add_argument(
        "--lab-warmup", type=int, default=0,
        help="ADR-0088: linear 0->w ramp over the first N APPLIED steps of "
        "each fixed-batch term (per invocation) — spreads whatever impulse "
        "survives --lab-k. 0 = off")
    ap.add_argument("--follow-frac", type=float, default=0.0,
                    help="ADR-0092 feed-and-follow term: target share of PG "
                    "loss magnitude for the CE on the priority pointer at "
                    "certified mint windows with the certified arm FED "
                    "(built from --seed-labels/--seed-store, certified rows "
                    "only). 0 = off")
    ap.add_argument("--follow-w", type=float, default=0.0)
    ap.add_argument("--follow-calib-steps", type=int, default=50)
    ap.add_argument(
        "--seq-margin",
        type=float,
        default=6.0,
        help="hinge on the L_seq contrast at ±margin (log-prob units): a "
        "window already preferring its target by e^margin odds gives "
        "zero gradient, bounding |L_seq| ≤ seq_clip*margin. 0 = raw "
        "unbounded contrast, which diverges; keep > 0.",
    )
    ap.add_argument(
        "--kl-abort",
        type=float,
        default=0.0,
        help="end the phase early if a log-window's mean kl_mu exceeds "
        "this (0 = off). A runaway diverges exponentially within one "
        "phase (measured: 0.05 -> 20 in ~300 steps); the driver "
        "guard still rejects the ckpt — this just stops wasting steps "
        "and leaves a cleaner state.",
    )
    # ---- ADR-0113: the loop wiring — the search's rows in
    # the trainer. --search turns on the acted-window merge (the loader),
    # the un-acted KL / tripwire basis, the pick-distillation CE on the
    # acted windows, the allocation head's BCE on the searched windows and
    # the post-epoch tau derivation on the unbiased sample ----
    ap.add_argument(
        "--search",
        action="store_true",
        help="the stores carry the search directive's rows "
        "(search.jsonl, ingested from the run's labels) — join them, merge "
        "the acted windows under the search's behavior distribution, train "
        "the search-row terms. Off = byte-identical to the pre-wiring loop.",
    )
    ap.add_argument("--search-bar", type=float, default=0.10,
                    help="the recipe's acting bar (the allocation label = margin >= bar)")
    ap.add_argument("--search-join-min", type=float, default=0.99,
                    help="abort the phase when the search rows' match rate falls below this "
                    "(the join-reports-its-match-rate rule, ADR-0111)")
    ap.add_argument("--distill-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for the pick-distillation CE on "
                    "the acted (realized) windows (w_distill calibrated over "
                    "--distill-calib-steps; 0 = off)")
    ap.add_argument("--distill-w", type=float, default=0.0, help="explicit w_distill (skips calibration)")
    ap.add_argument("--distill-calib-steps", type=int, default=50)
    # ADR-0135 (M13 Build 3, the soft-targets arm): the search's ranking as a
    # training target at the windows where it does not act
    ap.add_argument("--soft-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for the soft-target KL on the searched, "
                    "un-acted windows: KL(t || the policy over the valued candidates), t = the policy "
                    "detached and tilted by exp(search value / --soft-temp). Needs --search. 0 = off, and the loader builds nothing")
    ap.add_argument("--soft-w", type=float, default=0.0, help="explicit w_soft (skips calibration)")
    ap.add_argument("--soft-calib-steps", type=int, default=50)
    ap.add_argument("--soft-temp", type=float, default=0.1,
                    help="the soft target's temperature, in win probability (0.1 = the acting bar: "
                    "one bar of value difference is one nat)")
    ap.add_argument("--soft-clip", type=float, default=2.0,
                    help="per-window cap on the soft-target KL, in nats (clips at birth)")
    ap.add_argument("--alloc-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for the allocation head's BCE on "
                    "every searched window (0 = the head does not train)")
    ap.add_argument("--alloc-w", type=float, default=0.0, help="explicit w_alloc (skips calibration)")
    ap.add_argument("--alloc-calib-steps", type=int, default=50)
    ap.add_argument("--alloc-recall", type=float, default=0.9,
                    help="the tau re-derivation's recall target on the unbiased sample "
                    "(the floor's windows; every searched window under the uniform rate)")
    ap.add_argument("--alloc-floor", type=float, default=0.1,
                    help="the serve-side floor recorded with the tau (the worker's -searchfloor)")
    ap.add_argument("--alloc-min-pos", type=int, default=20,
                    help="fewer positives than this in the unbiased sample keeps the previous tau")
    ap.add_argument("--alloc-sample-cap", type=int, default=4000,
                    help="reservoir cap on the unbiased windows kept for the tau pass")
    ap.add_argument("--abilities", default=None,
                    help="ability-table stem for cand_ak / stack_ak / surface distillation; without it "
                    "the trainer loads no table (the checkpoint config's `abilities` is not a default)")
    ap.add_argument("--opt-state", default=None,
                    help="path to previous iteration's opt_state.pt to restore AdamW moments "
                    "(preserves this invocation's configured LRs; falls back cleanly on mismatch)")
    ap.add_argument("--surf-distill-frac", type=float, default=0.0,
                    help="target share of PG loss magnitude for online surface distillation from "
                    "-searchsurf sub-rows in the store(s); 0 = off")
    ap.add_argument("--surf-distill-w", type=float, default=0.0,
                    help="explicit w_surf_distill (skips calibration)")
    ap.add_argument("--surf-distill-calib-steps", type=int, default=50)
    ap.add_argument("--surf-distill-temp", type=float, default=0.025,
                    help="leaf-value softmax temperature for online surface distillation")
    ap.add_argument("--surf-distill-batch", type=int, default=8,
                    help="sub-row groups per online surface distillation step")
    ap.add_argument("--surf-distill-every", type=int, default=1,
                    help="apply online surface distillation every K optimizer steps")
    ap.add_argument("--surf-distill-kinds", default="entity_one,entity_set,mode",
                    help="csv of surface kinds for online surface distillation")
    ap.add_argument(
        "--seq-aux-weight",
        type=float,
        default=0.5,
        help="weight on the C2a masked-head aux BCE toward wr_nat at "
        "fork windows (mirrors --value-weight's scale)",
    )
    ap.add_argument(
        "--tripwire-tol",
        type=float,
        default=0.2,
        help="per-decision |recomputed - recorded| logp tolerance. "
        "bf16 serve-vs-recompute noise reaches ~0.075 on "
        "soft heads (measured, d6 smoke); real skew shows "
        "pick mismatches or O(1)+ deviations",
    )
    ap.add_argument(
        "--max-traj",
        type=int,
        default=0,
        help="stop after N trajectories (0 = whole store). "
        "Profiling/smoke only — a capped run's checkpoint is "
        "trained on a store prefix, never promote one",
    )
    ap.add_argument("--clip", type=float, default=1.0)
    ap.add_argument("--log-every", type=int, default=20)
    ap.add_argument("--device", default=get_torch_device())
    ap.add_argument(
        "--no-autocast",
        action="store_true",
        help="train without the bf16 autocast (a device without a bf16 path: mps / cpu)",
    )
    args = ap.parse_args()
    global AUTOCAST
    AUTOCAST = not args.no_autocast

    stores = args.store.split(",")
    weights = [float(w) for w in args.weights.split(",")] if args.weights else [1.0] * len(stores)
    assert len(weights) == len(stores)

    dev = args.device
    ckpt = torch.load(args.ckpt, map_location="cpu", weights_only=False)
    cfg = ckpt["config"]
    from anvil.bridge.server import check_player_target_convention

    check_player_target_convention(cfg, args.ckpt)
    methods = default_methods()
    n_sa = cfg.get("sa_vocab_size", 0)
    net = build_net(cfg["embed"], cfg["pool_manifest"], len(methods), n_sa=n_sa).to(dev)
    net.load_compat(ckpt["model"])
    net.train()
    if args.value_stopgrad_trunk:
        # ADR-0119 rung 2: the value head alone chases outcomes (model.py)
        net.value_stopgrad = True
        print("[rl] value stop-grad at the trunk: every value-side term trains the head only")
    if args.alloc_stopgrad_trunk:
        net.alloc_stopgrad = True
        print("[rl] allocation stop-grad at the trunk: the allocation term trains the head only")
    ref = build_net(cfg["embed"], cfg["pool_manifest"], len(methods), n_sa=n_sa).to(dev)
    ref_ckpt = (
        torch.load(args.ref_ckpt, map_location="cpu", weights_only=False) if args.ref_ckpt else ckpt
    )
    ref.load_compat(ref_ckpt["model"])
    ref.eval()
    critic = None
    if args.critic_ckpt:
        critic_ck = torch.load(args.critic_ckpt, map_location="cpu", weights_only=False)
        critic = build_net(cfg["embed"], cfg["pool_manifest"], len(methods), n_sa=n_sa).to(dev)
        critic.load_compat(critic_ck["model"])
        critic.eval()
        critic.requires_grad_(False)

    # Load ability table into net/ref/critic + Featurizer so cand_ak, stack_ak,
    # and online surface distillation match serve-time inputs.
    abil_stem = trainer_abilities(args.abilities, cfg)
    if abil_stem:
        abil_p = Path(abil_stem)
        if not abil_p.is_absolute():
            abil_p = Path(__file__).resolve().parents[2] / abil_p
        if Path(f"{abil_p}.safetensors").exists():
            from anvil.policy.surfaces import AbilityCache

            abil_stem = str(abil_p)
            abil_vecs = AbilityCache(abil_stem).vectors
            net.set_ability_table(abil_vecs)
            ref.set_ability_table(abil_vecs)
            if critic is not None:
                critic.set_ability_table(abil_vecs)
            print(f"[rl] ability table {abil_stem} ({abil_vecs.shape[0]} rows)")
        else:
            raise FileNotFoundError(f"--abilities table not found: {abil_p}.safetensors")

    # Named lr groups for fresh param families (D4 recipe pin 2 / D6 spec §2
    # — the ADR-0069 arithmetic: at trunk lr a fresh head displaces ≤~0.03
    # across a whole probe run and a clean negative is uninterpretable).
    groups = []
    if args.pay_lr is not None:
        groups.append(("pay_", args.pay_lr))
    if args.plan_lr is not None:
        # The aux HEADS keep --plan-lr (dense aux signal, no measured kl
        # path), but the consumption proj gets its own slower group — it
        # receives dense PG at every carried window, so at 1e-3 the policy
        # leaves the behavior policy at ~100x recipe speed and the kl guard
        # binds at the first iteration (measured: rms 0.0039 in 9 steps, kl
        # 0.07 pre-aux). ADR-0069's starved-param arithmetic does not apply
        # to it.
        groups.append(("plan_", args.plan_lr))
        groups.append(("assemble.plan_proj", args.plan_proj_lr
                       if args.plan_proj_lr is not None else args.plan_lr))
    if args.sched_lr is not None:
        # M10 v2: the same split — decode/E/R heads at the starved-param lr,
        # the slot-token input path (proj + embeddings, ALL densely fed
        # through attention at every carried window) at the slower group
        # from the first launch (the consumption proj's reason; pinned guard posture)
        groups.append(("sched_", args.sched_lr))
        groups.append(("assemble.sched_", args.sched_proj_lr
                       if args.sched_proj_lr is not None else args.sched_lr))
    if args.value_head_lr is not None:
        # ADR-0119 rung 2: the detached head alone chases outcomes at the
        # trunk lr and sits biased (measured: v0 ~0.60 vs rewards ~0.50 after
        # three iterations); its own group lets it catch up
        groups.append(("value_head.", args.value_head_lr))
    if args.abil_lr is not None:
        # a parameter family with no gradient history takes its own step size (ADR-0069)
        groups.append(("cand_abil_proj.", args.abil_lr))
    if args.trunk_lr is not None:
        # ADR-0119 rung 2: everything UPSTREAM of the value head's detach
        # (cards, assemble, trunk) at its own lr — AdamW scales each
        # parameter's step by its own gradient history, so removing the
        # value gradients from the trunk raises the policy's effective step
        # ~10x (measured: kl_mu 0.007 -> 0.068 over four iterations, a kl guard halt);
        # appended last so the sched / plan assembler groups keep theirs
        for prefix in ("cards.", "assemble.", "trunk."):
            if any(n_.startswith(prefix) for n_, _ in net.named_parameters()):
                groups.append((prefix, args.trunk_lr))
    if not groups:
        opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=args.wd)
    else:
        param_groups, taken = [], set()
        for prefix, lr in groups:
            named = [
                (n_, p_) for n_, p_ in net.named_parameters()
                if n_.startswith(prefix) and n_ not in taken
            ]
            if not named:
                raise ValueError(f"lr group {prefix} set but the net carries no such params")
            taken.update(n_ for n_, _ in named)
            param_groups.append({"params": [p_ for _, p_ in named], "lr": lr})
        rest = [p_ for n_, p_ in net.named_parameters() if n_ not in taken]
        opt = torch.optim.AdamW(
            [{"params": rest, "lr": args.lr}, *param_groups],
            lr=args.lr,
            weight_decay=args.wd,
        )
    if args.opt_state:
        load_opt_state_compat(opt, args.opt_state, dev)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    rl_cfg = {
        **cfg,
        "rl": {
            k: getattr(args, k.replace("-", "_"))
            for k in (
                "store",
                "weights",
                "ckpt",
                "critic_ckpt",
                "lr",
                "pay_lr",
                "plan",
                "plan_lr",
                "plan_frac",
                "plan_w",
                "plan_calib_steps",
                "sched",
                "sched_lr",
                "sched_proj_lr",
                "sched_frac",
                "sched_w",
                "sched_calib_steps",
                "pay_pg_mask",
                "pay_labels",
                "pay_observe",
                "paylab_frac",
                "paylab_w",
                "paylab_calib_steps",
                "seed_labels",
                "seed_store",
                "seedlab_frac",
                "seedlab_w",
                "seedlab_calib_steps",
                "lab_k",
                "lab_warmup",
                "follow_frac",
                "follow_w",
                "follow_calib_steps",
                "traj_per_step",
                "gamma",
                "rho_bar",
                "c_bar",
                "value_weight",
                "value_anchor",
                "anchor_weight",
                "anchor_batch",
                "anchor_every",
                "anchor_leaf_cap",
                "anchor_families",
                "grad_norm_every",
                "value_stopgrad_trunk",
                "alloc_stopgrad_trunk",
                "abil_lr",
                "trunk_lr",
                "value_head_lr",
                "ent_weight",
                "ent_floor",
                "epochs",
                "seed",
                "tripwire_tol",
                "penalty",
                "penalty_grouping",
                "seq_labels",
                "seq_stores",
                "seq_frac",
                "seq_calib_steps",
                "seq_agree_min",
                "seq_clip",
                "seq_margin",
                "seq_aux_weight",
                "kl_abort",
                "search",
                "search_bar",
                "distill_frac",
                "distill_w",
                "alloc_frac",
                "alloc_w",
                "alloc_recall",
                "alloc_floor",
                "soft_frac",
                "soft_w",
                "soft_temp",
                "soft_clip",
                "abilities",
                "opt_state",
                "surf_distill_frac",
                "surf_distill_w",
                "surf_distill_temp",
                "surf_distill_batch",
                "surf_distill_every",
                "surf_distill_kinds",
            )
        },
        **({"abilities": abil_stem} if abil_stem else {}),
        "init_step": ckpt.get("step"),
    }
    (out_dir / "config.json").write_text(json.dumps(rl_cfg, indent=2, default=str))
    metrics = open(out_dir / "metrics.jsonl", "a", buffering=1)

    ds = RlTrajectories(
        stores,
        weights,
        cfg["embed"],
        methods,
        seed=args.seed,
        shuffle_seed=args.shuffle_seed,
        epochs=args.epochs,
        full_vis=critic is not None,
        seg=args.seg,
        penalty_grouping=args.penalty_grouping,
        plan=args.plan,
        sched=args.sched,
        search=(
            {"bar": args.search_bar, "floor": args.alloc_floor, "soft": bool(args.soft_frac or args.soft_w)}
            if args.search else None
        ),
        abilities=abil_stem,
    )
    loader = torch.utils.data.DataLoader(
        ds,
        batch_size=None,
        num_workers=args.workers,
        collate_fn=_identity,
        persistent_workers=False,
    )

    forward_segments = make_forward_segments(dev, args.seg)

    # ---- C-seq batch (ADR-0054): built once per invocation — the campaign
    # regenerates labels fresh each iteration, so one rl.py run sees one
    # policy-conditional label generation ----
    if bool(args.seq_labels) != bool(args.seq_stores):
        raise SystemExit("--seq-labels and --seq-stores go together")
    seq = None
    w_seq: float | None = args.seq_w if args.seq_w > 0 else None
    if args.seq_labels:
        from anvil.training.seqlabels import build_seq_batch

        seq = build_seq_batch(
            args.seq_labels.split(","),
            args.seq_stores.split(","),
            cfg["embed"],
            methods,
            seg=args.seg,
            agree_min=args.seq_agree_min,
            clip=args.seq_clip,
        )
        if seq is None:
            print("[rl] WARNING: seq labels joined ZERO fork windows — seq term OFF this run")
        else:
            print(
                f"[rl] seq batch: {seq['n']} fork windows / {seq['n_labels']} labels "
                f"({seq['n_cast_target']} specific-cast, {seq['n_mass']} mass-fallback; "
                f"mean |adv| {seq['mean_abs_adv']:.4f})"
            )
    # ---- M10 R5 pay-label batch (ADR-0075/0082): built once per invocation
    # from the certified evalset + banked observe frames; class-CE applied
    # every optimizer step (the seq-batch cadence). The holdout is a
    # different directory and NEVER ingests. ----
    if bool(args.pay_labels) != bool(args.pay_observe):
        raise SystemExit("--pay-labels and --pay-observe go together")
    paylab = None
    w_paylab: float | None = args.paylab_w if args.paylab_w > 0 else None
    if args.pay_labels:
        import glob as _glob

        from anvil.bridge.featurize import Featurizer as _Feat
        from anvil.training.paylabels import build_pay_batch

        if "holdout" in str(args.pay_labels):
            raise SystemExit("--pay-labels points at a holdout dir — refused "
                             "(the holdout is the generalization read)")
        ob = args.pay_observe
        paylab = build_pay_batch(
            args.pay_labels,
            f"{ob}/observe-jobs.jsonl",
            f"{ob}/observe-certout.jsonl",
            sorted(_glob.glob(f"{ob}/observe-lane-*.obs.zst")),
            _Feat(cfg["embed"], methods),
            seg=args.lab_k if args.lab_k > 0 else 64,
        )
        if paylab is None:
            print("[rl] WARNING: pay labels joined ZERO windows — pay-label term OFF this run")
        else:
            print(
                f"[rl] pay-label batch: {paylab['n']} windows "
                f"({paylab['n_pos']} positive / {paylab['n_auto']} auto; "
                f"miss {paylab['miss']}, option_mismatch {paylab['option_mismatch']})"
            )
    if bool(args.seed_labels) != bool(args.seed_store):
        raise SystemExit("--seed-labels and --seed-store go together")
    seedlab = None
    w_seedlab: float | None = args.seedlab_w if args.seedlab_w > 0 else None
    if args.seed_labels:
        from anvil.bridge.featurize import Featurizer as _Feat2
        from anvil.training.seedlabels import build_seed_batch

        # ADR-0088: comma-lists of parallel (labels, store) pairs — the mint
        # spans several source stores whose game-index ranges may collide
        # (every run's first store starts at g=0), so each labels
        # file joins ONLY its own store and the batches merge
        seed_paths = args.seed_labels.split(",")
        store_paths = args.seed_store.split(",")
        if len(seed_paths) != len(store_paths):
            raise SystemExit("--seed-labels and --seed-store lists differ in length")
        _feat2 = _Feat2(cfg["embed"], methods)
        for lp, sp in zip(seed_paths, store_paths):
            b = build_seed_batch(
                lp, sp, _feat2, seg=args.lab_k if args.lab_k > 0 else 64,
            )
            if b is None:
                print(f"[rl] WARNING: seed labels {lp} joined ZERO windows")
                continue
            if seedlab is None:
                seedlab = b
            else:
                seedlab["segs"] += b["segs"]
                seedlab["n"] += b["n"]
                seedlab["miss"] += b["miss"]
                seedlab["unmatched"] += b["unmatched"]
        if seedlab is None:
            print("[rl] WARNING: seed labels joined ZERO windows — seed term OFF this run")
        else:
            print(
                f"[rl] seed-label batch: {seedlab['n']} certified emission windows "
                f"(miss {seedlab['miss']}, unmatched {seedlab['unmatched']}, "
                f"era {seedlab['era']})"
            )
    # ADR-0092 Fork 1: the feed-and-follow batch — the same label files'
    # CERTIFIED rows, with the arm fed and the first cast as the pointer
    # target (build_follow_batch)
    follow = None
    w_follow: float | None = args.follow_w if args.follow_w > 0 else None
    if args.seed_labels and (args.follow_frac > 0 or args.follow_w > 0):
        from anvil.training.seedlabels import build_follow_batch

        for lp, sp in zip(args.seed_labels.split(","), args.seed_store.split(",")):
            b = build_follow_batch(
                lp, sp, _feat2, seg=args.lab_k if args.lab_k > 0 else 64,
            )
            if b is None:
                print(f"[rl] WARNING: follow labels {lp} joined ZERO windows")
                continue
            if follow is None:
                follow = b
            else:
                follow["segs"] += b["segs"]
                follow["n"] += b["n"]
                follow["miss"] += b["miss"]
                follow["unmatched"] += b["unmatched"]
        if follow is None:
            print("[rl] WARNING: follow labels joined ZERO windows — follow term OFF this run")
        else:
            print(
                f"[rl] follow batch: {follow['n']} certified windows, arm fed "
                f"(miss {follow['miss']}, unmatched {follow['unmatched']}, "
                f"retimed post-land {follow.get('retimed', 0)})"
            )
    follow_calib_steps = 0
    follow_calib_pg = 0.0
    follow_calib_traj = 0
    follow_share_raw = follow_share_pg = 0.0
    follow_share_traj = follow_share_steps = 0
    follow_applied = 0
    seedlab_calib_steps = 0
    seedlab_calib_pg = 0.0
    seedlab_calib_traj = 0
    seedlab_share_raw = seedlab_share_pg = 0.0
    seedlab_share_traj = seedlab_share_steps = 0
    # ADR-0088 fixed-batch mechanics: per-step chunk subsampling + applied-
    # step warmup ramp for both fixed-batch terms; first-10-applied raws
    # dumped to labs_early.json (the impulse window the telemetry rows
    # start too late to see)
    from anvil.training.labbatch import ChunkSampler, warmup_scale

    paylab_sampler = (
        ChunkSampler(paylab["segs"], args.seed * 2 + 1)
        if paylab is not None and args.lab_k > 0 else None
    )
    seedlab_sampler = (
        ChunkSampler(seedlab["segs"], args.seed * 2 + 2)
        if seedlab is not None and args.lab_k > 0 else None
    )
    follow_sampler = (
        ChunkSampler(follow["segs"], args.seed * 2 + 3)
        if follow is not None and args.lab_k > 0 else None
    )
    paylab_applied = seedlab_applied = 0
    labs_early: dict[str, list[float]] = {}
    labs_early_written = False

    def _labs_early_dump(force: bool = False):
        nonlocal labs_early_written
        if labs_early_written or not labs_early:
            return
        if not force and any(len(v) < 10 for v in labs_early.values()):
            return
        (out_dir / "labs_early.json").write_text(json.dumps(labs_early, indent=1) + "\n")
        labs_early_written = True
    paylab_calib_steps = 0
    paylab_calib_pg = 0.0
    paylab_calib_traj = 0
    paylab_share_raw = paylab_share_pg = 0.0
    paylab_share_traj = paylab_share_steps = 0
    calib_pg = 0.0
    calib_traj = 0
    calib_steps = 0
    share_pg = share_seq = 0.0
    share_traj = share_steps = 0
    # D6 plan-aux calibration/telemetry (the w_seq pattern, ADR-0057 rules:
    # instrumented + guarded + recalibrated per invocation unless --plan-w
    # carries the iteration-0 value forward via loop_state)
    w_plan = None
    if args.plan:
        w_plan = args.plan_w if args.plan_w else (None if args.plan_frac else 0.0)
    plan_calib_raw = 0.0
    plan_calib_pg = 0.0
    plan_calib_traj = 0
    plan_calib_steps = 0
    plan_share_raw = plan_share_pg = 0.0
    plan_share_traj = 0
    # M10 v2 sched-aux calibration/telemetry — the identical ADR-0057
    # discipline (w_sched calibrated over the first --sched-calib-steps,
    # sched_share measured continuously, driver guards on the mean)
    w_sched = None
    if args.sched:
        w_sched = args.sched_w if args.sched_w else (None if args.sched_frac else 0.0)
    sched_calib_raw = 0.0
    sched_calib_pg = 0.0
    sched_calib_traj = 0
    sched_calib_steps = 0
    sched_share_raw = sched_share_pg = 0.0
    sched_share_traj = 0
    kl_aborted = False
    # the search-row terms + the join census + the unbiased
    # windows for the tau pass (a seeded reservoir)
    distill = AuxShare("distill", args.distill_frac, args.distill_w, args.distill_calib_steps, out_dir) if args.search else None
    alloc = AuxShare("alloc", args.alloc_frac, args.alloc_w, args.alloc_calib_steps, out_dir) if args.search else None
    soft = (
        AuxShare("soft", args.soft_frac, args.soft_w, args.soft_calib_steps, out_dir)
        if args.search and (args.soft_frac or args.soft_w) else None
    )
    surf_distill = None
    surf_distill_share = None
    if args.surf_distill_frac > 0 or args.surf_distill_w > 0:
        from anvil.training.surface_distill import OnlineSurfaceDistill

        skinds = {k.strip() for k in args.surf_distill_kinds.split(",") if k.strip()}
        surf_distill = OnlineSurfaceDistill(
            stores, cfg["embed"], abil_stem, kinds=skinds, temp=args.surf_distill_temp,
            batch_groups=args.surf_distill_batch, seed=args.seed,
        )
        print(f"[rl] online surface distill: {surf_distill.describe()}")
        # two properties an arm's reader needs: the term is a full forward pass, so its gradient
        # reaches the trunk as well as the surface heads (gn_surf_distill is its trunk norm); and
        # groups are drawn evenly over every store, not by --weights
        print(f"[rl] online surface distill: gradient reaches the trunk; groups per store "
              f"{surf_distill.groups_per_store()} drawn evenly, --weights {args.weights} not applied")
        if len(surf_distill) > 0:
            surf_distill_share = AuxShare(
                "surf_distill", args.surf_distill_frac, args.surf_distill_w,
                args.surf_distill_calib_steps, out_dir,
            )
        else:
            surf_distill = None
    step_pg_acc = 0.0
    step_pg_n = 0
    surf_distill_sum: dict[str, float] = {}
    surf_distill_steps = 0
    search_counts: Counter = Counter()
    alloc_pool: list = []
    alloc_seen = 0
    alloc_rng = __import__("random").Random(args.seed)

    # step continues from the init checkpoint: monotonic across the whole
    # BC->RL chain, so mu meta "step" uniquely names the generating ckpt
    # (per-iteration counters would collide in the tripwire's mu_step gate)
    step = ckpt.get("step") or 0
    n_traj = 0
    last_flush_traj = 0
    skips: dict[str, int] = {}
    tripwire_viol = 0
    acc: dict[str, float] = {}
    t0 = time.monotonic()
    win_count = 0

    def save(tag="last", save_opt: bool = False):
        from anvil.encoder.transform import GLOBAL_FEATURES, PLAYER_TARGET_CONVENTION

        rl_cfg["player_target_convention"] = PLAYER_TARGET_CONVENTION  # the labels this loop trained on (ADR-0116)
        rl_cfg["global_features"] = list(GLOBAL_FEATURES)  # the globals layout this checkpoint trained on (ADR-0120)
        torch.save(
            {"step": step, "model": net.state_dict(), "config": rl_cfg}, out_dir / f"{tag}.pt"
        )
        if save_opt:
            torch.save(opt.state_dict(), out_dir / "opt_state.pt")

    # ADR-0118 / ADR-0119: the value anchor (one bank mini-batch per optimizer
    # step) and the trunk parameter list the gradient-norm row reads
    anchor = None
    if args.value_anchor:
        from anvil.training.value_pretrain import ValueAnchor

        anchor = ValueAnchor(args.value_anchor, args.anchor_families, net.assemble.n_global, dev,
                             args.seed, args.anchor_batch, args.anchor_leaf_cap)
        print(f"[rl] value anchor {args.value_anchor} @ {args.anchor_weight}: {anchor.describe()}")
    trunk_params = [p_ for p_ in net.trunk.parameters() if p_.requires_grad]
    gn_last: dict[str, float] = {}
    gn_done_step = -1
    anchor_sum: dict[str, float] = {}
    anchor_steps = 0

    # Per-phase wall clock: says which phase holds the clock when the GPU
    # sits idle through the train phase and throughput is flat in both --seg
    # and --workers (neither device capacity nor worker count binds). `load` is isolated by timing the
    # loader handoff itself, so `continue` paths can't misattribute it.
    tprof: dict[str, float] = {}

    def timed_loader(src):
        it = iter(src)
        while True:
            t0 = time.monotonic()
            try:
                item = next(it)
            except StopIteration:
                return
            tprof["load"] = tprof.get("load", 0.0) + (time.monotonic() - t0)
            yield item

    def tick(key: str, t: float) -> float:
        now = time.monotonic()
        tprof[key] = tprof.get(key, 0.0) + (now - t)
        return now

    probe = None
    adv_table = vshift = vdump = None  # set with the probe; None when it is off
    probe_cells: list[str] = []
    if args.grad_probe:
        from anvil.training.grad_probe import GradProbe

        frozen = frozenset(n_ for n_, p_ in net.named_parameters()
                           if any(p_ is q for grp in opt.param_groups if grp["lr"] == 0 for q in grp["params"]))
        probe = GradProbe(net, 1 if args.grad_probe_pool_stores else len(stores), args.grad_probe_buckets,
                          scale=float(args.traj_per_step), skip=frozen)
        if frozen:
            print(f"[rl] gradient probe: {len(frozen)} tensors at learning rate 0 left out: {sorted(frozen)}")
        adv_table = json.loads(Path(args.grad_probe_adv_file).read_text()) if args.grad_probe_adv_file else None
        if args.grad_probe_lambda is not None and args.grad_probe_term != "pg":
            raise SystemExit("--grad-probe-lambda replaces the policy-gradient advantage only: the value target "
                             "stays V-trace's, so run it with --grad-probe-term pg")
        if args.grad_probe_lambda is not None and args.gamma != 1.0:
            raise SystemExit("--grad-probe-lambda assumes --gamma 1.0")
        vshift = json.loads(Path(args.grad_probe_vshift_file).read_text()) if args.grad_probe_vshift_file else None
        vdump = open(args.grad_probe_dump_values, "a") if args.grad_probe_dump_values else None
        print(f"[rl] gradient probe: {probe.n_params} parameters, {len(stores)} stores x "
              f"{args.grad_probe_buckets} buckets, term {args.grad_probe_term}; no optimizer step")
    opt.zero_grad(set_to_none=True)
    for item in timed_loader(loader):
        if item.get("search_counts"):
            search_counts.update(item["search_counts"])
        for ex_a, lab_a, w_a in item.get("alloc_exs") or []:
            alloc_seen += 1
            if len(alloc_pool) < args.alloc_sample_cap:
                alloc_pool.append((ex_a, lab_a, w_a))
            else:
                j = alloc_rng.randrange(alloc_seen)
                if j < args.alloc_sample_cap:
                    alloc_pool[j] = (ex_a, lab_a, w_a)
        if "skip" in item:
            skips[item["skip"]] = skips.get(item["skip"], 0) + 1
            continue
        for k, v in (item.get("sched_counters") or {}).items():
            SCHED_COUNTERS[k] = SCHED_COUNTERS.get(k, 0) + v
        segs, mu_logp, reward = item["segs"], item["mu_logp"], item["reward"]
        t_len = item["t_len"]
        if t_len == 0:
            continue
        if args.max_traj and n_traj >= args.max_traj:
            print(f"[rl] --max-traj {args.max_traj} reached; stopping early")
            break
        n_traj += 1
        win_count += t_len
        tphase = time.monotonic()

        if args.plan:
            # pass 0: current-net emission vectors, detached, fed to BOTH
            # passes (materialized once — the two-pass constraint)
            plan_pass0(net, segs, dev)
            tphase = tick("plan_pass0", tphase)

        # ---- pass A (no grad): values + logp_pi for targets/ratios ----
        # §6f: with a critic, values come from the frozen full-vis net on the
        # fv windows (baseline AND bootstrap — asymmetric V-trace); the policy
        # forward still supplies logp_pi, and its masked head's first-window
        # read is logged as v0_masked (the live masked-vs-full-vis A/B).
        values, logp_pi = [], []
        v0_masked = None
        for seg, fwd in forward_segments(net, segs, grad=False):
            logp_pi.append(composite_logp(fwd, seg)["logp"].cpu())
            if critic is None:
                values.append(torch.sigmoid(fwd["value_logit"].float()).cpu())
            elif v0_masked is None:
                v0_masked = float(torch.sigmoid(fwd["value_logit"].float())[0])
        if critic is not None:
            for seg, fwd in forward_segments(critic, item["segs_fv"], grad=False):
                values.append(torch.sigmoid(fwd["value_logit"].float()).cpu())
        tphase = tick("fwd_nograd", tphase)
        values = torch.cat(values)
        logp_pi = torch.cat(logp_pi)
        if len(values) != len(logp_pi):
            raise RuntimeError(
                f"game {item['g']} seat {item['seat']}: fv window count "
                f"{len(values)} != masked {len(logp_pi)} — loader misalignment"
            )

        if probe is not None and (vshift is not None or vdump is not None):
            from anvil.encoder.transform import GLOBAL_SCALE

            gl_ = torch.cat([seg["globals"][:, :3].float().cpu() for seg in segs])
            ph_ = torch.round(gl_[:, 1] / float(GLOBAL_SCALE[1])).long().tolist()
            ap_ = (gl_[:, 2] > 0.5).long().tolist()
            probe_cells = [f"{a}:{b}" for a, b in zip(ph_, ap_)]
            if len(probe_cells) != len(values):
                raise RuntimeError("probe cells do not align with the values")
            if vdump is not None:
                vdump.write(json.dumps({"si": item.get("si", 0), "g": item["g"], "seat": item["seat"],
                                        "r": float(reward), "v": [round(float(x), 5) for x in values],
                                        "ph": ph_, "ap": ap_}) + "\n")

        # the acted windows' mu is the search's, not the
        # network's — the tripwire and the KL guard read the un-acted rest
        acted = (
            torch.cat([seg["acted"] for seg in segs]) if args.search
            else torch.zeros(len(logp_pi), dtype=torch.bool)
        )
        # any window whose mu is the search's (acted, an acted pass, an
        # act_void, a sampled natural) leaves the tripwire / KL basis
        search_mu = (
            torch.cat([seg["search_mu"] for seg in segs]) if args.search
            else torch.zeros(len(logp_pi), dtype=torch.bool)
        )

        # ---- mu recompute tripwire (sampled): serve/loader drift detector ----
        if n_traj % args.tripwire_every == 1 and item.get("mu_step") == ref_ckpt.get("step"):
            head = segs[:1]  # the first pre-collated segment
            if args.plan:
                # serve computed the carry under the BEHAVIOR net — the ref
                # recompute must too, or the tripwire measures pass-0's net
                # drift instead of serve/loader drift
                head = [{k: v for k, v in segs[0].items()
                         if k not in ("plan_vec", "has_plan")}]
                plan_pass0(ref, head, dev)
            n_head = head[0]["label"].shape[0]
            ((seg, fwd),) = forward_segments(ref, head, grad=False)
            lp_ref = composite_logp(fwd, seg, temperature=float(item.get("mu_tau", 1.0)))[
                "logp"
            ].cpu()
            bad = ((lp_ref - mu_logp[:n_head]).abs() > args.tripwire_tol) & ~search_mu[:n_head]
            if bad.any():
                tripwire_viol += int(bad.sum())
                print(
                    f"[rl] TRIPWIRE: game {item['g']} seat {item['seat']}: "
                    f"{int(bad.sum())}/{n_head} decisions off by "
                    f"{float((lp_ref - mu_logp[:n_head]).abs().max()):.4f} "
                    "— trajectory dropped"
                )
                continue

        tphase = tick("tripwire", tphase)
        step_r = (-args.penalty) * item["rej"] if args.penalty else None
        vs, pg_adv, rho = vtrace_targets(
            values,
            logp_pi,
            mu_logp,
            reward,
            gamma=args.gamma,
            rho_bar=args.rho_bar,
            c_bar=args.c_bar,
            step_r=step_r,
        )

        if probe is not None and adv_table is not None:
            row = adv_table.get(f"{Path(stores[item.get('si', 0)]).name}:{item['g']}:{item['seat']}")
            if row is None:
                skips["probe_no_adv_row"] = skips.get("probe_no_adv_row", 0) + 1
                n_traj -= 1
                continue
            if abs(float(row["r"]) - float(reward)) > 1e-6:
                raise RuntimeError(f"advantage table reward {row['r']} != the loader's {reward} "
                                   f"(store {item.get('si')}, game {item['g']}, seat {item['seat']})")
            pg_adv = torch.full_like(pg_adv, float(row["adv"]))
        elif probe is not None and args.grad_probe_lambda is not None:
            # GAE(lambda) on the head's own values, for on-policy rows: sum_k lambda^k delta_{t+k}.
            r_ = torch.zeros_like(values) if step_r is None else step_r.clone().float()
            r_[-1] += reward
            v_ = values
            if vshift is not None:
                # "_folds": n marks an out-of-fold table: a game of fold g % n reads the keys "<fold>/<cell>",
                # which the fitter filled from the other folds' games
                pre_ = f"{item['g'] % int(vshift['_folds'])}/" if "_folds" in vshift else ""
                v_ = values - torch.tensor([vshift.get(pre_ + c, 0.0) for c in probe_cells], dtype=values.dtype)
            delta_ = r_ + torch.cat([v_[1:], torch.zeros(1)]) - v_
            acc_ = torch.zeros(())
            gae = torch.zeros_like(values)
            for t_ in range(values.shape[0] - 1, -1, -1):
                acc_ = delta_[t_] + args.grad_probe_lambda * acc_
                gae[t_] = acc_
            pg_adv = gae.to(pg_adv.dtype)
        # ---- pass B (grad): policy gradient + value + entropy ----
        off = 0
        traj_pg = 0.0
        traj_plan = 0.0
        traj_sched = 0.0
        traj_distill = 0.0
        traj_alloc = 0.0
        traj_soft = 0.0
        traj_distill_n = sum(int(s["acted"].sum()) for s in segs) if args.search else 0
        traj_alloc_w = (
            sum(float(s["alloc_weight"][s["alloc_valid"]].sum()) for s in segs if s["alloc_valid"].any())
            if args.search else 0.0
        )
        traj_soft_n = 0
        if soft is not None:
            for s in segs:
                if "soft_q" in s:
                    cw = s["soft_q"].shape[1]
                    cm = s["cand_mask"][:, :cw]
                    if "cand_allow" in s:
                        cm = cm & s["cand_allow"][:, :cw]
                    traj_soft_n += int(((~torch.isnan(s["soft_q"])) & cm).sum(1).ge(2).sum())
        for seg, fwd in forward_segments(net, segs, grad=True):
            b = seg["label"].shape[0]
            adv = pg_adv[off : off + b].to(dev)
            tgt = vs[off : off + b].clamp(0.0, 1.0).to(dev)
            comp = composite_logp(fwd, seg)
            lp = comp["logp"]
            ent_parts = composite_entropy_parts(fwd, seg)
            ent = ent_parts["total"]
            if args.pay_pg_mask:
                # M10 PG staged mask (m10-build-spec §4, route 1): payment
                # windows contribute NO policy gradient — the advantage is
                # masked, never the labels (label-zeroing would poison the
                # mu-recompute tripwire, which shares composite_logp). The
                # supervised conditional labels are the pay head's only
                # training signal until the pre-registered unmask event.
                lp = lp * (seg["task"] != PAY_TASK).float()
            pg_loss = -(adv * lp).sum() / t_len
            v_loss = (
                F.binary_cross_entropy_with_logits(fwd["value_logit"].float(), tgt, reduction="sum")
                / t_len
            )
            ent_mean = ent.sum() / t_len  # also the monitor's ent metric
            ent_pen = entropy_hinge(ent, args.ent_floor, b, t_len)
            for ek in ("choice", "tgt", "x", "bool", "num", "atk", "cnt", "atgt", "blk"):
                acc[f"ent_{ek}"] = acc.get(f"ent_{ek}", 0.0) + float(ent_parts[ek].detach().sum()) / t_len
            # ---- D6 plan-aux term (joint per ADR-0074): emission rows only.
            # BCE is bounded; delta targets are clamped at birth. During
            # calibration (w_plan None) the term is measured, never applied.
            plan_term = None
            if args.plan:
                fidx = seg["plan_first"].nonzero(as_tuple=True)[0]
                if fidx.numel():
                    pvec = fwd["plan"][fidx]
                    act_l = F.binary_cross_entropy_with_logits(
                        net.plan_act_head(pvec).float(),
                        seg["plan_act_tgt"][fidx],
                        reduction="mean",
                    )
                    dval = seg["plan_delta_valid"][fidx].bool()
                    if dval.any():
                        dpred = net.plan_delta_head(pvec[dval]).float()
                        dl = F.smooth_l1_loss(
                            dpred, seg["plan_delta_tgt"][fidx][dval], reduction="mean"
                        )
                    else:
                        dl = act_l.new_zeros(())
                    plan_term = act_l + dl
                    traj_plan += float(plan_term.detach())
                    acc["plan_act"] = acc.get("plan_act", 0.0) + float(act_l.detach())
                    acc["plan_delta"] = acc.get("plan_delta", 0.0) + float(dl.detach())
            # ---- M10 v2 sched-aux term (m10-build-spec §4): E/R smooth-L1
            # at emission rows; targets clamped at birth (SCHED_AXIS_CLAMP);
            # ADR-0057 discipline verbatim (measured during calibration,
            # applied after). The dense decode CE on the policy's OWN
            # realized casts is RETIRED (ADR-0086: the head is the emitter,
            # so the term is self-referential with a degenerate fixed point
            # at empty — one RL iteration reaches it). Decode supervision
            # lives ONLY in the certified
            # seed-label term (seedlabels.py, promoted to the primary
            # decode signal). ----
            sched_term = None
            if args.sched:
                fidx = seg["sched_emit"].nonzero(as_tuple=True)[0]
                if fidx.numel() and "sched_logits" in fwd and "sched_tgt_full" in seg:
                    # ADR-0088 staleness instrument: decode CE on LIVE
                    # trajectory emission rows, measured grad-free, never
                    # applied (the retired ADR-0086 term's target pipeline,
                    # repurposed as telemetry). The live-gap ratio
                    # sched_live_ce / seedlab_raw is the pre-registered
                    # staled-mint tell (139x measured on a staled mint).
                    with torch.no_grad():
                        live_ce = F.cross_entropy(
                            fwd["sched_logits"][fidx].flatten(0, 1).float(),
                            seg["sched_tgt_full"][fidx].flatten(0, 1),
                            ignore_index=-1,
                        )
                    if not torch.isnan(live_ce):
                        acc["sched_live_ce"] = acc.get("sched_live_ce", 0.0) + float(live_ce)
                if fidx.numel() and "sched_e" in fwd:
                    ev = seg["sched_e_valid"][fidx]
                    if ev.any():
                        e_l = F.smooth_l1_loss(
                            fwd["sched_e"][fidx][ev].float(),
                            seg["sched_e_tgt"][fidx][ev],
                            reduction="mean",
                        )
                    else:
                        e_l = pg_loss.new_zeros(())
                    rv = seg["sched_r_valid"][fidx]
                    if rv.any():
                        r_l = F.smooth_l1_loss(
                            fwd["sched_r"][fidx][rv].float(),
                            seg["sched_r_tgt"][fidx][rv],
                            reduction="mean",
                        )
                    else:
                        r_l = pg_loss.new_zeros(())
                    sched_term = e_l + r_l
                    traj_sched += float(sched_term.detach())
                    acc["sched_e"] = acc.get("sched_e", 0.0) + float(e_l.detach())
                    acc["sched_r"] = acc.get("sched_r", 0.0) + float(r_l.detach())
            # ---- the search-row terms (ADR-0113): the pick-
            # distillation CE on the acted windows (their label IS the
            # search's realized pick after the merge — realized through the
            # model's own CastPlan, so the ADR-0111 over-generalization
            # class is excluded by construction) and the allocation head's
            # BCE on every searched window (label: margin >= the bar).
            # Both measured during calibration, applied after. ----
            distill_term = None
            alloc_term = None
            if args.search:
                dmask = seg["acted"]
                if dmask.any() and traj_distill_n > 0:
                    distill_term = -(comp["choice"][dmask]).sum() / traj_distill_n
                    traj_distill += float(distill_term.detach())
                amask = seg["alloc_valid"]
                if amask.any() and traj_alloc_w > 0:
                    aw = seg["alloc_weight"][amask].to(dev)
                    abce = F.binary_cross_entropy_with_logits(
                        fwd["alloc"][amask].float(), seg["alloc_label"][amask], reduction="none"
                    )
                    alloc_term = (abce * aw).sum() / traj_alloc_w
                    traj_alloc += float(alloc_term.detach())
                    acc["alloc_pos"] = acc.get("alloc_pos", 0.0) + float((seg["alloc_label"][amask] * aw).sum()) / traj_alloc_w
            # ---- the soft-target term (ADR-0135): at a searched, un-acted
            # window the search's values rank the options it left alone.
            # KL(t || the policy over the valued, unmasked candidates), t the
            # detached policy tilted by exp(q / T); capped per window,
            # averaged over the trajectory's soft windows. Measured during calibration, applied after.
            soft_term = None
            if soft is not None and "soft_q" in seg:
                soft_term_seg, n_soft = soft_target_kl(
                    fwd["policy_logits"], seg["soft_q"], args.soft_temp, args.soft_clip
                )
                if soft_term_seg is not None:
                    soft_term = soft_term_seg * (n_soft / max(traj_soft_n, n_soft))
                    traj_soft += float(soft_term.detach())
                    acc["soft_n"] = acc.get("soft_n", 0.0) + n_soft
            loss = (
                pg_loss + args.value_weight * v_loss + args.ent_weight * ent_pen
            ) / args.traj_per_step
            if soft_term is not None and soft.active:
                loss = loss + soft.w * soft_term / args.traj_per_step
            if plan_term is not None and w_plan:
                loss = loss + w_plan * plan_term / args.traj_per_step
            if sched_term is not None and w_sched:
                loss = loss + w_sched * sched_term / args.traj_per_step
            if distill_term is not None and distill is not None and distill.active:
                loss = loss + distill.w * distill_term / args.traj_per_step
            if alloc_term is not None and alloc is not None and alloc.active:
                loss = loss + alloc.w * alloc_term / args.traj_per_step
            if probe is not None and args.grad_probe_term == "pg":
                loss = pg_loss / args.traj_per_step
            if args.grad_norm_every and step % args.grad_norm_every == 0 and gn_done_step != step:
                # ADR-0118 addendum: the per-term trunk gradient norms on this
                # step's first segment (each WEIGHTED term as it enters the
                # loss, without the 1/traj_per_step factor) — a read, not a
                # guard; the ratios say which loss moves the trunk
                from anvil.training.value_pretrain import trunk_grad_norm

                gn_done_step = step
                terms = {
                    "pg": pg_loss, "v": args.value_weight * v_loss, "ent": args.ent_weight * ent_pen,
                    "plan": w_plan * plan_term if plan_term is not None and w_plan else None,
                    "sched": w_sched * sched_term if sched_term is not None and w_sched else None,
                    "distill": distill.w * distill_term
                    if distill_term is not None and distill is not None and distill.active else None,
                    "alloc": alloc.w * alloc_term
                    if alloc_term is not None and alloc is not None and alloc.active else None,
                    "soft": soft.w * soft_term if soft_term is not None and soft.active else None,
                }
                gn_last = {f"gn_{k_}": round(trunk_grad_norm(t_, trunk_params), 6)
                           for k_, t_ in terms.items() if t_ is not None and t_.requires_grad}
            loss.backward()
            acc["pg"] = acc.get("pg", 0.0) + float(pg_loss)
            traj_pg += float(pg_loss)
            acc["v"] = acc.get("v", 0.0) + float(v_loss)
            acc["ent"] = acc.get("ent", 0.0) + float(ent_mean)
            acc["ent_pen"] = acc.get("ent_pen", 0.0) + float(ent_pen)
            off += b
        tphase = tick("fwd_bwd", tphase)
        if probe is not None:
            probe.add(0 if args.grad_probe_pool_stores else item.get("si", 0), item["g"], reward)
            opt.zero_grad(set_to_none=True)
            acc["kl_mu_probe"] = acc.get("kl_mu_probe", 0.0) + float((mu_logp - logp_pi).mean())
            acc["rho_clip_probe"] = acc.get("rho_clip_probe", 0.0) + float((rho >= args.rho_bar).float().mean())
            if n_traj % 200 == 0:
                print(f"[rl] probe: {n_traj} trajectories, {time.monotonic() - t0:.0f}s")
            continue
        acc["rho_mean"] = acc.get("rho_mean", 0.0) + float(rho.mean())
        acc["rho_clip"] = acc.get("rho_clip", 0.0) + float((rho >= args.rho_bar).float().mean())
        if args.search:
            un = ~search_mu
            acc["kl_mu"] = acc.get("kl_mu", 0.0) + (
                float((mu_logp - logp_pi)[un].mean()) if un.any() else 0.0
            )
            acc["acted_frac"] = acc.get("acted_frac", 0.0) + float(acted.float().mean())
            if acted.any():
                acc["acted_rho"] = acc.get("acted_rho", 0.0) + float(rho[acted].mean())
                acc["acted_kl"] = acc.get("acted_kl", 0.0) + float((mu_logp - logp_pi)[acted].mean())
            if args.search:
                if traj_distill_n > 0:
                    acc["distill_raw"] = acc.get("distill_raw", 0.0) + traj_distill
                if traj_alloc_w > 0:
                    acc["alloc_raw"] = acc.get("alloc_raw", 0.0) + traj_alloc
                if soft is not None and traj_soft > 0:
                    acc["soft_raw"] = acc.get("soft_raw", 0.0) + traj_soft
            distill.observe(traj_distill, traj_pg)
            alloc.observe(traj_alloc, traj_pg)
            if soft is not None:
                soft.observe(traj_soft, traj_pg)
        else:
            acc["kl_mu"] = acc.get("kl_mu", 0.0) + float((mu_logp - logp_pi).mean())
        step_pg_acc += abs(traj_pg)
        step_pg_n += 1
        acc["reward"] = acc.get("reward", 0.0) + reward
        acc["v0"] = acc.get("v0", 0.0) + float(values[0])
        if v0_masked is not None:
            acc["v0_masked"] = acc.get("v0_masked", 0.0) + v0_masked
        acc["rej"] = acc.get("rej", 0.0) + float(item["rej"].sum())
        if seq is not None and w_seq is None:
            calib_pg += abs(traj_pg)
            calib_traj += 1
        if seq is not None and w_seq is not None:
            # seq-share window accumulators: the calibration
            # identity w_seq*|L_seq| ≈ seq_frac*mean|PG per traj| is the
            # design's load-bearing invariant — measure it continuously,
            # the driver guards on the iteration mean
            share_pg += abs(traj_pg)
            share_traj += 1
        if args.plan:
            # same invariant discipline for the plan-aux weight (ADR-0057)
            if w_plan is None:
                plan_calib_raw += abs(traj_plan)
                plan_calib_pg += abs(traj_pg)
                plan_calib_traj += 1
            else:
                plan_share_raw += abs(traj_plan)
                plan_share_pg += abs(traj_pg)
                plan_share_traj += 1
        if args.sched:
            if w_sched is None:
                sched_calib_raw += abs(traj_sched)
                sched_calib_pg += abs(traj_pg)
                sched_calib_traj += 1
            else:
                sched_share_raw += abs(traj_sched)
                sched_share_pg += abs(traj_pg)
                sched_share_traj += 1
        if paylab is not None:
            if w_paylab is None:
                paylab_calib_pg += abs(traj_pg)
                paylab_calib_traj += 1
            else:
                paylab_share_pg += abs(traj_pg)
                paylab_share_traj += 1
        if seedlab is not None:
            if w_seedlab is None:
                seedlab_calib_pg += abs(traj_pg)
                seedlab_calib_traj += 1
            else:
                seedlab_share_pg += abs(traj_pg)
                seedlab_share_traj += 1
        if follow is not None:
            if w_follow is None:
                follow_calib_pg += abs(traj_pg)
                follow_calib_traj += 1
            else:
                follow_share_pg += abs(traj_pg)
                follow_share_traj += 1

        if n_traj % args.traj_per_step == 0:
            # ---- C-seq step (ADR-0054): calibrate w_seq over the first
            # --seq-calib-steps optimizer steps (loss-magnitude proxy for
            # gradient mass: w_seq * |L_seq| ≈ seq_frac * mean |PG per
            # trajectory|), then apply the seq batch every step ----
            if seq is not None:
                if w_seq is None:
                    calib_steps += 1
                    if calib_steps >= args.seq_calib_steps:
                        raw, aux_raw = seq_pass(
                            net,
                            seq["segs"],
                            forward_segments,
                            0.0,
                            0.0,
                            grad=False,
                            margin=args.seq_margin,
                        )
                        mean_pg = calib_pg / max(calib_traj, 1)
                        w_seq = args.seq_frac * mean_pg / max(abs(raw), 1e-4)
                        cal = {
                            "w_seq": w_seq,
                            "seq_frac": args.seq_frac,
                            "mean_abs_pg_per_traj": mean_pg,
                            "l_seq_raw_at_calib": raw,
                            "seq_aux_raw_at_calib": aux_raw,
                            "calib_steps": calib_steps,
                            "calib_traj": calib_traj,
                            "n_windows": seq["n"],
                        }
                        (out_dir / "seq_calibration.json").write_text(
                            json.dumps(cal, indent=1) + "\n"
                        )
                        print(f"[rl] w_seq calibrated: {cal}")
                else:
                    raw, aux_raw = seq_pass(
                        net,
                        seq["segs"],
                        forward_segments,
                        w_seq,
                        args.seq_aux_weight,
                        grad=True,
                        margin=args.seq_margin,
                    )
                    acc["seq_raw"] = acc.get("seq_raw", 0.0) + raw
                    acc["seq_aux"] = acc.get("seq_aux", 0.0) + aux_raw
                    share_seq += raw
                    share_steps += 1
            if args.search:
                distill.on_step()
                alloc.on_step()
                if soft is not None:
                    soft.on_step()
            if args.plan and w_plan is None and plan_calib_traj:
                plan_calib_steps += 1
                if plan_calib_steps >= args.plan_calib_steps:
                    mean_pg = plan_calib_pg / max(plan_calib_traj, 1)
                    raw = plan_calib_raw / max(plan_calib_traj, 1)
                    w_plan = args.plan_frac * mean_pg / max(raw, 1e-4)
                    cal = {
                        "w_plan": w_plan,
                        "plan_frac": args.plan_frac,
                        "mean_abs_pg_per_traj": mean_pg,
                        "plan_raw_at_calib": raw,
                        "calib_steps": plan_calib_steps,
                        "calib_traj": plan_calib_traj,
                    }
                    (out_dir / "plan_calibration.json").write_text(
                        json.dumps(cal, indent=1) + "\n"
                    )
                    print(f"[rl] w_plan calibrated: {cal}")
            if args.sched and w_sched is None and sched_calib_traj:
                sched_calib_steps += 1
                if sched_calib_steps >= args.sched_calib_steps:
                    mean_pg = sched_calib_pg / max(sched_calib_traj, 1)
                    raw = sched_calib_raw / max(sched_calib_traj, 1)
                    w_sched = args.sched_frac * mean_pg / max(raw, 1e-4)
                    cal = {
                        "w_sched": w_sched,
                        "sched_frac": args.sched_frac,
                        "mean_abs_pg_per_traj": mean_pg,
                        "sched_raw_at_calib": raw,
                        "calib_steps": sched_calib_steps,
                        "calib_traj": sched_calib_traj,
                        "counters": dict(SCHED_COUNTERS),
                    }
                    (out_dir / "sched_calibration.json").write_text(
                        json.dumps(cal, indent=1) + "\n"
                    )
                    print(f"[rl] w_sched calibrated: {cal}")
            # ---- M10 R5 pay-label term: calibrate w_paylab (the w_seq
            # pattern — measure raw class-CE once at calib end), then apply
            # the fixed batch every optimizer step ----
            if paylab is not None:
                from anvil.training.paylabels import pay_pass

                if w_paylab is None:
                    paylab_calib_steps += 1
                    if paylab_calib_steps >= args.paylab_calib_steps and paylab_calib_traj:
                        raw, rp, ra = pay_pass(
                            net, paylab["segs"], forward_segments, 0.0, grad=False
                        )
                        mean_pg = paylab_calib_pg / max(paylab_calib_traj, 1)
                        w_paylab = args.paylab_frac * mean_pg / max(abs(raw), 1e-4)
                        cal = {
                            "w_paylab": w_paylab,
                            "paylab_frac": args.paylab_frac,
                            "mean_abs_pg_per_traj": mean_pg,
                            "paylab_raw_at_calib": raw,
                            "paylab_pos_at_calib": rp,
                            "paylab_auto_at_calib": ra,
                            "calib_steps": paylab_calib_steps,
                            "calib_traj": paylab_calib_traj,
                            "n_windows": paylab["n"],
                            "evalset": paylab["evalset"],
                        }
                        (out_dir / "paylab_calibration.json").write_text(
                            json.dumps(cal, indent=1) + "\n"
                        )
                        print(f"[rl] w_paylab calibrated: {cal}")
                else:
                    # ADR-0088: one k-chunk per step (when --lab-k) at a
                    # warmup-ramped weight; calibration above stays full-batch
                    w_eff = w_paylab * warmup_scale(paylab_applied, args.lab_warmup)
                    segs_now = paylab_sampler.next() if paylab_sampler else paylab["segs"]
                    raw, rp, ra = pay_pass(net, segs_now, forward_segments, w_eff, grad=True)
                    paylab_applied += 1
                    if len(labs_early.setdefault("paylab", [])) < 10:
                        labs_early["paylab"].append(round(raw, 5))
                        _labs_early_dump()
                    acc["paylab_raw"] = acc.get("paylab_raw", 0.0) + raw
                    acc["paylab_pos"] = acc.get("paylab_pos", 0.0) + rp
                    acc["paylab_auto"] = acc.get("paylab_auto", 0.0) + ra
                    paylab_share_raw += raw
                    paylab_share_steps += 1
            if seedlab is not None:
                from anvil.training.seedlabels import seed_pass

                if w_seedlab is None:
                    seedlab_calib_steps += 1
                    if seedlab_calib_steps >= args.seedlab_calib_steps and seedlab_calib_traj:
                        raw = seed_pass(net, seedlab["segs"], forward_segments, 0.0, grad=False)
                        mean_pg = seedlab_calib_pg / max(seedlab_calib_traj, 1)
                        w_seedlab = args.seedlab_frac * mean_pg / max(abs(raw), 1e-4)
                        cal = {
                            "w_seedlab": w_seedlab,
                            "seedlab_frac": args.seedlab_frac,
                            "mean_abs_pg_per_traj": mean_pg,
                            "seedlab_raw_at_calib": raw,
                            "calib_steps": seedlab_calib_steps,
                            "calib_traj": seedlab_calib_traj,
                            "n_windows": seedlab["n"],
                        }
                        (out_dir / "seedlab_calibration.json").write_text(
                            json.dumps(cal, indent=1) + "\n"
                        )
                        print(f"[rl] w_seedlab calibrated: {cal}")
                else:
                    w_eff = w_seedlab * warmup_scale(seedlab_applied, args.lab_warmup)
                    segs_now = seedlab_sampler.next() if seedlab_sampler else seedlab["segs"]
                    raw = seed_pass(net, segs_now, forward_segments, w_eff, grad=True)
                    seedlab_applied += 1
                    if len(labs_early.setdefault("seedlab", [])) < 10:
                        labs_early["seedlab"].append(round(raw, 5))
                        _labs_early_dump()
                    acc["seedlab_raw"] = acc.get("seedlab_raw", 0.0) + raw
                    seedlab_share_raw += raw
                    seedlab_share_steps += 1
            if follow is not None:
                # ADR-0092 feed-and-follow: the ADR-0057/0088 discipline verbatim
                # (calibrate once against the honest raw, subsampled + ramped
                # application, share telemetry)
                from anvil.training.seedlabels import follow_pass

                if w_follow is None:
                    follow_calib_steps += 1
                    if follow_calib_steps >= args.follow_calib_steps and follow_calib_traj:
                        raw = follow_pass(net, follow["segs"], forward_segments, 0.0, grad=False)
                        mean_pg = follow_calib_pg / max(follow_calib_traj, 1)
                        w_follow = args.follow_frac * mean_pg / max(abs(raw), 1e-4)
                        cal = {
                            "w_follow": w_follow,
                            "follow_frac": args.follow_frac,
                            "mean_abs_pg_per_traj": mean_pg,
                            "follow_raw_at_calib": raw,
                            "calib_steps": follow_calib_steps,
                            "calib_traj": follow_calib_traj,
                            "n_windows": follow["n"],
                        }
                        (out_dir / "follow_calibration.json").write_text(
                            json.dumps(cal, indent=1) + "\n"
                        )
                        print(f"[rl] w_follow calibrated: {cal}")
                else:
                    w_eff = w_follow * warmup_scale(follow_applied, args.lab_warmup)
                    segs_now = follow_sampler.next() if follow_sampler else follow["segs"]
                    raw = follow_pass(net, segs_now, forward_segments, w_eff, grad=True)
                    follow_applied += 1
                    if len(labs_early.setdefault("follow", [])) < 10:
                        labs_early["follow"].append(round(raw, 5))
                        _labs_early_dump()
                    acc["follow_raw"] = acc.get("follow_raw", 0.0) + raw
                    follow_share_raw += raw
                    follow_share_steps += 1
            if surf_distill is not None and surf_distill_share is not None and step % max(1, args.surf_distill_every) == 0:
                sb = surf_distill.next_batch(dev)
                if sb is not None:
                    sd_grad = surf_distill_share.active
                    sd_loss, sd_stats = surf_distill.loss(net, sb, _amp(dev), grad=sd_grad)
                    sd_raw = float(sd_loss.detach())
                    surf_distill_share.observe(sd_raw, step_pg_acc / max(step_pg_n, 1))
                    surf_distill_share.on_step()
                    if sd_grad:
                        sd_term = surf_distill_share.w * sd_loss
                        if args.grad_norm_every and step % args.grad_norm_every == 0:
                            from anvil.training.value_pretrain import trunk_grad_norm

                            gn_last["gn_surf_distill"] = round(trunk_grad_norm(sd_term, trunk_params), 6)
                        sd_term.backward()
                    surf_distill_sum["surf_distill_raw"] = surf_distill_sum.get("surf_distill_raw", 0.0) + sd_raw
                    surf_distill_sum["surf_distill_top1"] = surf_distill_sum.get("surf_distill_top1", 0.0) + float(sd_stats["distill_top1"])
                    surf_distill_sum["surf_distill_groups"] = surf_distill_sum.get("surf_distill_groups", 0.0) + float(sd_stats["groups"])
                    surf_distill_steps += 1
            step_pg_acc = 0.0
            step_pg_n = 0
            if anchor is not None and step % max(1, args.anchor_every) == 0:
                # ADR-0118 item 3: one bank mini-batch per optimizer step, its
                # gradient added to the step's own before the clip; ADR-0124:
                # every --anchor-every steps (the draw budget)
                a_loss, a_parts = anchor.loss(net, _amp(dev))
                if a_loss is not None:
                    a_term = args.anchor_weight * a_loss
                    if args.grad_norm_every and step % args.grad_norm_every == 0:
                        from anvil.training.value_pretrain import trunk_grad_norm

                        gn_last["gn_anchor"] = round(trunk_grad_norm(a_term, trunk_params), 6)
                    a_term.backward()
                    for k_, v_ in a_parts.items():
                        anchor_sum[k_] = anchor_sum.get(k_, 0.0) + v_
                    anchor_steps += 1
            if args.grad_norm_every and step % args.grad_norm_every == 0:
                gn_last.update(path_grad_norms(net))
            torch.nn.utils.clip_grad_norm_(net.parameters(), args.clip)
            opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            if step % args.log_every == 0:
                # actual trajectories since the last flush — the modulo is on
                # the ABSOLUTE step (monotonic across the BC->RL chain), so
                # the first window after a non-aligned init step is short;
                # dividing by the nominal window would dilute first-row metrics
                n = max(n_traj - last_flush_traj, 1)
                last_flush_traj = n_traj
                wall = time.monotonic() - t0
                # seq_share = w_seq*|mean L_seq per step| / mean|PG per traj|
                # — the calibration identity, measured live; at calibration
                # it equals seq_frac by construction
                seq_share = None
                if share_steps and share_traj and share_pg > 0 and w_seq:
                    seq_share = round(
                        w_seq * abs(share_seq / share_steps) / (share_pg / share_traj), 5
                    )
                share_pg = share_seq = 0.0
                share_traj = share_steps = 0
                plan_share = None
                if args.plan and w_plan and plan_share_traj and plan_share_pg > 0:
                    plan_share = round(
                        w_plan * (plan_share_raw / plan_share_traj)
                        / (plan_share_pg / plan_share_traj), 5,
                    )
                plan_share_raw = plan_share_pg = 0.0
                plan_share_traj = 0
                sched_share = None
                if args.sched and w_sched and sched_share_traj and sched_share_pg > 0:
                    sched_share = round(
                        w_sched * (sched_share_raw / sched_share_traj)
                        / (sched_share_pg / sched_share_traj), 5,
                    )
                sched_share_raw = sched_share_pg = 0.0
                sched_share_traj = 0
                paylab_share = None
                if (paylab is not None and w_paylab and paylab_share_steps
                        and paylab_share_traj and paylab_share_pg > 0):
                    paylab_share = round(
                        w_paylab * abs(paylab_share_raw / paylab_share_steps)
                        / (paylab_share_pg / paylab_share_traj), 5,
                    )
                # ADR-0088: the acc[] row values of the
                # once-per-step fixed-batch raws are per-TRAJECTORY means
                # (÷ traj_per_step); the calibration raw is per-STEP. Surface
                # the per-step mean under its own key so the memorize guard
                # compares like with like (the ÷4 dilution makes the guard
                # unpassable; row values banked before this key carry the same
                # dilution — ADR-0087's 0.421/0.046 are ~1.68/0.18 per step).
                paylab_raw_step = (
                    round(paylab_share_raw / paylab_share_steps, 5)
                    if paylab_share_steps else None
                )
                paylab_share_raw = paylab_share_pg = 0.0
                paylab_share_traj = paylab_share_steps = 0
                seedlab_share = None
                if (seedlab is not None and w_seedlab and seedlab_share_steps
                        and seedlab_share_traj and seedlab_share_pg > 0):
                    seedlab_share = round(
                        w_seedlab * abs(seedlab_share_raw / seedlab_share_steps)
                        / (seedlab_share_pg / seedlab_share_traj), 5,
                    )
                seedlab_raw_step = (
                    round(seedlab_share_raw / seedlab_share_steps, 5)
                    if seedlab_share_steps else None
                )
                seedlab_share_raw = seedlab_share_pg = 0.0
                seedlab_share_traj = seedlab_share_steps = 0
                follow_share = None
                if (follow is not None and w_follow and follow_share_steps
                        and follow_share_traj and follow_share_pg > 0):
                    follow_share = round(
                        w_follow * abs(follow_share_raw / follow_share_steps)
                        / (follow_share_pg / follow_share_traj), 5,
                    )
                follow_raw_step = (
                    round(follow_share_raw / follow_share_steps, 5)
                    if follow_share_steps else None
                )
                follow_share_raw = follow_share_pg = 0.0
                follow_share_traj = follow_share_steps = 0
                row = {
                    "step": step,
                    "traj": n_traj,
                    **{k: round(v / n, 5) for k, v in acc.items()},
                    # seq_raw/seq_aux above are per-TRAJECTORY means of a
                    # once-per-optimizer-step term (trend metric, not a
                    # loss share); w_seq is the frozen calibration
                    **({"w_seq": round(w_seq, 6)} if w_seq is not None else {}),
                    **({"seq_share": seq_share} if seq_share is not None else {}),
                    **({"w_plan": round(w_plan, 6)} if args.plan and w_plan is not None else {}),
                    **({"plan_share": plan_share} if plan_share is not None else {}),
                    **({"w_sched": round(w_sched, 6)} if args.sched and w_sched is not None else {}),
                    **({"sched_share": sched_share} if sched_share is not None else {}),
                    **({"w_paylab": round(w_paylab, 6)}
                       if paylab is not None and w_paylab is not None else {}),
                    **({"paylab_share": paylab_share} if paylab_share is not None else {}),
                    **({"w_seedlab": round(w_seedlab, 6)}
                       if seedlab is not None and w_seedlab is not None else {}),
                    **({"seedlab_share": seedlab_share} if seedlab_share is not None else {}),
                    **({"seedlab_raw_step": seedlab_raw_step}
                       if seedlab_raw_step is not None else {}),
                    **({"paylab_raw_step": paylab_raw_step}
                       if paylab_raw_step is not None else {}),
                    **({"w_follow": round(w_follow, 6)}
                       if follow is not None and w_follow is not None else {}),
                    **({"follow_share": follow_share} if follow_share is not None else {}),
                    **({"follow_raw_step": follow_raw_step}
                       if follow_raw_step is not None else {}),
                    **(
                        {
                            "sched_rms": round(
                                float(
                                    net.assemble.sched_proj.weight.detach()
                                    .square().mean().sqrt()
                                ), 6,
                            ),
                            "sched_counters": dict(SCHED_COUNTERS),
                        }
                        if args.sched
                        else {}
                    ),
                    **(
                        {
                            # the ADR-0069 pin-3 separator: "moved" vs "never
                            # moved" for the consumption wire
                            "plan_rms": round(
                                float(
                                    net.assemble.plan_proj.weight.detach()
                                    .square().mean().sqrt()
                                ), 6,
                            )
                        }
                        if args.plan
                        else {}
                    ),
                    **(distill.window() if distill is not None else {}),
                    **(alloc.window() if alloc is not None else {}),
                    **(soft.window() if soft is not None else {}),
                    **(surf_distill_share.window() if surf_distill_share is not None else {}),
                    **({k_: round(v_ / surf_distill_steps, 5) for k_, v_ in surf_distill_sum.items()}
                       if surf_distill_steps else {}),
                    # the anchor's per-STEP means over the window + the last
                    # gradient-norm read (ADR-0118 / ADR-0119)
                    **({f"{k_}_step": round(v_ / anchor_steps, 5) for k_, v_ in anchor_sum.items()}
                       if anchor_steps else {}),
                    **gn_last,
                    **({"search_join": dict(search_counts)} if args.search else {}),
                    "skips": dict(skips),
                    "tripwire_viol": tripwire_viol,
                    "win_per_s": round(win_count / wall, 1),
                    # cumulative share of wall clock per phase; `load` is
                    # loader-handoff wait, so a high share means the
                    # learner is data-starved, not compute-bound
                    "phase": {k: round(v / wall, 3) for k, v in sorted(tprof.items())},
                }
                metrics.write(json.dumps(row) + "\n")
                print(f"[rl] {row}")
                anchor_sum = {}
                anchor_steps = 0
                surf_distill_sum = {}
                surf_distill_steps = 0
                if args.search and search_counts.get("rows", 0) >= 500:
                    rate = search_counts.get("row_matched", 0) / max(1, search_counts["rows"])
                    if rate < args.search_join_min:
                        raise RuntimeError(
                            f"search join match rate {rate:.4f} < {args.search_join_min} "
                            f"({dict(search_counts)}) — the join-reports-its-match-rate rule"
                        )
                if args.kl_abort > 0 and row.get("kl_mu", 0.0) > args.kl_abort:
                    kl_aborted = True
                    print(
                        f"[rl] KL ABORT: window kl_mu {row['kl_mu']} > "
                        f"{args.kl_abort} — ending the phase early (the "
                        f"driver guard rejects the ckpt on the iteration mean)"
                    )
                acc = {}
            if step % 200 == 0:
                save(save_opt=True)
        if kl_aborted:
            break

    if probe is not None:
        res = probe.result()
        res["meta"] = {
            "ckpt": args.ckpt, "stores": stores, "weights": weights, "term": args.grad_probe_term,
            "search": bool(args.search), "n_traj": n_traj, "skips": skips, "tripwire_viol": tripwire_viol,
            "lambda": args.grad_probe_lambda, "vshift_file": args.grad_probe_vshift_file,
            "kl_mu": acc.get("kl_mu_probe", 0.0) / max(n_traj, 1),
            "rho_clip": acc.get("rho_clip_probe", 0.0) / max(n_traj, 1),
        }
        if vdump is not None:
            vdump.close()
        torch.save(res, args.grad_probe)
        torch.save(probe.mean_gradient(), args.grad_probe + ".mean")
        if args.grad_probe_save_sums:
            torch.save({"sums": probe.group_sums(args.grad_probe_save_sums), "n_traj": res["n_traj"],
                        "group": args.grad_probe_save_sums}, args.grad_probe + ".sums")
        print(f"[rl] gradient probe written: {args.grad_probe} ({n_traj} trajectories, skips={skips}, "
              f"tripwire_viol={tripwire_viol}, wall {time.monotonic() - t0:.0f}s)")
        return
    if args.search:
        # ---- the allocation head's tau, re-derived on the unbiased sample
        # under the TRAINED head (a fixed tau on a moving head has no
        # meaning); written into the ckpt's alloc_fit record = the server's
        # serve condition. Too few positives keeps the previous record. ----
        rows_n = search_counts.get("rows", 0)
        rate = search_counts.get("row_matched", 0) / max(1, rows_n)
        if rows_n == 0:
            print("[rl] WARNING: --search set but no search rows joined (stores without search.jsonl?)")
        elif rate < args.search_join_min:
            raise RuntimeError(f"search join match rate {rate:.4f} < {args.search_join_min} ({dict(search_counts)})")
        prev = rl_cfg.get("alloc_fit") or {}
        ps, ys, ws = [], [], []
        if alloc_pool:
            net.eval()
            for i in range(0, len(alloc_pool), 64):
                chunk = alloc_pool[i : i + 64]
                bt = collate([e for e, _, _ in chunk])
                ((_, fwd),) = forward_segments(net, [bt], grad=False)
                ps += torch.sigmoid(fwd["alloc"].float()).cpu().tolist()
                ys += [y for _, y, _ in chunk]
                ws += [w_ for _, _, w_ in chunk]
            net.train()
        tau_rec = derive_tau(ps, ys, args.alloc_recall, ws) if ps else {"n": 0, "n_pos": 0, "tau": None}
        rec = {
            "source": "loop",
            "step": step,
            "bar": args.search_bar,
            "floor": args.alloc_floor,
            "recall_pin": args.alloc_recall,
            "searched_seen": alloc_seen,
            "floor_weight": round(1.0 / args.alloc_floor, 3) if args.alloc_floor > 0 else None,
            **{k: v for k, v in tau_rec.items() if k != "recall_pin"},
            "prev_tau": prev.get("tau"),
            "fitted_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        if ps and prev.get("tau") is not None:
            sel = [pi >= prev["tau"] for pi in ps]
            wpos = sum(w_ for y, w_ in zip(ys, ws) if y)
            rec["recall_at_prev_tau"] = (
                round(sum(w_ for s_, y, w_ in zip(sel, ys, ws) if s_ and y) / wpos, 4) if wpos else None
            )
        if tau_rec.get("n_pos", 0) < args.alloc_min_pos or tau_rec.get("tau") is None:
            rec["kept"] = True
            rec["tau"] = prev.get("tau")
            if prev.get("tau") is None:
                print(f"[rl] alloc tau: {tau_rec.get('n_pos', 0)} positives < {args.alloc_min_pos} and no previous "
                      "record — the head stays unserved")
                rl_cfg.pop("alloc_fit", None)
            else:
                print(f"[rl] alloc tau: {tau_rec.get('n_pos', 0)} positives < {args.alloc_min_pos} — "
                      f"previous tau {prev['tau']} kept")
                rl_cfg["alloc_fit"] = {**prev, "kept_at_step": step, "kept_reason": "min_pos",
                                       "recall_at_prev_tau": rec.get("recall_at_prev_tau")}
        else:
            rec["kept"] = False
            rl_cfg["alloc_fit"] = rec
            print(f"[rl] alloc tau re-derived: {rec['tau']} at recall {args.alloc_recall} on {rec['n']} searched (weighted) "
                  f"windows ({rec['n_pos']} positives; AUC {rec.get('auc')}; prev {prev.get('tau')} "
                  f"-> recall {rec.get('recall_at_prev_tau')})")
        (out_dir / "search_join.json").write_text(json.dumps(
            {"counts": dict(search_counts), "match_rate": round(rate, 5), "alloc": rec}, indent=1) + "\n")

    save(save_opt=True)
    _labs_early_dump(force=True)  # short runs: dump whatever was captured
    (out_dir / "DONE").touch()  # completion marker: the loop driver skips
    # the train phase on resume iff this exists (last.pt alone is ambiguous
    # — periodic saves leave one behind mid-run)
    wall = time.monotonic() - t0
    print(
        f"[rl] done: {step} steps, {n_traj} trajectories, skips={skips}, "
        f"tripwire_viol={tripwire_viol}"
    )
    print(
        f"[rl] wall {wall:.0f}s; phase shares "
        + ", ".join(f"{k} {v / wall:.1%}" for k, v in sorted(tprof.items()))
    )


if __name__ == "__main__":
    main()
