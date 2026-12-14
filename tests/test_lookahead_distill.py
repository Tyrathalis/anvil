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
    UNSERVED_PREFIXES,
    FromData,
    Limits,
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
    fit,
    freeze,
    from_data,
    identity_guard,
    paired_difference,
    permute_in_s,
    same_path,
    select_checkpoint,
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
    assert verdict["pass_toward"]["checked"] and verdict["divergence:choose"]["checked"]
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
    # it fails closed, and each reason names itself
    why = res["inside_limits_why_not"]
    assert res["inside_limits"] is False
    assert "void_mass_rise unavailable: no batch with tilted windows carries tilt_void" in why
    assert any(w.startswith("served factors unexercised: ") and "'x'" in w for w in why)
    assert any(w.startswith("divergence:choose ") for w in why)
    assert not any("pass_mean_shift" in w for w in why)
    json.dumps(res)  # it is written as JSON


def test_evaluator_takes_a_placebo_a_void_mask_and_limits():
    teacher, student = fixed_pair()
    batch = eval_batch()
    void = torch.zeros(9, 4, dtype=torch.bool)
    void[:, 1] = True
    idvoid = torch.zeros(9, 4, dtype=torch.bool)
    idvoid[:, 2] = True
    res = evaluate(teacher, student, [{**batch, "tilt_void": void, "tilt_idvoid": idvoid}], "cpu", precision="fp32",
                   limits=Limits(choose=1.0, factor=1.0, void=1.0, pass_points=50.0), served=SERVED)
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
    # the permutation check: each window's values permuted within S at scoring time, by window
    a = evaluate(teacher, student, [eval_batch()], "cpu", permutation_seed=1, precision="fp32")
    b = evaluate(teacher, student, [eval_batch()], "cpu", permutation_seed=1, precision="fp32")
    pc = a["permutation_check"]
    assert pc["basis"].startswith("values permuted within S") and pc["verdict"] is None
    assert pc["G"] == b["permutation_check"]["G"] and pc["G"]["n"] == 4
    assert a["tilted"]["G"]["mean"] == pytest.approx(0.025)  # G itself reads the true values


def with_void(batch: dict) -> dict:
    return {**batch, "tilt_void": torch.zeros_like(batch["tilt_s"])}


