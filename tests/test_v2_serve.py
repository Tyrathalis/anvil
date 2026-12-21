"""v2's server on the contract's fixture, sent as a worker sends a game (contracts 2.1, 2.2, 4.1.10).

The server reads the wire's records with the store's reader, so the first
test is that a served position is the trained one. The faults the build owes
(`memory`, `unfit`) and the others the server raises are each provoked and
counted by callback and reason. A sampled answer is the same answer whatever
it is batched with (`O-015`, at test size and in double precision; the rate
at full size is `scripts/v2_serve_check.py`'s to measure).
"""

from __future__ import annotations

import copy
import json

import numpy as np
import pytest
import torch

from anvil.v2 import contract as C
from anvil.v2 import encode, serve, store
from anvil.v2.net import NetConfig, V2Net

FIXTURE = C.HERE / "fixtures" / "frame.jsonl"


def tables() -> encode.Tables:
    return encode.Tables({"Change the Equation": 0, "Thundering Falls": 1, "Counterspell": 2},
                         {"6263bd32bff0e2ec": 0, "71137e6fc3d17b5a": 1})


def small_net(seed: int = 0) -> V2Net:
    g = torch.Generator().manual_seed(99)
    card, abil = torch.randn(3, 12, generator=g), torch.randn(2, 12, generator=g)
    torch.manual_seed(seed)
    cfg = NetConfig(d_model=32, n_heads=4, n_layers=2, d_id=8, d_ptr=16, n_cards=3, d_card_text=12,
                    n_abil=2, d_abil=12)
    return V2Net(cfg, card, abil).double().eval()


def records() -> list[dict]:
    return [json.loads(ln) for ln in FIXTURE.read_text().splitlines() if ln.strip()]


def frame(g: int = 0, seed: int | None = None) -> store.Frame:
    recs = records()
    if seed is not None:
        recs[0]["seed"] = seed
    return store.Frame("fixture", "w", g, recs)


def all_fit() -> dict:
    tasks = {p.task for seat in (0, 1) for p in store.read_seat(frame(), seat).positions}
    return {t: {"served": True} for t in tasks if t}


def server(**kw) -> serve.Server:
    base = dict(net=small_net(), tables=tables(), fit=all_fit(), limits=encode.Limits(span=8))
    return serve.Server(**{**base, **kw})


def play(srv: serve.Server, fr: store.Frame, game_id: str = "g") -> list[serve.Answer]:
    game, asks, rest = serve.session_of(fr, game_id)
    srv.open(game_id, game)
    out = [srv.answer([a])[0] for a in asks]
    srv.close(game_id, rest)
    return out


def decs(fr: store.Frame) -> dict[int, dict]:
    return {r["s"]: r for r in fr.records if r["k"] == "dec"}


# --- a served game -------------------------------------------------------------------------


def test_the_server_answers_every_ask_of_the_models_seat_with_an_answer_the_ask_allows():
    fr = frame()
    srv = server()
    game, asks, rest = serve.session_of(fr, "g")
    assert len(asks) >= 8 and all(decs(fr)[a.seq]["p"] == 0 for a in asks)
    answers = play(srv, fr)
    sent = 1
    for ask, ans in zip(asks, answers):
        dec = decs(fr)[ask.seq]
        assert ans.answered, (dec["cb"], srv.counters())
        reply = {"num": ans.number} if ans.number is not None else {"picks": ans.picks}
        assert C.check_answer(dec, reply) == []                    # in the frame's own option places
        assert ans.logp is not None and all(lp <= 0.0 for lp in ans.logp)
        if ans.picks is not None:
            assert len(ans.logp) == C.decoder_steps(dec, ans.picks)
        else:
            assert len(ans.logp) == 1
        sent += len(ask.records.splitlines())
        assert ans.held == sent and ask.first == sent - len(ask.records.splitlines())
        assert ans.value is not None and 0.0 <= ans.value <= 1.0
    assert sum(srv.answered.values()) == len(asks) and not srv.faults
    assert "g" not in srv.games                                    # closed


