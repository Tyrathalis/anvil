"""The gRPC transport of v2's server (`anvil/v2/contract/wire.proto`).

One stream a worker. Everything a stream sends goes onto one queue in the
order it arrives, and one thread reads the queue and is the only caller of
the server's logic (`anvil.v2.serve.Server`), so the session state has one
writer. Asks that are waiting together are answered as one batch; opens and
closes are taken in their place between batches, and every close is answered
with the count of the game's records the server holds (the wire, `Closed`).

A worker whose interface version or catalogue hash is not the server's is
told so and its session ends (the wire, `WorkerHello`). The server's hello
names the network it answers with. A value or an allocation ask is answered
as failed: its use is Build 5's.

A stream's games are its own: a game is held under its worker's name and
its stream's number, and when the stream ends, by the worker's leaving or
by a loss, the games it left open are closed. A worker that lost its
session and opened another therefore never meets what the old one held.
"""

from __future__ import annotations

import itertools
import queue
import threading
from concurrent import futures
from typing import Any, Iterator

import grpc

from anvil.v2 import contract as C
from anvil.v2 import serve
from anvil.v2.pb import wire_pb2 as pb
from anvil.v2.pb import wire_pb2_grpc as pb_grpc

FAULT = {"server_decline": pb.SERVER_DECLINE, "model_error": pb.MODEL_ERROR, "unfit": pb.UNFIT,
         "trivial_ask": pb.TRIVIAL_ASK, "record": pb.RECORD, "memory": pb.MEMORY}


def to_wire(ans: serve.Answer, game_id: str) -> pb.ServerMsg:
    msg = pb.Answer(game_id=game_id, seq=ans.seq, held=ans.held)
    if ans.fault is not None:
        msg.fault = FAULT[ans.fault]
    else:
        if ans.number is not None:
            msg.number = ans.number
        else:
            msg.picks.indices.extend(ans.picks or [])
        msg.sampling.logp.extend(ans.logp or [])
        msg.sampling.temperature = ans.temperature
        msg.sampling.greedy = ans.greedy
    return pb.ServerMsg(answer=msg)


