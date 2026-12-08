"""The gradient probe's bookkeeping and its signal and noise estimator."""

import torch

from anvil.training.grad_probe import GradProbe, bucket_of, cross, expected_cosine, signal_noise


class _Net(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.trunk = torch.nn.Linear(6, 5)
        self.head = torch.nn.Linear(5, 3)


def _feed(probe, net, grads, si_of, g_of):
    for i, g in enumerate(grads):
        off = 0
        for _, p in probe.params:
            p.grad = g[off : off + p.numel()].view_as(p).clone()
            off += p.numel()
        probe.add(si_of(i), g_of(i), reward=1.0)


def test_gram_matches_the_bucket_sums():
    torch.manual_seed(0)
    net = _Net()
    probe = GradProbe(net, n_stores=2, buckets=4)
    grads = torch.randn(40, probe.n_params)
    _feed(probe, net, grads, lambda i: i % 2, lambda i: i // 2)
    res = probe.result()
    sums = torch.zeros(8, probe.n_params)
    for i in range(40):
        sums[bucket_of(i % 2, i // 2, 4)] += grads[i]
    assert torch.allclose(res["gram"]["all"], (sums.double() @ sums.double().T), atol=1e-4)
    assert torch.allclose(res["gram"]["trunk"] + res["gram"]["head"], res["gram"]["all"], atol=1e-4)
    assert float(res["n_traj"].sum()) == 40
    assert abs(float(res["sq"]["all"].sum()) - float(grads.double().pow(2).sum())) < 1e-3
    assert torch.allclose(probe.mean_gradient(), grads.mean(0), atol=1e-5)


def test_estimator_recovers_a_known_signal_and_noise():
    torch.manual_seed(1)
    net = _Net()
    probe = GradProbe(net, n_stores=1, buckets=16)
    p = probe.n_params
    mu = torch.full((p,), 0.05)
    grads = mu + torch.randn(4000, p)
    _feed(probe, net, grads, lambda i: 0, lambda i: i)
    res = probe.result()
    sn = signal_noise(res["gram"]["all"], res["n_traj"])
    true_s = float(mu.pow(2).sum())
    assert abs(sn["S"] - true_s) < 4 * sn["S_se"]
    assert abs(sn["sigma2"] - p) / p < 0.05
    assert 0.0 < expected_cosine(sn["S"], sn["sigma2"], 2000) < 1.0


def test_pure_noise_reads_no_signal_and_identical_halves_read_one():
    torch.manual_seed(2)
    net = _Net()
    probe = GradProbe(net, n_stores=1, buckets=16)
    grads = torch.randn(2000, probe.n_params)
    _feed(probe, net, grads, lambda i: 0, lambda i: i)
    res = probe.result()
    sn = signal_noise(res["gram"]["all"], res["n_traj"])
    assert abs(sn["S"]) < 4 * sn["S_se"]
    # two stores fed the same constant gradient: the cross term is its squared norm
    probe = GradProbe(net, n_stores=2, buckets=2)
    g = torch.ones(probe.n_params)
    _feed(probe, net, [g] * 20, lambda i: i % 2, lambda i: i)
    res = probe.result()
    assert abs(cross(res["gram"]["all"], res["n_traj"], [0, 1], [2, 3]) - probe.n_params) < 1e-6


def test_skipped_tensors_are_left_out():
    net = _Net()
    probe = GradProbe(net, n_stores=1, buckets=2, skip=frozenset({"head.weight", "head.bias"}))
    assert [n for n, _ in probe.params] == ["trunk.weight", "trunk.bias"]
    assert probe.n_params == 6 * 5 + 5
    assert probe.result()["skipped"] == ["head.bias", "head.weight"]
