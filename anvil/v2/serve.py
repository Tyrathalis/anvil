"""v2's server, without its transport (contracts 2.1, 2.2, 4.1.10; `wire.proto`).

The wire carries the store's records, and the server reads them with the
reader a trainer reads the store with (`anvil.v2.store.SeatReader`), so a
served position and a trained one are made by one piece of code. This module
is the session's logic on plain messages; a transport wraps it.

**A fault is a reply, never an exception and never a guess** (2.2.3). The
server answers one of the wire's reasons and the worker applies the stock
answer once. Nothing a worker sends raises out of `answer`: a record of any
shape is read inside a guard, an ask is checked against the contract before
it is read, and a batch whose forward pass fails is tried again one position
at a time, so one bad ask costs no other ask its answer.

- `record`: the records do not parse, do not continue the game where the
  server holds it, do not end in the ask, hold an ask `contract.check_ask`
  does not allow, or are refused by the seat's view. The game is not read
  further.
- `trivial_ask`: an ask with one legal answer reached the server.
- `unfit`: the checkpoint has no fit record that serves the ask's task. The
  server reads the record and infers nothing from the presence of parameters
  (4.1.10).
- `memory`: the position is over a registered limit. A batch is cut to fit
  its limit, so only a position that is over by itself is this fault.
- `model_error`: the encoder met a field it has no rule for, the forward pass
  failed, or the network's answer was not one the ask allows.
- `server_decline`: an ask for a seat the game record does not give the model.

Every fault is counted by callback and reason (2.2.8).

**A sampled answer is a function of the salt, the game's seed, the seat and
the ask's count,** and of nothing a batch holds. The scores themselves are
not: a position's scores move in their last bits with what it is batched
with. `alone=True` serves every position in a batch of its own, with every
operation in its deterministic form, where its answer and every number sent
with it depend on nothing else in flight; it is
the mode a proof that needs a game to be the same game twice runs in
(`O-015`). `scripts/v2_serve_check.py` measures how often the batched mode
differs from it.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Sequence

import torch

from anvil.v2 import contract as C
from anvil.v2 import decode, store, train
from anvil.v2.encode import Encoded, Encoder, Limits, OverLimit, Tables, Unread
from anvil.v2.net import V2Net

FAULTS = ("server_decline", "model_error", "unfit", "trivial_ask", "record", "memory")
MODEL = "model"


@dataclass
class Ask:
    """The wire's Ask: every record of the game's frame since the worker's
    last message for it, as JSON lines, the last of them this ask."""

    game_id: str
    seq: int
    records: bytes
    first: int


@dataclass
class Answer:
    game_id: str
    seq: int
    picks: list[int] | None = None        # indices into the dec's opts, in pick order
    number: int | None = None
    fault: str | None = None
    logp: list[float] | None = None       # one for each step of the decoder
    temperature: float = 1.0
    greedy: bool = True
    held: int = 0                         # the game's records the server holds after this ask
    value: float | None = None            # not on the wire: the seat's expected score, for instruments

    @property
    def answered(self) -> bool:
        return self.fault is None


@dataclass
class Game:
    record: dict[str, Any]
    readers: dict[int, store.SeatReader]
    held: int = 1                         # the game record is the frame's first
    dead: str | None = None               # why the game is read no further


@dataclass
class _Ready:
    ask: Ask
    game: Game
    reader: store.SeatReader
    pos: store.Position
    enc: Encoded
    dec: dict[str, Any]


@contextmanager
def _deterministic(on: bool) -> Iterator[None]:
    """Run with every operation in its deterministic form. Summing a token's
    leaves on the GPU is not deterministic otherwise: two passes over one
    position alone differed in the seventh decimal of a log probability
    (12-17)."""
    was = torch.are_deterministic_algorithms_enabled()
    torch.use_deterministic_algorithms(on or was)
    try:
        yield
    finally:
        torch.use_deterministic_algorithms(was)


@dataclass
class Server:
    """One checkpoint's sessions. `fit` is the checkpoint's fit records.
    `checkpoint` and `checkpoint_sha256` are what the hello tells a worker of
    the network: the served iteration's name and the hash of its manifest."""

    net: V2Net
    tables: Tables
    fit: dict[str, dict[str, Any]]
    limits: Limits = field(default_factory=Limits)
    greedy: bool = True
    temperature: float = 1.0
    salt: int = 0
    alone: bool = False
    batch_tokens: int = 65536             # the registered limit of a batch: its padded tokens
    max_history: int | None = None
    games: dict[str, Game] = field(default_factory=dict)
    faults: Counter = field(default_factory=Counter)      # (callback, reason) -> count
    answered: Counter = field(default_factory=Counter)    # callback -> count
    whys: Counter = field(default_factory=Counter)        # what a fault was, for the log
    checkpoint: str = ""
    checkpoint_sha256: str = ""

    def __post_init__(self) -> None:
        self.encoder = Encoder(self.tables, self.limits)
        self.net.eval()

    # --- the session -------------------------------------------------------------------

    def open(self, game_id: str, game_record: bytes) -> None:
        """GameOpen: the game's `game` record. A game is read for the seats its
        record gives the model."""
        try:
            game = json.loads(game_record)
            if not isinstance(game, dict) or game.get("k") != "game":
                raise ValueError("not a game record")
            store.check_header(game)
            seats = [i for i, p in enumerate(game["players"]) if p.get("ans") == MODEL]
            readers = {s: store.SeatReader(game, s, self.max_history) for s in seats}
        except Exception as e:      # whatever a malformed record raises, the game is not opened
            self.whys[f"open refused: {type(e).__name__}"] += 1
            raise ValueError(f"the game record is not one the server can open: {type(e).__name__}") from e
        self.games[game_id] = Game(game, readers)

    def close(self, game_id: str, records: bytes = b"", first: int | None = None) -> int:
        """GameClose, or with no `first` a game its stream left open. The
        records after the last ask are counted and read for nothing here.
        Returns what the wire's `Closed` carries: the count of the game's
        records the server holds once it has taken the close."""
        return closed_count(self.games.pop(game_id, None), records, first)

    def _fault(self, ask: Ask, reason: str, cb: str | None, why: str = "") -> Answer:
        assert reason in FAULTS
        self.faults[(cb or "?", reason)] += 1
        if why:
            self.whys[f"{reason}: {why}"] += 1
        game = self.games.get(ask.game_id)
        return Answer(ask.game_id, ask.seq, fault=reason, held=game.held if game else 0)

    def _read(self, ask: Ask) -> _Ready | Answer:
        """Bring the game's readers up to the ask and make the seat's position."""
        game = self.games.get(ask.game_id)
        if game is None:
            return self._fault(ask, "record", None, "an ask for a game that is not open")
        if game.dead:
            return self._fault(ask, "record", None, "an ask for a game that is read no further")
        if ask.first != game.held:
            game.dead = "cursor"
            return self._fault(ask, "record", None, "the records do not continue the game")
        try:
            records = store.parse_records(ask.records)
        except Exception:           # a line that is no JSON, or nests past what the parser takes
            game.dead = "parse"
            return self._fault(ask, "record", None, "the records do not parse")
        if not all(isinstance(r, dict) and isinstance(r.get("k"), str) for r in records):
            game.dead = "shape"
            return self._fault(ask, "record", None, "a line is not a record")
        last = records[-1] if records else None
        if last is None or last.get("k") != "dec" or last.get("s") != ask.seq:
            game.dead = "no_ask"
            return self._fault(ask, "record", None, "the records do not end in the ask")
        cb = last.get("cb") if isinstance(last.get("cb"), str) else None
        try:
            wrong = C.check_ask(last)
        except Exception as e:
            wrong = [type(e).__name__]
        if wrong:
            game.dead = "ask"
            return self._fault(ask, "record", cb, "an ask the contract does not allow")
        pos = None
        try:
            for r in records:
                for seat, reader in game.readers.items():
                    got = reader.take(r)
                    if r is last and seat == last.get("p"):
                        pos = got
        except Exception as e:      # the view's refusal, or a record whose shape it cannot read
            game.dead = "refused"
            return self._fault(ask, "record", cb, f"refused: {type(e).__name__}")
        game.held += len(records)
        seat = last.get("p")
        if seat not in game.readers:
            return self._fault(ask, "server_decline", cb, "an ask for a seat the model does not play")
        if pos is None or "obs" not in pos.ask or not pos.decision:
            return self._fault(ask, "trivial_ask", cb)
        task = pos.task
        if task is None or not self.fit.get(task, {}).get("served"):
            return self._fault(ask, "unfit", cb, f"task {task}")
        try:
            enc = self.encoder.encode(pos)
        except OverLimit as e:
            return self._fault(ask, "memory", cb, str(e)[:80])
        except Unread as e:
            return self._fault(ask, "model_error", cb, f"unread: {str(e)[:80]}")
        except Exception as e:      # a value of a shape no rule expects
            return self._fault(ask, "model_error", cb, f"encode: {type(e).__name__}")
        if enc.n_tok > self.batch_tokens:
            return self._fault(ask, "memory", cb, "a position over the batch's limit by itself")
        return _Ready(ask, game, game.readers[seat], pos, enc, last)

    def seed(self, game: Game, seat: int, seq: int) -> int:
        text = f"{self.salt}|{game.record.get('seed')}|{seat}|{seq}"
        return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=8).digest(), "little") >> 1

    def batches(self, ready: Sequence[_Ready]) -> list[list[_Ready]]:
        """Cut what is ready into batches under the registered limit, in order."""
        if self.alone:
            return [[r] for r in ready]
        out: list[list[_Ready]] = []
        cur: list[_Ready] = []
        widest = 0
        for r in ready:
            if cur and max(widest, r.enc.n_tok) * (len(cur) + 1) > self.batch_tokens:
                out.append(cur)
                cur, widest = [], 0
            cur.append(r)
            widest = max(widest, r.enc.n_tok)
        if cur:
            out.append(cur)
        return out

    @torch.no_grad()
    def answer(self, asks: Sequence[Ask]) -> list[Answer]:
        """Answer the asks that are in flight together, each in its place."""
        out: list[Answer | None] = [None] * len(asks)
        ready: list[tuple[int, _Ready]] = []
        for i, ask in enumerate(asks):
            got = self._read(ask)
            if isinstance(got, Answer):
                out[i] = got
            else:
                ready.append((i, got))
        place = {id(r): i for i, r in ready}
        groups = self.batches([r for _, r in ready])
        while groups:
            group = groups.pop(0)
            try:
                with _deterministic(self.alone):
                    replies = decode.act(
                        self.net, [r.enc for r in group], [r.pos.ask for r in group],
                        span=self.limits.span, greedy=self.greedy, temperature=self.temperature,
                        seeds=[self.seed(r.game, r.pos.seat, r.ask.seq) for r in group])
                answers = [self._reply(r, reply) for r, reply in zip(group, replies)]
            except Exception as e:
                if len(group) > 1:
                    # One position's failure is not its batch's: each is tried alone,
                    # so every other ask of the batch still gets its answer.
                    groups = [[r] for r in group] + groups
                    continue
                r = group[0]
                reason = "memory" if isinstance(e, torch.OutOfMemoryError) else "model_error"
                answers = [self._fault(r.ask, reason, r.dec.get("cb"), f"forward: {type(e).__name__}")]
            for r, ans in zip(group, answers):
                out[place[id(r)]] = ans
        # Every ask has its reply, in its place: a fault where there is no answer.
        return [a if a is not None else self._fault(asks[i], "model_error", None, "no reply was made")
                for i, a in enumerate(out)]

    def _reply(self, r: _Ready, reply: decode.Reply) -> Answer:
        cb = r.dec.get("cb")
        if C.check_answer(r.pos.ask, reply.ans):
            return self._fault(r.ask, "model_error", cb, "an answer the ask does not allow")
        ans = Answer(r.ask.game_id, r.ask.seq, logp=reply.logp, temperature=self.temperature,
                     greedy=self.greedy, held=r.game.held, value=reply.value)
        if "num" in reply.ans:
            ans.number = int(reply.ans["num"])
        else:
            ans.picks = [r.reader.view.frame_pick(r.ask.seq, p) for p in reply.ans["picks"]]
        self.answered[cb] += 1
        return ans

    def counters(self) -> dict[str, Any]:
        """The server's side of the fault counters, by callback and reason (2.2.8)."""
        return {"answered": dict(self.answered),
                "faults": [{"cb": cb, "why": why, "n": n} for (cb, why), n in sorted(self.faults.items())],
                "whys": dict(self.whys)}


