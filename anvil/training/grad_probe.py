"""The gradient probe: how much of one iteration's gradient is signal.

`rl.py --grad-probe PATH` runs the trainer's own loss over its stores at a
fixed checkpoint, takes no optimizer step, and hands each trajectory's
gradient to `GradProbe`. The probe sums gradients into buckets keyed by
(store, a hash of the game), so both seats of a game share a bucket, and
writes the buckets' Gram matrix per parameter group. `signal_noise` turns a
Gram matrix into an unbiased estimate of the squared norm of the mean
gradient (the signal) and of the per-trajectory variance around it (the
noise). The cosine expected between the gradients of two independent batches
of N trajectories is then S / (S + sigma2 / N).
"""

from __future__ import annotations

import torch


def bucket_of(si: int, g: int, buckets: int) -> int:
    """The bucket of game `g` of store `si`: stores never share a bucket."""
    return si * buckets + ((g * 0x9E3779B1) & 0xFFFFFFFF) % buckets


class GradProbe:
    def __init__(self, net: torch.nn.Module, n_stores: int, buckets: int, scale: float = 1.0,
                 skip: frozenset[str] = frozenset()):
        # `skip` names parameters the optimizer does not move (learning rate 0): a tensor
        # that never trains can still carry most of the raw gradient norm.
        self.skipped = sorted(n for n, p in net.named_parameters() if p.requires_grad and n in skip)
        self.params = [(n, p) for n, p in net.named_parameters() if p.requires_grad and n not in skip]
        self.buckets, self.n_stores, self.scale = buckets, n_stores, scale
        self.groups: dict[str, list[tuple[int, int]]] = {}
        off = 0
        for name, p in self.params:
            self.groups.setdefault(name.split(".")[0], []).append((off, off + p.numel()))
            off += p.numel()
        self.n_params = off
        nb = n_stores * buckets
        dev = self.params[0][1].device
        self.sums = torch.zeros(nb, off, device=dev)
        self.n_traj = torch.zeros(nb, dtype=torch.float64)
        self.reward = torch.zeros(nb, dtype=torch.float64)
        self.games: list[set] = [set() for _ in range(nb)]
        # per-trajectory squared norms, summed per store and group
        self.sq = {k: torch.zeros(n_stores, dtype=torch.float64) for k in [*self.groups, "all"]}

    def add(self, si: int, g: int, reward: float) -> None:
        """Take the gradient now on the parameters as one trajectory's."""
        flat = torch.cat([
            (p.grad if p.grad is not None else torch.zeros_like(p)).detach().flatten().float()
            for _, p in self.params
        ]) * self.scale
        b = bucket_of(si, g, self.buckets)
        self.sums[b] += flat
        self.n_traj[b] += 1
        self.reward[b] += float(reward)
        self.games[b].add(g)
        total = 0.0
        for k, spans in self.groups.items():
            v = sum(float(flat[s:e].double().pow(2).sum()) for s, e in spans)
            self.sq[k][si] += v
            total += v
        self.sq["all"][si] += total

    def result(self) -> dict:
        grams = {}
        acc = torch.zeros(len(self.sums), len(self.sums), dtype=torch.float64)
        for k, spans in self.groups.items():
            gk = torch.zeros_like(acc)
            for s, e in spans:
                x = self.sums[:, s:e].double()
                gk += (x @ x.T).cpu()
            grams[k] = gk
            acc += gk
        grams["all"] = acc
        return {
            "gram": grams,
            "n_traj": self.n_traj,
            "n_games": torch.tensor([len(s) for s in self.games], dtype=torch.float64),
            "reward": self.reward,
            "sq": self.sq,
            "buckets": self.buckets,
            "n_stores": self.n_stores,
            "group_sizes": {k: sum(e - s for s, e in v) for k, v in self.groups.items()},
            "names": [(n, p.numel()) for n, p in self.params],
            "skipped": self.skipped,
        }

    def group_sums(self, group: str) -> torch.Tensor:
        """The bucket sums of one parameter group, (buckets, group size), on the CPU."""
        return torch.cat([self.sums[:, s:e] for s, e in self.groups[group]], dim=1).cpu()

    def mean_gradient(self) -> torch.Tensor:
        """The mean per-trajectory gradient over everything seen, flat, on the CPU."""
        return (self.sums.sum(0) / max(1.0, float(self.n_traj.sum()))).cpu()


def cross(gram: torch.Tensor, n: torch.Tensor, a: list[int], b: list[int]) -> float:
    """Unbiased estimate of mu_a . mu_b from the buckets in `a` and `b`.

    Pairs of one bucket with itself are left out, so the per-trajectory noise
    does not enter: E[s_k . s_l] = n_k n_l (mu_a . mu_b) for k != l."""
    num = den = 0.0
    for k in a:
        for l in b:
            if k != l and n[k] > 0 and n[l] > 0:
                num += float(gram[k, l])
                den += float(n[k] * n[l])
    return num / den if den else float("nan")


def signal_noise(gram: torch.Tensor, n: torch.Tensor, idx: list[int] | None = None) -> dict:
    """Signal S = |mu|^2 and per-trajectory noise sigma2 = E|g - mu|^2 over the
    buckets `idx`, with a leave-one-bucket-out standard error on S."""
    idx = [k for k in (idx if idx is not None else range(len(n))) if n[k] > 0]
    s = cross(gram, n, idx, idx)
    ntot = float(sum(n[k] for k in idx))
    sigma2 = sum(float(gram[k, k]) - float(n[k]) ** 2 * s for k in idx) / ntot if ntot else float("nan")
    loo = [cross(gram, n, [j for j in idx if j != k], [j for j in idx if j != k]) for k in idx]
    m = len(loo)
    mean = sum(loo) / m if m else float("nan")
    se = ((m - 1) / m * sum((x - mean) ** 2 for x in loo)) ** 0.5 if m > 1 else float("nan")
    return {"S": s, "S_se": se, "sigma2": sigma2, "n": ntot, "buckets": len(idx)}


def expected_cosine(s: float, sigma2: float, n: float) -> float:
    """The cosine expected between two independent batches of `n` trajectories."""
    if not (s > 0) or not (sigma2 > 0):
        return 0.0 if not (s > 0) else 1.0
    return s / (s + sigma2 / n)
