"""The lookahead pilot's fit grid (docs/design/v2-lookahead-pilot.md, "The fit"; registry O-010).

For the generation's searched runs: both doses (T 0.05 and 0.025), learning rates 3e-6, 1e-5 and
3e-5, each fit from `iter-405`'s model weights with a fresh AdamW at weight decay zero, a 150-step
warm-up, batch 256 (64 tilted, 64 other, 128 anchor windows), checkpoints every 500 steps to 4,000
with step zero; then every checkpoint read on the development fold by the many-checkpoint
evaluator, and the plan's checkpoint rule applied once per dose across its three rates.

    uv run python -m anvil.runs launch --name <name> --dir data/runs/<out> --launched-by '<who> [<ref>]' \\
        --resume-on-gone -- uv run python scripts/lookahead_fit_grid.py \\
        --runs data/runs/<gen-s0>,data/runs/<gen-s1> --out data/runs/<out>

What the trainer does (anvil.training.lookahead_distill): the warm-up is linear, the rate at step s
being lr * min(1, (s + 1) / warmup), and constant after it (no decay); the optimizer is AdamW with
weight decay 0.0 over the trainable parameters alone; the student is built from the teacher
checkpoint's `model` weights alone (no optimizer state); the pointer's ability projection
(`cand_abil_proj.*`, refused unless zero), the value head and the allocation head are frozen
(`FROZEN_PREFIXES`), with every head the teacher does not serve (`UNSERVED_PREFIXES`); the gradient
norm is clipped at 1.0.

The contract. `contract.json` is written once and never again: the input manifest
(`anvil.training.lookahead_inputs`: the runs' and the anchor stores' files by sha256, the expanded
store list, the teacher, both files of the ability table, the embedding table, the pool manifest,
the code of the model, loader, features, target, loss, trainer and this driver, the device and the
numerical environment), every setting of the grid, the limits' configuration with its version, the
checkpoint rule, the seeds and the output and cache paths. Its digest is the contract's name. Every
launch recomputes it and refuses to go on when it differs (it names the keys), and the trainer and
the evaluator recompute the input manifest themselves and refuse a difference before they train or
read a cached output. The grid runs on the GPU; a CPU run is asked for with `--device cpu`.

The outputs. Every fit's configuration, checkpoints and completion record (`done.json`, which binds
every checkpoint by its sha256) and every evaluation carry the contract's digest and their grid
position (dose, fit type, rate, step); every write is atomic. A resumed launch validates all of it:
a fit with a completion record must match it file for file, a fit without one (killed mid-fit) is
begun again, an evaluation must be of its checkpoint, position, population and contract, and an
output the grid cannot explain (a file or directory it does not write, a fit or an evaluation of
another contract, a replaced checkpoint) is refused, never adopted or overwritten.

The steps, each skipped when its outputs are there and valid, so the job resumes where it stopped:

1. The contract, checked against `contract.json`. Nothing is written in the output or the cache
   directory, a lock included, until the paths are accepted: they share nothing with the sources,
   the output holds nothing the grid cannot explain, and the cache is empty, absent or this
   grid's. Then the locks (`grid.lock`: one launch at a time; `cache.lock` in a cache outside the
   output; each fit and evaluation the grid starts holds them with it, so a relaunch is refused
   while one of them outlives a killed grid) and the run state (`manifest.json`, whose launches are appended), with any earlier
   selection and completion withdrawn until this launch publishes its own.
2. The development cache (`devcache/` by default, its `OWNER.json` naming this grid; a `--cache`
   elsewhere must be empty or carry this grid's marker), built only when an evaluation is to be
   run, and the teacher's own step zero (`eval-step0-teacher.json`), which must be inside the
   limits: otherwise the population lacks evidence a limit needs and the grid stops.
3. For each dose, for each rate: the fit (`fit-T<T>-lr<lr>/`, its log beside it), then its
   nonzero checkpoints read in passes of `--group` over the cache (`eval-<step>.json`).
4. Once every dose's evaluations are there: each dose's selection across every rate, with the
   expected schedule, dose and fit type enforced (`select_checkpoint`'s grid mode), every
   candidate's figures and the reason each was passed over, and whether the dose is dropped. All
   are made and checked before any is written (`selection-T<T>.json`, atomically), and the run
   state reads finished only once every one is. Each selection, and its entry in the run state,
   carries `chosen_eval_sha256` (the chosen evaluation file's sha256) and `chosen_ckpt_sha256`
   (its checkpoint's); the run state keeps the first published pair of each dose
   (`first_published`), and a relaunch that would choose other bytes is refused.

A `STOP` file in the output directory (`anvil.runs pause`) stops the grid at the next boundary
(between fits and evaluations) with exit 0. `--drop-cache` deletes the cache at the end only when
it is the grid's own (`<out>/devcache`, its marker naming this grid). It prints one line per
finished fit, evaluation and selection, and needs no interaction.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from anvil.runs import DirLocked, hold_dir_lock  # noqa: E402
from anvil.training.lookahead_data import BATCH  # noqa: E402
from anvil.training.lookahead_distill import (  # noqa: E402
    FROZEN_PREFIXES,
    RULE_TEXT,
    UNSERVED_PREFIXES,
    DevCache,
    Limits,
    _cache_file,
    fit_schedule,
    git_state,
    grid_position,
    limit_config,
    pairing,
    resolve_device,
    select_checkpoint,
    selection_report,
    sha256_file,
    verify_verdict,
    write_json_atomic,
)
from anvil.training.lookahead_inputs import differences, digest, input_manifest  # noqa: E402
from anvil.training.lookahead_loss import served_factors  # noqa: E402

CONTRACT_VERSION = "lookahead-fit-grid-v2"
D = REPO / "data"
TEACHER = D / "training/big-run/iter-405/train/last.pt"
ABILITIES = D / "embeddings/abil-cf2ca6ba-m13-qwen3"
# what the grid writes in its directory, and what `anvil.runs` writes there beside it
RUNS_FILES = {"grid.lock", "supervisor.log", "memory.jsonl", "run.log", "STOP", "WATCHDOG-TRIP", "heartbeat.json"}
GRID_JSON = {"contract.json", "manifest.json", "eval-step0-teacher.json"}
GRID_FILES = RUNS_FILES | GRID_JSON | {"devcache.log", "eval-step0-teacher.log"}
MAX_GROUP = 8


class Refused(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"[grid] refused: {msg}")


def say(msg: str) -> None:
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [grid] {msg}", flush=True)


def fmt_lr(lr: float) -> str:
    return f"{lr:g}"


def fit_dir(out: Path, t: float, lr: float) -> Path:
    return out / f"fit-T{t:g}-lr{fmt_lr(lr)}"


def fit_log(d: Path) -> Path:
    return d.with_name(d.name + ".log")


def eval_log(d: Path) -> Path:
    return d.with_name(d.name + "-eval.log")


schedule = fit_schedule


_child: "subprocess.Popen | None" = None
# The locks this launch holds (`grid.lock`, and `cache.lock` of a cache outside the output). A fit or an
# evaluation the grid starts is handed their descriptors, so it holds them too: a flock lasts while any
# descriptor of its open file does, and a trainer that outlives a killed grid keeps a relaunch refused until it
# has ended. Nothing then writes beside it into a fit the relaunch would reset.
_held: list = []


def run(cmd: list[str], log: Path) -> None:
    global _child
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as f:
        f.write(f"\n# {time.strftime('%Y-%m-%dT%H:%M:%S')} {' '.join(cmd)}\n")
        f.flush()
        _child = subprocess.Popen(cmd, cwd=REPO, stdout=f, stderr=subprocess.STDOUT,
                                  pass_fds=[lock.fileno() for lock in _held])
        try:
            rc = _child.wait()
        finally:
            _child = None
    if rc != 0:
        tail = log.read_text().strip().splitlines()[-1:] if log.exists() else []
        raise SystemExit(f"[grid] failed (rc {rc}): {' '.join(cmd[:6])} ...; see {log}: {' '.join(tail)}")


# ---------------------------------------------------------------- the arguments and the contract


def parse_args(argv: "list[str] | None") -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--runs", required=True, help="comma list of the generation's searched run directories")
    ap.add_argument("--out", required=True, help="the grid's directory")
    ap.add_argument("--teacher", default=str(TEACHER))
    ap.add_argument("--abilities", default=str(ABILITIES))
    ap.add_argument("--anchor-root", default=str(D / "trajectories"),
                    help="the scorer pilot's 32 iter-405 stores under this directory (lookahead_data)")
    ap.add_argument("--stores", default=None, help="the anchor stores in place of --anchor-root (path or path:seat)")
    ap.add_argument("--doses", default="0.05,0.025", help="comma list of temperatures")
    ap.add_argument("--lrs", default="3e-6,1e-5,3e-5", help="comma list of learning rates")
    ap.add_argument("--steps", type=int, default=4000)
    ap.add_argument("--save-every", type=int, default=500)
    ap.add_argument("--warmup", type=int, default=150)
    ap.add_argument("--batch", type=int, default=sum(BATCH))
    ap.add_argument("--precision", default="bf16", choices=("bf16", "fp32"))
    ap.add_argument("--seed", type=int, default=0, help="each fit's seed (the same for every fit: one data order)")
    ap.add_argument("--device", default="cuda", help="cuda (refused without CUDA), or cpu asked for by name")
    ap.add_argument("--group", type=int, default=MAX_GROUP, help=f"checkpoints a pass reads together (1 to {MAX_GROUP})")
    ap.add_argument("--cache", default=None,
                    help="the development cache (default <out>/devcache); another path must be empty or carry this "
                         "grid's marker")
    ap.add_argument("--drop-cache", action="store_true",
                    help="delete the cache once every dose is selected (only the grid's own <out>/devcache)")
    a = ap.parse_args(argv)
    try:
        a.doses = [float(x) for x in a.doses.split(",") if x]
        a.lrs = sorted(float(x) for x in a.lrs.split(",") if x)
    except ValueError as e:
        ap.error(str(e))
    for name, vals in (("--doses", a.doses), ("--lrs", a.lrs)):
        if not vals or len(set(vals)) != len(vals) or not all(math.isfinite(v) and v > 0 for v in vals):
            ap.error(f"{name} must be distinct finite positive numbers, not {vals}")
    if a.steps <= 0 or a.save_every <= 0 or a.warmup < 0:
        ap.error("--steps and --save-every must be positive and --warmup not negative")
    if a.batch != sum(BATCH):
        ap.error(f"--batch is the three streams' {list(BATCH)} together, {sum(BATCH)}")
    if not 1 <= a.group <= MAX_GROUP:
        ap.error(f"--group is 1 to {MAX_GROUP}")
    real = os.path.realpath
    a.runs = [real(r) for r in a.runs.split(",") if r]
    if not a.runs or len(set(a.runs)) != len(a.runs):
        ap.error(f"--runs must name distinct run directories, not {a.runs}")
    a.teacher, a.abilities = real(a.teacher), real(a.abilities)
    a.anchor_root = None if a.stores else real(a.anchor_root)
    if a.stores:
        parts = []
        for s in [x for x in a.stores.split(",") if x]:
            path, sep, seat = s.rpartition(":")
            parts.append(f"{real(path)}:{seat}" if sep and seat.isdigit() else real(s))
        a.stores = ",".join(parts)
    a.out = Path(real(a.out))
    a.cache = Path(real(a.cache)) if a.cache else a.out / "devcache"
    return a


def contract_of(a: argparse.Namespace, tcfg: dict, device: str) -> dict:
    """The grid's contract (the module docstring)."""
    served = served_factors(tcfg.get("surface_tasks"))
    inputs = input_manifest(runs=a.runs, stores=a.stores, anchor_root=a.anchor_root, teacher=a.teacher,
                            abilities=a.abilities, tcfg=tcfg, device=device, precision=a.precision)
    return {
        "version": CONTRACT_VERSION,
        "inputs": inputs,
        "grid": {"doses": a.doses, "lrs": a.lrs, "fit_type": "dose", "steps": a.steps, "save_every": a.save_every,
                 "checkpoints": schedule(a.steps, a.save_every), "warmup": a.warmup, "batch": a.batch,
                 "streams": list(BATCH), "precision": a.precision, "seed": a.seed, "clip": 1.0, "weight_decay": 0.0,
                 "model_weights_only": True, "frozen": list(FROZEN_PREFIXES), "unserved_frozen": list(UNSERVED_PREFIXES),
                 "warmup_shape": "linear: lr * min(1, (step + 1) / warmup), then constant"},
        "loader_args": {},
        "limit_config": limit_config(Limits(), served),
        "rule": {"name": "plan", "text": RULE_TEXT["plan"], "across": "every rate of a dose together, step zero "
                 "(the teacher, read once) included; a dose that serves step zero, or has no checkpoint inside the "
                 "limits, is dropped"},
        "seeds": {"fit": a.seed, "loader": a.seed, "permutation_check": 0, "placebo": None},
        "paths": {"out": str(a.out), "cache": str(a.cache), "teacher": a.teacher, "abilities": a.abilities,
                  "runs": a.runs, "stores": a.stores, "anchor_root": a.anchor_root},
    }


