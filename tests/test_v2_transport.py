"""The gRPC transport of v2's server: a worker's session over a real channel."""

from __future__ import annotations

import hashlib
import queue

import grpc
import pytest

from anvil.v2 import contract as C
from anvil.v2 import pb as stubs
from anvil.v2 import serve, transport
from anvil.v2.pb import wire_pb2 as pb
from anvil.v2.pb import wire_pb2_grpc as pb_grpc
from tests.test_v2_serve import frame, play, server


def test_the_stubs_are_generated_from_the_contracts_wire():
    proto = (C.HERE / "wire.proto").read_bytes()
    assert hashlib.sha256(proto).hexdigest() == stubs.PROTO_SHA256, "regenerate anvil/v2/pb (its docstring says how)"
    assert set(transport.FAULT) == set(serve.FAULTS)
    assert {pb.FaultReason.Name(v).lower() for v in transport.FAULT.values()} == set(serve.FAULTS)


class Worker:
    """A worker's side of one session."""

    def __init__(self, port: int, **hello):
        self.channel = grpc.insecure_channel(f"127.0.0.1:{port}")
        self.out: queue.Queue = queue.Queue()
        self.replies = pb_grpc.SeatBridgeStub(self.channel).Session(iter(self.out.get, None))
        base = dict(interface_version=C.INTERFACE_VERSION, store_schema=C.STORE_SCHEMA, worker_id="w0",
                    fork_commit="x", catalogue_sha256=C.catalogue_sha256())
        self.send(hello=pb.WorkerHello(**{**base, **hello}))

    def send(self, **msg) -> None:
        self.out.put(pb.WorkerMsg(**msg))

    def ask(self, **msg) -> pb.ServerMsg:
        self.send(**msg)
        return next(self.replies)

    def close(self) -> None:
        self.out.put(None)
        self.channel.close()


@pytest.fixture
def served():
    srv = server()
    rpc, bridge, port = transport.start(srv)
    yield srv, port
    rpc.stop(0)
    bridge.stop()


def test_a_workers_session_gets_the_answers_the_server_gives(served):
    srv, port = served
    fr = frame()
    want = play(server(), fr)
    game, asks, rest = serve.session_of(fr, "g7")
    w = Worker(port)
    hello = next(w.replies)
    assert hello.hello.interface_version == C.INTERFACE_VERSION
    assert hello.hello.catalogue_sha256 == C.catalogue_sha256()
    assert (hello.hello.checkpoint, hello.hello.checkpoint_sha256) == (srv.checkpoint, srv.checkpoint_sha256)
    assert w.ask(ping=pb.Ping(nonce=41)).ping.nonce == 41
    w.send(game_open=pb.GameOpen(game_id="g7", game_record=game))
    for a, expected in zip(asks, want):
        got = w.ask(ask=pb.Ask(game_id="g7", seq=a.seq, records=a.records, first=a.first)).answer
        assert (got.game_id, got.seq, got.held) == ("g7", a.seq, expected.held)
        assert got.WhichOneof("answer") in ("picks", "number")
        if expected.picks is not None:
            assert list(got.picks.indices) == expected.picks
        else:
            assert got.number == expected.number
        assert list(got.sampling.logp) == pytest.approx(expected.logp, abs=1e-12)
        assert got.sampling.greedy and got.sampling.temperature == 1.0
    # Every close is answered with the count of the game's records the server holds.
    closed = w.ask(game_close=pb.GameClose(game_id="g7", records=rest, first=want[-1].held)).closed
    assert (closed.game_id, closed.held) == ("g7", want[-1].held + len(rest.splitlines()))
    assert closed.held == len(fr.records)
    again = w.ask(game_close=pb.GameClose(game_id="g7", records=rest, first=want[-1].held)).closed
    assert (again.game_id, again.held) == ("g7", 0)                   # a game the server does not hold
    failed = w.ask(eval=pb.Eval(game_id="g7", seq=0, want_value=True)).eval_reply
    assert failed.failed
    assert w.ask(ping=pb.Ping(nonce=1)).ping.nonce == 1               # the close was taken in its place
    assert not srv.games and sum(srv.answered.values()) == len(asks)
    w.close()


