"""The mulligan tuck's fill count and the `--confirm-yes` refusal.

`tuck_filled` counts the asks where hand order supplied a pick the decoder did not. `--confirm-yes` overrides
an answer after the behaviour record is written, so it is refused with `--sample`.
"""

import sys

import pytest

from anvil.bridge import server as srv
from anvil.bridge.server import ModelBackend, complete_tuck


def test_complete_tuck_counts_what_hand_order_supplied():
    # the decoder named both cards: nothing is filled
    assert complete_tuck([4, 1], n_hand=7, k=2) == ([4, 1], 0)
    # the decoder named one of two: hand order supplies the first card not yet picked
    assert complete_tuck([0], n_hand=7, k=2) == ([0, 1], 1)
    assert complete_tuck([3], n_hand=7, k=3) == ([3, 0, 1], 2)
    # the decoder named none
    assert complete_tuck([], n_hand=7, k=1) == ([0], 1)
    # more picks than asked for are cut, and none is a fill
    assert complete_tuck([5, 2, 6], n_hand=7, k=2) == ([5, 2], 0)
    # a hand too small to fill: the caller sees fewer than k
    assert complete_tuck([], n_hand=1, k=2) == ([0], 1)


def test_confirm_yes_is_refused_with_sampling():
    # refused before the checkpoint is opened
    with pytest.raises(ValueError, match="not with sample"):
        ModelBackend("no-such-checkpoint.pt", 0.0, device="cpu", sample=True, confirm_yes=True)


def test_the_server_refuses_the_two_flags_together(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["server", "--mode", "model", "--ckpt", "x.pt", "--sample", "--confirm-yes"])
    with pytest.raises(SystemExit) as e:
        srv.main()
    assert e.value.code == 2
    assert "--confirm-yes with --sample" in capsys.readouterr().err
