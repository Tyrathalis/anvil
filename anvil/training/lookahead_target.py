"""The lookahead pilot's target (docs/design/v2-lookahead-pilot.md, "The target"; build item 3).

A searched window has the frozen no-carry teacher's distribution p over its candidates (the axis
`PriorityWindows` builds: pass at 0, then one candidate for each (entity row, ability string) pair
of the decision's options) and a search row with two rolls of leaf value for some of its options.

S is the set of candidates the row gives a value to (`window_values`). Q is the mean of a
member's two raw first-stage values (`opts[].v`; a row's `lifted` values are never read). The
target y equals p outside S. Inside S it is p's mass on S, redistributed in proportion to
p * exp(Q / T) (`tilt`, `tilt_batch`). With fewer than two members of S that the teacher gives
probability to, y is p.

Which candidates are in S depends on how the search named its options (`lookahead_join.has_identity`
chooses; no flag does):

- By display label (searches before the fork's option-identity change, the 12-05 rows among them).
  A copy forced the first option of the live list that prints as the label, so two options that
  print alike got the same play. A label whose options all stand for one candidate gives that
  candidate one membership, with the values of the first searched option of the label. A label
  shared by different candidates gives none of them a value: each such candidate is left out of S.
  "Shared" is read over the decision's whole option list, the mana abilities the search skips
  included, since the forced match scans that list. `rule="all"` is the plan's older rule, kept
  for the acceptance check: every label that occurs more than once among the row's options is
  dropped, same candidate or not.
- By identity (the fields of `lookahead_join.Fields` on the row's options). A copy forced the
  indexed option itself, and serving a candidate executes its first option of the decision's list
  (`featurize.py`, `cand_first_opt`). So a candidate's value is that first option's: the candidate
  is in S when the first option was searched and has two finite values, and Q is that option's
  alone. The values of the candidate's other options are not read, and no label is excluded.

A candidate outside S keeps the teacher's probability, for one of the reasons in `WHY`: its
option came back void on every roll (`void`: it could not be played on a roll, for a reason
other than its identity), or void on every roll only because the copy did not offer the indexed
option (`identity_void`), has one valued roll, has no value for another cause, was not searched
(a mana ability, or an option past the search's cap), or printed a label the label form leaves
out. A searched option with no candidate is counted (`options_no_candidate`).

The arithmetic is float64 and in log space, and p is `torch.exp` of the teacher's
log-probabilities. Equal values in S give y = p exactly, T going to infinity gives p, and y
outside S is p bit for bit. A value that is not finite never enters: a member of S without a
finite value, or without teacher probability, takes no part. A temperature that is not positive
raises.
"""
from __future__ import annotations

import dataclasses
from collections import Counter
from typing import Any

import numpy as np
import torch
from numpy.typing import ArrayLike

from anvil.training.lookahead_join import LABEL_CUT, Fields, finite2, has_identity, option_label

RULES = ("cross", "all")
# why a candidate is in S or outside it (`WindowValues.why`)
WHY = ("in_s", "void", "one_roll", "unvalued", "unsearched", "repeated_label", "identity_void")
IN_S, VOID, ONE_ROLL, UNVALUED, UNSEARCHED, REPEATED, IDENTITY_VOID = range(len(WHY))
VOID_KINDS = ("void", "skip")  # a copy on which the forced option was absent, and the roll skipped after one


@dataclasses.dataclass
class WindowValues:
    """What a search row says about a window's candidates."""

    v: np.ndarray  # float64 [C, 2]: the two rolls' values; NaN outside S
    s: np.ndarray  # bool [C]: the members of S
    why: np.ndarray  # int8 [C]: an index into `WHY` for each candidate
    nat: int  # the candidate of the natural pick; -1 when not identified
    act: int  # the candidate applied (the forced option's, pass, or the natural's); -1 when not identified
    tried: int  # the candidate of the option the search sampled; -1 when none or not identified
    info: Counter  # counts for the reconciliation table, this window's

    @property
    def q(self) -> np.ndarray:
        """float64 [C]: the mean of the two rolls; NaN outside S."""
        return self.v.mean(axis=1)

    @property
    def n(self) -> int:
        return int(self.s.sum())

    @property
    def void(self) -> np.ndarray:
        """bool [C]: the candidates whose option was searched and could not be played: every roll
        void, at least one for a reason other than the option's identity (`_status`)."""
        return self.why == VOID

    @property
    def idvoid(self) -> np.ndarray:
        """bool [C]: the candidates whose option's rolls all voided by its identity alone."""
        return self.why == IDENTITY_VOID


