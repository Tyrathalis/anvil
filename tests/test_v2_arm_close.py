"""A v2 arm's closeout packet (`scripts/v2_arm_close.py`; `O-093`).

The runs are written to disk as a worker writes frames and as the old bridge
writes rows, and the packet is held against figures worked out here by hand.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import arm_close_report as old  # noqa: E402
import project_map  # noqa: E402
import v2_arm_close as close  # noqa: E402

from tests import _v2_runs as R  # noqa: E402

DECKS = [("d1", "d2"), ("d3", "d4"), ("d5", "d6"), ("d7", "d8")]


def plan(n: int = 40) -> list[tuple[int, int, tuple[str, str], int]]:
    """A read's games: index, seed, decks in seat order and the model's seat."""
    return [(i, 1000 + i, DECKS[i % 4], i % 2) for i in range(n)]


def frames_run(repo: Path, name: str, wins: Mapping[int, bool | None], n: int = 40, fork: str = R.FORK,
               faults: frozenset[int] = frozenset(), skip: frozenset[int] = frozenset(),
               why: str = "memory") -> str:
    """Frames where the model wins game i when `wins[i]`, and the game has no
    end record when it is None."""
    games = []
    for i, seed, decks, seat in plan(n):
        if i in skip:
            continue
        recs = [R.header(i, seed, decks, seat, fork)]
        w = wins.get(i, False)
        if w is not None:
            f = [{"cb": "x()", "why": why, "n": 1}] if i in faults else []
            recs.append(R.end("win", seat if w else 1 - seat, faults=f))
        games.append(recs)
    R.write_frames(repo / "data/runs" / name, games)
    return f"data/runs/{name}"


def rows_run(repo: Path, name: str, wins: Mapping[int, bool | None], n: int = 40, **kw) -> list[str]:
    """The reference through the old bridge: one run a seat, as a read has."""
    out = []
    for s in (0, 1):
        rows = []
        for i, seed, decks, seat in plan(n):
            if seat != s:
                continue
            w = wins.get(i, False)
            rows.append(R.row(i, seed, decks, None, status="crash") if w is None
                        else R.row(i, seed, decks, seat if w else 1 - seat))
        R.write_rows(repo / "data/runs" / f"{name}-s{s}", rows, bridged=str(s), **kw)
        out.append(f"data/runs/{name}-s{s}")
    return out


def arm_file(repo: Path, reads_: list[dict], rules: list[dict] | None = None, **top) -> None:
    d = repo / "docs/data/arms"
    d.mkdir(parents=True, exist_ok=True)
    (d / "v2-test.yaml").write_text(yaml.safe_dump(
        {"arm": "v2-test", "adr": "ADR-0143", "verdict_ckpt": "v2/iter-0001", "reads": reads_,
         "rules": rules or [], **top}))


def spec(a, b=None, **kw) -> dict:
    base = {"id": "r1", "kind": "v2-paired" if b is not None else "v2-score", "ckpt": "v2/iter-0001",
            "ref": "big-run/iter-405", "opponent": "plain heuristic", "a": a,
            "expect": {"games": 40, "a_fork_commit": R.FORK, "pool": "cf2ca6ba"}}
    if b is not None:
        base["b"] = b
        base["expect"]["b_fork_commit"] = R.FORK
    return {**base, **kw}


def test_a_paired_read_against_an_old_bridge_reference(tmp_path):
    a_wins = {i: i % 4 != 3 for i in range(40)}            # 30 of 40
    b_wins = {i: i % 2 == 0 for i in range(40)}            # 20 of 40
    a = frames_run(tmp_path, "arm", a_wins)
    b = rows_run(tmp_path, "ref", b_wins)
    arm_file(tmp_path, [spec([a], b)],
             [{"id": "above", "source": "the plan", "read": "r1", "stat": "t", "min": 2, "then": "above"},
              {"id": "lost", "source": "the plan", "read": "r1", "stat": "lost_share", "min": 0.01, "then": "look"}])
    text, held, open_rules, records = close.close("v2-test", tmp_path, strict=True, today="2026-12-17")
    assert held == [] and open_rules == ["above"]
    (path, rec), = records
    assert path == tmp_path / "docs/data/reads/r1.json" and rec["date"] == "2026-12-17"
    diffs = [float(a_wins[i]) - float(b_wins[i]) for i in range(40)]
    mean = sum(diffs) / 40
    se = math.sqrt(sum((d - mean) ** 2 for d in diffs) / 39 / 40)
    assert rec["score"] == pytest.approx(0.75) and rec["n_scored"] == 40 and rec["paired_n"] == 40
    assert rec["paired_delta"] == pytest.approx(mean) and rec["paired_se"] == pytest.approx(se)
    assert rec["t"] == pytest.approx(mean / se) and rec["lost"] == 0 and rec["joined"] == 40
    assert rec["restated"]["delta"] == pytest.approx(mean) and rec["restated"]["counted_against"] == {}
    assert rec["kinds"]["win"] == 40 and rec["reference"]["kinds"]["win"] == 40
    assert rec["identity"]["a"] == rec["identity"]["b"] and rec["problems"] == []
    assert rec["rule_stats"]["delta_pp"] == pytest.approx(100 * mean) and "stats" not in rec
    assert rec["split"]["runs"] == 1 and rec["paired_split"]["n"] == 40
    assert "| `r1` | `v2/iter-0001` | `big-run/iter-405`, plain heuristic | 0.7500 ± " in text
    assert f"{100 * mean:+.2f} ± {100 * se:.2f}" in text and "**TRIGGERED**" in text and "**not triggered**" in text
    assert "variance of the paired difference, in points" in text and "Restated with every lost game" in text
    json.dumps(rec, allow_nan=False)
    # the project map prints the record as a scored read, not as a report
    (tmp_path / "docs/data/reads").mkdir(parents=True)
    path.write_text(json.dumps(rec))
    li = project_map.read_li(yaml.safe_load((tmp_path / "docs/data/arms/v2-test.yaml").read_text())["reads"][0], tmp_path)
    assert "0.7500 ± " in li and "paired +25.00 ± " in li
    # an unchanged record keeps its date
    _, _, _, again = close.close("v2-test", tmp_path, strict=True, today="2026-12-25")
    assert again[0][1]["date"] == "2026-12-17"


def test_a_verdict_that_holds_only_without_its_lost_games_is_caught_by_the_restated_rule(tmp_path):
    rng = random.Random(3)
    a_wins: dict[int, bool | None] = {i: rng.random() < 0.72 for i in range(40)}
    b_wins = {i: rng.random() < 0.50 for i in range(40)}
    for i in (1, 6, 11, 16, 21):                           # the arm's games that would have counted against it
        a_wins[i] = None
    a = frames_run(tmp_path, "arm", a_wins, faults=frozenset({2, 7}), skip=frozenset({30, 31}))
    b = rows_run(tmp_path, "ref", b_wins)
    arm_file(tmp_path, [spec([a], b, expect={"games": 38, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK, "pool": "cf2ca6ba"})],
             [{"id": "verdict", "source": "plan, done when 6", "read": "r1", "stat": "t", "min": 2, "then": "above"},
              {"id": "holds", "source": "plan, done when 6", "read": "r1", "stat": "t_restated", "max": 2,
               "then": "the verdict is invalid"}])
    text, held, open_rules, records = close.close("v2-test", tmp_path)
    rec = records[0][1]
    assert rec["voids"] == 5 and rec["faulted_games"] == 2 and rec["only_b"] == 2 and rec["unscored_in"]["a"] == 5
    assert rec["restated"]["counted_against"] == {"a_faulted": 2, "a_missing": 2, "a_unscored": 5}
    assert rec["restated"]["n"] == 40 and rec["paired_n"] == 33 and rec["lost"] == 7
    assert rec["t"] > 2 > rec["restated"]["t"]
    assert open_rules == ["verdict", "holds"] and text.count("**TRIGGERED**") == 2
    # the reference's 40 games are not the 38 expected of a fit
    _, held, _, _ = close.close("v2-test", tmp_path, strict=True)
    assert any("not the 38 expected" in h for h in held)


def test_two_fits_against_one_reference_give_the_split_a_run_source(tmp_path):
    b = rows_run(tmp_path, "ref", {i: i % 2 == 0 for i in range(40)})
    f1 = frames_run(tmp_path, "fit1", {i: i % 4 != 3 for i in range(40)})
    f2 = frames_run(tmp_path, "fit2", {i: i % 4 == 0 for i in range(40)})
    arm_file(tmp_path, [spec({"seed1": [f1], "seed2": [f2]}, b)])
    text, held, _, records = close.close("v2-test", tmp_path, strict=True)
    rec = records[0][1]
    assert held == [] and rec["fits"] == {"seed1": 40, "seed2": 40} and rec["shared_reference"] is True
    assert rec["by_fit"]["seed1"]["mean"] == pytest.approx(0.75) and rec["by_fit"]["seed2"]["mean"] == pytest.approx(0.25)
    assert rec["score"] == pytest.approx(0.5) and rec["n_scored"] == 80 and rec["paired_n"] == 80
    assert rec["split"]["runs"] == 2 and rec["split"]["components"]["run"] is not None
    assert rec["paired_split"]["seeds"] == 40 and rec["split"]["run_range95"][1] > 1000
    assert "By fit: `seed1` 0.7500" in text and "the run figure rests on 2 runs" in text
    assert "Every fit is paired with one reference" in text
    # a reference by fit names the fits of a
    arm_file(tmp_path, [spec({"seed1": [f1], "seed2": [f2]}, {"seed1": b})])
    with pytest.raises(SystemExit, match="b by fit names the fits of a"):
        close.close("v2-test", tmp_path)


def test_the_close_holds_a_handover_the_read_does_not_list(tmp_path):
    a = frames_run(tmp_path, "arm", {i: True for i in range(10)}, faults=frozenset({2, 7}), why="unfit")
    expect = {"games": 40, "a_fork_commit": R.FORK, "pool": "cf2ca6ba"}
    base = {"id": "r1", "kind": "v2-score", "ckpt": "v2/iter-0001", "ref": "the heuristic", "a": [a]}
    rec, held = close.read_one({**base, "expect": expect}, tmp_path)
    assert held == ["r1: side a handed ['x()'] to the heuristic, which `expect: handover` does not list"]
    assert rec is not None and rec["faulted_games"] == 0 and rec["handed_games"] == 2 and rec["handed"] == {"x()": 2}
    assert close.read_one({**base, "expect": {**expect, "handover": ["x()"]}}, tmp_path)[1] == []


def test_a_skipped_game_closes_only_when_declared_and_in_the_runs_own_file(tmp_path):
    wins = {i: i % 2 == 0 for i in range(40)}
    a = frames_run(tmp_path, "arm", wins)
    b = frames_run(tmp_path, "ref", wins, skip=frozenset({17}))
    expect = {"games": 40, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK, "pool": "cf2ca6ba"}

    def held(**kw) -> list[str]:
        return close.read_one(spec([a], [b], expect={**expect, **kw}), tmp_path)[1]

    assert any("holds 39 games" in h for h in held()) and any("1 keys are on side a alone" in h for h in held())
    assert any("says 1 of side b and its runs' skips.json hold 0" in h for h in held(skipped={"b": 1}))
    (tmp_path / b / "skips.json").write_text('{"indices": [17]}')
    assert held(skipped={"b": 1}) == []
    assert any("holds 39 games" in h for h in held()), "a skip that is not declared still holds"
    rec = close.read_one(spec([a], [b], expect={**expect, "skipped": {"b": 1}}), tmp_path)[0]
    assert rec is not None and rec["restated"]["counted_against"] == {"b_missing": 1}


def test_the_strict_close_holds_what_is_missing_unexpected_or_mixed(tmp_path):
    a = frames_run(tmp_path, "arm", {i: True for i in range(40)})
    other = frames_run(tmp_path, "arm-otherpin", {i: True for i in range(40)}, fork="08a27b571b")
    b = rows_run(tmp_path, "ref", {i: False for i in range(40)})

    def held_for(s: dict, **kw) -> list[str]:
        arm_file(tmp_path, [s], **kw)
        return close.close("v2-test", tmp_path, strict=True)[1]

    assert held_for(spec([a], b)) == []
    assert held_for(spec([a], b, expect={})) == ["r1: no expect block (the games a fit plays, the fork commits and the pool)"]
    assert held_for(spec(["data/runs/nowhere"], b)) == ["r1: MISSING (neither on file nor omitted)"]
    assert held_for({**spec([a], b), "omitted": ""}) == ["r1: omitted with no reason"]
    assert held_for({**spec([a], b), "omitted": "the gate did not pass"}) == []
    assert any("holds 40 games, not the 39 expected" in h for h in held_for(
        spec([a], b, expect={"games": 39, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK, "pool": "cf2ca6ba"})))
    assert held_for(spec([a], b, expect={"games": 40, "a_fork_commit": "08a27b571b", "b_fork_commit": R.FORK,
                                         "pool": "cf2ca6ba"})) == [
        f"r1: side a's fork commit is ['{R.FORK}'], not 08a27b571b"]
    assert held_for(spec([a], b, expect={"games": 40, "a_fork_commit": R.FORK, "pool": "cf2ca6ba"})) == [
        "r1: expect names the fork commit of each side of a paired read"]
    assert held_for(spec([a], b, expect={"a_fork_commit": R.FORK, "b_fork_commit": R.FORK, "pool": "cf2ca6ba"})) == [
        "r1: expect names the games a fit plays"]
    assert held_for(spec([a], b, expect={"games": 40, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK})) == [
        "r1: expect names the pool"]
    assert held_for(spec([a], b, expect={"games": 40, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK,
                                         "pool": "other"})) == [
        "r1: side a's pool is ['cf2ca6ba'], not other", "r1: side b's pool is ['cf2ca6ba'], not other"]
    mixed = held_for(spec({"x": [a], "y": [other]}, b))
    assert f"r1: side a was played on the fork commits ['{R.FORK}', '08a27b571b']" in mixed
    # a side with no game of the answerer's has no figure, and the close says so
    assert held_for(spec([a], answerer="nobody")) == ["r1: no scored game of the nobody seat on side a"]
    assert "NO FIGURE: no scored game of the nobody seat on side a" in close.close("v2-test", tmp_path)[0]
    # a score read needs no reference
    assert held_for(spec([a])) == []
    # the two sides on two pins is said in the packet whatever the expectation
    arm_file(tmp_path, [spec([other], b, expect={"games": 40, "a_fork_commit": "08a27b571b", "b_fork_commit": R.FORK,
                                                 "pool": "cf2ca6ba"})])
    text, held, _, _ = close.close("v2-test", tmp_path, strict=True)
    assert held == [] and "The two sides differ in fork_commit (['08a27b571b'] and ['04b0f0696d'])" in text


def test_each_close_script_refuses_the_others_kinds_and_a_file_it_cannot_read(tmp_path, monkeypatch):
    a = frames_run(tmp_path, "arm", {i: True for i in range(40)})
    arm_file(tmp_path, [spec([a])])
    monkeypatch.setattr(old, "REPO", tmp_path)
    with pytest.raises(SystemExit, match="kind is paired, h2h or report"):
        old.load_arm("v2-test")
    arm_file(tmp_path, [{**spec([a]), "kind": "paired"}])
    with pytest.raises(SystemExit, match="arm_close_report.py closes the others"):
        close.close("v2-test", tmp_path)
    for bad, msg in (({"unit": "pile"}, "unit is deck"), ({"colour": 1}, "unknown keys"),
                     ({"expect": {"jar": "x"}}, "unknown keys"), ({"b": ["x"]}, "names a and no b")):
        arm_file(tmp_path, [{**spec([a]), **bad}])
        with pytest.raises(SystemExit, match=msg):
            close.close("v2-test", tmp_path)
    arm_file(tmp_path, [spec([a])], [{"id": "x", "source": "s", "read": "r1", "stat": "t", "min": 2, "then": "t"}])
    with pytest.raises(SystemExit, match="stat is one of"):
        close.close("v2-test", tmp_path)
    arm_file(tmp_path, [spec([a]), spec([a])])
    with pytest.raises(SystemExit, match="used twice"):
        close.close("v2-test", tmp_path)


def test_a_rule_is_resolved_in_the_file_and_an_unread_one_holds_the_strict_close(tmp_path):
    a = frames_run(tmp_path, "arm", {i: i % 4 != 3 for i in range(40)})
    rules = [{"id": "floor", "source": "charter 6", "read": "r1", "stat": "score", "max": 0.8, "then": "stop"},
             {"id": "voids", "source": "ADR-0141", "read": "r2", "stat": "void_share", "min": 0.02, "then": "look"}]
    reads_ = [spec([a]), {**spec(["data/runs/later"]), "id": "r2"}]
    arm_file(tmp_path, reads_, rules)
    text, held, open_rules, _ = close.close("v2-test", tmp_path)
    assert open_rules == ["floor"] and "**NOT READ**" in text and "MISSING" in text
    assert close.close("v2-test", tmp_path, strict=True)[2] == ["floor", "voids"]
    arm_file(tmp_path, reads_, rules, resolutions=[{"rule": "floor", "action": "waived", "by": "the user",
                                                    "date": "2026-12-17", "note": "a test"}])
    text, _, open_rules, _ = close.close("v2-test", tmp_path)
    assert open_rules == [] and "**WAIVED**" in text


def test_the_script_publishes_a_record_and_a_packet_and_the_strict_close_publishes_nothing_it_holds(
        tmp_path, monkeypatch, capsys):
    a = frames_run(tmp_path, "arm", {i: i % 4 != 3 for i in range(40)})
    b = rows_run(tmp_path, "ref", {i: i % 2 == 0 for i in range(40)})
    monkeypatch.setattr(close, "REPO", tmp_path)
    arm_file(tmp_path, [spec([a], b, expect={})])
    monkeypatch.setattr(sys, "argv", ["v2_arm_close.py", "--arm", "v2-test", "--strict"])
    with pytest.raises(SystemExit) as e:
        close.main()
    assert e.value.code == 3 and "HELD: r1: no expect block" in capsys.readouterr().err
    assert not (tmp_path / "docs/data/reads").exists() and not (tmp_path / "docs/generated").exists()
    monkeypatch.setattr(sys, "argv", ["v2_arm_close.py", "--arm", "v2-test", "--dry-run"])
    close.main()
    assert "# Closeout packet: v2-test" in capsys.readouterr().out and not (tmp_path / "docs/data/reads").exists()
    arm_file(tmp_path, [spec([a], b)])
    monkeypatch.setattr(sys, "argv", ["v2_arm_close.py", "--arm", "v2-test", "--strict"])
    close.main()
    rec = json.loads((tmp_path / "docs/data/reads/r1.json").read_text())
    assert rec["generated_by"] == "scripts/v2_arm_close.py" and rec["paired_n"] == 40
    assert (tmp_path / "docs/generated/arms/v2-test.md").read_text() == capsys.readouterr().out


def test_the_strict_close_holds_sides_that_did_not_play_the_same_games(tmp_path):
    """The Opus review of 12-17, findings 4, 5, 8, 9 and 11. A reference on
    other seeds, a side with no pool stated, two formats and a read of one
    pair each closed clean, and the one-pair record broke the project map."""
    wins = {i: i % 2 == 0 for i in range(40)}
    a = frames_run(tmp_path, "arm", wins)
    b = frames_run(tmp_path, "ref", wins, skip=frozenset(range(30)))
    full = {"games": 40, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK, "pool": "cf2ca6ba"}

    def strict(s: dict):
        arm_file(tmp_path, [s])
        return close.close("v2-test", tmp_path, strict=True)

    text, held, _, records = strict(spec([a], [b], expect=full))
    assert any("30 keys are on side a alone and 0 on side b alone" in h for h in held)
    # one pair is no figure: nothing is written for the project map to print
    one = frames_run(tmp_path, "ref1", wins, skip=frozenset(range(1, 40)))
    text, held, _, records = strict(spec([a], [one], expect=full))
    assert records == [] and "NO FIGURE: 1 pair scored on both sides (the join held 1 keys)" in text
    assert any("did not play the same games" in h for h in held)
    lone = frames_run(tmp_path, "arm1", wins, skip=frozenset(range(1, 40)))
    text, held, _, records = strict(spec([lone], expect={"games": 1, "a_fork_commit": R.FORK, "pool": "cf2ca6ba"}))
    assert records == [] and held == ["r1: one scored game of the model seat on side a"]

    # a side that states no pool does not meet the expected one, and the manifest's pool is read where the header's is blank
    def bare(name: str, fmt: str = "Commander", manifest: dict | None = None) -> str:
        games = []
        for i, seed, decks, seat in plan(40):
            games.append([{**R.header(i, seed, decks, seat, pool=""), "fmt": fmt}, R.end("win", seat if wins[i] else 1 - seat)])
        run = R.write_frames(tmp_path / "data/runs" / name, games)
        if manifest is not None:
            (run / "run.json").write_text(json.dumps(manifest))
        return f"data/runs/{name}"

    ref = frames_run(tmp_path, "ref40", wins)
    text, held, _, _ = strict(spec([bare("nopool")], [ref], expect=full))
    assert held == ["r1: side a's pool is not stated by its frames or its manifest, not cf2ca6ba"]
    assert "The two sides differ in pool (not stated by its frames or its manifest and ['cf2ca6ba'])" in text
    text, held, _, _ = strict(spec([bare("manifest", manifest={"pool_version": "cf2ca6ba"})], [ref], expect=full))
    assert held == [] and "The two sides differ" not in text
    _, held, _, _ = strict(spec([bare("brawl", "Brawl", {"pool_version": "cf2ca6ba"})], [ref], expect=full))
    assert held == ["r1: side a's format is ['Brawl'] and side b's ['Commander']"]
    # a directory with nothing to read is missing, and an omitted read whose runs are on disk says so
    (tmp_path / "data/runs/hollow").mkdir()
    _, held, _, _ = strict(spec(["data/runs/hollow"], [ref], expect=full))
    assert held == ["r1: MISSING (neither on file nor omitted)"]
    text, held, _, _ = strict({**spec([a], [ref], expect=full), "omitted": "not run"})
    assert held == [] and "OMITTED: not run (its runs are on disk and were not read)" in text


def test_five_fits_on_one_reference_are_read_on_the_error_that_counts_the_reference_once(tmp_path):
    """Finding 1: the packet's error and every t take a key as one draw."""
    rng = random.Random(11)
    fits = {f"f{k}": [frames_run(tmp_path, f"fit{k}", {i: rng.random() < 0.6 for i in range(40)})] for k in range(5)}
    ref = frames_run(tmp_path, "ref", {i: rng.random() < 0.5 for i in range(40)})
    arm_file(tmp_path, [spec(fits, [ref], expect={"games": 40, "a_fork_commit": R.FORK, "b_fork_commit": R.FORK,
                                                  "pool": "cf2ca6ba"})])
    text, held, _, records = close.close("v2-test", tmp_path, strict=True)
    rec = records[0][1]
    assert held == [] and rec["paired_n"] == 200 and rec["shared_reference"]
    assert rec["paired_se"] > 1.3 * rec["paired_se_rows"]
    assert rec["t"] == pytest.approx(rec["paired_delta"] / rec["paired_se"])
    assert rec["restated"]["se"] == pytest.approx(rec["paired_se"]) and "it is short" in text


