"""The lookahead pilot's fit and its offline evaluator
(docs/design/v2-lookahead-pilot.md; registry O-010).

    uv run python -m anvil.training.lookahead_distill \
        --teacher data/training/big-run/iter-405/train/last.pt \
        --abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 \
        --runs data/runs/la405pinarm-s0-20261205-203953,data/runs/la405pinarm-s1-20261205-203953 \
        --anchor-root data/trajectories \
        --temperature 0.05 --lr 1e-5 --steps 4000 --out data/training/<fit>

    ... the same with --placebo-seed 1 and its own --out: the placebo fit
    ... --eval-only <out>/step-<n>.pt --eval-out <out>/eval-<n>.json: the evaluator

The student is the teacher's own network: it starts from the teacher
checkpoint's model weights, with a fresh AdamW at weight decay zero, and is
trained on `lookahead_loss` (anvil.training.lookahead_loss), which anchors
every policy factor to the frozen teacher and tilts the priority choice where
a window carries a tilt. The pointer's ability projection, the value head and
the allocation head are frozen, and neither head's output reaches the trunk's
gradient. Every head the teacher does not serve (payment, the plan, the
schedule, the option scorer and the assembler's projections of the carry) is
frozen too, so no optimizer state is held for it.

One numerical path. The teacher and the student run in the same training
mode, under the same autocast setting and through the same attention path
(`same_path`), so a student equal to the teacher gives bitwise the teacher's
logits, the loss's gradient is exactly zero, and a fit with the tilt off
leaves every parameter as it was. The path includes the parameters'
requires_grad flags, which pick a matmul kernel, and torch's deterministic
algorithms, without which one net's forward differs between two calls
(`same_path`). `--precision` is `bf16`, the autocast the teacher was
trained under and is served under and the default here, or `fp32`; both hold
the identity. A batch of 256 windows from combat-heavy games needs more than
20 GB in `fp32`. Every fit asserts the identity on its first batch
(`identity_guard`) and stops if it does not hold.

Batches. With `--runs`, the batches are anvil.training.lookahead_data's three
streams (64 tilted windows, 64 other windows of the searched games, 128 anchor
windows), the anchor stores named by `--stores` or found under
`--anchor-root`; `--loader-arg KEY=VALUE` passes the module's own keywords
(its workers among them: `--workers` is for `--stores` alone and is ignored
with `--runs`), and a keyword it does not take is refused. Every assumption
the trainer makes about that module is in the seam below (`data_batches`,
`from_data`, `data_keywords`, `resolve_attach_tilt`): the module's factory
`batches` gives the training stream without end, and for the development fold
its `DevPass`, one finite, unshuffled pass, each window once.
After the teacher's forward pass the fit calls
`lookahead_data.attach_tilt(batch, teacher_logprobs, temperature)`, with the
teacher's log-probabilities in float64 and closed candidates at minus
infinity, to fill `tilt_y`. Without `--runs`, `--stores` reads trajectory
stores through the scorer pilot's `StoreWindows` (the `confirmTrigger` mapping
kept), all anchor: a deck pair's games are held out together by the scorer
pilot's rule and `matchup` is the store's deck pair. `--synthetic-tilt SHARE`
lays a made-up tilt over that stream for smoke fits (`synthetic_tilt`); a
checkpoint fitted that way says so in its provenance and is not for play.

The placebo is a fit. `--placebo-seed N` permutes each tilted window's values
among its members of S before the target is built, by a permutation seeded by
(N, the window's game, its decision), so it does not depend on batching; the
fit is otherwise a dose's. Its checkpoints are scored on the true values like
any other.

    uv run python -m anvil.training.lookahead_distill compare \
        '<dose>/eval-*.json' '<placebo>/eval-*.json' [--rule plan|highest] [--step N]

pairs two sets of eval files by matchup. From each set it takes the checkpoint
the plan's rule serves (`select_checkpoint`: inside the limits, the earliest
step, the lower rate first, whose G is within one matchup-clustered error of
the best), so the dose's selected checkpoint is compared with the placebo's
selected checkpoint, and then compares the two at each step they share, so
selection's effect shows. It prints G and every limit's figure for each, and A
minus B with its error clustered by matchup.

Checkpoints. `step-<n>.pt` is written at step zero, every `--save-every`
steps and at the end. Each is one `anvil.bridge.server --ckpt` loads, served
with `--no-carry`: the teacher's configuration with `abilities` set to the
table the fit ran with, the allocation fit removed (the trunk moves under a
frozen allocation head, so its threshold no longer holds), and
`lookahead_distill` holding the provenance (`no_carry`, the table's sha256, the
git state with untracked files, the data module's files' sha256). No optimizer
state is saved.

The evaluator. `--eval-only CKPT` (or `evaluate`, for a caller with batches of
its own) reads a student against the teacher on the development fold and
writes JSON: G and its splits, G where both nets' overall top candidate is in
S, per-matchup sums for paired comparisons, the share of windows whose top
candidate in S changed, the mass on S, pass movement in each direction, mass
on void candidates, every factor's divergence with its count and its
matchup-clustered error, and each limit's verdict with its evidence, pooled
and again by stream and on the anchor hold-out. The verdict fails closed: a
limit with nothing to read, an unexercised factor, an empty fold or no tilted
window is not inside the limits. It needs no temperature. The definitions are
on `evaluate`.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import inspect
import json
import math
import os
import subprocess
import sys
import time
import warnings
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

import numpy as np
import torch
from torch.utils.data import DataLoader

from anvil.policy.surfaces import AbilityCache
from anvil.torch.utils import get_torch_device
from anvil.training.dataset import TASKS, default_methods
from anvil.training.lookahead_loss import (
    ANCHORED,
    DIVERGENCES,
    NOT_DIVERGENCES,
    lookahead_loss,
    merge_stats,
    served_factors,
    summarize,
)
from anvil.training.scorer_distill import (
    Shuffled,
    StoreWindows,
    collate_ids,
    held_out,
    parse_stores,
)
from anvil.training.train import build_net

REPO = Path(__file__).resolve().parents[2]
PRECISIONS = ("fp32", "bf16")
# parameters the fit never moves: the pointer's ability projection (zero in the teacher), the value
# head and the allocation head
FROZEN_PREFIXES = ("cand_abil_proj.", "value_head.", "alloc_head.")
# heads the teacher does not serve without the carry and without a payment fit: payment, the plan,
# the schedule, the option scorer and the assembler's projections of the carry. The assembler's
# plan token is read on every forward (as token 1) and is not among them; nor is `opt_kind_emb`,
# which the surface decoder reads.
UNSERVED_PREFIXES = ("pay_", "plan_act_head.", "plan_delta_head.", "sched_", "opt_query.", "opt_pool.",
                     "opt_len_emb.", "assemble.plan_proj.", "assemble.sched_")
# inputs of the carry; a batch is stripped of them so both nets run without it
CARRY_KEYS = ("plan_vec", "has_plan", "sched_rows", "sched_sa", "sched_status", "sched_afford", "sched_pay",
              "sched_mask", "sched_tgt", "sched_cand_rows", "sched_cand_sa", "sched_cand_kind", "sched_cand_mask",
              "sched_cand_ak")
_OPEN = -1e8
_U64 = 0xFFFFFFFFFFFFFFFF


# ---------------------------------------------------------------- the nets


def load_nets(path: str, device: str, abilities: str) -> tuple[Any, Any, dict, int]:
    """(teacher, student, the checkpoint's config, its step). Both nets are built from the
    checkpoint's model weights alone. The teacher is kept fixed by how it is used (`same_path`),
    not by its parameters' flags."""
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    cfg = ckpt["config"]
    if cfg.get("arch") is not None:
        raise ValueError(f"the lookahead fit distils an AnvilNet into itself; {path} is arch {cfg['arch']!r}")
    vectors = AbilityCache(abilities).vectors
    nets = []
    for _ in range(2):
        net = build_net(cfg["embed"], cfg["pool_manifest"], len(default_methods()),
                        n_sa=cfg.get("sa_vocab_size", 0)).to(device)
        net.load_compat(ckpt["model"])
        net.set_ability_table(vectors)
        nets.append(net)
    teacher, student = nets
    return teacher, student, cfg, int(ckpt.get("step", -1))


def freeze(student, cfg: "dict | None" = None) -> list[str]:
    """Freezes the ability projection at the pointer, the value head, the allocation head and every
    head the teacher does not serve (`UNSERVED_PREFIXES`), and cuts the value and allocation heads
    off the trunk's gradient. Returns the frozen parameters' names. A config with a payment fit
    serves payment, which this fit does not anchor, and is refused."""
    if cfg is not None and cfg.get("pay_fit"):
        raise ValueError("the teacher serves payment (its config has pay_fit); the lookahead loss does not anchor it")
    proj = getattr(student, "cand_abil_proj", None)
    if proj is not None and (bool(proj.weight.any()) or bool(proj.bias.any())):
        raise ValueError("cand_abil_proj is not zero in this checkpoint: the fit's freeze assumes it is")
    frozen = []
    for name, p in student.named_parameters():
        if name.startswith(FROZEN_PREFIXES) or name.startswith(UNSERVED_PREFIXES):
            p.requires_grad_(False)
            frozen.append(name)
    student.value_stopgrad = True
    student.alloc_stopgrad = True
    return frozen


def trainable(student) -> int:
    return sum(p.numel() for p in student.parameters() if p.requires_grad)


def same_path(teacher, student) -> None:
    """Puts the two nets on the one numerical path the identity needs. Two things pick a kernel
    behind a net's back and are made the same for the pair, and one operation is not
    deterministic until torch is told to make it so.

    The mode. In evaluation mode under no_grad a transformer layer takes a fused fast path that a
    net with gradients cannot, and the two differ in the last bits. Training mode keeps both nets
    off it. The nets have no dropout and no batch statistics, so training mode computes the same
    function.

    The parameters' requires_grad flags. A linear layer over a non-contiguous input (the entity
    rows sliced out of the trunk's output, which the pointer's and the target decoder's keys read)
    goes through torch.matmul, which folds the batch into one matrix product when the weight
    requires a gradient and uses a batched product when it does not, with or without no_grad. The
    two differ by a unit in the last place. The teacher's parameters therefore carry the student's
    flags. The teacher is still never trained: every forward of it is under no_grad and no
    optimizer holds its parameters.

    Determinism. The assembler adds the stack's entries onto entity rows with scatter_add, whose
    CUDA kernel sums in no fixed order, so two entries on one row give a forward that differs
    between two calls of one net. `torch.use_deterministic_algorithms` replaces it with an ordered
    sum. The switch is process-wide and stays on. It is set to warn, not to raise: the backward
    pass of attention has no deterministic kernel, and its order does not matter here, because a
    gradient that is exactly zero at the logits stays zero through any order of sums."""
    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.use_deterministic_algorithms(True, warn_only=True)
    warnings.filterwarnings("ignore", message="Memory Efficient attention defaults to a non-deterministic")
    for net in (teacher, student):
        for m in net.modules():
            if isinstance(m, torch.nn.Dropout) and m.p > 0:
                raise ValueError("a net with dropout does not compute one function in training mode")
            if isinstance(m, torch.nn.modules.batchnorm._BatchNorm):
                raise ValueError("a net with batch statistics does not compute one function in training mode")
            if isinstance(m, torch.nn.MultiheadAttention) and m.dropout > 0:
                raise ValueError("attention dropout is on")
        net.train()
    flags = {name: p.requires_grad for name, p in student.named_parameters()}
    for name, p in teacher.named_parameters():
        p.requires_grad_(flags[name])


def autocast(device: str, precision: str):
    if precision not in PRECISIONS:
        raise ValueError(f"precision is one of {PRECISIONS}, not {precision!r}")
    if precision == "bf16":
        return torch.autocast(device, dtype=torch.bfloat16)
    return contextlib.nullcontext()


def to_device(batch: dict, device: str) -> dict:
    """The batch's tensors on the device, without the carry's inputs and without identity lists."""
    return {k: v.to(device, non_blocking=True) for k, v in batch.items()
            if isinstance(v, torch.Tensor) and k not in CARRY_KEYS}


def forward_pair(teacher, student, batch: dict, device: str, precision: str) -> tuple[dict, dict]:
    with autocast(device, precision):
        with torch.no_grad():
            t_out = teacher(dict(batch))
        s_out = student(dict(batch))
    return t_out, s_out


def teacher_logprobs(t_out: dict) -> torch.Tensor:
    """The teacher's log-probabilities over the candidate axis, float64, minus infinity on a
    closed candidate (the pointer fills one with -1e9, which is finite). A row with no open
    candidate is minus infinity throughout."""
    lg = t_out["policy_logits"].detach().double()
    closed = lg <= _OPEN
    lp = torch.log_softmax(lg.masked_fill(closed, -math.inf), -1)
    return lp.masked_fill(closed.all(-1, keepdim=True) | closed, -math.inf)


def _tilted(batch: dict) -> bool:
    on = batch.get("tilt_on")
    return on is not None and bool(on.any())


def _attach(batch: dict, t_out: dict, attach: "Callable | None", temperature: "float | None") -> tuple[dict, bool]:
    """(the batch, whether its tilted windows carry a `tilt_y` to read). With a temperature and an
    attach function, the function fills it. Without either (an evaluation, or a caller's own
    batches), a batch's `tilt_y` is its caller's target and is read; a batch without one has no
    tilted target, which an evaluation does not need and a fit refuses. The loader collates no
    `tilt_y`: the key exists only once something has filled it."""
    if not _tilted(batch):
        return batch, False
    if attach is None or temperature is None:
        return batch, "tilt_y" in batch
    got = attach(batch, teacher_logprobs(t_out), temperature)
    return (got if isinstance(got, dict) else batch), True


# ---------------------------------------------------------------- the placebo


def permute_in_s(batch: dict, seed: int) -> dict:
    """The placebo's values: on each tilted window, the values (`tilt_v`, both rolls of a member
    together, and `tilt_q`) permuted among the members of S, by a permutation drawn from a
    generator seeded by (`seed`, the window's `game`, its `dec_seq`). The draw depends on the
    window alone, never on its batch or its position, so a pass over the data permutes each window
    the same way every time. Returns a new batch; S and every other key are unchanged."""
    if not _tilted(batch):
        return batch
    for k in ("game", "dec_seq", "tilt_s"):
        if k not in batch:
            raise ValueError(f"the placebo's permutation is keyed by each window's game and decision; "
                             f"the batch has no {k}")
    keys = [k for k in ("tilt_v", "tilt_q") if k in batch]
    if not keys:
        raise ValueError("the batch carries no values to permute (tilt_v or tilt_q)")
    out = dict(batch)
    vals = {k: batch[k].clone() for k in keys}
    s, on = batch["tilt_s"].bool(), batch["tilt_on"].bool()
    games, decs = batch["game"].tolist(), batch["dec_seq"].tolist()
    for i in on.nonzero().flatten().tolist():
        idx = s[i].nonzero().flatten()
        if idx.numel() < 2:
            continue
        rng = np.random.default_rng([int(seed) & _U64, int(games[i]) & _U64, int(decs[i]) & _U64])
        perm = idx[torch.as_tensor(rng.permutation(idx.numel()), device=idx.device)]
        for k in keys:
            vals[k][i, idx] = batch[k][i, perm]
    out.update(vals)
    return out


# ---------------------------------------------------------------- the seam with lookahead_data
#
# Every assumption the trainer makes about anvil.training.lookahead_data is in this section:
#   batches(split, cfg, abilities, batch, seed, *, runs, stores, anchor_root, **kw), the module's
#       factory for this trainer: for "train" the three streams without end (`lookahead_batches`),
#       for "dev" `DevPass`, one finite unshuffled pass over every development window, each once;
#       cfg is the teacher's config (its `embed` and `surface_tasks`);
#   attach_tilt(batch, teacher_logprobs [B, C], T) -> the batch with `tilt_y` filled; the module
#       collates no `tilt_y`, so the key exists only once attach_tilt has filled it;
#   the batch keys in DATA_KEYS: `tilt_void` the candidates void on both rolls for a reason other
#       than the option's identity, `tilt_idvoid` those void by identity, `stream` 0 tilt, 1 other,
#       2 anchor, and `anchor_holdout` the anchor stores' held-out slice in the dev pass;
#   the keyword arguments of `batches` and of the loader it builds (`data_keywords`);
#   a dev pass's `windows` and `counts` after it has run (reported, never relied on).

DATA_MODULE = "anvil.training.lookahead_data"
DATA_FILES = ("lookahead_data.py", "lookahead_target.py", "lookahead_join.py")
# the keys the trainer and the evaluator read from the module's batches
DATA_KEYS = ("choice_on", "tilt_on", "tilt_s", "tilt_v", "tilt_q", "tilt_void", "tilt_idvoid", "tilt_fired",
             "tilt_floor", "matchup", "fold_dev", "stream", "anchor_holdout", "game", "dec_seq")


def data_module():
    try:
        return importlib.import_module(DATA_MODULE)
    except ModuleNotFoundError as e:
        if e.name != DATA_MODULE:
            raise
        raise SystemExit(f"--runs needs {DATA_MODULE}, which is not importable here") from None


def resolve_attach_tilt() -> "Callable | None":
    """`lookahead_data.attach_tilt`, or None before that module exists."""
    try:
        return importlib.import_module(DATA_MODULE).attach_tilt
    except ModuleNotFoundError as e:
        if e.name != DATA_MODULE:
            raise
        return None


def from_data(batch: dict) -> dict:
    """A batch of the module's as the trainer reads it: every key in DATA_KEYS present, and no
    `tilt_y` (the module collates none; one here would be read as a target)."""
    missing = [k for k in DATA_KEYS if k not in batch]
    if missing:
        raise ValueError(f"a batch of {DATA_MODULE} lacks {missing}: the trainer's seam no longer fits the module")
    if "tilt_y" in batch:
        raise ValueError(f"a batch of {DATA_MODULE} carries tilt_y before attach_tilt: the module collates no target")
    return batch


def data_keywords(split: str) -> set:
    """The keyword arguments the module's factory takes for `split`: its own, and for "train" the
    training loader's, which its `**kw` passes on. On "dev" its `**kw` goes nowhere."""
    mod = data_module()

    def named(fn, skip: int = 0) -> set:
        ps = list(inspect.signature(fn).parameters.values())[skip:]
        return {p.name for p in ps if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)}

    out = named(mod.batches) - {"split", "cfg", "abilities", "batch", "seed"}
    if split == "train":
        out |= named(mod.LookaheadBatches.__init__) - {"self", "tilt", "other", "anchor", "split"}
    return out


