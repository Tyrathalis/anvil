"""The scorer pilot's network and distillation loss (docs/design/v2-scorer-pilot.md)."""

from __future__ import annotations

import math

import torch

from anvil.policy.model import AnvilNet
from anvil.policy.sampling import make_noise, pad_noise
from anvil.policy.scorer import ScorerNet, number_features, teacher_attack_number
from anvil.policy.surfaces import SURF_MAX
from anvil.training.dataset import T_MAX, TASKS, X_CLASSES, collate
from anvil.training.scorer_loss import distill_loss

N_ENT, N_FEAT, N_GLOB, HIST = 5, 10, 6, 4


class _TinyCardEnc(torch.nn.Module):
    def __init__(self, n_cards: int = 8, d_card: int = 16):
        super().__init__()
        self.emb = torch.nn.Embedding(n_cards + 1, d_card)
        self.fuse = torch.nn.Sequential(torch.nn.Linear(d_card, d_card))

    def forward(self, idx: torch.Tensor) -> torch.Tensor:
        return self.fuse(self.emb((idx + 1).clamp(min=0, max=self.emb.num_embeddings - 1)))


def _net(cls, seed=0):
    torch.manual_seed(seed)
    net = cls(
        _TinyCardEnc(),  # pyright: ignore[reportArgumentType]
        n_entity_features=N_FEAT, n_global=N_GLOB, n_players=2, n_player_features=6,
        n_methods=12, history_k=HIST, d_model=16, n_heads=2, n_layers=1, n_sa=4, d_abil=8,
    )
    net.eval()
    return net


