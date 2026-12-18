"""The v2 store's reader and the encoder (Build 2 of docs/design/m14-plan.md), on the contract's fixture.

The fixture is the one frame that holds a payment ask, a cost-part ask and a target ask (`O-119`); what
these tests show of those asks rests on it alone until the fork's controller writes real ones.
"""

from __future__ import annotations

import copy
import dataclasses
import json

import numpy as np
import pytest

from anvil import outcome
from anvil.v2 import batch as B
from anvil.v2 import contract as C
from anvil.v2 import encode, store

FIXTURE = C.HERE / "fixtures" / "frame.jsonl"


def records() -> list[dict]:
    return [json.loads(ln) for ln in FIXTURE.read_text().splitlines() if ln.strip()]


def frame() -> store.Frame:
    return store.Frame("fixture", "w", 0, records())


def tables() -> encode.Tables:
    return encode.Tables({"Change the Equation": 0, "Thundering Falls": 1, "Counterspell": 2},
                         {"6263bd32bff0e2ec": 0, "71137e6fc3d17b5a": 1})


def positions(seat: int = 0) -> list[store.Position]:
    return store.read_seat(frame(), seat).positions


# --- the reader ---------------------------------------------------------------------


def test_reader_gives_every_ask_of_the_seat_with_its_answer():
    recs = records()
    for seat in range(len(recs[0]["players"])):
        game = store.read_seat(frame(), seat)
        own = [r for r in recs if r["k"] == "dec" and r["p"] == seat]
        assert [p.s for p in game.positions] == [r["s"] for r in own]
        for p in game.positions:
            assert p.answer is not None
            assert C.check_answer(p.ask, p.answer["ans"]) == []


def test_reader_scores_the_game_through_the_outcome_module():
    game0, game1 = store.read_game(frame())
    assert game0.outcome.kind == outcome.WIN
    assert (game0.score, game1.score) == (1.0, 0.0)


@pytest.mark.parametrize("end,kind,cause,scores", [
    ({"cause": "rules_draw", "winner": -1}, outcome.RULES_DRAW, "", (0.5, 0.5)),
    ({"cause": "cap", "reason": "turn", "winner": -1}, outcome.CAP, "turn", (0.0, 0.0)),
    ({"cause": "cap", "reason": "loop", "winner": -1, "loop": {"cb": "x()", "streak": 9}},
     outcome.CAP, "loop:x()", (0.0, 0.0)),
    ({"cause": "cap", "reason": "loop:y", "winner": -1}, outcome.CAP, "loop:y", (0.0, 0.0)),
    ({"cause": "cap", "reason": "other", "winner": -1}, outcome.VOID, "unknown_cap:other", None),
    ({"cause": "stop", "reason": "leaf", "winner": -1}, outcome.STOP, "leaf", None),
    ({"cause": "crash", "reason": "oom", "winner": -1}, outcome.VOID, "oom", None),
    ({"cause": "win", "winner": -1}, outcome.VOID, "winner_unreadable", None),
    (None, outcome.VOID, "no_record", None),
])
def test_end_record_is_classified(end, kind, cause, scores):
    o = outcome.classify_end(end)
    assert (o.kind, o.cause, o.scores) == (kind, cause, scores)


def test_reader_refuses_another_schema_version():
    recs = records()
    recs[0] = {**recs[0], "sv": C.STORE_SCHEMA + 1}
    with pytest.raises(store.FrameError):
        store.read_seat(store.Frame("fixture", "w", 0, recs), 0)


def test_an_actions_earlier_answers_reach_its_later_asks():
    """The cast of the fixture is a priority pick, a mode, a target and a payment: each later ask is
    given the answers before it in the action, and the next action starts with none."""
    by_s = {p.s: p for p in positions(0)}
    assert [len(by_s[s].pending) for s in (4, 5, 6, 7)] == [0, 1, 2, 3]
    assert by_s[7].pending[0]["picks"][0]["id"].get("ak") == "6263bd32bff0e2ec"
    assert by_s[8].pending == []