def _within(a: "str | Path", b: "str | Path") -> bool:
    """`a` is `b` or inside it."""
    return os.path.commonpath([str(a), str(b)]) == str(b)


def check_overlap(a: argparse.Namespace, contract: dict) -> None:
    """The output and the cache share no directory with the grid's sources, and the cache is the
    grid's own `<out>/devcache` or lies wholly outside the output (and holds no part of it).
    Reads nothing on disk but the paths."""
    inputs = contract["inputs"]
    sources = [r["path"] for r in inputs["runs"]] + [m["path"] for s in inputs["anchor_stores"] for m in s["members"]]
    sources += [str(Path(a.teacher).parent), str(Path(a.abilities).parent)]
    for mine in (a.out, a.cache):
        for src in sources:
            if _within(mine, src) or _within(src, mine):
                raise Refused(f"{mine} and the source {src} overlap: the grid writes only where it reads nothing")
    if a.cache != a.out / "devcache" and (_within(a.cache, a.out) or _within(a.out, a.cache)):
        raise Refused(f"the cache {a.cache} and the output {a.out} overlap: the cache is <out>/devcache or a directory "
                      "outside the output")


# ---------------------------------------------------------------- what is on disk


def owner_id(a: argparse.Namespace, cdigest: str) -> str:
    return f"lookahead-fit-grid {a.out} {cdigest}"


