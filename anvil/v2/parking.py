"""A fit that leaves the GPU to another program and comes back to the same step.

A fit of the first rung holds the card for hours. `Gate` watches it by the harness's own rule
(`anvil.bridge.harness.gpu_yield`) from a thread, since a look takes about a second. Between two steps the trainer
asks it (`Trainer.iterate`); while another program holds the card the network, its optimiser and their memory go to
the host (`Trainer.park`), and come back when it has been free for a while. Nothing is computed twice or lost, and
the steps are the ones an undisturbed fit takes.

**What counts** is a program that computes and holds 1 GB or keeps a fifth of the card busy, as for the harness, and
one that only draws and holds 2 GB, which is a game and neither the desktop nor a browser. The fit's own session never
counts.

A STOP file ends a parked fit at once, and its steps since the last state are taken again. One that is not parked
goes on to its next state, where the caller looks for the file.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from anvil.bridge.harness.gpu_yield import GpuYield

if TYPE_CHECKING:
    from anvil.v2.train import Trainer

SAMPLE_S, ON_S, OFF_S = 5.0, 5.0, 120.0
GRAPHICS_MB = 2048.0


class Stopped(Exception):
    """A STOP file was met while the fit was parked."""


class Gate:
    def __init__(self, stop: Path | None = None, watch: GpuYield | None = None,
                 sleep: Callable[[float], None] = time.sleep, thread: bool = True):
        self.watch = watch or GpuYield(on_s=ON_S, off_s=OFF_S, sample_s=SAMPLE_S, graphics_by_memory=True,
                                       graphics_mb=GRAPHICS_MB)
        self.stop, self._sleep, self._thread = stop, sleep, thread
        self.held = self.watch.poll()
        if thread:
            threading.Thread(target=self._look, daemon=True, name="gpu gate").start()

    def _look(self) -> None:
        while True:
            self._sleep(self.watch.sample_s)
            self.held = self.watch.poll()

    def wait(self, trainer: "Trainer | None" = None) -> float:
        """Return at once while the card is free; else park the trainer until it is. The seconds waited."""
        if not self.held:
            return 0.0
        start = time.monotonic()
        if trainer is not None:
            trainer.park()
        print(f"[gate] the GPU is held by {self.watch.describe()}: the fit is parked", flush=True)
        while self.held:
            if self.stop is not None and self.stop.exists():
                raise Stopped(f"{self.stop} is there")
            _heartbeat()
            self._sleep(self.watch.sample_s)
            if not self._thread:
                self.held = self.watch.poll()
        if trainer is not None:
            trainer.unpark()
        waited = time.monotonic() - start
        print(f"[gate] the GPU is free again after {waited:.0f} s: the fit goes on", flush=True)
        return waited


def _heartbeat() -> None:
    """A parked fit writes nothing; this tells the run's supervisor that it is not stalled."""
    from anvil.runs import heartbeat

    heartbeat("gpu wait: the fit is parked")


__all__ = ["Gate", "Stopped"]
