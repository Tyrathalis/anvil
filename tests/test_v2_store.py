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
from tests._v2_runs import frame, records, tables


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
            if "ans" in p.answer:
                assert C.check_answer(p.ask, p.answer["ans"]) == []
        # a fault that applied no answer the ask could hold is a position with no answer to learn
        assert [(p.s, p.answer, p.why) for p in game.positions if "ans" not in (p.answer or {})] == (
            [(20, {"by": "fault"}, "invalid_reply")] if seat == 0 else [])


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
    # A payment's call is two asks with a colour's ask between: the action joins all three.
    assert [len(by_s[s].pending) for s in (25, 26, 27, 28)] == [0, 1, 2, 3]
    assert [x["cb"].split("(")[0] for x in by_s[28].pending] == [
        "chooseSpellAbilityToPlay", "payManaCost", "chooseColor"]


def test_a_calls_earlier_answers_reach_its_later_asks_until_a_redo():
    """The attack of the fixture is declared three times. A step is given the answers of its own call. The
    answers of a refused call reach no later ask, and a step that came to a fault left no answer."""
    by_s = {p.s: p for p in positions(0)}
    assert [len(by_s[s].pending) for s in (16, 17, 18)] == [0, 1, 2]
    assert [x["step"] for x in by_s[18].pending] == ["attackers", "defender"]
    assert [len(by_s[s].pending) for s in (19, 20)] == [0, 1]          # after the redo: the new call's own
    assert by_s[20].pending[0]["catt"] == 1 and by_s[20].pending[0]["ci"] == 0
    assert [len(by_s[s].pending) for s in (21, 22)] == [0, 1]          # the faulted step is no answer
    assert by_s[29].pending == []                                       # another call starts with none


def _event(kind: str, t: int, **f) -> dict:
    return {"k": "ev", "c": 0, "s": 0, "t": t, "ph": "MAIN1", "kind": kind, "f": f}


def _ask(s: int, t: int, cb: str = "confirmAction(SpellAbility,PlayerActionConfirmMode,String,List,Card,Map)",
         **more) -> dict:
    obs = {"glob": {"turn": t, "ph": "MAIN1", "ap": 0},
           "players": [{"life": 40, "hand": 0, "lib": 9, "cmdcast": [0]} for _ in range(2)],
           "ents": [], "stack": []}
    return {"k": "dec", "s": s, "t": t, "ph": "MAIN1", "p": 0, "cb": cb, "form": "yes_no",
            "opts": [{"id": {"lit": "no"}}, {"id": {"lit": "yes"}}], "min": 1, "max": 1, "obs": obs,
            "call": s, "ci": 0, **more}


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


def test_the_asks_of_one_engine_call_are_one_declaration():
    """A block is an ask for each creature and the engine judges it whole: no event tells the seat
    what it answered for the first blocker when it is asked about the second. The asks are joined by
    their call: an event or an ask of another call may stand between them, and a
    refused call's answers reach no later ask."""
    game = records()[0]
    blk = "declareBlockers(Player,Combat)"

    def block(s: int, call: int, ci: int, **more) -> list[dict]:
        ask = _ask(s, 3, blk, form="set", step="blocker", min=0, max=1, subj={"e": 50 + s},
                   opts=[{"id": {"e": 70}}, {"id": {"e": 71}}], call=call, ci=ci, **more)
        ask["obs"]["ents"] = [{"e": e, "n": "x", "z": "battlefield", "c": 0} for e in (51, 52, 53, 54, 55, 70, 71)]
        return [ask, {"k": "ret", "s": s, "by": "model", "ans": {"picks": [s % 2]},
                      "mdl": {"logp": [-0.1, 0.0], "temp": 1.0}}]

    other = [_ask(9, 3, call=8), {"k": "ret", "s": 9, "by": "model", "ans": {"picks": [0]},
                                  "mdl": {"logp": [-0.1], "temp": 1.0}}]
    redo = {"k": "mark", "m": "redo", "s": 3, "t": 3, "call": 7, "p": 0, "why": "refused"}
    recs = (block(1, 7, 0) + block(2, 7, 1) + [_event("Shuffle", 3, player={"pi": 0})] + other
            + block(3, 7, 2) + [redo] + block(4, 10, 0, catt=1) + block(5, 10, 1, catt=1))
    pos = _feed(store.SeatReader(game, 0), recs)
    assert [len(p.pending) for p in pos] == [0, 1, 2, 3, 1, 2]          # call 8 is of the same resolution, and call 7 went
    assert pos[1].pending[0]["step"] == "blocker" and len(pos[1].pending[0]["picks"]) == 1
    # another seat's redo of a call with the same id takes nothing from this seat
    reader = store.SeatReader(game, 0)
    pos = _feed(reader, block(1, 7, 0) + [{**redo, "p": 1}] + block(2, 7, 1))
    assert [len(p.pending) for p in pos] == [0, 1]


