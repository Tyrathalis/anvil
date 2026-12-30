"""v2's loop: what it does next is read from the disk, and what it refuses."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from anvil.v2 import loop, train
from tests._v2_runs import frames, recipe, same_state, small_net, tables

R = recipe(source="outcome", batch=2)


class Toy(loop.Loop):
    """The loop with a small network and the fixture's games in place of the programs it starts."""

    calls: list[str]
    dies: str = ""

    def play(self, b, state, log):
        self.calls.append(f"play {b} by {state.name if state else 'start'}")
        if self.dies == f"play {b}":
            raise KeyboardInterrupt
        return [Path(f"games-{b}")]

    def fit(self, runs, log):
        self.calls.append(f"fit {runs[0]}")
        c = train.Corpus.from_frames(frames(teacher=False), tables(), R, ref={"run": runs[0].name})
        at = self.state()
        t = train.Trainer.load(at, c, net=small_net()) if at else train.Trainer(small_net(), R, c)
        t.iterate(self.paths.states)
        if self.dies == f"fit {runs[0].name[-1]}":
            raise KeyboardInterrupt

    def watch(self, state):
        return {"tasks": [{"task": "pay", "agreement": 0.9 if state is None else 0.7, "examples": 1000}]}


def toy(root: Path, dies: str = "", **kw) -> Toy:
    s = loop.Settings(**{**dict(name="t", start="s", read="r", seed_base=7, recipe=[], jar="j", fork="f", batch_games=8,
                                watch_store="held", max_kl=1e9), **kw})
    out = Toy(s, loop.Paths(root / "t", root / "runs"), say=lambda _: None)
    out.calls, out.dies = [], dies
    return out


def test_a_loop_plays_learns_and_goes_on_to_its_count_and_then_further(tmp_path):
    a = toy(tmp_path)
    a.run(16)
    assert a.calls == ["play 1 by start", "fit games-1", "play 2 by iter-0001", "fit games-2"]
    a.run(16)
    assert len(a.calls) == 4, "a loop that is whole does nothing"
    a.run(20)
    rows = a.rows()
    assert [(r["batch"], r["from"], r["state"], r["accepted"]) for r in rows] == [
        (1, 0, "iter-0001", True), (2, 1, "iter-0002", True), (3, 2, "iter-0003", True)]
    assert rows[0]["slipped"] == {"pay": [0.9, 0.7, 1000]} and rows[0]["heuristic"]["games"] == 6
    assert loop.line(rows[0]).startswith("batch 1 -> iter-0001")
    a.run(10**6, hours=0.0)
    assert len(a.rows()) == 3, "no batch begins when the hours are spent"


@pytest.mark.parametrize("dies", ["play 2", "fit 2"])
def test_a_loop_that_died_goes_on_to_the_same_states(tmp_path, dies):
    whole, cut = toy(tmp_path / "a"), toy(tmp_path / "b", dies)
    whole.run(24)
    with pytest.raises(KeyboardInterrupt):
        cut.run(24)
    again = toy(tmp_path / "b")
    again.run(24)
    assert again.calls[0] == ("play 2 by iter-0001" if dies == "play 2" else "play 3 by iter-0002"), "a written fit is not made again"
    for name in ("iter-0001", "iter-0002", "iter-0003"):
        assert same_state(whole.paths.states / name, cut.paths.states / name)
    drop = lambda rows: [{k: v for k, v in r.items() if k != "hours"} for r in rows]       # noqa: E731
    assert drop(again.rows()) == drop(whole.rows())


def test_a_refused_batch_leaves_the_state_and_two_in_a_row_end_the_loop(tmp_path):
    a = toy(tmp_path)
    a.run(8)
    a.s.max_kl = -1e9
    a.turn()
    assert a.state().name == "iter-0001" and [r["accepted"] for r in a.rows()] == [True, False]
    assert [p.name for p in (a.paths.root / "rejected").iterdir()] == ["0002-iter-0002"]
    with pytest.raises(loop.Stop, match="two batches") as e:
        a.turn()
    assert e.value.code == 1 and a.calls[-2:] == ["play 3 by iter-0001", "fit games-3"]


def test_a_loop_stops_for_its_file_and_refuses_other_settings(tmp_path):
    a = toy(tmp_path)
    a.stop_file.touch()
    with pytest.raises(loop.Stop) as e:
        a.run(8)
    assert e.value.code == 3 and not a.calls
    with pytest.raises(loop.Stop, match="other settings") as e:
        toy(tmp_path, seed_base=8)
    assert e.value.code == 2


def met(game: str, step: int, **kw) -> dict:
    return {"game": game, "seat": 0, "step": step, "against": "stock", "score": 1.0, "choices": 10, "drawn": 10, "undone": 1,
            "value": 0.6, "value_ce": 0.5, "kl": 0.0, "gain": 0.0, **kw}


