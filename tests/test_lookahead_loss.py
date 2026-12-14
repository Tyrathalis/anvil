"""The lookahead pilot's loss (docs/design/v2-lookahead-pilot.md): the gradient at equality, the
factors and their masks, and the tilt's target."""

from __future__ import annotations

import pytest
import torch

from anvil.policy.model import AnvilNet
from anvil.policy.surfaces import SURF_MAX
from anvil.training.dataset import T_MAX, TASKS, X_CLASSES, collate
from anvil.training.lookahead_distill import freeze, same_path
from anvil.training.lookahead_loss import ANCHORED, lookahead_loss

N_ENT, N_FEAT, N_GLOB, HIST = 5, 10, 6, 4


@pytest.fixture(autouse=True)
def _restore_determinism():
    """`same_path` turns torch's deterministic algorithms on for the process; a test gives the
    switch back as it found it."""
    on, warn = torch.are_deterministic_algorithms_enabled(), torch.is_deterministic_algorithms_warn_only_enabled()
    yield
    torch.use_deterministic_algorithms(on, warn_only=warn)


class _TinyCardEnc(torch.nn.Module):
    def __init__(self, n_cards: int = 8, d_card: int = 16):
        super().__init__()
        self.emb = torch.nn.Embedding(n_cards + 1, d_card)
        self.fuse = torch.nn.Sequential(torch.nn.Linear(d_card, d_card))

    def forward(self, idx: torch.Tensor) -> torch.Tensor:
        return self.fuse(self.emb((idx + 1).clamp(min=0, max=self.emb.num_embeddings - 1)))


def tiny_net(seed: int = 0) -> AnvilNet:
    torch.manual_seed(seed)
    return AnvilNet(
        _TinyCardEnc(),  # pyright: ignore[reportArgumentType]
        n_entity_features=N_FEAT, n_global=N_GLOB, n_players=2, n_player_features=6,
        n_methods=12, history_k=HIST, d_model=16, n_heads=2, n_layers=1, n_sa=4, d_abil=8,
    )


def pair(student_seed: "int | None" = None) -> tuple[AnvilNet, AnvilNet]:
    """A teacher and a student on one numerical path: the student is the teacher's copy, or a net
    of another seed."""
    teacher = tiny_net(0)
    student = tiny_net(0 if student_seed is None else student_seed)
    if student_seed is None:
        student.load_state_dict(teacher.state_dict())
    freeze(student)
    same_path(teacher, student)
    return teacher, student


def ex(task: str, **over) -> dict:
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    out = {
        "entities": torch.randn(N_ENT, N_FEAT),
        "atk_tgt_ok": torch.tensor([False, False, False, True, False]),
        "ent_emb": torch.zeros(N_ENT, dtype=torch.int64),
        "globals": torch.randn(N_GLOB),
        "players": torch.randn(2, 6),
        "history": torch.full((HIST, 3), -1, dtype=torch.int64),
        "cand_rows": i64([-1]), "cand_sa": i64([-1]), "cand_kind": i64([-1]),
        "label": i64(0), "label_row": i64(-1),
        "tgt_kind": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "tgt_idx": torch.full((T_MAX + 1,), -1, dtype=torch.int64),
        "x_val": i64(-1), "task": i64(TASKS[task]),
        "bool_label": i64(-1), "num_label": i64(-1), "num_lo": i64(0), "num_hi": i64(X_CLASSES - 1),
        "ctx_row": i64(-1), "forced": i64(0), "has_outcome": i64(1), "won": i64(1),
        **{k: i64([]) for k in ("cmb_rows", "cmb_count", "atk_label", "cmb_count_label",
                                "atk_tgt_kind", "atk_tgt_idx", "blk_label", "blk_atk_rows")},
    }
    out.update(over)
    return out


