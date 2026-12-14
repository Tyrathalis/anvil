"""The lookahead pilot's generation matchups (scripts/lookahead_pairs.py): off the evaluation schedule,
disjoint between tranches, unordered-unique, and the files on disk equal to their rebuild and their hashes."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import lookahead_pairs as lp  # noqa: E402

DECKS = [f"d{i:02d}.dck" for i in range(12)]  # 66 unordered matchups


def test_the_draw_is_off_the_schedule_disjoint_and_unordered_unique():
    schedule = lp.unordered([("d00.dck", "d01.dck"), ("d03.dck", "d02.dck"), ("d02.dck", "d03.dck")])
    got = lp.draw(DECKS, schedule, tranches=(("a", 1), ("b", 2)), n=30)
    a, b = lp.unordered(got["a"]), lp.unordered(got["b"])
    assert len(got["a"]) == len(a) == 30 and len(got["b"]) == len(b) == 30
    assert not a & schedule and not b & schedule and not a & b
    assert all(x != y for x, y in got["a"] + got["b"])
    # the same seeds give the same rows; another seed does not
    assert lp.draw(DECKS, schedule, tranches=(("a", 1), ("b", 2)), n=30) == got
    assert lp.draw(DECKS, schedule, tranches=(("a", 3), ("b", 2)), n=30)["a"] != got["a"]
    # both orientations occur: the row's first deck is not the name-sorted one
    assert any(x > y for x, y in got["a"]) and any(x < y for x, y in got["a"])


def test_the_draw_refuses_too_few_matchups_and_a_repeated_deck():
    with pytest.raises(ValueError, match="left"):
        lp.draw(DECKS, set(), tranches=(("a", 1), ("b", 2)), n=40)
    with pytest.raises(ValueError, match="twice"):
        lp.draw([*DECKS, DECKS[0]], set(), n=1)


def test_the_files_on_disk_are_the_rebuild():
    out = REPO / lp.OUT_DIR
    rec = json.loads((out / "pairs.json").read_text())
    rows = {}
    for name, t in rec["tranches"].items():
        path = REPO / t["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == t["sha256"]
        rows[name] = lp.read_pairs(path)
        assert len(rows[name]) == t["pairs"] == len(lp.unordered(rows[name])) == 500
    assert not lp.unordered(rows["gen"]) & lp.unordered(rows["t2"])
    assert rec["schedule"] == lp.SCHEDULE
    sched = REPO / lp.SCHEDULE
    if not sched.exists() or not (REPO / "data/pool/CURRENT").exists():
        pytest.skip("the schedule or the pool manifest is not on disk")
    schedule = lp.unordered(lp.read_pairs(sched))
    assert len(lp.read_pairs(sched)) == 200 and len(schedule) == 195
    assert not lp.unordered(rows["gen"]) & schedule and not lp.unordered(rows["t2"]) & schedule
    files, record = lp.build(REPO)
    assert record == rec
    for n, text in files.items():
        assert (out / n).read_text() == text


def test_the_schedule_is_final_reads_default():
    src = (REPO / "scripts/final_read.py").read_text()
    assert f'"--pairs-file", default="{lp.SCHEDULE}"' in src
