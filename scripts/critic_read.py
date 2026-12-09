"""The critic's read against rollout truth, paired with a reference head (ADR-0125 layer 2).

A critic is read on the full-visibility featurization of a rollout-truth bank and a reference
head on the masked featurization of the same rows (`value_pretrain bank-run`, with and without
`--full-vis`; the two banks must hold identical rows). For the holdout and the contested rows
(rollout winrate strictly inside 0.2 to 0.8) it prints each checkpoint's Spearman against the
rollout winrate and the critic's margin over the reference, with a bootstrap over GAMES: a
bank has several windows of one game, and a bootstrap over rows reads them as independent.

  uv run python scripts/critic_read.py --critic data/training/m13-critic/last.pt \\
      --ref data/training/big-run/iter-405/train/last.pt \\
      --bank-fv data/runs/run-holdout-seg4-fv --bank data/runs/run-holdout-seg4
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch

from anvil.training.finetune_value import game_groups, midrank_spearman
from anvil.training.value_pretrain import (
    eval_split_rows,
    load_net_from,
    scores,
    widen_globals,
)


def paired_read(sc_c: np.ndarray, sc_r: np.ndarray, y: np.ndarray, games: list[str], boot: int = 1000,
                seed: int = 0) -> dict:
    """Spearman (ties at their average rank) of two score vectors against `y` and their difference, with a
    bootstrap over games."""
    groups = game_groups(games)
    rng = np.random.default_rng(seed)
    reps = []
    for _ in range(boot):
        rows = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
        reps.append((midrank_spearman(sc_c[rows], y[rows]), midrank_spearman(sc_r[rows], y[rows])))
    reps = np.array(reps)
    reps = reps[np.isfinite(reps).all(axis=1)]
    c, r = midrank_spearman(sc_c, y), midrank_spearman(sc_r, y)
    return {"n": int(len(y)), "games": len(groups), "critic": round(c, 4), "critic_se": round(float(reps[:, 0].std()), 4),
            "ref": round(r, 4), "ref_se": round(float(reps[:, 1].std()), 4), "margin": round(c - r, 4),
            "margin_se": round(float((reps[:, 0] - reps[:, 1]).std()), 4)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--critic", required=True, help="the critic checkpoint (read on --bank-fv)")
    ap.add_argument("--ref", required=True, help="the reference head's checkpoint (read on --bank)")
    ap.add_argument("--bank-fv", required=True, help="the full-visibility bank dir")
    ap.add_argument("--bank", required=True, help="the masked bank dir holding the same rows")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    ap.add_argument("--fmt", default="Commander")
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--write", default=None, help="append the rows to this jsonl")
    a = ap.parse_args()

    fv = torch.load(Path(a.bank_fv) / "bank-state.pt", weights_only=False)
    mk = torch.load(Path(a.bank) / "bank-state.pt", weights_only=False)
    key = lambda m: (m["game"], m["fp"], m["seat"], m["wr"])  # noqa: E731
    if [key(m) for m in fv["meta"]] != [key(m) for m in mk["meta"]]:
        raise SystemExit("critic_read: the two banks do not hold the same rows")
    meta = fv["meta"]
    y = np.array([m["wr"] for m in meta], dtype=np.float64)
    games = [m["game"] for m in meta]
    # self-play rows apart: on a heuristic-seat store the fork point can sit on the opponent's main phase
    mirror = np.array(["mirror" in g for g in games])

    def score(ckpt: str, state: dict) -> np.ndarray:
        net, _ = load_net_from(ckpt, a.device)
        idx = np.array([m["idx"] for m in state["meta"]])
        return scores(net, widen_globals(state["examples"], net.assemble.n_global, a.fmt), idx, a.device, 256)

    sc_c, sc_r = score(a.critic, fv), score(a.ref, mk)
    print("| split | n | games | critic | reference | margin |\n|---|---|---|---|---|---|")
    for split in ("holdout", "contested", "holdout-mirror", "contested-mirror"):
        rows = eval_split_rows(meta, split.split("-")[0])
        if split.endswith("mirror"):
            rows = rows[mirror[rows]]
        if len(rows) < 10:
            continue
        r = paired_read(sc_c[rows], sc_r[rows], y[rows], [games[i] for i in rows], a.boot)
        print(f"| {split} | {r['n']} | {r['games']} | {r['critic']} ± {r['critic_se']} | {r['ref']} ± {r['ref_se']} "
              f"| {r['margin']:+.4f} ± {r['margin_se']} |")
        if a.write:
            with open(a.write, "a") as f:
                f.write(json.dumps({"split": split, "critic_ckpt": a.critic, "ref_ckpt": a.ref, **r}) + "\n")


if __name__ == "__main__":
    main()
