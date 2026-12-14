"""The lookahead pilot's fit and offline evaluator (docs/design/v2-lookahead-pilot.md): the
identity through the real optimizer path, the freeze, the checkpoint a server loads, and the
evaluator's figures on windows whose answers are known."""

from __future__ import annotations

import inspect
import json
import math

import pytest
import torch

from anvil.training.dataset import TASKS, collate
from anvil.training.lookahead_distill import (
    DATA_KEYS,
    FROZEN_PREFIXES,
    LIMIT_CONFIG_VERSION,
    UNSERVED_PREFIXES,
    CacheRefused,
    DevCache,
    FromData,
    Limits,
    NotPairable,
    Population,
    _loader_args,
    checkpoint_config,
    clustered_mean,
    clustered_ratio,
    compare_evals,
    compare_main,
    config_abilities,
    cycle,
    data_batches,
    data_keywords,
    evaluate,
    evaluate_many,
    evaluate_many_main,
    fit,
    fold_identity,
    freeze,
    from_data,
    grid_position,
    identity_guard,
    limit_config,
    paired_difference,
    permute_in_s,
    same_path,
    select_checkpoint,
    select_main,
    state_equal,
    synthetic_attach_tilt,
    synthetic_tilt,
    teacher_logprobs,
    top_in_s,
)
from anvil.training.lookahead_loss import lookahead_loss
from tests.test_lookahead_loss import (  # noqa: F401
    _restore_determinism,
    every_factor_batch,
    ex,
    tiny_net,
)

NAN = float("nan")
SERVED = ("choose", "mull_keep")  # the factors the evaluator's fixture exercises
TCFG = {"embed": "e", "pool_manifest": "p", "abilities": "data/embeddings/abil-old", "alloc_fit": {"tau": 0.02},
        "surface_tasks": "surf_one"}
ABILITIES = "/somewhere/else/data/embeddings/abil-new"


def copies() -> tuple:
    teacher, student = tiny_net(0), tiny_net(0)
    student.load_state_dict(teacher.state_dict())
    return teacher, student


def bits_changed(net, ref: dict) -> list[str]:
    return [n for n, p in net.named_parameters()
            if not torch.equal(p.detach().view(torch.int32), ref[n].view(torch.int32))]


def priority_batch(n: int = 16) -> dict:
    """Priority windows of four candidates: pass, a land and two spells."""
    torch.manual_seed(2)
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    return collate([ex("priority", cand_rows=i64([-1, 0, 1, 2]), cand_sa=i64([-1, 0, 2, 3]),
                       cand_kind=i64([-1, 0, 1, 1])) for _ in range(n)])


# ---------------------------------------------------------------- the fit


def test_fit_with_the_tilt_off_leaves_every_parameter_bit_identical(tmp_path):
    batch = every_factor_batch()
    moved = {}
    for exact in (True, False):
        teacher, student = copies()
        ref = {n: p.detach().clone() for n, p in student.named_parameters()}
        res = fit(teacher, student, cycle([batch]), tmp_path / str(exact), TCFG, ABILITIES, steps=60, lr=3e-5,
                  warmup=5, save_every=30, device="cpu", exact=exact, log_every=20, precision="fp32")
        assert res["step"] == 60 and res["tilted"] == 0 and res["nonfinite"] == 0
        assert res["identity"] == {"outputs_equal": True, "gnorm_anchor_tilt_off": 0.0}
        moved[exact] = bits_changed(student, ref)
    assert moved[True] == []
    assert moved[False]  # the ordinary divergence's rounding residue, turned into steps by Adam
    assert sorted(p.name for p in (tmp_path / "True").glob("step-*.pt")) == ["step-0.pt", "step-30.pt", "step-60.pt"]
    rows = [json.loads(line) for line in (tmp_path / "True" / "metrics.jsonl").read_text().splitlines()]
    assert [r["step"] for r in rows] == [20, 40, 60]
    assert all(r["loss"] == 0.0 and r["grad_norm_max"] == 0.0 and r["tilted_windows"] == 0 for r in rows)
    assert rows[0]["loss_tilted"] is None and rows[0]["loss_anchored"] == 0.0
    assert rows[0]["factors"]["atk_cnt"]["n"] > 0


def test_fit_moves_only_what_it_may_and_the_tilted_loss_falls(tmp_path):
    teacher, student = copies()
    ref = {n: p.detach().clone() for n, p in student.named_parameters()}
    batches = synthetic_tilt(cycle([priority_batch()]), 1.0, seed=0)
    res = fit(teacher, student, batches, tmp_path, TCFG, ABILITIES, steps=150, lr=1e-3, warmup=10, device="cpu",
              temperature=0.05, attach=synthetic_attach_tilt, log_every=50, precision="fp32")
    assert res["tilted"] > 150 * 8
    # the first batch's guard: with the tilt on, a gradient inside S and nowhere else
    assert res["identity"]["gnorm_tilt"] > 0 and res["identity"]["gnorm_anchor_tilt_on"] == 0.0
    assert res["identity"]["outside_s_checked"]
    changed = bits_changed(student, ref)
    assert changed and not any(n.startswith(FROZEN_PREFIXES + UNSERVED_PREFIXES) for n in changed)
    assert student.value_stopgrad and student.alloc_stopgrad
    rows = [json.loads(line) for line in (tmp_path / "metrics.jsonl").read_text().splitlines()]
    assert rows[-1]["loss_tilted"] < 0.7 * rows[0]["loss_tilted"]
    assert rows[-1]["grad_norm"] > 0 and rows[-1]["tilted_windows"] == res["tilted"]
    assert rows[-1]["factors"]["tilt"]["n"] > 0 and "gnorm_tilt" in rows[-1]["factors"]
    # the teacher is where it started
    assert bits_changed(teacher, ref) == []


def test_fit_needs_a_temperature_and_a_target_for_tilted_windows(tmp_path):
    teacher, student = copies()
    batches = synthetic_tilt(cycle([priority_batch()]), 1.0, seed=0)
    with pytest.raises(ValueError, match="temperature"):
        fit(teacher, student, batches, tmp_path, TCFG, ABILITIES, steps=1, lr=1e-5, device="cpu",
            attach=synthetic_attach_tilt)
    with pytest.raises(ValueError, match="payment"):
        fit(teacher, student, batches, tmp_path, {**TCFG, "pay_fit": {"n": 1}}, ABILITIES, steps=1, lr=1e-5,
            device="cpu", temperature=0.05, attach=synthetic_attach_tilt)
    with pytest.raises(ValueError, match="tilt_y"):  # no attach function and no target in the batch
        fit(teacher, student, batches, tmp_path, TCFG, ABILITIES, steps=1, lr=1e-5, device="cpu", temperature=0.05)


def test_checkpoint_is_the_teachers_with_the_table_named_and_no_allocation_fit(tmp_path):
    teacher, student = copies()
    fit(teacher, student, [], tmp_path, TCFG, ABILITIES, steps=0, lr=1e-5, device="cpu",
        provenance={"teacher": "t.pt", "teacher_sha256": "abc", "seed": 7})
    ck = torch.load(tmp_path / "step-0.pt", map_location="cpu", weights_only=False)
    assert set(ck) == {"step", "model", "config"} and ck["step"] == 0
    cfg = ck["config"]
    assert cfg["abilities"] == "data/embeddings/abil-new" and "alloc_fit" not in cfg
    assert {k: cfg[k] for k in ("embed", "pool_manifest", "surface_tasks")} == \
        {k: TCFG[k] for k in ("embed", "pool_manifest", "surface_tasks")}
    prov = cfg["lookahead_distill"]
    assert prov["teacher"] == "t.pt" and prov["teacher_sha256"] == "abc" and prov["seed"] == 7
    assert prov["step"] == 0 and prov["lr"] == 1e-5 and prov["precision"] == "bf16" and prov["temperature"] is None
    assert prov["no_carry"] is True and prov["placebo_seed"] is None and prov["trainable_parameters"] > 0
    assert any(n.startswith("value_head.") for n in prov["frozen"])
    assert any(n.startswith("sched_") for n in prov["frozen"]) and any(n.startswith("pay_") for n in prov["frozen"])
    want = teacher.state_dict()
    assert ck["model"].keys() == want.keys() and all(torch.equal(ck["model"][k], v) for k, v in want.items())
    # a net loaded from it the way the server loads one answers as the teacher does
    served, base = tiny_net(5), tiny_net(0)
    served.load_compat(ck["model"])
    served.eval(), base.eval()
    batch = every_factor_batch()
    with torch.no_grad():
        a, b = base(dict(batch)), served(dict(batch))
    assert all(torch.equal(a[k], b[k]) for k in a if isinstance(a[k], torch.Tensor))


def test_config_names_the_table_relative_to_a_checkout():
    assert config_abilities("data/embeddings/abil-x") == "data/embeddings/abil-x"
    assert config_abilities("/a/b/data/embeddings/abil-x") == "data/embeddings/abil-x"
    assert config_abilities("/tmp/tables/abil-x") == "/tmp/tables/abil-x"
    assert checkpoint_config({"alloc_fit": 1, "k": 2}, "abil", {"p": 1}) == \
        {"k": 2, "abilities": "abil", "lookahead_distill": {"p": 1}}


def test_freeze_and_same_path():
    teacher, student = copies()
    frozen = freeze(student)
    assert frozen and all(n.startswith(FROZEN_PREFIXES + UNSERVED_PREFIXES) for n in frozen)
    tops = {n.split(".")[0] for n in frozen}
    assert {"cand_abil_proj", "value_head", "alloc_head", "pay_query", "pay_bias", "plan_act_head",
            "sched_query", "opt_query"} <= tops
    # read on every forward or by a served head, so trained
    assert not any(n.startswith(("assemble.plan_tok", "opt_kind_emb", "surf_", "ptr_", "trunk.")) for n in frozen)
    assert "assemble.plan_proj.weight" in frozen and any(n.startswith("assemble.sched_") for n in frozen)
    same_path(teacher, student)
    assert teacher.training and student.training and torch.are_deterministic_algorithms_enabled()
    # the teacher's parameters carry the student's flags, which pick the same kernels
    assert {n: p.requires_grad for n, p in teacher.named_parameters()} == \
        {n: p.requires_grad for n, p in student.named_parameters()}
    with torch.no_grad():
        student.cand_abil_proj.weight[0, 0] = 0.1
    with pytest.raises(ValueError, match="cand_abil_proj"):
        freeze(student)
    student.extra = torch.nn.Dropout(0.1)
    with pytest.raises(ValueError, match="dropout"):
        same_path(teacher, student)