def every_factor_batch() -> dict:
    """One window or more of every factor the loss names, a tuck and each yes/no ask included."""
    torch.manual_seed(1)
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    tk, ti = torch.full((T_MAX + 1,), -1, dtype=torch.int64), torch.full((T_MAX + 1,), -1, dtype=torch.int64)
    tk[0], ti[0] = 0, 3  # an entity target
    tk[1], ti[1] = 1, 1  # a player target
    tk[2], ti[2] = 2, 0  # stop
    tuck_k, tuck_i = torch.full((T_MAX + 1,), -1, dtype=torch.int64), torch.full((T_MAX + 1,), -1, dtype=torch.int64)
    tuck_k[0], tuck_i[0] = 0, 1
    tuck_k[1], tuck_i[1] = 0, 2
    surf = torch.full((SURF_MAX + 1,), -1, dtype=torch.int64)
    surf[0], surf[1], surf[2] = 2, 0, 3  # two picks, then stop (the option count)
    return collate([
        ex("priority", cand_rows=i64([-1, 0, 1]), cand_sa=i64([-1, 2, 4]), cand_kind=i64([-1, 1, 2]),
           label=i64(2), tgt_kind=tk, tgt_idx=ti, x_val=i64(3)),
        ex("priority", cand_rows=i64([-1, 2]), cand_sa=i64([-1, 0]), cand_kind=i64([-1, 0])),
        ex("mull_keep", bool_label=i64(1)),
        ex("trigger", bool_label=i64(0)),
        ex("binary", bool_label=i64(1)),
        ex("mull_tuck", tgt_kind=tuck_k, tgt_idx=tuck_i),
        ex("number", num_label=i64(2), num_lo=i64(1), num_hi=i64(4)),
        ex("attack", cmb_rows=i64([0, 1, 2]), cmb_count=i64([1, 3, 1]), atk_label=i64([1, 1, 0]),
           cmb_count_label=i64([-1, 1, -1]), atk_tgt_kind=i64([1, 0, -1]), atk_tgt_idx=i64([1, 3, -1])),
        ex("block", cmb_rows=i64([0, 1]), cmb_count=i64([2, 1]), blk_label=i64([0, 2]),
           cmb_count_label=i64([1, -1]), blk_atk_rows=i64([3, 4])),
        ex("surf_set", opt_row=i64([0, 1, -1]), opt_pi=i64([-1, -1, 1]), opt_ak=i64([-1, -1, -1]),
           opt_kind=i64([0, 0, 1]), surf_labels=surf, opt_min=i64(1), opt_max=i64(3),
           opt_repeat=i64(0), surf_ctx_ak=i64(-1), surf_method=i64(3)),
    ])


def outs(teacher, student, batch):
    with torch.no_grad():
        t_out = teacher(dict(batch))
    return t_out, student(dict(batch))


def grads(objective: torch.Tensor, student) -> dict[str, torch.Tensor]:
    names = [n for n, p in student.named_parameters() if p.requires_grad]
    got = torch.autograd.grad(objective, [dict(student.named_parameters())[n] for n in names], retain_graph=True,
                              allow_unused=True)
    return {n: g for n, g in zip(names, got) if g is not None}


def test_gradient_is_exactly_zero_when_the_student_is_the_teacher():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    objective, stats = lookahead_loss(t_out, s_out, batch)
    g = grads(objective, student)
    assert g and all(not bool(v.any()) for v in g.values())
    assert stats["loss"][0] == 0.0 and stats["gnorm_anchor"][0] == 0.0
    # every factor's real choices agree, and each is counted
    for name in ("choose", "target", "tuck", "x", "mull_keep", "trigger", "binary", "number", "atk", "atk_cnt",
                 "atk_tgt", "blk", "blk_cnt", "surf_set"):
        assert stats[name][1] > 0, name
        assert stats[name][2] == stats[name][1], name


def test_adamw_leaves_an_equal_student_bit_identical_and_the_ordinary_form_does_not():
    batch = every_factor_batch()
    moved = {}
    for exact in (True, False):
        teacher, student = pair()
        ref = {n: p.detach().clone() for n, p in student.named_parameters()}
        opt = torch.optim.AdamW([p for p in student.parameters() if p.requires_grad], lr=3e-5, weight_decay=0.0)
        for _ in range(40):
            t_out, s_out = outs(teacher, student, batch)
            objective, _ = lookahead_loss(t_out, s_out, batch, exact=exact)
            opt.zero_grad(set_to_none=True)
            objective.backward()
            opt.step()
        moved[exact] = sum(not torch.equal(p.detach().view(torch.int32), ref[n].view(torch.int32))
                           for n, p in student.named_parameters())
    assert moved[True] == 0
    # the residue of the ordinary divergence is what Adam turns into steps
    assert moved[False] > 0