class FromData:
    """The module's batches through `from_data`. `source` is the module's own iterable (a dev pass
    reports its `windows` and `counts` there)."""

    def __init__(self, source: Iterable[dict]):
        self.source = source

    def __iter__(self) -> Iterator[dict]:
        for batch in self.source:
            yield from_data(batch)

    def report(self) -> dict:
        def plain(x):
            if isinstance(x, (list, tuple)):
                return [plain(v) for v in x]
            return dict(x) if isinstance(x, Counter) else x

        return {k: plain(getattr(self.source, k)) for k in ("windows", "counts") if hasattr(self.source, k)}


def data_batches(split: str, cfg: dict, abilities: "str | None", batch: int, seed: int, *, runs: list[str],
                 stores: "str | None" = None, anchor_root: "str | None" = None, **kw) -> FromData:
    """The module's batches of `split` ("train": without end; "dev": one finite pass) for the
    teacher's config and the ability table the fit runs with. `kw` goes to the module's factory
    (`counts`, `workers`, `rule`, `join`, `other_keep`, ...); a keyword it does not take is
    refused (`data_keywords`)."""
    mod = data_module()
    unknown = sorted(set(kw) - data_keywords(split))
    if unknown:
        raise ValueError(f"{DATA_MODULE}.batches takes no loader argument {unknown} for split {split!r}; "
                         f"it takes {sorted(data_keywords(split))}")
    return FromData(mod.batches(split, cfg, abilities, batch, seed, runs=list(runs), stores=stores,
                                anchor_root=anchor_root, **kw))


def data_files_sha256() -> dict:
    """The sha256 of the data module's files, as imported (they are untracked while they are built)."""
    out: dict = {}
    try:
        mod = importlib.import_module(DATA_MODULE)
    except ModuleNotFoundError:
        return out
    here = Path(inspect.getfile(mod)).resolve().parent
    for name in DATA_FILES:
        if (here / name).exists():
            out[name] = sha256_file(here / name)
    return out


# ---------------------------------------------------------------- checkpoints


def sha256_file(path: "str | Path") -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def abilities_sha256(stem: str) -> dict:
    """The sha256 of the ability table's files (`<stem>.json` and `<stem>.safetensors`)."""
    stem = stem[: -len(".safetensors")] if stem.endswith(".safetensors") else stem
    return {suffix: sha256_file(stem + suffix) for suffix in (".json", ".safetensors") if Path(stem + suffix).exists()}


def git_state() -> dict:
    """The checkout's commit and its true state: every changed or untracked file, with the sha256
    of each one that is a file of code (at most 64 listed)."""
    try:
        head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
        lines = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=all"],
                               capture_output=True, text=True, check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return {"commit": None, "dirty": None}
    files: dict = {}
    for line in lines[:64]:
        rel = line[3:].split(" -> ")[-1]
        p = REPO / rel
        files[line] = sha256_file(p) if p.is_file() and p.suffix in (".py", ".java", ".yaml", ".json") else None
    return {"commit": head, "dirty": bool(lines), "changed": files, "changed_total": len(lines)}