def test_synthetic_tilt_gives_a_target_the_loss_accepts():
    teacher, student = copies()
    freeze(student)
    same_path(teacher, student)
    batch = next(synthetic_tilt([priority_batch()], 1.0, seed=3))
    on, s = batch["tilt_on"], batch["tilt_s"]
    assert int(on.sum()) >= 8 and bool(s[on][:, 0].all()) and bool((s[on].sum(1) >= 2).all())
    assert not bool(s[~on].any()) and bool(torch.isnan(batch["tilt_q"][~s]).all())
    with torch.no_grad():
        t_out = teacher(dict(batch))
    lp = teacher_logprobs(t_out)
    assert lp.dtype == torch.float64 and bool(torch.isneginf(lp[~batch["cand_mask"]]).all())
    batch = synthetic_attach_tilt(batch, lp, 0.05)
    y, p = batch["tilt_y"].double(), lp.double().exp()
    assert torch.allclose(y.sum(-1), torch.ones(y.shape[0], dtype=torch.float64), atol=1e-6)
    # the teacher's mass on S is kept, and its mass outside S is untouched
    assert torch.allclose((y * s).sum(-1), (p * s).sum(-1), atol=1e-6)
    assert torch.allclose(y[~s], p[~s], atol=1e-7)
    _, stats = lookahead_loss(t_out, student(dict(batch)), batch)
    assert stats["tilt"][1] == int(on.sum()) and stats["tilt"][0] > 0


def test_loader_arguments_need_an_equals_sign():
    assert _loader_args(["rule=all", "counts=[32, 32, 64]", "join=alloc"]) == \
        {"rule": "all", "counts": [32, 32, 64], "join": "alloc"}
    for bad in ("rule", "=all"):
        with pytest.raises(ValueError, match="KEY=VALUE"):
            _loader_args([bad])


# ---------------------------------------------------------------- the evaluator


def test_clustered_mean_is_the_ratio_estimators():
    got = clustered_mean([1.0, 1.0, 0.0, 0.0], [7, 7, 9, 9])
    assert got == {"mean": 0.5, "se": 0.5, "n": 4, "clusters": 2}
    # four windows each its own cluster: the ordinary standard error of a mean
    got = clustered_mean([1.0, 1.0, 0.0, 0.0], [0, 1, 2, 3])
    assert got["se"] == pytest.approx(math.sqrt((4 * 0.25 / 3) / 4))
    assert clustered_mean([2.0, 4.0], [1, 1]) == {"mean": 3.0, "se": None, "n": 2, "clusters": 1}
    assert clustered_mean([], []) == {"mean": None, "se": None, "n": 0, "clusters": 0}


def test_top_in_s_and_the_placebos_permutation():
    lg = torch.tensor([[0.0, 2.0, 1.0, 5.0], [3.0, 2.0, 1.0, 5.0]])
    s = torch.tensor([[True, True, True, False], [False, True, True, False]])
    assert top_in_s(lg, s).tolist() == [1, 1]
    q = torch.tensor([[0.1, 0.2, 0.3, NAN], [NAN, 0.5, 0.6, NAN]])
    v = torch.stack([q.double(), q.double() + 1.0], -1)
    batch = {"tilt_on": torch.tensor([True, True]), "tilt_s": s, "tilt_q": q, "tilt_v": v,
             "game": torch.tensor([7, 7]), "dec_seq": torch.tensor([3, 4])}
    out = permute_in_s(batch, 0)
    for i in range(2):
        assert sorted(out["tilt_q"][i][s[i]].tolist()) == sorted(q[i][s[i]].tolist())
        assert bool(torch.isnan(out["tilt_q"][i][~s[i]]).all())
        # both rolls of a member move together, and with tilt_q
        assert torch.equal(out["tilt_v"][i][s[i]][:, 1], out["tilt_v"][i][s[i]][:, 0] + 1.0)
        assert torch.allclose(out["tilt_v"][i][s[i]][:, 0].float(), out["tilt_q"][i][s[i]])
    assert torch.equal(out["tilt_s"], s) and torch.equal(batch["tilt_q"].nan_to_num(), q.nan_to_num())
    # a window's permutation is its own: the same alone, in another batch, at another position
    alone = permute_in_s({k: x[1:] for k, x in batch.items()}, 0)
    assert torch.equal(alone["tilt_q"][0].nan_to_num(), out["tilt_q"][1].nan_to_num())
    flipped = permute_in_s({k: x.flip(0) for k, x in batch.items()}, 0)
    assert torch.equal(flipped["tilt_q"].flip(0).nan_to_num(), out["tilt_q"].nan_to_num())
    # some seed moves a window, and another seed draws another permutation
    draws = {tuple(permute_in_s(batch, seed)["tilt_q"][0, :3].tolist()) for seed in range(12)}
    assert len(draws) > 1
    with pytest.raises(ValueError, match="game"):
        permute_in_s({k: x for k, x in batch.items() if k != "game"}, 0)


class _Fixed(torch.nn.Module):
    """A tiny AnvilNet whose priority logits are a table, a row per window (`row_id`)."""

    def __init__(self, table: torch.Tensor):
        super().__init__()
        self.base = tiny_net(0)
        self.table: torch.Tensor
        self.register_buffer("table", table)

    def forward(self, batch: dict) -> dict:
        out = self.base(batch)
        out["policy_logits"] = torch.where(out["policy_logits"] < -1e8, out["policy_logits"],
                                           self.table[batch["row_id"]].to(out["policy_logits"].dtype))
        return out


L3 = math.log(3.0)
#            teacher                 student                 what the window is
WINDOWS = [
    ([0.0, 2.0, 1.0, 5.0], [0.0, 1.0, 2.0, 5.0]),  # 0  top in S moves 1 -> 2: +0.4
    ([0.0, 2.0, 1.0, 5.0], [3.0, 2.0, 1.0, 5.0]),  # 1  top in S moves 1 -> 0: -0.3
    ([0.0, 2.0, 1.0, 5.0], [0.0, 2.5, 1.0, 5.0]),  # 2  unchanged
    ([0.0, 2.0, 1.0, 5.0], [0.0, 1.0, 2.0, 5.0]),  # 3  moves 1 -> 2 at equal value: a tie
    ([0.0, 2.0, 1.0, 5.0], [0.0, 1.0, 2.0, 5.0]),  # 4  a gain outside the development fold
    ([0.0, 2.0, 1.0, 5.0], [0.0, 1.0, 2.0, 5.0]),  # 5  one candidate in S: no choice within S
    ([0.0, 0.0, 0.0, 0.0], [L3, 0.0, 0.0, 0.0]),   # 6  anchored, two candidates: pass 0.50 -> 0.75
    ([0.0, 0.0, 0.0, 0.0], [0.0, L3, 0.0, 0.0]),   # 7  anchored, two candidates: pass 0.50 -> 0.25
    ([0.0, 0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 0.0]),  # 8  a mulligan keep
]


def eval_batch() -> dict:
    torch.manual_seed(4)
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    four = dict(cand_rows=i64([-1, 0, 1, 2]), cand_sa=i64([-1, 0, 2, 3]), cand_kind=i64([-1, 0, 1, 1]))
    two = dict(cand_rows=i64([-1, 0]), cand_sa=i64([-1, 0]), cand_kind=i64([-1, 0]))
    batch = collate([*(ex("priority", **four) for _ in range(6)), ex("priority", **two), ex("priority", **two),
                     ex("mull_keep", bool_label=i64(1))])
    s = torch.zeros(9, 4, dtype=torch.bool)
    s[:5, :3] = True
    s[5, 0] = True
    q = torch.tensor([0.2, 0.5, 0.9, NAN]).repeat(9, 1)
    q[3] = torch.tensor([0.2, 0.5, 0.5, NAN])
    batch.update({
        "row_id": torch.arange(9),
        "tilt_on": torch.tensor([True] * 6 + [False] * 3),
        "tilt_s": s, "tilt_q": q.masked_fill(~s, NAN),
        "tilt_fired": torch.tensor([True] + [False] * 8),
        "tilt_floor": torch.tensor([False, False, True] + [False] * 6),
        "matchup": i64([0, 0, 1, 1, 2, 2, 3, 4, 5]),
        "fold_dev": torch.tensor([True, True, True, True, False, True, True, True, True]),
        "game": i64([11] * 9), "dec_seq": torch.arange(9),
    })
    return batch


def fixed_pair() -> tuple:
    return (_Fixed(torch.tensor([w[0] for w in WINDOWS])), _Fixed(torch.tensor([w[1] for w in WINDOWS])))


