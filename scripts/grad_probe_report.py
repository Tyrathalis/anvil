"""Print the signal and noise of each gradient probe (`rl.py --grad-probe`).

For each probe and parameter group: the unbiased squared norm of the mean
gradient (S), the per-trajectory variance around it (sigma2), the cosine
expected between two independent halves of the probe's trajectories, and the
number of trajectories at which two independent batches would agree at cosine
0.5 (sigma2 / S). With `--kinds`, also the noise-corrected cosine between the
mean gradients of the stores' game kinds (self-play, heuristic, Monte Carlo).
With two or more probes, the cosine between their mean gradients.

A probe stores one Gram matrix a top-level module, and a group here is a sum
of them (GROUPS):

  all          every probed parameter
  trunk        the trunk
  inputs       the card encoder and the assembler, which are not heads
  value        the value head
  prio         what the cast-or-pass choice at priority passes through after
               the trunk: the pass head, the pointer and the candidate
               embeddings. A pay-class window trains the same pointer and
               pass head, and the candidate embeddings also feed the retired
               scheduler, so the group is the priority choice's only on a
               probe with no pay window and no live scheduler (both real
               probes of 12-05 to 12-08 are: those modules read exactly zero)
  aux          the auxiliary plan heads and the retired scheduler's modules,
               which are no policy head
  other_heads  every other module, which is every other policy head; the
               report prints its members
  heads        the policy heads: prio and other_heads
  not_trunk    everything outside the trunk. Reports written before
               2026-12-17 printed this under the name `heads`; it holds the
               input encoders, which carried most of its signal
               (docs/ops/neon-audit-2026-12-08.md, section 1.1)

`--groups '*'` prints every group and every stored module; `*` may stand in a list.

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


GROUPS = {
    "inputs": ("cards", "assemble"),
    "value": ("value_head",),
    "prio": ("pass_head", "ptr_query", "ptr_key", "sa_emb", "cand_abil_proj", "kind_emb", "sa_proj"),
}
AUX = ("plan_act_head", "plan_delta_head")       # and every module whose name starts with `sched_`
DEFAULT_GROUPS = "all,trunk,inputs,value,prio,other_heads,heads,aux"


def derive(r: dict) -> tuple[dict[str, torch.Tensor], dict[str, int], dict[str, list[str]]]:
    """Every group's Gram matrix, its parameter count and its stored modules.

    The modules' parameters are disjoint, so a group's Gram matrix is the sum
    of its modules'. A group none of whose modules the probe holds is left out.
    """
    stored = [g for g in r["gram"] if g != "all"]
    members = {g: [m for m in mods if m in stored] for g, mods in GROUPS.items()}
    members["aux"] = [m for m in stored if m in AUX or m.startswith("sched_")]
    named = {m for mods in members.values() for m in mods} | {"trunk"}
    members["other_heads"] = [m for m in stored if m not in named]
    members["heads"] = members["prio"] + members["other_heads"]
    members["not_trunk"] = [m for m in stored if m != "trunk"]
    members["all"] = stored
    grams = {m: r["gram"][m] for m in stored}
    sizes = {m: int(r["group_sizes"][m]) for m in stored}
    for g, mods in members.items():
        if mods:
            grams[g] = sum(r["gram"][m] for m in mods[1:]) + r["gram"][mods[0]]
            sizes[g] = sum(int(r["group_sizes"][m]) for m in mods)
    grams["all"] = r["gram"]["all"]            # as stored, so an old report's row reproduces to the last digit
    members.update({m: [m] for m in stored})
    return grams, sizes, members


def label(path: str) -> str:
    """A probe's name in the cosine table: its directory for `<name>/probe.pt`, else its file."""
    p = Path(path)
    return p.parent.name if p.name == "probe.pt" and p.parent.name else p.stem


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("probes", nargs="+")
    ap.add_argument("--groups", default=DEFAULT_GROUPS)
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
        grams, sizes, members = derive(r)
        groups = []
        for g in args.groups.split(","):
            groups += [x for x in (list(grams) if g == "*" else [g]) if x not in groups]
        unknown = [g for g in groups if g not in grams and g not in GROUPS and g not in ("aux", "other_heads", "heads", "not_trunk")]
        if unknown:
            raise SystemExit(f"{path}: no group or stored module named {unknown}; the probe holds {sorted(grams)}")
        print("| group | params | S | S / se | sigma2 | cos of two halves | trajectories for cos 0.5 |")
        print("|---|---|---|---|---|---|---|")
        for g in groups:
            if g not in grams:
                continue
            sn = signal_noise(grams[g], n)
            need = sn["sigma2"] / sn["S"] if sn["S"] > 0 else float("inf")
            t = ratio(sn["S"], sn["S_se"])
            print(f"| {g} | {sizes[g]:,} | {sn['S']:.3e} | {t:+.1f} | {sn['sigma2']:.3e} | "
                  f"{expected_cosine(sn['S'], sn['sigma2'], ntot / 2):.3f} | {need:,.0f} |")
            row = {"probe": path, "group": g, "params": sizes[g], "modules": members[g], **sn,
                   "cos_half": expected_cosine(sn["S"], sn["sigma2"], ntot / 2), "n_for_cos_half": need}
            if args.kinds:
                per = {kd: signal_noise(grams[g], n, idx) for kd, idx in kinds.items()}
                parts = []
                names = sorted(kinds)
                for i, a in enumerate(names):
                    for b in names[i + 1:]:
                        c = cross(grams[g], n, kinds[a], kinds[b])
                        den = (per[a]["S"] * per[b]["S"]) ** 0.5 if per[a]["S"] > 0 and per[b]["S"] > 0 else float("nan")
                        parts.append(f"{a}·{b} {c / den:+.2f}")
                        row[f"cos_{a}_{b}"] = c / den
                sig = ", ".join(f"{kd} S/se {ratio(per[kd]['S'], per[kd]['S_se']):+.1f} (n {int(per[kd]['n'])})" for kd in names)
                print(f"|  | kinds | {sig} | | | {'; '.join(parts)} | |")
            out.append(row)
        for g in ("prio", "other_heads", "aux"):
            if g in groups and g in grams:
                print(f"`{g}` is {', '.join(members[g])}.")
        if r.get("skipped"):
            print(f"Not probed (the optimizer does not move them): {len(r['skipped'])} tensors.")
    if len(args.probes) > 1:
        print("\n## Cosine between the probes' mean gradients (all probed parameters; noise not removed)")
        means = [torch.load(p + ".mean", map_location="cpu").double() for p in args.probes]
        for i, a in enumerate(means):
            print(label(args.probes[i]).ljust(28), " ".join(
                f"{float(a @ b / (a.norm() * b.norm())):+.3f}" for b in means))
    if args.json:
        Path(args.json).write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