def _cand(opt: int | None, opt_to_cand: dict[int, int], among: list[int] | None = None) -> int:
    """An option index of the natural ask (-1 = pass, None = not identified) as a candidate index.
    A pick that is one of several options (`among`) has a candidate when they all share it."""
    if opt is None:
        cands = {opt_to_cand.get(o) for o in among or []}
        if len(cands) != 1:
            return -1
        c = next(iter(cands))
        return -1 if c is None else int(c)
    if opt < 0:
        return 0
    c = opt_to_cand.get(opt)
    return -1 if c is None else int(c)


def _status(o: dict, rolls: int | None = None) -> int:
    """A searched option's own standing: IN_S for two finite rolls, else ONE_ROLL, VOID,
    IDENTITY_VOID or UNVALUED. An option with no valued roll whose rolls all voided is VOID (the
    option could not be played) when a roll voided for a reason other than the option's identity,
    and IDENTITY_VOID when every voided roll's copy merely did not offer the indexed option
    (`Fields.IDENTITY_VOIDS`: a host the copy's shuffle moved, say), which says nothing of whether
    the option can be played. A skipped roll is not a void of its own. `rolls` is the row's
    roll count (`Fields.void_reasons`)."""
    v = o.get("v") or []
    if finite2(v):
        return IN_S
    if any(x is not None for x in v):
        return ONE_ROLL
    kinds = o.get("kind") or []
    if not kinds or not all(k in VOID_KINDS for k in kinds):
        return UNVALUED
    reasons = Fields.void_reasons(o, rolls)
    voided = [reasons[r] if r < len(reasons) else None for r, k in enumerate(kinds) if k == "void"]
    return IDENTITY_VOID if voided and all(x in Fields.IDENTITY_VOIDS for x in voided) else VOID


