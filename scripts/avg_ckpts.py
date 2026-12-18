"""The plain weight average of several checkpoints of one run (a utility; ADR-0135, the 12-05 diagnostics; `O-023`).

Why it exists: one checkpoint of a loop reads about 2 points away from its neighbour, so a verdict read on a
single checkpoint carries that noise; the average of the last few is one candidate for a checkpoint rule fixed
before a run. M14's main run reads the average of a block's last five iterations (ADR-0144, point 15).

Two kinds of input, never mixed:

- **A checkpoint file of the old trainers** (`last.pt` with `model`, `config`, `step`). Every trained tensor of
  `model` is the mean over the inputs. `step` and `config` are the last input's, with two differences. The
  allocation fit `alloc_fit` is dropped: its threshold was fitted on one iteration's search rows and belongs to
  none of the averaged weights, so a searched read of the average has to fit its own (the server declines the
  allocation ask without one). And the config keys that say which network and which pool the weights are
  (`IDENTITY`) must be equal across the inputs, as must any other fit record a server reads (`FITS`).
- **A committed iteration of a v2 run** (a directory `iter-NNNN`). `anvil.v2.average` does it and writes a
  directory; `--last N <run>` takes a run's last N committed iterations.

A tensor the trainer does not move is compared **by value** and copied. For the old network these are the card
encoder's text and feature tables (`FROZEN`), and any tensor that is not floating point; two inputs built on
different pools have equal shapes there when the pools have equal sizes, and their mean is neither pool's table.

Usage:
  uv run python scripts/avg_ckpts.py --out data/runs/<dir>/avg.pt data/training/<loop>/iter-06{0,1,2,3,4}/train/last.pt
  uv run python scripts/avg_ckpts.py --out data/training/<run>/avg-0046-0050 --last 5 data/training/<run>
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import torch

# The old network's buffers (anvil/encoder/cards.py): frozen tables that every checkpoint of one pool shares.
FROZEN = ("cards.text", "cards.feats")
# What says which network and pool a checkpoint is. A key absent from every input is not compared.
IDENTITY = ("arch", "embed", "embed_meta", "pool_manifest", "abilities", "sa_vocab_size", "sa_vocab_version",
            "transform_version", "methods_version", "player_target_convention", "global_features", "null_text",
            "params", "surface_tasks")
# Fit records a server reads besides `alloc_fit`. One loop carries them unchanged; inputs that differ in one
# were fitted apart and have no common record.
FITS = ("surface_fit", "target_refit", "pay_fit", "head_transplant")
DROPPED = ("alloc_fit",)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def average(paths: list[str]) -> dict:
    """The average of old-trainer checkpoint files, as the dict to save."""
    if len(paths) < 2:
        raise SystemExit("give at least two checkpoints")
    if len({str(Path(p).resolve()) for p in paths}) != len(paths) or len({_sha256(p) for p in paths}) != len(paths):
        raise SystemExit("a checkpoint is given twice (by path, by link or by copy); it would count twice in the mean")
    ckpts = [torch.load(p, map_location="cpu", weights_only=False) for p in paths]
    first = ckpts[0]["model"]
    for p, c in zip(paths, ckpts):
        m = c["model"]
        if m.keys() != first.keys() or any(m[k].shape != first[k].shape or m[k].dtype != first[k].dtype
                                           for k in first):
            raise SystemExit(f"{p}: keys, shapes or types differ from {paths[0]}")
        for k in first:
            if (k in FROZEN or not first[k].dtype.is_floating_point) and not torch.equal(m[k], first[k]):
                raise SystemExit(f"{p}: the frozen tensor {k} is not {paths[0]}'s by value; "
                                 "these are not checkpoints of one pool")
        for key in IDENTITY + FITS:
            if c.get("config", {}).get(key) != ckpts[0].get("config", {}).get(key):
                raise SystemExit(f"{p}: config[{key!r}] is not {paths[0]}'s; these are not checkpoints of one run")
    model = {}
    for k, v in first.items():
        if k in FROZEN or not v.dtype.is_floating_point:
            model[k] = v.clone()
        else:
            model[k] = torch.stack([c["model"][k].double() for c in ckpts]).mean(0).to(v.dtype)
    last = ckpts[-1]
    config = {k: v for k, v in last.get("config", {}).items() if k not in DROPPED}
    dropped = {key: [c.get("config", {}).get(key) for c in ckpts] for key in DROPPED
               if any(key in c.get("config", {}) for c in ckpts)}
    # Only what a reader of a checkpoint reads is carried: an average is not a state to train from.
    return {"step": last.get("step"), "model": model, "config": config,
            "averaged_from": [str(p) for p in paths], "averaged_dropped": dropped}


def main() -> None:
    ap = argparse.ArgumentParser(description="the plain weight average of several checkpoints of one run")
    ap.add_argument("ckpts", nargs="+", help="checkpoint files, v2 iteration directories, or with --last a v2 run")
    ap.add_argument("--out", required=True)
    ap.add_argument("--last", type=int, default=None, help="average the last N committed iterations of a v2 run")
    ap.add_argument("--allow-served-diff", action="store_true",
                    help="v2: average inputs that do not serve the same tasks; the average serves the tasks "
                         "every input serves, and the difference is written into its record")
    a = ap.parse_args()
    out = Path(a.out)
    inputs = [Path(p) for p in a.ckpts]
    if a.last is not None or all(p.is_dir() for p in inputs):
        from anvil.v2 import average as v2avg

        try:
            if a.last is not None:
                if len(inputs) != 1:
                    raise SystemExit("--last takes one run directory")
                inputs = v2avg.last_states(inputs[0], a.last)
            out.parent.mkdir(parents=True, exist_ok=True)
            v2avg.average(inputs, out, allow_served_diff=a.allow_served_diff)
        except v2avg.AverageError as e:
            raise SystemExit(str(e)) from e
        print(f"wrote {out}: the mean of {len(inputs)} iterations ({', '.join(p.name for p in inputs)})")
        return
    if any(p.is_dir() for p in inputs):
        raise SystemExit("checkpoint files and v2 iteration directories are not averaged together")
    if out.exists() or out.is_symlink():
        raise SystemExit(f"{out} exists; an average is never rewritten")
    avg = average(a.ckpts)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(avg, out)
    dropped = ", ".join(f"{k} (tau {[(r or {}).get('tau') for r in v]})" for k, v in avg["averaged_dropped"].items())
    print(f"wrote {out}: the mean of {len(a.ckpts)} checkpoints" + (f"; dropped {dropped}" if dropped else ""))


if __name__ == "__main__":
    main()