def config_abilities(abilities: str) -> str:
    """The ability table's stem as a checkpoint's config names it: relative to the repository
    (`data/embeddings/<name>`, which the server resolves against its own checkout) when the stem
    sits in a `data/embeddings` directory, the stem as given otherwise."""
    p = Path(abilities)
    if p.parent.name == "embeddings" and p.parent.parent.name == "data":
        return f"data/embeddings/{p.name}"
    return str(abilities)


def checkpoint_config(tcfg: dict, abilities: str, provenance: dict) -> dict:
    """The teacher's configuration as the student's: the ability table the fit ran with, no
    allocation fit, and the fit's provenance."""
    cfg = {k: v for k, v in tcfg.items() if k != "alloc_fit"}
    cfg["abilities"] = config_abilities(abilities)
    cfg["lookahead_distill"] = provenance
    return cfg


def save_checkpoint(path: Path, student, step: int, tcfg: dict, abilities: str, provenance: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    torch.save({"step": step, "model": student.state_dict(),
                "config": checkpoint_config(tcfg, abilities, {**provenance, "step": step})}, tmp)
    tmp.replace(path)


# ---------------------------------------------------------------- batches without lookahead_data


class AnchorCollate:
    """`collate` for the `--stores` stream, with the contract's fold keys: `matchup` is the store's
    deck pair (the store's position times a million plus the pair's number) and `fold_dev` the
    scorer pilot's held-out rule. The stream carries no tilt."""

    def __init__(self, games_per_pair: int):
        self.games_per_pair = games_per_pair

    def __call__(self, examples: list[dict]) -> dict:
        out = collate_ids(examples)
        gpp = self.games_per_pair
        out["matchup"] = torch.tensor([s * 1_000_000 + g // gpp for s, g in zip(out["meta_store"], out["meta_g"])],
                                      dtype=torch.int64)
        out["fold_dev"] = torch.tensor([held_out(g, gpp) for g in out["meta_g"]], dtype=torch.bool)
        return {k: v for k, v in out.items() if isinstance(v, torch.Tensor)}


def store_batches(stores: str, cfg: dict, abilities: str, split: str, batch: int, seed: int, games_per_pair: int = 2,
                  max_games: "int | None" = None, workers: int = 8, shuffle_buffer: int = 16384) -> DataLoader:
    """The `--stores` stream as a loader of collated batches; `train` is shuffled and `dev` is the
    held-out pairs in a fixed order, one pass."""
    train = split == "train"
    ds: Any = StoreWindows(parse_stores(stores), cfg, abilities, "train" if train else "val", seed, games_per_pair,
                           max_games, shuffle=train, ids=True)
    if train:
        ds = Shuffled(ds, shuffle_buffer, seed)
    workers = workers if train else min(4, workers)
    return DataLoader(ds, batch_size=batch, collate_fn=AnchorCollate(games_per_pair), num_workers=workers,
                      persistent_workers=train and workers > 0, prefetch_factor=4 if workers else None)


def cycle(batches: Iterable[dict]) -> Iterator[dict]:
    """The batches again from the start each time they run out."""
    while True:
        n = 0
        for b in batches:
            n += 1
            yield b
        if n == 0:
            raise ValueError("the batch source is empty")


def synthetic_tilt(batches: Iterable[dict], share: float, seed: int) -> Iterator[dict]:
    """A made-up tilt over a stream of anchor batches, for smoke fits and tests before the
    searched games' loader exists. About `share` of the priority windows with three or more
    candidates become tilted. S is pass and each other candidate with probability 0.7. The value
    is a rule a net can learn, so a fit shows a held-out gain: 0.5, plus 0.15 for a land, minus
    0.15 for pass, plus noise of 0.03. `tilt_fired` and `tilt_floor` are coin flips. `game` is
    the batch's number and `dec_seq` the row's, for the placebo's key."""
    gen = torch.Generator().manual_seed(seed)
    for n, batch in enumerate(batches):
        cm = batch["cand_mask"]
        b, c = cm.shape
        on = (batch["task"] == TASKS["priority"]) & (cm.sum(1) >= 3) & (torch.rand(b, generator=gen) < share)
        s = cm & (torch.rand(b, c, generator=gen) < 0.7)
        s[:, 0] = True
        on = on & (s.sum(1) >= 2)
        s = s & on.unsqueeze(1)
        q = 0.5 + 0.15 * (batch["cand_kind"] == 0).float() + 0.03 * torch.randn(b, c, generator=gen)
        q[:, 0] -= 0.15
        out = dict(batch)
        out["tilt_on"], out["tilt_s"] = on, s
        out["tilt_q"] = q.masked_fill(~s, float("nan"))
        out["tilt_fired"] = on & (torch.rand(b, generator=gen) < 0.1)
        out["tilt_floor"] = on & (torch.rand(b, generator=gen) < 0.1)
        out.setdefault("game", torch.full((b,), n, dtype=torch.int64))
        out.setdefault("dec_seq", torch.arange(b, dtype=torch.int64))
        if "matchup" not in out:
            out["matchup"] = torch.arange(b, dtype=torch.int64) % 16
        if "fold_dev" not in out:
            out["fold_dev"] = torch.ones(b, dtype=torch.bool)
        yield out


def synthetic_attach_tilt(batch: dict, teacher_lp: torch.Tensor, temperature: float) -> dict:
    """The plan's target from `tilt_q`, for the synthetic tilt alone: the teacher's distribution
    outside S, and inside S its mass on S redistributed in proportion to p times exp(Q / T)."""
    s = batch["tilt_s"]
    lp = teacher_lp.double()
    p = lp.exp()
    mass = (p * s).sum(-1, keepdim=True)
    inside = torch.softmax((lp + torch.nan_to_num(batch["tilt_q"].double()) / temperature)
                           .masked_fill(~s, -math.inf), -1)
    batch["tilt_y"] = torch.where(s, mass * torch.nan_to_num(inside), p).float()
    return batch


# ---------------------------------------------------------------- the fit


def identity_guard(t_out: dict, s_out: dict, batch: dict, attached: bool) -> dict:
    """A fit's first batch, before its first step, with a student that is the teacher's copy. With
    the tilt masked off, every output of the two nets is bitwise equal and the anchor's gradient
    at the logits is exactly zero. With the tilt on, the gradient at every logit but the tilted
    windows' members of S is exactly zero: untilted windows' choice logits, the tilted windows'
    candidates outside S, and every other head. Raises RuntimeError otherwise; returns the
    figures."""
    differ = [k for k, v in t_out.items() if isinstance(v, torch.Tensor) and v.is_floating_point()
              and not torch.equal(v.detach(), s_out[k].detach())]
    if differ:
        raise RuntimeError(f"the identity does not hold at step zero: the student's outputs differ from the "
                           f"teacher's in {differ} (lookahead_distill.same_path)")
    off = dict(batch)
    if "tilt_on" in off:
        off["tilt_on"] = torch.zeros_like(off["tilt_on"])
    _, st = lookahead_loss(t_out, s_out, off, exact=True, need_tilt_y=False)
    if st["gnorm_anchor"][0] != 0.0 or st["loss"][0] != 0.0:
        raise RuntimeError(f"the identity does not hold at step zero: with the tilt off the anchor's gradient "
                           f"norm is {st['gnorm_anchor'][0]!r} and the divergence {st['loss'][0]!r}")
    out: dict = {"outputs_equal": True, "gnorm_anchor_tilt_off": 0.0}
    if not (_tilted(batch) and attached):
        return out
    objective, st = lookahead_loss(t_out, s_out, batch, exact=True, need_tilt_y=True)
    heads = [k for k, v in s_out.items() if isinstance(v, torch.Tensor) and v.requires_grad]
    got = torch.autograd.grad(objective, [s_out[k] for k in heads], retain_graph=True, allow_unused=True)
    on = batch["tilt_on"].bool()
    s = batch["tilt_s"].bool() if "tilt_s" in batch else None
    bad: dict = {}
    in_s_max = 0.0
    for k, g in zip(heads, got):
        if g is None:
            continue
        if k == "policy_logits":
            gd = g.detach().double()
            if bool(gd[~on].any()):
                bad["policy_logits:untilted"] = float(gd[~on].abs().max())
            if s is not None:
                outside = gd.masked_fill(~on.unsqueeze(-1) | s, 0.0)
                if bool(outside.any()):
                    bad["policy_logits:tilted_outside_s"] = float(outside.abs().max())
                in_s_max = float(gd.masked_fill(~(on.unsqueeze(-1) & s), 0.0).abs().max())
        elif bool(g.any()):
            bad[k] = float(g.detach().double().abs().max())
    if bad:
        raise RuntimeError(f"with the tilt on at step zero the gradient is not zero where the tilt asks "
                           f"nothing: {bad}")
    out.update({"gnorm_anchor_tilt_on": st["gnorm_anchor"][0], "gnorm_tilt": st["gnorm_tilt"][0],
                "tilt_grad_max_in_s": in_s_max, "outside_s_checked": s is not None})
    return out


def fit(teacher, student, batches: Iterable[dict], out_dir: Path, tcfg: dict, abilities: str, *, steps: int,
        lr: float, warmup: int = 150, save_every: int = 500, clip: float = 1.0, temperature: "float | None" = None,
        precision: str = "bf16", device: str = "cuda", provenance: "dict | None" = None,
        attach: "Callable | None" = None, log_every: int = 50, exact: bool = True, save: bool = True,
        placebo_seed: "int | None" = None, check_identity: bool = True) -> dict:
    """Runs `steps` optimizer steps over `batches` (collated, on the CPU; an iterator that ends
    early ends the fit) and returns {"step", "windows", "tilted", "steps_per_s", "nonfinite",
    "trainable", "identity"}. A step whose loss or gradient norm is not finite is skipped, its
    gradients zeroed, and counted; more than 20 stop the fit. `placebo_seed` makes the fit a
    placebo (`permute_in_s` before the target). `check_identity` runs `identity_guard` on the first
    batch. `exact=False` trains on the ordinary differentiable divergence; it exists for the
    identity test's measure of what the exact form removes."""
    frozen = freeze(student, tcfg)
    same_path(teacher, student)
    params = [p for p in student.parameters() if p.requires_grad]
    n_train = sum(p.numel() for p in params)
    n_all = sum(p.numel() for p in student.parameters())
    print(f"[lookahead] {n_train / 1e6:.2f}M of {n_all / 1e6:.2f}M parameters trainable, {len(frozen)} tensors "
          f"frozen; precision {precision}, T {temperature}, lr {lr}"
          f"{'' if placebo_seed is None else f', placebo seed {placebo_seed}'} -> {out_dir}", flush=True)
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    out_dir.mkdir(parents=True, exist_ok=True)
    prov = {**(provenance or {}), "lr": lr, "warmup": warmup, "steps": steps, "clip": clip,
            "temperature": temperature, "precision": precision, "frozen": frozen, "exact": exact,
            "placebo_seed": placebo_seed, "no_carry": True, "trainable_parameters": n_train}

    def lr_at(step: int) -> float:
        return lr * min(1.0, (step + 1) / warmup) if warmup > 0 else lr

    def save_at(step: int) -> None:
        if save:
            save_checkpoint(out_dir / f"step-{step}.pt", student, step, tcfg, abilities, prov)

    def skipped(why: str) -> None:
        nonlocal nonfinite
        nonfinite += 1
        opt.zero_grad(set_to_none=True)
        print(f"[lookahead] step {step}: non-finite {why}, step skipped ({nonfinite} so far)", flush=True)
        if nonfinite > 20:
            raise RuntimeError("more than 20 non-finite steps")

    save_at(0)
    step = seen = tilted = nonfinite = 0
    acc: dict = {}
    gnorms: list[float] = []
    guard: "dict | None" = None
    t0 = t_group = time.time()
    step_group = 0
    with open(out_dir / "metrics.jsonl", "w") as metrics:
        for batch in batches:
            if step >= steps:
                break
            for group in opt.param_groups:
                group["lr"] = lr_at(step)
            if placebo_seed is not None:
                batch = permute_in_s(batch, placebo_seed)
            batch = to_device(batch, device)
            t_out, s_out = forward_pair(teacher, student, batch, device, precision)
            batch, attached = _attach(batch, t_out, attach, temperature)
            if _tilted(batch) and not attached:
                raise ValueError("a batch with tilted windows needs a target: a temperature and an attach function "
                                 "(lookahead_data.attach_tilt) to fill tilt_y, or a tilt_y of the caller's")
            if guard is None and check_identity:
                guard = identity_guard(t_out, s_out, batch, attached)
                print(f"[lookahead] identity at step zero: {json.dumps(guard)}", flush=True)
            objective, stats = lookahead_loss(t_out, s_out, batch, exact=exact, need_tilt_y=attached)
            if not math.isfinite(stats["loss"][0]) or not bool(torch.isfinite(objective)):
                skipped("loss")
                continue
            opt.zero_grad(set_to_none=True)
            objective.backward()
            gnorm = float(torch.nn.utils.clip_grad_norm_(params, clip if clip > 0 else math.inf))
            if not math.isfinite(gnorm):
                skipped("gradient")
                continue
            gnorms.append(gnorm)
            opt.step()
            merge_stats(acc, stats)
            seen += batch["task"].shape[0]
            tilted += int(stats.get("tilt_teacher", (0.0, 0.0, 0.0))[1])
            step += 1

            if step % log_every == 0 or step == steps:
                s = summarize(acc)
                acc = {}
                # the rate of this group of steps alone: the first group carries the loader's start
                now = time.time()
                rate = (step - step_group) / max(now - t_group, 1e-9)
                t_group, step_group = now, step
                row = {"step": step, "lr": lr_at(step - 1), "loss": s["loss"]["kl"],
                       "loss_tilted": s.get("win_tilt", {}).get("kl"),
                       "loss_anchored": s.get("win_anchor", {}).get("kl"),
                       "grad_norm": sum(gnorms) / len(gnorms), "grad_norm_max": max(gnorms),
                       "windows": seen, "tilted_windows": tilted, "nonfinite": nonfinite,
                       "steps_per_s": round(rate, 3), "factors": s}
                gnorms = []
                metrics.write(json.dumps(row) + "\n")
                metrics.flush()
                tl, an = row["loss_tilted"], row["loss_anchored"]
                print(f"[lookahead] step {step}: loss {row['loss']:.5f} (tilted {'-' if tl is None else f'{tl:.5f}'}, "
                      f"anchored {'-' if an is None else f'{an:.6f}'}) choose {s.get('choose', {}).get('kl', 0.0):.6f} "
                      f"grad {row['grad_norm']:.4f} tilted windows {tilted} ({rate:.2f} step/s)", flush=True)
            if step % save_every == 0 or step == steps:
                save_at(step)
    return {"step": step, "windows": seen, "tilted": tilted, "nonfinite": nonfinite, "trainable": n_train,
            "identity": guard, "steps_per_s": step / max(time.time() - t0, 1e-9)}


# ---------------------------------------------------------------- the evaluator


@dataclass
class Limits:
    """The starting limits of the plan, calibrated in Phase 0 and then frozen. `choose` and
    `factor` are nats of forward divergence from the teacher on anchored windows; `void` is the
    rise in mean probability on void candidates (`tilt_void`: void on both rolls for a reason
    other than the option's identity); `pass_points` bounds the movement of pass probability on
    anchored windows, in points of probability, read in each direction (the checked reading: the
    mean over windows of each window's movement toward pass, and away from it). The mean signed
    shift is reported beside it against the same figure and is not checked."""

    choose: float = 0.010
    factor: float = 0.025
    void: float = 0.001
    pass_points: float = 1.0


# the populations the evaluator reads every limit and divergence on besides the pooled one: each
# stream of `lookahead_data` (the `stream` key) and the anchor stores' held-out slice
# (`anchor_holdout`, a part of the anchor stream). The pooled figures are the ones checked.
STREAM_GROUPS = ("tilt", "other", "anchor", "anchor_holdout")
STREAM_IDS = {"tilt": 0, "other": 1, "anchor": 2}


def clustered_ratio(y, n, clusters) -> dict:
    """sum(y) / sum(n) with the standard error of a ratio over clusters
    (scorer_drift.ratio's form: sqrt(g / (g - 1) * sum_c (y_c - mean * n_c)^2) / sum(n)). `se` is
    None with fewer than two clusters. `units` is the number of entries with n > 0."""
    yv = np.asarray(y, dtype=np.float64)
    nv = np.asarray(n, dtype=np.float64)
    total = float(nv.sum())
    if yv.shape[0] == 0 or total == 0:
        return {"mean": None, "se": None, "n": 0, "units": 0, "clusters": 0}
    mean = float(yv.sum()) / total
    _, inv = np.unique(np.asarray(clusters), return_inverse=True)
    g = int(inv.max()) + 1
    ys = np.bincount(inv, weights=yv, minlength=g)
    ns = np.bincount(inv, weights=nv, minlength=g)
    se = math.sqrt(g / (g - 1) * float(((ys - mean * ns) ** 2).sum())) / total if g > 1 else None
    return {"mean": mean, "se": se, "n": int(round(total)), "units": int((nv > 0).sum()), "clusters": g}


def clustered_mean(values, clusters) -> dict:
    """The mean of `values` with the standard error of a ratio over clusters (`clustered_ratio`
    with one unit an entry). `se` is None with fewer than two clusters."""
    r = clustered_ratio(values, np.ones(len(values)), clusters)
    return {"mean": r["mean"], "se": r["se"], "n": r["n"], "clusters": r["clusters"]}


def by_cluster(values: Any, clusters: Any, weights: Any = None) -> list:
    """[cluster, sum, n] for each cluster, in the clusters' order: two checkpoints read on one fold
    pair on these (`paired_difference`). n is the count of entries, or the sum of `weights`."""
    values = np.asarray(values, dtype=np.float64)
    if values.shape[0] == 0:
        return []
    keys, inv = np.unique(np.asarray(clusters), return_inverse=True)
    sums = np.bincount(inv, weights=values, minlength=keys.shape[0])
    if weights is None:
        return [[int(k), float(s), int(c)] for k, s, c in zip(keys, sums, np.bincount(inv, minlength=keys.shape[0]))]
    ns = np.bincount(inv, weights=np.asarray(weights, dtype=np.float64), minlength=keys.shape[0])
    return [[int(k), float(s), float(c)] for k, s, c in zip(keys, sums, ns)]


def paired_difference(a: list, b: list) -> dict:
    """A's ratio minus B's, from their per-matchup sums ([matchup, sum, n], `by_cluster`) on one
    population, with the error clustered by matchup in the linearised form
    sqrt(g / (g - 1) * sum_c d_c^2), d_c = (yA_c - mA nA_c) / NA - (yB_c - mB nB_c) / NB. When the
    two read the same choices in every matchup (`same_choices`), it is `clustered_ratio` on
    yA - yB."""
    ta = {int(m): (float(y), float(n)) for m, y, n in a}
    tb = {int(m): (float(y), float(n)) for m, y, n in b}
    keys = sorted(set(ta) | set(tb))
    ya, na = (np.array([ta.get(k, (0.0, 0.0))[i] for k in keys], dtype=np.float64) for i in (0, 1))
    yb, nb = (np.array([tb.get(k, (0.0, 0.0))[i] for k in keys], dtype=np.float64) for i in (0, 1))
    if not keys or na.sum() == 0 or nb.sum() == 0:
        return {"a": None, "b": None, "diff": None, "se": None, "clusters": len(keys), "same_choices": None}
    ma, mb = float(ya.sum() / na.sum()), float(yb.sum() / nb.sum())
    d = (ya - ma * na) / na.sum() - (yb - mb * nb) / nb.sum()
    g = len(keys)
    se = math.sqrt(g / (g - 1) * float((d ** 2).sum())) if g > 1 else None
    return {"a": ma, "b": mb, "diff": ma - mb, "se": se, "clusters": g, "same_choices": bool(np.array_equal(na, nb))}


def top_in_s(logits: torch.Tensor, s: torch.Tensor) -> torch.Tensor:
    """Each row's top candidate among those in S."""
    return logits.double().masked_fill(~s, -math.inf).argmax(-1)


def _g_summary(dq: np.ndarray, changed: np.ndarray, matchup: np.ndarray, keep: "np.ndarray | None" = None) -> dict:
    if keep is not None:
        dq, changed, matchup = dq[keep], changed[keep], matchup[keep]
    out: dict = {"G": clustered_mean(dq, matchup)}
    n = dq.shape[0]
    if n:
        out.update({
            "changed": float(changed.mean()), "gain": float((changed & (dq > 0)).mean()),
            "loss": float((changed & (dq < 0)).mean()), "tie": float((changed & (dq == 0)).mean()),
            "G_where_changed": float(dq[changed].mean()) if changed.any() else None,
        })
    return out


PASS_CHECKED = ("toward_pass and away_from_pass, each against the limit: the mean over windows of each window's "
                "movement in that direction (a window counts in both, at zero where it did not move); the mean "
                "signed shift is reported and not checked")


def _pass_summary(d: np.ndarray, matchup: np.ndarray, sums: bool = False) -> dict:
    """Pass-probability movement in points, both readings: the mean signed shift (`mean`), and the
    mean movement toward pass and away from it (each window counts in both, at zero in the
    direction it did not move), which is the reading the limit checks. `sums` adds each reading's
    per-matchup sums."""
    pts = 100.0 * d
    toward, away = np.maximum(pts, 0.0), np.maximum(-pts, 0.0)
    out: dict = {"checked": PASS_CHECKED, "mean": clustered_mean(pts, matchup),
                 "toward_pass": clustered_mean(toward, matchup), "away_from_pass": clustered_mean(away, matchup)}
    if sums:
        for key, v in (("mean", pts), ("toward_pass", toward), ("away_from_pass", away)):
            out[key]["by_matchup"] = by_cluster(v, matchup)
    return out


def check_limits(result: dict, limits: Limits, served: "tuple[str, ...]" = ANCHORED, checked: bool = True) -> list[dict]:
    """Each limit against its value, with its evidence: the windows and real choices it is read on,
    its error clustered by matchup, and its per-matchup sums when the result carries them
    (`by_matchup`, which `compare` pairs on). A served factor with no real choice in the
    population has no row (it is listed as unexercised), and a limit without its population has
    none (`unavailable_limits`). `checked` says whether a row enters `inside_limits`: the pooled
    rows do, except the pass limit's mean signed shift, which is reported beside the per-direction
    reading; `checked=False` (each stream's rows) marks every row as read and not checked."""
    rows = []

    def row(name: str, r: dict, limit: float, n_key: str = "n", value_ok=None, check: bool = True) -> None:
        if r.get("mean") is None:
            return
        out = {"name": name, "value": r["mean"], "se": r.get("se"), "limit": limit,
               "windows": r.get("units", r.get("n")), "choices": r.get(n_key), "clusters": r.get("clusters"),
               "ok": bool((r["mean"] if value_ok is None else value_ok(r["mean"])) <= limit),
               "checked": checked and check}
        if r.get("by_matchup") is not None:
            out["by_matchup"] = r["by_matchup"]
        rows.append(out)

    for name in served:
        f = result["factors"].get(name)
        if f is not None:
            row(f"divergence:{name}", {"mean": f["kl"], "se": f["se"], "units": f["windows"], "n": f["n"],
                                       "clusters": f["clusters"], "by_matchup": f.get("by_matchup")},
                limits.choose if name == "choose" else limits.factor)
    if result["void"]["basis"] == "tilt_void":
        row("void_mass_rise", result["void"]["rise"], limits.void)
    pa = result["pass_anchored"]
    row("pass_toward", pa["toward_pass"], limits.pass_points)
    row("pass_away", pa["away_from_pass"], limits.pass_points)
    row("pass_mean_shift", pa["mean"], limits.pass_points, value_ok=abs, check=False)
    return rows


def unavailable_limits(result: dict) -> dict:
    """The limits with nothing to be read on, each with why: the void limit without `tilt_void` on
    every tilted batch or without a tilted window, the pass limit without an anchored priority
    window that carries a choice."""
    out: dict = {}
    void = result["void"]
    if void["basis"] != "tilt_void":
        out["void_mass_rise"] = void.get("why", "the batches carry no tilt_void")
    elif (void.get("rise") or {}).get("mean") is None:
        out["void_mass_rise"] = "no tilted window to read it on"
    if result["pass_anchored"]["toward_pass"]["mean"] is None:
        why = "no anchored priority window with a choice"
        out["pass_toward"] = out["pass_away"] = why
    return out


def _void_basis(batches: dict, key: str) -> "tuple[bool, str | None]":
    if batches["with"] > 0 and batches["without"] == 0:
        return True, None
    if batches["with"] == 0 and batches["without"] == 0:
        return False, "no tilted window to read it on"
    if batches["with"] == 0:
        return False, f"no batch with tilted windows carries {key}"
    return False, f"{key} on {batches['with']} of {batches['with'] + batches['without']} batches with tilted windows"


@torch.no_grad()
def evaluate(teacher, student, batches: Iterable[dict], device: str, *, precision: str = "bf16",
             limits: "Limits | None" = None, attach: "Callable | None" = None, temperature: "float | None" = None,
             permutation_seed: "int | None" = 0, max_batches: int = 0,
             served: "tuple[str, ...] | None" = None) -> dict:
    """A student against the frozen teacher on a fixed population of windows. It needs no
    temperature: G and the limits do not depend on one. With a temperature and an attach function
    the tilted factor's divergence from its target is read too; a batch that carries its caller's
    `tilt_y` is read with it.

    The population is the windows of `batches` marked `fold_dev` or `anchor_holdout`; a batch
    without either key counts whole. A cluster is a `matchup`; without the key every window is
    its own cluster. A priority window with `choice_on` false has no choice factor and is left out
    of `choose` and of pass movement; its other factors are read.

    On tilted windows (`tilt_on`, a real priority choice, two or more open candidates in S):
      G                 the mean over windows of `tilt_q` at the student's top candidate in S minus
                        `tilt_q` at the teacher's top candidate in S, in `tilt_q`'s units, with a
                        standard error clustered by matchup; `by_fired` and `by_floor` split it;
                        `G_by_matchup` is [matchup, sum, n] for a paired comparison (`compare`)
      changed           the share whose top candidate in S changed; `gain`, `loss` and `tie` split
                        that share by the sign of the window's difference
      top_in_s          each net's share of windows whose overall top candidate is in S, and G on
                        the windows where both are (the windows greedy play realises)
      mass_on_s         each net's mean probability on S, and the student's minus the teacher's
      void              each net's mean probability on `tilt_void` candidates (void on both rolls
                        for a reason other than the option's identity) and the rise, which the
                        void limit reads; without that key on every tilted batch the limit is
                        unavailable, never read on a stand-in. `identity_void` is the same on
                        `tilt_idvoid` candidates (void by identity), without a verdict
      outside_s         each net's mean probability on open candidates outside S, without a verdict
      permutation_check G with each window's values permuted within S at scoring time
                        (`permute_in_s`, `permutation_seed`): zero in expectation for any student,
                        a sanity check of the arithmetic and not a placebo; no verdict
    On anchored priority windows (no tilt, a real choice, `choice_on`):
      pass_anchored     the student's pass probability minus the teacher's, in points, both
                        readings: the mean signed shift, and the mean movement toward pass and away
                        from it, which the limit checks (`checked` names the reading)
    On every priority window: `closed_mass`, the student's probability on candidates closed to the
    teacher (zero unless the two nets were given different masks).
    `factors` is every factor's divergence a real choice with its agreement, its real choices
    (`n`), its windows and its error clustered by matchup; `readouts` the stats that are not a
    divergence. `served` (default every factor) are the factors the limits read; one without a
    real choice is `unexercised`. `limits` holds each limit's value, evidence and verdict, and
    `checked`: whether it enters `inside_limits`. `by_stream` reads every limit and divergence
    again on each stream (`stream`: tilt, other, anchor) and on the anchor hold-out
    (`anchor_holdout`), beside the pooled figures, which are the ones checked.

    `inside_limits` fails closed: it is true only with development windows, a tilted window, every
    limit available, every served factor exercised and every checked limit met. Each failing case
    is named in `inside_limits_why_not`."""
    limits = limits or Limits()
    served = tuple(served) if served is not None else ANCHORED
    same_path(teacher, student)
    acc: dict = {}
    fac: dict[str, list] = {}
    cols: dict[str, list] = {k: [] for k in (
        "dq", "changed", "tm", "ts", "th", "fired", "floor", "ms_t", "ms_s", "void_t", "void_s", "idv_t", "idv_s",
        "out_t", "out_s", "dq_pm", "dpass_t", "dpass_a", "am", "as", "ah", "ttop", "stop")}
    n_windows = n_tilt_dropped = n_choice_off = 0
    n_group: Counter = Counter()
    closed_sum, closed_max, n_prio = 0.0, 0.0, 0
    void_batches = {"with": 0, "without": 0}
    idvoid_batches = {"with": 0, "without": 0}
    has_stream = has_holdout = False
    perm_basis = None
    next_cluster = 0
    for i, batch in enumerate(batches):
        if max_batches and i >= max_batches:
            break
        q_perm = None
        if permutation_seed is not None and _tilted(batch) and "tilt_q" in batch:
            if "game" in batch and "dec_seq" in batch:
                q_perm = permute_in_s({k: batch[k] for k in ("tilt_on", "tilt_s", "tilt_q", "game", "dec_seq")},
                                      permutation_seed)["tilt_q"]
                perm_basis = f"values permuted within S by window, seed {permutation_seed}"
            else:
                perm_basis = "unavailable: the batches carry no game and dec_seq"
        batch = to_device(batch, device)
        b = batch["task"].shape[0]
        if "fold_dev" in batch or "anchor_holdout" in batch:
            keep = torch.zeros(b, dtype=torch.bool, device=device)
            for k in ("fold_dev", "anchor_holdout"):
                if k in batch:
                    keep = keep | batch[k].bool()
        else:
            keep = torch.ones(b, dtype=torch.bool, device=device)
        if not bool(keep.any()):
            continue
        t_out, s_out = forward_pair(teacher, student, batch, device, precision)
        batch, attached = _attach(batch, t_out, attach, temperature)
        if q_perm is not None:
            batch["tilt_q_perm"] = q_perm.to(device)
        if "matchup" not in batch:
            batch["matchup"] = torch.arange(next_cluster, next_cluster + b, device=device)
            next_cluster += b
        has_stream |= "stream" in batch
        has_holdout |= "anchor_holdout" in batch
        if "stream" not in batch:
            batch["stream"] = torch.full((b,), -1, dtype=torch.int64, device=device)
        if "anchor_holdout" not in batch:
            batch["anchor_holdout"] = torch.zeros(b, dtype=torch.bool, device=device)

        def rows(d: dict) -> dict:
            return {k: v[keep] if isinstance(v, torch.Tensor) and v.ndim and v.shape[0] == b else v
                    for k, v in d.items()}

        batch, t_out, s_out = rows(batch), rows(t_out), rows(s_out)
        n_windows += int(keep.sum())
        st_all, ho_all = batch["stream"].cpu().numpy(), batch["anchor_holdout"].bool().cpu().numpy()
        for g, m in _group_masks(st_all, ho_all).items():
            n_group[g] += int(m.sum())
        per_window: dict = {}
        merge_stats(acc, lookahead_loss(t_out, s_out, batch, need_tilt_y=attached, per_window=per_window)[1])
        m_all = batch["matchup"].cpu().numpy()
        for name, (kl_w, n_w) in per_window.items():
            nz = (n_w > 0).cpu().numpy()
            if nz.any():
                fac.setdefault(name, []).append((kl_w.cpu().numpy()[nz], n_w.cpu().numpy()[nz], m_all[nz],
                                                 st_all[nz], ho_all[nz]))

        t_lg, s_lg = t_out["policy_logits"].double(), s_out["policy_logits"].double()
        is_open = t_lg > _OPEN
        prio = batch["task"] == TASKS["priority"]
        real = prio & (is_open.sum(-1) > 1)
        choice_on = batch["choice_on"].bool() if "choice_on" in batch else torch.ones_like(prio)
        n_choice_off += int((prio & ~choice_on).sum())
        pt, ps = torch.softmax(t_lg, -1), torch.softmax(s_lg, -1)
        closed = ps.masked_fill(is_open, 0.0).sum(-1)[prio]
        n_prio += int(prio.sum())
        if closed.numel():
            closed_sum += float(closed.sum())
            closed_max = max(closed_max, float(closed.max()))
        dpass = ps[:, 0] - pt[:, 0]
        tilt_on = batch["tilt_on"].bool() if "tilt_on" in batch else torch.zeros_like(prio)
        anch = real & ~tilt_on & choice_on
        cols["dpass_a"].append(dpass[anch].cpu())
        cols["am"].append(batch["matchup"][anch].cpu())
        cols["as"].append(batch["stream"][anch].cpu())
        cols["ah"].append(batch["anchor_holdout"].bool()[anch].cpu())
        if not bool(tilt_on.any()):
            continue
        s_mask = batch["tilt_s"].bool() & is_open
        on = real & tilt_on & (s_mask.sum(-1) >= 2)
        n_tilt_dropped += int((tilt_on & ~on).sum())
        q = batch["tilt_q"].double()
        top_t, top_s = top_in_s(t_lg, s_mask), top_in_s(s_lg, s_mask)

        def gain(values: torch.Tensor) -> torch.Tensor:
            return (values.gather(1, top_s.unsqueeze(1)) - values.gather(1, top_t.unsqueeze(1))).squeeze(1)

        cols["dq"].append(gain(q)[on].cpu())
        cols["changed"].append((top_s != top_t)[on].cpu())
        cols["tm"].append(batch["matchup"][on].cpu())
        cols["ts"].append(batch["stream"][on].cpu())
        cols["th"].append(batch["anchor_holdout"].bool()[on].cpu())
        for key, name in (("fired", "tilt_fired"), ("floor", "tilt_floor")):
            flag = batch[name].bool() if name in batch else torch.zeros_like(on)
            cols[key].append(flag[on].cpu())
        cols["ttop"].append(s_mask.gather(1, t_lg.argmax(-1, keepdim=True)).squeeze(1)[on].cpu())
        cols["stop"].append(s_mask.gather(1, s_lg.argmax(-1, keepdim=True)).squeeze(1)[on].cpu())
        cols["ms_t"].append((pt * s_mask).sum(-1)[on].cpu())
        cols["ms_s"].append((ps * s_mask).sum(-1)[on].cpu())
        outside = is_open & ~s_mask
        cols["out_t"].append((pt * outside).sum(-1)[on].cpu())
        cols["out_s"].append((ps * outside).sum(-1)[on].cpu())
        for key, tally, (ct, cs) in (("tilt_void", void_batches, ("void_t", "void_s")),
                                     ("tilt_idvoid", idvoid_batches, ("idv_t", "idv_s"))):
            if key in batch:
                mask = batch[key].bool() & is_open
                tally["with"] += 1
                cols[ct].append((pt * mask).sum(-1)[on].cpu())
                cols[cs].append((ps * mask).sum(-1)[on].cpu())
            else:
                tally["without"] += 1
        cols["dpass_t"].append(dpass[on].cpu())
        if "tilt_q_perm" in batch:
            cols["dq_pm"].append(gain(batch["tilt_q_perm"].double())[on].cpu())

    def col(k: str, dtype: Any = np.float64) -> np.ndarray:
        return torch.cat(cols[k]).numpy().astype(dtype) if cols[k] else np.zeros(0, dtype=dtype)

    dq, changed, tm = col("dq"), col("changed", bool), col("tm", np.int64)
    fired, floor = col("fired", bool), col("floor", bool)
    ttop, stop = col("ttop", bool), col("stop", bool)
    out: dict = {"windows": n_windows, "tilted_windows": int(dq.shape[0]),
                 "tilted_without_two_in_s": n_tilt_dropped, "priority_choice_off": n_choice_off,
                 "precision": precision, "temperature": temperature}
    both = ttop & stop
    out["tilted"] = {
        **_g_summary(dq, changed, tm),
        "G_by_matchup": by_cluster(dq, tm),
        "by_fired": {"fired": _g_summary(dq, changed, tm, fired), "not_fired": _g_summary(dq, changed, tm, ~fired)},
        "by_floor": {"floor": _g_summary(dq, changed, tm, floor), "not_floor": _g_summary(dq, changed, tm, ~floor)},
        "top_in_s": {"teacher_share": clustered_mean(ttop.astype(np.float64), tm),
                     "student_share": clustered_mean(stop.astype(np.float64), tm),
                     "both_share": clustered_mean(both.astype(np.float64), tm),
                     **_g_summary(dq, changed, tm, both), "G_by_matchup": by_cluster(dq[both], tm[both])},
        "mass_on_s": {"teacher": clustered_mean(col("ms_t"), tm), "student": clustered_mean(col("ms_s"), tm),
                      "rise": clustered_mean(col("ms_s") - col("ms_t"), tm)},
        "pass": _pass_summary(col("dpass_t"), tm),
    }
    dq_pm = col("dq_pm")
    out["permutation_check"] = {
        "basis": perm_basis, "verdict": None,
        "note": "a sanity check: zero in expectation for any student; the placebo is a fit (--placebo-seed)",
        "G": clustered_mean(dq_pm, tm) if dq_pm.shape[0] == dq.shape[0] and dq.shape[0] else None}
    void_ok, void_why = _void_basis(void_batches, "tilt_void")
    idv_ok, idv_why = _void_basis(idvoid_batches, "tilt_idvoid")
    void_rise = col("void_s") - col("void_t") if void_ok else None
    idv_rise = col("idv_s") - col("idv_t") if idv_ok else None
    out["void"] = {"basis": "tilt_void" if void_ok else "unavailable", "batches": void_batches}
    if void_rise is not None:
        out["void"].update({"teacher": clustered_mean(col("void_t"), tm), "student": clustered_mean(col("void_s"), tm),
                            "rise": {**clustered_mean(void_rise, tm), "by_matchup": by_cluster(void_rise, tm)}})
    else:
        out["void"]["why"] = void_why
    out["void"]["identity_void"] = {"basis": "tilt_idvoid" if idv_ok else "unavailable", "verdict": None,
                                    "batches": idvoid_batches}
    if idv_ok:
        out["void"]["identity_void"].update({"teacher": clustered_mean(col("idv_t"), tm),
                                             "student": clustered_mean(col("idv_s"), tm),
                                             "rise": clustered_mean(idv_rise, tm)})
    else:
        out["void"]["identity_void"]["why"] = idv_why
    out["outside_s"] = {"verdict": None, "teacher": clustered_mean(col("out_t"), tm),
                        "student": clustered_mean(col("out_s"), tm),
                        "rise": clustered_mean(col("out_s") - col("out_t"), tm)}
    dpass_a, am = col("dpass_a"), col("am", np.int64)
    out["pass_anchored"] = _pass_summary(dpass_a, am, sums=True)
    out["closed_mass"] = {"mean": closed_sum / n_prio if n_prio else None, "max": closed_max, "n": n_prio}
    summary = summarize(acc)
    parts = {name: tuple(np.concatenate([p[j] for p in ps_]) for j in range(5)) for name, ps_ in fac.items()}
    factors: dict = {}
    for name, f in summary.items():
        if name not in DIVERGENCES:
            continue
        y, n, m = parts[name][:3] if name in parts else ([], [], [])
        cr = clustered_ratio(y, n, m)
        factors[name] = {**f, "se": cr["se"], "windows": cr["units"], "clusters": cr["clusters"],
                         "by_matchup": by_cluster(y, m, n) if name in parts else []}
    out["factors"] = factors
    out["readouts"] = {name: {"mean": a / n, "n": int(n)} for name, (a, n, _) in sorted(acc.items())
                       if name in NOT_DIVERGENCES and n > 0}
    out["served"] = list(served)
    out["unexercised"] = [name for name in served if name not in factors]
    out["not_served"] = [name for name in ANCHORED if name not in served]
    out["limits"] = check_limits(out, limits, served)
    for f in factors.values():
        f.pop("by_matchup", None)  # the limit rows carry them
    out["x_factor"] = factors.get("x", {"kl": None, "se": None, "n": 0, "windows": 0, "clusters": 0})
    unavailable = unavailable_limits(out)
    out["limits_unavailable"] = sorted(unavailable)
    out["limit_values"] = asdict(limits)

    ts, th = col("ts", np.int64), col("th", bool)
    a_s, a_h = col("as", np.int64), col("ah", bool)
    by_stream: dict[str, Any] = {"note": "every limit and divergence read again on each stream and on the anchor "
                                         "hold-out, beside the pooled figures; the pooled figures are the ones checked"}
    out["by_stream"] = by_stream
    groups_f = {name: _group_masks(p[3], p[4]) for name, p in parts.items()}
    groups_t, groups_a = _group_masks(ts, th), _group_masks(a_s, a_h)
    for g in STREAM_GROUPS:
        sub: dict = {"windows": n_group[g]}
        if not (has_holdout if g == "anchor_holdout" else has_stream):
            sub["basis"] = f"unavailable: the batches carry no {'anchor_holdout' if g == 'anchor_holdout' else 'stream'}"
        sub_f: dict = {}
        for name, p in parts.items():
            if name not in DIVERGENCES:
                continue
            m = groups_f[name][g]
            cr = clustered_ratio(p[0][m], p[1][m], p[2][m])
            if cr["n"]:
                sub_f[name] = {"kl": cr["mean"], "se": cr["se"], "n": cr["n"], "windows": cr["units"],
                               "clusters": cr["clusters"]}
        sub["factors"] = sub_f
        mt, ma = groups_t[g], groups_a[g]
        sub["tilted_windows"] = int(mt.sum())
        sub["void"] = {"basis": out["void"]["basis"]}
        if void_ok and void_rise is not None:
            sub["void"]["rise"] = clustered_mean(void_rise[mt], tm[mt])
        if idv_ok and idv_rise is not None:
            sub["void"]["identity_void_rise"] = clustered_mean(idv_rise[mt], tm[mt])
        sub["pass_anchored"] = _pass_summary(dpass_a[ma], am[ma])
        sub["limits"] = check_limits(sub, limits, served, checked=False)
        sub["unexercised"] = [name for name in served if name not in sub_f]
        sub["limits_unavailable"] = sorted(unavailable_limits(sub))
        by_stream[g] = sub

    why = []
    if n_windows == 0:
        why.append("no development windows")
    if out["tilted_windows"] == 0:
        why.append("no tilted windows")
    why += [f"{name} unavailable: {reason}" for name, reason in sorted(unavailable.items())]
    if out["unexercised"]:
        why.append(f"served factors unexercised: {out['unexercised']}")
    why += [f"{r['name']} {r['value']:.5g} over {r['limit']}" for r in out["limits"] if r["checked"] and not r["ok"]]
    out["inside_limits_why_not"] = why
    out["inside_limits"] = not why
    return out


def _group_masks(stream: np.ndarray, holdout: np.ndarray) -> dict:
    """Each of STREAM_GROUPS as a mask over windows."""
    stream = np.asarray(stream)
    out = {g: stream == k for g, k in STREAM_IDS.items()}
    out["anchor_holdout"] = np.asarray(holdout, dtype=bool)
    return out


# ---------------------------------------------------------------- the comparison and the checkpoint rule


def _row_sums(ev: dict) -> dict:
    """An eval file's figures that pair by matchup: G, G where both nets' top is in S, and every
    pooled limit row's figure, each as (value, per-matchup sums, the row)."""
    out = {"G": (ev["tilted"]["G"]["mean"], ev["tilted"].get("G_by_matchup"), None),
           "G_top_in_s": (ev["tilted"]["top_in_s"]["G"]["mean"], ev["tilted"]["top_in_s"].get("G_by_matchup"), None)}
    for r in ev.get("limits", []):
        out[r["name"]] = (r["value"], r.get("by_matchup"), r)
    return out


def compare_evals(a: dict, b: dict) -> dict:
    """Two eval files paired by matchup: G and every limit's figure for each, and A minus B with
    its error clustered by matchup (`paired_difference`). The two must be reads of one
    population: the same windows and tilted windows."""
    same = (a["windows"], a["tilted_windows"]) == (b["windows"], b["tilted_windows"])
    fa, fb = _row_sums(a), _row_sums(b)
    figures = {}
    for name in [*fa, *[k for k in fb if k not in fa]]:
        va, sa, ra = fa.get(name, (None, None, None))
        vb, sb, rb = fb.get(name, (None, None, None))
        pd = paired_difference(sa, sb) if sa is not None and sb is not None else None
        figures[name] = {"a": va, "b": vb, "diff": None if pd is None else pd["diff"],
                         "se": None if pd is None else pd["se"], "clusters": None if pd is None else pd["clusters"],
                         "same_choices": None if pd is None else pd["same_choices"],
                         "ok_a": None if ra is None else ra["ok"], "ok_b": None if rb is None else rb["ok"],
                         "checked": bool((ra or rb or {}).get("checked", False)),
                         "limit": (ra or rb or {}).get("limit")}
    return {"a": _ident(a), "b": _ident(b), "same_population": same, "figures": figures}


def _ident(ev: dict) -> dict:
    fit_ = ev.get("fit") or {}
    return {"path": ev.get("_path"), "step": ev.get("step"), "lr": fit_.get("lr"), "placebo_seed": fit_.get("placebo_seed"),
            "temperature": fit_.get("temperature"), "G": ev["tilted"]["G"]["mean"], "G_se": ev["tilted"]["G"]["se"],
            "inside_limits": ev.get("inside_limits"), "why_not": ev.get("inside_limits_why_not")}


CHECKPOINT_RULES = ("plan", "highest")


def select_checkpoint(evals: list[dict], rule: str = "plan") -> dict:
    """The served checkpoint among one dose's eval files (one fit or several rates).

    "plan" is the plan's rule ("The fit"): among the checkpoints inside the limits, the earliest
    in steps, the lower rate first, whose G on the development fold is within one
    matchup-clustered standard error of the best (the best checkpoint's own error). "highest" is
    the highest G among the checkpoints inside the limits, ties to the earlier step and then the
    lower rate. Step zero is a candidate under either. Returns {"chosen": the eval or None,
    "best": the best eval or None, "band": the lowest G admitted, "candidates": how many were
    inside the limits, "why": when none was}."""
    if rule not in CHECKPOINT_RULES:
        raise ValueError(f"the checkpoint rule is one of {CHECKPOINT_RULES}, not {rule!r}")

    def order(ev: dict) -> tuple:
        return (int(ev.get("step", -1)), float((ev.get("fit") or {}).get("lr") or 0.0))

    inside = sorted((ev for ev in evals if ev.get("inside_limits") and ev["tilted"]["G"]["mean"] is not None), key=order)
    if not inside:
        return {"chosen": None, "best": None, "band": None, "candidates": 0,
                "why": "no checkpoint is inside the limits"}
    best = max(inside, key=lambda ev: (ev["tilted"]["G"]["mean"], [-x for x in order(ev)]))
    g_best = best["tilted"]["G"]["mean"]
    if rule == "highest":
        return {"chosen": best, "best": best, "band": g_best, "candidates": len(inside), "why": None}
    band = g_best - (best["tilted"]["G"]["se"] or 0.0)
    chosen = next(ev for ev in inside if ev["tilted"]["G"]["mean"] >= band)
    return {"chosen": chosen, "best": best, "band": band, "candidates": len(inside), "why": None}


def load_evals(spec: str) -> list[dict]:
    """Eval files from a comma list of files, globs or directories (a directory gives its
    eval*.json)."""
    import glob

    paths: list[str] = []
    for part in [p for p in spec.split(",") if p]:
        if Path(part).is_dir():
            paths += sorted(str(p) for p in Path(part).glob("eval*.json"))
        elif any(c in part for c in "*?["):
            paths += sorted(glob.glob(part))
        else:
            paths.append(part)
    if not paths:
        raise SystemExit(f"no eval files in {spec!r}")
    out = []
    for p in paths:
        ev = json.loads(Path(p).read_text())
        ev["_path"] = p
        out.append(ev)
    return out


def _fmt(v, se=None, digits: int = 5) -> str:
    if v is None:
        return "-"
    return f"{v:+.{digits}f}" + ("" if se is None else f" +/- {se:.{digits}f}")


def print_comparison(c: dict, title: str) -> None:
    a, b = c["a"], c["b"]
    print(f"[compare] {title}: A step {a['step']} lr {a['lr']} placebo {a['placebo_seed']} ({a['path']}) "
          f"vs B step {b['step']} lr {b['lr']} placebo {b['placebo_seed']} ({b['path']})")
    if not c["same_population"]:
        print("[compare]   the two files are not reads of one population: the paired errors do not hold")
    print(f"[compare]   {'figure':<28} {'A':>12} {'B':>12} {'A - B':>26}  limit   ok A/B  checked")
    for name, f in c["figures"].items():
        ok = "-" if f["ok_a"] is None and f["ok_b"] is None else f"{f['ok_a']}/{f['ok_b']}"
        print(f"[compare]   {name:<28} {_fmt(f['a']):>12} {_fmt(f['b']):>12} {_fmt(f['diff'], f['se']):>26}  "
              f"{'-' if f['limit'] is None else f['limit']:<7} {ok:<11} {f['checked']}")


def compare_main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(
        prog="lookahead_distill compare",
        description="Pair two sets of eval files by matchup: the checkpoint the rule selects from each, then each "
                    "step the two share (or --step).")
    ap.add_argument("a", help="eval files of A (the dose): a comma list of files, globs or directories")
    ap.add_argument("b", help="eval files of B (the placebo, or another dose), the same way")
    ap.add_argument("--rule", default="plan", choices=CHECKPOINT_RULES,
                    help="plan: the earliest inside the limits within one error of the best G; highest: the best G")
    ap.add_argument("--step", type=int, default=None, help="the fixed step to compare at (default every shared step)")
    ap.add_argument("--json", default=None, help="write the comparison here")
    a = ap.parse_args(argv)
    sides = {"A": load_evals(a.a), "B": load_evals(a.b)}
    report: dict = {"rule": a.rule, "selected": {}, "fixed_step": []}
    chosen = {}
    for side, evals in sides.items():
        sel = select_checkpoint(evals, a.rule)
        chosen[side] = sel["chosen"]
        print(f"[compare] {side}: {len(evals)} checkpoints, {sel['candidates']} inside the limits")
        for ev in sorted(evals, key=lambda e: (float((e.get("fit") or {}).get("lr") or 0.0), int(e.get("step", -1)))):
            g = ev["tilted"]["G"]
            mark = "<- chosen" if ev is sel["chosen"] else ("<- best" if ev is sel["best"] else "")
            print(f"[compare]   lr {(ev.get('fit') or {}).get('lr')} step {ev.get('step')}: G {_fmt(g['mean'], g['se'])} "
                  f"inside {ev.get('inside_limits')} {mark}"
                  + ("" if ev.get("inside_limits") else f" ({'; '.join(ev.get('inside_limits_why_not') or [])})"))
        report["selected"][side] = {"chosen": None if sel["chosen"] is None else _ident(sel["chosen"]),
                                    "best": None if sel["best"] is None else _ident(sel["best"]),
                                    "band": sel["band"], "candidates": sel["candidates"], "why": sel["why"]}
    if chosen["A"] is not None and chosen["B"] is not None:
        c = compare_evals(chosen["A"], chosen["B"])
        print_comparison(c, f"the checkpoints the {a.rule} rule selects")
        report["selected"]["comparison"] = c
    else:
        why = "; ".join(f"{s}: {report['selected'][s]['why']}" for s in ("A", "B") if chosen[s] is None)
        print(f"[compare] no comparison of selected checkpoints: {why}")

    def key(ev: dict) -> tuple:
        return (int(ev.get("step", -1)), (ev.get("fit") or {}).get("lr"))

    ka, kb = {key(ev): ev for ev in sides["A"]}, {key(ev): ev for ev in sides["B"]}
    shared = sorted(set(ka) & set(kb), key=lambda k: (k[0], k[1] or 0.0))
    if not shared:  # one rate on a side: pair by step alone
        sa = {int(ev.get("step", -1)): ev for ev in sides["A"]}
        sb = {int(ev.get("step", -1)): ev for ev in sides["B"]}
        if len(sa) == len(sides["A"]) and len(sb) == len(sides["B"]):
            ka, kb = {(s, None): e for s, e in sa.items()}, {(s, None): e for s, e in sb.items()}
            shared = sorted(set(ka) & set(kb), key=lambda k: k[0])
    if a.step is not None:
        shared = [k for k in shared if k[0] == a.step]
    for k in shared:
        if k[0] == 0 and a.step is None:
            continue  # step zero is the teacher on both sides
        c = compare_evals(ka[k], kb[k])
        print_comparison(c, f"at the fixed step {k[0]}")
        report["fixed_step"].append(c)
    if not shared:
        print("[compare] no step that both sides share" + ("" if a.step is None else f" at step {a.step}"))
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(report, indent=1) + "\n")


# ---------------------------------------------------------------- the command line


def _loader_args(pairs: list[str]) -> dict:
    out = {}
    for kv in pairs:
        k, eq, v = kv.partition("=")
        if not eq or not k:
            raise ValueError(f"a loader argument is KEY=VALUE, not {kv!r}")
        try:
            out[k] = json.loads(v)
        except ValueError:
            out[k] = v
    return out


def main(argv: "list[str] | None" = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["compare"]:
        compare_main(argv[1:])
        return
    ap = argparse.ArgumentParser(epilog="lookahead_distill compare A B --help: pair two sets of eval files")
    ap.add_argument("--teacher", required=True, help="the checkpoint the student starts from and is anchored to")
    ap.add_argument("--abilities", required=True,
                    help="ability table stem, the one the teacher is served with (its config names an older one)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--runs", default=None,
                    help="comma-separated searched runs: lookahead_data's three streams and its development fold")
    ap.add_argument("--stores", default=None,
                    help="comma-separated trajectory stores (path:seat keeps one seat): with --runs the anchor "
                         "stores; without, the all-anchor StoreWindows stream")
    ap.add_argument("--anchor-root", default=None,
                    help="with --runs and no --stores: the scorer pilot's iter-405 stores under this directory")
    ap.add_argument("--loader-arg", action="append", default=[], metavar="KEY=VALUE",
                    help="with --runs: a keyword for lookahead_data.batches (counts, workers, rule, join, "
                         "other_keep); the value is read as JSON when it parses")
    ap.add_argument("--games-per-pair", type=int, default=2, help="with --stores alone: games per deck pair")
    ap.add_argument("--max-games", type=int, default=None, help="with --stores alone: this many games by --seed")
    ap.add_argument("--synthetic-tilt", type=float, default=0.0, metavar="SHARE",
                    help="with --stores alone: a made-up tilt over this share of priority windows (smokes only)")
    ap.add_argument("--temperature", type=float, default=None, help="the tilt's temperature (the dose)")
    ap.add_argument("--placebo-seed", type=int, default=None,
                    help="a placebo fit: each tilted window's values permuted within S by (seed, game, decision)")
    ap.add_argument("--batch", type=int, default=256,
                    help="windows a batch (with --runs, the sum of the three streams' counts)")
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--warmup", type=int, default=150)
    ap.add_argument("--steps", type=int, default=4000)
    ap.add_argument("--save-every", type=int, default=500, help="a checkpoint every N steps; step zero is saved too")
    ap.add_argument("--clip", type=float, default=1.0, help="gradient-norm clip; 0 turns it off")
    ap.add_argument("--precision", default="bf16", choices=PRECISIONS,
                    help="bf16 (the server's and the RL trainer's autocast) or fp32, for both nets")
    ap.add_argument("--workers", type=int, default=8,
                    help="with --stores alone: loader workers; ignored with --runs, whose workers are "
                         "--loader-arg workers=[TILT,OTHER,ANCHOR]")
    ap.add_argument("--shuffle-buffer", type=int, default=16384, help="with --stores alone: windows, per worker")
    ap.add_argument("--log-every", type=int, default=50)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--eval-only", default=None, metavar="CKPT",
                    help="only read this student checkpoint against the teacher on the development fold")
    ap.add_argument("--eval-out", default=None, help="with --eval-only: the JSON's path (default <out>/eval.json)")
    ap.add_argument("--eval-batches", type=int, default=0, help="with --eval-only: stop after N batches; 0 reads all")
    ap.add_argument("--permutation-seed", type=int, default=0,
                    help="with --eval-only: the seed of the permutation sanity check (no verdict)")
    ap.add_argument("--limit-choose", type=float, default=Limits.choose)
    ap.add_argument("--limit-factor", type=float, default=Limits.factor)
    ap.add_argument("--limit-void", type=float, default=Limits.void)
    ap.add_argument("--limit-pass", type=float, default=Limits.pass_points)
    a = ap.parse_args(argv)
    if not a.runs and not a.stores:
        ap.error("give --runs (with --stores or --anchor-root) or --stores")
    if a.runs and not (a.stores or a.anchor_root):
        ap.error("--runs needs the anchor stores: --stores or --anchor-root")
    if a.runs and a.synthetic_tilt > 0:
        ap.error("--synthetic-tilt lays a made-up tilt over the --stores stream, not over searched runs")
    if a.eval_only and a.placebo_seed is not None:
        ap.error("the placebo is a fit; its checkpoint is read with --eval-only on the true values, without "
                 "--placebo-seed")
    try:
        loader_args = _loader_args(a.loader_arg)
    except ValueError as e:
        ap.error(str(e))
    runs = [r for r in (a.runs or "").split(",") if r]
    if loader_args and not runs:
        ap.error("--loader-arg is for lookahead_data's loader, with --runs")
    if runs:
        unknown = sorted(set(loader_args) - data_keywords("train"))
        if unknown:
            ap.error(f"lookahead_data.batches takes no loader argument {unknown}; it takes "
                     f"{sorted(data_keywords('train'))}")

    torch.manual_seed(a.seed)
    device = get_torch_device()
    teacher, student, tcfg, tstep = load_nets(a.teacher, device, a.abilities)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    def source(split: str) -> Iterable[dict]:
        if runs:
            # the development pass takes the factory's own keywords alone (not the training loader's)
            kw = loader_args if split == "train" else {k: v for k, v in loader_args.items()
                                                       if k in data_keywords("dev") and k != "counts"}
            return data_batches(split, tcfg, a.abilities, a.batch, a.seed, runs=runs, stores=a.stores,
                                anchor_root=a.anchor_root if not a.stores else None, **kw)
        return store_batches(a.stores, tcfg, a.abilities, split, a.batch, a.seed, a.games_per_pair, a.max_games,
                             a.workers, a.shuffle_buffer)

    attach = synthetic_attach_tilt if a.synthetic_tilt > 0 else resolve_attach_tilt()

    if a.eval_only:
        ck = torch.load(a.eval_only, map_location="cpu", weights_only=False)
        student.load_state_dict(ck["model"])
        same_path(teacher, student)
        batches = source("dev")
        if a.synthetic_tilt > 0:
            batches = synthetic_tilt(batches, a.synthetic_tilt, a.seed + 1)
        limits = Limits(a.limit_choose, a.limit_factor, a.limit_void, a.limit_pass)
        t0 = time.time()
        res = evaluate(teacher, student, batches, device, precision=a.precision, limits=limits, attach=attach,
                       temperature=a.temperature, permutation_seed=a.permutation_seed, max_batches=a.eval_batches,
                       served=served_factors(tcfg.get("surface_tasks")))
        prov = (ck.get("config") or {}).get("lookahead_distill") or {}
        res = {"ckpt": a.eval_only, "step": int(ck.get("step", -1)), "teacher": a.teacher,
               "fit": {k: prov.get(k) for k in ("temperature", "lr", "placebo_seed", "precision", "synthetic_tilt")},
               "runs": runs, "stores": a.stores, "anchor_root": a.anchor_root, "loader_args": loader_args,
               "seconds": round(time.time() - t0, 1),
               "data": batches.report() if isinstance(batches, FromData) else None, **res}
        path = Path(a.eval_out) if a.eval_out else out_dir / "eval.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(res, indent=1) + "\n")
        g = res["tilted"]["G"]
        print(f"[lookahead] {res['windows']} windows, {res['tilted_windows']} tilted; G {g['mean']} +/- {g['se']} "
              f"on {g['clusters']} matchups; inside limits: {res['inside_limits']} -> {path}")
        for r in res["limits"]:
            se = "-" if r["se"] is None else f"{r['se']:.5f}"
            mark = ("ok   " if r["ok"] else "LIMIT") if r["checked"] else "(not checked)"
            print(f"[lookahead] {mark} {r['name']}: {r['value']:.5f} (se {se}, "
                  f"{r['windows']} windows, {r['choices']} choices) against {r['limit']}")
        for g in STREAM_GROUPS:
            sub = res["by_stream"][g]
            figs = ", ".join(f"{r['name'].removeprefix('divergence:')} {r['value']:.5f}{'' if r['ok'] else ' (over)'}"
                             for r in sub["limits"])
            print(f"[lookahead] {g}: {sub['windows']} windows{' (' + sub['basis'] + ')' if 'basis' in sub else ''}; "
                  f"{figs or 'nothing read'}")
        iv = res["void"]["identity_void"]
        print(f"[lookahead] identity-void mass (no verdict): "
              f"{json.dumps(iv.get('rise')) if iv['basis'] != 'unavailable' else iv['why']}")
        print(f"[lookahead] X: {json.dumps(res['x_factor'])}; unexercised: {res['unexercised'] or 'none'}; "
              f"unavailable: {res['limits_unavailable'] or 'none'}; why not inside: {res['inside_limits_why_not']}")
        return

    batches = source("train") if runs else cycle(source("train"))
    if a.synthetic_tilt > 0:
        batches = synthetic_tilt(batches, a.synthetic_tilt, a.seed)
    provenance = {
        "teacher": str(a.teacher), "teacher_sha256": sha256_file(a.teacher), "teacher_step": tstep,
        "abilities": str(a.abilities), "abilities_sha256": abilities_sha256(str(a.abilities)),
        "seed": a.seed, "batch": a.batch, "git": git_state(),
        "data": {"runs": runs, "stores": a.stores, "anchor_root": a.anchor_root,
                 "loader_args": loader_args, "module_sha256": data_files_sha256() if runs else None,
                 "games_per_pair": a.games_per_pair if not runs else None, "max_games": a.max_games,
                 "folds": ("lookahead_data.Folds.of_runs" if runs else
                           "scorer_distill.held_out: pair p of a store is held out when p % 50 == 0")},
        "synthetic_tilt": a.synthetic_tilt, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    (out_dir / "config.json").write_text(json.dumps(
        {**provenance, **{k: v for k, v in vars(a).items() if k not in provenance}}, indent=1, default=str) + "\n")
    print(f"[lookahead] teacher step {tstep}", flush=True)
    res = fit(teacher, student, batches, out_dir, tcfg, a.abilities, steps=a.steps, lr=a.lr, warmup=a.warmup,
              save_every=a.save_every, clip=a.clip, temperature=a.temperature, precision=a.precision, device=device,
              provenance=provenance, attach=attach, log_every=a.log_every, placebo_seed=a.placebo_seed)
    print(f"[lookahead] done: {res['step']} steps, {res['windows']} windows, {res['tilted']} tilted, "
          f"{res['nonfinite']} non-finite, {res['steps_per_s']:.2f} step/s", flush=True)


if __name__ == "__main__":
    main()