def approved(fit: dict[str, Any], read: str | Path, manifest_sha256: str) -> dict[str, Any]:
    """A fit record that serves the tasks a held-out read let through and no other (`taskread.approve`). The trainer
    marks a task as soon as it has drawn it, which says what the fit has met and not what it has learned."""
    rec = json.loads(Path(read).read_text())
    if rec["manifest_sha256"] != manifest_sha256:
        raise train.StateError(f"{read} is the read of another state")
    return {t: {**f, "served": not rec["plays"].get(t, "no").startswith("no")} for t, f in fit.items() if t != "value"} \
        | {t: f for t, f in fit.items() if t == "value"}


def load(state: str | Path, device: str | torch.device, read: str | Path | None = None, **kw: Any) -> Server:
    """A server of one committed iteration of a v2 training run. The hello
    names it by its run directory and its own, and by the hash of its
    manifest, which holds the hash of every file of the state. With `read`,
    the file of a held-out read, it plays the tasks that read let through."""
    state = Path(state)
    net, rec = train.load_net(state)
    where = state.resolve()
    kw.setdefault("checkpoint", f"{where.parent.name}/{where.name}")
    kw.setdefault("checkpoint_sha256", train.sha256(state / train.MANIFEST))
    tables = Tables.load(rec["net"]["card_stem"], rec["net"]["abil_stem"])
    fit = rec["fit"] if read is None else approved(rec["fit"], read, train.sha256(state / train.MANIFEST))
    return Server(net.to(device), tables, fit, Limits(span=rec["recipe"]["span"]), **kw)