def test_an_actions_answers_go_with_the_mark_that_closes_it():
    game = records()[0]
    pri = "chooseSpellAbilityToPlay()"

    def step(s: int, ai: int) -> list[dict]:
        ask = _ask(s, 3, pri if ai == 0 else "confirmAction(SpellAbility,PlayerActionConfirmMode,String,List,Card,Map)",
                   act=4, ai=ai, att=0)
        if ai == 0:
            ask.update(form="one", opts=[{"id": {"lit": "pass"}}, {"id": {"lit": "none"}}])
        return [ask, {"k": "ret", "s": s, "by": "model", "ans": {"picks": [1]}, "mdl": {"logp": [-0.1], "temp": 1.0}}]

    for mark in ("commit", "undo", "rollback"):
        close = {"k": "mark", "m": mark, "s": 2, "t": 3, "act": 4, "att": 0, "p": 0, "why": "x"}
        late = _ask(3, 3, act=4, ai=2, att=0)          # no frame holds it; the reader's rule is what is shown
        pos = _feed(store.SeatReader(game, 0), step(1, 0) + step(2, 1) + [close, late])
        assert [len(p.pending) for p in pos] == [0, 1, 0], mark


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
            assert e.leaf_tok.max() < e.n_tok + e.n_loose and len(set(e.opt_tok.tolist())) == len(e.opt_tok)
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
    exempt_last = {"e", "act", "call", "par", "p", "stops"}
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
    another is not 1 and 20 (the outside review of 12-17, finding 3). Each
    entry is read under its commander's owner and place, so the list's order
    is no part of the input."""
    enc = encode.Encoder(tables())
    pos = next(p for p in positions(0) if "obs" in p.ask)

    def with_damage(rows) -> encode.Encoded:
        mine = copy.deepcopy(pos)
        mine.ask["obs"]["players"][0]["cdmg"] = [{"o": o, "k": k, "n": n} for o, k, n in rows]
        return enc.encode(mine)

    one, other = with_damage([(0, 0, 20), (1, 0, 1)]), with_damage([(0, 0, 1), (1, 0, 20)])
    assert not encode.same_input(one, other)
    assert encode.same_input(one, with_damage([(1, 0, 1), (0, 0, 20)]))
    assert not encode.same_input(with_damage([(1, 0, 5)]), with_damage([(1, 1, 5)]))     # a partner's damage
    # a list of plain values is a set: its order is no part of the input
    def with_set(values) -> encode.Encoded:
        mine = copy.deepcopy(pos)
        mine.ask["obs"]["players"][0]["lost"] = values
        return enc.encode(mine)

    assert encode.same_input(with_set(["a", "b"]), with_set(["b", "a"]))
    assert not encode.same_input(with_set(["a", "b"]), with_set(["a", "c"]))


# --- the fields of interface version 5 ---------------------------------------------------


def _paths(pos: store.Position) -> tuple[encode.Encoder, encode.Encoded]:
    enc = encode.Encoder(tables(), track_paths=True)
    return enc, enc.encode(pos)


def test_a_stack_option_points_at_the_entry_at_its_place_and_no_other_of_its_host():
    """Two entries of the fixture's stack have one host. Each option's pointer is to the entry at the
    option's place, counted from the bottom of a stack the observation lists from the top."""
    pos = next(p for p in positions(0) if p.s == 6)
    enc, e = _paths(pos)
    ents, stack = pos.ask["obs"]["ents"], pos.ask["obs"]["stack"]
    path = np.asarray(enc._path("opt.id.e"))
    rows = {}
    for opt, tok in zip(pos.ask["opts"], e.opt_tok.tolist()):
        at_tok = (e.leaf_tok == tok) & (e.leaf_kind == encode.PTR) & (e.leaf_path == path).all(1)
        (rows[opt["id"]["at"]],) = e.leaf_row[at_tok].tolist()
    assert rows == {at: len(ents) + len(stack) - 1 - at for at in (0, 1, 2)}
    assert stack[len(stack) - 1 - 1]["e"] == stack[len(stack) - 1 - 2]["e"]      # the two of one host
    # an entry's target that is another entry is the same pointer
    target = np.asarray(enc._path("stack.nodes[0].tgt[0].e"))
    aimed = e.leaf_row[(e.leaf_kind == encode.PTR) & (e.leaf_path == target).all(1)].tolist()
    assert aimed == [len(ents) + len(stack) - 1 - 0]


