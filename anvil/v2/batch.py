"""Batches for V2Net: positions collated with no fixed width, and the decoder's steps.

A batch pads its positions to the longest one in it and holds the leaves of all
of them in one list. An answer is laid out as the steps a decoder takes to give
it (`contract.decoder_steps`): one for each pick, and one for the stop where
the answer could have gone on. A step's candidates are the stop at place 0 and
then the ask's options in the view's order; the candidates open at a step are
`contract.open_picks`'s, so the trainer, the server and the frame check hold
one reading of a legal answer.

**A number is answered in steps over its legal range** (contracts 4.1.3). A
range no wider than the registered span is one pick among its integers. A
wider one is a coarse pick among at most `span` equal runs and then a finer
pick inside the run, to any depth, and is never cut short. Each candidate is
built from its own features: the run's ends, their distances to the range's
ends, the run's width and the two end flags.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any, Sequence

import numpy as np
import torch

from anvil.v2 import contract as C
from anvil.v2.encode import Encoded
from anvil.v2.net import D_NUM_CAND, N_FREQ, STOP


class IllegalAnswer(ValueError):
    """An answer the ask does not allow: a pick that is not open, or an end too soon."""


@dataclass
class Step:
    """One step of a decoder: the candidates open at it and the one taken."""

    label: int
    open: list[int]
    place: int
    numbers: np.ndarray | None = None      # (C, F) for a number step
    right: list[int] = field(default_factory=list)      # in a set, the answer's later picks: each as right here as `label`


# --- numbers ---------------------------------------------------------------------


def number_runs(lo: int, hi: int, span: int) -> list[tuple[int, int]]:
    """The candidates of one pick over [lo, hi]: each integer when the range
    is no wider than `span`, else at most `span` equal runs."""
    width = hi - lo + 1
    stride = 1
    while stride * span < width:
        stride *= span
    return [(u, min(u + stride - 1, hi)) for u in range(lo, hi + 1, stride)]


def _feat(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float64)
    freqs = np.pi / (2.0 ** np.arange(N_FREQ))
    ang = v[..., None] * freqs
    return np.concatenate([np.sin(ang), np.cos(ang),
                           (np.sign(v) * np.log1p(np.abs(v)))[..., None],
                           (v == 0).astype(np.float64)[..., None]], -1)


def number_features(runs: Sequence[tuple[int, int]], lo: int, hi: int) -> np.ndarray:
    """Number candidates as features: each run's two ends, their distances to
    the range's ends, the run's width, and whether it holds an end. (C, F)."""
    u = np.asarray([r[0] for r in runs])
    v = np.asarray([r[1] for r in runs])
    out = np.concatenate([_feat(u), _feat(v), _feat(u - lo), _feat(hi - v), _feat(v - u),
                          (u == lo)[:, None].astype(np.float64),
                          (v == hi)[:, None].astype(np.float64)], -1)
    assert out.shape[1] == D_NUM_CAND
    return out.astype(np.float32)


def number_steps(lo: int, hi: int, n: int, span: int, out: frozenset[int] | set[int] = frozenset()) -> list[Step]:
    """The picks that give the number `n` of [lo, hi]. A run whose every value
    a failed prefix excluded (`out`, `contract.number_run_open`) is closed."""
    if not lo <= n <= hi:
        raise IllegalAnswer(f"{n} is outside {lo}..{hi}")
    if n in out:
        raise IllegalAnswer(f"{n} is excluded")
    steps, a, b = [], lo, hi
    while True:
        runs = number_runs(a, b, span)
        label = next(i for i, (u, v) in enumerate(runs) if u <= n <= v)
        opened = [i for i, (u, v) in enumerate(runs) if v - u + 1 > sum(1 for x in out if u <= x <= v)]
        steps.append(Step(label, opened, len(steps), number_features(runs, lo, hi)))
        a, b = runs[label]
        if a == b:
            return steps


# --- picks -------------------------------------------------------------------------


def open_candidates(ask: dict[str, Any], picks: list[int]) -> list[int]:
    """The candidates open after `picks`: the options `open_picks` gives, each
    one place up, and the stop where the answer may end and could go on."""
    still, may_end = C.open_picks(ask, picks)
    return ([STOP] if may_end and still else []) + [1 + i for i in still]


def pick_steps(ask: dict[str, Any], picks: list[int]) -> list[Step]:
    """The steps that give `picks`, in order (`contract.decoder_steps` of them)."""
    steps: list[Step] = []
    for t, p in enumerate(picks):
        opened = open_candidates(ask, picks[:t])
        if 1 + p not in opened:
            raise IllegalAnswer(f"pick {p} is not open after {picks[:t]}")
        later = [1 + q for q in picks[t + 1:] if 1 + q in opened] if ask["form"] == "set" else []
        steps.append(Step(1 + p, opened, t, right=later))
    opened = open_candidates(ask, picks)
    if STOP in opened:
        steps.append(Step(STOP, opened, len(picks)))
    elif not C.open_picks(ask, picks)[1]:
        raise IllegalAnswer(f"the answer ends after {len(picks)} picks")
    return steps


def answer_steps(ask: dict[str, Any], ans: dict[str, Any], span: int) -> list[Step]:
    if ask["form"] == "number":
        if "num" not in ans:
            raise IllegalAnswer("picks where a number is asked")
        return number_steps(ask["lo"], ask["hi"], ans["num"], span, C.number_out(ask))
    if "picks" not in ans:
        raise IllegalAnswer("a number where picks are asked")
    return pick_steps(ask, list(ans["picks"]))


# --- the batch ---------------------------------------------------------------------


@dataclass
class Batch:
    """Positions and, when answers are given, every decoder step of them.

    Leaves are in one list; `leaf_tok` is a leaf's token counted across the
    padded batch, and past it across the loose tokens, which the trunk does
    not read (`encode.Encoded.n_loose`). The options of all positions are in
    one list too, with no padding, so one long menu costs the batch its own
    length and no more. Steps are in one list in the order of the positions
    and of each answer, and a step's open candidates are pairs: `cand_step`
    and `cand_place` say where a score stands in the (S, C) table and
    `cand_vec` whose vector it is (`net.vectors`: the stop, then every option,
    then every number). `pair_src`, `pair_dst` name, for each step, the
    earlier steps of the same answer, whose picks are its memory."""

    pad: torch.Tensor            # (B, T) true at padding
    n_loose: torch.Tensor        # () the loose tokens of the batch
    leaf_tok: torch.Tensor       # (L,)
    leaf_kind: torch.Tensor      # (L,)
    leaf_path: torch.Tensor      # (L, 2)
    leaf_num: torch.Tensor       # (L,)
    leaf_row: torch.Tensor       # (L,)
    ask_tok: torch.Tensor        # (B,)
    opt_at: torch.Tensor         # (O,) each option's token, counted as leaf_tok counts
    opt_first: torch.Tensor      # (B + 1,) where each position's options start in that list
    step_pos: torch.Tensor       # (S,) the position a step belongs to
    step_label: torch.Tensor     # (S,)
    step_open: torch.Tensor      # (S, C)
    step_right: torch.Tensor     # (S, C) the pick taken and, in a set, every other pick of the answer still to come
    step_place: torch.Tensor     # (S,) picks before it in its answer
    num_feat: torch.Tensor       # (N, F) the number candidates of all steps
    cand_step: torch.Tensor      # (P,) an open candidate's step
    cand_place: torch.Tensor     # (P,) its place among the step's candidates
    cand_vec: torch.Tensor       # (P,) its vector
    step_vec: torch.Tensor       # (S,) the vector of the pick taken
    pair_src: torch.Tensor       # (P,)
    pair_dst: torch.Tensor       # (P,)
    step_first: torch.Tensor     # (S,) true at an answer's first step

    def to(self, device: str | torch.device) -> "Batch":
        return Batch(**{f.name: getattr(self, f.name).to(device) for f in fields(self)})

    @property
    def size(self) -> int:
        return self.pad.shape[0]

    def tokens(self) -> int:
        return int(self.pad.numel())


def option_vectors(places: np.ndarray, first: int) -> np.ndarray:
    """The vectors of a pick step's candidates: the stop's is the batch's first, and the option at place
    1 + i is the i-th from `first`, where the position's options start."""
    return np.where(places == STOP, 0, first + places)


