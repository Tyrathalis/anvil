"""A fit that leaves the GPU to another program takes the steps of one that was never disturbed (`anvil.v2.parking`)."""

from __future__ import annotations

import time
from typing import Any

import pytest
import torch

from anvil.bridge.harness import gpu_yield as gy
from anvil.v2 import parking, train
from tests.test_v2_train import corpus, recipe, small_net

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"


def gate(looks: list[bool], **kw) -> parking.Gate:
    """A gate whose looks find another program or none, in turn, and which waits for nothing."""
    seen = iter(looks)
    clock = iter(range(0, 10 ** 6, 100))
    game = gy.GpuProc(1, "C", 90, 9000, "game")
    watch = gy.GpuYield(own_sid=-1, on_s=0, off_s=0, sample_s=1, sampler=lambda: [game] if next(seen) else [],
                        clock=lambda: float(next(clock)))
    return parking.Gate(watch=watch, sleep=lambda s: None, thread=False, **kw)


@pytest.fixture(autouse=True)
def not_ours(monkeypatch):
    monkeypatch.setattr(gy, "_sid", lambda pid: 5)
    monkeypatch.setattr(gy, "_is_anvil_server", lambda pid: False)


@pytest.fixture
def repeats(monkeypatch):
    """Two runs of one fit on a GPU differ in the last digits unless every operation is told to repeat itself."""
    monkeypatch.setenv("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
    torch.use_deterministic_algorithms(True)
    yield
    torch.use_deterministic_algorithms(False)


def test_a_parked_fit_goes_on_as_if_it_had_not_been(tmp_path, repeats):
    r = recipe(steps=4)
    whole, parked = (train.Trainer(small_net(), r, corpus(r), DEVICE) for _ in range(2))
    whole.iterate(tmp_path / "a")
    where = []

    def wait(t):
        if t.counters["step"] == 2 and not where:
            t.park()
            where.extend({p.device.type for p in t.net.parameters()}
                         | {v.device.type for s in t.opt.state.values() for v in s.values()})
            t.unpark()
        return 0.0

    parked.iterate(tmp_path / "b", wait)
    assert set(where) == {"cpu"} and all(p.device.type == DEVICE for p in parked.net.parameters())
    assert all(torch.equal(p, q) for p, q in zip(whole.net.parameters(), parked.net.parameters()))
    for s, q in zip(whole.opt.state.values(), parked.opt.state.values()):
        assert all(torch.equal(s[k], q[k]) for k in s)


def test_the_time_a_fit_waits_is_no_part_of_its_wall(tmp_path):
    r = recipe(steps=2)
    t = train.Trainer(small_net(), r, corpus(r))
    start = time.monotonic()

    def wait(_):
        time.sleep(0.3)
        return 0.3

    t.iterate(tmp_path, wait)
    assert t.counters["wall"] <= time.monotonic() - start - 0.6


def test_the_gate_parks_while_the_card_is_held_and_returns_after():
    calls = []
    trainer: Any = type("T", (), {"park": lambda s: calls.append("park"), "unpark": lambda s: calls.append("unpark")})()
    assert gate([False]).wait(trainer) == 0 and calls == []
    assert gate([True, True, True, False]).wait(trainer) > 0 and calls == ["park", "unpark"]


def test_a_stop_file_ends_a_parked_fit(tmp_path):
    (tmp_path / "STOP").touch()
    assert gate([False], stop=tmp_path / "STOP").wait() == 0
    with pytest.raises(parking.Stopped):
        gate([True] * 9, stop=tmp_path / "STOP").wait()