def test_evaluator_reads_the_known_windows():
    teacher, student = fixed_pair()
    res = evaluate(teacher, student, [eval_batch()], "cpu", permutation_seed=None, precision="fp32")
    assert res["windows"] == 8 and res["tilted_windows"] == 4 and res["tilted_without_two_in_s"] == 1
    t = res["tilted"]
    # dq = [+0.4, -0.3, 0, 0] in matchups [0, 0, 1, 1]
    assert t["G"]["mean"] == pytest.approx(0.025) and t["G"]["se"] == pytest.approx(0.025)
    assert t["G"]["n"] == 4 and t["G"]["clusters"] == 2
    assert (t["changed"], t["gain"], t["loss"], t["tie"]) == (0.75, 0.25, 0.25, 0.25)
    assert t["G_where_changed"] == pytest.approx(0.1 / 3)
    assert t["by_fired"]["fired"]["G"]["mean"] == pytest.approx(0.4) and t["by_fired"]["fired"]["G"]["n"] == 1
    assert t["by_fired"]["not_fired"]["G"]["mean"] == pytest.approx(-0.1)
    assert t["by_floor"]["floor"]["G"]["mean"] == 0.0 and t["by_floor"]["floor"]["changed"] == 0.0
    assert t["by_floor"]["not_floor"]["G"]["mean"] == pytest.approx(0.1 / 3)
    # the mass on S and outside it, from the tables themselves
    pt = torch.softmax(torch.tensor([w[0] for w in WINDOWS[:4]], dtype=torch.float64), -1)
    ps = torch.softmax(torch.tensor([w[1] for w in WINDOWS[:4]], dtype=torch.float64), -1)
    assert t["mass_on_s"]["teacher"]["mean"] == pytest.approx(float(pt[:, :3].sum(1).mean()))
    assert t["mass_on_s"]["student"]["mean"] == pytest.approx(float(ps[:, :3].sum(1).mean()))
    assert t["mass_on_s"]["rise"]["mean"] == pytest.approx(float((ps[:, :3].sum(1) - pt[:, :3].sum(1)).mean()))
    # without tilt_void the void limit is unavailable; the mass outside S is read without a verdict
    assert res["void"]["basis"] == "unavailable" and "rise" not in res["void"]
    assert res["limits_unavailable"] == ["void_mass_rise"]
    assert res["outside_s"]["verdict"] is None
    assert res["outside_s"]["rise"]["mean"] == pytest.approx(float((ps[:, 3] - pt[:, 3]).mean()))
    assert t["pass"]["mean"]["mean"] == pytest.approx(100 * float((ps[:, 0] - pt[:, 0]).mean()))
    assert res["permutation_check"]["G"] is None and res["permutation_check"]["verdict"] is None
    # each net's overall top is candidate 3, outside S, on every tilted window
    assert t["top_in_s"]["teacher_share"]["mean"] == 0.0 and t["top_in_s"]["student_share"]["mean"] == 0.0
    assert t["top_in_s"]["G"]["n"] == 0
    # per-matchup sums, for a paired comparison of two checkpoints
    assert [[m, pytest.approx(v), n] for m, v, n in t["G_by_matchup"]] == [[0, 0.1, 2], [1, 0.0, 2]]
    # the two anchored windows: +25 points and -25 points, each its own matchup
    p = res["pass_anchored"]
    assert p["mean"]["mean"] == pytest.approx(0.0) and p["mean"]["n"] == 2
    assert p["toward_pass"]["mean"] == pytest.approx(12.5) and p["toward_pass"]["se"] == pytest.approx(12.5)
    assert p["away_from_pass"]["mean"] == pytest.approx(12.5)
    assert res["closed_mass"]["max"] < 1e-12 and res["closed_mass"]["n"] == 7
    # the anchored choice: KL([.5, .5] || [.75, .25]) on each of the two windows
    kl = 0.5 * math.log(0.5 / 0.75) + 0.5 * math.log(0.5 / 0.25)
    assert res["factors"]["choose"]["kl"] == pytest.approx(kl) and res["factors"]["choose"]["n"] == 2
    assert res["factors"]["tilt_teacher"]["n"] == 5 and "tilt" not in res["factors"]
    verdict = {r["name"]: r for r in res["limits"]}
    assert not verdict["divergence:choose"]["ok"] and verdict["divergence:choose"]["limit"] == 0.010
    # the evidence beside the verdict: windows, choices and the matchup-clustered error
    ch = verdict["divergence:choose"]
    assert ch["windows"] == 2 and ch["choices"] == 2 and ch["clusters"] == 2 and ch["se"] == pytest.approx(0.0)
    assert verdict["divergence:mull_keep"]["ok"] and verdict["divergence:mull_keep"]["limit"] == 0.025
    assert verdict["divergence:mull_keep"]["choices"] == 1 and verdict["divergence:mull_keep"]["se"] is None
    assert not verdict["pass_toward"]["ok"] and not verdict["pass_away"]["ok"]
    assert verdict["pass_toward"]["windows"] == 2 and verdict["pass_toward"]["se"] == pytest.approx(12.5)
    # the pooled priority and pass rows are reported, not checked: those limits are read on the other and
    # anchor streams apart; the other factors are checked pooled
    assert not verdict["pass_toward"]["checked"] and not verdict["divergence:choose"]["checked"]
    assert verdict["divergence:mull_keep"]["checked"] and verdict["divergence:mull_keep"]["population"] == "pooled"
    # both readings of pass movement: the per-direction one is checked, the mean signed shift is not
    assert p["checked"].startswith("toward_pass and away_from_pass")
    shift = verdict["pass_mean_shift"]
    assert shift["value"] == pytest.approx(0.0) and shift["ok"] and not shift["checked"]
    assert "void_mass_rise" not in verdict
    # the factors with no real choice are unexercised, not passing
    assert "x" in res["unexercised"] and "divergence:x" not in verdict and res["x_factor"]["n"] == 0
    assert "atk" in res["unexercised"]
    # the read-outs that are not a divergence sit apart from the factors
    assert {"value_abs", "alloc_abs", "loss"} <= set(res["readouts"]) and "value_abs" not in res["factors"]
    # it fails closed, and each reason names itself: without a stream key the priority and pass limits'
    # populations are missing
    why = res["inside_limits_why_not"]
    assert res["inside_limits"] is False
    assert "void_mass_rise unavailable: no batch with tilted windows carries tilt_void" in why
    assert any(w.startswith("served factors unexercised: ") and "'x'" in w for w in why)
    assert "divergence:choose on other unavailable: the batches carry no stream" in why
    assert "pass_away on anchor unavailable: the batches carry no stream" in why
    assert not any("pass_mean_shift" in w for w in why)
    # the limits' configuration and the population's fingerprint are in the result
    assert res["limit_config"]["version"] == LIMIT_CONFIG_VERSION
    assert res["population"]["windows"] == 8 and res["population"]["tilt_on_windows"] == 5
    json.dumps(res)  # it is written as JSON


def test_evaluator_takes_a_placebo_a_void_mask_and_limits():
    teacher, student = fixed_pair()
    batch = eval_batch()
    void = torch.zeros(9, 4, dtype=torch.bool)
    void[:, 1] = True
    idvoid = torch.zeros(9, 4, dtype=torch.bool)
    idvoid[:, 2] = True
    res = evaluate(teacher, student, [streamed({**batch, "tilt_void": void, "tilt_idvoid": idvoid})], "cpu",
                   precision="fp32", limits=Limits(choose=1.0, factor=1.0, void=1.0, pass_points=50.0), served=SERVED)
    pt = torch.softmax(torch.tensor([w[0] for w in WINDOWS[:4]], dtype=torch.float64), -1)
    ps = torch.softmax(torch.tensor([w[1] for w in WINDOWS[:4]], dtype=torch.float64), -1)
    assert res["void"]["basis"] == "tilt_void"
    assert res["void"]["teacher"]["mean"] == pytest.approx(float(pt[:, 1].mean()))
    assert res["void"]["rise"]["mean"] == pytest.approx(float((ps[:, 1] - pt[:, 1]).mean()))
    # the identity voids' mass is read beside it, without a verdict
    iv = res["void"]["identity_void"]
    assert iv["basis"] == "tilt_idvoid" and iv["verdict"] is None
    assert iv["rise"]["mean"] == pytest.approx(float((ps[:, 2] - pt[:, 2]).mean()))
    assert not any(r["name"].startswith("identity") for r in res["limits"])
    assert res["inside_limits"] is True and res["limit_values"]["pass_points"] == 50.0
    assert {r["name"] for r in res["limits"]} >= {"void_mass_rise"} and not res["limits_unavailable"]
    vr = next(r for r in res["limits"] if r["name"] == "void_mass_rise")
    assert vr["windows"] == 4 and vr["clusters"] == 2
    # the diagnostics beside it, not checked: the positive part and greedy void picks, identity void's baseline
    d = res["diagnostics"]
    assert d["checked"] is False
    rise = (ps[:, 1] - pt[:, 1]).clamp(min=0)
    assert d["void"]["positive_part"]["mean"] == pytest.approx(float(rise.mean()))
    # each net's overall top is candidate 3, never void, on every tilted window
    assert d["void"]["greedy_picks"] == {"teacher": 0, "student": 0, "teacher_only": 0, "student_only": 0, "windows": 4}
    assert d["identity_void"]["teacher"]["mean"] == pytest.approx(float(pt[:, 2].mean()))
    # G with both tops in S over every tilted window: neither net's top is in S here
    assert d["G_both_tops_in_s"]["mean"] == 0.0 and d["G_both_tops_in_s"]["n"] == 4
    assert d["G_fired"]["mean"] == pytest.approx(0.4) and d["G_unfired"]["n"] == 3
    # choose_act: the anchored windows whose teacher's top is not pass (both tie at pass, so none here), by stream
    assert d["choose_act"]["pooled"]["n"] == 0
    # the permutation check: each window's values permuted within S at scoring time, by window
    a = evaluate(teacher, student, [eval_batch()], "cpu", permutation_seed=1, precision="fp32")
    b = evaluate(teacher, student, [eval_batch()], "cpu", permutation_seed=1, precision="fp32")
    pc = a["permutation_check"]
    assert pc["basis"].startswith("values permuted within S") and pc["verdict"] is None
    assert pc["G"] == b["permutation_check"]["G"] and pc["G"]["n"] == 4
    assert a["tilted"]["G"]["mean"] == pytest.approx(0.025)  # G itself reads the true values


def with_void(batch: dict) -> dict:
    return {**batch, "tilt_void": torch.zeros_like(batch["tilt_s"])}


def streamed(batch: dict) -> dict:
    """The fixture's windows on the loader's streams: 0-5 the tilted stream, 6 the other stream, 7-8 the
    anchor stream, 8 its hold-out (read beside the fold)."""
    out = {**batch, "stream": torch.tensor([0] * 6 + [1, 2, 2]), "anchor_holdout": torch.tensor([False] * 8 + [True])}
    out["fold_dev"] = batch["fold_dev"] & ~out["anchor_holdout"]
    return out


def test_evaluator_reads_a_teacher_against_itself_as_no_change():
    teacher, _ = fixed_pair()
    same, _ = fixed_pair()
    res = evaluate(teacher, same, [streamed(with_void(eval_batch())), streamed(with_void(eval_batch()))], "cpu",
                   precision="fp32", served=SERVED)
    assert res["windows"] == 16 and res["tilted_windows"] == 8
    t = res["tilted"]
    assert t["G"]["mean"] == 0.0 and t["changed"] == 0.0 and t["mass_on_s"]["rise"]["mean"] == 0.0
    assert all(f["kl"] == 0.0 for f in res["factors"].values() if "kl" in f)
    assert res["pass_anchored"]["toward_pass"]["mean"] == 0.0 and res["inside_limits"] is True
    # max_batches stops early, and a batch without the fold key counts whole
    batch = {k: v for k, v in eval_batch().items() if k != "fold_dev"}
    res = evaluate(teacher, same, [batch, batch], "cpu", max_batches=1, precision="fp32")
    assert res["windows"] == 9 and res["tilted_windows"] == 5


