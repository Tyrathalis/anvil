"""The read of what a refusal closes fails where the bar of interface version 6 is missed (registry O-181)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import b1_wire_report  # noqa: E402

PLAY = {"id": {"ak": "00a3ad7ff2cf1f35", "e": 9}}


def attempt(n: int, closed: str | None = None, num: int | None = None, end: str = "undo") -> list[dict[str, Any]]:
    """An action of the seat: the option, a number ask that carries what earlier attempts tried, and its end."""
    mark: dict[str, Any] = {"k": "mark", "m": end, "act": n, "p": 0, "s": 2 * n + 1}
    return [
        {"k": "dec", "s": 2 * n, "cb": "chooseSpellAbilityToPlay()", "form": "one", "act": n, "p": 0,
         "opts": [{"id": {"lit": "pass"}}, PLAY]},
        {"k": "ret", "s": 2 * n, "by": "model", "ans": {"picks": [1]}},
        {"k": "dec", "s": 2 * n + 1, "cb": "announceRequirements()", "form": "number", "act": n, "p": 0,
         **({"out": list(range(n))} if n else {})},
        {"k": "ret", "s": 2 * n + 1, "by": "model", "ans": {"num": n if num is None else num}},
        {**mark, "closed": closed} if closed else mark]


def read(tmp: Path, *parts: list[dict[str, Any]]) -> int:
    worker = tmp / "workers" / "inv-0001"
    worker.mkdir(parents=True)
    raw = "\n".join(json.dumps(r) for p in parts for r in p).encode()
    blob = zstandard.ZstdCompressor().compress(raw)
    (worker / "v2.zst").write_bytes(blob)
    (worker / "v2.idx.jsonl").write_text(json.dumps({"g": 0, "off": 0, "clen": len(blob), "rlen": len(raw)}) + "\n")
    return b1_wire_report.main_of(["closures", str(tmp), "--require"])


def test_a_whole_closure_at_the_third_refusal_passes(tmp_path: Path) -> None:
    assert read(tmp_path, attempt(0), attempt(1), attempt(2, "whole")) == 0


def test_a_whole_closure_before_the_third_refusal_fails(tmp_path: Path) -> None:
    assert read(tmp_path, attempt(0), attempt(1, "whole")) == 3


def test_an_action_that_stood_starts_the_count_again(tmp_path: Path) -> None:
    assert read(tmp_path, attempt(0), attempt(1, end="commit"), attempt(2, "whole")) == 3


def test_a_fourth_refusal_of_one_option_fails(tmp_path: Path) -> None:
    assert read(tmp_path, attempt(0), attempt(1), attempt(2, "whole"), attempt(3)) == 3


def test_an_excluded_answer_that_is_given_fails(tmp_path: Path) -> None:
    assert read(tmp_path, attempt(0), attempt(1), attempt(2, "whole", num=1)) == 3