def test_factors_are_read_on_the_stored_path():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    _, stats = lookahead_loss(*outs(teacher, student, batch), batch)
    n = {k: stats[k][1] for k in stats}
    assert n["choose"] == 2 and n["target"] == 3 and n["tuck"] == 2 and n["x"] == 1
    assert n["mull_keep"] == 1 and n["trigger"] == 1 and n["binary"] == 1 and n["number"] == 1
    # three attack rows; the count and the defender only on the two that attacked, and the count
    # only where the group has more than one creature
    assert n["atk"] == 3 and n["atk_tgt"] == 2 and n["atk_cnt"] == 1
    # two block rows; the count on the one that blocked from a group of two
    assert n["blk"] == 2 and n["blk_cnt"] == 1
    assert n["surf_set"] == 3
    assert stats["loss"][0] > 0 and stats["win_anchor"][0] == stats["loss"][0] and stats["win_tilt"][1] == 0
    assert set(ANCHORED) >= {k for k in n if k.startswith("surf_")}


def test_surrogate_gradient_is_the_divergences_gradient():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    exact = grads(lookahead_loss(t_out, s_out, batch)[0], student)
    plain = grads(lookahead_loss(t_out, s_out, batch, exact=False)[0], student)
    assert exact.keys() == plain.keys()
    for name in exact:
        assert torch.allclose(exact[name], plain[name], rtol=1e-4, atol=1e-6), name


def test_each_factor_alone_reaches_the_parameters():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    _, stats = lookahead_loss(t_out, s_out, batch)
    present = [name for name in ANCHORED if stats.get(name, (0, 0, 0))[1] > 0]
    assert len(present) >= 14
    for name in present:
        g = grads(lookahead_loss(t_out, s_out, batch, only={name})[0], student)
        assert sum(float(v.abs().sum()) for v in g.values()) > 0, name
    nothing = lookahead_loss(t_out, s_out, batch, only=set())[0]
    assert not nothing.requires_grad or all(not bool(v.any()) for v in grads(nothing, student).values())


def test_value_and_allocation_carry_no_loss_and_no_gradient():
    teacher, student = pair()
    with torch.no_grad():  # a student that differs from the teacher in the two frozen heads alone
        for name, p in student.named_parameters():
            if name.startswith(("value_head.", "alloc_head.")):
                p.add_(0.5)
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    objective, stats = lookahead_loss(t_out, s_out, batch)
    assert stats["value_abs"][0] > 0 and stats["alloc_abs"][0] > 0 and stats["loss"][0] == 0.0
    g = grads(objective, student)
    assert all(not bool(v.any()) for v in g.values())
    assert not any(n.startswith(("value_head.", "alloc_head.", "cand_abil_proj.")) for n in g)
    # and with a real residual the heads' outputs still put nothing on the trunk
    teacher, student = pair(student_seed=3)
    t_out, s_out = outs(teacher, student, batch)
    assert not s_out["value_logit"].requires_grad and not s_out["alloc"].requires_grad


def test_tilt_replaces_the_choice_target_and_leaves_the_other_factors_anchored():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    s_out["policy_logits"].retain_grad()
    b, c = batch["cand_mask"].shape
    y = torch.zeros(b, c)
    y[0, :3] = torch.tensor([0.2, 0.5, 0.3])
    batch["tilt_on"] = torch.zeros(b, dtype=torch.bool)
    batch["tilt_on"][0] = True
    batch["tilt_y"] = y
    objective, stats = lookahead_loss(t_out, s_out, batch)
    objective.backward()
    assert stats["tilt"][1] == 1 and stats["tilt_teacher"][1] == 1 and stats["choose"][1] == 1
    assert stats["win_tilt"][1] == 1 and stats["win_anchor"][1] == b - 1
    # the tilted window's divergence is the tilt's plus its anchored target and X factors
    p_s = torch.softmax(s_out["policy_logits"].detach().double(), -1)
    p_t = torch.softmax(t_out["policy_logits"].double(), -1)
    want = float((y[0, :3].double() * (y[0, :3].double().log() - p_s[0, :3].log())).sum())
    assert stats["tilt"][0] == pytest.approx(want, rel=1e-5)  # tilt_y is float32 and is brought to sum one
    assert stats["win_tilt"][0] > stats["tilt"][0]
    # the gradient at the choice logits: the student's probability minus the target, a window
    # at weight 1 / B; the target is tilt_y on the tilted window and the teacher's elsewhere
    g = s_out["policy_logits"].grad
    assert torch.allclose(g[0, :3].double(), (p_s[0, :3] - y[0, :3].double()) / b, atol=1e-7)
    assert torch.allclose(g[1, :2].double(), (p_s[1, :2] - p_t[1, :2]) / b, atol=1e-7)
    assert not bool(g[2:].any()) and not bool(g[1, 2:].any())
    # the same batch without the tilt keys is all anchor
    plain = {k: v for k, v in batch.items() if not k.startswith("tilt_")}
    _, stats = lookahead_loss(*outs(teacher, student, plain), plain)
    assert stats["choose"][1] == 2 and "tilt" not in stats and stats["win_tilt"][1] == 0


