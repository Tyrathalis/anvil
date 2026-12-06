"""The plain weight average of several checkpoints of one run (a utility; ADR-0135, the 12-05 diagnostics).

Every tensor of `model` is the mean over the inputs; `config` and `step` are the last input's. The inputs must
share every key and shape. Why it exists: one checkpoint of a loop reads about 2 points away from its
neighbour, so a verdict read on a single checkpoint carries that noise; the average of the last few is one
candidate for a checkpoint rule fixed before a run.

Usage:
  uv run python scripts/avg_ckpts.py --out data/runs/<dir>/avg.pt data/training/<loop>/iter-06{0,1,2,3,4}/train/last.pt
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch


def average(paths: list[str]) -> dict:
    ckpts = [torch.load(p, map_location="cpu", weights_only=False) for p in paths]
    first = ckpts[0]["model"]
    for p, c in zip(paths, ckpts):
        if c["model"].keys() != first.keys() or any(c["model"][k].shape != first[k].shape for k in first):
            raise SystemExit(f"{p}: keys or shapes differ from {paths[0]}")
    model = {}
    for k, v in first.items():
        if v.dtype.is_floating_point:
            model[k] = torch.stack([c["model"][k].double() for c in ckpts]).mean(0).to(v.dtype)
        else:
            model[k] = ckpts[-1]["model"][k].clone()
    return {**ckpts[-1], "model": model, "averaged_from": [str(p) for p in paths]}


def main() -> None:
    ap = argparse.ArgumentParser(description="the plain weight average of several checkpoints of one run")
    ap.add_argument("ckpts", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if len(a.ckpts) < 2:
        raise SystemExit("give at least two checkpoints")
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(average(a.ckpts), out)
    print(f"wrote {out}: the mean of {len(a.ckpts)} checkpoints")


if __name__ == "__main__":
    main()