def _event(kind: str, t: int, **f) -> dict:
    return {"k": "ev", "c": 0, "s": 0, "t": t, "ph": "MAIN1", "kind": kind, "f": f}


def _ask(s: int, t: int, cb: str = "confirmAction(SpellAbility,PlayerActionConfirmMode,String,List,Card,Map)",
         **more) -> dict:
    obs = {"glob": {"turn": t, "ph": "MAIN1", "ap": 0},
           "players": [{"life": 40, "hand": 0, "lib": 9, "cmdcast": [0]} for _ in range(2)],
           "ents": [], "stack": []}
    return {"k": "dec", "s": s, "t": t, "ph": "MAIN1", "p": 0, "cb": cb, "form": "yes_no",
            "opts": [{"id": {"lit": "no"}}, {"id": {"lit": "yes"}}], "min": 1, "max": 1, "obs": obs,
            **more}


def _feed(reader: store.SeatReader, recs: list[dict]) -> list[store.Position]:
    out = []
    c = 0
    for r in recs:
        if r["k"] == "ev":
            r = {**r, "c": c}
            c += 1
        pos = reader.take(r)
        if pos is not None and r["k"] == "dec":
            out.append(pos)
    return out


def test_history_is_one_cycle_of_turns_and_an_extra_turn_lengthens_it():
    game = records()[0]
    turns = [(1, 0), (2, 1), (3, 1), (4, 0)]           # seat 1 takes turns 2 and 3
    recs: list[dict] = []
    for t, owner in turns:
        recs.append(_event("TurnBegan", t, turnOwner={"pi": owner}, turnNumber=t))
        recs.append(_event("LandPlayed", t, player={"pi": owner}, land={"e": 100 + t, "n": "x"}))
        recs.append(_ask(t, t))
        recs.append({"k": "ret", "s": t, "by": "model", "ans": {"picks": [0]},
                     "mdl": {"logp": [-0.1], "temp": 1.0}})
    pos = _feed(store.SeatReader(game, 0), recs)
    seen = [sorted({e["t"] for e in p.history}) for p in pos]
    assert seen[0] == [1]                              # the game is younger than a cycle
    assert seen[1] == [1, 2]
    assert seen[2] == [1, 2, 3]                        # the extra turn: back through seat 0's turn
    assert seen[3] == [3, 4]
    assert all(e["kind"] in store.history_kinds() for p in pos for e in p.history)


def test_history_keeps_only_the_kinds_the_event_list_marks():
    game = records()[0]
    recs = [_event("TurnBegan", 1, turnOwner={"pi": 0}, turnNumber=1),
            _event("CardTapped", 1, card={"e": 5, "n": "x"}, tapped=True), _ask(1, 1)]
    (pos,) = _feed(store.SeatReader(game, 0), recs)
    assert [e["kind"] for e in pos.history] == ["TurnBegan"]


def test_a_window_over_its_limit_is_counted_and_never_cut_silently():
    game = records()[0]
    recs = [_event("TurnBegan", 1, turnOwner={"pi": 0}, turnNumber=1)]
    recs += [_event("Shuffle", 1, player={"pi": 0}) for _ in range(9)] + [_ask(1, 1)]
    reader = store.SeatReader(game, 0, max_history=4)
    (pos,) = _feed(reader, recs)
    assert len(pos.history) == 4 and pos.cut == 6
    assert reader.counts["history_cut_events"] == 6 and reader.counts["history_cut_asks"] == 1
    enc = encode.Encoder(tables(), track_paths=True)
    enc.encode(pos)
    assert enc.paths["num:history.cut"] == 1           # and the network is told


