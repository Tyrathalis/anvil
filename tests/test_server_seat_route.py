"""The head-to-head read's seat routing (`server --seat-ckpt`) and its
report (`scripts/h2h_read.py`).

An ask is answered by the checkpoint that sits at the asking seat, read
from the observation's `p`. An answer from the wrong checkpoint would be
silent, so an ask whose seat cannot be read is declined and counted, and
the driver refuses an arm that was not routed on both seats.
"""

import json
import sys
from pathlib import Path

import pytest

from anvil.bridge import server as srv
from anvil.bridge.server import DecisionServicer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import h2h_read  # noqa: E402


class _Backend:
    """Answers every ask with its own index, so the reply names the backend."""

    def __init__(self, index: int):
        self.index = index
        self.asked: list[int] = []
        self.counts: dict = {}

    def answer(self, req, header, game_seed=None, greedy=False, clock=None):
        self.asked.append(req.decision_seq)
        return srv.pb.DecisionResponse(decision_seq=req.decision_seq, index=self.index)

    def value(self, req, header):
        return srv.pb.DecisionResponse(decision_seq=req.decision_seq, value=self.index)


def _req(seq: int, obs: dict | None, tag: str = "mtg.priority"):
    return srv.pb.WorkerMsg(
        request=srv.pb.DecisionRequest(
            game_id="g1", decision_seq=seq, decision_tag=tag,
            observation=json.dumps(obs).encode() if obs is not None else b"",
        )
    )


def _session(sv: DecisionServicer, msgs: list) -> list:
    start = srv.pb.WorkerMsg(game_start=srv.pb.GameStart(game_id="g1", seed=7, header=b'{"g": 1}'))
    return [m.response for m in sv.Session(iter([start, *msgs]), None) if m.WhichOneof("msg") == "response"]


def test_each_seat_is_answered_by_its_own_checkpoint():
    main, other = _Backend(10), _Backend(11)
    sv = DecisionServicer("model", ["mtg.priority"], backend=main, seat_backends={1: other}, slow_ask_s=0)
    out = _session(sv, [_req(1, {"p": 0}), _req(2, {"p": 1}), _req(3, {"p": 1}), _req(4, {"p": 0})])
    assert [r.index for r in out] == [10, 11, 11, 10]
    assert main.asked == [1, 4] and other.asked == [2, 3]
    assert sv.seat_requests == {0: 2, 1: 2} and sv.seat_unrouted == 0


def test_swapping_the_seat_swaps_the_answers():
    main, other = _Backend(10), _Backend(11)
    sv = DecisionServicer("model", ["mtg.priority"], backend=main, seat_backends={0: other}, slow_ask_s=0)
    out = _session(sv, [_req(1, {"p": 0}), _req(2, {"p": 1})])
    assert [r.index for r in out] == [11, 10]


def test_an_ask_without_a_seat_is_declined_and_counted(capsys):
    main, other = _Backend(10), _Backend(11)
    sv = DecisionServicer("model", ["mtg.priority"], backend=main, seat_backends={1: other}, slow_ask_s=0)
    out = _session(sv, [_req(1, {"t": 3}), _req(2, {"p": "x"})])
    assert all(r.fallback for r in out)
    assert sv.seat_unrouted == 2 and main.asked == [] and other.asked == []
    assert "SEAT UNROUTED" in capsys.readouterr().out


def test_the_search_leaf_value_follows_the_seat():
    main, other = _Backend(10), _Backend(11)
    sv = DecisionServicer("model", [srv.VALUE_TAG], backend=main, seat_backends={1: other}, slow_ask_s=0)
    out = _session(sv, [_req(1, {"p": 1}, srv.VALUE_TAG), _req(2, {"p": 0}, srv.VALUE_TAG)])
    assert [r.value for r in out] == [11, 10]


def test_without_seat_checkpoints_the_observation_is_not_read():
    main = _Backend(10)
    sv = DecisionServicer("model", ["mtg.priority"], backend=main, slow_ask_s=0)
    out = _session(sv, [_req(1, {"t": 3}), _req(2, None)])
    assert [r.index for r in out] == [10, 10]
    assert not sv.seat_requests and sv.seat_unrouted == 0