def test_a_served_position_is_the_position_a_trainer_reads_from_the_store():
    fr = frame()
    srv = server()
    game, asks, _ = serve.session_of(fr, "g")
    srv.open("g", game)
    enc = encode.Encoder(tables(), encode.Limits(span=8))
    stored = {p.s: p for p in store.read_seat(fr, 0).positions}
    for ask in asks:
        ready = srv._read(ask)
        assert isinstance(ready, serve._Ready)
        want = enc.encode(stored[ask.seq])
        for name in ("leaf_tok", "leaf_kind", "leaf_path", "leaf_num", "leaf_row", "opt_tok"):
            assert np.array_equal(getattr(ready.enc, name), getattr(want, name)), name
        assert (ready.enc.n_tok, ready.enc.form, ready.enc.lo, ready.enc.hi) == \
            (want.n_tok, want.form, want.lo, want.hi)
        assert ready.pos.pending == stored[ask.seq].pending


# --- the faults ----------------------------------------------------------------------------


def test_a_task_with_no_fit_record_is_the_fault_unfit():
    fr = frame()
    fit = all_fit()
    gone = store.read_seat(fr, 0).positions[0].task
    asked = [p for p in store.read_seat(fr, 0).positions if p.task == gone and p.decision and "obs" in p.ask]
    del fit[gone]
    fit["never_asked"] = {"served": True}
    srv = server(fit=fit)
    answers = play(srv, fr)
    unfit = [a for a in answers if a.fault == "unfit"]
    assert len(unfit) == len(asked) > 0 and all(a.picks is None and a.logp is None for a in unfit)
    assert sum(n for (cb, why), n in srv.faults.items() if why == "unfit") == len(asked)
    assert any(a.answered for a in answers)                        # the tasks with a record are served
    # a record that does not say served is no record, and parameters are no record
    srv = server(fit={t: {"decisions": 10 ** 6} for t in all_fit()})
    assert {a.fault for a in play(srv, fr)} == {"unfit"}


def test_a_position_over_a_registered_limit_is_the_fault_memory():
    fr = frame()
    srv = server(limits=encode.Limits(tokens=12, span=8))
    answers = play(srv, fr)
    assert {a.fault for a in answers} == {"memory"}
    assert all(why == "memory" for (_, why) in srv.faults)
    assert {a.fault for a in play(server(batch_tokens=10), fr)} == {"memory"}
    # a batch is cut to its limit, and the answers do not change
    game, asks, _ = serve.session_of(fr, "g")
    whole, cut = server(), server(batch_tokens=60)
    for srv in (whole, cut):
        srv.open("a", game)
        srv.open("b", game)
    pairs = [(serve.Ask("a", a.seq, a.records, a.first), serve.Ask("b", a.seq, a.records, a.first))
             for a in asks]
    for a, b in pairs:
        one, two = whole.answer([a, b]), cut.answer([a, b])
        assert [x.picks for x in one] == [x.picks for x in two] and all(x.answered for x in two)
    assert cut.batches([]) == []


def test_records_that_do_not_continue_the_game_are_the_fault_record_and_the_game_is_read_no_further():
    fr = frame()
    game, asks, _ = serve.session_of(fr, "g")
    srv = server()
    srv.open("g", game)
    assert srv.answer([asks[0]])[0].answered
    gap = srv.answer([asks[2]])[0]                                 # the second ask never arrived
    assert gap.fault == "record"
    assert srv.answer([asks[1]])[0].fault == "record"              # a gap is never patched
    assert srv.answer([serve.Ask("nope", 0, b"", 1)])[0].fault == "record"
    for bad in (b"{not json", b"", json.dumps({"k": "ev", "s": 0}).encode()):
        srv = server()
        srv.open("g", game)
        assert srv.answer([serve.Ask("g", asks[0].seq, bad, 1)])[0].fault == "record"
    assert sum(srv.faults.values()) == 1