def test_asks_of_one_callback_with_no_event_between_are_one_declaration():
    """A block is an ask for each creature and the engine judges it whole: no event tells the seat
    what it answered for the first blocker when it is asked about the second."""
    game = records()[0]
    blk = "declareBlockers(Player,Combat)"

    def block(s: int) -> list[dict]:
        ask = _ask(s, 3, blk, form="set", step="blocker", min=0, max=1, subj={"e": 50 + s},
                   opts=[{"id": {"e": 70}}, {"id": {"e": 71}}])
        ask["obs"]["ents"] = [{"e": e, "n": "x", "z": "battlefield", "c": 0} for e in (51, 52, 53, 70, 71)]
        return [ask, {"k": "ret", "s": s, "by": "model", "ans": {"picks": [s % 2]},
                      "mdl": {"logp": [-0.1, 0.0], "temp": 1.0}}]

    recs = block(1) + block(2) + [_event("Shuffle", 3, player={"pi": 0})] + block(3)
    pos = _feed(store.SeatReader(game, 0), recs)
    assert [len(p.pending) for p in pos] == [0, 1, 0]
    assert pos[1].pending[0]["step"] == "blocker" and len(pos[1].pending[0]["picks"]) == 1


# --- the encoder --------------------------------------------------------------------


def _same(a: encode.Encoded, b: encode.Encoded) -> bool:
    return encode.same_input(a, b)


def test_every_position_of_the_fixture_encodes_and_points_at_its_options():
    enc = encode.Encoder(tables())
    n = 0
    for seat in (0, 1):
        for p in positions(seat):
            if "obs" not in p.ask:
                continue
            e = enc.encode(p)
            n += 1
            assert len(e.opt_tok) == len(p.ask.get("opts", []))
            assert e.leaf_tok.max() < e.n_tok and len(set(e.opt_tok.tolist())) == len(e.opt_tok)
    assert n and enc.counts["positions"] == n


def test_a_field_with_no_rule_is_refused_and_never_dropped():
    pos = next(p for p in positions(0) if "obs" in p.ask and p.ask.get("opts"))
    enc = encode.Encoder(tables())
    for where, change in [
        ("ask", lambda a: a.__setitem__("new_field", 1)),
        ("glob", lambda a: a["obs"]["glob"].__setitem__("new_field", 1)),
        ("player", lambda a: a["obs"]["players"][0].__setitem__("new_field", 1)),
        ("card", lambda a: a["obs"]["ents"][0].__setitem__("new_field", 1)),
        ("option", lambda a: a["opts"][0].__setitem__("new_field", 1)),
        ("observation", lambda a: a["obs"].__setitem__("new_part", [])),
        ("condition", lambda a: a.__setitem__("cond", {"new_cond": 1})),
    ]:
        ask = copy.deepcopy(pos.ask)
        change(ask)
        with pytest.raises(encode.Unread, match="no rule"):
            enc.encode(store.Position(pos.seat, pos.s, pos.header, ask, pos.history, pos.pending))


def _scalars(v, path=()):
    if isinstance(v, dict):
        for k, x in v.items():
            yield from _scalars(x, path + (k,))
    elif isinstance(v, list):
        for i, x in enumerate(v):
            yield from _scalars(x, path + (i,))
    else:
        yield path


