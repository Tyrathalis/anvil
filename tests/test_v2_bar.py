"""The bar's lines 18 to 21 (`anvil.v2.check.bar`): each check fails on the fault of version 6 it is for."""

from __future__ import annotations

import collections
import copy
import itertools
import json
import sys

import pytest

from anvil.v2 import contract as C
from anvil.v2 import encode, store, stream, train
from anvil.v2.check import (
    answers,
    bar,
    bar_self_test,
    facts,
    frames,
    given,
    rules,
    surfaces,
    words,
    writer,
)
from anvil.v2.check.found import Found
from tests import _v2_runs

FRAME = _v2_runs.records()


def tables() -> encode.Tables:
    return given.every_row_tables()


def frame() -> list[dict]:
    return copy.deepcopy(FRAME)


# --- line 18 -----------------------------------------------------------------------


def _scry(order: list[int], n: int = 1) -> list[dict]:
    """A seat keeps three cards of a scry and then orders them, n times."""
    obs = {"glob": {"turn": 3, "ph": "MAIN1", "ap": 0},
           "players": [{"life": 40, "hand": 0, "lib": 9, "cmdcast": [0]} for _ in range(2)],
           "ents": [{"e": 50 + i, "n": f"card {i}", "z": "library", "c": 0, "vis": [0], "top": i} for i in range(3)],
           "stack": []}
    opts = [{"id": {"e": 50 + i}} for i in range(3)]
    out = [copy.deepcopy(FRAME[0])]
    for g in range(n):
        for j, (form, step) in enumerate((("set", "keep"), ("order", "order"))):
            s = 2 * g + j
            out += [{"k": "dec", "s": s, "t": 3, "ph": "MAIN1", "p": 0, "cb": "arrangeForScry(CardCollection)",
                     "step": step, "form": form, "opts": opts, "min": 0 if form == "set" else 3, "max": 3,
                     "obs": obs, "call": g, "ci": j},
                    {"k": "ret", "s": s, "by": "stock", "ans": {"picks": order}}]
    return out


def as_version_6(monkeypatch) -> None:
    """Version 6's reader: a pending set gave its picks in the order they were made."""
    kept = store.SeatReader._kept

    def in_pick_order(self, pos, dec):
        d = kept(self, pos, dec)
        d["item"]["picks"] = [pos.ask["opts"][p] for p in pos.answer["ans"]["picks"]]
        return d

    monkeypatch.setattr(store.SeatReader, "_kept", in_pick_order)


def test_the_order_a_scrys_set_was_picked_in_moves_no_input(monkeypatch):
    game = _scry([2, 0, 1])
    bad, n = answers.answer_mutations(game, 0, tables())
    assert bad == [] and n["set answers turned"] == 1 and n["answers changed"] >= 1
    as_version_6(monkeypatch)
    bad, _ = answers.answer_mutations(game, 0, tables())
    assert bad == ["ask 1: its input moved with the order an earlier set was picked in"]


def test_the_screen_reads_the_scrys_order_as_an_answer_that_was_shown(monkeypatch):
    def positions():
        return store.read_seat(store.Frame("", "", 0, [*_scry([2, 0, 1], 30), FRAME[-1]]), 0).positions

    B_, told = answers.names_the_pick(answers.screen(positions()))
    assert not any("pending order" in x for x in B_ + told)
    as_version_6(monkeypatch)
    bad, _ = answers.names_the_pick(answers.screen(positions()))
    assert any(x.startswith("arrangeForScry:order: the last pending order is the answer in 30 of 30 asks") for x in bad)


def test_an_answer_given_to_its_own_ask_is_caught(monkeypatch):
    """A reader that looks ahead: the input of an ask holds the answer the frame gives after it."""
    records = frame()
    assert answers.answer_mutations(records, 0, tables(), tries=30)[0] == []
    ahead: dict[int, str] = {}
    pend, read = store.SeatReader._pending, answers.inputs

    def inputs(rs, seat, tabs):
        ahead.clear()
        ahead.update({r["s"]: json.dumps(r.get("ans")) for r in rs if r["k"] == "ret"})
        return read(rs, seat, tabs)

    monkeypatch.setattr(store.SeatReader, "_pending", lambda self, dec, ask: pend(self, dec, ask) + [
        {"cb": ahead.get(dec["s"], "none")}])
    monkeypatch.setattr(answers, "inputs", inputs)
    assert answers.answer_mutations(records, 0, tables(), tries=30)[0]