def expected_fit_names(a: argparse.Namespace) -> set[str]:
    return {fit_dir(a.out, t, lr).name for t in a.doses for lr in a.lrs}


def _selection_name(n: str) -> bool:
    return n.startswith("selection-T") and n.endswith(".json")


def scan_out(a: argparse.Namespace, first: bool, clean: bool = False) -> None:
    """Refuses what the grid cannot explain in its directory. Before the contract is written it
    holds only what `anvil.runs` puts there (and the contract's own temporary file, left by a kill
    mid-write). Only with `clean`, and only once nothing is refused, are the grid's own temporary
    files removed: a temporary file of a name the grid does not write is refused like any other."""
    if not a.out.exists():
        return
    fits = expected_fit_names(a)
    unexplained, tmps = [], []
    for p in sorted(a.out.iterdir()):
        n = p.name
        if n.endswith(".tmp") and p.is_file():
            base = n[: -len(".tmp")]
            if base in GRID_JSON or (not first and _selection_name(base)):
                tmps.append(p)
            else:
                unexplained.append(n)
            continue
        if first:
            ok = n in RUNS_FILES
        else:
            ok = (n in GRID_FILES or (p == a.cache and p.is_dir())
                  or (p.is_dir() and n in fits)
                  or (p.is_file() and n.endswith(".log") and (n[:-4] in fits or n.removesuffix("-eval.log") in fits))
                  or (p.is_file() and _selection_name(n)))
        if not ok:
            unexplained.append(n)
    if unexplained:
        raise Refused(f"{a.out} holds outputs this grid does not write: {unexplained[:8]}; move them aside or use "
                      "another --out")
    if clean:
        for p in tmps:
            p.unlink()