def test_inside_limits_fails_closed_on_what_it_cannot_read():
    teacher, same = fixed_pair()[0], fixed_pair()[0]
    # a teacher against itself on the evaluator's fixture: no divergence anywhere, yet not inside the
    # limits while a limit or its population is unavailable or a served factor unexercised
    res = evaluate(teacher, same, [eval_batch()], "cpu", precision="fp32")
    assert all(r["ok"] for r in res["limits"]) and res["inside_limits"] is False
    assert res["limits_unavailable"] == ["void_mass_rise"]
    assert any(w.startswith("served factors unexercised") for w in res["inside_limits_why_not"])
    # without the stream key the priority and pass limits' two populations are missing
    res = evaluate(teacher, same, [eval_batch()], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == [
        "void_mass_rise unavailable: no batch with tilted windows carries tilt_void",
        *(f"{name} on {pop} unavailable: the batches carry no stream" for pop in ("other", "anchor")
          for name in ("divergence:choose", "pass_toward", "pass_away"))]
    res = evaluate(teacher, same, [streamed(eval_batch())], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == ["void_mass_rise unavailable: no batch with tilted windows carries tilt_void"]
    # tilt_void on some tilted batches and not others
    res = evaluate(teacher, same, [streamed(with_void(eval_batch())), streamed(eval_batch())], "cpu",
                   precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == ["void_mass_rise unavailable: tilt_void on 1 of 2 batches with tilted windows"]
    # no anchored priority window with a choice: the pass limit has nothing to read on either stream
    batch = streamed(with_void(eval_batch()))
    batch["choice_on"] = torch.tensor([True] * 6 + [False, False, True])
    res = evaluate(teacher, same, [batch], "cpu", precision="fp32", served=SERVED)
    assert res["limits_unavailable"] == ["pass_away", "pass_toward"] and res["inside_limits"] is False
    why = res["inside_limits_why_not"]
    for pop in ("other", "anchor"):
        assert f"divergence:choose on {pop} unavailable: no anchored priority window with a real choice" in why
        assert f"pass_toward on {pop} unavailable: no anchored priority window with a choice" in why
        assert f"pass_away on {pop} unavailable: no anchored priority window with a choice" in why
    # one stream empty is enough: the other stream's window is a forced ask, the anchor stream's is read
    batch = streamed(with_void(eval_batch()))
    batch["choice_on"] = torch.tensor([True] * 6 + [False, True, True])
    res = evaluate(teacher, same, [batch], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == [
        "divergence:choose on other unavailable: no anchored priority window with a real choice",
        "pass_toward on other unavailable: no anchored priority window with a choice",
        "pass_away on other unavailable: no anchored priority window with a choice"]
    # every limit read on its population and every factor exercised: inside
    res = evaluate(teacher, same, [streamed(with_void(eval_batch()))], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits"] is True and res["inside_limits_why_not"] == []


def test_every_limit_is_read_again_by_stream_and_on_the_anchor_holdout():
    teacher, student = fixed_pair()
    batch = with_void(eval_batch())
    # windows 0-5 the tilted stream, 6 the other stream, 7-8 the anchor stream, 8 its hold-out
    batch["stream"] = torch.tensor([0] * 6 + [1, 2, 2])
    batch["anchor_holdout"] = torch.tensor([False] * 8 + [True])
    batch["fold_dev"] = batch["fold_dev"] & ~batch["anchor_holdout"]  # the hold-out is read beside the fold
    res = evaluate(teacher, student, [batch], "cpu", precision="fp32", served=SERVED)
    assert res["windows"] == 8
    bs = res["by_stream"]
    assert [bs[g]["windows"] for g in ("tilt", "other", "anchor", "anchor_holdout")] == [5, 1, 2, 1]
    assert bs["tilt"]["tilted_windows"] == 4 and bs["other"]["tilted_windows"] == 0
    # window 6 (other) moved pass +25 points, window 7 (anchor) -25: each stream reads its own
    assert bs["other"]["pass_anchored"]["toward_pass"]["mean"] == pytest.approx(25.0)
    assert bs["anchor"]["pass_anchored"]["away_from_pass"]["mean"] == pytest.approx(25.0)
    kl = 0.5 * math.log(0.5 / 0.75) + 0.5 * math.log(0.5 / 0.25)
    assert bs["other"]["factors"]["choose"]["kl"] == pytest.approx(kl) and bs["other"]["factors"]["choose"]["n"] == 1
    # the mulligan keep is the hold-out's one window: it is read there and in the anchor stream
    assert bs["anchor_holdout"]["factors"]["mull_keep"]["n"] == 1 and "choose" not in bs["anchor_holdout"]["factors"]
    assert bs["anchor"]["factors"]["mull_keep"]["n"] == 1
    assert bs["anchor_holdout"]["unexercised"] == ["choose"]
    # the void limit reads the tilted windows, which are in the tilted stream alone
    assert bs["tilt"]["void"]["rise"]["n"] == 4 and bs["other"]["limits_unavailable"][0] == "void_mass_rise"
    # the priority and pass rows of the other and anchor streams are checked there; every other stream row is
    # read and not checked, and the pooled priority and pass rows are reported
    rows = [r for g in ("tilt", "other", "anchor", "anchor_holdout") for r in bs[g]["limits"]]
    checked = {(r["population"], r["name"]) for r in rows if r["checked"]}
    assert checked == {(p, n) for p in ("other", "anchor") for n in ("divergence:choose", "pass_toward", "pass_away")}
    names = {r["name"] for r in bs["other"]["limits"]}
    assert {"divergence:choose", "pass_toward", "pass_away", "pass_mean_shift"} <= names
    pooled = {r["name"]: r for r in res["limits"]}
    assert not pooled["divergence:choose"]["checked"] and pooled["divergence:mull_keep"]["checked"]
    assert pooled["void_mass_rise"]["checked"] and not pooled["pass_toward"]["checked"]
    # the other stream's choose (+0.1438) and its pass (+25 points) break their limits there; the anchor
    # stream's the same; the pooled figures do not enter the verdict
    why = res["inside_limits_why_not"]
    assert "divergence:choose on other 0.14384 over 0.01" in why and "pass_away on anchor 25 over 1.0" in why
    assert not any(w.split()[0] in ("divergence:choose", "pass_toward", "pass_away") and w.split()[1] != "on"
                   for w in why)
    # the checked stream rows carry their per-matchup sums, for compare
    assert all("by_matchup" in r for r in rows if r["checked"])
    # choose_act and the agreement of the anchored choice, by stream, in the diagnostics
    assert res["diagnostics"]["choose_agree"]["other"] == {"agree": 1.0, "n": 1}
    assert res["diagnostics"]["choose_agree"]["anchor"] == {"agree": 0.0, "n": 1}
    # without the keys each stream says it is unavailable
    res = evaluate(teacher, student, [with_void(eval_batch())], "cpu", precision="fp32", served=SERVED)
    assert res["by_stream"]["tilt"]["basis"].startswith("unavailable") and res["by_stream"]["tilt"]["windows"] == 0
    assert res["by_stream"]["anchor_holdout"]["basis"] == "unavailable: the batches carry no anchor_holdout"


def test_tilted_task_is_priority():
    assert bool((eval_batch()["task"][:8] == TASKS["priority"]).all())


def test_evaluator_leaves_choice_off_windows_out_of_the_choice_and_pass_figures():
    teacher, student = fixed_pair()
    batch = eval_batch()
    batch["choice_on"] = torch.tensor([True] * 6 + [False, True, True])  # window 6: a forced ask
    res = evaluate(teacher, student, [batch], "cpu", precision="fp32")
    assert res["priority_choice_off"] == 1
    assert res["factors"]["choose"]["n"] == 1 and res["pass_anchored"]["mean"]["n"] == 1
    assert res["pass_anchored"]["away_from_pass"]["mean"] == pytest.approx(25.0)
    assert res["pass_anchored"]["toward_pass"]["mean"] == pytest.approx(0.0)
    # the tilted windows are as before
    assert res["tilted_windows"] == 4 and res["tilted"]["G"]["mean"] == pytest.approx(0.025)


def test_an_empty_fold_or_no_tilted_window_is_not_inside_the_limits():
    teacher, same = fixed_pair()[0], fixed_pair()[0]
    batch = eval_batch()
    res = evaluate(teacher, same, [{**batch, "fold_dev": torch.zeros(9, dtype=torch.bool)}], "cpu", precision="fp32")
    assert res["windows"] == 0 and res["inside_limits"] is False
    assert "no development windows" in res["inside_limits_why_not"]
    untilted = {**batch, "tilt_on": torch.zeros(9, dtype=torch.bool), "tilt_s": torch.zeros(9, 4, dtype=torch.bool)}
    res = evaluate(teacher, same, [untilted], "cpu", precision="fp32")
    assert res["windows"] == 8 and res["inside_limits"] is False
    assert res["inside_limits_why_not"][:2] == ["no tilted windows",
                                                "void_mass_rise unavailable: no tilted window to read it on"]


def test_clustered_ratio_weights_clusters_by_their_choices():
    # two clusters: 3 nats over 2 choices and 1 nat over 2 choices
    got = clustered_ratio([1.0, 2.0, 1.0], [1, 1, 2], [0, 0, 1])
    assert got["mean"] == pytest.approx(1.0) and got["n"] == 4 and got["units"] == 3 and got["clusters"] == 2
    assert got["se"] == pytest.approx(math.sqrt(2 * (1.0 ** 2 + 1.0 ** 2)) / 4)
    assert clustered_ratio([], [], [])["mean"] is None


# ---------------------------------------------------------------- the guards


def test_the_first_batch_guard_refuses_a_student_that_is_not_the_teacher(tmp_path):
    teacher, student = copies()
    with torch.no_grad():
        student.trunk.layers[0].linear1.weight.add_(1e-3)
    with pytest.raises(RuntimeError, match="identity"):
        fit(teacher, student, cycle([every_factor_batch()]), tmp_path, TCFG, ABILITIES, steps=2, lr=1e-5,
            device="cpu", precision="fp32")
    # a perturbed student fits when the guard is off
    res = fit(teacher, student, cycle([every_factor_batch()]), tmp_path, TCFG, ABILITIES, steps=2, lr=1e-5,
              device="cpu", precision="fp32", check_identity=False)
    assert res["step"] == 2 and res["identity"] is None


def test_the_guard_reads_the_tilt_at_step_zero_only_where_it_asks():
    teacher, student = copies()
    freeze(student)
    same_path(teacher, student)
    batch = next(synthetic_tilt([priority_batch()], 1.0, seed=3))
    t_out, s_out = teacher(dict(batch)), student(dict(batch))
    t_out = {k: v.detach() if isinstance(v, torch.Tensor) else v for k, v in t_out.items()}
    batch = synthetic_attach_tilt(batch, teacher_logprobs(t_out), 0.05)
    got = identity_guard(t_out, s_out, batch, attached=True)
    assert got["outputs_equal"] and got["gnorm_anchor_tilt_on"] == 0.0 and got["gnorm_tilt"] > 0
    assert got["tilt_grad_max_in_s"] > 0 and got["outside_s_checked"]


def test_a_non_finite_gradient_skips_the_step(tmp_path):
    teacher, student = copies()
    ref = {n: p.detach().clone() for n, p in student.named_parameters()}
    batches = synthetic_tilt(cycle([priority_batch()]), 1.0, seed=0)
    calls = {"n": 0}

    def poison(g):
        calls["n"] += 1
        return g * math.nan if calls["n"] == 1 else g

    student.ptr_query.weight.register_hook(poison)
    res = fit(teacher, student, batches, tmp_path, TCFG, ABILITIES, steps=1, lr=1e-3, warmup=1, device="cpu",
              temperature=0.05, attach=synthetic_attach_tilt, precision="fp32", log_every=1)
    # the first step's gradient was not finite and was skipped; the second batch made the one step
    assert res["nonfinite"] == 1 and res["step"] == 1 and calls["n"] == 2
    assert all(torch.isfinite(p).all() for p in student.parameters())
    assert bits_changed(student, ref)


def test_metrics_are_written_fresh_by_each_fit(tmp_path):
    for steps in (4, 2):
        teacher, student = copies()
        fit(teacher, student, cycle([every_factor_batch()]), tmp_path, TCFG, ABILITIES, steps=steps, lr=1e-5,
            device="cpu", precision="fp32", log_every=1)
    rows = [json.loads(line) for line in (tmp_path / "metrics.jsonl").read_text().splitlines()]
    assert [r["step"] for r in rows] == [1, 2]


# ---------------------------------------------------------------- the placebo fit


def test_a_placebo_fit_trains_on_permuted_values_and_is_otherwise_a_dose(tmp_path):
    out = {}
    for name, seed in (("dose", None), ("placebo", 5), ("placebo-again", 5)):
        teacher, student = copies()
        batches = synthetic_tilt(cycle([priority_batch()]), 1.0, seed=0)
        res = fit(teacher, student, batches, tmp_path / name, TCFG, ABILITIES, steps=20, lr=1e-3, warmup=2,
                  device="cpu", temperature=0.05, attach=synthetic_attach_tilt, precision="fp32", log_every=10,
                  placebo_seed=seed)
        assert res["step"] == 20
        out[name] = {n: p.detach().clone() for n, p in student.named_parameters()}
        ck = torch.load(tmp_path / name / "step-20.pt", map_location="cpu", weights_only=False)
        assert ck["config"]["lookahead_distill"]["placebo_seed"] == seed
    differ = [n for n in out["dose"] if not torch.equal(out["dose"][n], out["placebo"][n])]
    assert differ  # the permuted values gave another target
    assert all(torch.equal(out["placebo"][n], out["placebo-again"][n]) for n in out["placebo"])
    # the placebo's checkpoint is scored on the true values, as any checkpoint is
    teacher, student = copies()
    student.load_state_dict({**student.state_dict(), **out["placebo"]})
    batch = next(synthetic_tilt([priority_batch()], 1.0, seed=9))
    res = evaluate(teacher, student, [batch], "cpu", precision="fp32")
    assert res["tilted_windows"] > 0 and res["tilted"]["G"]["n"] == res["tilted_windows"]


# ---------------------------------------------------------------- the seam with lookahead_data


def test_from_data_checks_the_keys_and_refuses_a_target_before_attach_tilt():
    batch = {k: torch.zeros(2) for k in DATA_KEYS}
    assert set(from_data(batch)) == set(DATA_KEYS)
    with pytest.raises(ValueError, match="choice_on"):
        from_data({k: v for k, v in batch.items() if k != "choice_on"})
    with pytest.raises(ValueError, match="tilt_y"):
        from_data({**batch, "tilt_y": torch.zeros(2, 3)})


def test_a_direct_caller_needs_no_temperature_to_evaluate_and_a_clear_error_to_fit(tmp_path):
    # collated batches as the loader gives them, with no tilt_y: an evaluation reads G and the limits
    teacher, student = fixed_pair()
    res = evaluate(teacher, student, [with_void(eval_batch())], "cpu", precision="fp32", served=SERVED)
    assert res["tilted"]["G"]["mean"] == pytest.approx(0.025) and "tilt" not in res["factors"]
    # a fit without a temperature has no target for the tilted windows and says so
    teacher, student = copies()
    batches = synthetic_tilt(cycle([priority_batch()]), 1.0, seed=0)
    with pytest.raises(ValueError, match="needs a target"):
        fit(teacher, student, batches, tmp_path, TCFG, ABILITIES, steps=1, lr=1e-5, device="cpu",
            attach=synthetic_attach_tilt, precision="fp32")


def test_the_placebo_permutation_runs_on_the_batchs_device():
    batch = next(synthetic_tilt([priority_batch()], 1.0, seed=3))
    batch["tilt_v"] = torch.stack([batch["tilt_q"].double()] * 2, -1)
    got = permute_in_s(batch, 1)
    assert got["tilt_q"].device == batch["tilt_q"].device
    if torch.cuda.is_available():
        on_gpu = {k: v.cuda() if isinstance(v, torch.Tensor) else v for k, v in batch.items()}
        moved = permute_in_s(on_gpu, 1)
        assert torch.equal(moved["tilt_q"].cpu().nan_to_num(), got["tilt_q"].nan_to_num())


def test_the_seam_fits_the_data_modules_signatures():
    ld = pytest.importorskip("anvil.training.lookahead_data")
    cfg = {"embed": "e", "surface_tasks": "surf_one"}
    # the factory, as data_batches calls it for each split
    for split in ("train", "dev"):
        inspect.signature(ld.batches).bind(split, cfg, "abil", 256, 0, runs=["run"], stores="s:0", anchor_root=None)
    inspect.signature(ld.batches).bind("train", cfg, "abil", 256, 0, runs=["run"], stores=None, anchor_root="root",
                                       counts=[64, 64, 128], workers=[4, 4, 8], rule="cross", join="alloc")
    inspect.signature(ld.attach_tilt).bind({}, torch.zeros(1, 1), 0.05)
    # every key the trainer reads is in the module's documented batch
    doc = ld.__doc__ or ""
    assert all(k in doc for k in DATA_KEYS), [k for k in DATA_KEYS if k not in doc]
    # the loader arguments the trainer accepts are the factory's own and, for training, its loader's
    assert {"counts", "workers", "rule", "join", "other_keep"} <= data_keywords("train")
    assert "counts" in data_keywords("dev") and "buffer" in data_keywords("train") - data_keywords("dev")
    with pytest.raises(ValueError, match="no loader argument"):
        data_batches("dev", cfg, None, 8, 0, runs=["run"], stores="s:0", workerz=(0, 0, 0))


try:  # the data module's fixture: two games of the 12-05 read, as a run and as a store
    import tests.test_lookahead_data as _data  # pyright: ignore[reportMissingImports]

    DATA_FIXTURE, embed, store = _data.FIXTURE, _data.embed, _data.store
except ImportError:
    DATA_FIXTURE = None

    @pytest.fixture
    def embed():
        pytest.skip("anvil.training.lookahead_data and its fixture are not here")

    @pytest.fixture
    def store():
        pytest.skip("anvil.training.lookahead_data and its fixture are not here")


def test_the_development_pass_is_finite_and_reads_each_window_once(embed, store):
    cfg = {"embed": embed, "surface_tasks": ""}
    dev = data_batches("dev", cfg, None, 7, 0, runs=[str(DATA_FIXTURE)], stores=f"{store}:0", workers=(0, 0, 0))
    assert isinstance(dev, FromData)

    def keys(batches) -> list:
        out = []
        for b in batches:
            assert "tilt_y" not in b and bool(b["fold_dev"].all()) and all(k in b for k in DATA_KEYS)
            out += list(zip(b["stream"].tolist(), b["game"].tolist(), b["dec_seq"].tolist(), b["seat"].tolist()))
        return out

    first = keys(dev)  # it ends by itself
    assert first and len(first) == len(set(first))
    assert keys(dev) == first  # a second pass is the same windows in the same order
    assert dev.report()["windows"] and sum(dev.report()["windows"]) == len(first)
    # the training stream through the same seam carries no tilt_y either
    train = data_batches("train", cfg, None, 16, 0, runs=[str(DATA_FIXTURE)], stores=f"{store}:0",
                         counts=(4, 4, 8), workers=(0, 0, 0))
    b = next(iter(train))
    assert "tilt_y" not in b and b["task"].shape[0] == 16


# ---------------------------------------------------------------- the comparison and the checkpoint rule


def test_paired_difference_is_the_clustered_ratio_of_the_differences():
    a, b = [[0, 0.3, 2], [1, 0.1, 2], [2, -0.2, 1]], [[0, 0.1, 2], [1, 0.1, 2], [2, 0.0, 1]]
    got = paired_difference(a, b)
    ref = clustered_ratio([0.2, 0.0, -0.2], [2, 2, 1], [0, 1, 2])
    assert got["diff"] == pytest.approx(ref["mean"]) and got["se"] == pytest.approx(ref["se"])
    assert got["same_choices"] and got["clusters"] == 3
    # a matchup one side lacks counts as zero there, and the two no longer read the same choices
    assert paired_difference(a, b[:2])["same_choices"] is False
    assert paired_difference([], b)["diff"] is None


CONTRACT = {"teacher_sha256": "t" * 64, "abilities_sha256": {".json": "j" * 64, ".safetensors": "a" * 64},
            "fold": {"sha256": "f" * 64, "anchor_holdout": {"sha256": "h" * 64}}, "inputs_sha256": "i" * 64}


def contract(ev: dict, **over) -> dict:
    """An evaluation with what eval_record adds for pairing: the teacher's and the table's hashes, the
    fold and the input manifest's digest (the precision is evaluate's own)."""
    return {**ev, **CONTRACT, **over}


def test_compare_pairs_two_eval_files_by_matchup():
    teacher, student = fixed_pair()
    same = fixed_pair()[0]
    a = contract(evaluate(teacher, student, [streamed(with_void(eval_batch()))], "cpu", precision="fp32",
                          served=SERVED))
    b = contract(evaluate(teacher, same, [streamed(with_void(eval_batch()))], "cpu", precision="fp32", served=SERVED))
    c = compare_evals(a, b)
    assert c["same_population"] and c["pairing"]["population"] == a["population"]["sha256"]
    g = c["figures"]["G"]
    # A's G is +0.025 +/- 0.025 on two matchups, B's zero: the difference is A's own figure
    assert g["a"] == pytest.approx(0.025) and g["b"] == 0.0 and g["diff"] == pytest.approx(0.025)
    assert g["se"] == pytest.approx(0.025) and g["clusters"] == 2 and not g["checked"]
    # the pooled choose is reported; the checked one is the other stream's, which pairs too
    ch = c["figures"]["divergence:choose"]
    kl = 0.5 * math.log(0.5 / 0.75) + 0.5 * math.log(0.5 / 0.25)
    assert ch["a"] == pytest.approx(kl) and ch["b"] == 0.0 and ch["diff"] == pytest.approx(kl) and not ch["checked"]
    oc = c["figures"]["other:divergence:choose"]
    assert oc["checked"] and oc["ok_a"] is False and oc["ok_b"] is True and oc["diff"] == pytest.approx(kl)
    assert oc["same_choices"]
    assert c["figures"]["pass_toward"]["diff"] == pytest.approx(12.5)
    assert c["figures"]["anchor:pass_away"]["diff"] == pytest.approx(25.0)
    assert {"void_mass_rise", "pass_away", "pass_mean_shift", "divergence:mull_keep"} <= set(c["figures"])


def test_compare_refuses_files_that_are_not_reads_of_one_population():
    teacher, student = fixed_pair()
    batch = streamed(with_void(eval_batch()))
    a = contract(evaluate(teacher, student, [batch], "cpu", precision="fp32", served=SERVED))
    # the same counts of windows, tilted windows and matchups, other windows: decisions renumbered
    other = {**batch, "dec_seq": batch["dec_seq"] + 100}
    b = contract(evaluate(teacher, student, [other], "cpu", precision="fp32", served=SERVED))
    assert (a["windows"], a["tilted_windows"]) == (b["windows"], b["tilted_windows"])
    assert a["tilted"]["G_by_matchup"] == b["tilted"]["G_by_matchup"]
    with pytest.raises(NotPairable, match="population"):
        compare_evals(a, b)
    # the same windows with other values in S
    q = batch["tilt_q"].clone()
    q[0, 0] = 0.25
    c = contract(evaluate(teacher, student, [{**batch, "tilt_q": q}], "cpu", precision="fp32", served=SERVED))
    with pytest.raises(NotPairable, match="population"):
        compare_evals(a, c)
    # the same windows and S with another tilt_v: the Q the target is built from is scored too
    q2 = batch["tilt_q"].unsqueeze(-1).repeat(1, 1, 2)  # the two rolls, NaN outside S as the loader gives them
    with_v = contract(evaluate(teacher, student, [{**batch, "tilt_v": q2}], "cpu", precision="fp32", served=SERVED))
    v = q2.clone()
    v[0, 0, 1] = 0.9
    d = contract(evaluate(teacher, student, [{**batch, "tilt_v": v}], "cpu", precision="fp32", served=SERVED))
    assert d["population"]["windows_sha256"] == with_v["population"]["windows_sha256"]
    assert d["population"]["tilt_sha256"] != with_v["population"]["tilt_sha256"]
    with pytest.raises(NotPairable, match="population"):
        compare_evals(with_v, d)
    # a window's real choices moved: the effective mask of a checked factor is part of what was scored
    on = torch.tensor([True] * 6 + [False, True, True])  # window 6 a forced ask
    e = contract(evaluate(teacher, student, [{**batch, "choice_on": on}], "cpu", precision="fp32", served=SERVED))
    assert e["population"]["masks_sha256"] != a["population"]["masks_sha256"]
    with pytest.raises(NotPairable, match="population"):
        compare_evals(a, e)
    # another teacher, fold, hold-out, limit configuration, precision, either file of the ability table, or inputs
    for over in ({"teacher_sha256": "u" * 64}, {"fold": {"sha256": "g" * 64, "anchor_holdout": {"sha256": "h" * 64}}},
                 {"fold": {"sha256": "f" * 64, "anchor_holdout": {"sha256": "i" * 64}}},
                 {"limit_config": {**a["limit_config"], "version": "another"}}, {"precision": "bf16"},
                 {"abilities_sha256": {".json": "k" * 64, ".safetensors": "a" * 64}},
                 {"abilities_sha256": {".json": "j" * 64, ".safetensors": "b" * 64}}, {"inputs_sha256": "x" * 64}):
        with pytest.raises(NotPairable, match="differ in"):
            compare_evals(a, {**a, **over})
    # a table recorded by one file alone, or no precision, cannot be paired
    for over in ({"abilities_sha256": {".safetensors": "a" * 64}}, {"precision": None}, {"inputs_sha256": None}):
        with pytest.raises(NotPairable, match="carries no"):
            compare_evals(a, {**a, **over})
    # the checked rows read on other choices by matchup
    rows = [dict(r) for r in a["limits"]]
    r0 = next(r for r in rows if r["checked"] and r.get("by_matchup"))
    r0["by_matchup"] = [[m, x, n + 1] for m, x, n in r0["by_matchup"]]
    with pytest.raises(NotPairable, match="other choices"):
        compare_evals(a, {**a, "limits": rows})
    # a file without the contract (Phase 0's, before the fingerprint) cannot be paired at all
    with pytest.raises(NotPairable, match="carries no"):
        compare_evals(a, {k: v for k, v in a.items() if k != "population"})
    assert compare_evals(a, dict(a))["figures"]["G"]["diff"] == 0.0


def test_the_population_fingerprint_is_the_windows_in_order_whatever_the_batching():
    batch = streamed(with_void(eval_batch()))
    whole = Population()
    whole.add(batch)
    halves = Population()
    halves.add({k: v[:4] if isinstance(v, torch.Tensor) and v.shape[:1] == (9,) else v for k, v in batch.items()})
    halves.add({k: v[4:] if isinstance(v, torch.Tensor) and v.shape[:1] == (9,) else v for k, v in batch.items()})
    assert whole.fingerprint() == halves.fingerprint() and whole.fingerprint()["tilt_on_windows"] == 6
    # padding the candidate axis does not change it; a window's void mask does
    wide = {**batch, **{k: torch.cat([batch[k], torch.zeros(9, 2, dtype=batch[k].dtype)], 1)
                        for k in ("cand_mask", "tilt_s", "tilt_void")},
            "tilt_q": torch.cat([batch["tilt_q"], torch.full((9, 2), NAN)], 1)}
    padded = Population()
    padded.add(wide)
    assert padded.fingerprint() == whole.fingerprint()
    void = batch["tilt_void"].clone()
    void[1, 3] = True
    moved = Population()
    moved.add({**batch, "tilt_void": void})
    assert moved.fingerprint()["tilt_sha256"] != whole.fingerprint()["tilt_sha256"]
    assert moved.fingerprint()["windows_sha256"] == whole.fingerprint()["windows_sha256"]
    # the order of the windows is part of it
    rev = Population()
    rev.add({k: v.flip(0) if isinstance(v, torch.Tensor) and v.shape[:1] == (9,) else v for k, v in batch.items()})
    assert rev.fingerprint()["sha256"] != whole.fingerprint()["sha256"]


def _ev(step: int, lr: "float | None", g: float, se: "float | None", inside: bool = True, **over) -> dict:
    return {"step": step, "fit": {"lr": lr}, "inside_limits": inside, "windows": 10, "tilted_windows": 4,
            "tilted": {"G": {"mean": g, "se": se}, "G_by_matchup": [[0, g * 2, 2], [1, g * 2, 2]],
                       "top_in_s": {"G": {"mean": g, "se": se}, "G_by_matchup": []}},
            "limits": [], "inside_limits_why_not": [] if inside else ["divergence:x 0.03 over 0.025"],
            "population": {"sha256": "p" * 64}, "limit_config": {"version": LIMIT_CONFIG_VERSION}, "precision": "bf16",
            **CONTRACT, **over}


def test_the_checkpoint_rule_is_the_plans():
    evals = [_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.010, 0.002), _ev(1000, 1e-5, 0.013, 0.002),
             _ev(500, 3e-6, 0.012, 0.002), _ev(1500, 1e-5, 0.020, 0.003, inside=False), _ev(1500, 3e-5, 0.014, 0.003)]
    # the best inside the limits is 0.014 +/- 0.003 (the 0.020 is outside); the earliest within one
    # error of it is step 500, and at step 500 the lower rate first
    sel = select_checkpoint(evals, "plan")
    assert sel["best"] is evals[5] and sel["band"] == pytest.approx(0.011) and sel["candidates"] == 5
    assert sel["chosen"] is evals[3] and not sel["dropped"]
    # every candidate is in the table, in the rule's order, with the reason it was passed over
    table = {(r["step"], r["lr"]): r["verdict"] for r in sel["table"]}
    assert [(r["step"], r["lr"]) for r in sel["table"]] == [(0, None), (500, 3e-6), (500, 1e-5), (1000, 1e-5),
                                                            (1500, 1e-5), (1500, 3e-5)]
    assert table[(500, 3e-6)] == "chosen"
    assert table[(0, None)].startswith("passed over: G +0.000000 is under the band +0.011000")
    assert table[(500, 1e-5)].startswith("passed over: G +0.010000 is under the band")
    assert table[(1000, 1e-5)].startswith("passed over: within the band, after the chosen checkpoint (step 500")
    assert table[(1500, 1e-5)] == "passed over: outside the limits (divergence:x 0.03 over 0.025)"
    assert table[(1500, 3e-5)].startswith("passed over: within the band")
    # the highest G inside the limits, ties to the earlier step
    assert select_checkpoint(evals, "highest")["chosen"] is evals[5]
    tie = [_ev(0, None, 0.0, 0.0), _ev(1000, 1e-5, 0.01, 0.001), _ev(500, 1e-5, 0.01, 0.001)]
    assert select_checkpoint(tie, "highest")["chosen"] is tie[2]
    # ties in G between rates at one step: the best is the lower rate, and so is the chosen
    tie2 = [_ev(0, None, 0.0, 0.0), _ev(500, 3e-5, 0.01, 0.001), _ev(500, 1e-5, 0.01, 0.001)]
    sel = select_checkpoint(tie2)
    assert sel["best"] is tie2[2] and sel["chosen"] is tie2[2]
    # a checkpoint exactly at the band is admitted
    edge = [_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.008, 0.001), _ev(1000, 1e-5, 0.010, 0.002)]
    assert select_checkpoint(edge)["chosen"] is edge[1]
    with pytest.raises(ValueError, match="rule"):
        select_checkpoint(evals, "best")


def test_the_checkpoint_rule_drops_a_dose_that_serves_the_teacher():
    # a best that is not one error above zero serves step zero: the dose is dropped, and says why
    flat = [_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.001, 0.002), _ev(500, 3e-6, 0.0005, 0.001)]
    sel = select_checkpoint(flat, "plan")
    assert sel["chosen"] is flat[0] and sel["dropped"]
    assert "within one error" in sel["dropped_why"] and "the dose is dropped" in sel["dropped_why"]
    # no checkpoint but step zero inside the limits
    only = [_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, 0.001, inside=False), _ev(1000, 3e-5, 0.02, 0.001, inside=False)]
    sel = select_checkpoint(only)
    assert sel["chosen"] is only[0] and sel["dropped"]
    assert sel["dropped_why"] == "no checkpoint but step zero is inside the limits: the dose is dropped"
    # nothing inside the limits, step zero included
    none = select_checkpoint([_ev(0, None, 0.0, 0.0, inside=False), _ev(500, 1e-5, 0.01, 0.001, inside=False)])
    assert none["chosen"] is None and none["why"] == "no checkpoint is inside the limits" and none["dropped"]
    # a negative best: step zero is the best and is served
    neg = [_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, -0.002, 0.001)]
    sel = select_checkpoint(neg)
    assert sel["best"] is neg[0] and sel["chosen"] is neg[0] and sel["dropped"]
    # a served checkpoint is not dropped
    assert not select_checkpoint([_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, 0.001)])["dropped"]