def test_what_is_left_to_pay_is_read_as_counts_and_not_by_place():
    pos = next(p for p in positions(0) if p.s == 7)
    enc, base = _paths(pos)
    assert {k for k in enc.paths if "need" in k} == {
        "num:ask.need.sy:mana:U", "num:ask.need.sy:mana:U/P", "num:ask.need.generic"}
    turned = copy.deepcopy(pos)
    turned.ask["need"].reverse()
    assert encode.same_input(base, encode.Encoder(tables()).encode(turned))
    twice = copy.deepcopy(pos)
    twice.ask["need"].append({"sy": "U", "sp": "mana"})
    assert not encode.same_input(base, encode.Encoder(tables()).encode(twice))
    # every kind of source is an option the decoder can point at: an ability, mana in the pool, life
    kinds = sorted(C.identity_kind(o["id"]) for o in pos.ask["opts"])
    assert kinds == ["ability", "ability", "literal", "symbol"] and len(set(base.opt_tok.tolist())) == 4
    assert enc.paths["sym:opt.id.sy:mana"] == 1 and enc.paths["sym:opt.id.lit"] == 1
    assert enc.paths["num:opt.f.n"] == 1                # the merged sources' count


def test_an_ask_inside_a_payment_is_given_what_is_left_to_pay():
    """Interface version 6, point 15 (`O-189`): a colour asked for a source inside a payment is given the
    payment's `need` as its last step left it, read up `par`; a payment's own step keeps its own `need`."""
    by_s = {p.s: p for p in positions(0)}
    colour = by_s[27]
    assert colour.ask["cb"].startswith("chooseColor") and "need" not in colour.ask
    assert colour.paying == [by_s[26].ask["need"]]
    assert by_s[26].paying == [] and by_s[28].paying == [], "a payment's step keeps its own need"
    assert all(p.paying == [] for p in positions(0) if p.s not in (27,))
    enc, base = _paths(colour)
    assert {k for k in enc.paths if "paying" in k} == {
        "sym:ask.paying.0", "num:ask.paying.0.sy:mana:U", "num:ask.paying.0.generic"}
    more = copy.deepcopy(colour)
    more.paying[0] = more.paying[0] + [{"sy": "B", "sp": "mana"}]
    assert not encode.same_input(base, encode.Encoder(tables()).encode(more))
    # a payment inside another: the inner need apart from the outer, the nearest first
    recs = records()
    at = next(i for i, r in enumerate(recs) if r["k"] == "dec" and r["s"] == 27)
    inner = {**copy.deepcopy(recs[at - 2]), "s": 1000, "call": 900, "par": 22, "ci": 0,
             "need": [{"num": 3}]}
    nested = {**copy.deepcopy(recs[at]), "s": 1001, "call": 901, "par": 900}
    ret = next(r for r in recs if r["k"] == "ret" and r["s"] == 26)
    recs[at + 2:at + 2] = [inner, {**ret, "s": 1000}, nested]
    fr = store.Frame("fixture", "w", 0, recs)
    got = {p.s: p for p in store.read_seat(fr, 0).positions}
    assert got[1000].paying == [by_s[26].ask["need"]], "a payment inside another is given the outer's need"
    assert got[1001].paying == [[{"num": 3}], by_s[26].ask["need"]]