def test_every_scalar_the_seat_is_given_changes_the_encoding():
    """Nothing is dropped silently: change one scalar of a position and the arrays change. The
    exemptions are names with no content of their own (scripts/v2_reader_check.py lists them)."""
    enc = encode.Encoder(tables())
    exempt_last = {"e", "act", "p", "stops"}
    checked = 0
    for pos in positions(0):
        if "obs" not in pos.ask:
            continue
        base = enc.encode(pos)
        whole = {"header": pos.header, "ask": pos.ask, "history": pos.history, "pending": pos.pending}
        for path in _scalars(whole):
            if path[-1] in exempt_last or "stops" in path or (len(path) > 1 and path[-2] == "blk"):
                continue
            x = whole
            for k in path:
                x = x[k]
            news = [not x] if isinstance(x, bool) else [x + 1, 0 if x else 7] if isinstance(
                x, (int, float)) else [str(x) + "~"]
            seen = False
            for new in news:
                other = copy.deepcopy(whole)
                tgt = other
                for k in path[:-1]:
                    tgt = tgt[k]
                tgt[path[-1]] = new
                try:
                    seen = not _same(base, enc.encode(store.Position(
                        pos.seat, pos.s, other["header"], other["ask"], other["history"],
                        other["pending"])))
                except (encode.Unread, encode.OverLimit, KeyError, TypeError, ValueError):
                    seen = True                        # refused: the changed value was read
                if seen:
                    break
            assert seen, f"ask {pos.s}: {path} is read by nothing"
            checked += 1
    assert checked > 300


def test_a_position_over_a_registered_limit_is_refused_whole():
    pos = next(p for p in positions(0) if "obs" in p.ask)
    with pytest.raises(encode.OverLimit):
        encode.Encoder(tables(), encode.Limits(tokens=3)).encode(pos)


def test_a_name_or_a_key_outside_its_table_is_counted_and_still_encoded():
    pos = next(p for p in positions(0) if "obs" in p.ask and p.ask.get("opts"))
    full, empty = encode.Encoder(tables()), encode.Encoder(encode.Tables({}, {}))
    a, b = full.encode(pos), empty.encode(pos)
    assert a.n_leaves == b.n_leaves                    # the same leaves, as symbols of their own
    assert empty.counts["name_outside_table"] > 0 and (b.leaf_kind == encode.CARD).sum() == 0


def test_a_split_card_is_read_by_its_first_face():
    """The card table names a split card by its first face, and a frame spells it "A // B"."""
    t = tables()
    pos = next(p for p in positions(0) if "obs" in p.ask and any(c.get("n") in t.card_row for c in p.ask["obs"]["ents"]))
    name = next(c["n"] for c in pos.ask["obs"]["ents"] if c.get("n") in t.card_row)
    ask = json.loads(json.dumps(pos.ask).replace(json.dumps(name), json.dumps(f"{name} // Other Half")))
    one, two = encode.Encoder(t), encode.Encoder(t)
    a, b = one.encode(pos), two.encode(dataclasses.replace(pos, ask=ask))
    assert (a.leaf_kind == encode.CARD).sum() == (b.leaf_kind == encode.CARD).sum() > 0
    assert one.counts["name_outside_table"] == two.counts["name_outside_table"]


def test_players_are_given_relative_to_the_seat():
    """The two seats of one frame read their own life under the same path."""
    enc = encode.Encoder(tables(), track_paths=True)
    for seat in (0, 1):
        pos = next(p for p in positions(seat) if "obs" in p.ask)
        enc.paths.clear()
        e = enc.encode(pos)
        assert enc.paths["sym:player"] == 2
        own = enc._path("player='p0'")
        assert any((e.leaf_path == np.asarray(own)).all(1))


def test_a_list_of_records_keeps_which_value_goes_with_which_record():
    """A token is the sum of its leaves, so two records of one list must not
    share their paths: commander damage of 20 from one commander and 1 from
    another is not 1 and 20 (the outside review of 12-17, finding 3)."""
    enc = encode.Encoder(tables())
    pos = next(p for p in positions(0) if "obs" in p.ask)

    def with_damage(pairs) -> encode.Encoded:
        mine = copy.deepcopy(pos)
        mine.ask["obs"]["players"][0]["cdmg"] = [{"e": e, "n": n} for e, n in pairs]
        return enc.encode(mine)

    one, other = with_damage([(1, 20), (2, 1)]), with_damage([(1, 1), (2, 20)])
    assert not encode.same_input(one, other)
    assert encode.same_input(one, with_damage([(1, 20), (2, 1)]))
    # a list of plain values is a set: its order is no part of the input
    def with_set(values) -> encode.Encoded:
        mine = copy.deepcopy(pos)
        mine.ask["obs"]["players"][0]["lost"] = values
        return enc.encode(mine)

    assert encode.same_input(with_set(["a", "b"]), with_set(["b", "a"]))
    assert not encode.same_input(with_set(["a", "b"]), with_set(["a", "c"]))