def test_the_checkpoint_rule_refuses_what_it_cannot_apply():
    # the best checkpoint's error unavailable
    with pytest.raises(ValueError, match="no error"):
        select_checkpoint([_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, None)])
    # the highest rule needs none
    assert select_checkpoint([_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, None)], "highest")["chosen"]["step"] == 500
    # no step zero, two files of one checkpoint, files of two populations
    with pytest.raises(ValueError, match="step zero"):
        select_checkpoint([_ev(500, 1e-5, 0.01, 0.001)])
    assert select_checkpoint([_ev(500, 1e-5, 0.01, 0.001)], require_step_zero=False)["chosen"]["step"] == 500
    with pytest.raises(ValueError, match="two eval files"):
        select_checkpoint([_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, 0.001), _ev(500, 1e-5, 0.02, 0.001)])
    with pytest.raises(NotPairable, match="population"):
        select_checkpoint([_ev(0, None, 0.0, 0.0), _ev(500, 1e-5, 0.01, 0.001, population={"sha256": "q" * 64})])
    with pytest.raises(ValueError, match="no eval files"):
        select_checkpoint([])


def _grid(steps=(0, 500, 1000), lrs=(3e-6, 1e-5), T=0.05, g=lambda st, lr: st * lr, **over) -> list[dict]:
    """A dose's eval files as a grid writes them: the teacher's own read, then every (step, rate)."""
    digest_ = "c" * 64
    frozen = limit_config(Limits(), ())
    out = [_ev(0, None, 0.0, 0.0, ckpt_sha256="t" * 64, served=[], limit_config=frozen, contract_digest=digest_,
               grid_position=grid_position(None, None, None, 0))]
    for st in steps:
        if st:
            for lr in lrs:
                e = _ev(st, lr, g(st, lr), 0.001, served=[], limit_config=frozen, contract_digest=digest_,
                        grid_position=grid_position(T, None, lr, st), ckpt_sha256=f"{st}{lr}")
                e["fit"] = {"lr": lr, "temperature": T, "placebo_seed": None}
                out.append(e)
    for e in out:
        e.update(over)
    return out