def test_a_phased_out_permanent_and_commander_damage_reach_the_input():
    pos = next(p for p in positions(0) if p.s == 16)
    enc, base = _paths(pos)
    assert enc.paths["sym:card.ph"] == 1
    assert enc.paths["num:player.cdmg.p0.0"] == 1 and enc.paths["num:player.cdmg.p1.0"] == 1
    here = copy.deepcopy(pos)
    next(c for c in here.ask["obs"]["ents"] if c.get("ph")).pop("ph")
    assert not encode.same_input(base, encode.Encoder(tables()).encode(here))
    # the other seat reads the same damage under the other relative seat
    theirs = next(p for p in positions(1) if "obs" in p.ask and any("cdmg" in x for x in p.ask["obs"]["players"]))
    enc1, _ = _paths(theirs)
    assert enc1.paths["num:player.cdmg.p0.0"] == 1 and enc1.paths["num:player.cdmg.p1.0"] == 1


def test_the_settings_of_the_asks_and_a_calls_counts_reach_the_input():
    pos = next(p for p in positions(0) if p.s == 20)
    enc, _ = _paths(pos)
    assert enc.paths["sym:header.asks.plain_taps"] == 1 and enc.paths["sym:header.asks.cost_order"] == 1
    assert enc.paths["num:ask.ci"] == 1 and enc.paths["num:ask.catt"] == 1
    assert enc.paths["sym:event.of_call"] >= 1          # the refused call's record is in the history
    assert [e["kind"] for e in pos.history if "call" in e] == [store.REFUSED]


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
            if p.ask["form"] == "number" or not p.answer or "ans" not in p.answer:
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


# --- interface version 7 -----------------------------------------------------------


def _choice(s: int, call: int, form: str, opts: list[dict], picks: list[int], **more) -> list[dict]:
    ask = _ask(s, 3, more.pop("cb", "chooseCardsForEffect(CardCollectionView,SpellAbility,String,int,int,boolean,Map)"),
               form=form, opts=opts, min=len(picks), max=len(picks), call=call, ci=0, **more)
    ask["obs"]["ents"] = [{"e": e, "n": f"card {e}", "z": "battlefield", "c": 0} for e in range(50, 60)]
    return [ask, {"k": "ret", "s": s, "by": "model", "ans": {"picks": picks},
                  "mdl": {"logp": [-0.1] * len(picks), "temp": 1.0}}]


CARDS = [{"id": {"e": e}} for e in (50, 51, 52)]


def test_the_answers_of_one_resolution_are_given_as_pending():
    """Two asks of one resolution are two engine calls, and no event need tell the second what the first
    answered. An ability that resolved, or a priority ask, ends the stretch."""
    game = records()[0]
    resolved = _event("SpellResolved", 3, spell={"e": 50, "n": "card 50"}, hasFizzled=False)
    first, second = _choice(1, 7, "one", CARDS, [0], host=57), _choice(2, 8, "one", CARDS, [1], host=57, ak="a" * 16)
    priority = _ask(5, 3, "chooseSpellAbilityToPlay()", form="one", opts=[{"id": {"lit": "pass"}}], call=9)
    for between, want in (([], 1), ([resolved], 0), ([priority], 0)):
        pos = _feed(store.SeatReader(game, 0), first + between + second)
        assert len(pos[-1].pending) == want
    pos = _feed(store.SeatReader(game, 0), first + second)
    assert pos[1].pending[0]["cb"].startswith("chooseCardsForEffect") and len(pos[1].pending[0]["picks"]) == 1