def test_a_forced_ask_and_an_ask_for_another_seat_are_declined_by_name():
    fr = frame()
    forced = next(r for r in fr.records if r["k"] == "dec" and r["p"] == 0 and r.get("forced"))
    game, asks, _ = serve.session_of(fr, "g")
    srv = server()
    srv.open("g", game)
    upto = fr.records[1:fr.records.index(forced) + 1]
    raw = "\n".join(json.dumps(r) for r in upto).encode()
    assert srv.answer([serve.Ask("g", forced["s"], raw, 1)])[0].fault == "trivial_ask"
    other = next(r for r in fr.records if r["k"] == "dec" and r["p"] == 1 and not r.get("forced"))
    srv = server()
    srv.open("g", game)
    upto = fr.records[1:fr.records.index(other) + 1]
    raw = "\n".join(json.dumps(r) for r in upto).encode()
    assert srv.answer([serve.Ask("g", other["s"], raw, 1)])[0].fault == "server_decline"
    assert (other["cb"], "server_decline") in srv.faults


def test_a_field_the_encoder_has_no_rule_for_is_a_fault_and_never_a_guess():
    recs = copy.deepcopy(records())
    first = next(r for r in recs if r["k"] == "dec" and r["p"] == 0 and "obs" in r and not r.get("forced"))
    first["obs"]["glob"]["a_field_of_tomorrow"] = 3
    srv = server()
    answers = play(srv, store.Frame("fixture", "w", 0, recs))
    assert answers[0].fault in ("model_error", "record")
    assert answers[0].picks is None


# --- a served game is the same game twice ----------------------------------------------------


def _both(srv: serve.Server, frames: list[store.Frame], order: list[int]) -> dict[tuple[str, int], serve.Answer]:
    """Serve several games at once, their asks interleaved in a given order."""
    queues = {}
    for i, fr in enumerate(frames):
        game, asks, _ = serve.session_of(fr, f"g{i}")
        srv.open(f"g{i}", game)
        queues[i] = list(asks)
    out = {}
    while any(queues.values()):
        wave = [queues[i].pop(0) for i in order if queues[i]]
        for ans in srv.answer(wave):
            out[(ans.game_id, ans.seq)] = ans
    return out


def test_a_sampled_game_is_the_same_game_whatever_it_is_batched_with():
    frames = [frame(i, seed=100 + i) for i in range(3)]
    alone = server(greedy=False, temperature=1.0, salt=5, alone=True)
    solo = {}
    for i, fr in enumerate(frames):
        for ask, ans in zip(serve.session_of(fr, f"g{i}")[1], play(alone, fr, f"g{i}")):
            solo[(f"g{i}", ask.seq)] = ans
    for order in ([0, 1, 2], [2, 0, 1]):
        got = _both(server(greedy=False, temperature=1.0, salt=5), frames, order)
        assert got.keys() == solo.keys()
        for key, ans in got.items():
            assert (ans.picks, ans.number) == (solo[key].picks, solo[key].number)
            assert ans.logp == pytest.approx(solo[key].logp, abs=1e-9)
    # the same game under another seed, and under another salt, is another draw
    a = [x.picks for x in play(server(greedy=False, salt=5), frames[0])]
    b = [x.picks for x in play(server(greedy=False, salt=5), frames[1])]
    c = [x.picks for x in play(server(greedy=False, salt=6), frames[0])]
    assert a != b and a != c
    assert a == [x.picks for x in play(server(greedy=False, salt=5), frames[0])]


def test_alone_serves_each_position_in_a_batch_of_its_own():
    fr = frame()
    srv = server(alone=True)
    game, asks, _ = serve.session_of(fr, "g")
    srv.open("a", game)
    srv.open("b", game)
    ready = [srv._read(serve.Ask(g, asks[0].seq, asks[0].records, asks[0].first)) for g in ("a", "b")]
    assert [len(g) for g in srv.batches([r for r in ready if isinstance(r, serve._Ready)])] == [1, 1]


def test_a_heuristics_stored_game_is_served_as_if_the_model_were_asked():
    fr = serve.as_model_seats(frame(), [1])
    game, asks, _ = serve.session_of(fr, "g")
    assert {decs(fr)[a.seq]["p"] for a in asks} == {0, 1}
    srv = server()
    assert all(a.answered for a in play(srv, fr))


# --- nothing a worker sends raises out of the server (the outside review of 12-17, finding 1) --


def _first_ask() -> tuple[bytes, serve.Ask, list[dict]]:
    fr = frame()
    game, asks, _ = serve.session_of(fr, "g")
    return game, asks[0], [json.loads(ln) for ln in asks[0].records.splitlines()]