def test_a_student_at_the_tilt_target_has_no_gradient_from_it():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    b = batch["task"].shape[0]
    batch["tilt_on"] = torch.zeros(b, dtype=torch.bool)
    batch["tilt_on"][0] = True
    batch["tilt_y"] = torch.softmax(t_out["policy_logits"].double(), -1).float()
    objective, stats = lookahead_loss(t_out, s_out, batch)
    # a target that is the teacher's own distribution, through float32, leaves rounding and no more
    assert stats["tilt"][0] < 1e-12 and stats["gnorm_tilt"][0] < 1e-7
    assert all(float(v.abs().max()) < 1e-6 for v in grads(objective, student).values())


def test_a_bad_tilt_target_is_refused():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    b, c = batch["cand_mask"].shape
    on = torch.zeros(b, dtype=torch.bool)
    on[1] = True  # the window with two candidates; the third column is closed for it
    good = torch.zeros(b, c)
    good[1, :2] = torch.tensor([0.4, 0.6])
    lookahead_loss(t_out, s_out, {**batch, "tilt_on": on, "tilt_y": good})

    def refused(y: "torch.Tensor | None", tilt_on: torch.Tensor = on) -> None:
        extra = {"tilt_on": tilt_on} if y is None else {"tilt_on": tilt_on, "tilt_y": y}
        with pytest.raises(ValueError):
            lookahead_loss(t_out, s_out, {**batch, **extra})

    refused(None)  # tilted windows and no target
    closed = good.clone()
    closed[1] = torch.tensor([0.4, 0.3, 0.3])
    refused(closed)  # mass on a closed candidate
    short = good.clone()
    short[1, :2] = torch.tensor([0.2, 0.3])
    refused(short)  # not a distribution
    nan = good.clone()
    nan[1, 0] = float("nan")
    refused(nan)
    not_priority = torch.zeros(b, dtype=torch.bool)
    not_priority[2] = True
    refused(good, not_priority)
    # an evaluation without the target reads the tilted window against the teacher and adds no term
    _, stats = lookahead_loss(t_out, s_out, {**batch, "tilt_on": on}, need_tilt_y=False)
    assert "tilt" not in stats and stats["tilt_teacher"][1] == 1 and stats["choose"][1] == 1


def test_choice_off_windows_carry_no_choice_term_and_keep_every_other_factor():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    s_out["policy_logits"].retain_grad()
    b = batch["task"].shape[0]
    _, before = lookahead_loss(t_out, s_out, batch)
    off = torch.ones(b, dtype=torch.bool)
    off[0] = False  # the cast with a target and an X: an answered forced ask
    objective, stats = lookahead_loss(t_out, s_out, {**batch, "choice_on": off})
    objective.backward()
    assert before["choose"][1] == 2 and stats["choose"][1] == 1
    # its target and X are still anchored, and counted
    for name in ("target", "x"):
        assert stats[name] == before[name]
    assert not bool(s_out["policy_logits"].grad[0].any()) and bool(s_out["policy_logits"].grad[1].any())
    # a tilted window must carry the choice
    tilt = torch.zeros(b, dtype=torch.bool)
    tilt[0] = True
    with pytest.raises(ValueError, match="choice_on"):
        lookahead_loss(t_out, s_out, {**batch, "choice_on": off, "tilt_on": tilt,
                                      "tilt_y": torch.softmax(t_out["policy_logits"].double(), -1)})


