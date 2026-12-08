"""Cross two gradient probes of the same games: is one estimator's mean gradient the other's?

Both probes must come from `rl.py --grad-probe ... --grad-probe-save-sums <group>` on the
same stores with the same bucketing, so bucket k holds the same games in each. The product
of bucket k of probe A with bucket l of probe B, k != l, has expectation n_k n_l (mu_A . mu_B):
the games differ, so the noise the two estimators share on one game does not enter. The
cosine printed is (mu_A . mu_B) / sqrt(S_A S_B), each S from the probe's own off-diagonal
products; the standard error is a leave-one-bucket-out jackknife.

Usage: grad_probe_cross.py A/probe.pt B/probe.pt [C/probe.pt ...]   (every pair against the first)
"""
from __future__ import annotations

import sys

import torch


def off_diag(g: torch.Tensor, n: torch.Tensor, keep: list[int]) -> float:
    num = den = 0.0
    for k in keep:
        for l in keep:
            if k != l:
                num += float(g[k, l])
                den += float(n[k] * n[l])
    return num / den if den else float("nan")


def jack(g: torch.Tensor, n: torch.Tensor) -> tuple[float, float]:
    idx = [k for k in range(len(n)) if n[k] > 0]
    est = off_diag(g, n, idx)
    loo = [off_diag(g, n, [j for j in idx if j != k]) for k in idx]
    m = sum(loo) / len(loo)
    se = ((len(loo) - 1) / len(loo) * sum((x - m) ** 2 for x in loo)) ** 0.5
    return est, se


def gram(x: torch.Tensor, y: torch.Tensor, chunk: int = 200_000) -> torch.Tensor:
    """x @ y.T in float64, a column chunk at a time (the sums are memory-mapped float32)."""
    g = torch.zeros(x.shape[0], y.shape[0], dtype=torch.float64)
    for c in range(0, x.shape[1], chunk):
        g += x[:, c:c + chunk].double() @ y[:, c:c + chunk].double().T
    return g


def main() -> None:
    paths = sys.argv[1:]
    loaded = [torch.load(p + ".sums", map_location="cpu", mmap=True) for p in paths]
    a = loaded[0]
    sa = a["sums"]
    n = a["n_traj"]
    s_a, se_a = jack(gram(sa, sa), n)
    print(f"group {a['group']}; reference {paths[0]}: S {s_a:.3e} +- {se_a:.1e}")
    print("| probe | S | S / se | mu . mu_ref | / se | cosine with the reference |")
    print("|---|---|---|---|---|---|")
    for p, b in zip(paths[1:], loaded[1:]):
        assert torch.equal(b["n_traj"], n), "the two probes do not bucket the same trajectories"
        sb = b["sums"]
        s_b, se_b = jack(gram(sb, sb), n)
        x = gram(sa, sb)
        c, se_c = jack((x + x.T) / 2, n)
        cos = c / (s_a * s_b) ** 0.5 if s_a > 0 and s_b > 0 else float("nan")
        print(f"| {p} | {s_b:.3e} | {s_b / se_b:+.1f} | {c:.3e} | {c / se_c:+.1f} | {cos:+.2f} |")


if __name__ == "__main__":
    main()