def window_values(
    row: dict,
    n_cand: int,
    o_to_dec: dict[int, int],
    opt_to_cand: dict[int, int],
    dec_opts: list[dict],
    rule: str = "cross",
    nat_opt: int | None = None,
    act_opt: int | None = None,
    try_opt: int | None = None,
    cand_first: dict[int, int] | None = None,
    nat_among: list[int] | None = None,
    act_among: list[int] | None = None,
) -> WindowValues:
    """S and its values for one searched row.

    row: the `ev: search` row. n_cand: the window's candidate count, pass included. o_to_dec: the
    row's option index `o` -> the index of that option in the natural ask's option list (the
    join's map). opt_to_cand: that option index -> the candidate (the inverse of the window's
    `meta_cand_opts`). dec_opts: the natural ask's option list. rule: the label form's rule,
    "cross" or "all" (the module docstring); the identity form ignores it. nat_opt, act_opt,
    try_opt: the join's picks as option indices (-1 pass, None not identified), with nat_among and
    act_among the options an unidentified pick is among. cand_first: candidate -> the option
    serving executes for it (the first of `meta_cand_opts`); the lowest option index of each
    candidate when not given."""
    if rule not in RULES:
        raise ValueError(f"rule {rule!r} is not one of {RULES}")
    info: Counter = Counter()
    v = np.full((n_cand, 2), np.nan, dtype=np.float64)
    s = np.zeros(n_cand, dtype=bool)
    why = np.full(n_cand, UNSEARCHED, dtype=np.int8)
    opts = row.get("opts") or []
    identity = has_identity(row)

    # each searched option: (candidate or None, values or None, label, standing, the option of the decision)
    searched: list[tuple[int | None, tuple[float, float] | None, str, int, int | None]] = []
    for pos, o in enumerate(opts):
        oi = int(o.get("o", pos))
        st = _status(o, row.get("rolls"))
        vals = (float(o["v"][0]), float(o["v"][1])) if st == IN_S else None
        di: int | None = None
        if oi == 0:
            c: int | None = 0
        else:
            info["options"] += 1
            di = o_to_dec.get(oi)
            c = opt_to_cand.get(di) if di is not None else None
            if c is None:
                info["options_no_candidate"] += 1
            info[{IN_S: "options_two_rolls", VOID: "options_void", ONE_ROLL: "options_one_roll",
                  UNVALUED: "options_unvalued", IDENTITY_VOID: "options_identity_void_only"}[st]] += 1
            if any(x in Fields.IDENTITY_VOIDS for x in Fields.void_reasons(o, row.get("rolls"))):
                info["options_identity_void"] += 1  # a roll's copy did not offer the indexed option
        searched.append((c, vals, str(o.get("label") or "")[:LABEL_CUT] if oi != 0 else "\x00pass", st, di))

    def give(c: int | None, vals, st: int) -> None:
        """Candidate c takes one option's standing, and its values when it has two."""
        if c is None or c >= n_cand:
            return
        why[c] = st
        if vals is not None:
            v[c] = vals
            s[c] = True

    if identity:
        first = dict(cand_first) if cand_first is not None else {}
        if cand_first is None:
            for di, c in opt_to_cand.items():
                first[c] = min(di, first.get(c, di))
        by_dec = {di: (vals, st) for c, vals, _, st, di in searched if di is not None}
        of_cand: dict[int, list[int]] = {}
        for c, _, _, _, di in searched:
            if c is not None and di is not None:
                of_cand.setdefault(c, []).append(di)
        for c, vals, lab, st, _ in searched:
            if lab == "\x00pass":
                give(0, vals, st)
                break
        for c in range(1, n_cand):
            mine = of_cand.get(c, [])
            if len(mine) > 1:
                info["candidates_several_searched"] += 1
                if len({dec_opts[di].get(Fields.KEY) for di in mine}) > 1:
                    info["candidates_several_keys"] += 1
            hit = by_dec.get(first.get(c, -1))
            if hit is None:
                if mine:
                    info["candidates_first_unsearched"] += 1
                continue
            give(c, hit[0], hit[1])
            if hit[0] is None and any(by_dec[di][0] is not None for di in mine):
                info["candidates_first_unvalued_other_valued"] += 1
    else:
        # contributions to each candidate: one entry for each distinct forced play
        plays: dict[int, list[tuple[float, float]]] = {}
        barred: set[int] = set()
        by_label: dict[str, list[int]] = {}
        for k, item in enumerate(searched):
            by_label.setdefault(item[2], []).append(k)
        # the candidates of every option of the decision that prints as a label
        printed: dict[str, set] = {}
        for di, o in enumerate(dec_opts):
            printed.setdefault(option_label(o), set()).add(opt_to_cand.get(di))
        for lab, ks in by_label.items():
            first_c, first_vals, _, first_st, _ = searched[ks[0]]
            if lab == "\x00pass":
                give(0, None, first_st)
                if first_vals is not None:
                    plays.setdefault(0, []).append(first_vals)
                continue
            row_cands = {searched[k][0] for k in ks}
            if len(ks) > 1:
                info["labels_repeated"] += 1
                info["labels_repeated_same" if len(row_cands) == 1 and None not in row_cands
                     else "labels_repeated_cross"] += 1
            if rule == "all":
                if len(ks) > 1:
                    barred.update(c for c in row_cands if c is not None)
                    continue
            else:
                cands = row_cands | printed.get(lab, set())
                if len(cands) != 1 or None in cands:
                    if len(row_cands) == 1 and None not in row_cands:
                        info["labels_shared_with_unsearched"] += 1
                    barred.update(c for c in cands if c is not None)
                    continue
            if first_c is not None and first_c < n_cand and why[first_c] != IN_S:
                why[first_c] = first_st
            if first_c is not None and first_vals is not None:
                plays.setdefault(first_c, []).append(first_vals)
        for c in barred:
            if c < n_cand:
                why[c] = REPEATED
        for c, vs in plays.items():
            if c in barred or c >= n_cand:
                continue
            if len(vs) > 1:
                info["candidates_several_plays"] += 1
            v[c] = np.asarray(vs, dtype=np.float64).mean(axis=0)
            s[c] = True
            why[c] = IN_S
    return WindowValues(v, s, why, _cand(nat_opt, opt_to_cand, nat_among), _cand(act_opt, opt_to_cand, act_among),
                        _cand(try_opt, opt_to_cand) if try_opt is not None else -1, info)


# ------------------------------------------------------------------ the tilt


