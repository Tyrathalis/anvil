"""The server's side of the wire client's proof (`scripts/v2_serve.py`; registry `O-096`), and the two things
the fork holds a copy of: the wire's schema and the catalogue's hash."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

import grpc
import pytest
import yaml

from anvil.v2 import contract as C
from anvil.v2 import serve, transport
from anvil.v2.pb import wire_pb2 as pb
from tests._v2_runs import write_frames
from tests.test_v2_serve import frame, records, server
from tests.test_v2_transport import Worker

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import b1_wire_report  # noqa: E402
import v2_serve_proof  # noqa: E402


def lines(recs: list[dict]) -> list[bytes]:
    return [(json.dumps(r) + "\n").encode() for r in recs]


def session(recs: list[dict]) -> tuple[bytes, list[tuple[int, bytes, int]], bytes, int]:
    """A frame as the fork's worker sends it: each record a line with its end, an ask at each of the model's."""
    ls = lines(recs)
    asks, at = [], 1
    for n, r in enumerate(recs):
        ret = next((x for x in recs[n + 1:] if x["k"] == "ret" and x["s"] == r.get("s")), None)
        if r["k"] == "dec" and ret is not None and ret["by"] == "model":
            asks.append((r["s"], b"".join(ls[at:n + 1]), at))
            at = n + 1
    return ls[0], asks, b"".join(ls[at:]), at


def until(what, seconds: float = 5.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.02)
    return False


def test_a_streams_games_are_closed_when_it_ends_and_its_workers_next_session_holds_none_of_them():
    srv = server()
    rpc, bridge, port = transport.start(srv)
    try:
        game, asks, _ = serve.session_of(frame(), "g")
        w = Worker(port)
        next(w.replies)
        w.send(game_open=pb.GameOpen(game_id="g", game_record=game))
        a = asks[0]
        assert w.ask(ask=pb.Ask(game_id="g", seq=a.seq, records=a.records, first=a.first)).answer.held > 1
        assert len(srv.games) == 1
        again = Worker(port)                    # the same worker's name, on another stream
        next(again.replies)
        again.send(game_open=pb.GameOpen(game_id="g", game_record=game))
        got = again.ask(ask=pb.Ask(game_id="g", seq=a.seq, records=a.records, first=a.first)).answer
        assert got.WhichOneof("answer") == "picks", "the new session's game is a new game"
        w.replies.cancel()
        assert until(lambda: bridge.abandoned == 1)
        assert len(srv.games) == 1, "the stream that ended took its own game and no other"
        again.close()
    finally:
        rpc.stop(0)
        bridge.stop()


def test_a_second_server_is_refused_a_port_that_is_taken():
    rpc, bridge, port = transport.start(server())
    try:
        with pytest.raises(OSError):
            transport.start(server(), f"127.0.0.1:{port}")
    finally:
        rpc.stop(0)
        bridge.stop()


def test_a_drain_reaches_every_worker():
    rpc, bridge, port = transport.start(server())
    try:
        w = Worker(port)
        next(w.replies)
        assert w.ask(ping=pb.Ping(nonce=1)).ping.nonce == 1
        bridge.drain("leaving")
        assert next(w.replies).drain.reason == "leaving"
        w.close()
    finally:
        rpc.stop(0)
        bridge.stop()


def test_a_replayed_run_gives_its_answers_again_and_counts_an_ask_that_is_not_its_bytes(tmp_path):
    recs = records()
    run = write_frames(tmp_path / "run", [recs])
    replay = v2_serve_proof.Replay(run)
    game, asks, rest, at = session(recs)
    assert asks, "the fixture holds asks the model answered"
    other = json.loads(game)
    other["fork_commit"], other["players"][0]["ckpt"] = "another", "another"
    replay.open("w/g0", (json.dumps(other) + "\n").encode())
    rets = {r["s"]: r for r in recs if r["k"] == "ret"}
    for seq, sent, first in asks:
        ans = replay.answer([serve.Ask("w/g0", seq, sent, first)])[0]
        want = rets[seq]
        assert ans.fault is None and (ans.picks, ans.number) == (want["ans"].get("picks"), want["ans"].get("num"))
        assert ans.logp == want["mdl"]["logp"] and ans.held == first + len(sent.splitlines())
    end = json.loads(rest.splitlines()[-1])
    end["ms"] = 123456                          # the wall time is the one thing of an end record a replay moves
    replay.close("w/g0", b"".join(rest.splitlines(keepends=True)[:-1]) + (json.dumps(end) + "\n").encode(), at)
    assert replay.stats == {"opened": 1, "answered": len(asks), "closed_the_same": 1}

    replay.open("w/g0", game)
    seq, sent, first = asks[0]
    assert replay.answer([serve.Ask("w/g0", seq, sent.replace(b"\n", b" \n", 1), first)])[0].fault == "record"
    assert replay.answer([serve.Ask("w/g0", *asks[1])])[0].fault == "record", "the game is read no further"
    assert replay.stats["ask_not_the_recorded_bytes"] == 1


def test_the_dump_is_the_frame_a_worker_sent(tmp_path):
    recs = records()
    replay = v2_serve_proof.Dumping(v2_serve_proof.Replay(write_frames(tmp_path / "run", [recs])), tmp_path / "dump")
    game, asks, rest, at = session(recs)
    replay.open("w#0/g0", game)
    for seq, sent, first in asks:
        replay.answer([serve.Ask("w#0/g0", seq, sent, first)])
    replay.close("w#0/g0", rest, at)
    assert (tmp_path / "dump" / "w_0-g0.jsonl").read_bytes() == b"".join(lines(recs))
    replay.open("w#1/g0", game)
    replay.answer([serve.Ask("w#1/g0", *asks[0])])
    replay.close("w#1/g0")                      # a stream's end, not a worker's close
    held = (tmp_path / "dump" / "w_1-g0.partial").read_bytes()
    assert held == game + asks[0][1] and b"".join(lines(recs)).startswith(held)


class Schedule(v2_serve_proof.Counted):
    """Every answer is replaced, by the kinds the test names in turn."""

    kinds: list[str] = []

    def _draw(self, ask, what):
        if what == "which":
            return 0.0
        table = v2_serve_proof.VOID_KINDS if what == "void" else v2_serve_proof.FAULT_KINDS
        return (table.index(self.kinds.pop(0)) + 0.5) / len(table)


def injected(kinds: list[str], void: bool) -> tuple[serve.Server, grpc.Server, Schedule, Worker, list[serve.Ask]]:
    Schedule.kinds = list(kinds)
    Schedule.fault_rate, Schedule.void_rate = (0.0, 1.0) if void else (1.0, 0.0)
    Schedule.other_fault_rate, Schedule.inner_fault_rate = Schedule.fault_rate, Schedule.fault_rate
    Schedule.inner_void_rate = Schedule.void_rate
    srv = server()
    rpc, bridge, port = transport.start(srv, bridge_class=Schedule, deadline_ms=200)
    assert isinstance(bridge, Schedule)
    game, asks, _ = serve.session_of(frame(), "g0")
    w = Worker(port)
    next(w.replies)
    w.send(game_open=pb.GameOpen(game_id="g0", game_record=game))
    return srv, rpc, bridge, w, asks


def test_an_injected_fault_is_sent_in_the_answers_place_and_counted_by_callback_and_reason():
    kinds: list[str] = [k for k in v2_serve_proof.FAULT_KINDS if k != "record"]
    srv, rpc, bridge, w, asks = injected(kinds + ["record"], void=False)
    try:
        decs = {r["s"]: r for r in records() if r["k"] == "dec"}
        want = []
        for kind, a in zip(kinds + ["record"], asks):
            got = w.ask(ask=pb.Ask(game_id="g0", seq=a.seq, records=a.records, first=a.first)).answer
            dec = decs[a.seq]
            if kind in serve.FAULTS:
                assert got.WhichOneof("answer") == "fault" and got.fault == transport.FAULT[kind]
                assert got.held == (a.first if kind == "record" else a.first + len(a.records.splitlines()))
                want.append((dec["cb"], kind))
                continue
            want.append((dec["cb"], "invalid_reply"))
            which = got.WhichOneof("answer")
            if kind == "invalid:unset":
                assert which is None
            elif kind == "invalid:kind":
                assert which == ("picks" if dec["form"] == "number" else "number")
            else:
                ans = {"num": got.number} if which == "number" else {"picks": list(got.picks.indices)}
                assert C.check_answer(dec, ans), f"{kind} made a reply the ask takes"
        assert len(want) == len(v2_serve_proof.FAULT_KINDS) <= len(asks)
        c = bridge.counters()
        assert len(c["games"]) == 1 and c["games"][0]["g"] == "g0" and c["games"][0]["void"] is None
        counted = sorted((f["cb"], f["why"]) for f in c["games"][0]["faults"] for _ in range(f["n"]))
        assert counted == sorted(want)
        w.close()
    finally:
        rpc.stop(0)
        bridge.stop()


def test_an_injected_record_fault_reads_the_game_no_further_and_its_close_gets_what_the_server_held():
    """Interface version 6, point 13: after the schedule's fault `record` the server holds the game as a real
    server does after its own, read no further, so the worker's close is answered with what the server held
    before that ask and the proof runs the real close."""
    srv, rpc, bridge, w, asks = injected(["record"], void=False)
    try:
        a, b = asks[0], asks[1]
        got = w.ask(ask=pb.Ask(game_id="g0", seq=a.seq, records=a.records, first=a.first)).answer
        assert got.fault == transport.FAULT["record"] and got.held == a.first
        (key, game), = srv.games.items()
        assert game.dead == "record" and game.held == a.first
        Schedule.fault_rate = Schedule.other_fault_rate = Schedule.inner_fault_rate = 0.0
        later = w.ask(ask=pb.Ask(game_id="g0", seq=b.seq, records=b.records, first=b.first)).answer
        assert later.fault == transport.FAULT["record"], "a later ask of the game is the server's own `record`"
        closed = w.ask(game_close=pb.GameClose(game_id="g0", records=b"", first=b.first + len(b.records.splitlines())))
        assert closed.closed.held == a.first, "the close is answered with what the server held"
    finally:
        rpc.stop(0)
        bridge.stop()


def test_the_dump_of_a_game_read_no_further_is_what_the_server_held(tmp_path, capsys):
    recs = records()
    run = write_frames(tmp_path / "run", [recs])
    dumping = v2_serve_proof.Dumping(v2_serve_proof.Replay(run), tmp_path / "dump")
    game, asks, rest, at = session(recs)
    dumping.open("w#0/g0", game)
    dumping.answer([serve.Ask("w#0/g0", *asks[0])])
    dumping.answer([serve.Ask("w#0/g0", *asks[1])])
    g = dumping.games["w#0/g0"]
    g.dead, g.held = "record", asks[1][2]           # as the schedule leaves it at the second ask's fault
    assert dumping.close("w#0/g0", rest, at) == asks[1][2]
    held = (tmp_path / "dump" / "w_0-g0.dead").read_bytes()
    assert held == game + asks[0][1] and not (tmp_path / "dump" / "w_0-g0.jsonl").exists()
    assert b1_wire_report.main_of(["received", str(run), str(tmp_path / "dump"), "--require"]) == 0
    assert "1 games it read no further" in capsys.readouterr().out
    (tmp_path / "dump" / "w_0-g0.dead").write_bytes(held[:-2] + b" \n")
    assert b1_wire_report.main_of(["received", str(run), str(tmp_path / "dump"), "--require"]) == 3
    capsys.readouterr()


@pytest.mark.parametrize("kind", v2_serve_proof.VOID_KINDS)
def test_an_injected_loss_is_one_a_worker_can_only_void_on(kind):
    srv, rpc, bridge, w, asks = injected([kind], void=True)
    try:
        a = asks[0]
        w.send(ask=pb.Ask(game_id="g0", seq=a.seq, records=a.records, first=a.first))
        if kind == "drop":
            with pytest.raises(grpc.RpcError):
                next(w.replies)
        elif kind in ("desync", "cursor"):
            got = next(w.replies).answer
            assert (got.seq, got.held) != (a.seq, a.first + len(a.records.splitlines()))
        else:
            started = time.monotonic()
            if kind == "late":
                assert next(w.replies).answer.seq == a.seq
                assert time.monotonic() - started > 0.2, "the answer came after the deadline the worker was told"
            else:
                time.sleep(0.4)
                assert w.ask(ping=pb.Ping(nonce=5)).ping.nonce == 5, "nothing was sent for the ask"
        assert bridge.counters()["games"][0]["void"] == f"{kind}@{a.seq}"
        if kind != "drop":
            w.close()
    finally:
        rpc.stop(0)
        bridge.stop()


def test_the_report_reads_two_runs_frames_and_the_servers_records(tmp_path, capsys):
    recs = records()
    a = write_frames(tmp_path / "a", [recs])
    moved = json.loads(json.dumps(recs))
    moved[0]["fork_commit"], moved[-1]["ms"] = "another", 5
    b = write_frames(tmp_path / "b", [moved])
    assert b1_wire_report.main_of(["frames", str(a), str(b), "--require"]) == 0
    ev = next(i for i, r in enumerate(moved) if r["k"] == "ev")
    del moved[ev]
    c = write_frames(tmp_path / "c", [moved])
    assert b1_wire_report.main_of(["frames", str(a), str(c), "--require"]) == 3
    assert b1_wire_report.main_of(["frames", str(a), str(c), "--require", "--same-play"]) == 0
    dump = tmp_path / "dump"
    dump.mkdir()
    (dump / "w_0-g0.jsonl").write_bytes(b"".join(lines(recs)))
    assert b1_wire_report.main_of(["received", str(a), str(dump), "--require"]) == 0
    (dump / "w_0-g0.jsonl").write_bytes(b"".join(lines(recs))[:-2] + b" \n")
    assert b1_wire_report.main_of(["received", str(a), str(dump), "--require"]) == 3
    capsys.readouterr()


def fork_dir() -> Path:
    return Path(os.environ.get("FORGE_DIR") or ROOT.parent / "forge")


def test_the_forks_copies_of_the_wire_and_of_the_catalogues_hash_are_the_contracts():
    """The fork cannot read Anvil's files when it is built, so it holds the wire's schema as a file and the
    catalogue's hash as a constant. A session opens only where both sides hold one catalogue."""
    frame_java = fork_dir() / "forge-ai/src/main/java/forge/ai/anvil/V2Frame.java"
    proto = fork_dir() / "forge-gui-desktop/src/main/proto/anvil_v2_wire.proto"
    if not frame_java.exists() or not proto.exists():
        pytest.skip("no fork checkout that holds the wire client")
    version = re.search(r"INTERFACE_VERSION = (\d+);", frame_java.read_text())
    if not version or int(version.group(1)) != C.INTERFACE_VERSION:
        # Between a version's Python and its pin the checkout of record is the earlier version's fork
        # (FORGE_DIR names the branch that holds this one).
        pytest.skip(f"the fork checkout is at interface version {version and version.group(1)}, not this one's")
    held = re.search(r'CATALOGUE_SHA256 = "([0-9a-f]{64})"', frame_java.read_text())
    assert held and held.group(1) == C.catalogue_sha256(), "the fork was built with another callbacks.yaml"
    assert hashlib.sha256(proto.read_bytes()).hexdigest() == hashlib.sha256(
        (C.HERE / "wire.proto").read_bytes()).hexdigest()