class Bridge(pb_grpc.SeatBridgeServicer):
    """`max_batch` is the most asks answered together; `window` is how long, in
    seconds, the server waits for more once it holds one."""

    def __init__(self, server: serve.Server, max_batch: int = 64, window: float = 0.002,
                 deadline_ms: int = 30000):
        self.server = server
        self.max_batch = max_batch
        self.window = window
        self.deadline_ms = deadline_ms
        self.inbox: queue.Queue = queue.Queue()
        self.errors = 0                       # exceptions the loop took in place of the server
        self.abandoned = 0                    # games a stream left open when it ended
        self._streams = itertools.count()
        self._outs: set[queue.Queue] = set()
        self._outs_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="v2-serve", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.inbox.put(None)
        self._thread.join(timeout=10)

    def drain(self, reason: str = "") -> None:
        """Ask every worker to finish its game and leave (the wire, `Drain`)."""
        with self._outs_lock:
            for out in self._outs:
                out.put(pb.ServerMsg(drain=pb.Drain(reason=reason)))

    # --- a worker's stream -----------------------------------------------------------------

    def Session(self, request_iterator: Iterator[pb.WorkerMsg], context: grpc.ServicerContext):
        out: queue.Queue = queue.Queue()
        worker: dict[str, str | None] = {"id": None}
        stream = next(self._streams)
        with self._outs_lock:
            self._outs.add(out)

        def read() -> None:
            try:
                for msg in request_iterator:
                    kind = msg.WhichOneof("msg")
                    if kind == "hello":
                        h = msg.hello
                        wrong = []
                        if h.interface_version != C.INTERFACE_VERSION:
                            wrong.append(f"interface {h.interface_version}, not {C.INTERFACE_VERSION}")
                        if h.store_schema != C.STORE_SCHEMA:
                            wrong.append(f"store schema {h.store_schema}, not {C.STORE_SCHEMA}")
                        if h.catalogue_sha256 != C.catalogue_sha256():
                            wrong.append("another catalogue")
                        if wrong:
                            out.put(("abort", "; ".join(wrong)))
                            return
                        worker["id"] = f"{h.worker_id}#{stream}"
                        out.put(pb.ServerMsg(hello=pb.ServerHello(
                            interface_version=C.INTERFACE_VERSION,
                            catalogue_sha256=C.catalogue_sha256(), default_deadline_ms=self.deadline_ms,
                            checkpoint=str(getattr(self.server, "checkpoint", "") or ""),
                            checkpoint_sha256=str(getattr(self.server, "checkpoint_sha256", "") or ""))))
                    elif worker["id"] is None:
                        out.put(("abort", "a message before the worker's hello"))
                        return
                    else:
                        self.inbox.put((kind, worker["id"], getattr(msg, kind), out))
            except grpc.RpcError:
                pass                          # the worker went away; its stream is over
            finally:
                with self._outs_lock:
                    self._outs.discard(out)
                if worker["id"] is not None:
                    self.inbox.put(("gone", worker["id"], None, out))
                out.put(None)

        threading.Thread(target=read, daemon=True).start()
        while True:
            item = out.get()
            if item is None:
                return
            if isinstance(item, tuple):
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, item[1])
            yield item

    # --- the one caller of the server's logic ---------------------------------------------------

    def _loop(self) -> None:
        held: Any = None
        while not self._stop.is_set():
            item = held if held is not None else self.inbox.get()
            held = None
            if item is None:
                continue
            kind, worker, msg, out = item
            if kind == "ping":                # answered in its place, so it says the loop is alive
                out.put(pb.ServerMsg(ping=pb.Ping(nonce=msg.nonce)))
                continue
            if kind == "gone":                # in its place: after everything the stream sent
                for left in [k for k in self.server.games if k.startswith(f"{worker}/")]:
                    self.abandoned += 1
                    try:
                        self.server.close(left)
                    except Exception:
                        self.errors += 1
                continue
            key = f"{worker}/{msg.game_id}"
            if kind == "eval":
                out.put(pb.ServerMsg(eval_reply=pb.EvalReply(game_id=msg.game_id, seq=msg.seq, failed=True)))
            elif kind == "game_open":
                try:
                    self.server.open(key, msg.game_record)
                except Exception:
                    pass                      # its first ask is then the fault `record`
                self._opened(out, key, msg)
            elif kind == "game_close":
                try:
                    count = int(self.server.close(key, msg.records, msg.first) or 0)
                except Exception:
                    self.errors += 1
                    count = 0
                self._closed(out, key, msg, count)
            elif kind == "ask":
                batch = [(key, msg, out)]
                while len(batch) < self.max_batch:
                    try:
                        nxt = self.inbox.get(timeout=self.window)
                    except queue.Empty:
                        break
                    if nxt is None or nxt[0] != "ask":
                        held = nxt
                        break
                    batch.append((f"{nxt[1]}/{nxt[2].game_id}", nxt[2], nxt[3]))
                asks = [serve.Ask(k, m.seq, m.records, m.first) for k, m, _ in batch]
                try:
                    answers = self.server.answer(asks)
                except Exception:
                    # The server's logic lets nothing out; if something gets out all the
                    # same, the one thread that serves every worker must not end with it.
                    # Each answer names what the server holds of its game now: where that is the
                    # count the worker sent, the ask is a fault, and where the server did not get
                    # as far as reading the ask's records, the counts differ and the game is void.
                    self.errors += 1
                    answers = [serve.Answer(a.game_id, a.seq, fault="model_error",
                                            held=getattr(self.server.games.get(a.game_id), "held", 0))
                               for a in asks]
                for ans, (k, m, o) in zip(answers, batch):
                    self._send(o, k, m, ans)

    def _opened(self, out: queue.Queue, key: str, game: pb.GameOpen) -> None:
        """A game was opened on a stream, or refused. Nothing is sent for it."""

    def _closed(self, out: queue.Queue, key: str, close: pb.GameClose, held: int) -> None:
        """Answer a game's close on its stream with the count the server holds."""
        out.put(pb.ServerMsg(closed=pb.Closed(game_id=close.game_id, held=held)))

    def _send(self, out: queue.Queue, key: str, ask: pb.Ask, ans: serve.Answer) -> None:
        """Send an ask's answer on its stream. `key` is the game's name in the server."""
        out.put(to_wire(ans, ask.game_id))


def start(server: serve.Server, address: str = "127.0.0.1:0", bridge_class: type[Bridge] = Bridge,
          **kw: Any) -> tuple[grpc.Server, Bridge, int]:
    """Start serving; returns the gRPC server, the bridge and the port bound."""
    bridge = bridge_class(server, **kw)
    # One server a port: without the option a second server binds a port that is taken, and
    # the two share its workers silently.
    rpc = grpc.server(futures.ThreadPoolExecutor(max_workers=64),
                      options=[("grpc.max_receive_message_length", 64 << 20), ("grpc.so_reuseport", 0)])
    pb_grpc.add_SeatBridgeServicer_to_server(bridge, rpc)
    try:
        port = rpc.add_insecure_port(address)
    except RuntimeError:
        port = 0
    if port == 0:
        bridge.stop()
        raise OSError(f"{address} is taken, or cannot be bound")
    rpc.start()
    return rpc, bridge, port
