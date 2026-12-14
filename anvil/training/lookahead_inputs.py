"""The lookahead pilot's input manifest (docs/design/v2-lookahead-pilot.md, "The fit"; registry O-010).

One record of everything a fit's or an evaluation's figures depend on besides its own settings,
shared by the development cache (`lookahead_distill.DevCache`), the trainer, the many-checkpoint
evaluator and the fit grid (`scripts/lookahead_fit_grid.py`). Each of them computes it afresh and
refuses to go on when it differs from the one it was given or built with, so a resumed grid never
trains on changed data, reads a stale cache, or mixes numerical environments.

`input_manifest` records:

  runs           each searched run by its real path and name, and the sha256 of every file the
                 loader reads in it (`run.json`, `games.jsonl`, and each worker directory's
                 `games.jsonl`, `obs.zst`, `obs.idx.jsonl`, `labels.jsonl`, `census.jsonl`)
  anchor_stores  the expanded anchor-store list (each store's spec, seat and real member paths)
                 and the sha256 of every file in each member store
  teacher        the teacher checkpoint's real path and sha256
  abilities      the ability table's `.json` (its key-to-row map) and `.safetensors`
  embed          the card embedding table the teacher's config names (`.json`, `.safetensors`)
  pool_manifest  the pool manifest the teacher's config names (a table or manifest that is named
                 and not there is refused, never recorded as missing)
  code           the sha256 of every file of the repository the evaluation's and the fit's code is
                 made of: the trainer, the loss, the data module and the grid driver, and every
                 `anvil` module they import, found statically (model, loader, features, target)
  environment    the device and the numerical environment: Python, torch, CUDA, cuDNN, numpy and
                 zstandard versions, the GPU and its driver, the TF32 and matmul settings, the
                 cuBLAS workspace the deterministic path uses, and the precision

`digest` is the sha256 of its canonical JSON; `differences` names the keys two manifests differ in.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import platform
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
INPUTS_VERSION = "lookahead-inputs-v1"
# the roots of the code closure; every anvil module they import (at any depth, top level or inside
# a function) is hashed with them
CODE_ROOTS = ("anvil/training/lookahead_distill.py", "anvil/training/lookahead_loss.py",
              "anvil/training/lookahead_data.py", "scripts/lookahead_fit_grid.py",
              "anvil/training/lookahead_inputs.py")
RUN_FILES = ("run.json", "games.jsonl")
WORKER_FILES = ("games.jsonl", "obs.zst", "obs.idx.jsonl", "labels.jsonl", "census.jsonl")


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def digest(obj: Any) -> str:
    """The sha256 of an object's canonical JSON."""
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def sha256_file(path: "str | Path") -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def _hash_many(paths: list[str], threads: int = 8) -> dict[str, str]:
    """sha256 of many files at once (hashlib lets go of the interpreter lock on large reads)."""
    with ThreadPoolExecutor(max_workers=threads) as ex:
        return dict(zip(paths, ex.map(sha256_file, paths)))


# ---------------------------------------------------------------- the data's files


def run_files(run_dir: "str | Path") -> list[str]:
    """The files the loader reads in one searched run (`lookahead_join.run_games`, `run_outcomes`,
    `WorkerReader`), as real paths, sorted."""
    root = Path(os.path.realpath(run_dir))
    out = [root / n for n in RUN_FILES if (root / n).exists()]
    for wd in sorted(d for d in (root / "workers").glob("inv-*") if (d / "obs.idx.jsonl").exists()):
        out += [wd / n for n in WORKER_FILES if (wd / n).exists()]
    return [str(p) for p in out]


def store_files(store_dir: "str | Path") -> list[str]:
    """Every regular file of one trajectory store, sorted."""
    root = Path(os.path.realpath(store_dir))
    return sorted(str(p) for p in root.rglob("*") if p.is_file())


def _source(root: str, files: list[str], hashes: dict[str, str]) -> dict:
    rows = [[os.path.relpath(f, root), os.path.getsize(f), hashes[f]] for f in files]
    return {"files": len(rows), "bytes": sum(r[1] for r in rows), "sha256": digest(rows)}


def resolve(path: "str | Path") -> str:
    """A path as given when it exists from the working directory, else relative to the
    repository, where the fit grid runs its fits and evaluations."""
    p = Path(path)
    if not p.is_absolute() and not p.exists() and not Path(str(p) + ".json").exists():
        p = REPO / p
    return str(p)


def stem_files(stem: "str | Path", suffixes: tuple[str, ...] = (".json", ".safetensors")) -> dict:
    """{suffix: sha256} of a table's files, with the stem's real path. Every suffix's file must
    be there (FileNotFoundError otherwise): a table recorded by one file alone cannot be checked."""
    s = resolve(stem)
    for suf in suffixes:
        if s.endswith(suf):
            s = s[: -len(suf)]
    missing = [s + suf for suf in suffixes if not Path(s + suf).is_file()]
    if missing:
        raise FileNotFoundError(f"the table {stem} lacks {missing}")
    real = os.path.realpath(s + suffixes[0]) if Path(s + suffixes[0]).exists() else os.path.realpath(s)
    real_stem = real[: -len(suffixes[0])] if real.endswith(suffixes[0]) else real
    return {"stem": real_stem, **{suf: sha256_file(s + suf) for suf in suffixes if Path(s + suf).exists()}}


# ---------------------------------------------------------------- the code


def _module_file(name: str) -> "Path | None":
    parts = name.split(".")
    base = REPO.joinpath(*parts)
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    return None


def _package_inits(name: str) -> list[Path]:
    parts = name.split(".")
    return [p for i in range(1, len(parts)) if (p := REPO.joinpath(*parts[:i], "__init__.py")).is_file()]