def _java_set(text: str, name: str) -> set[str]:
    m = re.search(name + r" = Set\.of\((.*?)\);", text, re.S)
    assert m, f"no {name} in V2Controller.java"
    return set(re.findall(r'"([^"]+)"', m.group(1)))


def test_the_forks_sets_of_callbacks_are_the_catalogues():
    """The fork counts a stock entry by the catalogue's row (`coverage:` for an unenumerated row, `other:` for no
    decision, `stock:` for the tripwire), from sets it holds as constants. The catalogue holds the rows, so the
    sets are read beside it (O-162; interface version 6, point 9). It runs on a fork of version 6 or later."""
    java = fork_dir() / "forge-ai/src/main/java/forge/ai/anvil/V2Controller.java"
    frame_java = fork_dir() / "forge-ai/src/main/java/forge/ai/anvil/V2Frame.java"
    if not java.exists() or not frame_java.exists():
        pytest.skip("no fork checkout that holds v2's controller")
    version = re.search(r"INTERFACE_VERSION = (\d+);", frame_java.read_text())
    if not version or int(version.group(1)) < 6:
        pytest.skip("the fork's sets are held to the catalogue from interface version 6")
    text = java.read_text()
    rows: dict[str, set[str]] = {}
    for sig, row in yaml.safe_load((C.HERE / "callbacks.yaml").read_text())["callbacks"].items():
        rows.setdefault(row["d"], set()).add(sig.split("(")[0])
    assert _java_set(text, "UNENUMERATED") == rows["unenumerated"]
    assert _java_set(text, "NO_DECISION") <= rows["lifecycle"] | rows["outside"] | rows["shown"]


