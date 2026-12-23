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


def end(n: dict[str, int] | None = None, cause: str = "win", reason: str | None = None) -> dict[str, Any]:
    return {"k": "end", "cause": cause, "reason": reason, "n": {"asks": 10, "forced": 2, **(n or {})}}


def read(run: Path, games: int = 0, judged: bool = False) -> int:
    return b1_check_read.cmd_sum(argparse.Namespace(runs=[str(run)], require=True, games=games, judged=judged))


SOUND = {"audit:open>stood": 3, "audit:pay:count>pay": 5, "audit_asks": 4, "judge:pay:count>refused": 5,
         "judge:open>stood": 3, "judge_plays": 40, "cut_tried:pay_source": 2}


def test_a_sound_audit_passes(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(SOUND)])])
    assert read(tmp_path) == 0


def test_a_play_that_stands_past_a_truncation_is_reported_and_no_fault(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_run(tmp_path, [(0, [end({**SOUND, "judge:closed_whole>stood": 2, "judge:closed_whole>refused": 1})])])
    assert read(tmp_path) == 0
    assert "closed as whole after a refusal and judged: 3; a judged play stood in 2" in capsys.readouterr().out


@pytest.mark.parametrize("extra", [
    {"judge:open>cut:pay_source": 1, "judge_unsound": 1},      # a cut answer that stood
    {"judge:pay:count>stood": 1, "judge_unsound": 1},          # a closed option the judge paid
    {"judge:closed_exhausted>stood": 1, "judge_unsound": 1},   # a closure after a refusal that a play pays
    {"judge:open>threw": 1},                                   # a judged play that threw
    {"audit:open>threw": 1},                                   # a trial of the heuristic's that threw
    {"audit:pay:count>stood": 1},                              # a closed option the heuristic paid
    {"payable_no": 2, "payable_no:heuristic_yes": 1},          # a yes removed off priority that could be paid
])
def test_the_report_fails_on_each_line_of_the_bar(tmp_path: Path, extra: dict[str, int]) -> None:
    write_run(tmp_path, [(0, [end({**SOUND, **extra})])])
    assert read(tmp_path) == 3


def test_a_judged_play_that_stopped_is_reported_and_does_not_fail(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_run(tmp_path, [(0, [end({**SOUND, "judge:open>stop": 2, "payable_no": 4})])])
    assert read(tmp_path) == 0
    out = capsys.readouterr().out
    assert "stopped 2" in out
    assert "       0  delve" in out      # a kind of cut no judged play tried is printed at 0


def test_a_game_with_no_end_record_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(SOUND)]), (1, [{"k": "dec", "s": 1}])])
    assert read(tmp_path) == 3


def test_a_game_index_written_twice_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(SOUND)]), (0, [end(SOUND)])])
    assert read(tmp_path) == 3


@pytest.mark.parametrize("reason", ["crash_or_hang", "no_outcome", "wire_void", "undo_void"])
def test_a_game_that_ended_in_a_crash_fails(tmp_path: Path, reason: str) -> None:
    write_run(tmp_path, [(0, [end(SOUND)]), (1, [end(SOUND, "crash", reason)])])
    assert read(tmp_path) == 3


def test_a_run_of_fewer_games_than_it_was_to_play_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end(SOUND)])])
    assert read(tmp_path, games=1) == 0
    assert read(tmp_path, games=2) == 3


def test_an_audit_arm_whose_judge_never_ran_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end({"audit:open>stood": 3, "audit_asks": 4})]), (1, [end()])])
    assert read(tmp_path) == 0
    assert read(tmp_path, judged=True) == 3


def test_a_play_the_wide_pass_alone_pays_fails(tmp_path: Path) -> None:
    write_run(tmp_path, [(0, [end({**SOUND, "judge:open>cut:wide_only": 1, "judge_unsound": 1})])])
    assert read(tmp_path) == 3


def test_the_rows_of_a_written_game_and_an_unwritten_one_name_a_loop_of_probes_alike(tmp_path: Path) -> None:
    """The frame's writer names a loop made only of probes apart, and the game is the same (the proof chain of
    12-22, game 98). A cap of another method still differs."""
    def run(name: str, cap: str | None) -> str:
        (tmp_path / name).mkdir()
        row = {"i": 0, "status": "draw", "turns": 28, "cap": cap, "ms": len(name)}
        (tmp_path / name / "games.jsonl").write_text(json.dumps(row) + "\n")
        return str(tmp_path / name)

    a = run("written", "loop:probe:chooseCardsForConvokeOrImprovise")
    for other, rc in (("loop:chooseCardsForConvokeOrImprovise", 0), ("loop:chooseNumber", 3), (None, 3)):
        assert b1_check_read.cmd_rows(argparse.Namespace(a=a, b=run(f"b{other}", other), games=1)) == rc
