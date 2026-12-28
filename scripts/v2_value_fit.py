#!/usr/bin/env python3
"""Fits value heads on a frozen trunk's stored vectors and reads them beside the present head (docs/design/v2-first-rung.md,
section 3c; `O-229`). `scripts/v2_value_features.py` writes the vectors.

    uv run python scripts/v2_value_fit.py --train DIR --held DIR --out DIR [--steps 6000] [--pulls 0.3,1,3,10]

Heads: `readout` (the present shape, on the state's readout) and `both` (on the readout and the tokens' mean), each
fitted plain and with a pull: the squared difference of the logits of two neighbouring choices of one seat's game,
times a weight. Every head sees the same draws. The weight and the step a head is kept at are chosen on the first half
of the held-out games (cross-entropy, and for the pull the rule of section 3c), and the figures are read on the other
half, a game as one draw. The jitter's share is -2 cov(step, next step) / var(step): 0 for a value that never takes a
step back, 1 for a steady value under independent noise.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

LEVEL = 0.005           # section 3c: how much worse a steadier head's cross-entropy may read


def load(d: Path) -> dict[str, Any]:
    r = np.load(d / "rows.npz")
    out: dict[str, Any] = {k: r[k] for k in r.files}
    out["x"], out["old"] = np.load(d / "x.npy"), np.load(d / "old.npy")
    out["next"] = neighbours(out)
    return out


def neighbours(r: dict[str, Any]) -> np.ndarray:
    """True where the row after this one is the seat's next choice."""
    same = (r["game"][1:] == r["game"][:-1]) & (r["seat"][1:] == r["seat"][:-1]) & (r["at"][1:] == r["at"][:-1] + 1)
    return np.r_[same, False]


def head(d: int) -> nn.Module:
    return nn.Sequential(nn.LayerNorm(d), nn.Linear(d, 512), nn.GELU(), nn.Linear(512, 1))