def closed_count(game: Any, records: bytes, first: int | None) -> int:
    """The count a close is answered with. `game` is what the server held of
    the game: None for a game it does not hold, else something with `held`
    and `dead`. A close that does not continue the game where the server
    holds it adds nothing to the count, so the worker's count and the
    server's differ."""
    if game is None:
        return 0
    if first is None or game.dead or first != game.held:
        return game.held
    return game.held + sum(1 for ln in records.splitlines() if ln.strip())


# --- a frame as a worker would send it -------------------------------------------------------


def session_of(frame: store.Frame, game_id: str | None = None,
               seats: Sequence[int] | None = None) -> tuple[bytes, list[Ask], bytes]:
    """A stored frame as the messages a worker sends for it: the game record,
    an Ask at each ask of the seats the server plays, and the closing
    records. It is how a server is run over games that are already played:
    for a test, and to measure a server against itself."""
    game = frame.game
    if seats is None:
        seats = [i for i, p in enumerate(game["players"]) if p.get("ans") == MODEL]
    asks, since, first = [], [], 1
    for n, r in enumerate(frame.records[1:], start=1):
        since.append(r)
        if (r["k"] == "dec" and r.get("p") in seats and not (r.get("forced") or r.get("skip"))
                and C.task_of(r) is not None):       # an unenumerated callback is the stock controller's
            asks.append(Ask(game_id or frame.key, r["s"],
                            "\n".join(json.dumps(x) for x in since).encode(), first))
            since, first = [], n + 1
    return json.dumps(game).encode(), asks, "\n".join(json.dumps(x) for x in since).encode()


def as_model_seats(frame: store.Frame, seats: Sequence[int]) -> store.Frame:
    """A frame whose game record gives `seats` to the model, so a server reads
    a heuristic's stored game as if it were asked. Nothing else is changed."""
    game = json.loads(json.dumps(frame.game))
    for s in seats:
        game["players"][s]["ans"] = MODEL
    return store.Frame(frame.run, frame.worker, frame.g, [game] + frame.records[1:])
