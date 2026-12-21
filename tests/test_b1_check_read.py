"""The audit's report fails where the bar of 12-21 is missed (registry O-201).

The deeper audit of 12-21 ended PASSED over three `JUDGE_UNSOUND` lines, because the report read no count of the
judge's. Each test writes a run of one or two games whose end record carries the counters and reads it back.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import b1_check_read  # noqa: E402


def write_run(run: Path, games: list[tuple[int, list[dict[str, Any]]]]) -> None:
    worker = run / "workers" / "inv-0001"
    worker.mkdir(parents=True)
    rows = []
    with (worker / "v2.zst").open("wb") as f:
        for g, recs in games:
            raw = "\n".join(json.dumps(r) for r in recs).encode()
            blob = zstandard.ZstdCompressor().compress(raw)
            rows.append(json.dumps({"g": g, "off": f.tell(), "clen": len(blob), "rlen": len(raw)}))
            f.write(blob)
    (worker / "v2.idx.jsonl").write_text("\n".join(rows) + "\n")


def end(**n: int) -> dict[str, Any]:
    return {"k": "end", "cause": "win", "n": {"asks": 10, "forced": 2, **n}}


def read(run: Path) -> int:
    return b1_check_read.cmd_sum(argparse.Namespace(runs=[str(run)], require=True))


SOUND = {"audit:open>stood": 3, "audit:pay:count>pay": 5, "audit_asks": 4, "judge:pay:count>refused": 5,
         "judge:open>stood": 3, "judge_plays": 40, "cut_tried:pay_source": 2}


def test_a_sound_audit_passes(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(**SOUND)])])
    assert read(tmp_path) == 0


@pytest.mark.parametrize("extra", [
    {"judge:open>cut:pay_source": 1, "judge_unsound": 1},      # a cut answer that stood
    {"judge:pay:count>stood": 1, "judge_unsound": 1},          # a closed option the judge paid
    {"judge:open>threw": 1},                                   # a judged play that threw
    {"audit:open>threw": 1},                                   # a trial of the heuristic's that threw
    {"audit:pay:count>stood": 1},                              # a closed option the heuristic paid
    {"payable_no": 2, "payable_no:heuristic_yes": 1},          # a yes removed off priority that could be paid
])
def test_the_report_fails_on_each_line_of_the_bar(tmp_path: Path, extra: dict[str, int]) -> None:
    write_run(tmp_path, [(0, [end(**SOUND, **extra)])])
    assert read(tmp_path) == 3


def test_a_judged_play_that_stopped_is_reported_and_does_not_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_run(tmp_path, [(0, [end(**SOUND, **{"judge:open>stop": 2, "payable_no": 4})])])
    assert read(tmp_path) == 0
    out = capsys.readouterr().out
    assert "stopped 2" in out
    assert "       0  delve" in out      # a kind of cut no judged play tried is printed at 0


def test_a_game_with_no_end_record_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(**SOUND)]), (1, [{"k": "dec", "s": 1}])])
    assert read(tmp_path) == 3


def test_a_game_index_written_twice_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(**SOUND)]), (0, [end(**SOUND)])])
    assert read(tmp_path) == 3