def test_a_loaded_servers_hello_names_its_iteration_and_the_hash_of_its_manifest(tmp_path, monkeypatch):
    """A worker writes the checkpoint a seat was answered by from the hello. The server names a committed
    iteration by its run directory and its own, and by the hash of the manifest that holds every file's."""
    from anvil.v2 import encode, train
    from tests import test_v2_train as T

    r = T.recipe()
    state = train.Trainer(T.small_net(), r, T.corpus(r)).iterate(tmp_path / "fit-a")
    monkeypatch.setattr(encode.Tables, "load", classmethod(lambda cls, card, abil: T.tables()))
    srv = serve.load(state, "cpu")
    want = hashlib.sha256((state / train.MANIFEST).read_bytes()).hexdigest()
    assert (srv.checkpoint, srv.checkpoint_sha256) == ("fit-a/iter-0001", want)
    assert srv.limits.span == r.span and srv.greedy                       # the limits are the recipe's
    rpc, bridge, port = transport.start(srv)
    try:
        w = Worker(port)
        hello = next(w.replies).hello
        assert (hello.checkpoint, hello.checkpoint_sha256) == ("fit-a/iter-0001", want)
        w.close()
    finally:
        rpc.stop(0)
        bridge.stop()
    # a state whose files are not its manifest's is not served
    with open(state / "model.pt", "ab") as f:
        f.write(b"x")
    with pytest.raises(train.StateError):
        serve.load(state, "cpu")
    # a server of recorded answers holds no network: it names its run and gives no hash
    replay = v2_serve_proof.Replay(write_frames(tmp_path / "run", [records()]))
    assert replay.checkpoint == "replay:run" and replay.checkpoint_sha256 == ""