def _defenders(shown: bool) -> list[store.Position]:
    """Asks of a recorded seat for an attacker's defender; `shown` is version 6's frame, whose observation was
    taken after the declaration."""
    out = []
    for i in range(30):
        pick = i % 2
        ask = {"cb": "declareAttackers(Player,Combat)", "step": "defender", "form": "one", "min": 1, "max": 1,
               "subj": {"e": 5, "n": "x"}, "opts": [{"id": {"pi": 1}}, {"id": {"pi": 2}}],
               "obs": {"glob": {}, "players": [], "stack": [],
                       "ents": [{"e": 5, "n": "x", "z": "battlefield", "c": 0,
                                 **({"atk": {"pi": 1 + pick}} if shown else {})}]}}
        out.append(store.Position(0, i, {}, ask, [], [], answer={"by": "stock", "ans": {"picks": [pick]}}))
    return out


def test_the_screen_catches_a_defender_the_board_already_shows():
    assert answers.names_the_pick(answers.screen(_defenders(False))) == ([], [])
    (line,), _ = answers.names_the_pick(answers.screen(_defenders(True)))
    assert line.startswith("declareAttackers:defender: 'subject.atk' holds 30 options, 1.000 of them picked")


@pytest.mark.parametrize("where", ["x", "target"])
def test_the_screen_catches_the_new_fields_showing_an_answer(where):
    """Version 7's own risk: a stack entry written whole while its X or its target is still being asked."""
    out = []
    for i in range(42):
        stack = {"e": 9, "c": 0, "ak": "a" * 16}
        if where == "x":
            ask = {"cb": "announceRequirements(SpellAbility,String)", "form": "number", "lo": 0, "hi": 9}
            ans = {"num": i % 10}
            stack["x"] = i % 10
        else:
            ask = {"cb": "chooseTargetsFor(SpellAbility)", "step": "target", "form": "one", "min": 1, "max": 1,
                   "opts": [{"id": {"e": 5}}, {"id": {"pi": 1}}, {"id": {"pi": 0}}]}
            ans = {"picks": [i % 3]}
            stack["nodes"] = [{"ak": "a" * 16, "tgt": [ask["opts"][i % 3]["id"]]}]
        ask["obs"] = {"glob": {}, "players": [], "ents": [], "stack": [stack]}
        out.append(store.Position(0, i, {}, ask, [], [], answer={"by": "stock", "ans": ans}))
    bad, _ = answers.names_the_pick(answers.screen(out))
    assert len(bad) == 1 and ("stack top.x" in bad[0] if where == "x" else "stack top.nodes[].tgt[]" in bad[0])


def _asks(make, n: int = 60) -> list[store.Position]:
    """n asks of one surface; `make` gives the i-th ask's own fields, its cards and its answer."""
    out = []
    for i in range(n):
        ask, ents, pending, picks = make(i)
        ask = {"cb": "chooseSomething(X)", "form": "one", "min": 1, "max": 1, "ak": "a" * 16,
               "obs": {"glob": {}, "players": [], "stack": [], "ents": ents}, **ask}
        out.append(store.Position(0, i, {}, ask, [], pending, answer={"by": "stock", "ans": {"picks": picks}}))
    return out


def _cards(**by: dict) -> list[dict]:
    return [{"e": e, "n": f"card {e}", "z": "battlefield", "c": 0, **by.get(f"c{e}", {})} for e in range(3)]


CARD_OPTS = [{"id": {"e": e}} for e in range(3)]


def test_a_habit_is_no_leak():
    """The heuristic takes floating mana first, whether or not it took the like before: the pick that is pending names
    nothing. Where the pick follows the pending one and is otherwise rare, it is named."""
    opts = [{"id": {"sy": "R", "sp": "mana"}}, *CARD_OPTS]
    pend = [{"cb": "payManaCost(X)", "step": "source", "picks": [opts[0]]}]
    assert answers.names_the_pick(answers.screen(_asks(lambda i: ({"opts": opts}, _cards(), pend if i % 2 else [], [0])))) == ([], [])
    bad, _ = answers.names_the_pick(answers.screen(_asks(lambda i: ({"opts": opts}, _cards(), pend if i % 2 else [], [0 if i % 2 else 1]))))
    assert "'pending payManaCost:source.sy' holds 30 options" in bad[1]