GRID = {"temperature": 0.05, "fit_type": "dose", "lrs": [3e-6, 1e-5], "steps": [0, 500, 1000],
        "contract_digest": "c" * 64}


def test_the_grid_selection_takes_its_schedule_and_refuses_anything_else():
    evals = _grid()
    sel = select_checkpoint(evals, expect=GRID)
    assert sel["mode"].startswith("grid") and sel["chosen"]["step"] == 1000 and sel["chosen"]["fit"]["lr"] == 1e-5
    assert select_checkpoint(evals)["mode"].startswith("exploratory")
    refused = {
        "a missing candidate": evals[:-1],
        "a placebo among the dose's files": evals[:-1] + [{**evals[-1], "fit": {**evals[-1]["fit"], "placebo_seed": 3}}],
        "another dose": evals[:-1] + [{**evals[-1], "fit": {**evals[-1]["fit"], "temperature": 0.025}}],
        "an unexpected rate": evals + [{**evals[-1], "fit": {**evals[-1]["fit"], "lr": 3e-5}}],
        "a step zero that is not the teacher's file": [{**evals[0], "ckpt_sha256": "s" * 64}] + evals[1:],
        "a step zero with a rate": [{**evals[0], "fit": {"lr": 1e-5}}] + evals[1:],
        "a step zero with a G": [{**evals[0], "tilted": {**evals[0]["tilted"], "G": {"mean": 0.001, "se": 0.0}}}]
                                + evals[1:],
        "a step zero outside the limits": [{**evals[0], "inside_limits": False, "inside_limits_why_not": ["x"]}]
                                          + evals[1:],
        "no step zero": evals[1:],
        "a non-finite G": evals[:-1] + [{**evals[-1], "tilted": {**evals[-1]["tilted"],
                                                                "G": {"mean": float("nan"), "se": 0.001}}}],
        "a non-finite error": evals[:-1] + [{**evals[-1], "tilted": {**evals[-1]["tilted"],
                                                                    "G": {"mean": 0.1, "se": float("inf")}}}],
        "a verdict its reasons do not support": evals[:-1] + [{**evals[-1], "inside_limits_why_not": ["x"]}],
        "another contract": evals[:-1] + [{**evals[-1], "contract_digest": "d" * 64}],
        "another position": evals[:-1] + [{**evals[-1], "grid_position": grid_position(0.05, None, 1e-5, 500)}],
        "the limits not frozen": [{**e, "limit_config": {"version": LIMIT_CONFIG_VERSION}} for e in evals],
    }
    for what, files in refused.items():
        with pytest.raises(ValueError):
            select_checkpoint(files, expect=GRID)
        assert what  # each case is named for the reader of a failure
    # a checked row whose value does not support its recorded ok is refused in either mode
    row = {"name": "divergence:x", "population": "pooled", "checked": True, "value": 0.03, "limit": 0.025, "ok": True}
    with pytest.raises(ValueError, match="records ok"):
        select_checkpoint([{**e, "limits": [row]} for e in evals])
    # in the grid's mode a checked row's limit must be the frozen one, whatever its ok says
    lax = {"name": "void_mass_rise", "population": "pooled", "checked": True, "value": 0.5, "limit": 999.0, "ok": True}
    with pytest.raises(ValueError, match="not the frozen"):
        select_checkpoint([{**e, "limits": [lax]} for e in evals], expect=GRID)
    # mixed doses are refused without an expectation too
    with pytest.raises(ValueError, match="mix"):
        select_checkpoint(evals[:-1] + [{**evals[-1], "fit": {**evals[-1]["fit"], "temperature": 0.025}}])