# --- the reads of the proof at interface version 5 ------------------------------------------------


def test_the_asks_read_counts_the_model_seats_asks_and_holds_the_tripwire(tmp_path, capsys):
    recs = records()
    run = write_frames(tmp_path / "run", [recs])
    need = "payManaCost:source,getCostDecisionMaker:,getCostDecisionMaker:CostSac*,chooseTargetsFor:target"
    assert b1_wire_report.main_of(["asks", str(run), "--need", need, "--require"]) == 0
    out = capsys.readouterr().out
    # a row a callback and step: asks, a game, then answered by the model, by nobody, by a fault
    row = next(ln.split() for ln in out.splitlines() if ln.strip().startswith("declareAttackers:defender"))
    assert row[1:6] == ["4", "4.00", "2", "0", "2"]
    assert "asks of payManaCost:source the model answered: 3" in out
    assert "whole_refused:declareAttackers(Player,Combat)" in out and "the games' pool: {'cf2ca6ba': 1}" in out
    # an ask the frames must hold and do not
    assert b1_wire_report.main_of(["asks", str(run), "--need", "chooseTargetsFor:divide", "--require"]) == 3
    # the tripwire: a callback the heuristic answered on v2's seat is a miss unless the bar names it
    recs[-1]["n"]["stock:chooseCardsPile(SpellAbility,CardCollectionView,CardCollectionView,String)"] = 2
    run = write_frames(tmp_path / "stock", [recs])
    assert b1_wire_report.main_of(["asks", str(run), "--require"]) == 3
    assert "NOT ALLOWED" in capsys.readouterr().out
    assert b1_wire_report.main_of(["asks", str(run), "--stock-allowed", "chooseCardsPile", "--require"]) == 0
    capsys.readouterr()