def fit_files_ok(d: Path, sched: list[int]) -> list[str]:
    """The files of a fit directory the grid cannot explain. When there are none, the fit's own
    temporary files (a JSON file's, or a checkpoint's `step-<s>.tmp`) are removed."""
    allowed = {"config.json", "done.json", "metrics.jsonl"}
    allowed |= {f"step-{s}.pt" for s in sched} | {f"eval-{s}.json" for s in sched if s}
    own_tmp = {n + ".tmp" for n in allowed if n.endswith(".json")} | {f"step-{s}.tmp" for s in sched}
    bad, tmps = [], []
    for p in sorted(d.iterdir()):
        if p.is_file() and p.name in own_tmp:
            tmps.append(p)
        elif p.name not in allowed or not p.is_file():
            bad.append(p.name)
    if not bad:
        for p in tmps:
            p.unlink()
    return bad


def _read_json(path: Path, what: str) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as e:
        raise Refused(f"{path} ({what}) does not read as JSON ({e}): the grid writes it atomically, so it is not "
                      "the grid's") from None


def fit_state(d: Path, a: argparse.Namespace, t: float, lr: float, cdigest: str) -> "tuple[str, dict]":
    """("absent" | "interrupted" | "done", the completion record). A fit of another contract or
    position, a completion record its files do not match, or a file the grid does not write is
    refused."""
    sched = schedule(a.steps, a.save_every)
    if not d.exists():
        return "absent", {}
    bad = fit_files_ok(d, sched)
    if bad:
        raise Refused(f"{d} holds files a fit does not write: {bad[:8]}")
    if not (d / "config.json").exists():
        if any(d.iterdir()):
            raise Refused(f"{d} holds a fit's files without its config.json: not the grid's")
        return "absent", {}
    cfg = _read_json(d / "config.json", "the fit's configuration")
    pos = grid_position(t, None, lr, None)
    if cfg.get("contract_digest") != cdigest or cfg.get("grid_position") != pos:
        raise Refused(f"{d} is a fit of contract {str(cfg.get('contract_digest'))[:12]} at {cfg.get('grid_position')}, "
                      f"not this grid's {cdigest[:12]} at {pos}")
    if not (d / "done.json").exists():
        return "interrupted", {}
    done = _read_json(d / "done.json", "the fit's completion record")
    if (done.get("contract_digest") != cdigest or done.get("grid_position") != pos
            or done.get("step") != a.steps or done.get("steps_expected") != a.steps):
        raise Refused(f"{d}/done.json is not this grid's completed fit (contract {str(done.get('contract_digest'))[:12]}, "
                      f"position {done.get('grid_position')}, step {done.get('step')} of {done.get('steps_expected')})")
    ck = done.get("checkpoints") or {}
    if sorted(int(k) for k in ck) != sched:
        raise Refused(f"{d}/done.json records checkpoints {sorted(int(k) for k in ck)}, not the schedule {sched}")
    for s in sched:
        f = d / f"step-{s}.pt"
        if not f.exists() or sha256_file(f) != ck[str(s)]:
            raise Refused(f"{f} is not the checkpoint the fit's completion record names (missing or replaced)")
    return "done", done