def _ex(task: str, **over) -> dict:
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    ex = {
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
    ex.update(over)
    return ex


def _batch() -> dict:
    torch.manual_seed(1)
    i64 = lambda v: torch.tensor(v, dtype=torch.int64)  # noqa: E731
    tk, ti = torch.full((T_MAX + 1,), -1, dtype=torch.int64), torch.full((T_MAX + 1,), -1, dtype=torch.int64)
    tk[0], ti[0] = 0, 3  # an entity target
    tk[1], ti[1] = 1, 1  # a player target
    tk[2], ti[2] = 2, 0  # stop
    surf = torch.full((SURF_MAX + 1,), -1, dtype=torch.int64)
    surf[0], surf[1], surf[2] = 2, 0, 3  # two picks, then stop (= the option count)
    return collate([
        _ex("priority", cand_rows=i64([-1, 0, 1]), cand_sa=i64([-1, 2, 4]), cand_kind=i64([-1, 1, 2]),
            label=i64(2), tgt_kind=tk, tgt_idx=ti, x_val=i64(3)),
        _ex("priority", cand_rows=i64([-1, 2]), cand_sa=i64([-1, 0]), cand_kind=i64([-1, 0])),
        _ex("mull_keep", bool_label=i64(1)),
        _ex("number", num_label=i64(2), num_lo=i64(1), num_hi=i64(4)),
        _ex("attack", cmb_rows=i64([0, 1, 2]), cmb_count=i64([1, 3, 1]), atk_label=i64([1, 1, 0]),
            cmb_count_label=i64([-1, 1, -1]), atk_tgt_kind=i64([1, 0, -1]), atk_tgt_idx=i64([1, 3, -1])),
        _ex("block", cmb_rows=i64([0, 1]), cmb_count=i64([2, 1]), blk_label=i64([0, 2]),
            cmb_count_label=i64([1, -1]), blk_atk_rows=i64([3, 4])),
        _ex("surf_set", opt_row=i64([0, 1, -1]), opt_pi=i64([-1, -1, 1]), opt_ak=i64([-1, -1, -1]),
            opt_kind=i64([0, 0, 1]), surf_labels=surf, opt_min=i64(1), opt_max=i64(3),
            opt_repeat=i64(0), surf_ctx_ak=i64(-1), surf_method=i64(3)),
    ])


def test_forward_matches_the_teachers_layouts():
    batch = _batch()
    t, s = _net(AnvilNet)(dict(batch)), _net(ScorerNet)(dict(batch))
    for k in ("policy_logits", "tgt_logits", "x_logits", "bool_logit", "num_logits",
              "atk_tgt_logits", "blk_logits", "surf_logits", "value_logit"):
        assert s[k].shape == t[k].shape, k
    # the same candidates are closed in both nets
    for k in ("policy_logits", "tgt_logits", "num_logits", "atk_tgt_logits", "blk_logits", "surf_logits"):
        assert torch.equal(s[k] < -1e8, t[k] < -1e8), k
    a = batch["cmb_rows"].shape[1]
    assert s["atk_n_logits"].shape == (7, a, 4)  # 0..3, the largest group in the batch
    # a group of one may send 0 or 1; the block count never offers 0
    assert (s["atk_n_logits"][4, 0] > -1e8).tolist() == [True, True, False, False]
    assert (s["blk_n_logits"][5, 0] > -1e8).tolist() == [False, True, True, False]


def test_distill_loss_counts_real_choices_and_trains():
    batch = _batch()
    teacher, student = _net(AnvilNet), _net(ScorerNet, seed=3)
    with torch.no_grad():
        t_out = teacher(dict(batch))
    s_out = student(dict(batch))
    loss, stats = distill_loss(t_out, s_out, batch)
    assert math.isfinite(float(loss)) and float(loss) > 0
    for name in ("choose", "target", "x", "yesno", "number", "atk_n", "atk_tgt", "blk", "blk_n", "surf_set", "value"):
        assert stats[name][1] > 0, name
    assert stats["choose"][1] == 2 and stats["target"][1] == 3 and stats["atk_n"][1] == 3
    assert stats["atk_tgt"][1] == 2 and stats["blk"][1] == 2 and stats["blk_n"][1] == 1
    assert stats["surf_set"][1] == 3
    # every parameter of the scorer that a decision reads gets a gradient
    loss.backward()
    for name in ("query.0.weight", "key.0.weight", "pick_proj.0.weight", "num_proj.0.weight",
                 "lit_emb.weight", "factor_emb.weight", "ctx_proj.weight", "value_head.0.weight"):
        g = dict(student.named_parameters())[name].grad
        assert g is not None and float(g.abs().sum()) > 0, name
    # a few steps on the one batch bring the divergence down
    opt = torch.optim.Adam(student.parameters(), lr=3e-3)
    first = float(loss)
    for _ in range(60):
        opt.zero_grad()
        loss, _ = distill_loss(t_out, student(dict(batch)), batch)
        loss.backward()
        opt.step()
    assert float(loss) < 0.25 * first


def test_teacher_attack_number_is_a_distribution():
    atk = torch.tensor([[0.3, -1.2]])
    cnt = torch.randn(1, 2, 12)
    count = torch.tensor([[3, 1]])
    cnt = cnt.masked_fill(torch.arange(12) >= count.unsqueeze(-1), -1e9)
    lp = teacher_attack_number(atk, cnt, count, 3)
    assert torch.allclose(lp.exp().sum(-1), torch.ones(1, 2), atol=1e-5)
    assert torch.allclose(lp[0, 1, 1].exp(), torch.sigmoid(atk[0, 1]), atol=1e-5)
    assert float(lp[0, 1, 2].exp()) < 1e-6


def test_number_features_have_no_ceiling():
    f = number_features(torch.tensor([0, 1, 17, 500]))
    assert f.shape == (4, 18) and bool(torch.isfinite(f).all())
    assert not torch.allclose(f[2], f[3])


def test_act_replies_in_anvilnets_shape_greedy_and_sampled():
    batch = _batch()
    teacher, student = _net(AnvilNet), _net(ScorerNet)
    t = teacher.act(dict(batch))
    s = student.act(dict(batch))
    for k, v in t.items():
        assert k in s, k
        if isinstance(v, torch.Tensor):
            assert s[k].shape == v.shape and s[k].dtype == v.dtype, k
    assert s["stop_idx"] == t["stop_idx"] and s["n_ent"] == t["n_ent"]
    # the surface answer obeys the option-set rules: at least one pick, stop latched
    picks = s["surf_picks"][6].tolist()
    stop = batch["opt_row"].shape[1]
    assert picks[0] != stop and picks[-1] == stop
    first_stop = picks.index(stop)
    assert all(p == stop for p in picks[first_stop:]) and len(set(picks[:first_stop])) == first_stop
    # the group of one never sends more than itself; a block count is at least one
    assert int(s["cmb_count"][4, 0]) == 1 and int(s["cmb_count"][5, 0]) in (1, 2)
    # greedy decode follows the teacher-forced logits when forced along its own picks
    assert torch.equal(s["choice"], student(dict(batch))["policy_logits"].argmax(-1))

    tasks = ["priority", "priority", "mull_keep", "number", "attack", "block", "priority"]
    exs = [{"entities": batch["entities"][i], "players": batch["players"][i],
            "cand_rows": batch["cand_rows"][i][batch["cand_mask"][i]],
            "cmb_rows": batch["cmb_rows"][i][batch["cmb_rows"][i] >= 0],
            "blk_atk_rows": batch["blk_atk_rows"][i][batch["blk_atk_mask"][i]]} for i in range(7)]
    noise = pad_noise([make_noise(e, tk, seed=11 + i) for i, (e, tk) in enumerate(zip(exs, tasks))], batch, "cpu")
    tn = teacher.act(dict(batch), noise=noise)
    sn = student.act(dict(batch), noise=noise)
    for k, v in tn.items():
        if k == "surf_logp":
            continue
        assert k in sn, k
        if isinstance(v, torch.Tensor):
            assert sn[k].shape == v.shape, k
    for k in ("logp_choice", "logp_tgt", "logp_x", "logp_bool", "logp_num", "logp_atk", "logp_cnt",
              "logp_atk_tgt", "logp_blk"):
        assert bool(torch.isfinite(sn[k]).all()) and bool((sn[k] <= 1e-6).all()), k


def test_attack_yes_odds_hold_far_from_even():
    # the log-odds of attacking, from the number logits, where float32 loses 1 - p(0)
    lgf = torch.tensor([[30.0, 0.0, -1e9], [0.0, 30.0, 29.0]])
    yes = torch.logsumexp(lgf[:, 1:], dim=-1) - lgf[:, 0]
    assert abs(float(yes[0]) + 30.0) < 1e-4 and float(yes[1]) > 30.0


def test_free_combat_reads_out_without_training():
    batch = _batch()
    teacher, student = _net(AnvilNet), _net(ScorerNet, seed=3)
    with torch.no_grad():
        t_out = teacher(dict(batch))
    s_out = student(dict(batch))
    base, _ = distill_loss(t_out, s_out, batch)
    loss, stats = distill_loss(t_out, s_out, batch, free_combat=student.combat_free(dict(batch)))
    assert float(loss) == float(base)
    assert stats["atk_n_free"][1] == stats["atk_n"][1] and stats["blk_free"][1] == stats["blk"][1]


def test_split_holds_a_deck_pair_out_together_and_stores_take_a_seat():
    from anvil.training.scorer_distill import held_out, parse_stores

    assert held_out(0, 2) and held_out(1, 2) and not held_out(2, 2) and held_out(100, 2) and held_out(101, 2)
    assert sum(held_out(g, 2) for g in range(480)) == 10
    assert parse_stores("a,b:0,c:1") == [("a", None), ("b", 0), ("c", 1)]


def test_fed_picks_remember_which_context_took_which_pick():
    net = _net(ScorerNet, seed=5)
    d = net.d
    g = torch.Generator().manual_seed(0)
    c1, c2, p1, p2 = (torch.randn(1, d, generator=g) for _ in range(4))
    on = torch.ones(1, dtype=torch.bool)
    zero = torch.zeros(1, d)
    a = net._feed(net._feed(zero, c1, p1, on), c2, p2, on)
    b = net._feed(net._feed(zero, c1, p2, on), c2, p1, on)
    assert float((a - b).abs().max()) > 1e-4


def _fork_sources():
    """The fork's anvil sources, from a checkout named forge beside this repository (or beside the
    repository a worktree belongs to); None without one."""
    from pathlib import Path

    for up in Path(__file__).resolve().parents:
        d = up.parent / "forge/forge-ai/src/main/java/forge/ai/anvil"
        if d.is_dir():
            return d
    return None


def test_every_bridged_callback_has_a_window_in_the_scorer_trainer():
    """Every decision the fork hands to the bridge is one the scorer's trainer gives a window for, or
    is listed here with the reason it is not (registry O-080: confirmTrigger was served and never
    trained). Three routes reach the bridge: the callbacks stamped by name (Obs.decBridged), the
    priority callback (Obs.decPriority) and the option-set surfaces, which are told apart by kind
    and not by callback (Surfaces.tagOf). The test reads names from the fork's source; it does not
    show that a stored record of each builds a window (`scorer_distill --coverage` counts that)."""
    import re

    import pytest

    from anvil.policy.surfaces import SURF_BUILT, SURF_TASK
    from anvil.training.dataset import PRIORITY, TASK_OF_METHOD, TASKS
    from anvil.training.scorer_distill import PILOT_TASKS, SCORER_METHODS

    assert SCORER_METHODS["confirmTrigger"] == "trigger"
    assert "confirmTrigger" not in TASK_OF_METHOD  # the shared map is the Ante ledger's and the other trainers'
    # a callback with a window is of a task the pilot distils, and a built surface is a task the loader has
    assert set(SCORER_METHODS.values()) <= set(PILOT_TASKS)
    assert SURF_BUILT <= set(TASKS)

    src = _fork_sources()
    if src is None:
        pytest.skip("no fork checkout beside the repository")
    java = {f.name: f.read_text() for f in src.glob("*.java")}
    named = {m for text in java.values() for m in re.findall(r'Obs\.decBridged\([^"]*"(\w+)"', text)}
    assert "confirmTrigger" in named and "playTrigger" in named
    not_served = {"payManaCost"}  # the payment tag is not advertised by a scorer checkpoint
    assert named - set(SCORER_METHODS) - not_served == set()

    # the priority callback: stamped for the bridge in the controller, under the name the loader maps
    assert re.search(r'Obs\.decPriority\([^;]*"bridge"', java["PlayerControllerAnvil.java"])
    assert f'"{PRIORITY}"' in java["Obs.java"] and SCORER_METHODS[PRIORITY] == "priority"

    # the surfaces: every kind the fork gives a bridge tag is a shape the loader builds
    surf = java["Surfaces.java"]
    kinds = re.findall(r'"(\w+)"', re.search(r"KIND_NAMES\s*=\s*\{([^}]*)\}", surf).group(1))
    index = {name: int(i) for name, i in re.findall(r"public static final int (\w+) = (\d+);", surf)}
    body = re.search(r"static String tagOf\(int kind\) \{(.*?)\n    \}", surf, re.S).group(1)
    tagged = {kinds[index[c]] for c in re.findall(r"case (\w+):", body)}
    assert {"entity_one", "entity_set", "order", "mode"} <= tagged
    assert {SURF_TASK.get(k) for k in tagged} <= SURF_BUILT