def test_a_fault_reaches_the_worker_as_its_reason(served):
    srv, port = served
    srv.fit.clear()
    fr = frame()
    game, asks, _ = serve.session_of(fr, "g")
    w = Worker(port)
    next(w.replies)
    w.send(game_open=pb.GameOpen(game_id="g", game_record=game))
    a = asks[0]
    got = w.ask(ask=pb.Ask(game_id="g", seq=a.seq, records=a.records, first=a.first)).answer
    assert got.WhichOneof("answer") == "fault" and got.fault == pb.UNFIT and not got.sampling.logp
    gap = w.ask(ask=pb.Ask(game_id="g", seq=asks[2].seq, records=asks[2].records, first=asks[2].first)).answer
    assert gap.fault == pb.RECORD
    w.close()


def test_two_workers_games_of_one_name_are_two_games(served):
    srv, port = served
    fr = frame()
    game, asks, _ = serve.session_of(fr, "g")
    a, b = Worker(port, worker_id="a"), Worker(port, worker_id="b")
    for w in (a, b):
        next(w.replies)
        w.send(game_open=pb.GameOpen(game_id="g", game_record=game))
    for w in (a, b):
        w.send(ask=pb.Ask(game_id="g", seq=asks[0].seq, records=asks[0].records, first=asks[0].first))
    first = [next(w.replies).answer for w in (a, b)]
    assert all(x.WhichOneof("answer") == "picks" for x in first)
    assert list(first[0].picks.indices) == list(first[1].picks.indices)
    assert sorted(k.split("#")[0] + "/" + k.split("/")[1] for k in srv.games) == ["a/g", "b/g"]
    a.close()
    b.close()


@pytest.mark.parametrize("hello", [{"interface_version": C.INTERFACE_VERSION + 1},
                                   {"catalogue_sha256": "0" * 64}, {"store_schema": 3}])
def test_a_worker_of_another_interface_is_told_and_its_session_ends(served, hello):
    _, port = served
    w = Worker(port, **hello)
    with pytest.raises(grpc.RpcError) as e:
        next(w.replies)
    assert e.value.code() == grpc.StatusCode.FAILED_PRECONDITION
    w.close()


def test_a_malformed_message_from_one_worker_stops_no_other_workers_serving(served):
    """The outside review of 12-17, finding 1: one line `7` ended the serving thread."""
    srv, port = served
    fr = frame()
    game, asks, _ = serve.session_of(fr, "g")
    bad, good = Worker(port, worker_id="bad"), Worker(port, worker_id="good")
    for w in (bad, good):
        next(w.replies)
    bad.send(game_open=pb.GameOpen(game_id="g", game_record=b"5"))
    bad.send(game_open=pb.GameOpen(game_id="h", game_record=game))
    assert bad.ask(ask=pb.Ask(game_id="g", seq=0, records=b"7", first=1)).answer.fault == pb.RECORD
    assert bad.ask(ask=pb.Ask(game_id="h", seq=asks[0].seq, records=b"7", first=1)).answer.fault == pb.RECORD
    bad.send(game_close=pb.GameClose(game_id="nope", records=b"\xff", first=9))
    good.send(game_open=pb.GameOpen(game_id="g", game_record=game))
    a = asks[0]
    got = good.ask(ask=pb.Ask(game_id="g", seq=a.seq, records=a.records, first=a.first)).answer
    assert got.WhichOneof("answer") == "picks"
    assert good.ask(ping=pb.Ping(nonce=3)).ping.nonce == 3
    bad.close()
    good.close()


def test_an_error_out_of_the_servers_logic_names_the_count_the_server_holds(served, monkeypatch):
    """The review of 12-19, F2: the answer the transport gives when the server's logic lets an error out
    carries the count the server holds of the game, so a worker that sent that count reads a fault, and one
    whose records the server had not read reads another count and voids its game."""
    srv, port = served
    game, asks, _ = serve.session_of(frame(), "g")
    w = Worker(port)
    next(w.replies)
    w.send(game_open=pb.GameOpen(game_id="g", game_record=game))
    a = asks[0]
    first = w.ask(ask=pb.Ask(game_id="g", seq=a.seq, records=a.records, first=a.first)).answer
    assert first.WhichOneof("answer") == "picks"
    held = first.held

    def raises(_asks):
        raise RuntimeError("out of the server's logic")

    monkeypatch.setattr(srv, "answer", raises)
    b = asks[1]
    got = w.ask(ask=pb.Ask(game_id="g", seq=b.seq, records=b.records, first=b.first)).answer
    assert got.fault == pb.MODEL_ERROR
    assert got.held == held > 0         # what the server holds: it had not read this ask's records
    w.close()