def _game(i: int, winner_seat: int | None, status: str = "won") -> dict:
    winner = f"Anvil({winner_seat + 1})-dc-1" if winner_seat is not None else None
    return {"i": i, "status": status, "winner": winner}


def test_game_score_reads_the_seat_from_the_winner():
    assert h2h_read.game_score(_game(0, 0), a_seat=0) == 1.0
    assert h2h_read.game_score(_game(0, 0), a_seat=1) == 0.0
    assert h2h_read.game_score(_game(0, 1), a_seat=1) == 1.0
    assert h2h_read.game_score(_game(0, None, "draw"), a_seat=0) == 0.5
    assert h2h_read.game_score(_game(0, None, "crash:npe"), a_seat=0) is None
    with pytest.raises(ValueError):
        h2h_read.game_score({"i": 0, "status": "won", "winner": "Heur-x"}, a_seat=0)


def test_a_voided_game_scores_for_nobody_and_is_counted_apart_from_crashes():
    void = "yield_clock"
    assert h2h_read.game_score(_game(1, None, void), a_seat=0) is None
    rep = h2h_read.score({0: [_game(0, 0), _game(1, None, void), _game(2, None, "crash_err")],
                          1: [_game(0, 1), _game(1, None, void)]})
    assert (rep["a_wins"], rep["draws"], rep["crashes"], rep["yield_voided"], rep["games_scored"]) == (2, 0, 1, 2, 2)
    assert rep["a_score"] == 1.0


def test_score_pairs_the_two_seatings_of_one_seeded_game():
    # A wins every game from seat 0 and loses every game from seat 1: the
    # seat decides, the checkpoints are level, and the paired SE is zero
    arms = {0: [_game(i, 0) for i in range(4)], 1: [_game(i, 0) for i in range(4)]}
    rep = h2h_read.score(arms)
    assert rep["a_score"] == 0.5 and rep["se"] == 0.0
    assert rep["a_wins"] == 4 and rep["b_wins"] == 4 and rep["seat0_winrate_decisive"] == 1.0
    assert rep["a_score_by_a_seat"][0]["a_score"] == 1.0 and rep["a_score_by_a_seat"][1]["a_score"] == 0.0


def test_score_counts_a_win_for_a_from_either_seat_and_drops_crashes():
    arms = {
        0: [_game(0, 0), _game(1, 0), _game(2, None, "crash:npe")],
        1: [_game(0, 1), _game(1, 0), _game(2, 1)],
    }
    rep = h2h_read.score(arms)
    assert rep["a_wins"] == 4 and rep["b_wins"] == 1 and rep["crashes"] == 1
    assert rep["indices"] == 3 and rep["games_scored"] == 5
    assert rep["a_score"] == pytest.approx((1.0 + 0.5 + 1.0) / 3)


def test_check_routing_refuses_an_arm_that_was_not_routed():
    good = {"seat_requests": {"0": 5, "1": 6}, "seat_unrouted": 0, "seat1_greedy": 6}
    h2h_read.check_routing(good, seat_b=1)
    with pytest.raises(RuntimeError, match="both seats"):
        h2h_read.check_routing({**good, "seat_requests": {"0": 5}}, seat_b=1)
    with pytest.raises(RuntimeError, match="no readable seat"):
        h2h_read.check_routing({**good, "seat_unrouted": 2}, seat_b=1)
    with pytest.raises(RuntimeError, match="answered nothing"):
        h2h_read.check_routing({"seat_requests": {"0": 5, "1": 6}, "seat_unrouted": 0}, seat_b=1)


def test_merge_counts_adds_segments():
    merged = h2h_read.merge_counts(
        [
            {"seat_requests": {"0": 3, "1": 4}, "seat_unrouted": 0, "seat1_asks": 4},
            {"seat_requests": {"0": 5}, "seat_unrouted": 1, "seat1_asks": 2},
        ]
    )
    assert merged == {"seat_requests": {"0": 8, "1": 4}, "seat_unrouted": 1, "seat1_asks": 6}