def tilt_batch(logp: torch.Tensor, q: torch.Tensor, s: torch.Tensor, temperature: float) -> torch.Tensor:
    """The target for a batch of windows, float64 [B, C].

    logp: the teacher's log-probabilities [B, C]; -inf on a padded or masked candidate. q: the
    values [B, C]; read only where `s` is set. s: bool [B, C], the members of S. A member with no
    teacher probability or no finite value takes no part; a window with fewer than two members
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


def tilt(logp: ArrayLike, q: ArrayLike, s: ArrayLike, temperature: float) -> np.ndarray:
    """`tilt_batch` for one window: float64 [C] from the teacher's log-probabilities, the values
    and the S mask. The values go in as they are, so one that is not finite takes no part."""
    y = tilt_batch(torch.as_tensor(np.asarray(logp, dtype=np.float64))[None],
                   torch.as_tensor(np.asarray(q, dtype=np.float64))[None],
                   torch.as_tensor(np.asarray(s, dtype=bool))[None], temperature)
    return y[0].numpy()


# ------------------------------------------------------------------ the dose table's measures


def shuffle_in_s(v: torch.Tensor, s: torch.Tensor, keys, seed: int = 0) -> tuple[torch.Tensor, torch.Tensor]:
    """The placebo's values: each window's value pairs permuted among the members of S, both rolls
    of a member moving together. The permutation of a window is drawn from a generator seeded by
    (`seed`, the window's `keys` row), so it does not depend on the order or the batching of the
    windows. `keys` is [B] or [B, k] integers (the window's game id and decision number); each
    part seeds as its own 64-bit word, so no product of two is taken. Returns (the permuted
    values, bool [B]: the draw moved at least one member)."""
    out = v.clone()
    moved = torch.zeros(v.shape[0], dtype=torch.bool)
    keys = np.asarray(keys).reshape(v.shape[0], -1)
    for b in range(v.shape[0]):
        idx = torch.nonzero(s[b], as_tuple=False).squeeze(-1)
        if idx.numel() < 2:
            continue
        rng = np.random.default_rng([int(seed) & 0xFFFFFFFFFFFFFFFF]
                                    + [int(x) & 0xFFFFFFFFFFFFFFFF for x in keys[b]])
        perm = torch.as_tensor(rng.permutation(idx.numel()))
        out[b, idx] = v[b, idx[perm]]
        moved[b] = bool((perm != torch.arange(idx.numel())).any())
    return out, moved


def cross_roll_gain(logp: torch.Tensor, v: torch.Tensor, s: torch.Tensor, temperature: float,
                    v_target: torch.Tensor | None = None) -> torch.Tensor:
    """The gain across rolls of each window, float64 [B], in units of leaf value: the target
    built from one roll's values, its expected value under the other roll minus the teacher's,
    with the rolls swapped and the two averaged. `v_target` are the values the targets are built
    from when they are not `v` (the placebo's shuffled values); the expectation is always under `v`."""
    vt = v if v_target is None else v_target
    p = torch.exp(logp.double())
    read = s.bool().unsqueeze(-1) & torch.isfinite(v)
    vz = torch.where(read, v.double(), torch.zeros_like(v, dtype=torch.float64))
    gain = torch.zeros(logp.shape[0], dtype=torch.float64, device=logp.device)
    for a, b in ((0, 1), (1, 0)):
        y = tilt_batch(logp, vt[..., a], s, temperature)
        gain += 0.5 * ((y - p) * vz[..., b]).sum(dim=-1)
    return gain


def movement(logp: torch.Tensor, y: torch.Tensor) -> dict[str, torch.Tensor]:
    """How far a target sits from the teacher, a window at a time (float64 [B]): `kl`, the forward
    divergence of y from p in nats; `tv`, the total variation; `top_changed`, the top candidate
    differs; `d_pass`, the change of pass probability (candidate 0)."""
    lp = logp.double()
    p = torch.exp(lp)
    live = (y > 0) & torch.isfinite(lp)
    kl = torch.where(live, y * (torch.log(torch.where(live, y, torch.ones_like(y))) - torch.where(live, lp, torch.zeros_like(lp))),
                     torch.zeros_like(y)).sum(dim=-1)
    return {
        "kl": kl,
        "tv": 0.5 * (y - p).abs().sum(dim=-1),
        "top_changed": (y.argmax(dim=-1) != p.argmax(dim=-1)).double(),
        "d_pass": y[:, 0] - p[:, 0],
    }


def clustered_mean(x: np.ndarray, clusters: np.ndarray) -> tuple[float, float]:
    """(mean, standard error) of a window statistic with windows weighted equally and errors
    clustered: the sandwich estimator of a mean over cluster sums, with the G / (G - 1) factor.
    `clusters` is [N], or [N, k] for a cluster named by several columns (a seed base and a seed
    index)."""
    x = np.asarray(x, dtype=np.float64)
    n = x.size
    if n == 0:
        return float("nan"), float("nan")
    mean = float(x.mean())
    clusters = np.asarray(clusters)
    if clusters.ndim == 2:
        _, inv = np.unique(clusters, axis=0, return_inverse=True)
        inv = inv.reshape(-1)
    else:
        _, inv = np.unique(clusters, return_inverse=True)
    sums = np.bincount(inv, weights=x - mean)
    g = sums.size
    if g < 2:
        return mean, float("nan")
    return mean, float(np.sqrt(g / (g - 1) * float((sums**2).sum())) / n)


def info_of(values: WindowValues) -> dict[str, Any]:
    """A window's diagnostic counts as plain integers."""
    return {k: int(n) for k, n in values.info.items()}
