"""Interface version 7's shapes: what a frame may hold, what the checks refuse and what each seat is given."""

from __future__ import annotations

import copy

import jsonschema
import pytest

from anvil.v2 import contract as K
from tests import _v2_runs

FRAME = _v2_runs.records()


def by_s(records, s, k="dec"):
    return next(r for r in records if r["k"] == k and r["s"] == s)


def mark(records, m):
    return next(r for r in records if r["k"] == "mark" and r["m"] == m)


def asks_of(seat, records=FRAME):
    view = K.SeatView(records[0], seat)
    out = {}
    for r in records[1:]:
        if r["k"] == "dec":
            got = view.ask(r)
            if got is not None:
                out[r["s"]] = got
        else:
            view.feed(r)
    return out, view.history()


def card(ask, **has):
    return next(c for c in ask["obs"]["ents"] if all(c.get(k) == v for k, v in has.items()))


def test_the_shapes_of_version_7_fit_the_schema_and_near_ones_do_not():
    cast = next(r for r in FRAME if r.get("kind") == "SpellAbilityCast" and "nodes" in r["f"])
    ask, mode = by_s(FRAME, 42), by_s(FRAME, 45)
    ents = {c["e"]: i for i, c in enumerate(ask["obs"]["ents"])}
    for r, change in (
            (cast, lambda r: r["f"]["nodes"].clear()), (cast, lambda r: r["f"]["nodes"][0].pop("tgt")),
            (cast, lambda r: r["f"].update(paid={"R": 0})), (cast, lambda r: r["f"].update(x=-1)),
            (ask, lambda r: r["obs"]["stack"][0].update(tgt=[{"pi": 0}])),
            (ask, lambda r: r["obs"]["stack"][0]["nodes"][0].update(n="a name")),
            (ask, lambda r: r["obs"]["players"][0]["manar"][0].pop("r")),
            (ask, lambda r: r["obs"]["ents"][ents[81]].update(link=[82])),
            (ask, lambda r: r["obs"]["ents"][ents[89]].update(st=["cursed"])),
            (ask, lambda r: r["obs"]["ents"][ents[89]].update(goad=[])),
            (ask, lambda r: r["obs"]["ents"][ents[90]].update(prot={"pi": 1})),
            (ask, lambda r: r["obs"]["ents"][ents[91]].update(cho={"mode": "Jeskai"})),
            (ask, lambda r: r["obs"]["ents"][ents[92]].update(cho={"parity": "both"})),
            (ask, lambda r: r["obs"]["glob"].update(xt=0)),
            (ask, lambda r: r["obs"]["players"][0].update(landmax=1)),
            (ask, lambda r: r["obs"]["players"][0].update(handmax=7)),
            (ask, lambda r: r["obs"]["players"][0].update(landmax=-2)),
            (ask, lambda r: r["obs"]["players"][0].update(xturns=0)),
            (ask, lambda r: r["obs"]["ents"][ents[80]].update(attp={"pi": 0})),
            (mode, lambda r: r["about"].append({"sy": "graveyard", "sp": "card"})),
            (by_s(FRAME, 44, "ret"), lambda r: r.update(reads_hidden=True)),
            (mark(FRAME, "replay"), lambda r: r.update(why="illegal")),
            (mark(FRAME, "replay"), lambda r: r.pop("from")),
            (mark(FRAME, "replay_failed"), lambda r: r.pop("why")),
            (mark(FRAME, "replay_failed"), lambda r: r.update(why="Not A Word"))):
        K.validate(r)
        bad = copy.deepcopy(r)
        change(bad)
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)


BROKEN = {
    "a_replay_taken_out": (lambda f: f.remove(mark(f, "replay")), "no replay mark names its asks"),
    "a_replay_of_the_models_seat": (lambda f: mark(f, "replay").update({"p": 0, "from": 38}), "which is no recorded seat"),
    "a_replay_of_a_part": (lambda f: mark(f, "replay").update({"from": 40}), "names a part of action 9"),
    "a_replay_of_no_ask": (lambda f: mark(f, "replay").update({"from": 38}), "is no earlier ask of seat 1"),
    "two_replays_of_one_ask": (lambda f: mark(f, "replay_failed").update({"from": 39}), "which another replay names"),
    "a_replay_before_its_answers": (lambda f: f.insert(f.index(by_s(f, 41, "ret")), f.pop(f.index(mark(f, "replay")))),
                                    "which have no answer"),
    "a_name_not_marked": (lambda f: by_s(f, 43, "ret").pop("reads_hidden"), "is not marked reads_hidden"),
    "a_node_aimed_past_the_stack": (
        lambda f: by_s(f, 42)["obs"]["stack"][0]["nodes"][0].update(tgt=[{"e": 86, "ns": "stack", "at": 4}]),
        "names stack entries [(86, 4)]"),
    "about_an_entry_past_the_stack": (lambda f: by_s(f, 45).update(about=[{"e": 86, "ns": "stack", "at": 0}]),
                                      "names stack entries [(86, 0)]"),
    "a_link_to_an_unshown_card": (
        lambda f: next(c for c in by_s(f, 45)["obs"]["ents"] if c["e"] == 81).update(link=[{"e": 999}]), "with no `see`"),
}


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_a_frame_that_breaks_a_rule_of_version_7_is_refused(name):
    change, says = BROKEN[name]
    f = copy.deepcopy(FRAME)
    assert K.check_frame(f) == []
    change(f)
    got = K.check_frame(f)
    assert any(says in b for b in got), got