def test_a_single_pick_nested_in_a_set_ask_does_not_show_the_set_its_answer():
    """The heuristic answers some set asks by asking itself for single cards. The set's label holds that pick."""
    game = records()[0]
    single = _choice(1, 7, "one", CARDS[:2], [0], host=57, ak="a" * 16)
    whole = _choice(2, 8, "set", CARDS, [0, 2], host=57, ak="a" * 16)
    reader = store.SeatReader(game, 0)
    assert [len(p.pending) for p in _feed(reader, single + whole)] == [0, 0]
    assert reader.counts["nested_single_withheld"] == 1
    # another ability's set over the same cards is another question
    other = _choice(2, 8, "set", CARDS, [0, 2], host=57, ak="b" * 16)
    assert [len(p.pending) for p in _feed(store.SeatReader(game, 0), single + other)] == [0, 1]


def test_a_pending_set_shows_its_cards_and_not_the_order_they_were_picked_in():
    """A scry keeps a set and then orders it: the order the set was given in was the order's own label."""
    game = records()[0]
    order = _choice(2, 7, "order", CARDS, [2, 0, 1])
    seen = [_feed(store.SeatReader(game, 0), _choice(1, 7, "set", CARDS, list(picks)) + order)[1].pending
            for picks in ((2, 0, 1), (0, 1, 2), (1, 2, 0))]
    assert seen[0] == seen[1] == seen[2] and len(seen[0][0]["picks"]) == 3
    # an order's own picks keep their order
    kept = [_feed(store.SeatReader(game, 0), _choice(1, 7, "order", CARDS, list(picks)) + order)[1].pending
            for picks in ((2, 0, 1), (0, 1, 2))]
    assert kept[0] != kept[1]


def test_an_answer_that_gives_no_label_says_why_and_keeps_its_place():
    by_s = {p.s: p for seat in (0, 1) for p in positions(seat)}
    assert {s: p.unlearned for s, p in by_s.items() if p.unlearned}.items() >= {
        42: "replay_failed:illegal", 43: "reads_hidden"}.items()
    assert all(by_s[s].unlearned is None for s in (39, 40, 41, 44, 45, 46, 47))
    assert by_s[42].stood and by_s[42].answer is not None
    cut = [s for s, p in by_s.items() if "trunc" in p.ask]
    assert cut and all(by_s[s].unlearned.startswith("trunc:") for s in cut)


@pytest.mark.parametrize("why, kept", [
    ("illegal", False), ("not_played", False), ("unlisted", False),
    ("unlike:stack", True), ("unanswered:announceRequirements", True)])
def test_the_pick_of_a_play_whose_replay_failed_is_a_label(why, kept):
    """O-221: the seat chose the play, whatever its replay could not say of the asks inside it."""
    game, rs = records()[0], copy.deepcopy(records())
    mark = next(r for r in rs if r["k"] == "mark" and r["m"] == "replay_failed")
    mark["why"] = why
    reader = store.SeatReader(game, mark["p"])
    for r in rs[1:]:
        reader.take(r)
    assert reader.unlearned.get(mark["from"]) == (None if kept else f"replay_failed:{why}")
    assert reader.counts["replay_failed_pick_kept"] == kept


def test_the_asks_inside_a_play_whose_replay_failed_stay_no_labels():
    """The mark is widened over a whole play of several asks: its first, the priority pick, alone is kept. A
    declaration's first ask is no pick of a play, and a cut menu stays no label."""
    rs = copy.deepcopy(records())
    by_act: dict = {}
    for r in rs:
        if r["k"] == "dec" and "act" in r:
            by_act.setdefault((r["p"], r["act"]), []).append(r)
    (p, _), asks = next((k, v) for k, v in by_act.items() if len(v) > 1 and store.C.task_of(v[0]) == store.PRIORITY_TASK)
    mark = {"k": "mark", "m": "replay_failed", "s": asks[-1]["s"], "from": asks[0]["s"], "t": asks[-1]["t"], "p": p,
            "why": "unlike:stack"}

    def unlearned(first):
        reader = store.SeatReader(rs[0], p)
        for r in rs[1:]:
            reader.take(r)
            if r["k"] == "ret" and r["s"] == asks[-1]["s"]:
                reader.take({**mark, "from": first})
        return reader.unlearned
    whole = unlearned(asks[0]["s"])
    assert asks[0]["s"] not in whole and all(whole[a["s"]] == "replay_failed:unlike:stack" for a in asks[1:])
    assert unlearned(asks[1]["s"])[asks[1]["s"]] == "replay_failed:unlike:stack"
    asks[0]["trunc"] = {"why": "closed_whole"}
    assert unlearned(asks[0]["s"])[asks[0]["s"]] == "trunc:closed_whole"



