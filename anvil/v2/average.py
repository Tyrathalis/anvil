"""The plain weight average of several committed iterations of one v2 run (`O-023`).

A block of the main run is read on the average of its last five iterations'
weights, with the last iteration read beside it ([ADR-0144], point 15). An
average is a checkpoint to read and never a state to train from: it is a
directory holding `model.pt`, `state.json` and a manifest, with no optimiser
state, so `train.Trainer.load` refuses it.

What is checked before anything is averaged, because each was a way to get a
file that loads and is not the average of one run:

- every input is a committed iteration whose manifest holds (`train.check_manifest`);
- the inputs are in one run directory and name one architecture, one recipe
  (the salt included), one encoding of their stores (tables, limits, span,
  history window) and one lineage, no iteration twice, and stores that are
  the last input's or its first ones. Two fresh runs of one recipe have the
  same recipe and the same empty lineage, so the directory and the stores are
  what tells them apart;
- every tensor the trainer does not move (a buffer of the network, such as
  the pointer codes) is the same in every input **by value**, and is copied,
  not averaged;
- the tasks marked served are the same in every input. A fit record belongs
  to the weights it was fitted on; the average serves a task only when every
  input serves it, and a difference is refused unless it is allowed by name.

[ADR-0144]: ../../docs/decisions/ADR-0144-m14-charter-amendments.md
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any, Sequence

import torch

from anvil.v2 import train
from anvil.v2.net import NetConfig, V2Net

AVERAGE_FILES = train.NET_FILES


class AverageError(ValueError):
    """The inputs are not iterations of one run that can be averaged."""


def frozen_keys(net_cfg: dict[str, Any]) -> tuple[set[str], set[str]]:
    """The checkpoint's keys the trainer moves, and the ones it does not, read
    from the network itself and not from a list of names kept beside it. The
    text tables are not in a checkpoint, so the network is built without them."""
    net = V2Net(NetConfig.read({**net_cfg, "card_stem": "", "abil_stem": ""}))
    moved = {n for n, _ in net.named_parameters()}
    return moved, set(net.state_dict()) - moved


def _served(rec: dict[str, Any]) -> set[str]:
    return {task for task, fit in rec.get("fit", {}).items() if fit.get("served")}


def _encodings(rec: dict[str, Any]) -> list[str]:
    return sorted({json.dumps(s.get("encoding"), sort_keys=True) for s in rec.get("stores", [])})


def _same(what: str, values: Sequence[Any], states: Sequence[Path]) -> None:
    for state, v in zip(states[1:], values[1:]):
        if v != values[0]:
            raise AverageError(f"{state}: {what} is not {states[0]}'s; these are not iterations of one run")


def average(states: Sequence[str | Path], out: str | Path, allow_served_diff: bool = False) -> Path:
    """Write at `out` the average of the committed iterations `states`."""
    states = [Path(s) for s in states]
    out = Path(out)
    if len(states) < 2:
        raise AverageError("give at least two iterations")
    if out.exists() or out.is_symlink():
        raise AverageError(f"{out} exists; an average is never rewritten")
    recs, weights, manifests, lineages = [], [], [], []
    for s in states:
        try:
            train.check_manifest(s)
        except train.StateError as e:
            raise AverageError(str(e)) from e
        recs.append(json.loads((s / "state.json").read_text()))
        weights.append(torch.load(s / "model.pt", map_location="cpu", weights_only=True))
        manifests.append(train.sha256(s / train.MANIFEST))
        lineages.append(json.loads((s / train.LINEAGE).read_text()) if (s / train.LINEAGE).exists() else [])
    _same("the network's config", [r["net"] for r in recs], states)
    _same("the recipe", [r["recipe"] for r in recs], states)
    _same("the lineage", lineages, states)
    _same("the approval", [r.get("guards", {}).get("approval") for r in recs], states)
    _same("the stores' encoding", [_encodings(r) for r in recs], states)
    iterations = [r["counters"]["iteration"] for r in recs]
    if len(set(iterations)) != len(iterations):
        raise AverageError(f"an iteration is given twice ({iterations}); it would count twice in the mean")
    if len({s.resolve().parent for s in states}) != 1:
        raise AverageError(f"the inputs are in {len({s.resolve().parent for s in states})} run directories; "
                           "these are not iterations of one run")
    longest = max((r["stores"] for r in recs), key=len)
    for s, r in zip(states, recs):
        if r["stores"] != longest[:len(r["stores"])]:
            raise AverageError(f"{s}: the stores it was fitted on are not the other inputs'; these are not "
                               "iterations of one run")

    moved, frozen = frozen_keys(recs[0]["net"])
    first = weights[0]
    for s, w in zip(states, weights):
        if set(w) != moved | frozen:
            odd = sorted(set(w) ^ (moved | frozen))
            raise AverageError(f"{s}: the checkpoint's keys are not the network's ({odd[:4]})")
        for k in first:
            if w[k].shape != first[k].shape or w[k].dtype != first[k].dtype:
                raise AverageError(f"{s}: {k} has another shape or type than {states[0]}'s")
        for k in sorted(frozen):
            if not torch.equal(w[k], first[k]):
                raise AverageError(f"{s}: the frozen tensor {k} is not {states[0]}'s by value")
    model = {}
    for k, v in first.items():
        if k in frozen:
            model[k] = v.clone()
        elif not v.dtype.is_floating_point:
            raise AverageError(f"{k} is a trained tensor of type {v.dtype}; it has no mean")
        else:
            model[k] = torch.stack([w[k].double() for w in weights]).mean(0).to(v.dtype)

    served = [_served(r) for r in recs]
    every = set.intersection(*served)
    differs = sorted(set.union(*served) - every)
    if differs and not allow_served_diff:
        raise AverageError(f"the inputs do not serve the same tasks (not in every input: {differs}); "
                           "the average would answer other asks than its last iteration")
    last = recs[-1]
    fit = {task: {**rec, "served": task in every} for task, rec in last.get("fit", {}).items()}
    record = {
        "kind": "average", "net": last["net"], "recipe": last["recipe"], "counters": last["counters"],
        "fit": fit, "guards": last.get("guards", {}), "stores": last["stores"], "served_differs": differs,
        "averaged_from": [{"state": str(s.resolve()), "manifest": m, "iteration": i}
                          for s, m, i in zip(states, manifests, iterations)],
    }
    return write(out, model, record)


def write(out: Path, model: dict[str, torch.Tensor], record: dict[str, Any]) -> Path:
    """A checkpoint to read: the weights, their record and a manifest, whole or not at all."""
    tmp = out.parent / f".{out.name}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    torch.save(model, tmp / "model.pt")
    (tmp / "state.json").write_text(json.dumps(record, indent=1, sort_keys=True))
    files = {name: train.sha256(tmp / name) for name in AVERAGE_FILES}
    (tmp / train.MANIFEST).write_text(json.dumps({"files": files, "reads": list(AVERAGE_FILES)}, indent=1))
    os.replace(tmp, out)
    return out


def last_states(run: str | Path, n: int) -> list[Path]:
    """The last `n` committed iterations of a run directory, oldest first.
    They are consecutive: a window with an iteration missing from it is not
    the run's last `n`."""
    if n < 2:
        raise AverageError(f"an average is of at least two iterations, not {n}")
    done = [p for p in sorted(Path(run).glob("iter-*")) if (p / train.MANIFEST).exists()]
    if len(done) < n:
        raise AverageError(f"{run} holds {len(done)} committed iterations, fewer than {n}")
    last = done[-n:]
    numbers = [int(p.name.split("-")[1]) for p in last]
    if numbers != list(range(numbers[0], numbers[0] + n)):
        raise AverageError(f"{run}: its last {n} committed iterations are not consecutive ({', '.join(p.name for p in last)})")
    return last


__all__ = ["AVERAGE_FILES", "AverageError", "average", "frozen_keys", "last_states", "write"]