def code_closure(roots: "tuple[str, ...]" = CODE_ROOTS) -> dict[str, str]:
    """{path relative to the repository: sha256} of `roots` and every `anvil` module they import,
    at any depth and wherever the import statement is, with the packages' `__init__.py` files."""
    seen: dict[Path, None] = {}
    todo = [REPO / r for r in roots if (REPO / r).is_file()]
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen[f] = None
        rel = f.relative_to(REPO)
        pkg = ".".join(rel.with_suffix("").parts[:-1]) if rel.name != "__init__.py" else ".".join(rel.parent.parts)
        names: list[str] = []
        for node in ast.walk(ast.parse(f.read_text(), str(f))):
            if isinstance(node, ast.Import):
                names += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    up = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)] if pkg else []
                    mod = ".".join([*up, node.module] if node.module else up)
                else:
                    mod = node.module or ""
                names.append(mod)
                names += [f"{mod}.{a.name}" for a in node.names]
        for n in names:
            if n != "anvil" and not n.startswith("anvil."):
                continue
            for p in [_module_file(n), *_package_inits(n)]:
                if p is not None and p not in seen:
                    todo.append(p)
    return {str(p.relative_to(REPO)): sha256_file(p) for p in sorted(seen)}


# ---------------------------------------------------------------- the environment


def _driver() -> "str | None":
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=20)
        return r.stdout.strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        return None


def environment(device: str, precision: str) -> dict:
    """The device and what decides the numbers on it. The cuBLAS workspace is the one the
    deterministic path will use (`lookahead_distill.same_path` sets ":4096:8" unless one is set)."""
    import numpy
    import torch
    import zstandard

    env: dict = {"device": device, "precision": precision, "python": platform.python_version(),
                 "torch": torch.__version__, "cuda": torch.version.cuda, "cudnn": torch.backends.cudnn.version(),
                 "numpy": numpy.__version__, "zstandard": zstandard.__version__,
                 "matmul_allow_tf32": torch.backends.cuda.matmul.allow_tf32,
                 "cudnn_allow_tf32": torch.backends.cudnn.allow_tf32,
                 "cudnn_benchmark": torch.backends.cudnn.benchmark,
                 "float32_matmul_precision": torch.get_float32_matmul_precision(),
                 "cublas_workspace": os.environ.get("CUBLAS_WORKSPACE_CONFIG", ":4096:8")}
    if device.startswith("cuda"):
        idx = torch.device(device).index
        p = torch.cuda.get_device_properties(torch.cuda.current_device() if idx is None else idx)
        env["gpu"] = {"name": p.name, "capability": f"{p.major}.{p.minor}", "memory": int(p.total_memory)}
        env["driver"] = _driver()
    return env


# ---------------------------------------------------------------- the manifest


def anchor_stores(stores: "str | list | None", anchor_root: "str | None") -> list[tuple[str, "int | None"]]:
    """The expanded anchor-store list the data module reads (`lookahead_data.anchor_store_list`)."""
    from anvil.training.lookahead_data import anchor_store_list

    return anchor_store_list(stores, anchor_root)


def input_manifest(*, runs: list[str], stores: "str | list | None", anchor_root: "str | None", teacher: str,
                   abilities: str, tcfg: dict, device: str, precision: str,
                   code_roots: "tuple[str, ...]" = CODE_ROOTS, threads: int = 8) -> dict:
    """The record of the module docstring. Every file of the runs and the stores is read once."""
    from anvil.training.lookahead_data import source_name

    store_list = anchor_stores(stores, anchor_root) if (stores or anchor_root) else []
    run_real = [os.path.realpath(r) for r in runs]
    run_lists = {r: run_files(r) for r in run_real}
    members = {m: store_files(m) for spec, _ in store_list for m in [os.path.realpath(x) for x in spec.split(",") if x]}
    pool = tcfg.get("pool_manifest")
    pool_path = None if not pool else resolve(pool)
    if pool_path is not None and not Path(pool_path).is_file():
        raise FileNotFoundError(f"the pool manifest {pool} the teacher's config names is not there")
    hashes = _hash_many([f for fs in [*run_lists.values(), *members.values()] for f in fs], threads)
    return {
        "version": INPUTS_VERSION,
        "runs": [{"path": r, "name": source_name(r), **_source(r, run_lists[r], hashes)} for r in run_real],
        "anchor_stores": [{"spec": ",".join(os.path.realpath(x) for x in spec.split(",") if x), "seat": seat,
                           "members": [{"path": m, **_source(m, members[m], hashes)}
                                       for m in [os.path.realpath(x) for x in spec.split(",") if x]]}
                          for spec, seat in store_list],
        "teacher": {"path": os.path.realpath(teacher), "sha256": sha256_file(teacher)},
        "abilities": stem_files(abilities),
        "embed": None if tcfg.get("embed") is None else stem_files(tcfg["embed"]),
        "pool_manifest": None if pool_path is None else {"path": os.path.realpath(pool_path),
                                                         "sha256": sha256_file(pool_path)},
        "code": code_closure(code_roots),
        "environment": environment(device, precision),
    }


def differences(a: Any, b: Any, prefix: str = "") -> list[str]:
    """The dotted keys two manifests differ in (a list's entries by index)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out: list[str] = []
        for k in sorted(set(a) | set(b), key=str):
            out += differences(a.get(k), b.get(k), f"{prefix}.{k}" if prefix else str(k))
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += differences(x, y, f"{prefix}[{i}]")
        return out
    return [] if a == b else [prefix or "(the whole record)"]