def test_an_unfilled_tilt_y_is_never_read():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    b, c = batch["cand_mask"].shape
    on = torch.zeros(b, dtype=torch.bool)
    on[0] = True
    # a tilt_y nothing filled (zeros, not a distribution) is not read when the caller says so
    _, stats = lookahead_loss(t_out, s_out, {**batch, "tilt_on": on, "tilt_y": torch.zeros(b, c)}, need_tilt_y=False)
    assert "tilt" not in stats and stats["tilt_teacher"][1] == 1


def _tilted(batch: dict, t_out: dict, rows=(0,)) -> dict:
    """Tilted windows with S = every open candidate but the last, and a target that keeps the
    teacher outside S (float32, as attach_tilt gives it)."""
    b, c = batch["cand_mask"].shape
    on = torch.zeros(b, dtype=torch.bool)
    s = torch.zeros(b, c, dtype=torch.bool)
    p = torch.softmax(t_out["policy_logits"].double(), -1)
    y = torch.zeros(b, c, dtype=torch.float64)
    for r in rows:
        n = int(batch["cand_mask"][r].sum())
        on[r] = True
        s[r, : n - 1] = True
        inside = torch.linspace(1.0, 2.0, n - 1, dtype=torch.float64)
        y[r] = p[r]
        y[r, : n - 1] = p[r, : n - 1].sum() * inside / inside.sum()
    return {**batch, "tilt_on": on, "tilt_s": s, "tilt_y": y.float()}


def test_with_tilt_s_the_residual_outside_s_is_exactly_zero_at_equality():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    for k in ("policy_logits", "tgt_logits", "x_logits", "bool_logit", "num_logits", "atk_logits",
              "cmb_count_logits", "atk_tgt_logits", "blk_logits", "surf_logits"):
        s_out[k].retain_grad()
    tb = _tilted(batch, t_out)
    objective, stats = lookahead_loss(t_out, s_out, tb)
    objective.backward()
    g = s_out["policy_logits"].grad
    on, s = tb["tilt_on"], tb["tilt_s"]
    assert bool(g[0][s[0]].any())  # the tilt asks for movement inside S
    # and nothing anywhere else: outside S on the tilted window, untilted windows, every other head
    assert not bool(g[on.unsqueeze(-1) & ~s].any()) and not bool(g[~on].any())
    for k in ("tgt_logits", "x_logits", "bool_logit", "num_logits", "atk_logits", "cmb_count_logits",
              "atk_tgt_logits", "blk_logits", "surf_logits"):
        assert s_out[k].grad is None or not bool(s_out[k].grad.any()), k
    assert stats["gnorm_anchor"][0] == 0.0 and stats["gnorm_tilt"][0] > 0
    # the target inside S keeps the teacher's mass on S
    p = torch.softmax(t_out["policy_logits"].double(), -1)
    want = p[0].clone()
    n = int(s[0].sum())
    inside = torch.linspace(1.0, 2.0, n, dtype=torch.float64)
    want[s[0]] = p[0][s[0]].sum() * inside / inside.sum()
    kl = float((want * (want.log() - torch.log_softmax(s_out["policy_logits"].detach().double(), -1)[0]))
               .masked_fill(want <= 0, 0.0).sum())
    assert stats["tilt"][0] == pytest.approx(kl, rel=1e-5)


def test_a_tilt_y_that_moves_mass_outside_s_is_refused():
    teacher, student = pair()
    batch = every_factor_batch()
    t_out, s_out = outs(teacher, student, batch)
    tb = _tilted(batch, t_out)
    y = tb["tilt_y"].clone()
    n = int(batch["cand_mask"][0].sum())
    y[0, n - 1] += 0.01  # outside S
    y[0, 0] -= 0.01
    with pytest.raises(ValueError, match="outside S"):
        lookahead_loss(t_out, s_out, {**tb, "tilt_y": y})


def test_per_window_divergences_sum_to_the_stats():
    teacher, student = pair(student_seed=3)
    batch = every_factor_batch()
    per: dict = {}
    _, stats = lookahead_loss(*outs(teacher, student, batch), batch, per_window=per)
    for name, (kl, n, agree, mask) in per.items():
        assert float(kl.sum()) == pytest.approx(stats[name][0]) and float(n.sum()) == stats[name][1], name
        assert float(agree.sum()) == stats[name][2], name
        assert mask.dtype == torch.bool and int(mask.sum()) == stats[name][1], name
