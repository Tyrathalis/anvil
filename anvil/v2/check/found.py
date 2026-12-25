"""What a line of the bar finds over the games it reads."""

from __future__ import annotations

import collections
from typing import Any

Records = list[dict[str, Any]]
Counts = collections.Counter[Any]


class Found:
    """What one line found over the games read."""

    def __init__(self) -> None:
        self.bad: Counts = collections.Counter()
        self.where: dict[str, str] = {}
        self.counts: Counts = collections.Counter()
        self.table: Counts = collections.Counter()

    def note(self, kind: str, where: str) -> None:
        self.bad[kind] += 1
        self.where.setdefault(kind, where)

    def add(self, o: "Found") -> None:
        self.bad.update(o.bad)
        self.counts.update(o.counts)
        self.table.update(o.table)
        for k, v in o.where.items():
            self.where.setdefault(k, v)