def test_select_writes_every_candidate_and_the_dose_dropped(tmp_path, capsys):
    for i, (step, lr, g) in enumerate(((0, None, 0.0), (500, 3e-6, 0.001), (500, 1e-5, 0.002))):
        (tmp_path / f"eval-{i}.json").write_text(json.dumps(_ev(step, lr, g, 0.003)))
    out = tmp_path / "sel.json"
    with pytest.raises(SystemExit):  # the grid's schedule or --exploratory
        select_main([str(tmp_path), "--label", "T0.05", "--json", str(out)])
    select_main([str(tmp_path), "--exploratory", "--label", "T0.05", "--json", str(out)])
    rep = json.loads(out.read_text())
    assert rep["label"] == "T0.05" and rep["dropped"] and rep["chosen"]["step"] == 0
    assert len(rep["table"]) == 3 and rep["rule_text"].startswith("among the checkpoints inside the limits")
    assert rep["mode"].startswith("exploratory")
    assert "DROPPED" in capsys.readouterr().out
    grid = tmp_path / "grid"
    grid.mkdir()
    for i, e in enumerate(_grid()):
        (grid / f"eval-{i}.json").write_text(json.dumps(e))
    select_main([str(grid), "--temperature", "0.05", "--lrs", "3e-6,1e-5", "--steps", "0,500,1000",
                 "--contract-digest", "c" * 64, "--json", str(out)])
    rep = json.loads(out.read_text())
    assert rep["mode"].startswith("grid") and rep["chosen"]["step"] == 1000
    with pytest.raises(SystemExit, match="refused"):
        select_main([str(grid), "--temperature", "0.05", "--lrs", "3e-6,1e-5,3e-5", "--steps", "0,500,1000"])
    # an empty schedule is not a grid's
    with pytest.raises(SystemExit):
        select_main([str(grid), "--temperature", "0.05", "--lrs", "", "--steps", ""])


def test_compare_selects_on_each_side_and_reads_each_shared_step(tmp_path, capsys):
    for name, gs in (("dose", (0.0, 0.010, 0.012)), ("placebo", (0.0, 0.004, 0.001))):
        (tmp_path / name).mkdir()
        for step, g in zip((0, 500, 1000), gs):
            (tmp_path / name / f"eval-{step}.json").write_text(json.dumps(_ev(step, 1e-5, g, 0.001)))
    out = tmp_path / "cmp.json"
    compare_main([str(tmp_path / "dose"), str(tmp_path / "placebo" / "eval-*.json"), "--json", str(out)])
    rep = json.loads(out.read_text())
    assert rep["rule"] == "plan"
    assert rep["selected"]["A"]["chosen"]["step"] == 1000 and rep["selected"]["B"]["chosen"]["step"] == 500
    assert rep["selected"]["comparison"]["figures"]["G"]["diff"] == pytest.approx(0.008)
    # every shared step but zero, at the fixed step
    assert [c["a"]["step"] for c in rep["fixed_step"]] == [500, 1000]
    assert rep["fixed_step"][1]["figures"]["G"]["diff"] == pytest.approx(0.011)
    assert "selects" in capsys.readouterr().out
    compare_main([str(tmp_path / "dose"), str(tmp_path / "placebo"), "--step", "500", "--json", str(out)])
    assert [c["a"]["step"] for c in json.loads(out.read_text())["fixed_step"]] == [500]
    # a side read on another population is refused, not warned about
    (tmp_path / "placebo" / "eval-500.json").write_text(json.dumps(_ev(500, 1e-5, 0.004, 0.001,
                                                                        population={"sha256": "q" * 64})))
    with pytest.raises(SystemExit, match="refused"):
        compare_main([str(tmp_path / "dose"), str(tmp_path / "placebo")])
    # one rate on each side, different rates: the fixed step pairs by step alone, the shared step zero aside
    for name, lr in (("a", 1e-5), ("b", 3e-6)):
        (tmp_path / name).mkdir()
        for step, g in zip((0, 500, 1000), (0.0, 0.002, 0.003)):
            ev = _ev(step, None if step == 0 else lr, g, 0.001)
            (tmp_path / name / f"eval-{step}.json").write_text(json.dumps(ev))
    compare_main([str(tmp_path / "a"), str(tmp_path / "b"), "--json", str(out)])
    rep = json.loads(out.read_text())
    assert [c["a"]["step"] for c in rep["fixed_step"]] == [500, 1000] and "step alone" in rep["fixed_step_note"]