def test_a_seat_is_given_the_fields_of_version_7_each_by_its_rule():
    mine, history = asks_of(0)
    theirs, _ = asks_of(1)
    ask = mine[45]
    assert ask["obs"]["glob"]["first"] == 0
    assert {"speed": 2, "ring": 1, "landmax": 2, "xturns": 1}.items() <= ask["obs"]["players"][0].items()
    assert {"landmax": -1, "handmax": -1}.items() <= ask["obs"]["players"][1].items() and ask["obs"]["glob"]["xt"] == 1
    assert card(ask, n="Invasion of Ikoria")["prot"] == 1
    assert card(ask, n="Frostcliff Siege")["cho"] == {"mode": ["Jeskai"]}
    assert card(ask, n="Sanctum Prelate")["cho"] == {"parity": "even"}
    assert card(ask, n="Curse of Opulence")["attp"] == 0 and card(ask, n="Druid Class")["lvl"] == 2
    assert card(ask, n="Undercity")["room"] == "Secret Entrance"
    assert card(ask, n="Spirit Token")["goad"] == [1] and card(ask, n="Spirit Token")["st"] == [
        "detained", "exerted", "suspected"]
    # a link names its card by the seat's alias, and hides the card the seat does not know
    assert card(ask, n="Isochron Scepter")["link"] == [{"e": card(ask, n="Lightning Helix")["e"], "n": "Lightning Helix"}]
    assert card(ask, n="Mosswort Bridge")["link"] == [{"hid": 1}]
    assert card(theirs[47], n="Mosswort Bridge")["link"][0]["n"] == "Time Warp"
    assert ask["about"] == [{"e": card(ask, n="Runeclaw Bear")["e"], "n": "Runeclaw Bear"},
                            {"sy": "graveyard", "sp": "zone"}]
    # the stack's nodes and the cast's are the same, with the targets in the order chosen
    entry = mine[44]["obs"]["stack"][0]
    cast = next(e for e in history if e["kind"] == "SpellAbilityCast" and "nodes" in e["f"])["f"]
    assert {k: entry[k] for k in ("nodes", "x", "paid", "occ")} == {k: cast[k] for k in ("nodes", "x", "paid", "occ")}
    assert entry["nodes"][0]["tgt"] == [{"e": card(mine[44], n="Spirit Token")["e"], "n": "Spirit Token"}, {"pi": 0}]
    assert entry["nodes"][0]["div"] == [1, 4]


def test_a_card_a_seat_does_not_know_gives_no_field_that_names_it():
    """A room, a level and an open door say which card it is, as its name does. The other marks are public."""
    f = copy.deepcopy(FRAME)
    hidden = next(c for c in by_s(f, 45)["obs"]["ents"] if c["e"] == 84)
    hidden.update(room="Throne", lvl=3, st=["door:Vault", "foretold"])
    seen = card(asks_of(0, f)[0][45], z="exile", hid=1)
    assert seen["st"] == ["foretold"] and not {"n", "room", "lvl"} & set(seen)
    only_door = copy.deepcopy(f)
    next(c for c in by_s(only_door, 45)["obs"]["ents"] if c["e"] == 84).update(st=["door:Vault"])
    assert "st" not in card(asks_of(0, only_door)[0][45], z="exile", hid=1)
    assert any(c.get("link") == [{"hid": 1}] for c in asks_of(0, f)[0][45]["obs"]["ents"])


def test_what_an_effect_affects_and_the_counts_of_the_turn_are_given():
    """The fields of 12-23: an effect of the command zone names the players and the cards it remembers, the players
    first and each by the seat's alias, and a copy and the abilities used are given with the card's name."""
    ask = asks_of(0)[0][45]
    token = card(ask, n="Spirit Token")
    assert card(ask, n="Artful Dodge's Effect")["link"] == [{"pi": 1}, {"e": token["e"], "n": "Spirit Token"}]
    assert (token["cp"], token["shield"], token["kw"]) == (1, 2, ["CARDNAME can't block.", "Flying"])
    keeper = card(ask, n="Gatekeeper of Malakir")
    assert keeper["st"] == ["kicked"] and keeper["used"] == ["00000000000000aa"]
    assert (ask["obs"]["players"][0]["cast"], ask["obs"]["players"][0]["drawn"]) == (2, 3)
    dec = copy.deepcopy(by_s(FRAME, 45))
    for c in dec["obs"]["ents"]:
        if c["e"] in (89, 94):
            c.update(fd=1, vis=[])
    hidden = K.SeatView(FRAME[0], 0).obs(dec["obs"])
    assert not any({"cp", "used"} & set(c) for c in hidden["ents"] if c.get("fd") and c.get("hid"))
    assert any(c.get("shield") == 2 for c in hidden["ents"] if c.get("hid"))