def test_an_open_ask_is_a_void_games_last_and_no_other(tmp_path, capsys):
    recs = records()
    whole = write_frames(tmp_path / "whole", [recs])
    ok = tmp_path / "ok.txt"
    ok.write_text("games 1\nno problem found\n")
    assert b1_wire_report.main_of(["open", str(whole), "--checker", str(ok), "--require"]) == 0
    found = tmp_path / "found.txt"
    found.write_text("games 1\nproblems: 2 of 1 kinds\n")
    assert b1_wire_report.main_of(["open", str(whole), "--checker", str(found), "--require"]) == 3
    # a void game ends on the ask it was lost in
    cut = next(i for i, r in enumerate(recs) if r["k"] == "ret" and r["s"] == 9)
    crash = {**recs[-1], "cause": "crash", "reason": "wire_void"}
    void = write_frames(tmp_path / "void", [recs[:cut] + [crash]])
    assert b1_wire_report.main_of(["open", str(void), "--require"]) == 0
    assert "the ask a void game was lost in': 1" in capsys.readouterr().out
    # an ask with no answer in a game that is whole, and one before a void game's last
    hole = write_frames(tmp_path / "hole", [[r for r in recs if not (r["k"] == "ret" and r["s"] == 9)]])
    assert b1_wire_report.main_of(["open", str(hole), "--require"]) == 3
    early = write_frames(tmp_path / "early", [[r for r in recs[:cut] if not (r["k"] == "ret" and r["s"] == 3)] + [crash]])
    assert b1_wire_report.main_of(["open", str(early), "--require"]) == 3
    # a loop's cap falls inside the callback it counts, so that game too ends on an ask; no other cap does
    for reason, rc in (("loop:probe:chooseCardsForConvokeOrImprovise", 0), ("turns", 3)):
        capped = write_frames(tmp_path / reason[:4], [recs[:cut] + [{**recs[-1], "cause": "cap", "reason": reason}]])
        assert b1_wire_report.main_of(["open", str(capped), "--require"]) == rc
    capsys.readouterr()


