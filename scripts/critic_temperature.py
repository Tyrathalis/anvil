"""The calibration gate of a critic run (ADR-0125 layer 2, bar 2's 12-08 addition).

Reads a `finetune_value --store-glob` checkpoint on that run's own validation windows (the same
stores, seed, games and kept fraction, taken from the checkpoint's config) and fits the single
temperature T that minimizes the cross-entropy of sigmoid(logit / T) against the game's outcome.
T above 1 is an overconfident critic. The gate is T in [0.85, 1.15]. The standard error is a
bootstrap over games.

  uv run python scripts/critic_temperature.py --ckpt data/training/m13-critic-2/best.pt \\
      [--ref data/training/big-run/iter-405/train/last.pt] [--write out.jsonl]

`--ref` scores a second checkpoint on the same windows (the run's starting point, for comparison).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from anvil.torch.utils import get_torch_device
from anvil.training.critic_data import StoreSetWindows, select_stores
from anvil.training.dataset import collate, default_methods
from anvil.training.finetune_value import value_logit
from anvil.training.value_pretrain import load_net_from

GATE = (0.85, 1.15)


def bce(logit: np.ndarray, y: np.ndarray, t: float = 1.0) -> float:
    z = logit / t
    return float(np.mean(np.logaddexp(0.0, z) - y * z))


def fit_temperature(logit: np.ndarray, y: np.ndarray) -> float:
    """The T minimizing bce(logit / T): a golden-section search on log T over [0.2, 5]; the loss is
    convex in 1 / T."""
    lo, hi = np.log(0.2), np.log(5.0)
    g = (np.sqrt(5.0) - 1) / 2
    a, b = hi - g * (hi - lo), lo + g * (hi - lo)
    fa, fb = bce(logit, y, np.exp(a)), bce(logit, y, np.exp(b))
    for _ in range(60):
        if fa < fb:
            hi, b, fb = b, a, fa
            a = hi - g * (hi - lo)
            fa = bce(logit, y, np.exp(a))
        else:
            lo, a, fa = a, b, fb
            b = lo + g * (hi - lo)
            fb = bce(logit, y, np.exp(b))
    return float(np.exp((lo + hi) / 2))


def calibration(logit: np.ndarray, y: np.ndarray, games: np.ndarray, boot: int = 300, seed: int = 0) -> dict:
    t = fit_temperature(logit, y)
    ug, inv = np.unique(games, return_inverse=True)
    rows = [np.where(inv == i)[0] for i in range(len(ug))]
    rng = np.random.default_rng(seed)
    ts = []
    for _ in range(boot):
        r = np.concatenate([rows[i] for i in rng.integers(0, len(ug), len(ug))])
        ts.append(fit_temperature(logit[r], y[r]))
    b1 = bce(logit, y)
    return {
        "temperature": round(t, 4),
        "temperature_se": round(float(np.std(ts)), 4),
        "bce": round(b1, 5),
        "bce_at_temperature": round(bce(logit, y, t), 5),
        "n": int(len(y)),
        "games": int(len(ug)),
        "in_gate": bool(GATE[0] <= t <= GATE[1]),
    }


@torch.no_grad()
def val_logits(ckpt: str, vf: dict, embed: str, device: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Value logits, outcomes and a game id per window, on the validation windows `vf` describes. The
    windows come game by game in a fixed order, so the game id is the run of one (store, game)."""
    net, _ = load_net_from(ckpt, device)
    stores = select_stores(vf["store_glob"])
    ds = StoreSetWindows(stores, embed, default_methods(), split="val", seed=vf["seed"], full_vis=vf["full_vis"],
                         keep=vf["val_keep"], buffer=0, shuffle=False, max_games=vf["val_games"])
    # one worker keeps the stream in game order; the game id is read from each window's counts below
    per_game: list[int] = []
    orig = ds.pw._examples

    def counted(store, g):
        n = 0
        for ex in orig(store, g):
            n += 1
            yield ex
        per_game.append(n)

    ds.pw._examples = counted  # type: ignore[method-assign]
    loader = DataLoader(ds, batch_size=256, collate_fn=collate, num_workers=0)
    logits, wons, has = [], [], []
    for batch in loader:
        batch = {k: v.to(device) for k, v in batch.items()}
        with torch.autocast("cuda", dtype=torch.bfloat16, enabled=device.startswith("cuda")):
            vl = value_logit(net, batch)
        logits.append(vl.float().cpu().numpy())
        wons.append(batch["won"].float().cpu().numpy())
        has.append(batch["has_outcome"].bool().cpu().numpy())
    game = np.repeat(np.arange(len(per_game)), per_game)
    m = np.concatenate(has)
    return np.concatenate(logits)[m].astype(np.float64), np.concatenate(wons)[m].astype(np.float64), game[m]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ckpt", required=True, help="a finetune_value --store-glob checkpoint (best.pt)")
    ap.add_argument("--ref", default=None, help="a second checkpoint scored on the same windows")
    ap.add_argument("--write", default=None, help="append the rows to this jsonl")
    ap.add_argument("--val-games", type=int, default=None, help="read fewer validation games (a smoke; not the gate)")
    a = ap.parse_args()
    device = get_torch_device()
    cfg = torch.load(a.ckpt, map_location="cpu", weights_only=False)["config"]
    vf = dict(cfg["value_finetune"])
    if a.val_games:
        vf["val_games"] = a.val_games
    rows = []
    for name, ck in [("critic", a.ckpt)] + ([("reference", a.ref)] if a.ref else []):
        logit, y, game = val_logits(ck, vf, cfg["embed"], device)
        rows.append({"which": name, "ckpt": ck, **calibration(logit, y, game)})
    print("| checkpoint | windows | games | temperature | loss | loss at that temperature | in gate |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['which']} | {r['n']} | {r['games']} | {r['temperature']} ± {r['temperature_se']} | {r['bce']} | "
              f"{r['bce_at_temperature']} | {'yes' if r['in_gate'] else 'NO'} |")
    if a.write:
        with Path(a.write).open("a") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