def test_a_stack_entrys_nodes_are_read_with_their_targets():
    pos = next(p for p in positions(0) if p.s == 44)
    enc, base = _paths(pos)
    (entry,) = [s for s in pos.ask["obs"]["stack"] if "nodes" in s][:1]
    assert {"num:stack.x", "num:stack.nodes[0].tgt[0].div", "num:stack.nodes[0].tgt[1].div"} <= set(enc.paths)
    assert enc.paths["ptr:stack.nodes[0].tgt[0].e"] >= 1
    assert any(p.startswith("num:stack.paid.") for p in enc.paths)
    for change in (lambda n: n["tgt"].reverse(), lambda n: n["div"].reverse(), lambda n: n.update(ak="0" * 16)):
        other = copy.deepcopy(pos)
        change(next(s for s in other.ask["obs"]["stack"] if "nodes" in s)["nodes"][0])
        assert not encode.same_input(base, encode.Encoder(tables()).encode(other))
    assert entry["nodes"][0]["div"] == [1, 4]


def test_an_events_stack_target_is_no_pointer_to_the_present_stack():
    """`at` in an event is the place an entry had then. The entry that stands there now is another."""
    pos = copy.deepcopy(next(p for p in positions(0) if p.s == 6))
    top = pos.ask["obs"]["stack"][0]
    pos.history = [{"t": 1, "ph": "MAIN1", "kind": "SpellAbilityCast", "f": {
        "nodes": [{"ak": "a" * 16, "tgt": [{"e": 9999, "ns": "stack", "at": 0}]}]}}]
    enc, _ = _paths(pos)
    path = "event.f:SpellAbilityCast.nodes[0].tgt[0]"
    assert enc.paths[f"sym:{path}.e"] == 1 and enc.paths[f"num:{path}.at"] == 1 and f"ptr:{path}.e" not in enc.paths
    pos.history[0]["f"]["nodes"][0]["tgt"][0]["e"] = top["e"]
    enc, _ = _paths(pos)
    assert enc.paths[f"ptr:{path}.e"] == 1


def test_a_reference_to_a_stack_entry_that_left_is_read_as_its_card():
    """What a counterspell hit is off the stack once it resolves, and its card is still in the observation (the
    review of 12-23, finding 5: 3,940 of 4,231 such references were read as absent). An event's reference and a
    pending answer's alike: two cards give two inputs."""
    base = copy.deepcopy(next(p for p in positions(0) if p.s == 45))
    a, b = [c["e"] for c in base.ask["obs"]["ents"] if "e" in c and c["z"] == "battlefield"][:2]
    hosts = [s.get("e") for s in base.ask["obs"]["stack"]]
    assert a not in hosts and b not in hosts

    before = _paths(base)[0].counts["reference_not_in_observation"]     # the fixture's own

    def event(pos, e):
        pos.history = [{"t": 1, "ph": "MAIN1", "kind": "SpellAbilityCast", "f": {
            "nodes": [{"ak": "a" * 16, "tgt": [{"e": e, "ns": "stack", "at": 0}]}]}}]

    def pending(pos, e):
        pos.pending = [{"cb": "chooseTargetsFor(SpellAbility)", "form": "set", "picks": [{"id": {"e": e, "ns": "stack", "at": 0}}]}]

    for write, path in ((event, "event.f:SpellAbilityCast.nodes[0].tgt[0].e"), (pending, "pending.pick.id.e")):
        got = []
        for e in (a, b):
            pos = copy.deepcopy(base)
            write(pos, e)
            enc, out = _paths(pos)
            assert enc.paths[f"ptr:{path}"] == 1 and enc.paths[f"sym:{path}"] == 1 and enc.counts["stack_entry_gone"] == 1
            assert enc.counts["reference_not_in_observation"] <= before
            got.append(out)
        assert not encode.same_input(*got)