def ce(z: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.logaddexp(0, z) - y * z


def jitter(z: np.ndarray, nxt: np.ndarray) -> tuple[float, float]:
    """The share of a step's variance the next takes back, and the step's root mean square, in the value's units."""
    v = 1 / (1 + np.exp(-z))
    step = np.r_[v[1:] - v[:-1], 0.0]
    two = nxt & np.r_[nxt[1:], False]
    a, b = step[two], np.r_[step[1:], 0.0][two]
    return float(-2 * np.cov(a, b)[0, 1] / ((a.var() + b.var()) / 2)), float(np.sqrt((step[nxt] ** 2).mean()))


def by_game(x: np.ndarray, game: np.ndarray) -> tuple[float, float]:
    """The mean over choices, and its standard error with a game as one draw."""
    _, g = np.unique(game, return_inverse=True)
    w, y = np.bincount(g), np.bincount(g, x)
    u = y.sum() / w.sum()
    return float(u), float(np.sqrt(((y - u * w) ** 2).sum()) / w.sum())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--train", type=Path, required=True)
    ap.add_argument("--held", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--steps", type=int, default=6000)
    ap.add_argument("--batch", type=int, default=4096, help="pairs of neighbours a step")
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--pulls", default="0.3,1,3,10")
    args = ap.parse_args()
    tr, he = load(args.train), load(args.held)
    first = np.flatnonzero(tr["next"])
    X = torch.from_numpy(tr["x"]).cuda()
    Y = torch.from_numpy(tr["score"].astype(np.float32)).cuda()
    H = torch.from_numpy(he["x"]).cuda()
    ids = np.unique(he["game"])
    choose = np.isin(he["game"], ids[: len(ids) // 2])
    read = ~choose
    y = he["score"].astype(float)

    def scores(net: nn.Module, both: bool) -> np.ndarray:
        with torch.no_grad():
            return torch.cat([net(view(part, both)).squeeze(-1) for part in H.split(65536)]).double().cpu().numpy()

    def view(x: torch.Tensor, both: bool) -> torch.Tensor:
        return x.flatten(1).float() if both else x[:, 0].float()

    def fit(both: bool, pull: float) -> tuple[np.ndarray, dict[str, Any], int, list[float]]:
        """The head at the step where the choosing half's cross-entropy is lowest."""
        torch.manual_seed(0)
        rng = np.random.default_rng(0)
        net = head(X.shape[-1] * (2 if both else 1)).cuda()
        opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=0.01)
        rate = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 200) * (1 - s / args.steps))
        best: tuple[float, np.ndarray, dict[str, Any], int] | None = None
        curve = []
        for s in range(args.steps):
            i = torch.from_numpy(rng.choice(first, args.batch)).cuda()
            z = net(view(X[torch.cat([i, i + 1])], both)).squeeze(-1)
            loss = nn.functional.binary_cross_entropy_with_logits(z, Y[torch.cat([i, i + 1])])
            if pull:
                a, b = z.chunk(2)
                loss = loss + pull * (a - b).square().mean()
            opt.zero_grad()
            loss.backward()
            opt.step()
            rate.step()
            if (s + 1) % (args.steps // 12) == 0:
                out = scores(net, both)
                c = float(ce(out[choose], y[choose]).mean())
                curve.append(round(c, 4))
                if best is None or c < best[0]:
                    best = c, out, {k: v.detach().cpu().clone() for k, v in net.state_dict().items()}, s + 1
        assert best is not None
        return best[1], best[2], best[3], curve

    old = he["old"].astype(float)
    pulls = [float(p) for p in args.pulls.split(",")]
    found: dict[str, tuple[np.ndarray, dict[str, Any], float]] = {}
    for name, both in (("readout", False), ("both", True)):
        z0, w0, at, curve = fit(both, 0.0)
        found[name] = z0, w0, 0.0
        print(f"{name}: kept at step {at}; the choosing half's cross-entropy along the fit {curve}", flush=True)
        ref = float(ce(old[choose], y[choose]).mean())
        tried = []
        for p in pulls:
            z, w, at, _ = fit(both, p)
            c = float(ce(z[choose], y[choose]).mean())
            j = jitter(z[choose], he["next"][choose])[0]
            print(f"{name}, pull {p}: kept at step {at}, cross-entropy {c:.4f}, jitter's share {j:.3f}", flush=True)
            tried.append((c, j, p, z, w))
        # the steadiest that predicts no worse than the present head by more than the rule allows, else the best predictor
        allowed = [t for t in tried if t[0] <= ref + LEVEL] or [min(tried, key=lambda t: t[0])]
        c, j, p, z, w = min(allowed, key=lambda t: t[1])
        found[f"{name}+pull"] = z, w, p

    def line(z: np.ndarray) -> dict[str, Any]:
        loss = ce(z[read], y[read])
        j, rms = jitter(z[read], he["next"][read])
        d, e = by_game(loss - ce(old[read], y[read]), he["game"][read])
        v = 1 / (1 + np.exp(-z[read]))
        tenth = np.minimum((v * 10).astype(int), 9)
        cal = [[round(float(v[tenth == k].mean()), 3), round(float(y[read][tenth == k].mean()), 3), int((tenth == k).sum())]
               for k in range(10) if (tenth == k).any()]
        return {"cross_entropy": float(loss.mean()), "less_present": d, "se": e, "jitter_share": j, "step_rms": rms,
                "brier": float(((v - y[read]) ** 2).mean()), "calibration": cal}

    now = line(old)
    res: dict[str, Any] = {"present": now}
    print(f"\n{read.sum()} choices of {len(ids) - len(ids) // 2} games read\n{'head':14s} {'pull':>5s} cross-entropy  less the present, 95%   Brier  jitter  step   better by the rule")
    print(f"{'present':14s} {'':5s} {now['cross_entropy']:.4f} {'':32s} {now['brier']:.4f} {now['jitter_share']:.3f}  {now['step_rms']:.3f}")
    args.out.mkdir(parents=True, exist_ok=True)
    for name, (z, w, p) in found.items():
        r = line(z)
        r["pull"] = p
        r["better"] = r["less_present"] + 1.96 * r["se"] < 0 or (
            r["less_present"] <= LEVEL and r["jitter_share"] <= now["jitter_share"] / 2)
        res[name] = r
        torch.save(w, args.out / f"{name}.pt")
        print(f"{name:14s} {p:5.1f} {r['cross_entropy']:.4f}         {r['less_present']:+.4f} ± {1.96 * r['se']:.4f}         "
              f"{r['brier']:.4f} {r['jitter_share']:.3f}  {r['step_rms']:.3f}  {'yes' if r['better'] else 'no'}")
    (args.out / "read.json").write_text(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