def test_evaluator_reads_a_teacher_against_itself_as_no_change():
    teacher, _ = fixed_pair()
    same, _ = fixed_pair()
    res = evaluate(teacher, same, [with_void(eval_batch()), with_void(eval_batch())], "cpu", precision="fp32",
                   served=SERVED)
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
    # limits while a limit is unavailable or a served factor unexercised
    res = evaluate(teacher, same, [eval_batch()], "cpu", precision="fp32")
    assert all(r["ok"] for r in res["limits"]) and res["inside_limits"] is False
    assert res["limits_unavailable"] == ["void_mass_rise"]
    assert any(w.startswith("served factors unexercised") for w in res["inside_limits_why_not"])
    res = evaluate(teacher, same, [eval_batch()], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == ["void_mass_rise unavailable: no batch with tilted windows carries tilt_void"]
    # tilt_void on some tilted batches and not others
    res = evaluate(teacher, same, [with_void(eval_batch()), eval_batch()], "cpu", precision="fp32", served=SERVED)
    assert res["inside_limits_why_not"] == ["void_mass_rise unavailable: tilt_void on 1 of 2 batches with tilted windows"]
    # no anchored priority window with a choice: the pass limit has nothing to read
    batch = with_void(eval_batch())
    batch["choice_on"] = torch.tensor([True] * 6 + [False, False, True])
    res = evaluate(teacher, same, [batch], "cpu", precision="fp32", served=("mull_keep",))
    assert res["limits_unavailable"] == ["pass_away", "pass_toward"] and res["inside_limits"] is False
    assert "pass_toward unavailable: no anchored priority window with a choice" in res["inside_limits_why_not"]
    assert "pass_away unavailable: no anchored priority window with a choice" in res["inside_limits_why_not"]
    # every limit read and every factor exercised: inside
    res = evaluate(teacher, same, [with_void(eval_batch())], "cpu", precision="fp32", served=SERVED)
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
    # each stream's rows are read and not checked; the pooled rows decide
    rows = [r for g in ("tilt", "other", "anchor", "anchor_holdout") for r in bs[g]["limits"]]
    assert rows and not any(r["checked"] for r in rows)
    names = {r["name"] for r in bs["other"]["limits"]}
    assert {"divergence:choose", "pass_toward", "pass_away", "pass_mean_shift"} <= names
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


def test_compare_pairs_two_eval_files_by_matchup():
    teacher, student = fixed_pair()
    same = fixed_pair()[0]
    a = evaluate(teacher, student, [with_void(eval_batch())], "cpu", precision="fp32", served=SERVED)
    b = evaluate(teacher, same, [with_void(eval_batch())], "cpu", precision="fp32", served=SERVED)
    c = compare_evals(a, b)
    assert c["same_population"]
    g = c["figures"]["G"]
    # A's G is +0.025 +/- 0.025 on two matchups, B's zero: the difference is A's own figure
    assert g["a"] == pytest.approx(0.025) and g["b"] == 0.0 and g["diff"] == pytest.approx(0.025)
    assert g["se"] == pytest.approx(0.025) and g["clusters"] == 2 and not g["checked"]
    ch = c["figures"]["divergence:choose"]
    kl = 0.5 * math.log(0.5 / 0.75) + 0.5 * math.log(0.5 / 0.25)
    assert ch["a"] == pytest.approx(kl) and ch["b"] == 0.0 and ch["diff"] == pytest.approx(kl)
    assert ch["checked"] and ch["ok_a"] is False and ch["ok_b"] is True and ch["same_choices"]
    assert c["figures"]["pass_toward"]["diff"] == pytest.approx(12.5)
    assert {"void_mass_rise", "pass_away", "pass_mean_shift", "divergence:mull_keep"} <= set(c["figures"])


def _ev(step: int, lr: float, g: float, se: float, inside: bool = True) -> dict:
    return {"step": step, "fit": {"lr": lr}, "inside_limits": inside, "windows": 10, "tilted_windows": 4,
            "tilted": {"G": {"mean": g, "se": se}, "G_by_matchup": [[0, g * 2, 2], [1, g * 2, 2]],
                       "top_in_s": {"G": {"mean": g, "se": se}, "G_by_matchup": []}},
            "limits": [], "inside_limits_why_not": [] if inside else ["divergence:x 0.03 over 0.025"]}


def test_the_checkpoint_rule_is_the_plans():
    evals = [_ev(0, 1e-5, 0.0, 0.0), _ev(500, 1e-5, 0.010, 0.002), _ev(1000, 1e-5, 0.013, 0.002),
             _ev(500, 3e-6, 0.012, 0.002), _ev(1500, 1e-5, 0.020, 0.003, inside=False), _ev(1500, 3e-5, 0.014, 0.003)]
    # the best inside the limits is 0.014 +/- 0.003 (the 0.020 is outside); the earliest within one
    # error of it is step 500, and at step 500 the lower rate first
    sel = select_checkpoint(evals, "plan")
    assert sel["best"] is evals[5] and sel["band"] == pytest.approx(0.011) and sel["candidates"] == 5
    assert sel["chosen"] is evals[3]
    # the highest G inside the limits, ties to the earlier step
    assert select_checkpoint(evals, "highest")["chosen"] is evals[5]
    tie = [_ev(1000, 1e-5, 0.01, 0.001), _ev(500, 1e-5, 0.01, 0.001)]
    assert select_checkpoint(tie, "highest")["chosen"] is tie[1]
    # step zero is a candidate: a best that is not one error above zero serves the teacher
    flat = [_ev(0, 1e-5, 0.0, 0.0), _ev(500, 1e-5, 0.001, 0.002)]
    assert select_checkpoint(flat, "plan")["chosen"] is flat[0]
    none = select_checkpoint([_ev(500, 1e-5, 0.01, 0.001, inside=False)])
    assert none["chosen"] is None and none["why"] == "no checkpoint is inside the limits"
    with pytest.raises(ValueError, match="rule"):
        select_checkpoint(evals, "best")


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
    c = compare_evals(evals["dose"], evals["placebo"])
    assert c["same_population"] and c["figures"]["G"]["clusters"] >= 1