def test_the_summary_counts_a_game_once_and_reads_the_move_at_the_end():
    rows = [met("a", 0, kl=9.0), met("b", 1, score=0.0, kl=9.0), met("c", 2, against="model", kl=9.0),
            met("c", 3, against="model", score=0.0, kl=0.02, gain=0.4)]
    got = loop.summary(rows, [{"nll": 6.0, "picks": 12.0}])
    assert got["heuristic"]["games"] == 2 and got["heuristic"]["score"][0] == 0.5
    assert got["self"]["games"] == 1 and got["self"]["score"] == [0.5, None]
    assert got["kl"] == pytest.approx(0.02) and got["undone"] == pytest.approx(0.1) and got["entropy"] == 0.5
    assert got["gain"][0] == pytest.approx(0.2)         # the second half's one game, its two seats' mean


def test_the_guards_read_the_first_batches_and_the_score_before():
    row = {"kl": 0.01, "entropy": 0.15, "undone": 0.02, "heuristic": {"score": [0.45, 0.03]}}
    before = [row] * 3
    assert loop.refusals(row, before, 0.06) == [] and loop.refusals({**row, "entropy": 0.01}, before[:2], 0.06) == []
    assert "moved" in loop.refusals({**row, "kl": 0.07}, [], 0.06)[0]
    assert "entropy" in loop.refusals({**row, "entropy": 0.07}, before, 0.06)[0]
    assert loop.refusals({**row, "undone": 0.5}, before, 0.06) == []      # it is printed and stops nothing (O-243)
    assert loop.collapsed(row, before) is None
    assert loop.collapsed({**row, "heuristic": {"score": [0.30, 0.03]}}, before) is not None
    assert loop.collapsed({**row, "heuristic": {"score": [0.30, 0.03]}}, before[:2]) is None


def test_a_task_slips_by_more_than_its_noise():
    def read(**agrees) -> dict:
        return {"tasks": [{"task": t, "agreement": a, "examples": n} for t, (a, n) in agrees.items()]}
    start = read(pay=(0.90, 1000), mode=(0.8, 20), attack=(0.9, 1000))
    assert loop.slipped(read(pay=(0.80, 1000), mode=(0.6, 20), attack=(0.87, 1000)), start) == {"pay": [0.9, 0.8, 1000]}


def test_a_server_is_awaited_and_a_held_port_is_refused(tmp_path):
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(loop.Stop, match="held"), loop.Server(["true"], tmp_path / "log", s.getsockname()[1]):
            pass
        port = s.getsockname()[1]
    up = [sys.executable, "-u", "-c", "import time; print('v2 server on x'); time.sleep(60)"]
    with loop.Server(up, tmp_path / "log", port) as srv:
        assert srv.proc.poll() is None
    assert srv.proc.poll() is not None
    with pytest.raises(loop.Stop, match="did not come up"), loop.Server([sys.executable, "-c", ""], tmp_path / "log", port):
        pass


def test_a_batch_is_one_group_on_its_own_stretch_of_the_seeds(tmp_path, monkeypatch):
    a = toy(tmp_path, batch_games=480)
    said: list = []

    def call(cmd, log, env, refused=()):
        said.append(cmd)
        spec = json.loads(Path(cmd[-1]).read_text())
        names = [m["argv"][m["argv"].index("--purpose") + 1] + "-20290101-000000" for m in spec["members"]]
        for n in names:
            (a.paths.runs / n).mkdir(parents=True)
            (a.paths.runs / n / "summary.json").write_text("{}")
        (a.paths.runs / "queues").mkdir()
        (a.paths.runs / "queues" / f"{spec['group']}.queue.json").write_text(json.dumps({"runs": names}))
        said.append(spec)

    class Quiet:
        def __enter__(self): return self
        def __exit__(self, *_): pass

    monkeypatch.setattr(a, "call", call)
    monkeypatch.setattr(a, "server", lambda state, log: Quiet())
    runs = loop.Loop.play(a, 3, None, a.paths.batch(3))
    arg = lambda m, k: m["argv"][m["argv"].index(k) + 1] if k in m["argv"] else None      # noqa: E731
    assert [(arg(m, "--games"), arg(m, "--start-index"), arg(m, "--bridge-seats")) for m in said[1]["members"]] == [
        ("240", "960", None), ("120", "1200", "0"), ("120", "1320", "1")]
    assert loop.Loop.play(a, 3, None, a.paths.batch(3)) == runs and len(said) == 2, "games that are whole are not played again"


def test_a_loop_names_its_pool_and_one_registered_before_that_goes_on(tmp_path):
    a = toy(tmp_path)
    said = a.paths.root / "loop.json"
    was = json.loads(said.read_text())
    assert was.pop("pool") == "dc"
    said.write_text(json.dumps(was))
    toy(tmp_path)
    with pytest.raises(loop.Stop, match="pool"):
        toy(tmp_path, pool="precon")
    with pytest.raises(ValueError, match="no pool"):
        toy(tmp_path / "other", pool="modern")


def test_the_trainer_is_given_the_tables_of_the_network_the_loop_starts_from(tmp_path):
    (tmp_path / "start").mkdir()
    (tmp_path / "start/state.json").write_text(json.dumps({"net": {"card_stem": "c", "abil_stem": "a"}}))
    a = toy(tmp_path, start=str(tmp_path / "start"))
    said: list[list[str]] = []
    a.call = lambda cmd, *_, **__: said.append(list(cmd))
    loop.Loop.fit(a, [tmp_path], tmp_path)
    at = said[0].index("--cards")
    assert said[0][at:at + 4] == ["--cards", "c", "--abilities", "a"]