def test_many_checkpoints_in_one_pass_read_as_one_at_a_time(tmp_path):
    """evaluate_many over a DevCache gives evaluate's figures for each student, the teacher's own outputs
    standing in for a student equal to the teacher."""
    teacher, student = fixed_pair()
    other = _Fixed(torch.tensor([w[1] for w in WINDOWS]) * 0.5)
    batches = [streamed(with_void(eval_batch())), streamed(with_void(eval_batch()))]
    batches[1]["dec_seq"] = batches[1]["dec_seq"] + 50
    one = [evaluate(t, s, batches, "cpu", precision="fp32", served=SERVED)
           for t, s in ((teacher, student), (fixed_pair()[0], other), (fixed_pair()[0], fixed_pair()[0]))]
    cache = DevCache.build(tmp_path / "cache", fixed_pair()[0], fixed_pair()[0], batches, "cpu", "fp32",
                           {"what": "test"}, inputs={"x": 1}, owner="me")
    assert cache.manifest["batches"] == 2 and cache.manifest["population"] == one[0]["population"]
    assert cache.matches({"what": "test"}) == [] and cache.matches({"what": "else"}) == ["what"]
    assert cache.check(inputs={"x": 1}, device="cpu", precision="fp32", meta={"what": "test"}, owner="me") == []
    assert cache.check(inputs={"x": 2}, device="cuda", precision="bf16", meta={"what": "test"}, owner="you") == [
        "inputs.x", "device (cpu against cuda)", "precision (fp32 against bf16)", "owner ('me' against 'you')"]
    # the cache stores the batches as received: the evaluator fills them on read
    first = torch.load(tmp_path / "cache" / "batch-000000.pt", weights_only=True)
    assert set(first["batch"]) == {k for k, v in batches[0].items() if isinstance(v, torch.Tensor)}
    cache.workers = 0
    many = evaluate_many(fixed_pair()[0], [student, other, None], cache, "cpu", precision="fp32", served=SERVED,
                         expect_population=cache.manifest["population"])
    for a, b in zip(one, many):
        assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    # a damaged cache reads as another population and is refused
    with pytest.raises(RuntimeError, match="damaged"):
        evaluate_many(fixed_pair()[0], [None], cache, "cpu", precision="fp32", served=SERVED,
                      expect_population={**cache.manifest["population"], "sha256": "x"})
    # a student whose requires_grad flags differ from the cache's reads on other kernels and is refused
    with pytest.raises(RuntimeError, match="requires_grad"):
        evaluate_many(fixed_pair()[0], [student], cache, "cpu", precision="fp32", served=SERVED,
                      expect_requires_grad="x" * 64)
    assert state_equal(teacher.state_dict(), fixed_pair()[0].state_dict())
    assert not state_equal(teacher.state_dict(), other.state_dict())


def test_a_cache_is_built_only_into_its_owners_directory(tmp_path):
    batches = [streamed(with_void(eval_batch()))]
    t = fixed_pair()[0]
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "notes.txt").write_text("mine")
    with pytest.raises(CacheRefused, match="no cache marker"):
        DevCache.build(tmp_path / "busy", t, t, batches, "cpu", "fp32", {}, owner="grid A")
    assert (tmp_path / "busy" / "notes.txt").read_text() == "mine"
    DevCache.build(tmp_path / "c", t, t, batches, "cpu", "fp32", {}, owner="grid A")
    assert DevCache.owner_of(tmp_path / "c") == "grid A"
    with pytest.raises(CacheRefused, match="the cache of 'grid A'"):
        DevCache.build(tmp_path / "c", t, t, batches, "cpu", "fp32", {}, owner="grid B")
    DevCache.build(tmp_path / "c", t, t, batches, "cpu", "fp32", {}, owner="grid A")  # its owner rebuilds it
    (tmp_path / "c" / "stray.json").write_text("{}")
    with pytest.raises(CacheRefused, match="files a cache does not"):
        DevCache.build(tmp_path / "c", t, t, batches, "cpu", "fp32", {}, owner="grid A")
    # a kill while the marker was being written leaves its temporary file alone: the claim goes on
    (tmp_path / "k").mkdir()
    (tmp_path / "k" / "OWNER.json.tmp").write_text('{"kind": ')
    DevCache.claim(tmp_path / "k", "grid A")
    assert DevCache.owner_of(tmp_path / "k") == "grid A" and not (tmp_path / "k" / "OWNER.json.tmp").exists()
    # a refused claim writes nothing
    (tmp_path / "f").mkdir()
    (tmp_path / "f" / "x").write_text("")
    with pytest.raises(CacheRefused):
        DevCache.claim(tmp_path / "f", "grid A")
    assert sorted(p.name for p in (tmp_path / "f").iterdir()) == ["x"]


def test_streams_on_some_batches_alone_fail_closed():
    teacher, student = fixed_pair()
    res = evaluate(teacher, student, [streamed(with_void(eval_batch())), with_void(eval_batch())], "cpu",
                   precision="fp32", served=SERVED)
    assert res["by_stream"]["other"]["basis"] == "unavailable: stream on 1 of 2 batches"
    assert not res["inside_limits"]


def test_evaluate_many_refuses_a_loader_argument_the_loader_does_not_take(tmp_path, capsys):
    train_only = sorted(data_keywords("train") - data_keywords("dev"))
    assert train_only
    for arg in ("bogus=1", f"{train_only[0]}=1"):  # a training loader's argument does not apply to the dev pass
        with pytest.raises(SystemExit):
            evaluate_many_main(["--teacher", "t.pt", "--abilities", "a", "--runs", "r", "--stores", "s", "--cache",
                                str(tmp_path / "c"), "--loader-arg", arg])
        assert arg.split("=")[0] in capsys.readouterr().err


def test_small_helpers_take_either_suffix_and_empty_tensors(tmp_path):
    from anvil.training.lookahead_distill import _bits, abilities_sha256

    for suf in (".json", ".safetensors"):
        (tmp_path / f"abil{suf}").write_text(suf)
    whole = abilities_sha256(str(tmp_path / "abil"))
    assert set(whole) == {".json", ".safetensors"}
    assert abilities_sha256(str(tmp_path / "abil.json")) == whole == abilities_sha256(str(tmp_path / "abil.safetensors"))
    assert _bits(torch.empty(0, dtype=torch.bfloat16)).numpy().tobytes() == b""


# ---------------------------------------------------------------- the fit and the evaluator on the module's batches


def fixture_net(seed: int = 0):
    """A small AnvilNet of the featurizer's own sizes, for the data module's fixture."""
    from anvil.encoder.transform import ENTITY_FEATURES, GLOBAL_FEATURES, HISTORY_K, PLAYER_FEATURES
    from anvil.policy.model import AnvilNet
    from anvil.training.dataset import default_methods
    from tests.test_lookahead_loss import _TinyCardEnc

    torch.manual_seed(seed)
    return AnvilNet(_TinyCardEnc(),  # pyright: ignore[reportArgumentType]
                    n_entity_features=len(ENTITY_FEATURES), n_global=len(GLOBAL_FEATURES), n_players=2,
                    n_player_features=len(PLAYER_FEATURES), n_methods=len(default_methods()), history_k=HISTORY_K,
                    d_model=16, n_heads=2, n_layers=1, n_sa=1 << 16, d_abil=8)


def test_a_fit_and_an_evaluation_run_on_the_data_modules_batches(embed, store, tmp_path):
    ld = pytest.importorskip("anvil.training.lookahead_data")
    cfg = {"embed": embed, "surface_tasks": ""}
    kw: dict = dict(runs=[str(DATA_FIXTURE)], stores=f"{store}:0", workers=(0, 0, 0))
    dev = ld.batches("dev", cfg, None, 64, 0, **kw)  # the module's DevPass itself, not through the seam
    assert isinstance(dev, ld.DevPass)
    evals = {}
    for name, placebo in (("dose", None), ("placebo", 3)):
        teacher, student = fixture_net(0), fixture_net(0)
        student.load_state_dict(teacher.state_dict())
        ref = {n: p.detach().clone() for n, p in student.named_parameters()}
        train = data_batches("train", cfg, None, 16, 0, counts=(4, 4, 8), **kw)
        res = fit(teacher, student, train, tmp_path / name, TCFG, ABILITIES, steps=2, lr=1e-3, warmup=1,
                  device="cpu", temperature=0.05, attach=ld.attach_tilt, precision="fp32", log_every=1,
                  placebo_seed=placebo)
        assert res["step"] == 2 and res["tilted"] == 8 and res["nonfinite"] == 0
        g = res["identity"]
        assert g["outputs_equal"] and g["gnorm_anchor_tilt_on"] == 0.0 and g["outside_s_checked"]
        assert bits_changed(student, ref)
        # the evaluator on the development pass as the module gives it, without a temperature
        ev = evaluate(teacher, student, dev, "cpu", precision="fp32")
        assert ev["windows"] == sum(dev.windows) > 0 and 0 < ev["tilted_windows"] <= dev.windows[0]
        assert [ev["by_stream"][s]["windows"] for s in ("tilt", "other", "anchor")] == dev.windows
        assert "basis" not in ev["by_stream"]["anchor_holdout"]
        assert ev["void"]["basis"] == "tilt_void" and ev["void"]["identity_void"]["basis"] == "tilt_idvoid"
        assert math.isfinite(ev["tilted"]["G"]["mean"]) and "tilt" not in ev["factors"]
        assert all(math.isfinite(r["value"]) for r in ev["limits"])
        evals[name] = ev
        # with a temperature the tilted factor's divergence from its target is read too
        ev_t = evaluate(teacher, student, dev, "cpu", precision="fp32", attach=ld.attach_tilt, temperature=0.05)
        assert ev_t["factors"]["tilt"]["n"] == ev["tilted_windows"]
    # the dev pass names its fold, which the contract pairs on
    fold = fold_identity(dev)
    assert fold is not None and fold["sha256"] and fold["dev_matchups"] and "anchor_holdout" in fold
    c = compare_evals(*(contract(evals[k], fold=fold) for k in ("dose", "placebo")))
    assert c["same_population"] and c["figures"]["G"]["clusters"] >= 1


def test_the_grid_selection_publishes_and_checks_the_chosen_files_digests(tmp_path):
    from pathlib import Path

    from anvil.training.lookahead_distill import sha256_file

    evals = _grid()
    for e in evals:
        ck = tmp_path / f"step-{e['step']}-{(e['fit'] or {}).get('lr')}.pt"
        ck.write_bytes(f"weights {e['step']} {(e['fit'] or {}).get('lr')}".encode())
        e["ckpt"], e["ckpt_sha256"] = str(ck), sha256_file(ck)
        e["_path"] = str(tmp_path / f"eval-{e['step']}-{(e['fit'] or {}).get('lr')}.json")
        Path(e["_path"]).write_text(json.dumps({k: v for k, v in e.items() if k != "_path"}))
    for e in evals:
        e["teacher_sha256"] = evals[0]["ckpt_sha256"]
        Path(e["_path"]).write_text(json.dumps({k: v for k, v in e.items() if k != "_path"}))
    sel = select_checkpoint(evals, expect=GRID)
    ch = sel["chosen"]
    assert sel["chosen_eval_sha256"] == sha256_file(ch["_path"]) and sel["chosen_ckpt_sha256"] == ch["ckpt_sha256"]
    # an evaluation file changed on disk after it was read, or a checkpoint that is not the evaluated one
    Path(ch["_path"]).write_text(json.dumps({**{k: v for k, v in ch.items() if k != "_path"}, "seconds": 2.0}))
    with pytest.raises(ValueError, match="not the evaluation selected"):
        select_checkpoint(evals, expect=GRID)
    Path(ch["_path"]).write_text(json.dumps({k: v for k, v in ch.items() if k != "_path"}))
    Path(ch["ckpt"]).write_bytes(b"other weights")
    with pytest.raises(ValueError, match="does not hash"):
        select_checkpoint(evals, expect=GRID)
    # exploratory reads report the digests and check nothing
    assert select_checkpoint(evals)["chosen_ckpt_sha256"] == ch["ckpt_sha256"]