def test_every_fault_the_fork_counts_has_a_row_stamped_fault(tmp_path, capsys):
    recs = records()
    run = write_frames(tmp_path / "run", [recs])
    served = {"games": [{"g": "g0", "void": None, "faults": recs[-1]["faults"]}]}
    counters = tmp_path / "counters.json"
    counters.write_text(json.dumps(served))
    assert b1_wire_report.main_of(["faults", str(run), str(counters), "--games", "1", "--require"]) == 0
    assert "rows stamped fault: 4, of them 1 that hold no answer" in capsys.readouterr().out
    # a fault whose row is gone is a miss, whatever the ask could hold of the stock answer
    less = [r for r in recs if not (r["k"] == "ret" and r["by"] == "fault" and r["s"] == 12)]
    less[-1]["n"]["unrepresented:confirmTrigger(WrappedAbility)"] = 1
    run = write_frames(tmp_path / "less", [less])
    assert b1_wire_report.main_of(["faults", str(run), str(counters), "--games", "1", "--require"]) == 3
    assert "1 faults, 0 of them with no row, and 0 rows stamped with them" in capsys.readouterr().out
    # a fault `record` the fork counts as rowless (an ask the frame cannot hold) needs no row; uncounted, it does
    cb = "orderMoveToZoneList(CardCollectionView,ZoneType,SpellAbility)"
    held = json.loads(json.dumps(recs))
    held[-1]["faults"].append({"cb": cb, "why": "record", "n": 1})
    held[-1]["n"]["rowless:" + cb] = 1
    run = write_frames(tmp_path / "held", [held])
    assert b1_wire_report.main_of(["faults", str(run), str(counters), "--games", "1", "--require"]) == 0
    del held[-1]["n"]["rowless:" + cb]
    run = write_frames(tmp_path / "unheld", [held])
    assert b1_wire_report.main_of(["faults", str(run), str(counters), "--games", "1", "--require"]) == 3
    assert "1 faults, 0 of them with no row, and 0 rows stamped with them" in capsys.readouterr().out
    # a row stamped with a reason the fork does not count is a miss too
    more = json.loads(json.dumps(recs))
    row = next(r for r in more if r["k"] == "ret" and r["by"] == "fault")
    row["why"] = "memory"
    run = write_frames(tmp_path / "more", [more])
    assert b1_wire_report.main_of(["faults", str(run), str(counters), "--games", "1", "--require"]) == 3
    assert "rows stamped with a fault the fork does not count" in capsys.readouterr().out


