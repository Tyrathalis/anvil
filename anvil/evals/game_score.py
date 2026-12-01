"""How a read scores one game against a fixed opponent (ADR-0135, late addendum of 2026-11-30).

One rule for the winrate report and the promotion gate's pairing:

- a win scores 1 and a loss 0;
- a draw the rules produced scores a half;
- a game the window cap or the clock ended is not a win: 0. It matches the
  trainer's reward (1 for a win, 0 otherwise), and a checkpoint cannot raise
  its figure by stalling;
- a crashed game or one voided by GPU yield is void: it scores for neither
  side and leaves a pairing on both.

The head to head (`scripts/h2h_read.py`) keeps a capped game at a half: both
seats are networks there and the stall belongs to neither.

Nearly every draw on file is a cap, not a result, so each report also carries
the cap count and the figure with caps at a half.
"""

from __future__ import annotations

WIN, LOSS, RULES_DRAW, CAP, VOID = "win", "loss", "rules_draw", "cap", "void"
_SCORE = {WIN: 1.0, LOSS: 0.0, RULES_DRAW: 0.5, CAP: 0.0}


def game_kind(g: dict) -> str:
    """Classify one `games.jsonl` record of a run with one bridged seat."""
    status = g.get("status", "")
    if status == "yield_clock" or status.startswith("crash"):
        return VOID
    if status == "won":
        return WIN if (g.get("winner") or "").startswith("Anvil") else LOSS
    return CAP if (g.get("cap") or g.get("draw_clock")) else RULES_DRAW


def game_score(g: dict, cap: float = 0.0) -> float | None:
    """The bridged seat's score, or None for a void game. `cap` is what a
    capped game scores: 0 for the gate, 0.5 for the figure reported beside it."""
    kind = game_kind(g)
    if kind == VOID:
        return None
    return cap if kind == CAP else _SCORE[kind]