def test_an_earlier_pick_that_left_the_observation_keeps_its_name():
    """A card put on the bottom of a library is in no later observation, and an answer names it by its alias alone."""
    game = records()[0]
    recs = _choice(1, 7, "set", CARDS, [0, 2]) + _choice(2, 7, "one", CARDS[1:2], [0])
    recs[2]["ci"] = 1
    recs[2]["obs"]["ents"] = [c for c in recs[2]["obs"]["ents"] if c["e"] != 50]
    pending = _feed(store.SeatReader(game, 0), recs)[1].pending
    names = [p["id"].get("n") for p in pending[0]["picks"]]
    assert sorted(names, key=str) == [None, "card 50"]          # the other is read by its alias, as before


def test_partner_commanders_are_named_by_place_and_a_chosen_name_by_the_card_table():
    pos = copy.deepcopy(next(p for p in positions(0) if p.s == 45))
    pos.header = {**pos.header, "cmd": [["Counterspell", "Thundering Falls"], []]}
    base = encode.Encoder(tables()).encode(pos)
    turned = copy.deepcopy(pos)
    turned.header["cmd"][0].reverse()
    assert not encode.same_input(base, encode.Encoder(tables()).encode(turned))
    card = next(c for c in pos.ask["obs"]["ents"] if "e" in c)
    card["cho"] = {"nam": ["Counterspell"], "typ": "Elf"}
    enc, _ = _paths(pos)
    assert enc.paths["card:card.cho.nam[]"] == 1 and enc.paths["sym:card.cho.typ"] == 1


def test_a_long_list_of_shown_cards_shares_no_place():
    """A list of references is a set of pointers: past 32 cards the places ran together."""
    pos = copy.deepcopy(next(p for p in positions(0) if p.s == 45))
    pos.history = [{"t": 1, "ph": "MAIN1", "kind": "Shown", "f": {
        "cards": [{"e": 1000 + i, "n": f"card {i}"} for i in range(60)]}}]
    enc, _ = _paths(pos)
    assert enc.counts["list_place_shared"] == 0
    assert enc.paths["sym:event.f:Shown.cards[].n"] == 60


def test_another_faces_name_is_read_from_its_cards_row(tmp_path):
    """A card is named by the face that is up. The table has a row for the front, whose text holds both faces."""
    (tmp_path / "p-emb.json").write_text(json.dumps({"names": ["Counterspell", "Fable", "Reflection Too"]}))
    (tmp_path / "a.json").write_text(json.dumps({"keys": []}))
    stems = tmp_path / "p-emb", tmp_path / "a"
    assert encode.Tables.load(*stems).face_row == {}
    (tmp_path / "p-texts.json").write_text(json.dumps({
        "Counterspell": "Name: Counterspell\nCost: {U}{U}",
        "Fable": "Name: Fable\nText: x\n--- other face ---\nName: Reflection\nCost: no cost"
                 "\n--- other face ---\nName: Reflection Too"}))
    t = encode.Tables.load(*stems)
    assert t.face_row == {"Reflection": 1}                  # a face with a row of its own keeps it
    pos = copy.deepcopy(next(p for p in positions(0) if p.s == 45))
    card = next(c for c in pos.ask["obs"]["ents"] if "n" in c)
    seen = {}
    for name in ("Fable", "Reflection", "Nobody"):
        card["n"] = name
        enc = encode.Encoder(t, track_paths=True)
        seen[name] = encode.network_input(enc.encode(pos))
        assert enc.paths["card:card.n.other_face"] == (name == "Reflection") == enc.counts["name_of_another_face"]
    assert len(set(seen.values())) == 3


def test_a_cost_of_nothing_is_not_read_as_no_cost():
    """`need` of a cost of X alone whose X is 0 is the one number 0 (interface version 7)."""
    pos = copy.deepcopy(next(p for p in positions(0) if p.ask.get("need")))
    enc, seen = encode.Encoder(tables()), set()
    for need in ([{"num": 0}], [{"num": 1}], None):
        pos.ask.pop("need", None)
        if need is not None:
            pos.ask["need"] = need
        seen.add(encode.network_input(enc.encode(pos)))
    assert len(seen) == 3
