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


class _Policy(torch.nn.Module):
    """A net with the report's group structure: a trunk, the two input encoders, a value head,
    two modules of the priority choice and two other heads."""

    def __init__(self):
        super().__init__()
        self.trunk = torch.nn.Linear(6, 5)
        self.cards = torch.nn.Linear(4, 3)
        self.assemble = torch.nn.Linear(7, 4)
        self.value_head = torch.nn.Linear(5, 1)
        self.pass_head = torch.nn.Linear(5, 1)
        self.ptr_query = torch.nn.Linear(5, 5)
        self.x_head = torch.nn.Linear(5, 3)
        self.tgt_query = torch.nn.Linear(5, 5)


def _report():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import grad_probe_report

    return grad_probe_report


def test_the_reports_groups_are_sums_over_disjoint_modules_and_heads_holds_no_input_encoder():
    rep = _report()
    torch.manual_seed(3)
    net = _Policy()
    probe = GradProbe(net, n_stores=1, buckets=16)
    span = {k: v for k, v in probe.groups.items()}
    mu = torch.zeros(probe.n_params)
    for s, e in span["pass_head"]:
        mu[s:e] = 0.5                       # the only signal in a head is in the priority choice
    for s, e in span["assemble"]:
        mu[s:e] = 2.0                       # and the assembler carries far more
    grads = mu + torch.randn(3000, probe.n_params)
    _feed(probe, net, grads, lambda i: 0, lambda i: i)
    res = probe.result()
    grams, sizes, members = rep.derive(res)
    sums = probe.sums.double()

    def direct(mods):
        cols = [c for m in mods for s, e in span[m] for c in range(s, e)]
        x = sums[:, cols]
        return x @ x.T

    want = {"inputs": ["cards", "assemble"], "value": ["value_head"], "prio": ["pass_head", "ptr_query"],
            "other_heads": ["x_head", "tgt_query"], "heads": ["pass_head", "ptr_query", "x_head", "tgt_query"],
            "not_trunk": ["cards", "assemble", "value_head", "pass_head", "ptr_query", "x_head", "tgt_query"]}
    for g, mods in want.items():
        assert members[g] == mods
        assert torch.allclose(grams[g], direct(mods), atol=1e-6)
        assert sizes[g] == sum(e - s for m in mods for s, e in span[m])
    # the groups partition the probe, and the old `heads` is everything outside the trunk
    parts = grams["trunk"] + grams["inputs"] + grams["value"] + grams["heads"]
    assert torch.allclose(parts, grams["all"], atol=1e-6) and grams["all"] is res["gram"]["all"]
    assert torch.allclose(grams["not_trunk"], res["gram"]["all"] - res["gram"]["trunk"], atol=1e-6)
    assert sizes["trunk"] + sizes["inputs"] + sizes["value"] + sizes["heads"] == sizes["all"] == probe.n_params
    n = res["n_traj"]
    t = {g: signal_noise(grams[g], n)["S"] / signal_noise(grams[g], n)["S_se"] for g in grams}
    assert t["prio"] > 4 and t["heads"] > 4 and abs(t["other_heads"]) < 4 and abs(t["value"]) < 4
    # the old group's signal is the assembler's, which is what hid the heads
    s_old, s_in, s_heads = (signal_noise(grams[g], n)["S"] for g in ("not_trunk", "inputs", "heads"))
    assert s_in / s_old > 0.95 and s_heads / s_old < 0.05
    assert abs(s_heads - 0.25 * sum(e - s for s, e in span["pass_head"])) < 4 * signal_noise(grams["heads"], n)["S_se"]


def test_a_probe_without_a_groups_modules_leaves_the_group_out_and_a_label_is_the_probes_directory():
    rep = _report()
    net = _Net()
    probe = GradProbe(net, n_stores=1, buckets=2)
    _feed(probe, net, torch.randn(8, probe.n_params), lambda i: 0, lambda i: i)
    grams, sizes, members = rep.derive(probe.result())
    assert set(grams) == {"all", "trunk", "head", "other_heads", "heads", "not_trunk"}
    assert members["other_heads"] == ["head"] and sizes["heads"] == 5 * 3 + 3
    assert rep.label("data/runs/m13-grad-probe/ns-i172-pg/probe.pt") == "ns-i172-pg"
    assert rep.label("out/lam08.pt") == "lam08" and rep.label("probe.pt") == "probe"


def test_the_auxiliary_heads_and_the_retired_scheduler_are_no_policy_head():
    """The Opus review of 12-17: `other_heads` was called every other policy
    head and held the auxiliary plan heads and the scheduler's modules, which
    were most of its parameters."""
    rep = _report()
    names = ["trunk", "pass_head", "x_head", "plan_act_head", "sched_query"]
    gram = {m: torch.full((2, 2), float(i + 1)) for i, m in enumerate(names)}
    gram["all"] = torch.stack([gram[m] for m in names]).sum(0)
    grams, sizes, members = rep.derive({"gram": gram, "group_sizes": {m: 10 * (i + 1) for i, m in enumerate(names)}})
    assert members["aux"] == ["plan_act_head", "sched_query"] and members["other_heads"] == ["x_head"]
    assert members["heads"] == ["pass_head", "x_head"] and sizes["heads"] == 20 + 30 and sizes["aux"] == 40 + 50
    assert torch.equal(grams["trunk"] + grams["heads"] + grams["aux"], grams["all"])
    assert torch.equal(grams["not_trunk"], grams["all"] - grams["trunk"])
