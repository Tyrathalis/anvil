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
import copy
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
from anvil.training.lookahead_inputs import differences, digest, input_manifest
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
    """The sha256 of the ability table's files (`<stem>.json` and `<stem>.safetensors`); the stem
    may be given with either suffix."""
    for suffix in (".safetensors", ".json"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
    return {suffix: sha256_file(stem + suffix) for suffix in (".json", ".safetensors") if Path(stem + suffix).exists()}


def write_json_atomic(path: "str | Path", obj: Any, indent: "int | None" = 1) -> None:
    """Writes JSON to a temporary file beside `path` and renames it into place: a reader sees the
    old file or the whole new one, never a part."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w") as f:
        f.write(json.dumps(obj, indent=indent, default=str) + "\n")
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def resolve_device(name: str) -> str:
    """The device a run asks for. "cuda" (the default) refuses to fall back to the CPU when CUDA is
    not there: this pilot's figures are the GPU's, and a CPU read is asked for by name."""
    if name == "auto":
        return get_torch_device()
    if name.startswith("cuda") and not torch.cuda.is_available():
        raise SystemExit("CUDA is not available here; the pilot runs on the GPU (pass --device cpu to read on the "
                         "CPU explicitly)")
    return name


def load_contract(path: "str | Path") -> tuple[dict, str]:
    """A grid's contract (`scripts/lookahead_fit_grid.py`, `contract.json`) and its digest."""
    contract = json.loads(Path(path).read_text())
    return contract, digest(contract)


def check_inputs(want: "dict | None", have: dict, what: str) -> None:
    """Refuses (SystemExit) inputs that are not the ones recorded (`lookahead_inputs`)."""
    differ = differences(want, have)
    if differ:
        shown = ", ".join(differ[:12]) + (f" and {len(differ) - 12} more" if len(differ) > 12 else "")
        raise SystemExit(f"[inputs] {what}: the inputs differ from the ones recorded in {shown}")


def grid_position(temperature: "float | None", placebo_seed: "int | None", lr: "float | None",
                  step: "int | None") -> dict:
    """A checkpoint's place in a grid: its dose, its fit type, its rate and its step."""
    kind = "teacher" if lr is None else ("placebo" if placebo_seed is not None else "dose")
    return {"dose": temperature, "fit_type": kind, "lr": lr, "step": step}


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


def fit_schedule(steps: int, save_every: int) -> list[int]:
    """The steps a fit writes a checkpoint at (`fit`): zero, every `save_every`, and the last."""
    return sorted({0, *range(save_every, steps + 1, save_every), steps})


def save_checkpoint(path: Path, student, step: int, tcfg: dict, abilities: str, provenance: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    torch.save({"step": step, "model": student.state_dict(),
                "config": checkpoint_config(tcfg, abilities, {**provenance, "step": step, **(
                    {"grid_position": {**provenance["grid_position"], "step": step}}
                    if isinstance(provenance.get("grid_position"), dict) else {})})}, tmp)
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
    """The plan's limits, frozen 12-13 after Phase 0 (docs/design/v2-lookahead-pilot.md, "Limits,
    frozen 12-13"), each against the frozen teacher and each on its own population
    (`LIMIT_POPULATIONS`; `limit_config` writes both into every evaluation file):

    `choose`       the anchored priority divergence, in nats a real choice, on the searched games'
                   other windows (`other`) and on the anchor development stream (`anchor`, the
                   hold-out included) apart; both must pass
    `pass_points`  the movement of pass probability on anchored windows, in points, toward pass and
                   away from it (the mean over windows of each window's movement in that direction),
                   each direction on `other` and on `anchor` apart; the mean signed shift is printed
    `factor`       every other served factor's divergence, in nats a real choice, X included, each
                   factor pooled over every stream it is read on
    `void`         the signed rise in mean probability on void candidates (`tilt_void`: void on
                   every roll, one at least for a reason other than the option's identity) over the
                   tilted windows

    A checkpoint that breaks one, or on which a required population is empty or missing, is not
    inside the limits."""

    choose: float = 0.010
    factor: float = 0.025
    void: float = 0.001
    pass_points: float = 1.0


# the limits' version: an evaluation file carries it in its `limit_config`, and `compare` and
# `select` pair and select only files whose configurations are equal
LIMIT_CONFIG_VERSION = "v2-lookahead-limits-frozen-2026-12-13"
# the two anchored streams the priority and pass limits are read on apart
ANCHORED_STREAMS = ("other", "anchor")
# the population each checked limit is read on ("pooled" is every development window)
LIMIT_POPULATIONS = {
    "divergence:choose": ANCHORED_STREAMS,
    "pass_toward": ANCHORED_STREAMS,
    "pass_away": ANCHORED_STREAMS,
    "divergence:<factor>": ("pooled",),
    "void_mass_rise": ("pooled",),
}


def limit_config(limits: Limits, served: "tuple[str, ...]") -> dict:
    """The limits' values and populations as one record, with its version."""
    others = [f for f in served if f != "choose"]
    return {
        "version": LIMIT_CONFIG_VERSION,
        "limits": [
            {"limit": "divergence:choose", "value": limits.choose, "unit": "nats a real choice",
             "populations": list(ANCHORED_STREAMS), "reading": "each population apart; both required"},
            {"limit": "pass_toward", "value": limits.pass_points, "unit": "points of probability",
             "populations": list(ANCHORED_STREAMS),
             "reading": "the mean over anchored windows of each window's movement toward pass; each population apart"},
            {"limit": "pass_away", "value": limits.pass_points, "unit": "points of probability",
             "populations": list(ANCHORED_STREAMS),
             "reading": "the mean over anchored windows of each window's movement away from pass; each population "
                        "apart"},
            {"limit": "divergence:<factor>", "factors": others, "value": limits.factor, "unit": "nats a real choice",
             "populations": ["pooled"], "reading": "each served factor but choose, pooled over every stream it is read on"},
            {"limit": "void_mass_rise", "value": limits.void, "unit": "probability",
             "populations": ["pooled"], "reading": "the signed rise in mass on tilt_void candidates over the tilted "
                                                   "windows"},
        ],
        "not_checked": ["every pooled figure of choose and pass", "pass_mean_shift", "every by-stream figure but the "
                        "choose and pass rows of other and anchor", "the diagnostics block", "the permutation check"],
        "fails_closed": "a required population that is empty or missing is not inside the limits",
    }


# the populations the evaluator reads every limit and divergence on besides the pooled one: each
# stream of `lookahead_data` (the `stream` key) and the anchor stores' held-out slice
# (`anchor_holdout`, a part of the anchor stream)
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


PASS_CHECKED = ("toward_pass and away_from_pass, each against the limit on the other and anchor streams apart: the "
                "mean over windows of each window's movement in that direction (a window counts in both, at zero "
                "where it did not move); the mean signed shift, and every pooled reading, are reported and not "
                "checked")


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


def _is_checked(name: str, population: str) -> bool:
    """Whether a limit row enters `inside_limits` (`LIMIT_POPULATIONS`): the priority and pass rows
    on the other and anchor streams, every other served factor's and the void row pooled."""
    if name in ("divergence:choose", "pass_toward", "pass_away"):
        return population in ANCHORED_STREAMS
    if name == "void_mass_rise" or name.startswith("divergence:"):
        return population == "pooled"
    return False


def check_limits(result: dict, limits: Limits, served: "tuple[str, ...]" = ANCHORED,
                 population: str = "pooled") -> list[dict]:
    """Each limit against its value on one population (`pooled`, or a stream of `by_stream`), with
    its evidence: the windows and real choices it is read on, its error clustered by matchup, and
    its per-matchup sums when the result carries them (`by_matchup`, which `compare` pairs on). A
    served factor with no real choice in the population has no row (it is listed as unexercised),
    and a limit without its population has none (`unavailable_limits`). `checked` says whether the
    row enters `inside_limits` (`_is_checked`)."""
    rows = []

    def row(name: str, r: dict, limit: float, value_ok=None) -> None:
        if r.get("mean") is None:
            return
        out = {"name": name, "population": population, "value": r["mean"], "se": r.get("se"), "limit": limit,
               "windows": r.get("units", r.get("n")), "choices": r.get("n"), "clusters": r.get("clusters"),
               "ok": bool((r["mean"] if value_ok is None else value_ok(r["mean"])) <= limit),
               "checked": _is_checked(name, population)}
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
        row("void_mass_rise", result["void"].get("rise") or {}, limits.void)
    pa = result["pass_anchored"]
    row("pass_toward", pa["toward_pass"], limits.pass_points)
    row("pass_away", pa["away_from_pass"], limits.pass_points)
    row("pass_mean_shift", pa["mean"], limits.pass_points, value_ok=abs)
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


def _rows(d: dict, keep: torch.Tensor) -> dict:
    """A batch's (or a net's outputs') rows where `keep`."""
    b = keep.shape[0]
    return {k: v[keep] if isinstance(v, torch.Tensor) and v.ndim and v.shape[0] == b else v for k, v in d.items()}


class _Prep:
    """What the evaluator does to each batch before a net reads it, once for every student read on
    the batch: the permutation check's values (from the batch on the CPU), the rows kept (those
    marked `fold_dev` or `anchor_holdout`; a batch without either key counts whole), and the keys a
    batch may lack (`matchup`: each window its own cluster; `stream` -1; `anchor_holdout` false).

    The streams and the hold-out are read only when every batch with kept rows carries the key and
    every kept window's label is valid (a stream of `STREAM_IDS`; a held-out window in the anchor
    stream): one batch without it, or one window with another value, makes them unavailable, and
    `stream_basis` and `holdout_basis` say why, so the checked limits on `other` and `anchor` fail
    closed rather than read a part of their population."""

    def __init__(self, device: str, permutation_seed: "int | None"):
        self.device, self.permutation_seed = device, permutation_seed
        self.perm_basis: "str | None" = None
        self.next_cluster = 0
        self.stream_batches = {"with": 0, "without": 0}
        self.holdout_batches = {"with": 0, "without": 0}
        self.stream_invalid = self.holdout_invalid = 0

    @property
    def has_stream(self) -> bool:
        return self.stream_basis() is None

    @property
    def has_holdout(self) -> bool:
        return self.holdout_basis() is None

    @staticmethod
    def _basis(tally: dict, invalid: int, key: str, what: str) -> "str | None":
        if tally["with"] == 0:
            return f"unavailable: the batches carry no {key}"
        if tally["without"]:
            return f"unavailable: {key} on {tally['with']} of {tally['with'] + tally['without']} batches"
        if invalid:
            return f"unavailable: {invalid} kept windows carry {what}"
        return None

    def stream_basis(self) -> "str | None":
        return self._basis(self.stream_batches, self.stream_invalid, "stream", "a stream that is not tilt, other or anchor")

    def holdout_basis(self) -> "str | None":
        return self._basis(self.holdout_batches, self.holdout_invalid, "anchor_holdout",
                           "anchor_holdout outside the anchor stream")

    def permuted(self, batch: dict) -> "torch.Tensor | None":
        if self.permutation_seed is None or not _tilted(batch) or "tilt_q" not in batch:
            return None
        if "game" in batch and "dec_seq" in batch:
            self.perm_basis = f"values permuted within S by window, seed {self.permutation_seed}"
            return permute_in_s({k: batch[k] for k in ("tilt_on", "tilt_s", "tilt_q", "game", "dec_seq")},
                                self.permutation_seed)["tilt_q"]
        self.perm_basis = "unavailable: the batches carry no game and dec_seq"
        return None

    @staticmethod
    def keep(batch: dict) -> torch.Tensor:
        b = batch["task"].shape[0]
        dev = batch["task"].device
        if "fold_dev" in batch or "anchor_holdout" in batch:
            keep = torch.zeros(b, dtype=torch.bool, device=dev)
            for k in ("fold_dev", "anchor_holdout"):
                if k in batch:
                    keep = keep | batch[k].bool()
            return keep
        return torch.ones(b, dtype=torch.bool, device=dev)

    def fill(self, batch: dict, keep: "torch.Tensor | None" = None) -> None:
        """The keys a batch with kept rows may lack, in place, after the labels of its kept rows
        are counted."""
        b = batch["task"].shape[0]
        dev = batch["task"].device
        keep = torch.ones(b, dtype=torch.bool, device=dev) if keep is None else keep.to(dev)
        if "matchup" not in batch:
            batch["matchup"] = torch.arange(self.next_cluster, self.next_cluster + b, device=dev)
            self.next_cluster += b
        if "stream" in batch:
            self.stream_batches["with"] += 1
            st = batch["stream"][keep]
            self.stream_invalid += int((~torch.isin(st, torch.tensor(list(STREAM_IDS.values()), device=dev))).sum())
        else:
            self.stream_batches["without"] += 1
            batch["stream"] = torch.full((b,), -1, dtype=torch.int64, device=dev)
        if "anchor_holdout" in batch:
            self.holdout_batches["with"] += 1
            ho = batch["anchor_holdout"].bool()[keep]
            if self.stream_batches["without"] == 0:
                self.holdout_invalid += int((ho & (batch["stream"][keep] != STREAM_IDS["anchor"])).sum())
        else:
            self.holdout_batches["without"] += 1
            batch["anchor_holdout"] = torch.zeros(b, dtype=torch.bool, device=dev)


# the per-window keys of a population's identity, and its per-window flags (`Population`)
POP_IDS = ("game", "dec_seq", "seat", "stream", "matchup", "seed_base", "seed_index")
POP_FLAGS = ("choice_on", "tilt_on", "fold_dev", "anchor_holdout", "tilt_fired", "tilt_floor")
POP_VERSION = "lookahead-population-v2"
# factors whose mask depends on how the evaluation is run rather than on the population: the tilted
# factor against its target exists only with a temperature
_MASKS_SKIPPED = ("tilt",)


class Population:
    """A deterministic fingerprint of what an evaluation scored.

    `windows_sha256` hashes each kept window's identity (`POP_IDS`: the game, whose id is a hash of
    its run's or store's name and its seed, the decision's sequence number, the seat, the stream,
    the matchup, the seed base and index) and flags (`POP_FLAGS`), a fixed record a window, in the
    evaluation's order, as the batch carried them (before the evaluator fills a missing key). A key
    a batch lacks hashes as a marker of its own (-2), so a batch that lacks one is not the same
    population as one that carries it.

    `tilt_sha256` hashes, on each window with `tilt_on`, its open candidates (`cand_mask`), S, the
    void and identity-void masks, and on S the values G is scored with (`tilt_q`) and the two rolls
    they are drawn from (`tilt_v`, when carried), each trimmed to the window's own candidates.

    `masks_sha256` (from `_EvalAcc`) hashes the effective population of every factor and limit:
    each factor's mask of real choices (`lookahead_loss`'s per-window record, by name), the
    anchored windows pass movement is read on, the tilted windows G is read on, and on them S, the
    void and the identity-void candidates that are open to the teacher. These depend on the
    batches and the teacher alone, never on the student.

    These three do not depend on how the windows are batched. `inputs_sha256` is a snapshot of the
    inputs themselves: every tensor of every batch, whole, in order, as the evaluator received it
    on the CPU, so it depends on the batching too (a contract fixes the batch size).
    `sha256` combines all four."""

    def __init__(self):
        self._ids = hashlib.sha256()
        self._tilt = hashlib.sha256()
        self._inputs = hashlib.sha256()
        self.windows = 0
        self.tilted = 0
        self.batches = 0

    def add_inputs(self, batch: dict) -> None:
        """One whole batch as received (every tensor but the carry's, before any key is filled)."""
        for k in sorted(batch):
            v = batch[k]
            if not isinstance(v, torch.Tensor) or k in CARRY_KEYS:
                continue
            t = v.detach().cpu().contiguous()
            self._inputs.update(f"{k}|{t.dtype}|{tuple(t.shape)}|".encode())
            self._inputs.update(_bits(t).numpy().tobytes())
        self.batches += 1

    def add(self, batch: dict) -> None:
        """The kept rows of one batch, before the evaluator fills a key it lacks."""
        b = int(batch["task"].shape[0])
        if b == 0:
            return
        cols = [batch[k].detach().to("cpu", torch.int64) if k in batch else torch.full((b,), -2, dtype=torch.int64)
                for k in (*POP_IDS, *POP_FLAGS)]
        self._ids.update(torch.stack(cols, 1).numpy().astype("<i8").tobytes())
        self.windows += b
        if "tilt_on" not in batch or not bool(batch["tilt_on"].any()):
            return
        on = batch["tilt_on"].bool().cpu()
        cand = batch["cand_mask"].bool().cpu()
        masks = {k: batch[k].bool().cpu() for k in ("tilt_s", "tilt_void", "tilt_idvoid") if k in batch}
        q = batch["tilt_q"].detach().to("cpu", torch.float64) if "tilt_q" in batch else None
        v = batch["tilt_v"].detach().to("cpu", torch.float64) if "tilt_v" in batch else None
        for i in on.nonzero().flatten().tolist():
            width = int(cand[i].nonzero().max()) + 1 if bool(cand[i].any()) else 0
            parts = [np.array([cols[0][i], cols[1][i], cols[2][i], width], dtype="<i8")]
            parts.append(cand[i, :width].numpy().astype(np.uint8))
            for k in ("tilt_s", "tilt_void", "tilt_idvoid"):
                m = masks.get(k)
                parts.append(np.array([-2], dtype="<i8") if m is None else m[i, :width].numpy().astype(np.uint8))
            s = masks.get("tilt_s")
            if s is not None:
                in_s = s[i, :width]
                for vals in (q, v):
                    parts.append(np.array([-2], dtype="<i8") if vals is None else
                                 vals[i, :width][in_s].numpy().astype("<f8"))
            for part in parts:
                self._tilt.update(np.asarray(part).tobytes())
            self.tilted += 1

    def fingerprint(self, masks: "dict | None" = None) -> dict:
        """`masks` is `_EvalAcc.mask_digest()`; without it (a cache's batches before any net's read)
        the record has no `masks_sha256` and its `sha256` is not an evaluation's."""
        ids, tilt, inputs = self._ids.hexdigest(), self._tilt.hexdigest(), self._inputs.hexdigest()
        masks_sha = None if masks is None else digest(masks)
        return {"version": POP_VERSION, "windows": self.windows, "tilt_on_windows": self.tilted,
                "input_batches": self.batches, "windows_sha256": ids, "tilt_sha256": tilt, "inputs_sha256": inputs,
                "masks_sha256": masks_sha, "masks": masks,
                "sha256": hashlib.sha256(f"{POP_VERSION}|{ids}|{tilt}|{inputs}|{masks_sha}".encode()).hexdigest()}


class _MaskDigest:
    """sha256 a named mask over an evaluation's kept windows, from each mask's coordinates with the
    window numbered in the evaluation's order: independent of the batching and of the padding."""

    def __init__(self):
        self.h: dict[str, Any] = {}

    def add(self, name: str, mask: torch.Tensor, offset: int) -> None:
        idx = mask.bool().nonzero().to("cpu", torch.int64)
        if idx.numel():
            idx[:, 0] += offset
        h = self.h.get(name)
        if h is None:
            h = self.h[name] = hashlib.sha256(f"{name}|{mask.ndim}|".encode())
        h.update(idx.numpy().astype("<i8").tobytes())

    def digest(self) -> dict:
        return {k: self.h[k].hexdigest() for k in sorted(self.h)}


class _EvalAcc:
    """One student's figures against the teacher, gathered a batch at a time (`add`, on the kept
    rows) and read at the end (`result`). The definitions are on `evaluate`."""

    COLS = ("dq", "changed", "tm", "ts", "th", "fired", "floor", "ms_t", "ms_s", "void_t", "void_s", "idv_t", "idv_s",
            "out_t", "out_s", "dq_pm", "dpass_t", "dpass_a", "am", "as", "ah", "ttop", "stop", "vpk_t", "vpk_s",
            "ivpk_t", "ivpk_s")

    def __init__(self, limits: Limits, served: "tuple[str, ...]", digest_masks: bool = True):
        self.limits, self.served = limits, served
        # the effective masks are the batches' and the teacher's, the same for every student: one
        # accumulator of a pass hashes them (`Population`)
        self.masks: "_MaskDigest | None" = _MaskDigest() if digest_masks else None
        self.acc: dict = {}
        self.fac: dict[str, list] = {}
        self.cols: dict[str, list] = {k: [] for k in self.COLS}
        self.n_windows = self.n_tilt_dropped = self.n_choice_off = 0
        self.n_group: Counter = Counter()
        self.closed_sum, self.closed_max, self.n_prio = 0.0, 0.0, 0
        self.void_batches = {"with": 0, "without": 0}
        self.idvoid_batches = {"with": 0, "without": 0}

    def mask_digest(self) -> "dict | None":
        return None if self.masks is None else self.masks.digest()

    def add(self, batch: dict, t_out: dict, s_out: dict, attached: bool) -> None:
        cols = self.cols
        offset = self.n_windows
        self.n_windows += int(batch["task"].shape[0])
        md = self.masks
        st_all, ho_all = batch["stream"].cpu().numpy(), batch["anchor_holdout"].bool().cpu().numpy()
        for g, m in _group_masks(st_all, ho_all).items():
            self.n_group[g] += int(m.sum())
        per_window: dict = {}
        merge_stats(self.acc, lookahead_loss(t_out, s_out, batch, need_tilt_y=attached, per_window=per_window)[1])
        m_all = batch["matchup"].cpu().numpy()
        for name, (kl_w, n_w, ag_w, mask_w) in per_window.items():
            if md is not None and name not in _MASKS_SKIPPED:
                md.add(f"factor:{name}", mask_w, offset)
            nz = (n_w > 0).cpu().numpy()
            if nz.any():
                self.fac.setdefault(name, []).append((kl_w.cpu().numpy()[nz], n_w.cpu().numpy()[nz],
                                                      ag_w.cpu().numpy()[nz], m_all[nz], st_all[nz], ho_all[nz]))

        t_lg, s_lg = t_out["policy_logits"].double(), s_out["policy_logits"].double()
        is_open = t_lg > _OPEN
        prio = batch["task"] == TASKS["priority"]
        real = prio & (is_open.sum(-1) > 1)
        choice_on = batch["choice_on"].bool() if "choice_on" in batch else torch.ones_like(prio)
        self.n_choice_off += int((prio & ~choice_on).sum())
        pt, ps = torch.softmax(t_lg, -1), torch.softmax(s_lg, -1)
        closed = ps.masked_fill(is_open, 0.0).sum(-1)[prio]
        self.n_prio += int(prio.sum())
        if closed.numel():
            self.closed_sum += float(closed.sum())
            self.closed_max = max(self.closed_max, float(closed.max()))
        dpass = ps[:, 0] - pt[:, 0]
        tilt_on = batch["tilt_on"].bool() if "tilt_on" in batch else torch.zeros_like(prio)
        anch = real & ~tilt_on & choice_on
        if md is not None:
            md.add("pass_anchored", anch, offset)
        cols["dpass_a"].append(dpass[anch].cpu())
        cols["am"].append(batch["matchup"][anch].cpu())
        cols["as"].append(batch["stream"][anch].cpu())
        cols["ah"].append(batch["anchor_holdout"].bool()[anch].cpu())
        if not bool(tilt_on.any()):
            return
        s_mask = batch["tilt_s"].bool() & is_open
        on = real & tilt_on & (s_mask.sum(-1) >= 2)
        if md is not None:
            md.add("tilted", on, offset)
            md.add("tilt_s_open", s_mask & on.unsqueeze(-1), offset)
            for key in ("tilt_void", "tilt_idvoid"):
                if key in batch:
                    md.add(f"{key}_open", batch[key].bool() & is_open & on.unsqueeze(-1), offset)
        self.n_tilt_dropped += int((tilt_on & ~on).sum())
        q = batch["tilt_q"].double()
        top_t, top_s = top_in_s(t_lg, s_mask), top_in_s(s_lg, s_mask)
        g_top_t, g_top_s = t_lg.argmax(-1, keepdim=True), s_lg.argmax(-1, keepdim=True)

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
        cols["ttop"].append(s_mask.gather(1, g_top_t).squeeze(1)[on].cpu())
        cols["stop"].append(s_mask.gather(1, g_top_s).squeeze(1)[on].cpu())
        cols["ms_t"].append((pt * s_mask).sum(-1)[on].cpu())
        cols["ms_s"].append((ps * s_mask).sum(-1)[on].cpu())
        outside = is_open & ~s_mask
        cols["out_t"].append((pt * outside).sum(-1)[on].cpu())
        cols["out_s"].append((ps * outside).sum(-1)[on].cpu())
        for key, tally, (ct, cs, kt, ks) in (("tilt_void", self.void_batches, ("void_t", "void_s", "vpk_t", "vpk_s")),
                                             ("tilt_idvoid", self.idvoid_batches,
                                              ("idv_t", "idv_s", "ivpk_t", "ivpk_s"))):
            if key in batch:
                mask = batch[key].bool() & is_open
                tally["with"] += 1
                cols[ct].append((pt * mask).sum(-1)[on].cpu())
                cols[cs].append((ps * mask).sum(-1)[on].cpu())
                cols[kt].append(mask.gather(1, g_top_t).squeeze(1)[on].cpu())
                cols[ks].append(mask.gather(1, g_top_s).squeeze(1)[on].cpu())
            else:
                tally["without"] += 1
        cols["dpass_t"].append(dpass[on].cpu())
        if "tilt_q_perm" in batch:
            cols["dq_pm"].append(gain(batch["tilt_q_perm"].double())[on].cpu())

    def col(self, k: str, dtype: Any = np.float64) -> np.ndarray:
        return torch.cat(self.cols[k]).numpy().astype(dtype) if self.cols[k] else np.zeros(0, dtype=dtype)

    def result(self, prep: _Prep, precision: str, temperature: "float | None") -> dict:
        col, limits, served = self.col, self.limits, self.served
        dq, changed, tm = col("dq"), col("changed", bool), col("tm", np.int64)
        fired, floor = col("fired", bool), col("floor", bool)
        ttop, stop = col("ttop", bool), col("stop", bool)
        out: dict = {"windows": self.n_windows, "tilted_windows": int(dq.shape[0]),
                     "tilted_without_two_in_s": self.n_tilt_dropped, "priority_choice_off": self.n_choice_off,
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
            "basis": prep.perm_basis, "verdict": None,
            "note": "a sanity check: zero in expectation for any student; the placebo is a fit (--placebo-seed)",
            "G": clustered_mean(dq_pm, tm) if dq_pm.shape[0] == dq.shape[0] and dq.shape[0] else None}
        void_ok, void_why = _void_basis(self.void_batches, "tilt_void")
        idv_ok, idv_why = _void_basis(self.idvoid_batches, "tilt_idvoid")
        void_rise = col("void_s") - col("void_t") if void_ok else None
        idv_rise = col("idv_s") - col("idv_t") if idv_ok else None
        out["void"] = {"basis": "tilt_void" if void_ok else "unavailable", "batches": self.void_batches}
        if void_rise is not None:
            out["void"].update({"teacher": clustered_mean(col("void_t"), tm),
                                "student": clustered_mean(col("void_s"), tm),
                                "rise": {**clustered_mean(void_rise, tm), "by_matchup": by_cluster(void_rise, tm)}})
        else:
            out["void"]["why"] = void_why
        out["void"]["identity_void"] = {"basis": "tilt_idvoid" if idv_ok else "unavailable", "verdict": None,
                                        "batches": self.idvoid_batches}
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
        out["closed_mass"] = {"mean": self.closed_sum / self.n_prio if self.n_prio else None, "max": self.closed_max,
                              "n": self.n_prio}
        summary = summarize(self.acc)
        parts = {name: tuple(np.concatenate([p[j] for p in ps_]) for j in range(6)) for name, ps_ in self.fac.items()}
        factors: dict = {}
        for name, f in summary.items():
            if name not in DIVERGENCES:
                continue
            y, n, m = (parts[name][0], parts[name][1], parts[name][3]) if name in parts else ([], [], [])
            cr = clustered_ratio(y, n, m)
            factors[name] = {**f, "se": cr["se"], "windows": cr["units"], "clusters": cr["clusters"],
                             "by_matchup": by_cluster(y, m, n) if name in parts else []}
        out["factors"] = factors
        out["readouts"] = {name: {"mean": a / n, "n": int(n)} for name, (a, n, _) in sorted(self.acc.items())
                           if name in NOT_DIVERGENCES and n > 0}
        out["served"] = list(served)
        out["unexercised"] = [name for name in served if name not in factors]
        out["not_served"] = [name for name in ANCHORED if name not in served]
        out["limits"] = check_limits(out, limits, served, "pooled")
        for f in factors.values():
            f.pop("by_matchup", None)  # the limit rows carry them
        out["x_factor"] = factors.get("x", {"kl": None, "se": None, "n": 0, "windows": 0, "clusters": 0})
        unavailable = unavailable_limits(out)
        out["limits_unavailable"] = sorted(unavailable)
        out["limit_values"] = asdict(limits)
        out["limit_config"] = limit_config(limits, served)

        ts, th = col("ts", np.int64), col("th", bool)
        a_s, a_h = col("as", np.int64), col("ah", bool)
        by_stream: dict[str, Any] = {
            "note": "every limit and divergence read again on each stream and on the anchor hold-out, beside the "
                    "pooled figures; the choose and pass rows of other and anchor are checked "
                    "(lookahead_distill.LIMIT_POPULATIONS), every other row here is read and not checked"}
        out["by_stream"] = by_stream
        groups_f = {name: _group_masks(p[4], p[5]) for name, p in parts.items()}
        groups_t, groups_a = _group_masks(ts, th), _group_masks(a_s, a_h)
        for g in STREAM_GROUPS:
            sub: dict = {"windows": self.n_group[g]}
            basis = prep.holdout_basis() if g == "anchor_holdout" else prep.stream_basis()
            available = basis is None
            if not available:
                sub["basis"] = basis
            sub_f: dict = {}
            for name, p in parts.items():
                if name not in DIVERGENCES:
                    continue
                m = groups_f[name][g]
                cr = clustered_ratio(p[0][m], p[1][m], p[3][m])
                if cr["n"]:
                    sub_f[name] = {"kl": cr["mean"], "se": cr["se"], "n": cr["n"], "windows": cr["units"],
                                   "clusters": cr["clusters"], "agree": float(p[2][m].sum() / p[1][m].sum())}
                    if g in ANCHORED_STREAMS and name == "choose":
                        sub_f[name]["by_matchup"] = by_cluster(p[0][m], p[3][m], p[1][m])
            sub["factors"] = sub_f
            mt, ma = groups_t[g], groups_a[g]
            sub["tilted_windows"] = int(mt.sum())
            sub["void"] = {"basis": out["void"]["basis"]}
            if void_ok and void_rise is not None:
                sub["void"]["rise"] = clustered_mean(void_rise[mt], tm[mt])
            if idv_ok and idv_rise is not None:
                sub["void"]["identity_void_rise"] = clustered_mean(idv_rise[mt], tm[mt])
            sub["pass_anchored"] = _pass_summary(dpass_a[ma], am[ma], sums=g in ANCHORED_STREAMS)
            # a stream's rows are read where the stream is in the batches, and not otherwise
            sub["limits"] = check_limits(sub, limits, served, g) if available else []
            for f in sub_f.values():
                f.pop("by_matchup", None)
            sub["unexercised"] = [name for name in served if name not in sub_f]
            sub["limits_unavailable"] = sorted(unavailable_limits(sub))
            by_stream[g] = sub

        out["diagnostics"] = self._diagnostics(out, parts, groups_f, dq, tm, both, void_ok, void_rise, idv_ok, idv_rise)

        why = []
        if self.n_windows == 0:
            why.append("no development windows")
        if out["tilted_windows"] == 0:
            why.append("no tilted windows")
        if "void_mass_rise" in unavailable:
            why.append(f"void_mass_rise unavailable: {unavailable['void_mass_rise']}")
        if out["unexercised"]:
            why.append(f"served factors unexercised: {out['unexercised']}")
        for g in ANCHORED_STREAMS:
            sub = by_stream[g]
            have = {r["name"] for r in sub["limits"]}
            for name in ("divergence:choose", "pass_toward", "pass_away"):
                if name in have:
                    continue
                if "basis" in sub:
                    reason = sub["basis"].removeprefix("unavailable: ")
                elif name == "divergence:choose":
                    reason = ("choose is not a served factor" if "choose" not in served else
                              "no anchored priority window with a real choice")
                else:
                    reason = unavailable_limits(sub).get(name, "nothing to read")
                why.append(f"{name} on {g} unavailable: {reason}")
        rows = out["limits"] + [r for g in ANCHORED_STREAMS for r in by_stream[g]["limits"]]
        why += [f"{r['name']}{'' if r['population'] == 'pooled' else ' on ' + r['population']} {r['value']:.5g} over "
                f"{r['limit']}" for r in rows if r["checked"] and not r["ok"]]
        out["inside_limits_why_not"] = why
        out["inside_limits"] = not why
        return out

    def _diagnostics(self, out: dict, parts: dict, groups_f: dict, dq: np.ndarray, tm: np.ndarray, both: np.ndarray,
                     void_ok: bool, void_rise: "np.ndarray | None", idv_ok: bool, idv_rise: "np.ndarray | None") -> dict:
        """Figures printed and written beside the limits, never checked."""
        col = self.col
        # every population is written, with nothing in it when the factor had no window there
        act: dict = {g: {"kl": None, "se": None, "n": 0, "clusters": 0, "agree": None}
                     for g in ("pooled", *STREAM_GROUPS)}
        if "choose_act" in parts:
            p = parts["choose_act"]
            for g in ("pooled", *STREAM_GROUPS):
                m = np.ones(p[0].shape[0], dtype=bool) if g == "pooled" else groups_f["choose_act"][g]
                cr = clustered_ratio(p[0][m], p[1][m], p[3][m])
                act[g] = {"kl": cr["mean"], "se": cr["se"], "n": cr["n"], "clusters": cr["clusters"],
                          "agree": float(p[2][m].sum() / p[1][m].sum()) if cr["n"] else None}
        choose = parts.get("choose")
        choose_all: dict = {g: {"agree": None, "n": 0} for g in ("pooled", *STREAM_GROUPS)}
        if choose is not None:
            for g in ("pooled", *STREAM_GROUPS):
                m = np.ones(choose[0].shape[0], dtype=bool) if g == "pooled" else groups_f["choose"][g]
                n = float(choose[1][m].sum())
                choose_all[g] = {"agree": float(choose[2][m].sum() / n) if n else None, "n": int(n)}
        n_tilt = dq.shape[0]

        def picks(kt: str, ks: str) -> dict:
            t, s = col(kt, bool), col(ks, bool)
            return {"teacher": int(t.sum()), "student": int(s.sum()), "teacher_only": int((t & ~s).sum()),
                    "student_only": int((s & ~t).sum()), "windows": int(t.shape[0])}

        void: dict = {"basis": out["void"]["basis"]}
        if void_ok and void_rise is not None:
            v = out["void"]
            void.update({"teacher": v["teacher"], "student": v["student"],
                         "rise": {k: x for k, x in v["rise"].items() if k != "by_matchup"},
                         "positive_part": clustered_mean(np.maximum(void_rise, 0.0), tm),
                         "greedy_picks": picks("vpk_t", "vpk_s")})
        idv: dict = {"basis": out["void"]["identity_void"]["basis"]}
        if idv_ok and idv_rise is not None:
            iv = out["void"]["identity_void"]
            idv.update({"teacher": iv["teacher"], "student": iv["student"], "rise": iv["rise"],
                        "positive_part": clustered_mean(np.maximum(idv_rise, 0.0), tm),
                        "greedy_picks": picks("ivpk_t", "ivpk_s")})
        t = out["tilted"]
        return {
            "checked": False,
            "note": "printed and written, never checked",
            "choose_act": {"what": "the anchored priority divergence and greedy agreement on windows whose teacher's "
                                   "top pick is not pass", **act},
            "choose_agree": choose_all,
            "void": {"what": "on the tilted windows: the signed rise (the limit's), its positive part, and greedy "
                             "picks of a void candidate, teacher and student", **void},
            "identity_void": {"what": "the same on candidates void by their identity alone, beside the teacher's "
                                      "mass (its baseline)", **idv},
            "G_both_tops_in_s": {
                "what": "G's sum over the windows where both nets' overall top candidate is in S, over all tilted "
                        "windows (the original denominator)",
                **clustered_ratio(dq * both, np.ones(n_tilt), tm), "windows_both": int(both.sum())},
            "G_fired": t["by_fired"]["fired"]["G"], "G_unfired": t["by_fired"]["not_fired"]["G"],
            "G_floor": t["by_floor"]["floor"]["G"], "G_not_floor": t["by_floor"]["not_floor"]["G"],
        }


@torch.no_grad()
def evaluate(teacher, student, batches: Iterable[dict], device: str, *, precision: str = "bf16",
             limits: "Limits | None" = None, attach: "Callable | None" = None, temperature: "float | None" = None,
             permutation_seed: "int | None" = 0, max_batches: int = 0,
             served: "tuple[str, ...] | None" = None) -> dict:
    """A student against the frozen teacher on a fixed population of windows. It needs no
    temperature: G and the limits do not depend on one. With a temperature and an attach function
    the tilted factor's divergence from its target is read too; a batch that carries its caller's
    `tilt_y` is read with it. `evaluate_many` reads several students on one population with the
    same figures.

    The population is the windows of `batches` marked `fold_dev` or `anchor_holdout`; a batch
    without either key counts whole. A cluster is a `matchup`; without the key every window is
    its own cluster. A priority window with `choice_on` false has no choice factor and is left out
    of `choose` and of pass movement; its other factors are read. `population` is its fingerprint
    (`Population`: the windows, the values and masks scored on the tilted ones, every factor's
    effective mask, and the inputs as received), which `compare` and `select` pair on.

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
    real choice is `unexercised`. `limits` holds each pooled limit row's value, evidence and
    verdict, and `checked`: whether it enters `inside_limits`. `by_stream` reads every limit and
    divergence again on each stream (`stream`: tilt, other, anchor) and on the anchor hold-out
    (`anchor_holdout`); the choose and pass rows of `other` and `anchor` are checked there
    (`LIMIT_POPULATIONS`). `limit_config` is the limits' values and populations with their
    version. `diagnostics` holds figures that are printed and never checked: `choose_act` (the
    anchored priority divergence and greedy agreement where the teacher's top pick is not pass)
    by stream, the void mass's positive part and greedy void picks, identity-only void mass beside
    its baseline, G over the windows where both tops are in S on the full denominator, and G on
    fired, unfired and floor windows.

    `inside_limits` fails closed: it is true only with development windows, a tilted window, every
    limit's population present (the void limit's and, on `other` and on `anchor`, the priority and
    pass limits'), every served factor exercised and every checked limit met. Each failing case is
    named in `inside_limits_why_not`."""
    limits = limits or Limits()
    served = tuple(served) if served is not None else ANCHORED
    same_path(teacher, student)
    prep = _Prep(device, permutation_seed)
    acc = _EvalAcc(limits, served)
    pop = Population()
    for i, batch in enumerate(batches):
        if max_batches and i >= max_batches:
            break
        keep_cpu = prep.keep(batch)
        if not bool(keep_cpu.any()):
            continue
        pop.add_inputs(batch)
        pop.add(_rows(batch, keep_cpu))
        q_perm = prep.permuted(batch)
        batch = to_device(batch, device)
        keep = keep_cpu.to(device)
        t_out, s_out = forward_pair(teacher, student, batch, device, precision)
        batch, attached = _attach(batch, t_out, attach, temperature)
        if q_perm is not None:
            batch["tilt_q_perm"] = q_perm.to(device)
        prep.fill(batch, keep)
        rb = _rows(batch, keep)
        acc.add(rb, _rows(t_out, keep), _rows(s_out, keep), attached)
    out = acc.result(prep, precision, temperature)
    out["population"] = pop.fingerprint(acc.mask_digest())
    return out


def _group_masks(stream: np.ndarray, holdout: np.ndarray) -> dict:
    """Each of STREAM_GROUPS as a mask over windows."""
    stream = np.asarray(stream)
    out = {g: stream == k for g, k in STREAM_IDS.items()}
    out["anchor_holdout"] = np.asarray(holdout, dtype=bool)
    return out


# ---------------------------------------------------------------- many checkpoints on one population

# the teacher's outputs the evaluator reads (`lookahead_loss` and the tilted figures); a cache keeps these
TEACHER_KEYS = ("policy_logits", "tgt_logits", "x_logits", "bool_logit", "num_logits", "value_logit", "alloc",
                "atk_logits", "cmb_count_logits", "atk_tgt_logits", "blk_logits", "surf_logits")
CACHE_VERSION = "lookahead-devcache-v2"
OWNER_FILE = "OWNER.json"


class CacheRefused(RuntimeError):
    """A cache directory this process may not build into, or a cache it may not read."""


def _cache_file(name: str) -> bool:
    """A file a cache directory may hold: its marker, its manifest, its batches, their temporary
    files and its lock."""
    return (name in (OWNER_FILE, "manifest.json", "cache.lock", "evaluate.lock") or name.endswith(".tmp")
            or (name.startswith("batch-") and name.endswith(".pt")))


def requires_grad_digest(net) -> str:
    """The sha256 of a net's parameters' requires_grad flags, which pick its matmul kernels (`same_path`)."""
    return digest({name: bool(p.requires_grad) for name, p in net.named_parameters()})


class _CacheFiles(torch.utils.data.Dataset):
    def __init__(self, root: Path, n: int):
        self.root, self.n = Path(root), int(n)

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, i: int) -> dict:
        return torch.load(self.root / f"batch-{i:06d}.pt", map_location="cpu", weights_only=True)


class DevCache:
    """The development pass's batches and the frozen teacher's outputs on them, written once to a
    directory and read back by `evaluate_many` for every checkpoint of a grid, so a checkpoint
    costs one student forward pass and no data loading and no teacher pass.

    A batch is stored as the evaluator receives it: its tensors without the carry's inputs, before
    any key is filled (`evaluate_many` fills them as `evaluate` does), the rows kept, and the
    teacher's outputs in `TEACHER_KEYS` from the same forward pass `evaluate` runs (training mode,
    the same autocast, the student's requires_grad flags: `same_path`).

    The directory is the cache's alone. `OWNER.json`, written first, names who built it; a build
    refuses a directory that is not empty unless it carries that owner's marker, and refuses files
    a cache does not hold, so a mistaken path is never written into or cleared. `manifest.json`,
    written last and atomically, holds the population's fingerprint (`Population`, with the
    effective masks of the teacher read against itself), the input manifest it was built from
    (`lookahead_inputs.input_manifest`: the data's files, the code, the external tables, the
    device and the numerical environment) and its digest, the device, the precision, the
    requires_grad flags' digest, what built it (`meta`: the loader's arguments and the batch size)
    and the data source's report and fold membership. A directory without it is not a cache."""

    def __init__(self, root: "str | Path", workers: int = 4):
        self.root = Path(root)
        self.workers = workers  # the loader's processes reading the batch files; 0 reads them in this one
        self.manifest = json.loads((self.root / "manifest.json").read_text())
        if self.manifest.get("version") != CACHE_VERSION:
            raise CacheRefused(f"{self.root} is a cache of version {self.manifest.get('version')!r}, not {CACHE_VERSION}")

    @staticmethod
    def exists(root: "str | Path") -> bool:
        return (Path(root) / "manifest.json").exists()

    @staticmethod
    def owner_of(root: "str | Path") -> "str | None":
        f = Path(root) / OWNER_FILE
        if not f.exists():
            return None
        try:
            rec = json.loads(f.read_text())
        except ValueError:
            return None
        return rec.get("owner") if rec.get("kind") == "lookahead-devcache" else None

    @classmethod
    def claimable(cls, root: "str | Path", owner: str) -> "str | None":
        """Why `root` may not be this owner's cache directory, or None when it may: it must be
        absent, empty (a marker's own temporary file aside, left by a kill mid-write), or carry
        this owner's marker and nothing but a cache's files. Reads and writes nothing else."""
        root = Path(root)
        if not root.exists():
            return None
        if not root.is_dir():
            return f"{root} is not a directory"
        entries = sorted(p.name for p in root.iterdir()
                         if p.name not in ("cache.lock", "evaluate.lock", OWNER_FILE + ".tmp"))
        marker = cls.owner_of(root)
        if entries and marker is None:
            return (f"{root} is not empty and carries no cache marker ({OWNER_FILE}): name an empty directory, or a "
                    "cache this owner built")
        if marker is not None and marker != owner:
            return f"{root} is the cache of {marker!r}, not of {owner!r}"
        foreign = [n for n in entries if not _cache_file(n)]
        if foreign:
            return f"{root} holds files a cache does not: {foreign[:6]}"
        return None

    @classmethod
    def claim(cls, root: "str | Path", owner: str) -> None:
        """Makes `root` this owner's cache directory (`claimable`); raises `CacheRefused` before
        writing anything when it may not be."""
        root = Path(root)
        why = cls.claimable(root, owner)
        if why is not None:
            raise CacheRefused(why)
        root.mkdir(parents=True, exist_ok=True)
        if cls.owner_of(root) is None:
            (root / (OWNER_FILE + ".tmp")).unlink(missing_ok=True)
            write_json_atomic(root / OWNER_FILE, {"kind": "lookahead-devcache", "owner": owner,
                                                  "created": time.strftime("%Y-%m-%dT%H:%M:%S")})

    def check(self, *, inputs: dict, device: str, precision: str, meta: dict, owner: "str | None" = None) -> list[str]:
        """What differs between this cache and a read of it: the input manifest's keys, the
        device, the precision, `meta`'s keys and the owner. Empty when the cache may be used."""
        m = self.manifest
        out = [f"inputs.{k}" for k in differences(m.get("inputs"), inputs)]
        if m.get("inputs_sha256") != digest(m.get("inputs")):
            out.append("inputs_sha256 (the manifest does not hash to its own digest)")
        if m.get("device") != device:
            out.append(f"device ({m.get('device')} against {device})")
        if m.get("precision") != precision:
            out.append(f"precision ({m.get('precision')} against {precision})")
        built = m.get("meta") or {}
        out += [f"meta.{k}" for k in sorted(set(meta) | set(built)) if built.get(k) != meta.get(k)]
        if owner is not None and self.owner_of(self.root) != owner:
            out.append(f"owner ({self.owner_of(self.root)!r} against {owner!r})")
        return out

    def matches(self, meta: dict) -> list[str]:
        """The keys of `meta` the cache was built with otherwise."""
        built = self.manifest.get("meta") or {}
        return sorted(k for k in set(meta) | set(built) if built.get(k) != meta.get(k))

    @classmethod
    @torch.no_grad()
    def build(cls, root: "str | Path", teacher, student, batches: Iterable[dict], device: str, precision: str,
              meta: dict, *, inputs: "dict | None" = None, owner: str = "evaluate-many",
              progress_every: int = 0) -> "DevCache":
        """Runs the teacher over `batches` once and writes the cache into `root` (`claim`).
        `student` is any net of the evaluation's, whose requires_grad flags the teacher takes
        (`same_path`); `inputs` is the input manifest the batches come from."""
        root = Path(root)
        cls.claim(root, owner)
        (root / "manifest.json").unlink(missing_ok=True)
        for old in [*root.glob("batch-*"), *root.glob("*.tmp")]:
            old.unlink()
        same_path(teacher, student)
        prep = _Prep(device, None)
        pop = Population()
        acc = _EvalAcc(Limits(), ANCHORED, digest_masks=True)
        n = 0
        t0 = time.time()
        for batch in batches:
            cpu = {k: v for k, v in batch.items() if isinstance(v, torch.Tensor) and k not in CARRY_KEYS}
            keep = _Prep.keep(cpu)
            if not bool(keep.any()):
                continue
            pop.add_inputs(cpu)
            pop.add(_rows(cpu, keep))
            dev = to_device(cpu, device)
            keep_d = keep.to(device)
            with autocast(device, precision):
                t_out = teacher(dict(dev))
            t_cpu = {k: t_out[k].detach().cpu() for k in TEACHER_KEYS if k in t_out}
            tmp = root / f"batch-{n:06d}.tmp"
            torch.save({"batch": cpu, "keep": keep, "t_out": t_cpu}, tmp)
            tmp.replace(root / f"batch-{n:06d}.pt")
            prep.fill(dev, keep_d)
            rt = _rows(t_out, keep_d)
            acc.add(_rows(dev, keep_d), rt, rt, False)
            n += 1
            if progress_every and n % progress_every == 0:
                print(f"[devcache] {n} batches, {pop.windows} windows, {time.time() - t0:.0f}s", flush=True)
        source = batches
        manifest = {"version": CACHE_VERSION, "batches": n, "population": pop.fingerprint(acc.mask_digest()),
                    "stream_basis": prep.stream_basis(), "holdout_basis": prep.holdout_basis(),
                    "precision": precision, "device": device, "owner": owner,
                    "requires_grad_sha256": requires_grad_digest(student),
                    "seconds": round(time.time() - t0, 1), "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "meta": meta, "inputs": inputs, "inputs_sha256": None if inputs is None else digest(inputs),
                    "data": source.report() if isinstance(source, FromData) else None,
                    "fold": fold_identity(source)}
        write_json_atomic(root / "manifest.json", manifest)
        return cls(root)

    def __iter__(self) -> Iterator[dict]:
        loader = DataLoader(_CacheFiles(self.root, self.manifest["batches"]), batch_size=None,
                            num_workers=self.workers, pin_memory=torch.cuda.is_available(),
                            prefetch_factor=4 if self.workers else None)
        yield from loader


def fold_identity(source: Any) -> "dict | None":
    """The development fold's membership (`lookahead_data.DevPass.membership`) when the batches are
    the data module's development pass; None otherwise."""
    inner = source.source if isinstance(source, FromData) else source
    fn = getattr(inner, "membership", None)
    return fn() if callable(fn) else None


def _student_forward(student, batch: dict, device: str, precision: str) -> dict:
    with autocast(device, precision):
        return student(dict(batch))


def _bits(t: torch.Tensor) -> torch.Tensor:
    t = t.detach().cpu().contiguous().reshape(-1)
    return t.view(torch.uint8) if t.numel() else torch.empty(0, dtype=torch.uint8)


def state_equal(a: dict, b: dict) -> bool:
    """Two state dicts with the same keys and bitwise the same tensors."""
    if set(a) != set(b):
        return False
    for k, v in a.items():
        w = b[k]
        if v.shape != w.shape or v.dtype != w.dtype or not torch.equal(_bits(v), _bits(w)):
            return False
    return True


@torch.no_grad()
def evaluate_many(teacher, students: list, cache: Iterable[dict], device: str, *, precision: str = "bf16",
                  limits: "Limits | None" = None, attach: "Callable | None" = None,
                  temperature: "float | None" = None, permutation_seed: "int | None" = 0,
                  served: "tuple[str, ...] | None" = None, expect_population: "dict | None" = None,
                  expect_requires_grad: "str | None" = None, progress_every: int = 0) -> list[dict]:
    """`evaluate` for several students in one pass over a cache (`DevCache`, or any iterable of its
    items: {"batch", "keep", "t_out"}), with the same figures: each batch is moved to the device
    once, the teacher's outputs are the cached ones, and each student runs its forward pass on the
    batch as `evaluate` would. A student given as None is the teacher itself: its outputs are the
    teacher's, which a student bitwise equal to the teacher computes bitwise (`identity_guard`), so
    step zero costs no forward pass.

    The population's fingerprint is recomputed from the cached batches and, with
    `expect_population` (the cache's), every part of it must agree (RuntimeError otherwise: the
    cache is damaged or stale). With `expect_requires_grad` (the cache's) every student's flags
    must be the ones the teacher's outputs were computed with, or the kernels differ."""
    limits = limits or Limits()
    served = tuple(served) if served is not None else ANCHORED
    nets = [s for s in students if s is not None]
    for s in nets:
        same_path(teacher, s)
        if expect_requires_grad is not None and requires_grad_digest(s) != expect_requires_grad:
            raise RuntimeError("a student's requires_grad flags are not the ones the cache's teacher outputs were "
                               "computed with: its matmul kernels differ (lookahead_distill.same_path)")
    prep = _Prep(device, permutation_seed)
    accs = [_EvalAcc(limits, served, digest_masks=j == 0) for j in range(len(students))]
    pop = Population()
    t0 = time.time()
    for i, item in enumerate(cache):
        cpu, keep_cpu, t_cpu = item["batch"], item["keep"], item["t_out"]
        pop.add_inputs(cpu)
        pop.add(_rows(cpu, keep_cpu))
        q_perm = prep.permuted(cpu)
        batch = to_device(cpu, device)
        keep = keep_cpu.to(device, non_blocking=True)
        t_out = {k: v.to(device, non_blocking=True) for k, v in t_cpu.items()}
        ab, attached = _attach(dict(batch), t_out, attach, temperature)
        if q_perm is not None:
            ab["tilt_q_perm"] = q_perm.to(device)
        prep.fill(ab, keep)
        rb, rt = _rows(ab, keep), _rows(t_out, keep)
        for acc, s in zip(accs, students):
            s_out = t_out if s is None else _student_forward(s, batch, device, precision)
            acc.add(rb, rt, rt if s is None else _rows(s_out, keep), attached)
        if progress_every and (i + 1) % progress_every == 0:
            print(f"[evaluate-many] {i + 1} batches, {len(students)} checkpoints, {time.time() - t0:.0f}s", flush=True)
    fp = pop.fingerprint(accs[0].mask_digest() if accs else None)
    if expect_population is not None:
        parts = ("windows", "tilt_on_windows", "input_batches", "windows_sha256", "tilt_sha256", "inputs_sha256",
                 "masks_sha256", "sha256")
        differ = [k for k in parts if fp.get(k) != expect_population.get(k)]
        if differ:
            raise RuntimeError(f"the cache's batches read as another population than its manifest records (they "
                               f"differ in {differ}): the cache is damaged or stale")
    out = []
    for acc in accs:
        res = acc.result(prep, precision, temperature)
        res["population"] = fp
        out.append(res)
    return out


# ---------------------------------------------------------------- the comparison and the checkpoint rule


class NotPairable(ValueError):
    """Two evaluation files that are not reads of one population by one contract."""


def pairing(ev: dict) -> dict:
    """What eval files must share to be paired (`compare`) or selected among (`select`): the
    population's fingerprint (what was scored: `Population`), the teacher's sha256, both files of
    the ability table (its key-to-row map and its vectors), the fold's membership and the anchor
    hold-out's, the limits' configuration, the evaluation's precision, and the input manifest's
    digest (the data's files, the code, the external tables, the device and the numerical
    environment: `lookahead_inputs`). A part a file lacks reads None and refuses the pairing."""
    fold = ev.get("fold") or {}
    ab = ev.get("abilities_sha256") or {}
    return {"population": (ev.get("population") or {}).get("sha256"), "teacher": ev.get("teacher_sha256"),
            "abilities": ({".json": ab[".json"], ".safetensors": ab[".safetensors"]}
                          if ab.get(".json") and ab.get(".safetensors") else None),
            "fold": fold.get("sha256"), "anchor_holdout": (fold.get("anchor_holdout") or {}).get("sha256"),
            "limit_config": ev.get("limit_config"), "precision": ev.get("precision"),
            "inputs": ev.get("inputs_sha256")}


def _checked_rows(ev: dict) -> list[dict]:
    rows = list(ev.get("limits") or [])
    for g in ANCHORED_STREAMS:
        rows += [r for r in ((ev.get("by_stream") or {}).get(g) or {}).get("limits", []) if r.get("checked")]
    return [r for r in rows if r.get("checked")]


def _denominators(ev: dict) -> dict:
    """Each checked row's per-matchup denominators ([matchup, n]), by population and name."""
    return {f"{r['population']}:{r['name']}": [[m, n] for m, _, n in (r.get("by_matchup") or [])]
            for r in _checked_rows(ev)}


def check_pairable(evals: list[dict], what: str) -> None:
    """Raises `NotPairable` unless every eval file carries every part of `pairing`, all agree, and
    every checked row has the same per-matchup denominators in each."""
    if not evals:
        return
    ref, ref_path = pairing(evals[0]), evals[0].get("_path", "the first")
    ref_den = _denominators(evals[0])
    for ev in evals:
        p = pairing(ev)
        missing = [k for k, v in p.items() if v is None]
        if missing:
            raise NotPairable(f"{what}: {ev.get('_path', 'an eval file')} carries no {missing}: it cannot be paired "
                              "(re-read it with this evaluator)")
        differ = [k for k in p if p[k] != ref[k]]
        if differ:
            raise NotPairable(f"{what}: {ev.get('_path', 'an eval file')} and {ref_path} differ in {differ}: they are "
                              "not reads of one population by one contract")
        den = _denominators(ev)
        differ = sorted(k for k in set(den) | set(ref_den) if den.get(k) != ref_den.get(k))
        if differ:
            raise NotPairable(f"{what}: {ev.get('_path', 'an eval file')} and {ref_path} read the checked rows "
                              f"{differ[:6]} on other choices by matchup: they are not reads of one population")


def _row_sums(ev: dict) -> dict:
    """An eval file's figures that pair by matchup: G, G where both nets' top is in S, every pooled
    limit row's figure, and each checked row of the other and anchor streams (`<stream>:<name>`),
    each as (value, per-matchup sums, the row)."""
    out = {"G": (ev["tilted"]["G"]["mean"], ev["tilted"].get("G_by_matchup"), None),
           "G_top_in_s": (ev["tilted"]["top_in_s"]["G"]["mean"], ev["tilted"]["top_in_s"].get("G_by_matchup"), None)}
    for r in ev.get("limits", []):
        out[r["name"]] = (r["value"], r.get("by_matchup"), r)
    for g in ANCHORED_STREAMS:
        for r in ((ev.get("by_stream") or {}).get(g) or {}).get("limits", []):
            if r.get("checked"):
                out[f"{g}:{r['name']}"] = (r["value"], r.get("by_matchup"), r)
    return out


def compare_evals(a: dict, b: dict) -> dict:
    """Two eval files paired by matchup: G and every limit's figure for each, and A minus B with
    its error clustered by matchup (`paired_difference`). The two must be reads of one population
    by one contract (`check_pairable`); otherwise `NotPairable` is raised."""
    check_pairable([a, b], "compare")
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
    return {"a": _ident(a), "b": _ident(b), "same_population": True, "pairing": pairing(a), "figures": figures}


def _ident(ev: dict) -> dict:
    fit_ = ev.get("fit") or {}
    return {"path": ev.get("_path"), "step": ev.get("step"), "lr": fit_.get("lr"), "placebo_seed": fit_.get("placebo_seed"),
            "temperature": fit_.get("temperature"), "G": ev["tilted"]["G"]["mean"], "G_se": ev["tilted"]["G"]["se"],
            "inside_limits": ev.get("inside_limits"), "why_not": ev.get("inside_limits_why_not")}


CHECKPOINT_RULES = ("plan", "highest")
RULE_TEXT = {
    "plan": "among the checkpoints inside the limits, step zero included, the best G on the development fold; then "
            "the earliest in steps, the lower rate first, whose G is within one matchup-clustered standard error of "
            "the best (the best checkpoint's own error); applied once across every rate of the dose",
    "highest": "the highest G among the checkpoints inside the limits, ties to the earlier step and then the lower rate",
}


def _order(ev: dict) -> tuple:
    return (int(ev.get("step", -1)), float((ev.get("fit") or {}).get("lr") or 0.0))


def _g(ev: dict) -> "float | None":
    return ev["tilted"]["G"]["mean"]


def _bad_number(x: Any) -> bool:
    return x is not None and not (isinstance(x, (int, float)) and math.isfinite(x))


def frozen_limit(name: str) -> "float | None":
    """The frozen limit (`Limits()`) of a checked row by its name."""
    L = Limits()
    if name == "divergence:choose":
        return L.choose
    if name in ("pass_toward", "pass_away"):
        return L.pass_points
    if name == "void_mass_rise":
        return L.void
    if name.startswith("divergence:"):
        return L.factor
    return None


def verify_verdict(ev: dict, frozen: bool = False) -> None:
    """Refuses (ValueError) an eval file whose recorded verdict its own rows do not support: a
    checked row whose value is not finite or whose `ok` is not its value against its limit, or an
    `inside_limits` that disagrees with its reasons or its failing rows. With `frozen` its limit
    configuration must be the frozen limits' (`limit_config(Limits(), served)`), and so must
    every checked row's own limit (`frozen_limit`), which its `ok` is read against."""
    where = ev.get("_path") or f"step {ev.get('step')} lr {(ev.get('fit') or {}).get('lr')}"
    for r in _checked_rows(ev):
        if frozen and r.get("limit") != frozen_limit(r["name"]):
            raise ValueError(f"{where}: the checked row {r['name']} on {r['population']} records the limit "
                             f"{r.get('limit')}, not the frozen {frozen_limit(r['name'])}")
        if r.get("value") is None or _bad_number(r.get("value")):
            raise ValueError(f"{where}: the checked row {r['name']} on {r['population']} has no finite value")
        if bool(r["value"] <= r["limit"]) != bool(r["ok"]):
            raise ValueError(f"{where}: the checked row {r['name']} on {r['population']} records ok {r['ok']} for "
                             f"{r['value']} against {r['limit']}")
    failing = [r for r in _checked_rows(ev) if not r["ok"]]
    why = ev.get("inside_limits_why_not") or []
    if bool(ev.get("inside_limits")) == bool(why) or (failing and ev.get("inside_limits")):
        raise ValueError(f"{where}: inside_limits {ev.get('inside_limits')} disagrees with its reasons {why} or its "
                         f"failing rows {[r['name'] for r in failing]}")
    if frozen and ev.get("limit_config") != limit_config(Limits(), tuple(ev.get("served") or ())):
        raise ValueError(f"{where}: its limit configuration is not the frozen limits'")


def _expectations(evals: list[dict], expect: "dict | None", require_step_zero: bool) -> None:
    """The checks of `select_checkpoint` on what the eval files are (see there)."""
    for ev in evals:
        g = ev["tilted"]["G"]
        if _bad_number(g.get("mean")) or _bad_number(g.get("se")):
            raise ValueError(f"step {ev.get('step')} lr {(ev.get('fit') or {}).get('lr')}: G {g.get('mean')} +/- "
                             f"{g.get('se')} is not finite")
        verify_verdict(ev, frozen=expect is not None)
    zero = [ev for ev in evals if _order(ev)[0] == 0]
    trained = [ev for ev in evals if _order(ev)[0] != 0]
    for key, what in (("temperature", "doses"), ("placebo_seed", "fit types (a placebo among doses, or two placebos)")):
        vals = {(ev.get("fit") or {}).get(key) for ev in trained}
        if len(vals) > 1:
            raise ValueError(f"the eval files mix {what}: {sorted(vals, key=str)}")
    if expect is None:
        if require_step_zero and not zero:
            raise ValueError("no eval file of step zero: the teacher is a candidate of the rule and must be read")
        return
    if len(zero) != 1:
        raise ValueError(f"{len(zero)} eval files of step zero: the grid has one, the teacher's own read")
    z = zero[0]
    zg = z["tilted"]["G"]
    if (z.get("ckpt_sha256") is None or z.get("ckpt_sha256") != z.get("teacher_sha256")
            or (z.get("fit") or {}).get("lr") is not None or zg.get("mean") != 0.0 or zg.get("se") != 0.0):
        raise ValueError("the step-zero file is not the teacher's own read (its checkpoint is not the teacher's file, "
                         "it names a rate, or its G is not exactly zero)")
    if not z.get("inside_limits"):
        raise ValueError(f"the teacher's own read is not inside the limits ({'; '.join(z.get('inside_limits_why_not') or [])}): "
                         "the population lacks the evidence a limit needs, and no checkpoint can be selected on it")
    T, kind = expect["temperature"], expect.get("fit_type", "dose")
    for ev in trained:
        f = ev.get("fit") or {}
        got = "placebo" if f.get("placebo_seed") is not None else "dose"
        if f.get("temperature") != T or got != kind:
            raise ValueError(f"step {ev.get('step')} lr {f.get('lr')} is a {got} at T {f.get('temperature')}, not a "
                             f"{kind} at T {T}")
    want = {(int(st), float(lr)) for st in expect["steps"] if int(st) != 0 for lr in expect["lrs"]}
    have = {(int(ev.get("step", -1)), float((ev.get("fit") or {}).get("lr") or 0.0)) for ev in trained}
    if have != want:
        raise ValueError(f"the eval files are not the grid's schedule: missing {sorted(want - have)}, unexpected "
                         f"{sorted(have - want)}")
    digest_want = expect.get("contract_digest")
    if digest_want is not None:
        for ev in evals:
            f = ev.get("fit") or {}
            pos = (grid_position(None, None, None, 0) if ev is z else
                   grid_position(T, f.get("placebo_seed"), f.get("lr"), int(ev.get("step", -1))))
            if ev.get("contract_digest") != digest_want or ev.get("grid_position") != pos:
                raise ValueError(f"step {ev.get('step')} lr {f.get('lr')} is not this grid's: contract "
                                 f"{str(ev.get('contract_digest'))[:12]}, position {ev.get('grid_position')} "
                                 f"against {digest_want[:12]}, {pos}")


def select_checkpoint(evals: list[dict], rule: str = "plan", require_step_zero: bool = True,
                      expect: "dict | None" = None) -> dict:
    """The served checkpoint among one dose's eval files: every checkpoint of every rate of the
    dose's grid, the rule applied once across them all.

    "plan" is the plan's rule ("The fit"; `RULE_TEXT`): among the checkpoints inside the limits,
    the best G; then the earliest step, the lower rate first, whose G is within one
    matchup-clustered error of the best. "highest" is the highest G among them, ties to the
    earlier step and then the lower rate. Step zero (the teacher, G zero) is a candidate under
    either.

    `expect` is the grid's selection: {"temperature", "fit_type" ("dose" or "placebo"), "lrs",
    "steps" (step zero included), and optionally "contract_digest"}. With it the files must be
    exactly that schedule: one step-zero file that is the teacher's own read (its checkpoint the
    teacher's file, no rate, G exactly zero) and inside the limits, and one file of every other
    (step, rate), each of the dose and the fit type named, with the frozen limits' configuration
    and, with a contract, its digest and grid position (`grid_position`). Without it the
    selection is exploratory (`mode` says so): any subset, step zero required unless
    `require_step_zero` is false.

    Either way it refuses (ValueError) files that are not reads of one population by one contract
    (`check_pairable`), files of two doses or two fit types, two files of one (step, rate), a G or
    an error that is not finite, a verdict its rows do not support (`verify_verdict`), and, under
    "plan", a best checkpoint whose G has no error. Ties in G go to the earlier step, then the
    lower rate.

    Returns {"rule", "mode", "chosen": the eval or None, "chosen_eval_sha256" and
    "chosen_ckpt_sha256" (`chosen_digests`, None when nothing is chosen), "best", "band": the lowest G admitted,
    "candidates": how many were inside the limits, "why": when none was, "dropped" and
    "dropped_why", and "table": every checkpoint with its figures and its verdict, the reason it
    was passed over included}. The dose is dropped when no checkpoint is inside the limits, and
    when the rule serves step zero: when no checkpoint but step zero is inside the limits, when
    step zero has the best G, or when the best G is within one error of step zero's zero."""
    if rule not in CHECKPOINT_RULES:
        raise ValueError(f"the checkpoint rule is one of {CHECKPOINT_RULES}, not {rule!r}")
    if not evals:
        raise ValueError("no eval files to select among")
    check_pairable(evals, "select")
    counts = Counter(_order(ev) for ev in evals)
    dup = sorted(k for k, n in counts.items() if n > 1)
    if dup:
        raise ValueError(f"two eval files of one checkpoint (step, rate): {dup}")
    _expectations(evals, expect, require_step_zero)
    ordered = sorted(evals, key=_order)
    inside = [ev for ev in ordered if ev.get("inside_limits") and _g(ev) is not None]
    chosen = best = None
    band = se_best = None
    why = None
    if not inside:
        why = "no checkpoint is inside the limits"
    else:
        best = max(inside, key=lambda ev: (_g(ev), [-x for x in _order(ev)]))
        g_best = _g(best)
        assert g_best is not None
        se_best = best["tilted"]["G"]["se"]
        if rule == "highest":
            band, chosen = g_best, best
        else:
            if se_best is None:
                raise ValueError(f"the best checkpoint's G (step {best.get('step')}, lr "
                                 f"{(best.get('fit') or {}).get('lr')}) has no error: the rule cannot be applied")
            band = g_best - se_best
            chosen = next(ev for ev in inside if (_g(ev) or 0.0) >= band)
    dropped, dropped_why = False, None
    if chosen is None:
        dropped, dropped_why = True, "no checkpoint is inside the limits, step zero included: the dose is dropped"
    elif _order(chosen)[0] == 0:
        dropped = True
        assert best is not None
        if all(_order(ev)[0] == 0 for ev in inside):
            dropped_why = "no checkpoint but step zero is inside the limits: the dose is dropped"
        elif _order(best)[0] == 0:
            dropped_why = ("step zero, the teacher, has the best G inside the limits: no trained checkpoint inside "
                           "them gains on it, and the dose is dropped")
        else:
            dropped_why = (f"the best G inside the limits, {_g(best):+.6f} (step {best.get('step')}, lr "
                           f"{(best.get('fit') or {}).get('lr')}), is within one error ({se_best}) of step zero's "
                           "zero: the rule serves step zero, the teacher, and the dose is dropped")
    table = []
    for ev in ordered:
        g = ev["tilted"]["G"]
        row = {"step": ev.get("step"), "lr": (ev.get("fit") or {}).get("lr"), "path": ev.get("_path"),
               "G": g["mean"], "G_se": g["se"], "G_lower": None if g["mean"] is None or g["se"] is None
               else g["mean"] - g["se"], "inside_limits": bool(ev.get("inside_limits")),
               "why_not": ev.get("inside_limits_why_not") or []}
        if ev is chosen:
            row["verdict"] = "chosen"
        elif not ev.get("inside_limits"):
            row["verdict"] = "passed over: outside the limits (" + "; ".join(row["why_not"]) + ")"
        elif g["mean"] is None:
            row["verdict"] = "passed over: no G"
        elif band is not None and g["mean"] < band:
            g_best_txt = ("" if best is None or rule == "highest" else
                          f" (the best {_g(best) or 0.0:+.6f} less its error {se_best:.6f})")
            row["verdict"] = f"passed over: G {g['mean']:+.6f} is under the band {band:+.6f}{g_best_txt}"
        else:
            assert chosen is not None
            row["verdict"] = (f"passed over: within the band, after the chosen checkpoint (step {chosen.get('step')}, "
                              f"lr {(chosen.get('fit') or {}).get('lr')}) in the order of steps, the lower rate first"
                              if rule == "plan" else
                              "passed over: G equal to the best's, a later step or a higher rate")
        table.append(row)
    mode = ("grid: the expected schedule, dose and fit type, complete" if expect is not None else
            "exploratory: no expected schedule was given; this is not a grid's selection")
    eval_sha, ckpt_sha = (None, None) if chosen is None else chosen_digests(chosen, verify=expect is not None)
    return {"rule": rule, "rule_text": RULE_TEXT[rule], "mode": mode, "expect": expect, "chosen": chosen,
            "best": best, "band": band, "candidates": len(inside), "why": why, "dropped": dropped,
            "dropped_why": dropped_why, "table": table, "pairing": pairing(ordered[0]),
            "chosen_eval_sha256": eval_sha, "chosen_ckpt_sha256": ckpt_sha}


def chosen_digests(chosen: dict, verify: bool = False) -> "tuple[str | None, str | None]":
    """The chosen evaluation's file sha256 (of the file at its `_path`, when it has one) and its
    checkpoint's sha256 (`ckpt_sha256`, which the evaluator computed from the file it read).

    With `verify` (the grid's selection) the files present are checked (ValueError otherwise):
    the evaluation file must read back as the evaluation selected, and the checkpoint file at its
    `ckpt` path must hash to its `ckpt_sha256`. A selection published with both digests binds the
    served checkpoint to the evaluation it was chosen on, so a later substitution of either, with
    the completion record and the evaluation rewritten to match, is caught at the handoff."""
    path = chosen.get("_path")
    eval_sha = sha256_file(path) if path and Path(path).is_file() else None
    ckpt_sha = chosen.get("ckpt_sha256")
    if verify:
        where = path or f"step {chosen.get('step')} lr {(chosen.get('fit') or {}).get('lr')}"
        if path and eval_sha is not None and json.loads(Path(path).read_text()) != {
                k: v for k, v in chosen.items() if k != "_path"}:
            raise ValueError(f"{where}: the chosen evaluation file on disk is not the evaluation selected")
        ck = chosen.get("ckpt")
        if ck and Path(ck).is_file() and sha256_file(ck) != ckpt_sha:
            raise ValueError(f"{where}: the chosen checkpoint {ck} does not hash to the evaluation's ckpt_sha256")
    return eval_sha, ckpt_sha


def selection_report(sel: dict) -> dict:
    """`select_checkpoint`'s result as JSON."""
    return {**{k: v for k, v in sel.items() if k not in ("chosen", "best")},
            "chosen": None if sel["chosen"] is None else _ident(sel["chosen"]),
            "best": None if sel["best"] is None else _ident(sel["best"])}


def print_selection(sel: dict, label: str) -> None:
    print(f"[select] {label}: {len(sel['table'])} checkpoints, {sel['candidates']} inside the limits; rule {sel['rule']}"
          + ("" if sel["band"] is None else f", band {sel['band']:+.6f}") + f"; {sel['mode']}")
    for r in sel["table"]:
        print(f"[select]   lr {r['lr']} step {r['step']}: G {_fmt(r['G'], r['G_se'])} inside {r['inside_limits']}: "
              f"{r['verdict']}")
    ch = sel["chosen"]
    if sel["dropped"]:
        print(f"[select] {label}: DROPPED: {sel['dropped_why']}")
    else:
        assert ch is not None
        print(f"[select] {label}: serves step {ch.get('step')} lr {(ch.get('fit') or {}).get('lr')} "
              f"({ch.get('ckpt') or ch.get('_path')}): G {_fmt(_g(ch), ch['tilted']['G']['se'])}")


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
    print(f"[compare]   {'figure':<28} {'A':>12} {'B':>12} {'A - B':>26}  limit   ok A/B  checked")
    for name, f in c["figures"].items():
        ok = "-" if f["ok_a"] is None and f["ok_b"] is None else f"{f['ok_a']}/{f['ok_b']}"
        print(f"[compare]   {name:<28} {_fmt(f['a']):>12} {_fmt(f['b']):>12} {_fmt(f['diff'], f['se']):>26}  "
              f"{'-' if f['limit'] is None else f['limit']:<7} {ok:<11} {f['checked']}")


def compare_main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(
        prog="lookahead_distill compare",
        description="Pair two sets of eval files by matchup: the checkpoint the rule selects from each, then each "
                    "step the two share (or --step). Files that are not reads of one population by one contract "
                    "(population, teacher, fold, limit configuration) are refused.")
    ap.add_argument("a", help="eval files of A (the dose): a comma list of files, globs or directories")
    ap.add_argument("b", help="eval files of B (the placebo, or another dose), the same way")
    ap.add_argument("--rule", default="plan", choices=CHECKPOINT_RULES,
                    help="plan: the earliest inside the limits within one error of the best G; highest: the best G")
    ap.add_argument("--step", type=int, default=None, help="the fixed step to compare at (default every shared step)")
    ap.add_argument("--json", default=None, help="write the comparison here")
    a = ap.parse_args(argv)
    sides = {"A": load_evals(a.a), "B": load_evals(a.b)}
    try:
        check_pairable(sides["A"] + sides["B"], "compare")
    except NotPairable as e:
        raise SystemExit(f"[compare] refused: {e}") from None
    report: dict = {"rule": a.rule, "selected": {}, "fixed_step": []}
    chosen = {}
    for side, evals in sides.items():
        try:
            sel = select_checkpoint(evals, a.rule)
        except ValueError as e:
            raise SystemExit(f"[compare] refused to select on {side}: {e}") from None
        chosen[side] = sel["chosen"]
        print_selection(sel, side)
        report["selected"][side] = selection_report(sel)
    if chosen["A"] is not None and chosen["B"] is not None:
        c = compare_evals(chosen["A"], chosen["B"])
        print_comparison(c, f"the checkpoints the {a.rule} rule selects")
        report["selected"]["comparison"] = c
    else:
        why = "; ".join(f"{s}: {report['selected'][s]['why']}" for s in ("A", "B") if chosen[s] is None)
        print(f"[compare] no comparison of selected checkpoints: {why}")

    def key(ev: dict) -> tuple:
        return (int(ev.get("step", -1)), (ev.get("fit") or {}).get("lr"))

    def wanted(step: int) -> bool:  # step zero is the teacher on both sides unless asked for
        return step == a.step if a.step is not None else step != 0

    ka = {key(ev): ev for ev in sides["A"] if wanted(key(ev)[0])}
    kb = {key(ev): ev for ev in sides["B"] if wanted(key(ev)[0])}
    shared = sorted(set(ka) & set(kb), key=lambda k: (k[0], k[1] or 0.0))
    note = None
    if not shared and ka and kb:
        rates = {side: sorted({k[1] for k in keys}, key=lambda r: r or 0.0) for side, keys in (("A", ka), ("B", kb))}
        if len(rates["A"]) == 1 and len(rates["B"]) == 1:  # one rate on each side: pair by step alone
            ka, kb = {(k[0], None): e for k, e in ka.items()}, {(k[0], None): e for k, e in kb.items()}
            shared = sorted(set(ka) & set(kb), key=lambda k: k[0])
            note = f"one rate a side (A {rates['A'][0]}, B {rates['B'][0]}): paired by step alone"
        else:
            note = (f"no (step, rate) both sides share, and a side has several rates (A {rates['A']}, B "
                    f"{rates['B']}): pairing by step alone would be ambiguous")
    if note:
        print(f"[compare] {note}")
        report["fixed_step_note"] = note
    for k in shared:
        c = compare_evals(ka[k], kb[k])
        print_comparison(c, f"at the fixed step {k[0]}" + ("" if k[1] is None else f", lr {k[1]}"))
        report["fixed_step"].append(c)
    if not shared:
        print("[compare] no step that both sides share" + ("" if a.step is None else f" at step {a.step}"))
    if a.json:
        write_json_atomic(a.json, report)


def select_main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(
        prog="lookahead_distill select",
        description="The plan's checkpoint rule, applied once across every eval file of one dose's grid (every "
                    "rate, every checkpoint, step zero included). It writes every candidate's figures and the "
                    "reason each was passed over, and says when the dose is dropped.")
    ap.add_argument("evals", help="the dose's eval files: a comma list of files, globs or directories")
    ap.add_argument("--rule", default="plan", choices=CHECKPOINT_RULES)
    ap.add_argument("--label", default="dose", help="the dose's name in the output")
    ap.add_argument("--json", default=None, help="write the selection here")
    ap.add_argument("--temperature", type=float, default=None, help="the grid's dose: every trained file must be of it")
    ap.add_argument("--fit-type", default="dose", choices=("dose", "placebo"))
    ap.add_argument("--lrs", default=None, help="the grid's rates, comma-separated: every one must be there")
    ap.add_argument("--steps", default=None, help="the grid's checkpoints, step zero included, comma-separated")
    ap.add_argument("--contract-digest", default=None, help="the grid's contract: every file must carry it")
    ap.add_argument("--exploratory", action="store_true",
                    help="select among whatever files are given, without an expected schedule (labelled so)")
    a = ap.parse_args(argv)
    grid = (a.temperature, a.lrs, a.steps)
    if a.exploratory == any(x is not None for x in grid) or (not a.exploratory and None in grid):
        ap.error("give the grid's --temperature, --lrs and --steps, or --exploratory (not both)")
    expect = None if a.exploratory else {
        "temperature": a.temperature, "fit_type": a.fit_type, "lrs": [float(x) for x in a.lrs.split(",") if x],
        "steps": [int(x) for x in a.steps.split(",") if x], "contract_digest": a.contract_digest}
    if expect is not None and (not expect["lrs"] or not [s for s in expect["steps"] if s != 0]
                               or 0 not in expect["steps"]):
        ap.error("--lrs needs a rate and --steps needs step zero and a trained step")
    evals = load_evals(a.evals)
    try:
        sel = select_checkpoint(evals, a.rule, expect=expect)
    except ValueError as e:
        raise SystemExit(f"[select] refused: {e}") from None
    print_selection(sel, a.label)
    if a.json:
        write_json_atomic(a.json, {"label": a.label, **selection_report(sel)})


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


def _dev_loader_args(loader_args: dict) -> dict:
    """The loader arguments the development pass takes (the factory's own, not the training loader's)."""
    return {k: v for k, v in loader_args.items() if k in data_keywords("dev") and k != "counts"}


def eval_record(res: dict, *, ckpt: str, ck: "dict | None", step: int, teacher: str, teacher_sha256: str,
                abilities: str, runs: list[str], stores: "str | None", anchor_root: "str | None", loader_args: dict,
                data: "dict | None", fold: "dict | None", seconds: float, evaluator: dict,
                ckpt_sha256: "str | None" = None, inputs_sha256: "str | None" = None,
                contract_digest: "str | None" = None, position: "dict | None" = None) -> dict:
    """An evaluation file: what was read, by what and on what, then `evaluate`'s figures. `fold`,
    `population`, `teacher_sha256`, `abilities_sha256`, `limit_config`, `precision` and
    `inputs_sha256` are what `compare` and `select` pair on (`pairing`); a grid's evaluation carries
    its contract's digest and its `grid_position` (dose, fit type, rate, step)."""
    prov = ((ck or {}).get("config") or {}).get("lookahead_distill") or {}
    return {"ckpt": ckpt, "ckpt_sha256": ckpt_sha256, "step": int(step), "teacher": teacher,
            "teacher_sha256": teacher_sha256, "abilities": abilities, "abilities_sha256": abilities_sha256(abilities),
            "fit": {k: prov.get(k) for k in ("temperature", "lr", "placebo_seed", "precision", "synthetic_tilt")},
            "contract_digest": contract_digest, "grid_position": position, "inputs_sha256": inputs_sha256,
            "runs": runs, "stores": stores, "anchor_root": anchor_root, "loader_args": loader_args,
            "seconds": round(seconds, 1), "evaluator": evaluator, "data": data, "fold": fold, **res}


def checkpoint_position(ck: "dict | None", step: int) -> dict:
    """A checkpoint's grid position from its provenance; the teacher's own read when `ck` is None."""
    if ck is None:
        return grid_position(None, None, None, 0)
    prov = (ck.get("config") or {}).get("lookahead_distill") or {}
    return grid_position(prov.get("temperature"), prov.get("placebo_seed"), prov.get("lr"), int(step))


def print_eval(res: dict, path: "str | Path") -> None:
    """An evaluation's figures as the log reads them: G, every limit row checked or not, the by-stream
    figures, and the diagnostics."""
    g = res["tilted"]["G"]
    print(f"[lookahead] {res['windows']} windows, {res['tilted_windows']} tilted; G {g['mean']} +/- {g['se']} "
          f"on {g['clusters']} matchups; inside limits: {res['inside_limits']} -> {path}")
    rows = res["limits"] + [r for s in ANCHORED_STREAMS for r in res["by_stream"][s]["limits"] if r["checked"]]
    for r in rows:
        se = "-" if r["se"] is None else f"{r['se']:.5f}"
        mark = ("ok   " if r["ok"] else "LIMIT") if r["checked"] else "(not checked)"
        print(f"[lookahead] {mark} {r['name']} on {r['population']}: {r['value']:.5f} (se {se}, "
              f"{r['windows']} windows, {r['choices']} choices) against {r['limit']}")
    for s in STREAM_GROUPS:
        sub = res["by_stream"][s]
        figs = ", ".join(f"{r['name'].removeprefix('divergence:')} {r['value']:.5f}{'' if r['ok'] else ' (over)'}"
                         for r in sub["limits"])
        print(f"[lookahead] {s}: {sub['windows']} windows{' (' + sub['basis'] + ')' if 'basis' in sub else ''}; "
              f"{figs or 'nothing read'}")
    d = res.get("diagnostics") or {}
    act = {k: v for k, v in (d.get("choose_act") or {}).items() if isinstance(v, dict)}
    if act:
        print("[lookahead] diagnostic, not checked: choose_act (teacher's top is not pass): " + "; ".join(
            f"{k} {_fmt(v['kl'], v['se'])} agree {_fmt(v['agree'], digits=4)} n {v['n']}" for k, v in act.items()))
    for key in ("void", "identity_void"):
        v = d.get(key) or {}
        if v.get("basis", "unavailable") == "unavailable":
            print(f"[lookahead] diagnostic, not checked: {key}: unavailable")
            continue
        pk = v.get("greedy_picks") or {}
        print(f"[lookahead] diagnostic, not checked: {key}: teacher mass "
              f"{_fmt((v.get('teacher') or {}).get('mean'), digits=6)}, rise "
              f"{_fmt((v.get('rise') or {}).get('mean'), digits=6)}, positive part "
              f"{_fmt((v.get('positive_part') or {}).get('mean'), digits=6)}; greedy picks teacher "
              f"{pk.get('teacher', '-')} -> student {pk.get('student', '-')} of {pk.get('windows', '-')} windows")
    gb = d.get("G_both_tops_in_s")
    if gb:
        print(f"[lookahead] diagnostic, not checked: G over windows with both tops in S, full denominator: "
              f"{_fmt(gb['mean'], gb['se'])} ({gb['windows_both']} of {gb['n']} windows); "
              + "; ".join(f"{k.removeprefix('G_')} {_fmt(d[k]['mean'], d[k]['se'])} n {d[k]['n']}"
                          for k in ("G_fired", "G_unfired", "G_floor", "G_not_floor") if d.get(k)))
    print(f"[lookahead] X: {json.dumps(res['x_factor'])}; unexercised: {res['unexercised'] or 'none'}; "
          f"unavailable: {res['limits_unavailable'] or 'none'}; why not inside: {res['inside_limits_why_not']}")


def _source_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--teacher", required=True, help="the checkpoint the student starts from and is anchored to")
    ap.add_argument("--abilities", required=True,
                    help="ability table stem, the one the teacher is served with (its config names an older one)")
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
    ap.add_argument("--batch", type=int, default=256,
                    help="windows a batch (with --runs, the sum of the three streams' counts)")
    ap.add_argument("--precision", default="bf16", choices=PRECISIONS,
                    help="bf16 (the server's and the RL trainer's autocast) or fp32, for both nets")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--device", default="cuda",
                    help="cuda (the default; refused when CUDA is not there), cpu (asked for by name), or auto")
    ap.add_argument("--contract", default=None,
                    help="a fit grid's contract.json: the inputs and settings are checked against it, and every "
                         "checkpoint, completion record and evaluation carries its digest")