def test_a_replays_marks_and_a_hidden_readers_mark_reach_no_seat():
    f = [r for r in copy.deepcopy(FRAME) if not (r["k"] == "mark" and r["m"] in K.REPLAYS)]
    for r in f:
        r.pop("reads_hidden", None)
    for seat in (0, 1):
        assert asks_of(seat) == asks_of(seat, f)
    view = K.SeatView(FRAME[0], 1)
    dec = by_s(FRAME, 43)
    view.ask(dec)
    assert view.answer(dec, by_s(FRAME, 43, "ret")) == {"by": "stock", "ans": {"picks": [0]}}


def test_an_unknown_field_of_a_node_is_refused():
    f = copy.deepcopy(FRAME)
    by_s(f, 44)["obs"]["stack"][0]["nodes"][0]["odd"] = 1
    with pytest.raises(ValueError, match="no rule"):
        asks_of(0, f)


def test_a_card_that_was_public_is_named_after_it_left_for_a_library():
    """Interface version 7, point 3: the trigger of a permanent put into its library names it, by its `sg`."""
    ref = {"e": 6, "n": "Thragtusk", "sg": [0, 0]}
    dec = {"p": 1, "obs": {"ents": [], "stack": [{"e": 6, "c": 0, "occ": {"cause": [{"k": "Card", "r": ref}]}}]}}
    assert K.unmarked_refs(dec) == [6]              # no frame showed it in a public zone
    assert K.unmarked_refs(dec, {6: False}) == []
    ref.pop("sg")
    assert K.unmarked_refs(dec, {6: False}) == [6]  # and a reference with no `sg` says nothing of when it was seen
    assert K.unmarked_refs(dec, {6: True}) == []    # but a token that died was last seen by all


def test_a_cause_names_the_spell_of_a_card_that_left_for_a_library():
    """A cast trigger outlives its spell, which went to its library and was shuffled in: the cause names the card as it
    was, and beside it the spell by its key alone."""
    card, spell = {"e": 72, "n": "Sowing Mycospawn", "sg": [2, 0]}, {"e": 72, "ak": "ec8dac292a16e0dd"}
    cause = [{"k": "Card", "r": card}, {"k": "LifeAmount", "r": {"num": 0}}, {"k": "SpellAbility", "r": spell}]
    dec = {"p": 1, "obs": {"ents": [], "stack": [{"e": 72, "c": 0, "occ": {"cause": cause}}]}}
    assert K.unmarked_refs(dec, {72: False}) == []
    assert K.unmarked_refs(dec) == [72, 72]         # no frame showed the card in a public zone
    spell["e"] = 73
    assert K.unmarked_refs(dec, {72: False, 73: False}) == [73]     # another card's spell is not named as it was
    spell["e"] = 72
    card.pop("sg")
    assert K.unmarked_refs(dec, {72: False}) == [72, 72]
    card["sg"] = [2, 0]
    dec["about"] = [spell]
    assert K.unmarked_refs(dec, {72: False}) == [72]                # and outside that cause the spell is not excused


def test_a_token_returned_to_a_hand_is_named_as_one_that_died():
    """A spell on the stack still names the token it targets, which every seat saw leave for a hand and end."""
    f = copy.deepcopy(FRAME)
    at = f.index(by_s(f, 44))
    ref = {"e": 89, "n": "Spirit Token"}
    for r in f[at:]:
        if r["k"] == "dec" and r.get("obs"):
            r["obs"]["ents"] = [c for c in r["obs"]["ents"] if c["e"] != 89]
    f[at]["obs"]["stack"][0]["occ"] = {"cause": [{"k": "Card", "r": ref}]}

    def named(records):
        return [b for b in K.check_frame(records) if b.startswith("ask 44: names cards")]
    move = {"k": "ev", "c": f[at - 1].get("c", 0), "s": 43, "t": f[at]["t"], "ph": f[at]["ph"], "kind": "CardChangeZone",
            "f": {"card": ref, "from": {"z": "battlefield", "pi": 1}, "to": {"z": "hand", "pi": 1}}}
    assert named(f[:at] + [move] + f[at:]) == []
    # a card that was no token is in that hand, and the seat may not know it
    for r in f[:at]:
        for c in (r.get("obs") or {}).get("ents", []):
            if c["e"] == 89:
                c.pop("tok")
    assert len(named(f[:at] + [move] + f[at:])) == 1


@pytest.mark.parametrize("need,good", [
    ([{"num": 0}], True), ([{"num": 2}], True), ([{"sy": "U", "sp": "mana"}, {"num": 1}], True), ([], True),
    ([{"sy": "U", "sp": "mana"}, {"num": 0}], False), ([{"num": -1}], False), ([{"num": 1}, {"num": 2}], False)])
def test_a_cost_of_x_alone_needs_the_number_0(need, good):
    dec = next(r for r in copy.deepcopy(FRAME) if r["k"] == "dec" and "need" in r)
    dec["need"] = need
    if good:
        K.validate(dec)
    else:
        with pytest.raises(jsonschema.ValidationError):
            K.validate(dec)
