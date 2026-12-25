"""The behaviour-neutral part of the 2026-11-27 audit: voided games leave every
report's denominator, and the trainer reports entropy by head and gradient
norms by parameter family. Pure-CPU synthetic checks."""

from __future__ import annotations

import json
from pathlib import Path

import torch

from anvil.training.rl import composite_entropy, composite_entropy_parts, path_grad_norms
from tests._tiny import tiny_batch, tiny_net


def test_h2h_read_voids_yield_clock_separately_from_draws_and_crashes():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "h2h_read", Path(__file__).resolve().parents[1] / "scripts" / "h2h_read.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.game_score({"i": 0, "status": "yield_clock"}, 0) is None
    assert mod.game_score({"i": 1, "status": "draw"}, 0) == 0.5
    assert mod.game_score({"i": 2, "status": "crash_timeout"}, 0) is None

    rep = mod.score(
        {
            0: [
                {"i": 0, "status": "won", "winner": "Anvil(1)-A"},
                {"i": 1, "status": "yield_clock", "winner": ""},
                {"i": 2, "status": "crash_err", "winner": ""},
            ],
            1: [
                {"i": 0, "status": "won", "winner": "Anvil(2)-A"},
                {"i": 1, "status": "yield_clock", "winner": ""},
            ],
        }
    )
    assert rep["a_wins"] == 2
    assert rep["draws"] == 0
    assert rep["crashes"] == 1
    assert rep["yield_voided"] == 2
    assert rep["games_scored"] == 2
    assert rep["a_score"] == 1.0


def test_arms_report_voids_yield_clock(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "arms_report", Path(__file__).resolve().parents[1] / "scripts" / "arms_report.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    rd = tmp_path / "arm0"
    rd.mkdir()
    (rd / "run.json").write_text(json.dumps({"bridge_seats": [0]}))
    (rd / "games.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"i": 0, "status": "won", "winner": "Anvil(1)-Deck", "turns": 8}),
                json.dumps({"i": 1, "status": "yield_clock", "winner": "", "turns": 3}),
                json.dumps({"i": 2, "status": "won", "winner": "Heur(2)-Deck", "turns": 10}),
            ]
        )
        + "\n"
    )
    out = mod.aggregate([rd])
    assert out["games"] == 2
    assert out["decisive"] == 2
    assert out["crashes"] == 0
    assert out["yield_voided"] == 1
    assert out["model_wins"] == 1
    assert out["winrate"] == 0.5


def test_path_grad_norms_reports_active_vs_inactive_families():
    net = tiny_net().eval()
    net.train()
    b = tiny_batch(with_surf=True)
    out = net(b)
    out["surf_logits"].sum().backward()
    gns = path_grad_norms(net)
    assert gns["gn_path_surf"] > 0.0
    assert gns["gn_path_trunk"] > 0.0
    assert gns["gn_path_alloc"] == 0.0
    assert gns["gn_path_x"] == 0.0


def test_entropy_parts_sum_to_the_composite():
    net = tiny_net().eval()
    b = tiny_batch()
    b["atk_label"] = torch.tensor([[1]])
    b["cmb_count_label"] = torch.full((1, 1), -1, dtype=torch.int64)
    b["atk_tgt_labels"] = torch.tensor([[1]])
    b["blk_label"] = torch.tensor([[-1]])
    with torch.no_grad():
        out = net(b)
    parts = composite_entropy_parts(out, b)
    total = sum(v for k, v in parts.items() if k != "total")
    assert torch.equal(parts["total"], composite_entropy(out, b))
    assert torch.allclose(total, parts["total"])


def test_game_stats_leaves_voided_games_out(tmp_path):
    from anvil.training.selfplay import _game_stats

    inv = tmp_path / "run" / "workers" / "inv-0"
    inv.mkdir(parents=True)
    (inv / "games.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"i": 0, "status": "won", "winner": "A (1)", "turns": 8}),
                json.dumps({"i": 1, "status": "yield_clock", "winner": "", "turns": 2}),
                json.dumps({"i": 2, "status": "won", "winner": "B (2)", "turns": 12}),
                json.dumps({"i": 3, "status": "draw", "winner": "", "turns": 30}),
            ]
        )
        + "\n"
    )
    stats = _game_stats(tmp_path / "run")
    assert stats["games"] == 3
    assert stats["yield_voided"] == 1
    assert stats["statuses"] == {"won": 2, "draw": 1}
    assert stats["turns_median"] == 12
    assert stats["seat0_wins"] == 1