def _limit_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--permutation-seed", type=int, default=0,
                    help="the seed of the permutation sanity check (no verdict)")
    ap.add_argument("--limit-choose", type=float, default=Limits.choose)
    ap.add_argument("--limit-factor", type=float, default=Limits.factor)
    ap.add_argument("--limit-void", type=float, default=Limits.void)
    ap.add_argument("--limit-pass", type=float, default=Limits.pass_points)


def contract_settings(contract: dict, *, precision: str, batch: int, seed: int, loader_args: dict,
                      temperature: "float | None" = None, lr: "float | None" = None,
                      placebo_seed: "int | None" = None, steps: "int | None" = None,
                      save_every: "int | None" = None, warmup: "int | None" = None,
                      clip: "float | None" = None) -> list[str]:
    """The settings of a fit or an evaluation that are not the contract's (its `grid` and
    `loader_args`, as `scripts/lookahead_fit_grid.py` writes them); a setting given as None is not
    checked."""
    g = contract.get("grid") or {}
    out = []
    for name, have, want in (("precision", precision, g.get("precision")), ("batch", batch, g.get("batch")),
                             ("seed", seed, g.get("seed")), ("loader_args", loader_args, contract.get("loader_args")),
                             ("steps", steps, g.get("steps")), ("save_every", save_every, g.get("save_every")),
                             ("warmup", warmup, g.get("warmup")), ("clip", clip, g.get("clip"))):
        if have is not None and have != want:
            out.append(f"{name} {have!r} (the contract's {want!r})")
    if temperature is not None and temperature not in (g.get("doses") or []):
        out.append(f"temperature {temperature} (the contract's doses {g.get('doses')})")
    if lr is not None and lr not in (g.get("lrs") or []):
        out.append(f"lr {lr} (the contract's rates {g.get('lrs')})")
    if placebo_seed is not None and g.get("fit_type", "dose") != "placebo":
        out.append(f"placebo_seed {placebo_seed} (the contract's fits are {g.get('fit_type', 'dose')})")
    return out


