"""One scoring rule for the reads (ADR-0135, late addendum of 2026-11-30)."""

import json
import subprocess
import sys
from pathlib import Path

from anvil.evals.game_score import CAP, LOSS, RULES_DRAW, VOID, WIN, game_kind, game_score
from anvil.training.selfplay import drop_stale_serve_files

REPO = Path(__file__).resolve().parents[1]
WON = {"status": "won", "winner": "Anvil(1)-deck"}
LOST = {"status": "won", "winner": "Heur(2)-deck"}
CAPPED = {"status": "draw", "cap": True}
CLOCK = {"status": "draw", "draw_clock": True}
DRAWN = {"status": "draw"}
CRASH = {"status": "crash_or_hang:StackOverflowError"}
YIELD = {"status": "yield_clock"}


def test_kinds_and_scores():
    assert [game_kind(g) for g in (WON, LOST, CAPPED, CLOCK, DRAWN, CRASH, YIELD)] == [
        WIN, LOSS, CAP, CAP, RULES_DRAW, VOID, VOID
    ]
    assert [game_score(g) for g in (WON, LOST, CAPPED, CLOCK, DRAWN)] == [1.0, 0.0, 0.0, 0.0, 0.5]
    assert game_score(CAPPED, cap=0.5) == 0.5 and game_score(DRAWN, cap=0.5) == 0.5
    assert game_score(CRASH) is None and game_score(YIELD) is None


def _run(tmp: Path, name: str, games: list[dict]) -> Path:
    d = tmp / name
    d.mkdir()
    (d / "run.json").write_text(json.dumps({"seed_base": 1, "pairs_sha256": "x", "n_pairs": 1, "games_per_pair": 5}))
    (d / "games.jsonl").write_text("".join(json.dumps({"i": i, **g}) + "\n" for i, g in enumerate(games)))
    return d


def test_a_stalled_game_is_not_dropped_from_the_pairing(tmp_path):
    """A stalls two games B lost and loses one B won. With capped games at a half the
    two read level; the gate keeps the capped games in the pairing and reads A behind."""
    a = _run(tmp_path, "a", [WON, CAPPED, CAPPED, LOST, CRASH])
    b = _run(tmp_path, "b", [WON, LOST, LOST, WON, WON])
    out = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "paired_arms.py"), "--a", str(a), "--b", str(b)],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "paired games: 4" in out  # the crashed game leaves; the capped ones stay
    assert "A - B: -25.00pp" in out  # 1 of 4 against 2 of 4
    assert "capped games at a half: +0.00pp" in out
    assert "A: 2 capped and 0 rules draws among the paired games; 1 void in the run" in out


def test_a_fresh_attempt_drops_the_server_counts_with_the_mu_file(tmp_path):
    mu = tmp_path / "mu.jsonl"
    counts = tmp_path / "mu.jsonl.counts.json"
    assert drop_stale_serve_files(mu) is False
    counts.write_text('{"fallbacks": {"priority": 7}}')  # a failed attempt that wrote no mu row
    assert drop_stale_serve_files(mu) is True
    assert not counts.exists()
    mu.write_text("{}\n")
    counts.write_text("{}")
    assert drop_stale_serve_files(mu) is True
    assert not mu.exists() and not counts.exists()