def test_a_value_of_a_shape_its_rule_does_not_expect_is_refused_as_unread():
    enc = encode.Encoder(tables())
    pos = next(p for p in positions(0) if "obs" in p.ask)
    for where, change in (("glob", {"ap": None}), ("glob", {"turn": [1]}), ("players", {"cnt": [1]})):
        mine = copy.deepcopy(pos)
        target = mine.ask["obs"][where] if where == "glob" else mine.ask["obs"][where][0]
        target.update(change)
        with pytest.raises(encode.Unread):
            enc.encode(mine)
    enc.encode(pos)                                    # the encoder is whole after a refusal


def test_a_symbol_keeps_its_values_type():
    enc = encode.Encoder(tables())
    pos = next(p for p in positions(0) if "obs" in p.ask)

    def with_value(v) -> encode.Encoded:
        mine = copy.deepcopy(pos)
        mine.ask["obs"]["players"][0]["lost"] = v
        return enc.encode(mine)

    assert not encode.same_input(with_value(True), with_value("True"))
    assert not encode.same_input(with_value(None), with_value("None"))


# --- answers as decoder steps ---------------------------------------------------------


def test_an_answers_steps_are_the_contracts_decoder_steps():
    for seat in (0, 1):
        for p in positions(seat):
            if p.ask["form"] == "number" or not p.answer:
                continue
            picks = p.answer["ans"]["picks"]
            steps = B.pick_steps(p.ask, picks)
            assert len(steps) == C.decoder_steps(p.ask, picks)
            assert all(s.label in s.open for s in steps)


def test_an_answer_the_ask_does_not_allow_is_refused():
    ask = {"form": "set", "opts": [{"id": {"e": 1}}, {"id": {"e": 2}}], "min": 1, "max": 2}
    with pytest.raises(B.IllegalAnswer):
        B.pick_steps(ask, [])                          # ends too soon
    with pytest.raises(B.IllegalAnswer):
        B.pick_steps(ask, [0, 0])                      # a pick taken twice with no repeat
    assert [s.label for s in B.pick_steps(ask, [1])] == [2, B.STOP]


def test_a_number_of_any_range_is_reached_in_steps_and_never_cut():
    span = 8
    for lo, hi in [(0, 0), (0, 7), (0, 8), (3, 70), (-5, 600), (0, 2**31 - 1)]:
        probes = {lo, hi, (lo + hi) // 2, min(hi, lo + 1), max(lo, hi - 2)}
        for n in probes:
            steps = B.number_steps(lo, hi, n, span)
            a, b = lo, hi
            for s in steps:
                runs = B.number_runs(a, b, span)
                assert len(runs) <= span and runs[0][0] == a and runs[-1][1] == b
                a, b = runs[s.label]
            assert (a, b) == (n, n)
    assert len(B.number_steps(0, 2**31 - 1, 12345, 64)) == 6
    with pytest.raises(B.IllegalAnswer):
        B.number_steps(0, 5, 6, span)


def test_a_number_candidate_tells_the_maximum_from_two_under_it():
    """Contracts 4.1.3: the value alone cannot; the distance to each end and the end flags can."""
    f = B.number_features(B.number_runs(0, 9, 64), 0, 9)
    g = B.number_features(B.number_runs(0, 7, 64), 0, 7)
    assert not np.allclose(f[7], g[7])                 # 7 of 0..9 is not 7 of 0..7
    assert f[9, -1] == 1 and f[7, -1] == 0 and g[7, -1] == 1 and f[0, -2] == 1
