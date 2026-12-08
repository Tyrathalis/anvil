"""Print the signal and noise of each gradient probe (`rl.py --grad-probe`).

For each probe and parameter group: the unbiased squared norm of the mean
gradient (S), the per-trajectory variance around it (sigma2), the cosine
expected between two independent halves of the probe's trajectories, and the
number of trajectories at which two independent batches would agree at cosine
0.5 (sigma2 / S). With `--kinds`, also the noise-corrected cosine between the
mean gradients of the stores' game kinds (self-play, heuristic, Monte Carlo).
With two or more probes, the cosine between their mean gradients.

Exploratory instrument (M13, the 12-07 scoping); no ADR yet.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import torch

from anvil.training.grad_probe import cross, expected_cosine, signal_noise


def iter_of(store: str) -> str:
    m = re.search(r"-(i\d+)", Path(store).name)
    return m.group(1) if m else "?"


def kind_of(store: str) -> str:
    m = re.search(r"-i\d+([hm]?)\d?-", Path(store).name)
    return {"": "self", "h": "heur", "m": "mc"}.get(m.group(1) if m else "", "self")


def ratio(a: float, b: float) -> float:
    return a / b if b and b == b else float("nan")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("probes", nargs="+")
    ap.add_argument("--groups", default="all,trunk,heads")
    ap.add_argument("--kinds", action="store_true")
    ap.add_argument("--by", choices=("kind", "iter"), default="kind", help="what --kinds splits the stores by")
    ap.add_argument("--json", default=None)
    args = ap.parse_args()
    out = []
    for path in args.probes:
        r = torch.load(path, map_location="cpu", weights_only=False)
        n, k, meta = r["n_traj"], r["buckets"], r["meta"]
        kinds: dict[str, list[int]] = {}
        for si, store in enumerate(meta["stores"]):
            kinds.setdefault((kind_of if args.by == "kind" else iter_of)(store), []).extend(range(si * k, (si + 1) * k))
        ntot = float(n.sum())
        print(f"\n## {path}\n{meta['ckpt']}  term={meta['term']}  trajectories={int(ntot)}  "
              f"games={int(r['n_games'].sum())}  kl_mu={meta['kl_mu']:.4f}  skips={meta['skips']}  "
              f"tripwire={meta['tripwire_viol']}")
        r["gram"]["heads"] = r["gram"]["all"] - r["gram"]["trunk"]
        r["group_sizes"]["heads"] = sum(r["group_sizes"].values()) - r["group_sizes"]["trunk"]
        groups = list(r["gram"]) if args.groups == "*" else args.groups.split(",")
        print("| group | params | S | S / se | sigma2 | cos of two halves | trajectories for cos 0.5 |")
        print("|---|---|---|---|---|---|---|")
        for g in groups:
            if g not in r["gram"]:
                continue
            sn = signal_noise(r["gram"][g], n)
            size = r["group_sizes"].get(g, sum(n_ for _, n_ in r["names"]))
            need = sn["sigma2"] / sn["S"] if sn["S"] > 0 else float("inf")
            t = ratio(sn["S"], sn["S_se"])
            print(f"| {g} | {size:,} | {sn['S']:.3e} | {t:+.1f} | {sn['sigma2']:.3e} | "
                  f"{expected_cosine(sn['S'], sn['sigma2'], ntot / 2):.3f} | {need:,.0f} |")
            row = {"probe": path, "group": g, **sn, "cos_half": expected_cosine(sn["S"], sn["sigma2"], ntot / 2),
                   "n_for_cos_half": need}
            if args.kinds:
                per = {kd: signal_noise(r["gram"][g], n, idx) for kd, idx in kinds.items()}
                parts = []
                names = sorted(kinds)
                for i, a in enumerate(names):
                    for b in names[i + 1:]:
                        c = cross(r["gram"][g], n, kinds[a], kinds[b])
                        den = (per[a]["S"] * per[b]["S"]) ** 0.5 if per[a]["S"] > 0 and per[b]["S"] > 0 else float("nan")
                        parts.append(f"{a}·{b} {c / den:+.2f}")
                        row[f"cos_{a}_{b}"] = c / den
                sig = ", ".join(f"{kd} S/se {ratio(per[kd]['S'], per[kd]['S_se']):+.1f} (n {int(per[kd]['n'])})" for kd in names)
                print(f"|  | kinds | {sig} | | | {'; '.join(parts)} | |")
            out.append(row)
    if len(args.probes) > 1:
        print("\n## Cosine between the probes' mean gradients (all probed parameters; noise not removed)")
        means = [torch.load(p + ".mean", map_location="cpu").double() for p in args.probes]
        for i, a in enumerate(means):
            print(Path(args.probes[i]).parent.name.ljust(28), " ".join(
                f"{float(a @ b / (a.norm() * b.norm())):+.3f}" for b in means))
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