def evaluate_many_main(argv: list[str]) -> None:
    ap = argparse.ArgumentParser(
        prog="lookahead_distill evaluate-many",
        description="Read many checkpoints against the teacher on the development fold in one process: the "
                    "development batches and the teacher's outputs are built once into --cache (DevCache) and "
                    "reused, a group of checkpoints shares each pass over it, and the teacher's own step zero "
                    "(--teacher-eval) costs no forward pass. The figures are evaluate's. The input manifest "
                    "(lookahead_inputs) is computed afresh and a cache built from other inputs is refused.")
    _source_args(ap)
    _limit_args(ap)
    ap.add_argument("--cache", required=True, help="the development cache's directory (built when absent)")
    ap.add_argument("--cache-owner", default="evaluate-many",
                    help="who owns the cache directory (its OWNER.json): a build into a directory another owner "
                         "marked, or into a directory with other files, is refused")
    ap.add_argument("--rebuild-cache", action="store_true", help="build this owner's cache again even when it is there")
    ap.add_argument("--build-only", action="store_true", help="build the cache (or check it) and stop")
    ap.add_argument("--ckpts", default="", help="comma list of student checkpoints to read")
    ap.add_argument("--out-pattern", default="{dir}/eval-{step}.json",
                    help="each checkpoint's eval file: {dir} its directory, {name} that directory's name, {step} "
                         "its step, {stem} its file's stem")
    ap.add_argument("--teacher-eval", default=None,
                    help="also read the teacher itself as step zero, into this file")
    ap.add_argument("--group", type=int, default=8, help="checkpoints a pass over the cache reads together")
    ap.add_argument("--temperature", type=float, default=None,
                    help="with a temperature the tilted factor's divergence from its target is read too")
    ap.add_argument("--progress-every", type=int, default=500, help="a progress line every N batches; 0 for none")
    a = ap.parse_args(argv)
    runs = [r for r in (a.runs or "").split(",") if r]
    if not runs or not (a.stores or a.anchor_root):
        ap.error("evaluate-many reads lookahead_data's development pass: give --runs and --stores or --anchor-root")
    try:
        loader_args = _loader_args(a.loader_arg)
    except ValueError as e:
        ap.error(str(e))
    unknown = sorted(set(loader_args) - (data_keywords("dev") - {"counts"}))
    if unknown:
        ap.error(f"the development pass takes no loader argument {unknown} (a training loader's argument does not "
                 f"apply to it); it takes {sorted(data_keywords('dev') - {'counts'})}")
    dev_args = _dev_loader_args(loader_args)
    torch.manual_seed(a.seed)
    device = resolve_device(a.device)
    teacher, base, tcfg, _ = load_nets(a.teacher, device, a.abilities)
    teacher_sha = sha256_file(a.teacher)
    anchor_root = None if a.stores else a.anchor_root
    inputs = input_manifest(runs=runs, stores=a.stores, anchor_root=anchor_root, teacher=a.teacher,
                            abilities=a.abilities, tcfg=tcfg, device=device, precision=a.precision)
    inputs_sha = digest(inputs)
    contract, cdigest = load_contract(a.contract) if a.contract else (None, None)
    if contract is not None:
        check_inputs(contract.get("inputs"), inputs, "evaluate-many against the grid's contract")
        differ = contract_settings(contract, precision=a.precision, batch=a.batch, seed=a.seed, loader_args=loader_args)
        if differ:
            raise SystemExit(f"[evaluate-many] the settings are not the contract's: {differ}")
    meta = {"loader_args": dev_args, "batch": a.batch}
    root = Path(a.cache)
    from anvil.runs import DirLocked, hold_dir_lock

    why = DevCache.claimable(root, a.cache_owner)
    if why is not None and not DevCache.exists(root):
        raise SystemExit(f"[evaluate-many] refused: {why}")
    root.mkdir(parents=True, exist_ok=True)
    try:  # one evaluate-many a cache at a time; held for the process's life
        lock = hold_dir_lock(root, "evaluate.lock")  # noqa: F841
    except DirLocked as e:
        raise SystemExit(f"[evaluate-many] refused: another evaluate-many holds the cache: {e}") from None
    try:
        if DevCache.exists(root) and not a.rebuild_cache:
            cache = DevCache(root)
            differ = cache.check(inputs=inputs, device=device, precision=a.precision, meta=meta, owner=a.cache_owner)
            if differ:
                shown = ", ".join(differ[:12]) + (f" and {len(differ) - 12} more" if len(differ) > 12 else "")
                raise SystemExit(f"[evaluate-many] the cache at {root} is not a cache of these inputs and settings "
                                 f"(it differs in {shown}); it is never read across them: --rebuild-cache, or another "
                                 "--cache")
            print(f"[evaluate-many] cache {root}: {cache.manifest['batches']} batches, population "
                  f"{cache.manifest['population']['sha256'][:12]}, inputs {inputs_sha[:12]}, built in "
                  f"{cache.manifest['seconds']}s", flush=True)
        else:
            source = data_batches("dev", tcfg, a.abilities, a.batch, a.seed, runs=runs, stores=a.stores,
                                  anchor_root=anchor_root, **dev_args)
            cache = DevCache.build(root, teacher, base, source, device, a.precision, meta, inputs=inputs,
                                   owner=a.cache_owner, progress_every=a.progress_every)
            print(f"[evaluate-many] cache built at {root}: {cache.manifest['batches']} batches, "
                  f"{cache.manifest['population']['windows']} windows in {cache.manifest['seconds']}s", flush=True)
    except CacheRefused as e:
        raise SystemExit(f"[evaluate-many] refused: {e}") from None
    if a.build_only:
        return
    limits = Limits(a.limit_choose, a.limit_factor, a.limit_void, a.limit_pass)
    served = served_factors(tcfg.get("surface_tasks"))
    attach = resolve_attach_tilt()
    man = cache.manifest
    jobs: list[tuple[str, "str | None"]] = []  # (what, checkpoint path or None for the teacher)
    if a.teacher_eval:
        jobs.append((a.teacher_eval, None))
    for ck in [c for c in a.ckpts.split(",") if c]:
        jobs.append(("", ck))
    teacher_sd = {k: v for k, v in teacher.state_dict().items()}
    common = dict(teacher=a.teacher, teacher_sha256=teacher_sha, abilities=a.abilities, runs=runs, stores=a.stores,
                  anchor_root=a.anchor_root, loader_args=loader_args, data=man.get("data"), fold=man.get("fold"),
                  inputs_sha256=inputs_sha, contract_digest=cdigest)
    group_n = max(1, a.group)
    for start in range(0, len(jobs), group_n):
        group = jobs[start:start + group_n]
        nets: list = []
        meta_rows: list[dict] = []
        for out_path, ck_path in group:
            if ck_path is None:
                nets.append(None)
                meta_rows.append({"ckpt": a.teacher, "ck": None, "step": 0, "out": Path(out_path), "sha": teacher_sha,
                                  "kind": "the teacher itself", "position": checkpoint_position(None, 0)})
                continue
            ck = torch.load(ck_path, map_location="cpu", weights_only=False)
            step = int(ck.get("step", -1))
            prov = (ck.get("config") or {}).get("lookahead_distill") or {}
            if cdigest is not None and prov.get("contract_digest") != cdigest:
                raise SystemExit(f"[evaluate-many] {ck_path} was not fitted under this contract (its contract "
                                 f"{str(prov.get('contract_digest'))[:12]}, this one {cdigest[:12]})")
            same = state_equal(ck["model"], teacher_sd)
            if same:
                nets.append(None)
            else:
                net = copy.deepcopy(base)
                net.load_state_dict(ck["model"])
                nets.append(net)
            p = Path(ck_path)
            out = Path(a.out_pattern.format(dir=p.parent, name=p.parent.name, step=step, stem=p.stem))
            meta_rows.append({"ckpt": ck_path, "ck": {"config": ck.get("config")}, "step": step, "out": out,
                              "sha": sha256_file(ck_path), "position": checkpoint_position(ck, step),
                              "kind": "bitwise the teacher: read on its outputs" if same else "a student"})
            del ck
        t0 = time.time()
        results = evaluate_many(teacher, nets, cache, device, precision=a.precision, limits=limits, attach=attach,
                                temperature=a.temperature, permutation_seed=a.permutation_seed, served=served,
                                expect_population=man["population"],
                                expect_requires_grad=man.get("requires_grad_sha256"),
                                progress_every=a.progress_every)
        secs = time.time() - t0
        real = sum(n is not None for n in nets)
        for m, res in zip(meta_rows, results):
            rec = eval_record(res, ckpt=m["ckpt"], ck=m["ck"], step=m["step"], ckpt_sha256=m["sha"],
                              seconds=secs / len(group), position=m["position"],
                              evaluator={"path": "evaluate_many", "cache": str(root), "group": len(group),
                                         "students_run": real, "pass_seconds": round(secs, 1), "student": m["kind"]},
                              **common)
            write_json_atomic(m["out"], rec)
            g = rec["tilted"]["G"]
            print(f"[eval] step {rec['step']} lr {rec['fit']['lr']} T {rec['fit']['temperature']}: G {_fmt(g['mean'], g['se'])}"
                  f" inside {rec['inside_limits']}"
                  + ("" if rec["inside_limits"] else f" ({'; '.join(rec['inside_limits_why_not'])})")
                  + f" -> {m['out']} ({len(group)} in {secs:.0f}s, {real} student forward passes)", flush=True)
        del nets
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def main(argv: "list[str] | None" = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    sub = {"compare": compare_main, "select": select_main, "evaluate-many": evaluate_many_main}
    if argv[:1] and argv[0] in sub:
        sub[argv[0]](argv[1:])
        return
    ap = argparse.ArgumentParser(epilog="lookahead_distill {compare,select,evaluate-many} --help: pair eval files, "
                                        "apply the checkpoint rule, or read many checkpoints in one process")
    _source_args(ap)
    _limit_args(ap)
    ap.add_argument("--out", required=True)
    ap.add_argument("--games-per-pair", type=int, default=2, help="with --stores alone: games per deck pair")
    ap.add_argument("--max-games", type=int, default=None, help="with --stores alone: this many games by --seed")
    ap.add_argument("--synthetic-tilt", type=float, default=0.0, metavar="SHARE",
                    help="with --stores alone: a made-up tilt over this share of priority windows (smokes only)")
    ap.add_argument("--temperature", type=float, default=None, help="the tilt's temperature (the dose)")
    ap.add_argument("--placebo-seed", type=int, default=None,
                    help="a placebo fit: each tilted window's values permuted within S by (seed, game, decision)")
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--warmup", type=int, default=150)
    ap.add_argument("--steps", type=int, default=4000)
    ap.add_argument("--save-every", type=int, default=500, help="a checkpoint every N steps; step zero is saved too")
    ap.add_argument("--clip", type=float, default=1.0, help="gradient-norm clip; 0 turns it off")
    ap.add_argument("--workers", type=int, default=8,
                    help="with --stores alone: loader workers; ignored with --runs, whose workers are "
                         "--loader-arg workers=[TILT,OTHER,ANCHOR]")
    ap.add_argument("--shuffle-buffer", type=int, default=16384, help="with --stores alone: windows, per worker")
    ap.add_argument("--log-every", type=int, default=50)
    ap.add_argument("--eval-only", default=None, metavar="CKPT",
                    help="only read this student checkpoint against the teacher on the development fold")
    ap.add_argument("--eval-out", default=None, help="with --eval-only: the JSON's path (default <out>/eval.json)")
    ap.add_argument("--eval-batches", type=int, default=0, help="with --eval-only: stop after N batches; 0 reads all")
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
    device = resolve_device(a.device)
    teacher, student, tcfg, tstep = load_nets(a.teacher, device, a.abilities)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    anchor_root = a.anchor_root if not a.stores else None
    inputs = input_manifest(runs=runs, stores=a.stores, anchor_root=anchor_root, teacher=a.teacher,
                            abilities=a.abilities, tcfg=tcfg, device=device, precision=a.precision)
    inputs_sha = digest(inputs)
    contract, cdigest = load_contract(a.contract) if a.contract else (None, None)
    if contract is not None:
        check_inputs(contract.get("inputs"), inputs, "the fit against the grid's contract")
        differ = contract_settings(contract, precision=a.precision, batch=a.batch, seed=a.seed,
                                   loader_args=loader_args, **({} if a.eval_only else dict(
                                       temperature=a.temperature, lr=a.lr, placebo_seed=a.placebo_seed,
                                       steps=a.steps, save_every=a.save_every, warmup=a.warmup, clip=a.clip)))
        if differ:
            raise SystemExit(f"[lookahead] the settings are not the contract's: {differ}")

    def source(split: str) -> Iterable[dict]:
        if runs:
            # the development pass takes the factory's own keywords alone (not the training loader's)
            kw = loader_args if split == "train" else _dev_loader_args(loader_args)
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
        res = eval_record(res, ckpt=a.eval_only, ck=ck, step=int(ck.get("step", -1)), teacher=a.teacher,
                          teacher_sha256=sha256_file(a.teacher), abilities=a.abilities, runs=runs, stores=a.stores,
                          anchor_root=a.anchor_root, loader_args=loader_args,
                          data=batches.report() if isinstance(batches, FromData) else None,
                          fold=fold_identity(batches), seconds=time.time() - t0, evaluator={"path": "evaluate"},
                          ckpt_sha256=sha256_file(a.eval_only), inputs_sha256=inputs_sha, contract_digest=cdigest,
                          position=checkpoint_position(ck, int(ck.get("step", -1))))
        path = Path(a.eval_out) if a.eval_out else out_dir / "eval.json"
        write_json_atomic(path, res)
        print_eval(res, path)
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
        "inputs_sha256": inputs_sha, "contract_digest": cdigest,
        "grid_position": grid_position(a.temperature, a.placebo_seed, a.lr, None),
    }
    write_json_atomic(out_dir / "config.json", {**provenance, **{k: v for k, v in vars(a).items() if k not in provenance}})
    print(f"[lookahead] teacher step {tstep}", flush=True)
    res = fit(teacher, student, batches, out_dir, tcfg, a.abilities, steps=a.steps, lr=a.lr, warmup=a.warmup,
              save_every=a.save_every, clip=a.clip, temperature=a.temperature, precision=a.precision, device=device,
              provenance=provenance, attach=attach, log_every=a.log_every, placebo_seed=a.placebo_seed)
    print(f"[lookahead] done: {res['step']} steps, {res['windows']} windows, {res['tilted']} tilted, "
          f"{res['nonfinite']} non-finite, {res['steps_per_s']:.2f} step/s", flush=True)
    if res["step"] != a.steps:
        raise SystemExit(f"[lookahead] the fit ended at step {res['step']} of {a.steps}: the batches ran out; no "
                         "completion record is written")
    # the completion record binds every checkpoint the fit wrote, by its sha256, to the contract
    checkpoints = {str(st): sha256_file(out_dir / f"step-{st}.pt") for st in fit_schedule(a.steps, a.save_every)}
    write_json_atomic(out_dir / "done.json", {
        **res, "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), "steps_expected": a.steps,
        "contract_digest": cdigest, "inputs_sha256": inputs_sha, "grid_position": provenance["grid_position"],
        "checkpoints": checkpoints})


if __name__ == "__main__":
    main()