def collate(encoded: Sequence[Encoded], steps: Sequence[Sequence[Step]] | None = None) -> Batch:
    """Collate positions, with the steps of each one's answer when given. A
    position with no steps (a forced ask kept for its value) adds none."""
    n_b = len(encoded)
    n_t = max(e.n_tok for e in encoded)
    n_k = max(max((len(e.opt_tok) for e in encoded), default=0), 1)
    pad = np.ones((n_b, n_t), bool)
    for i, e in enumerate(encoded):
        pad[i, : e.n_tok] = False
    loose = np.cumsum([0] + [e.n_loose for e in encoded])

    def placed(tok: np.ndarray, i: int, e: Encoded) -> np.ndarray:
        """A position's token places as the batch's: its row's, or past every row for a loose token."""
        tok = tok.astype(np.int64)
        return np.where(tok < e.n_tok, tok + i * n_t, tok - e.n_tok + n_b * n_t + loose[i])

    leaf_tok = np.concatenate([placed(e.leaf_tok, i, e) for i, e in enumerate(encoded)])
    opt_at = np.concatenate([placed(e.opt_tok, i, e) for i, e in enumerate(encoded)])
    opt_first = np.cumsum([0] + [len(e.opt_tok) for e in encoded])
    cat = lambda name: np.concatenate([getattr(e, name) for e in encoded])  # noqa: E731

    flat: list[tuple[int, Step]] = []
    first: list[bool] = []
    src: list[int] = []
    dst: list[int] = []
    for i, ss in enumerate(steps or []):
        start = len(flat)
        for j, s in enumerate(ss):
            src.extend(range(start, start + j))
            dst.extend([start + j] * j)
            flat.append((i, s))
            first.append(j == 0)
    n_s = len(flat)
    # a number step's candidates are all its runs, an excluded one among them closed (point 1)
    n_c = max([1 + n_k] + [len(s.numbers) for _, s in flat if s.numbers is not None])
    step_open, step_right = np.zeros((n_s, n_c), bool), np.zeros((n_s, n_c), bool)
    numbers = [np.zeros((0, D_NUM_CAND), np.float32)]
    n_num = 0
    cand_step, cand_place, cand_vec = [], [], []
    step_vec = np.zeros(n_s, np.int64)
    for k, (i, s) in enumerate(flat):
        step_open[k, s.open] = True
        step_right[k, [s.label, *s.right]] = True
        opened = np.asarray(s.open, np.int64)
        if s.numbers is None:
            vec = option_vectors(opened, int(opt_first[i]))
            step_vec[k] = option_vectors(np.asarray([s.label]), int(opt_first[i]))[0]
        else:
            base = 1 + len(opt_at) + n_num
            vec, step_vec[k] = base + opened, base + s.label
            numbers.append(s.numbers)
            n_num += len(s.numbers)
        cand_step.append(np.full(len(opened), k, np.int64))
        cand_place.append(opened)
        cand_vec.append(vec)
    joined = lambda xs: np.concatenate(xs) if xs else np.zeros(0, np.int64)  # noqa: E731
    t = torch.from_numpy
    return Batch(
        pad=t(pad), n_loose=torch.tensor(int(loose[-1])), leaf_tok=t(leaf_tok), leaf_kind=t(cat("leaf_kind").astype(np.int64)),
        leaf_path=t(cat("leaf_path").astype(np.int64)), leaf_num=t(cat("leaf_num")),
        leaf_row=t(cat("leaf_row").astype(np.int64)),
        ask_tok=torch.tensor([e.ask_tok for e in encoded], dtype=torch.int64),
        opt_at=t(opt_at), opt_first=t(opt_first.astype(np.int64)),
        step_pos=torch.tensor([i for i, _ in flat], dtype=torch.int64),
        step_label=torch.tensor([s.label for _, s in flat], dtype=torch.int64),
        step_open=t(step_open), step_right=t(step_right),
        step_place=torch.tensor([s.place for _, s in flat], dtype=torch.int64),
        num_feat=t(np.concatenate(numbers)),
        cand_step=t(joined(cand_step)), cand_place=t(joined(cand_place)), cand_vec=t(joined(cand_vec)),
        step_vec=t(step_vec),
        pair_src=torch.tensor(src, dtype=torch.int64), pair_dst=torch.tensor(dst, dtype=torch.int64),
        step_first=torch.tensor(first, dtype=torch.bool),
    )