def test_a_mirror_is_the_heuristic_with_the_arms_deck_in_the_arms_seat(tmp_path):
    a = frames_run(tmp_path, "arm", {i: i % 4 != 3 for i in range(40)})                  # 30 of 40
    games = []
    for i, seed, decks, seat in plan():
        head = R.header(i, seed, decks, seat)
        head["players"] = [{**p, "ans": "stock", "ckpt": None} for p in head["players"]]
        games.append([head, R.end("win", 0)])                                           # seat 0 wins every game
    R.write_frames(tmp_path / "data/runs/mirror", games)
    arm_file(tmp_path, [spec([a], ["data/runs/mirror"], mirror=True, by_deck=True)])
    text, held, _, records = close.close("v2-test", tmp_path, strict=True)
    rec = records[0][1]
    assert not held and rec["paired_n"] == 40
    # the arm sits in seat 0 in the even games, and its mirror wins those and no other
    assert rec["paired_delta"] == pytest.approx(30 / 40 - 20 / 40)
    assert {d: f["n"] for d, f in rec["by_deck"].items()} == {"d1": 10, "d4": 10, "d5": 10, "d8": 10}
    assert rec["by_deck"]["d1"]["mean"] == 0 and "| d8 | 10 | +0.0" in text


def test_a_mirror_the_model_played_in_is_refused(tmp_path):
    a = frames_run(tmp_path, "arm", {})
    arm_file(tmp_path, [spec([a], [a], mirror=True)])
    with pytest.raises(ValueError, match="is no mirror"):
        close.close("v2-test", tmp_path)