def reset_fit(d: Path) -> None:
    for p in [*d.glob("step-*"), *d.glob("eval-*"), d / "done.json", d / "metrics.jsonl", d / "config.json"]:
        p.unlink(missing_ok=True)


def eval_state(path: Path, *, position: dict, ckpt_sha: str, cdigest: str, ref: "dict | None",
               precision: str) -> bool:
    """True when `path` is the evaluation of this checkpoint at this position under this contract,
    paired with `ref` (the teacher's own read's `pairing`); False when it is absent; refused when
    it is something else."""
    if not path.exists():
        return False
    ev = _read_json(path, "an evaluation")
    problems = []
    if ev.get("contract_digest") != cdigest:
        problems.append(f"contract {str(ev.get('contract_digest'))[:12]}")
    if ev.get("grid_position") != position:
        problems.append(f"position {ev.get('grid_position')} (expected {position})")
    if ev.get("ckpt_sha256") != ckpt_sha:
        problems.append("checkpoint sha256")
    if ev.get("precision") != precision:
        problems.append(f"precision {ev.get('precision')}")
    if ref is not None:
        p = pairing(ev)
        problems += [f"pairing {k}" for k in ref if p.get(k) != ref[k]]
    if problems:
        raise Refused(f"{path} is not this grid's evaluation of its checkpoint: {problems}")
    return True


def eval_line(ev: dict, path: Path, kept: bool = False) -> str:
    g = ev["tilted"]["G"]
    gm = "-" if g.get("mean") is None else f"{g['mean']:+.6f}"
    se = "-" if g.get("se") is None else f"{g['se']:.6f}"
    why = "" if ev.get("inside_limits") else f" ({'; '.join(ev.get('inside_limits_why_not') or [])})"
    pos = ev.get("grid_position") or {}
    secs = ev.get("seconds")
    return (f"eval T {pos.get('dose')} lr {pos.get('lr')} step {pos.get('step')}: G {gm} +/- {se}, inside "
            f"{ev.get('inside_limits')}{why} -> {path}" + (" (kept)" if kept else
                                                            "" if secs is None else f" ({secs:.0f}s a checkpoint)"))


def chosen_summary(ev: dict) -> str:
    """The checked limits and the diagnostics of a selected checkpoint, compactly."""
    rows = [r for r in ev.get("limits", []) if r.get("checked")]
    for g in ("other", "anchor"):
        rows += [r for r in ((ev.get("by_stream") or {}).get(g) or {}).get("limits", []) if r.get("checked")]
    worst = sorted(rows, key=lambda r: -(r["value"] / r["limit"]) if r["limit"] else 0.0)[:6]
    lim = "; ".join(f"{r['name'].removeprefix('divergence:')}{'' if r['population'] == 'pooled' else '@' + r['population']}"
                    f" {r['value']:.5f}+/-{(r['se'] or 0):.5f} of {r['limit']}" for r in worst)
    d = ev.get("diagnostics") or {}
    act = d.get("choose_act") or {}
    v = d.get("void") or {}
    diag = (f"choose_act other {act.get('other', {}).get('kl')} anchor {act.get('anchor', {}).get('kl')}; void positive "
            f"part {(v.get('positive_part') or {}).get('mean')}; greedy void picks {(v.get('greedy_picks') or {}).get('teacher')}"
            f" -> {(v.get('greedy_picks') or {}).get('student')}")
    return f"closest limits: {lim}. diagnostics (not checked): {diag}"


def drop_cache(a: argparse.Namespace, owner: str) -> bool:
    """Deletes the cache when it is the grid's own: `<out>/devcache`, its marker naming this grid,
    and nothing in it but a cache's files. Returns whether it was deleted."""
    c = a.cache
    if c != a.out / "devcache" or not c.is_dir() or DevCache.owner_of(c) != owner:
        if c.exists():
            say(f"cache {c} kept: --drop-cache deletes only the grid's own <out>/devcache, marked as this grid's")
        return False
    foreign = [p.name for p in c.iterdir() if not _cache_file(p.name)]
    if foreign:
        say(f"cache {c} kept: it holds files a cache does not ({foreign[:6]})")
        return False
    shutil.rmtree(c)
    say(f"cache {c} deleted")
    return True