@pytest.mark.parametrize("how,says", [
    (lambda p: ({"about": [{"e": p}]}, _cards()), "'about[]' holds 60 options"),
    (lambda p: ({"need": [{"e": p}]}, _cards()), "'need[]' holds 60 options"),
    (lambda p: ({}, _cards(**{f"c{p}": {"dmg": 1}})), "'has dmg' holds 60 options"),
    (lambda p: ({}, _cards(**{f"c{e}": {"pt": [3 if e == p else 2, 2]} for e in range(3)})), "'changed pt (up)' holds")])
def test_the_screen_reads_the_asks_own_fields_and_a_cards_numbers(how, says):
    def make(i):
        ask, ents = how(i % 3)
        return {"opts": CARD_OPTS, **ask}, ents, [], [i % 3]

    bad, _ = answers.names_the_pick(answers.screen(_asks(make)))
    assert any(says in b for b in bad)
    assert answers.names_the_pick(answers.screen(_asks(lambda i: ({"opts": CARD_OPTS}, _cards(), [], [i % 3])))) == ([], [])


def test_the_screen_reads_a_yes_or_a_no():
    yn = [{"id": {"lit": "no"}}, {"id": {"lit": "yes"}}]
    ask = lambda pi: lambda i: ({"form": "yes_no", "opts": yn, "about": [{"pi": pi(i)}]}, _cards(), [], [i * 7 % 3 % 2])
    bad, _ = answers.names_the_pick(answers.screen(_asks(ask(lambda i: i * 7 % 3 % 2))))
    assert "'about[].pi' says the answer in 60 of 60 asks" in bad[1]
    assert answers.names_the_pick(answers.screen(_asks(ask(lambda i: i // 2 % 2)))) == ([], [])


# --- line 19 -----------------------------------------------------------------------


def test_every_public_fact_of_the_fixture_reaches_the_input():
    bad, tried, _ = facts.public_facts(frame(), tables(), every=1)
    assert bad == []
    assert set(tried) == {*facts.card_changes(2, 0), *facts.PLAYER_CHANGES, *facts.GLOB_CHANGES, *facts.STACK_CHANGES}


@pytest.mark.parametrize("field", ["goad", "attp", "speed", "first", "x", "landmax", "handmax", "xturns", "xt", "prot"])
def test_a_reader_that_drops_a_public_fact_is_caught(field, monkeypatch):
    """Each of these was in no field of version 6. A reader that passes it over is one that never says so."""
    record = encode.Encoder._record
    monkeypatch.setattr(encode.Encoder, "_record", lambda self, tok, what, row, rules: record(
        self, tok, what, {k: v for k, v in row.items() if k != field}, rules))
    bad, _, _ = facts.public_facts(frame(), tables(), every=1 if field == "x" else 8)
    assert bad and all(f".{field} " in b for b in bad)


@pytest.mark.parametrize("name", sorted(bar_self_test.WEAK_READERS))
def test_a_reader_blind_off_the_board_or_below_the_top_is_caught(name):
    bad, _, _ = facts.public_facts(_deep_stack(), tables(), 10 ** 9, bar_self_test.weak_encoder(bar_self_test.WEAK_READERS[name]))
    assert bad


def _deep_stack() -> list[dict]:
    """The fixture with a second entry under each stack, of two nodes."""
    records = frame()
    for r in records:
        if r["k"] == "dec" and (r.get("obs") or {}).get("stack"):
            r["obs"]["stack"].append({"e": 13, "c": 0, "ak": "a" * 16, "nodes": [{"ak": "a" * 16}, {"ak": "b" * 16}]})
    assert facts.public_facts(records, tables(), 10 ** 9)[0] == []
    return records


def test_the_list_of_public_facts_is_the_engines_and_covers_every_public_field():
    """Every state the engine's view tracks stands in the list once, each field it names is one of the
    interface's, each public field of the interface carries a fact, and each is one the check changes."""
    table = facts.facts_table()
    beyond = table.pop("beyond")
    names = [f"{part}.{k}" for part, rows in table.items() for k in rows]
    assert sorted(names) == sorted((C.HERE / "engine_view_state.txt").read_text().split())
    values = [v for rows in (*table.values(), beyond) for v in rows.values()]
    assert all(isinstance(v, (str, list)) or set(v) == {"not"} and v["not"] for v in values)
    carried = {f for v in values for f in facts.fields_of(v)}
    assert carried == facts.fact_fields() | {"stack.e"}         # an entry's host is an alias: it names a card
    fields = {f"card.{k}" for k in C.CARD_PUBLIC + C.CARD_KNOWN} | {f"player.{k}" for k in C.PLAYER_FIELDS} | {
        f"glob.{k}" for k in C.GLOB_FIELDS} | {f"stack.{k}" for k in C.STACK_FIELDS - {"lbl"}}
    assert carried == fields


# --- line 20 -----------------------------------------------------------------------


def _game(ans: str, n: int = 300, **more) -> list[dict]:
    """A game of n asks of one surface; `more` changes the ask."""
    out: list[dict] = [{"k": "game", "players": [{"ans": ans}]}]
    for s in range(n):
        out += [{"k": "dec", "s": s, "p": 0, "cb": "payManaCost(ManaCost)", "step": "source", "form": "one", "min": 1,
                 "max": 1, "opts": [{"id": {"e": 1, "ak": "a"}}, {"id": {"e": 2, "ak": "b"}}], "call": s, "act": s,
                 "need": [{"num": 1}], "obs": {"ents": [{"e": 1, "z": "battlefield"}, {"e": 2, "z": "battlefield"}]},
                 **more},
                {"k": "ret", "s": s, "by": "stock" if ans == "stock" else "model", "ans": {"picks": [0]}}]
    return out


def _apart(*games: list[dict]) -> list[str]:
    """What twelve of each game show apart."""
    t: collections.Counter = collections.Counter()
    for g in games:
        t.update({k: 12 * v for k, v in surfaces.surface_counts(g).items()})
    return surfaces.surfaces_apart(t, {"recorded": 12, "served": 12})


def test_the_surfaces_of_two_like_seats_are_not_apart():
    assert _apart(_game("stock"), _game("model")) == []


@pytest.mark.parametrize("change,says", [
    ({"need": []}, "'field need' in 3600 of 3600 served asks and in none of 3600 recorded ones"),
    ({"max": 2}, "'max every option' in 3600 of 3600 recorded asks"),
    ({"form": "set"}, "'form set' in 3600 of 3600 recorded asks"),
    ({"obs": {"ents": [{"e": 1, "z": "hand"}, {"e": 2, "z": "battlefield"}]}}, "'option's zone hand'"),
    ({"opts": [{"id": {"sy": "R", "sp": "mana"}}, {"id": {"lit": "none"}}]}, "'option symbol mana'"),
    ({"step": "colour"}, "payManaCost:colour: 3600 recorded asks in 12 of 12 seat-games and no served one in 12")])
def test_a_recorded_ask_unlike_the_served_one_is_named(change, says):
    got = _apart(_game("stock", **change), _game("model"))
    assert any(says in b for b in got), got


def test_a_surface_the_recorded_seat_never_asks_is_named():
    """Version 6: 1,027 source picks of a payment in 60 served games, and none recorded."""
    assert _apart(_game("model")) == ["payManaCost:source: 3600 served asks in 12 of 12 seat-games and no recorded one in 12"]
    # one game's asks, however many, are too few games to say so: they are told apart as not settled
    open_: list[str] = []
    assert surfaces.surfaces_apart(surfaces.surface_counts(_game("model")), {"recorded": 1, "served": 1}, open_=open_) == []
    assert open_ == ["payManaCost:source: 300 served asks in 1 of 1 seat-games and no recorded one in 1"]


def test_a_surface_answered_by_faults_alone_is_asked_and_not_settled():
    faulted = [{**r, "by": "fault", "why": "unfit"} if r["k"] == "ret" else r for r in _game("model", 1)]
    t = surfaces.surface_counts(_game("stock"))
    t.update(surfaces.surface_counts(faulted))
    for at in list(t):
        t[at] *= 12
    open_: list[str] = []
    assert surfaces.surfaces_apart(t, {"recorded": 12, "served": 12}, open_=open_) == []
    assert len(open_) == 1 and open_[0].endswith("but 12 answered by a fault")


def test_a_truncation_is_compared_unless_a_refusal_made_it():
    closed = {"why": "closed_whole", "closed": [{"id": {"e": 1, "ak": "a"}}]}
    assert _apart(_game("stock"), _game("model", trunc=closed)) == []
    assert any("'field trunc'" in b for b in _apart(_game("stock"), _game("model", trunc={"why": "span"})))


def test_the_asks_of_a_failed_replay_and_of_what_did_not_stand_are_no_recorded_asks():
    game = _game("stock", 30)
    assert surfaces.surface_counts(game)[("recorded", "payManaCost:source")] == 30
    marks = [{"k": "mark", "m": "replay_failed", "from": 0, "s": 4, "p": 0, "why": "unlike"},
             {"k": "mark", "m": "undo", "act": 9, "s": 9, "p": 0}, {"k": "mark", "m": "redo", "call": 12, "s": 12, "p": 0}]
    assert surfaces.surface_counts(game + marks)[("recorded", "payManaCost:source")] == 23


# --- line 21 -----------------------------------------------------------------------

FACES = words.Faces({"Fable of the Mirror-Breaker", "Fell the Profane", "Runeclaw Bear", "Tiller Engine", "Forest"},
                {"Fable of the Mirror-Breaker": "Enchantment Saga", "Fell the Profane": "Instant",
                 "Runeclaw Bear": "Creature Bear", "Tiller Engine": "Artifact Creature Construct",
                 "Forest": "Basic Land Forest"}, {"Reflection of Kiki-Jiki", "Fell Mire"})


def _board(*ents: dict) -> list[dict]:
    return [{"k": "dec", "s": s, "obs": {"ents": [{"z": "battlefield", "c": 0, **e}]}} for s, e in enumerate(ents)]


OWN = {"ty": ["Creature", "Spirit"], "col": ["W"], "kw": ["Flying"]}


@pytest.mark.parametrize("ents,says", [
    # version 6's faults: a back face under the front's name, a token, and a copy an effect changed
    ([{"e": 1, "n": "Fell the Profane"}], "a front face that is no permanent"),
    ([{"e": 1, "n": "Fable of the Mirror-Breaker", "pt": [2, 2]}], "a power and toughness on a front face that has none"),
    ([{"e": 1, "n": "Spirit Token", "tok": 1, "pt": [1, 1]}], "a token with no characteristics"),
    ([{"e": 1, "n": "Tiller Engine", "tok": 1, "pt": [4, 4]}], "a token with no characteristics"),
    ([{"e": 1, "n": "Tiller Engine", "pt": [2, 2]}, {"e": 1, "n": "Runeclaw Bear", "pt": [2, 2]}], "a copy"),
    # and near ones
    ([{"e": 1, "n": "Reflection of Kiki-Jiki", "pt": [2, 2]}], "a back face"),
    ([{"e": 1, "n": "Runeclaw Bear"}], "no power and toughness on a creature's front face"),
    ([{"e": 1, "n": "Somebody Else"}], "a name with no row"),
    ([{"e": 1, "fd": 1, "pt": [2, 2]}], "a face-down card with no characteristics"),
    ([{"e": 1, "n": "Forest", "ty": ["Land"]}], "types with no colours or no keywords")])
def test_a_permanent_whose_characteristics_are_not_recovered_is_named(ents, says):
    bad, _ = words.characteristics(_board(*ents), FACES)
    assert [k for k, _ in bad] == [says]
    assert words.characteristics(_board(*({**e, **OWN} for e in ents)), FACES)[0] == []


def test_a_front_face_stands_on_its_row():
    bad, n = words.characteristics(_board({"e": 1, "n": "Runeclaw Bear", "pt": [2, 2]}, {"e": 2, "n": "Forest"},
                                      {"e": 3, "n": "Fable of the Mirror-Breaker"}), FACES)
    assert bad == [] and n["on its name's row"] == 3


# --- the whole ----------------------------------------------------------------------


def test_the_verdict_says_what_had_nothing_to_read():
    found = bar.read_game(frame(), "fixture", {"answers", "facts", "surfaces", "words"}, tables(), FACES, every=1)
    out, empty = bar.verdicts(found)
    assert empty == [] and out["answers"] == [] and out["facts"] == []
    assert bar.verdicts({"surfaces": Found(), "words": Found()})[1] == ["surfaces", "words"]


def test_a_token_that_was_its_abilitys_cost_is_a_host_while_the_ability_is_on_the_stack():
    records = frame()
    dec = next(r for r in records if r["k"] == "dec" and r.get("obs") and "host" in r)
    dec["host"] = 987
    assert [b for b in rules.consistency(records) if "host" in b] == [f"ask {dec['s']}: its host is not among the cards"]
    dec["obs"]["stack"].append({"e": 987, "c": 0, "ak": "a" * 16, "nodes": [{"ak": "a" * 16}]})
    assert [b for b in rules.consistency(records) if "host" in b] == []


# --- the writer --------------------------------------------------------------------

SCRIPT = {"Pinger": ("Name:Pinger\nManaCost:1 R\nTypes:Creature Goblin\nPT:1/1\nK:Haste\n", "Pinger"),
          "Jailer": ("Name:Jailer\nManaCost:1 W\nTypes:Creature Human\nPT:1/1\n", "Duration$ UntilHostLeavesPlay")}
SCRIPTED = words.Faces({"Pinger", "Jailer"}, {}, set(), SCRIPT)


def _cast_game(n: int = 8) -> list[dict]:
    """A spell of two nodes cast with X = 3 at two targets of the second node, n times, before a board whose cards the
    events tapped, damaged and gave counters, and one that exiled another."""
    a, b = "a" * 16, "b" * 16
    out: list[dict] = [copy.deepcopy(FRAME[0])]
    c = itertools.count()

    def ev(kind: str, f: dict, s: int, **kw) -> None:
        out.append({"k": "ev", "c": next(c), "s": s, "t": 1, "ph": "MAIN1", "kind": kind, "f": f, **kw})

    def ask(s: int, cb: str, ans: dict, stack: list, **kw) -> None:
        board = [{"e": 1, "n": "Pinger", "z": "battlefield", "c": 0, "tap": 1, "dmg": 2, "cnt": {"P1P1": 1}, "pt": [2, 2],
                  "ty": ["Creature", "Goblin"], "col": ["R"], "kw": ["Flying", "Haste"]},
                 {"e": 2, "n": "Jailer", "z": "battlefield", "c": 0, "pt": [1, 1], "link": [{"e": 3, "n": "Pinger"}]},
                 {"e": 3, "n": "Pinger", "z": "exile", "c": 1}]
        out.append({"k": "dec", "s": s, "t": 1, "ph": "MAIN1", "p": 0, "cb": cb, "call": s, "ci": 0,
                    "obs": {"glob": {"turn": 1}, "players": [], "ents": board, "stack": stack}, **kw})
        out.append({"k": "ret", "s": s, "by": "stock", "ans": ans})

    ev("CardTapped", {"card": {"e": 1}, "tapped": True}, 0)
    ev("CardDamaged", {"card": {"e": 1}, "source": {"e": 9}, "amount": 2, "type": "Normal"}, 0)
    ev("CardCounters", {"card": {"e": 1}, "type": "P1P1", "oldValue": 0, "newValue": 1}, 0)
    ev("CardChangeZone", {"card": {"e": 3, "n": "Pinger"}, "from": {"z": "battlefield", "pi": 1}, "to": {"z": "exile", "pi": 1}}, 0)
    ev("SpellResolved", {"spell": {"e": 2, "n": "Jailer"}}, 0)
    for i in range(n):
        s, of = 5 * i, {"host": 9, "ak": a, "act": i}
        say = {"nodes": [{"ak": a}, {"ak": b, "tgt": [{"pi": 1}, {"e": 1, "n": "Pinger"}]}], "x": 3, "paid": {"R": 4}}
        ask(s, "announceRequirements(SpellAbility,String)", {"num": 3}, [], form="number", lo=0, hi=9, **of)
        ask(s + 1, "chooseTargetsFor(SpellAbility)", {"picks": [0, 1]}, [], form="set", step="target", min=0, max=2,
            opts=[{"id": {"pi": 1}}, {"id": {"e": 1}}], **{**of, "ak": b})
        ask(s + 2, "payManaCost(X)", {"picks": [0]}, [], form="one", step="source", opts=[{"id": {"e": 1, "ak": a}}], **of)
        ev("ManaPool", {"player": {"pi": 0}, "mode": "Removed", "colors": ["RED"] * 4}, s + 2, act=i)
        ev("SpellAbilityCast", {"sa": {"e": 9, "n": "Bolts", "ak": a}, "si": {"e": 9}, "stackIndex": 0, **copy.deepcopy(say)},
           s + 2, act=i)
        ask(s + 3, "chooseSpellAbilityToPlay()", {"picks": [0]}, [{"e": 9, "c": 0, "ak": a, **copy.deepcopy(say)}], form="one",
            opts=[{"id": {"lit": "pass"}}], act=100 + i)
        ev("SpellRemovedFromStack", {"sa": {"e": 9}}, s + 4)
    return out


def _writer(records: list[dict]) -> list[str]:
    f = Found()
    bad, n = writer.writer_facts(records, SCRIPTED)
    f.table.update(n)
    for fact, where in bad:
        f.note(fact, where)
    return writer.writer_misses(f)


def test_a_true_writer_agrees_with_the_answers_the_events_and_the_scripts():
    assert _writer(_cast_game()) == []


@pytest.mark.parametrize("name", [k for k, (line, _) in bar_self_test.WEAK_WRITERS.items() if line == "writer"])
def test_each_weakened_writer_is_caught(name, monkeypatch):
    monkeypatch.setattr(writer, "WRITER_LEAST", 1)           # one worded card stands on this board
    assert _writer(_cast_game()) == []
    records = _cast_game()
    bar_self_test.WEAK_WRITERS[name][1](records)
    assert _writer(records)


def test_the_engines_line_names_a_spell_cast_by_leave_of_another_card():
    """Its id is then the other card's, and the name before it is the target's. Another target is still a miss."""
    own = [((146, "a" * 16), {"sa": {"e": 146, "n": "Repurposing Bay"}}), ((9, "b" * 16), {"sa": {"e": 9, "n": "Opt"}})]
    text = "Repurposing Bay by Emry, Lurker of the Loch"
    assert writer._named_in_line(text, 201, {146}, own) == 146
    assert writer._named_in_line(text, 201, {9}, own) == 201 and writer._named_in_line("Opt", 201, {9}, own) == 201
    assert writer._named_in_line(text, 201, set(), own) == 201


def test_what_is_undone_is_no_source():
    """Mana that left the pool in an action that was undone paid for nothing, and a tap in it did not happen."""
    game = _cast_game(5)
    undone = [{"k": "ev", "c": 900, "s": 90, "t": 1, "ph": "MAIN1", "kind": "CardTapped", "act": 55,
               "f": {"card": {"e": 1}, "tapped": False}},
              {"k": "mark", "m": "undo", "act": 55, "s": 90, "t": 1, "p": 0, "why": "x"}]
    late = copy.deepcopy(next(r for r in game if r["k"] == "dec"))
    assert _writer(game + undone + [{**late, "s": 91}]) == []
    assert _writer(game + undone[:1] + [{**late, "s": 91}]) != []


# --- a game that does not read -------------------------------------------------------


def _bad_game() -> list[dict]:
    """An option names a card the seat was never shown (the review of 12-23, finding 1)."""
    records = frame()
    r = next(r for r in records if r["k"] == "dec" and r.get("obs") and len(r.get("opts", [])) > 1)
    r["opts"][1]["id"] = {"e": 7777}
    return records


def test_the_checks_go_on_past_a_bad_game_and_fail(tmp_path, monkeypatch, capsys):
    """And they read a run whose worker folders are named by a number."""
    run = _v2_runs.write_worker(tmp_path / "run", "24", enumerate([_bad_game(), frame()]))
    monkeypatch.setattr(encode.Tables, "load", classmethod(lambda cls, *a: tables()))
    monkeypatch.setattr(sys, "argv", ["x", str(run), "--only", "answers", "--jobs", "1"])
    assert bar.main() == 1
    said = capsys.readouterr().out
    assert "2 games, 1 of them NOT READ" in said and "not read: run/24 g0: Refusal" in said and "answers: holds" in said
    monkeypatch.setattr(frames, "check_game", lambda a, n, worker, g, records: (_ for _ in ()).throw(KeyError("x")) if g == 0
                        else frames.Tally(a.show))
    monkeypatch.setattr(sys, "argv", ["x", str(run), "--no-swap"])
    assert frames.main() == 1
    said = capsys.readouterr().out
    assert "games 2;" in said and "the game was not read: KeyError" in said


def test_a_corpus_leaves_a_bad_game_out_whole_and_says_so(tmp_path):
    run = _v2_runs.write_worker(tmp_path / "run", "24", enumerate([_bad_game(), frame()]))
    with pytest.raises(C.Refusal):
        list(store.read_game(next(store.frames(run))))
    recipe = train.Recipe(source="outcome")
    c = stream.gather([run], tables(), recipe)
    alone = train.Corpus.from_frames(list(store.frames(run))[1:], tables(), recipe)
    assert [k for k, _ in c.refused] == ["run/24/0"] and len(c.examples) == len(alone.examples) and c.skipped == alone.skipped
    (run / "workers/24/v2.zst").write_bytes(b"x" * 10)
    refused: list = []
    assert list(store.frames(run, refused=refused)) == [] and len(refused) == 2


def test_an_exile_with_a_cause_of_its_own_is_no_link_of_the_next_cast():
    """A creature that dies is exiled by a rule, and the seat then uses an ability of a card that reads what it exiled.
    What the ability's own action exiled as its cost is held to the card's links all the same."""
    board = next(r for r in _cast_game() if r["k"] == "dec")
    cast = {"k": "ev", "c": 901, "s": 91, "t": 1, "ph": "MAIN2", "kind": "SpellAbilityCast", "act": 60,
            "f": {"sa": {"e": 2, "n": "Jailer", "ak": "c" * 16}, "si": {"e": 2}, "stackIndex": 0, "nodes": [{"ak": "c" * 16}]}}

    before: list[dict] = []

    def played(origin: str = "battlefield", **kw) -> list[str]:
        gone = {"k": "ev", "c": 900, "s": 90, "t": 1, "ph": "MAIN2", "kind": "CardChangeZone",
                "f": {"card": {"e": 4, "n": "Pinger"}, "from": {"z": origin, "pi": 1}, "to": {"z": "exile", "pi": 1}}, **kw}
        late = [{**copy.deepcopy(board), "s": 92 + i} for i in range(5)]
        for r in late:
            r["obs"]["ents"].append({"e": 4, "n": "Pinger", "z": "exile", "c": 1})
        return _writer(_cast_game() + before + [gone, cast, *late])

    assert played() == []
    assert any(x.startswith("links") for x in played(act=60))
    # Currency Converter puts a card it exiled into a graveyard, and Rest in Peace exiles it anew: it is no longer its card
    assert played(origin="exile", act=60) == []
    # Emperor of Bones sacrifices what it returned with a finality counter, and the counter's rule exiles that card
    before.append({"k": "ev", "c": 899, "s": 90, "t": 1, "ph": "MAIN2", "kind": "CardCounters",
                   "f": {"card": {"e": 4, "n": "Pinger"}, "type": "FINALITY", "oldValue": 0, "newValue": 1}})
    enters = {"k": "ev", "c": 899, "s": 90, "t": 1, "ph": "MAIN2", "kind": "CardChangeZone",
              "f": {"card": {"e": 4, "n": "Pinger"}, "from": {"z": "exile", "pi": 1}, "to": {"z": "battlefield", "pi": 1}}}
    assert played(act=60) == []
    before.append(enters)           # the counter's event comes before the card's own
    assert played(act=60) == []
    before[0]["f"]["newValue"] = 0
    assert any(x.startswith("links") for x in played(act=60))


def test_damage_to_a_planeswalker_that_has_left_names_the_engines_stand_in():
    """The engine puts a card of id -1 where the attacked planeswalker was, and it is no card a seat is not shown."""
    def said(cb: str, e: int) -> list[str]:
        records = copy.deepcopy(FRAME)
        dec = next(r for r in records if r["k"] == "dec" and "obs" in r)
        dec["cb"], dec["subj"] = cb, {"e": e}
        both = [b for b in rules.consistency(records) if "its subject" in b], C.unmarked_refs(dec)
        assert bool(both[0]) == bool(both[1])
        return both[0]

    assert said("assignCombatDamage(Card)", -1) == []
    assert said("assignCombatDamage(Card)", 9999) and said("chooseTargetsFor(SpellAbility)", -1)