def test_h2h_stop_then_same_command_resumes_into_the_same_dirs(tmp_path, monkeypatch, capsys):
    """A stopped read ends without a report or a traceback; the same command
    resumes its run dirs (no new ones) and scores with both segments' counts."""
    import anvil.training.selfplay as sp

    runs = tmp_path / "runs"
    (runs / "queues").mkdir(parents=True)
    monkeypatch.setattr(sp, "RUNS_DIR", runs)
    monkeypatch.setattr(h2h_read, "RUNS_DIR", runs)
    calls = {"launch": 0, "resume": 0, "servers": 0}
    games = 4

    def write_games(rd, indices, a_seat):
        inv = rd / "workers" / "inv-0"
        inv.mkdir(parents=True, exist_ok=True)
        with open(inv / "games.jsonl", "a") as f:
            for i in indices:
                f.write(json.dumps({"i": i, "status": "won", "winner": f"P ({a_seat + 1})", "turns": 9}) + "\n")
        # the harness's merged per-run file
        rows = (inv / "games.jsonl").read_text()
        (rd / "games.jsonl").write_text(rows)

    def fake_start(ckpt, port, log, sample, sched_flags, servers):
        calls["servers"] += 1
        return Path(sched_flags[sched_flags.index("--counts-out") + 1])

    def fake_stop(counts):
        b_seat = 1 if "-s0-" in counts.name else 0
        counts.write_text(json.dumps({"seat_requests": {"0": 2, "1": 2}, "seat_unrouted": 0, f"seat{b_seat}_asks": 2}))

    def fake_queue(group, slots, members):
        calls["launch"] += 1
        dirs = []
        for a_seat, (purpose, argv, _) in enumerate(members):
            rd = runs / f"{purpose}-20261130-00000{calls['launch']}"
            rd.mkdir()
            (rd / "run.json").write_text(
                json.dumps({"games": games, "start_index": 0, "seed_base": 7, "queue": {"group": group}})
            )
            write_games(rd, [0, 1], a_seat)  # stopped half way
            dirs.append(rd)
        (runs / "queues" / f"{group}.queue.json").write_text(json.dumps({"runs": [d.name for d in dirs]}))
        return dirs

    def fake_run(cmd):
        assert cmd[3] == "resume"
        calls["resume"] += 1
        for a_seat in (0, 1):
            write_games(sorted(runs.glob(f"tarm-s{a_seat}-*"))[-1], [2, 3], a_seat)

    monkeypatch.setattr(h2h_read, "_start_server", fake_start)
    monkeypatch.setattr(h2h_read, "_stop_server", fake_stop)
    monkeypatch.setattr(h2h_read, "launch_queue", fake_queue)
    monkeypatch.setattr(h2h_read, "_run", fake_run)
    argv = ["h2h_read.py", "--a", "A.pt", "--b", "B.pt", "--name", "t", "--games", str(games),
            "--seed-base", "7", "--pool-version", "pv"]
    monkeypatch.setattr(sys, "argv", argv)

    h2h_read.main()
    assert "paused with games to play" in capsys.readouterr().out
    assert not (runs / "t-h2h.json").exists()

    h2h_read.main()
    assert calls == {"launch": 1, "resume": 1, "servers": 4}
    assert len(list(runs.glob("tarm-s*-*"))) == 2
    rep = json.loads((runs / "t-h2h.json").read_text())
    assert rep["games_scored"] == 8 and rep["a_wins"] == 8
    assert (runs / "t-s0-server.counts.seg00.json").exists()

    # a third launch of the finished read scores again without playing
    h2h_read.main()
    assert calls == {"launch": 1, "resume": 1, "servers": 4}

    # another read under the same name starts afresh
    monkeypatch.setattr(sys, "argv", [*argv[:2], "C.pt", *argv[3:]])
    h2h_read.main()
    assert calls["launch"] == 2
    assert not (runs / "t-s0-server.counts.seg00.json").exists()