# ---------------------------------------------------------------- the grid


def main(argv: "list[str] | None" = None) -> None:
    try:
        _main(argv)
    finally:
        # the locks go with the launch, however it ends; a subprocess still alive keeps its own descriptors
        for lock in _held:
            lock.close()
        _held.clear()


def _main(argv: "list[str] | None" = None) -> None:
    a = parse_args(argv)
    device = resolve_device(a.device)

    import torch  # the teacher's config, for the served factors the limits read

    # Nothing is written in --out or --cache, a lock included, until the paths are accepted: the
    # contract (which reads the sources alone), the overlap check, the scan of the output, and the
    # cache's claim are all read-only; then the locks are taken and the scan and claim read again.
    tcfg = torch.load(a.teacher, map_location="cpu", weights_only=False)["config"]
    t0 = time.time()
    con = contract_of(a, tcfg, device)
    cdigest = digest(con)
    owner = owner_id(a, cdigest)
    check_overlap(a, con)
    cpath, mpath = a.out / "contract.json", a.out / "manifest.json"

    def accept() -> bool:
        first = not cpath.exists()
        scan_out(a, first)
        why = DevCache.claimable(a.cache, owner)
        if why is not None:
            raise Refused(f"the cache: {why}")
        return first

    accept()
    a.out.mkdir(parents=True, exist_ok=True)
    try:
        _held.append(hold_dir_lock(a.out, "grid.lock"))  # held for the launch's life, and by its subprocesses
    except DirLocked as e:
        raise Refused(f"another launch holds this grid, or a fit or evaluation one started is still alive: {e}") from None
    if a.cache != a.out / "devcache":
        a.cache.mkdir(parents=True, exist_ok=True)
        try:
            _held.append(hold_dir_lock(a.cache, "cache.lock"))
        except DirLocked as e:
            raise Refused(f"another process holds the cache: {e}") from None
    first = accept()  # again, under the locks
    scan_out(a, first, clean=True)
    if first:
        write_json_atomic(cpath, con)
    else:
        old = _read_json(cpath, "the grid's contract")
        differ = differences(old, con)
        if differ:
            shown = ", ".join(differ[:12]) + (f" and {len(differ) - 12} more" if len(differ) > 12 else "")
            raise Refused(f"{cpath} records another contract: it differs in {shown}. The grid never resumes across a "
                          "changed input or setting; use another --out")
    say(f"contract {cdigest[:12]} ({'written' if first else 'checked'} in {time.time() - t0:.0f}s): {len(a.doses)} doses "
        f"x {len(a.lrs)} rates, {a.steps} steps, checkpoints {schedule(a.steps, a.save_every)}, out {a.out}")

    # the run state: launches appended; an earlier completion and selections withdrawn until republished
    manifest = _read_json(mpath, "the run state") if mpath.exists() else {}
    if manifest and manifest.get("contract_digest") != cdigest:
        raise Refused(f"{mpath} is the run state of contract {str(manifest.get('contract_digest'))[:12]}")
    for p in a.out.glob("selection-T*.json"):
        p.unlink()
    # the chosen digests first published, by dose: kept across launches, never cleared
    first_published: dict = manifest.get("first_published") or {}
    launches = manifest.get("launches", [])
    launches.append({"started": time.strftime("%Y-%m-%dT%H:%M:%S"), "pid": os.getpid(), "git": git_state(),
                     "argv": sys.argv[1:] if argv is None else argv})
    manifest.update({"contract_digest": cdigest, "contract": str(cpath), "state": "running", "launches": launches,
                     "finished": None, "selections": None, "cache": str(a.cache)})
    write_json_atomic(mpath, manifest)

    def boundary() -> None:
        if (a.out / "STOP").exists():
            manifest["state"] = "paused"
            write_json_atomic(mpath, manifest)
            say("STOP found: paused at a boundary; a relaunch resumes here")
            sys.exit(0)

    py = [sys.executable, "-m", "anvil.training.lookahead_distill"]
    src = ["--teacher", a.teacher, "--abilities", a.abilities, "--runs", ",".join(a.runs), "--batch", str(a.batch),
           "--precision", a.precision, "--seed", str(a.seed), "--device", device, "--contract", str(cpath)]
    src += ["--stores", a.stores] if a.stores else ["--anchor-root", str(a.anchor_root)]
    many = py + ["evaluate-many", *src, "--cache", str(a.cache), "--cache-owner", owner]
    sched = schedule(a.steps, a.save_every)

    cache_ready = False

    def ensure_cache() -> None:
        nonlocal cache_ready
        if cache_ready:
            return
        t1 = time.time()
        run(many + ["--build-only"], a.out / "devcache.log")
        cm = DevCache(a.cache).manifest
        if cm.get("inputs_sha256") != digest(con["inputs"]) or DevCache.owner_of(a.cache) != owner:
            raise Refused(f"the cache at {a.cache} is not this grid's (inputs or owner differ)")
        pop, fold = cm["population"], cm.get("fold") or {}
        for key, now in (("population", pop), ("fold", fold)):
            if manifest.get(key) and manifest[key] != now:
                raise Refused(f"the cache's {key} is not the one {mpath} records")
        manifest.update({"population": pop, "fold": fold, "cache_dropped": False})
        write_json_atomic(mpath, manifest)
        say(f"cache {a.cache}: {cm['batches']} batches, {pop['windows']} windows ({pop['tilt_on_windows']} tilted), "
            f"fold {fold.get('sha256', '?')[:12]} ({len(fold.get('dev_matchups') or [])} matchups, "
            f"{(fold.get('anchor_holdout') or {}).get('games')} hold-out games); population {pop['sha256'][:12]} "
            f"({time.time() - t1:.0f}s)")
        cache_ready = True

    # 2. the teacher's own read, the shared step zero
    step0 = a.out / "eval-step0-teacher.json"
    tpos = grid_position(None, None, None, 0)
    tsha = con["inputs"]["teacher"]["sha256"]
    if not eval_state(step0, position=tpos, ckpt_sha=tsha, cdigest=cdigest, ref=None, precision=a.precision):
        ensure_cache()
        run(many + ["--teacher-eval", str(step0)], a.out / "eval-step0-teacher.log")
        if not eval_state(step0, position=tpos, ckpt_sha=tsha, cdigest=cdigest, ref=None, precision=a.precision):
            raise SystemExit(f"[grid] the teacher's read was not written to {step0}")
        kept0 = False
    else:
        kept0 = True
    ev0 = _read_json(step0, "the teacher's own read")
    if manifest.get("population") and ev0.get("population") != manifest["population"]:
        raise Refused(f"{step0} was read on another population than the cache's ({mpath} records it)")
    if ev0.get("inputs_sha256") != digest(con["inputs"]) or ev0.get("limit_config") != con["limit_config"]:
        raise Refused(f"{step0} was read on other inputs or limits than the contract's")
    missing = [k for k, v in pairing(ev0).items() if v is None]
    g0 = ev0["tilted"]["G"]
    if missing or g0.get("mean") != 0.0 or g0.get("se") != 0.0:
        raise Refused(f"{step0} is not the teacher's own read (it carries no {missing}, or its G is "
                      f"{g0.get('mean')} +/- {g0.get('se')}, not exactly zero)")
    try:
        verify_verdict(ev0, frozen=True)
    except ValueError as e:
        raise Refused(f"{step0}: {e}") from None
    say(eval_line(ev0, step0, kept0))
    if not ev0.get("inside_limits"):
        raise SystemExit(f"[grid] the teacher's own read is not inside the limits "
                         f"({'; '.join(ev0.get('inside_limits_why_not') or [])}): the development population lacks "
                         "evidence a limit needs, and no checkpoint can be selected on it")
    ref = pairing(ev0)
    boundary()

    # 3. the fits and their evaluations, every dose's
    dose_files: dict[float, list[Path]] = {}
    for t in a.doses:
        files: list[Path] = [step0]
        for lr in a.lrs:
            d = fit_dir(a.out, t, lr)
            state, done = fit_state(d, a, t, lr, cdigest)
            if state != "done":
                if state == "interrupted":
                    say(f"fit T {t:g} lr {fmt_lr(lr)} begun again: it has no completion record (it was stopped mid-fit)")
                if d.exists():
                    reset_fit(d)
                t1 = time.time()
                run(py + [*src, "--out", str(d), "--temperature", str(t), "--lr", repr(lr), "--steps", str(a.steps),
                          "--save-every", str(a.save_every), "--warmup", str(a.warmup)], fit_log(d))
                state, done = fit_state(d, a, t, lr, cdigest)
                if state != "done":
                    raise SystemExit(f"[grid] the fit at {d} ended without a valid completion record")
                say(f"fit T {t:g} lr {fmt_lr(lr)} done: {done['step']} steps, {done['tilted']} tilted draws, "
                    f"{done['nonfinite']} non-finite, {done['steps_per_s']:.2f} step/s ({time.time() - t1:.0f}s) -> {d}")
            else:
                say(f"fit T {t:g} lr {fmt_lr(lr)} already done -> {d}")
            boundary()
            steps = [s for s in sched if s > 0]
            shas = done["checkpoints"]

            def valid(s: int) -> bool:
                return eval_state(d / f"eval-{s}.json", position=grid_position(t, None, lr, s), ckpt_sha=shas[str(s)],
                                  cdigest=cdigest, ref=ref, precision=a.precision)

            kept = {s for s in steps if valid(s)}
            todo = [s for s in steps if s not in kept]
            for i in range(0, len(todo), a.group):
                part = todo[i:i + a.group]
                ensure_cache()
                run(many + ["--group", str(len(part)), "--ckpts", ",".join(str(d / f"step-{s}.pt") for s in part),
                            "--out-pattern", "{dir}/eval-{step}.json"], eval_log(d))
                for s in part:
                    if not valid(s):
                        raise SystemExit(f"[grid] the evaluation of {d / f'step-{s}.pt'} was not written")
                    say(eval_line(_read_json(d / f"eval-{s}.json", "an evaluation"), d / f"eval-{s}.json"))
                boundary()
            for s in sorted(kept):
                say(eval_line(_read_json(d / f"eval-{s}.json", "an evaluation"), d / f"eval-{s}.json", kept=True))
            files += [d / f"eval-{s}.json" for s in steps]
        dose_files[t] = files

    # 4. every dose's selection, made and checked before any is published; then all of them, then
    # the completion
    selections: dict[float, dict] = {}
    for t, files in dose_files.items():
        evals = []
        for f in files:
            ev = _read_json(f, "an evaluation")
            ev["_path"] = str(f)
            evals.append(ev)
        expect = {"temperature": t, "fit_type": "dose", "lrs": a.lrs, "steps": sched, "contract_digest": cdigest}
        try:
            selections[t] = select_checkpoint(evals, "plan", expect=expect)
        except ValueError as e:
            raise SystemExit(f"[grid] the selection of T {t:g} refused its evaluations: {e}") from None
    # a relaunch must choose what was first published, the same evaluation file and checkpoint
    # bytes: a replaced checkpoint, with its completion record and evaluation rewritten to match,
    # reads consistently everywhere else
    for t, sel in selections.items():
        was = first_published.get(f"{t:g}")
        now = {k: sel[k] for k in ("chosen_eval_sha256", "chosen_ckpt_sha256")}
        if was is not None and {k: was.get(k) for k in now} != now:
            raise Refused(f"the selection of T {t:g} now chooses another evaluation file or checkpoint than the one "
                          f"first published ({was}, now {now}): an output was replaced; nothing is published")
    published: dict = {}
    for t, sel in selections.items():
        sel_path = a.out / f"selection-T{t:g}.json"
        write_json_atomic(sel_path, {"label": f"T{t:g}", "contract_digest": cdigest, **selection_report(sel)})
        ch = sel["chosen"]
        published[f"{t:g}"] = {"path": str(sel_path), "sha256": sha256_file(sel_path), "dropped": sel["dropped"],
                               "chosen_eval_sha256": sel["chosen_eval_sha256"],
                               "chosen_ckpt_sha256": sel["chosen_ckpt_sha256"],
                               "chosen": None if ch is None else {"step": ch.get("step"), "lr": ch["fit"].get("lr"),
                                                                  "chosen_eval_sha256": sel["chosen_eval_sha256"],
                                                                  "chosen_ckpt_sha256": sel["chosen_ckpt_sha256"],
                                                                  "G": ch["tilted"]["G"]}}
        if sel["dropped"]:
            say(f"selection T {t:g}: DROPPED: {sel['dropped_why']} -> {sel_path}")
        else:
            assert ch is not None
            g = ch["tilted"]["G"]
            say(f"selection T {t:g}: serves step {ch['step']} lr {ch['fit']['lr']} (G {g['mean']:+.6f} +/- "
                f"{g['se']:.6f}; {sel['candidates']} of {len(sel['table'])} inside the limits) -> {sel_path}")
            say(f"selection T {t:g}: {chosen_summary(ch)}")
    for t, entry in published.items():
        first_published.setdefault(t, {k: entry[k] for k in ("chosen_eval_sha256", "chosen_ckpt_sha256")})
    manifest.update({"state": "finished", "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), "selections": published,
                     "first_published": first_published})
    if a.drop_cache:  # a relaunch of a grid whose cache was dropped finds none, and it stays dropped
        manifest["cache_dropped"] = bool(manifest.get("cache_dropped")) or drop_cache(a, owner)
    write_json_atomic(mpath, manifest)
    say("done")


def _on_term(signum, frame) -> None:
    """A SIGTERM to the driver alone (not its process group) stops the fit or evaluation it is
    waiting on too, before the driver's lock is let go."""
    child = _child
    if child is not None and child.poll() is None:
        child.terminate()
        try:
            child.wait(120)
        except subprocess.TimeoutExpired:
            child.kill()
    raise SystemExit(128 + signum)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _on_term)
    main()