def _with_last(recs: list[dict], **change) -> bytes:
    recs = copy.deepcopy(recs)
    for k, v in change.items():
        if v is ...:
            recs[-1].pop(k, None)
        else:
            recs[-1][k] = v
    return "\n".join(json.dumps(r) for r in recs).encode()


MALFORMED = {
    "a line that is a number": lambda recs: b"7",
    "a line that is a list": lambda recs: b"[1, 2]",
    "nesting past the parser": lambda recs: b"[" * 100000,
    "no max": lambda recs: _with_last(recs, max=...),
    "a number ask with no range": lambda recs: _with_last(recs, form="number"),
    "a maximum that is text": lambda recs: _with_last(recs, max="2"),
    "a form of tomorrow": lambda recs: _with_last(recs, form="weird"),
    "one option twice": lambda recs: _with_last(recs, opts=[recs[-1]["opts"][0]] * 2),
    "options that are no list": lambda recs: _with_last(recs, opts=3),
    "an observation that is no object": lambda recs: _with_last(recs, obs=[1]),
    "a seat that is text": lambda recs: _with_last(recs, p="zero"),
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_a_malformed_ask_is_a_fault_and_costs_no_other_ask_its_answer(name):
    game, good, recs = _first_ask()
    srv = server()
    srv.open("bad", game)
    srv.open("ok", game)
    bad = serve.Ask("bad", good.seq, MALFORMED[name](recs), good.first)
    beside = serve.Ask("ok", good.seq, good.records, good.first)
    answers = srv.answer([bad, beside])
    assert [a.game_id for a in answers] == ["bad", "ok"]
    assert answers[0].fault in ("record", "model_error", "server_decline"), answers[0]
    assert answers[1].answered and answers[1].picks is not None
    assert sum(srv.faults.values()) == 1


def test_an_observation_of_a_shape_no_rule_expects_is_a_fault():
    game, good, recs = _first_ask()
    for change in ({"ap": None}, {"turn": [1]}):
        srv = server()
        srv.open("g", game)
        mine = copy.deepcopy(recs)
        mine[-1]["obs"]["glob"].update(change)
        raw = "\n".join(json.dumps(r) for r in mine).encode()
        (ans,) = srv.answer([serve.Ask("g", good.seq, raw, good.first)])
        assert ans.fault in ("record", "model_error")


def test_a_position_whose_forward_pass_fails_is_a_fault_and_its_batch_is_answered(monkeypatch):
    game, good, _ = _first_ask()
    srv = server()
    for g in ("a", "b", "c"):
        srv.open(g, game)
    real = serve.decode.act
    marked = {}

    def act(net, encoded, asks, **kw):
        if any(id(e) == marked.get("enc") for e in encoded):
            raise ZeroDivisionError("a fault of the network's own")
        return real(net, encoded, asks, **kw)

    real_read = srv._read

    def read(ask):
        got = real_read(ask)
        if ask.game_id == "b" and isinstance(got, serve._Ready):
            marked["enc"] = id(got.enc)
        return got

    monkeypatch.setattr(serve.decode, "act", act)
    monkeypatch.setattr(srv, "_read", read)
    answers = srv.answer([serve.Ask(g, good.seq, good.records, good.first) for g in ("a", "b", "c")])
    assert [a.game_id for a in answers] == ["a", "b", "c"]
    assert [a.fault for a in answers] == [None, "model_error", None]
    assert all(g.held == answers[0].held for g in srv.games.values())     # every game is where its worker is


@pytest.mark.parametrize("record", [b"5", b"{}", json.dumps({"k": "game", "sv": 5, "iv": 5}).encode(),
                                    json.dumps({"k": "game", "sv": 5, "iv": 5, "players": 3}).encode(),
                                    b"not json"])
def test_a_game_record_the_server_cannot_open_is_refused_as_one_error(record):
    srv = server()
    with pytest.raises(ValueError):
        srv.open("g", record)
    assert "g" not in srv.games
    assert srv.answer([serve.Ask("g", 0, b"{}", 1)])[0].fault == "record"