def test_two_runs_games_are_the_same_in_every_byte_but_wall_time(tmp_path, capsys):
    recs = records()
    a = write_frames(tmp_path / "a", [recs])
    timed = json.loads(json.dumps(recs))
    timed[-1]["ms"] = 99
    b = write_frames(tmp_path / "b", [timed])
    assert b1_wire_report.main_of(["frames", str(a), str(b), "--wall-time-only", "--require"]) == 0
    # the game record is compared whole: another network's name is another game record
    timed[0]["players"][0]["ckpt"] = "another"
    c = write_frames(tmp_path / "c", [timed])
    assert b1_wire_report.main_of(["frames", str(a), str(c), "--require"]) == 0
    assert b1_wire_report.main_of(["frames", str(a), str(c), "--wall-time-only", "--require"]) == 3
    capsys.readouterr()


def test_the_fit_read_says_which_tasks_a_state_serves(tmp_path, capsys):
    state = tmp_path / "iter-0001"
    state.mkdir()
    (state / "state.json").write_text(json.dumps({"fit": {
        "pay": {"decisions": 9, "served": True}, "cost": {"decisions": 0, "served": False}}}))
    assert b1_wire_report.main_of(["fit", str(state), "--serves", "pay", "--require"]) == 0
    assert b1_wire_report.main_of(["fit", str(state), "--serves", "pay,cost,target", "--require"]) == 3
    assert "not served: ['cost', 'target']" in capsys.readouterr().out


def test_an_injection_is_counted_at_an_ask_the_model_answers(tmp_path):
    """The undo point's proof counts where its injections landed. A place is an ask the model answers when
    the catalogue asks its callback and the heuristic answered none of that callback on v2's seat."""
    import collections

    import b1_ctl_proof_report as ctl

    pay = "payManaCost(ManaCost,CostPartMana,SpellAbility,String,ManaConversionMatrix,boolean)"
    cost = "getCostDecisionMaker(Player,SpellAbility,boolean,String)"
    target = "chooseTargetsFor(SpellAbility)"
    at = collections.Counter({f"throw {pay}": 5, f"cancel {cost}": 2, f"throw {target}": 3, "throw cost:CostTap()": 7,
                              "depth 2": 9, f"end through {pay}": 4, f"stood after cancel {cost}": 1,
                              f"after {cost}": 6, f"after {target}": 2, f"cancel after {cost}": 4,
                              f"no ask before throw {cost}": 1, "landed at the action's end": 8})
    mine, mixed, landed = ctl.at_model_asks(at, collections.Counter())
    assert mine == {pay: 5, cost: 2, target: 3} and not mixed
    # where a refusal planned at the seat's own landed (interface version 6, point 13), by the callback of the
    # ask it followed: a throw once the game had gone on, a cancel at the step's end, and apart from both the
    # refusals at a step that put no ask (tests/test_b1_ctl_proof_report.py holds the bar read from these)
    assert landed == {"throw": {cost: 6, target: 2}, "cancel": {cost: 4}, "none": {cost: 1}}
    mine, mixed, landed = ctl.at_model_asks(at, collections.Counter({target: 11}))
    assert mine == {pay: 5, cost: 2} and mixed == {target: 3} and landed["throw"] == {cost: 6}
    recs = records()
    recs[-1]["n"][f"stock:{target}"] = 4
    stock, frames_read = ctl.stock_counts(write_frames(tmp_path / "run", [recs, [{**recs[0], "g": 1}] + recs[1:]]))
    assert stock == {target: 8} and frames_read == 2
