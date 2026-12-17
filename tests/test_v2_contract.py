"""The v2 interface freeze holds together (ADR-0144, point 1).

These tests are what the fork, the network and the store sessions share: the
catalogue covers the engine's callbacks at the pin, the fixture frame fits the
schema, an option is known by its identity and never by its label, and a seat's
view of a frame does not change when only what is hidden from it changes
(contracts 2.9, 3.4, 4.5).
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys

import jsonschema
import pytest

from anvil.v2 import contract as K

FRAME = [json.loads(ln) for ln in (K.HERE / "fixtures" / "frame.jsonl").read_text().splitlines()]


def frame():
    return copy.deepcopy(FRAME)


def by_s(records, s, k="dec"):
    return next(r for r in records if r["k"] == k and r.get("s") == s)


# --- the catalogue against the engine's own lists -----------------------------


def test_catalogue_covers_every_engine_callback():
    engine = {ln.split(" ", 1)[1].split(" -> ")[0] for ln in K.engine_list("callbacks")}
    assert set(K.catalogue()["callbacks"]) == engine


def test_catalogue_covers_every_cost_part_and_counts_the_unread():
    parts = K.catalogue()["cost_parts"]
    assert set(parts) == set(K.engine_list("cost_parts"))
    unread = sorted(p for p, v in parts.items() if v["form"] == "unread")
    # A debt Build 1 pays down: the number only falls, and it ends at zero.
    assert len(unread) <= 17, unread


def test_event_list_covers_the_engine_bus():
    bus = K.events()["bus"]
    engine = {}
    for ln in K.engine_list("events"):
        name, fields = ln.rstrip(")").split("(", 1)
        engine[name] = [f.split(":")[0] for f in fields.split(",") if f]
    assert {k: v["fields"] for k, v in bus.items()} == engine
    assert not set(bus) & set(K.events()["added"])
    assert all("held_by" in v for v in bus.values() if not v["store"])


def test_catalogue_rows_are_well_formed():
    cat = K.catalogue()
    assert tuple(cat["forms"]) == K.FORMS
    dispositions = {"ask", "procedure", "removed", "shown", "lifecycle", "outside", "unenumerated"}
    for sig, row in cat["callbacks"].items():
        assert row["d"] in dispositions, sig
        assert ("asks" in row) == (row["d"] == "ask"), sig
        steps = [a["step"] for a in row.get("asks", [])]
        assert len(set(steps)) == len(steps), sig
        for a in row.get("asks", []):
            assert a["form"] in K.FORMS and a["task"], sig
            assert set(a["ids"]) <= set(cat["identity_kinds"]), sig
            if a["form"] == "yes_no":
                assert a["ids"] == ["literal"], sig
            if a["form"] == "number":
                assert a["ids"] == ["number"], sig
    assert cat["fork_commit"] == K.events()["fork_commit"]
    for name in ("callbacks", "cost_parts", "events"):
        head = (K.HERE / f"engine_{name}.txt").read_text().splitlines()[0]
        assert f"fork commit {cat['fork_commit']}" in head


def test_versions_agree():
    game = K.store_schema()["$defs"]["game"]["properties"]
    assert game["sv"]["const"] == K.STORE_SCHEMA
    assert game["iv"]["const"] == K.INTERFACE_VERSION
    assert K.catalogue()["version"] == K.events()["version"] == K.INTERFACE_VERSION
    reasons = set(K.catalogue()["fault_reasons"])
    ret = K.store_schema()["$defs"]["ret"]["allOf"][0]["then"]["properties"]["why"]["enum"]
    assert set(ret) == reasons


def test_wire_schema_compiles(tmp_path):
    out = subprocess.run(
        [sys.executable, "-m", "grpc_tools.protoc", f"-I{K.HERE}", f"--python_out={tmp_path}",
         str(K.HERE / "wire.proto")],
        capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    assert (tmp_path / "wire_pb2.py").exists()


# --- the fixture frame ------------------------------------------------------------


def test_fixture_fits_the_schema_and_the_frame_rules():
    for r in FRAME:
        K.validate(r)
    assert K.check_frame(FRAME) == []
    # The fixture shows every pick form, every answerer and both action marks.
    assert {r["form"] for r in FRAME if r["k"] == "dec"} == set(K.FORMS)
    assert {r["by"] for r in FRAME if r["k"] == "ret"} == {
        "model", "stock", "forced", "fault", "coverage"}
    assert {r["m"] for r in FRAME if r["k"] == "mark"} == {"commit", "undo"}


def test_a_reader_refuses_a_version_it_does_not_know():
    old = frame()
    old[0]["sv"] = 3
    assert K.check_frame(old) == ["schema version 3 is not 4"]
    with pytest.raises(jsonschema.ValidationError):
        K.validate(old[0])


@pytest.mark.parametrize("name", ["unforced", "wrong_seat", "bad_pick", "no_callback",
                                  "bad_event", "short_set", "twin_options", "form",
                                  "rest_order", "no_obs", "stock_on_model", "no_logp",
                                  "stray_literal", "two_ends", "logp_above_0", "closed_twice",
                                  "turn_back", "no_seat"])
def test_a_broken_frame_is_caught(name):
    f = frame()
    if name == "unforced":            # one legal answer reached the server
        del by_s(f, 11)["forced"]
        by_s(f, 11)["obs"] = by_s(f, 4)["obs"]
    elif name == "wrong_seat":        # the model answered the heuristic's seat
        by_s(f, 2, "ret").update(by="model", mdl={"logp": [0.0], "temp": 1.0})
    elif name == "bad_pick":
        by_s(f, 4, "ret")["ans"] = {"picks": [7]}
    elif name == "no_callback":
        by_s(f, 12)["cb"] = "confirmSomethingNew(Card)"
    elif name == "bad_event":
        next(r for r in f if r["k"] == "ev")["kind"] = "NotAnEvent"
    elif name == "short_set":         # an order that names one of two
        by_s(f, 10, "ret")["ans"] = {"picks": [1]}
    elif name == "twin_options":
        by_s(f, 15)["opts"][1]["id"] = {"e": 13}
    elif name == "form":
        by_s(f, 1)["form"] = "one"
    elif name == "no_obs":            # a decision the trainer could not read
        by_s(f, 4)["obs"] = None
    elif name == "stock_on_model":    # the heuristic answered with no written handover
        by_s(f, 4, "ret").update(by="stock")
    elif name == "no_logp":
        by_s(f, 4, "ret")["mdl"]["logp"] = [-0.1, -0.1]
    elif name == "two_ends":
        f.insert(-1, copy.deepcopy(f[-1]))
    elif name == "logp_above_0":
        by_s(f, 4, "ret")["mdl"]["logp"] = [0.3]
    elif name == "closed_twice":      # an action committed after it was undone
        undo = next(r for r in f if r["k"] == "mark" and r["m"] == "undo")
        f.insert(f.index(undo) + 1, {**undo, "m": "commit"})
    elif name == "turn_back":
        by_s(f, 4)["t"] = 0
        next(r for r in f if r["k"] == "dec")["t"] = 1
    elif name == "no_seat":           # reported, and the check does not fall over
        by_s(f, 4)["p"] = 5
    elif name == "stray_literal":     # a literal on an ask whose row has none
        d = next(r for r in f if r["k"] == "dec" and "literal" not in (K.ask_row(r) or {}).get("ids", ["literal"])
                 and r["form"] == "one" and not r.get("forced"))
        d["opts"][0]["id"] = {"lit": "pass"}
    elif name == "rest_order":        # a list whose order could carry a library's
        by_s(f, 4)["obs"]["rest"][0]["n"].reverse()
    assert K.check_frame(f) != []


# --- identity ---------------------------------------------------------------------


def test_an_option_is_known_by_identity_and_never_by_label():
    dec = by_s(frame(), 4)
    land = {"e": 9, "ak": "a655b13306dd4e76"}
    assert K.option_index(dec, land) == 1
    dec["opts"][1]["lbl"] = "Play a land, printed another way"
    assert K.option_index(dec, land) == 1
    with pytest.raises(ValueError):
        K.option_index(dec, {"lbl": "Play land"})
    with pytest.raises(KeyError):
        K.option_index(dec, {"e": 9, "ak": "0000000000000000"})
    # An ability on another host, and an entity in another namespace, are other options.
    assert K.identity_key({"e": 9, "ak": "a" * 16}) != K.identity_key({"e": 10, "ak": "a" * 16})
    assert K.identity_key({"e": 27}) != K.identity_key({"e": 27, "ns": "stack"})


def test_picks_are_decoded_one_at_a_time():
    order = by_s(FRAME, 10)
    assert K.open_picks(order, []) == ([0, 1, 2], False)
    assert K.open_picks(order, [1]) == ([0, 2], False)
    assert K.open_picks(order, [1, 0, 2]) == ([], True)
    a_set = {"form": "set", "min": 1, "max": 2, "opts": [{"id": {"e": i}} for i in range(3)]}
    assert K.open_picks(a_set, []) == ([0, 1, 2], False)
    assert K.open_picks(a_set, [2]) == ([0, 1], True)
    assert K.check_answer(a_set, {"picks": [2, 2]}) != []
    assert K.check_answer({**a_set, "rep": True}, {"picks": [2, 2]}) == []
    assert K.check_answer(by_s(FRAME, 9), {"num": 6}) == ["a number outside the range"]
    assert K.answers({"form": "set", "min": 0, "max": 0, "opts": a_set["opts"]}) == 1
    assert K.answers({"form": "number", "lo": 3, "hi": 3}) == 1
    # A budget across the options: three modes of weight 3, 2 and 1 under a total of 5.
    modes = {"form": "set", "min": 1, "max": 5, "rep": True,
             "opts": [{"id": {"num": i}} for i in range(3)],
             "cond": {"budget": {"total": 5, "w": [3, 2, 1]}}}
    assert K.open_picks(modes, [0]) == ([1, 2], True)
    assert K.check_answer(modes, {"picks": [0, 0]}) != []
    assert K.check_answer(modes, {"picks": [0, 1]}) == []
    assert K.answers(modes) == 2
    # One log probability a step: two picks and the stop, or two picks that end the answer.
    assert K.decoder_steps(a_set, [2]) == 2 and K.decoder_steps(a_set, [2, 0]) == 2
    assert K.decoder_steps(modes, [0, 1]) == 2 and K.decoder_steps(modes, [1, 1]) == 3


# --- what a seat may see ------------------------------------------------------------


def names(view):
    return {e.get("n") for e in view["ents"]}


def test_a_seat_sees_its_own_cards_and_the_cards_it_knows():
    obs = by_s(FRAME, 4)["obs"]
    mine, theirs = K.view_obs(obs, 0), K.view_obs(obs, 1)
    # Seat 0 knows the card seat 1 revealed and not the other card in that hand.
    assert "Counterspell" in names(mine) and "Swords to Plowshares" not in names(mine)
    # A known card on top of a library is seen by the seat that knows it, with its place.
    assert "Island" in names(mine) and "Island" not in names(theirs)
    assert all("top" not in e for e in theirs["ents"] if e["c"] == 0)
    hidden = [e for e in mine["ents"] if e.get("hid")]
    # A hidden card in a hand or a library has no id; a face-down permanent keeps its own.
    assert all(("e" in e) == (e["z"] == "battlefield") for e in hidden)
    assert all("n" not in e and "vis" not in e for e in hidden)


def test_a_seat_keeps_the_cards_it_has_identified_and_cannot_place():
    """A seat that knows its decklist holds the names of its own unseen cards,
    and holds an opponent's card it saw go back into hiding. It holds no other
    seat's list (docs/design/v2-interface.md, what a seat knows)."""
    assert all(p["knows_list"] for p in FRAME[0]["players"])
    obs = by_s(FRAME, 4)["obs"]
    mine, theirs = K.view_obs(obs, 0), K.view_obs(obs, 1)
    own = next(x for x in mine["rest"] if x["o"] == 0)
    assert own["whole"] and "Sol Ring" in own["n"] and "s" not in own
    # No picks and nothing else is one answer, not a decision.
    none = {"form": "set", "min": 0, "max": 0, "rep": True, "opts": [{}, {}]}
    assert K.answers(none) == 1
    # The known top card is placed, so it is not also among the unplaced.
    assert "Island" not in own["n"]
    assert [x["n"] for x in mine["rest"] if x["o"] == 1] == [["Brainstorm"]]
    assert all(x["o"] == 1 for x in theirs["rest"])


def test_a_view_does_not_change_when_only_what_is_hidden_changes():
    """Two games that differ only in what is hidden from seat 0 give seat 0
    equal observations and equal histories (contracts 3.4)."""
    a, b = frame(), frame()
    swap = {"Swords to Plowshares": "Wrath of God", "Plains": "Forest",
            "Hidden Agenda Card": "Another Card"}
    ids = {41: 941, 60: 960}

    def rename(v):
        if isinstance(v, list):
            return [rename(x) for x in v]
        if isinstance(v, dict):
            out = {k: rename(x) for k, x in v.items()}
            if isinstance(out.get("n"), list):      # a list of unplaced cards
                if out["s"] != 0:
                    out["n"] = sorted("Scrubland" if n == "Tundra" else n for n in out["n"])
                return out
            if out.get("n") in swap and out.get("z") != "battlefield":
                out["e"] = ids.get(out["e"], out["e"])
            if out.get("n") in swap:
                out["n"] = swap[out["n"]]
            return out
        return v

    for r in b:
        if r["k"] == "dec" and r.get("obs"):
            r["obs"] = rename(r["obs"])
        if r["k"] == "ev" and r.get("see") == [1]:
            r["f"] = rename(r["f"])
    assert a != b
    for ra, rb in zip(a, b):
        if ra["k"] == "dec" and ra.get("obs"):
            assert K.view_obs(ra["obs"], 0) == K.view_obs(rb["obs"], 0)
    assert K.view_events(a, 0) == K.view_events(b, 0)
    assert K.view_events(a, 1) != K.view_events(b, 1)


def test_an_identity_a_seat_may_not_see_is_removed_from_its_events():
    shown = [e for e in K.view_events(FRAME, 0) if e["kind"] == "Shown"]
    assert json.dumps(shown).count("Swords") == 0
    assert all("see" not in json.dumps(e) for e in K.view_events(FRAME, 1))
    look = next(e for e in K.view_events(FRAME, 1) if e["f"].get("how") == "look")
    assert look["f"]["cards"] == [{"e": 60, "n": "Plains"}]


def test_an_undone_action_leaves_each_seat_only_what_it_was_shown():
    actor = [e["kind"] for e in K.view_events(FRAME, 0) if e.get("act") == 1]
    other = [e["kind"] for e in K.view_events(FRAME, 1) if e.get("act") == 1]
    assert sorted(actor) == ["Refused", "Shown"] and other == ["Shown"]
    # An ask inside the action reads the facts so far.
    cut = FRAME.index(by_s(FRAME, 7)) + 1
    assert "SpellAbilityCast" in [e["kind"] for e in K.view_events(FRAME[:cut], 0)]
    # A committed action's events stay.
    assert "LandPlayed" in [e["kind"] for e in K.view_events(FRAME, 1)]


# --- the second draft: occurrences and the whole of a seat's input ------------


def test_two_options_with_one_identity_are_told_apart_by_what_caused_them():
    """Two triggers of one permanent for two causes share an entity and an
    ability key (13% of trigger-order asks in the prototype frames of 12-16);
    the cause tells them apart, and an engine id never does."""
    order = by_s(FRAME, 10)
    assert K.identity_key(order["opts"][0]["id"]) == K.identity_key(order["opts"][1]["id"])
    assert K.check_ask(order) == []
    assert K.option_index(order, order["opts"][1]["id"], order["opts"][1]["occ"]) == 1
    same = copy.deepcopy(order)
    same["opts"][1]["occ"] = same["opts"][0]["occ"]
    assert "two options the frame cannot tell apart" in K.check_ask(same)
    # In an order, options alike in everything stay apart by their place.
    same["opts"][0]["occ"]["n"], same["opts"][1]["occ"] = 0, {**same["opts"][0]["occ"], "n": 1}
    assert K.check_ask(same) == []
    # Anywhere else they are one option, and the fork merges them.
    cast = copy.deepcopy(by_s(FRAME, 4))
    cast["opts"][0]["occ"] = {"n": 0}
    assert any("ordinal" in b for b in K.check_ask(cast))


def seat_input(records, seat):
    """What a policy on `seat` is given over a whole frame: each of its asks
    as projected, each answer, and the history at each ask."""
    view = K.SeatView(records[0], seat)
    asks = {}
    out: list = [view.header]
    for r in records[1:]:
        if r["k"] == "dec":
            asks[r["s"]] = r
            ask = view.ask(r)
            if ask is not None:
                out.append((ask, view.history()))
        elif r["k"] == "ret":
            answer = view.answer(asks[r["s"]], r)
            if answer is not None:
                out.append(answer)
        else:
            view.feed(r)
    return out + [view.history()]


def test_a_seats_whole_input_does_not_move_with_what_it_cannot_know():
    """The swap test of contracts 3.4 on the whole input: two frames that
    differ in the cards hidden from seat 0, in every engine id, and in the
    labels give seat 0 the same asks, answers and history."""
    a, b = frame(), frame()
    # Plains is not swapped here: seat 0 is shown it before the game ends.
    swap = {"Swords to Plowshares": "Wrath of God",
            "Hidden Agenda Card": "Another Card", "Tundra": "Scrubland"}

    def remake(v, key=None):
        if isinstance(v, list):
            return sorted(str(remake(x, "n")) for x in v) if key == "n" else [remake(x, key) for x in v]
        if isinstance(v, dict):
            hidden_list = isinstance(v.get("n"), list) and v.get("s") == 0
            return {k: (x if hidden_list and k == "n" else remake(x, k)) for k, x in v.items()}
        if key in ("e", "host", "att") and isinstance(v, int):
            return 5000 - v          # every engine id moves, and so does their order
        if key in ("eng", "si"):
            return v + 77
        if key == "lbl":
            return "another label"
        if key == "n" and isinstance(v, str):
            return swap.get(v, v)
        return v

    for i, r in enumerate(b):
        if r["k"] == "dec":
            if r.get("obs"):
                r["obs"] = remake(r["obs"])
            for k in ("opts", "host", "subj"):
                if k in r:
                    r[k] = remake(r[k], k)
        elif r["k"] == "ev":
            r["f"] = remake(r["f"])
    assert a != b
    for r in b:
        K.validate(r)
    assert seat_input(a, 0) == seat_input(b, 0)
    assert seat_input(a, 1) != seat_input(b, 1)


def test_a_seats_input_holds_no_engine_id_label_or_other_seats_ask():
    view = K.SeatView(FRAME[0], 0)
    order = view.ask(by_s(FRAME, 10))
    flat = json.dumps(order)
    assert "lbl" not in flat and "eng" not in flat and "enters tapped" not in flat
    # Options come in the order of their keys; the frame's place is recovered.
    assert [json.dumps(o, sort_keys=True) for o in order["opts"]] == sorted(
        json.dumps(o, sort_keys=True) for o in order["opts"])
    for i in range(3):
        assert view.view_pick(10, view.frame_pick(10, i)) == i
    theirs = next(r for r in FRAME if r["k"] == "dec" and r["p"] == 1)
    assert view.ask(theirs) is None


def test_a_field_with_no_rule_is_refused_and_not_passed_through():
    view = K.SeatView(FRAME[0], 0)
    obs = copy.deepcopy(by_s(FRAME, 4)["obs"])
    obs["ents"][0]["secret"] = 1
    with pytest.raises(ValueError, match="no rule"):
        view.obs(obs)
    ev = copy.deepcopy(next(r for r in FRAME if r["k"] == "ev"))
    ev["f"]["text"] = "a description"
    with pytest.raises(ValueError, match="no rule"):
        view.event(ev)
    with pytest.raises(jsonschema.ValidationError):
        K.validate({**by_s(FRAME, 4), "obs": obs})


# --- what the second draft's review found (docs/ops/opus-v2-interface-review-2026-12-16.md) ---


def test_a_reference_the_seat_may_not_see_is_hidden_wherever_it_stands():
    """A trigger's cause may be a card in another seat's hand. Its name and
    its id are hidden in an option and on the stack as they are in an event."""
    view = K.SeatView(FRAME[0], 0)
    dec = copy.deepcopy(by_s(FRAME, 10))
    hidden = {"e": 44, "n": "Force of Will", "see": [1]}
    dec["opts"][0]["occ"] = {"cause": [{"k": "Card", "r": dict(hidden)}]}
    dec["obs"]["stack"] = [{"e": 13, "c": 0, "ak": dec["opts"][0]["id"]["ak"],
                            "occ": {"cause": [{"k": "Card", "r": dict(hidden)}]}, "tgt": [dict(hidden)]}]
    K.validate(dec)
    before = len(view._alias)
    flat = json.dumps(view.ask(dec))
    assert "Force of Will" not in flat and '"hid": 1' in flat
    assert (44, 0) not in view._alias and len(view._alias) >= before
    assert "Force of Will" in json.dumps(K.SeatView(FRAME[0], 1)._ref([hidden]))
    # The fork owes the mark: a card the seat is not shown, named with no `see`, is refused.
    assert K.unmarked_refs(dec) == []
    del dec["opts"][0]["occ"]["cause"][0]["r"]["see"]
    assert K.unmarked_refs(dec) == [44]
    f = frame()
    f[f.index(by_s(f, 10))] = dec
    assert any("with no `see`" in b for b in K.check_frame(f))


def test_an_alias_does_not_follow_a_card_the_seat_lost_sight_of():
    """The engine keeps a card's id through every zone. A card seen in a hand
    and later played face down is, to the seat that lost it, a new card."""
    obs = by_s(FRAME, 4)["obs"]
    shown = next(c for c in obs["ents"] if c["n"] == "Counterspell")
    later = copy.deepcopy(obs)
    card = next(c for c in later["ents"] if c["e"] == shown["e"])
    card.update(z="battlefield", fd=1, vis=[1])

    def aliases(mark):
        view = K.SeatView(FRAME[0], 0)
        first = next(c for c in view.obs(obs)["ents"] if c.get("n") == "Counterspell")["e"]
        if mark:
            card["sg"] = [1, 0]
        else:
            card.pop("sg", None)
        K.validate({**by_s(FRAME, 4), "obs": later})
        return first, {c["e"] for c in view.obs(later)["ents"] if c["z"] == "battlefield" and c["c"] == 1}

    first, after = aliases(mark=False)
    assert first in after                        # a card the seat followed keeps its alias
    first, after = aliases(mark=True)
    assert first not in after and len(after) == 2    # a card it lost comes back as another


def test_a_seats_input_does_not_move_with_the_order_or_the_count_of_what_it_cannot_see():
    """The writer's order of an observation's cards, the count of asks across
    the seats and the count of actions across the seats are the engine's, and
    none of them reaches a seat."""
    a, b = frame(), frame()
    for r in b:
        if r["k"] == "dec" and r.get("obs"):
            r["obs"]["ents"].reverse()
        if isinstance(r.get("s"), int) and r["s"] >= 4 and r["k"] in ("dec", "ret", "ev", "mark"):
            r["s"] += 100
        if "act" in r:
            r["act"] += 50
    assert K.check_frame(b) == []
    assert seat_input(a, 0) == seat_input(b, 0)
    flat = json.dumps(seat_input(a, 0)[1:])
    assert '"s":' not in flat


def test_another_seats_undone_action_leaves_a_seat_nothing():
    """An action of another seat reaches a seat's history when it commits. An
    undone one leaves no record and takes no alias."""
    def run(mark):
        view = K.SeatView(FRAME[0], 0)
        view.ask({"k": "dec", "s": 90, "t": 1, "p": 1, "cb": "chooseSpellAbilityToPlay()",
                  "form": "one", "act": 9, "ai": 0, "att": 0})
        view.feed({"k": "ev", "c": 500, "s": 90, "t": 1, "ph": "MAIN1", "act": 9,
                   "kind": "LandPlayed", "f": {"player": {"pi": 1}, "land": {"e": 77, "n": "Tundra"}}})
        mid = (view.history(), len(view._alias))
        view.feed({"k": "mark", "m": mark, "s": 90, "t": 1, "act": 9, "att": 0, "p": 1, "why": "cannot_pay"})
        return mid, view.history(), len(view._alias)

    mid, after, aliases = run("undo")
    assert mid == ([], 0) and after == [] and aliases == 0
    mid, after, aliases = run("commit")
    assert mid == ([], 0) and len(after) == 1 and aliases == 1


def test_a_budget_never_leads_the_decoder_to_a_dead_end():
    """Every pick `open_picks` offers can be finished: three options of weight
    3, 1 and 1 under a total of 3 with two picks owed do not offer the first."""
    d = {"form": "set", "opts": [{"id": {"num": i}} for i in range(3)], "min": 2, "max": 3,
         "cond": {"budget": {"total": 3, "w": [3, 1, 1]}}}
    assert K.open_picks(d, []) == ([1, 2], False) and K.answers(d) == 1

    def ends(dec, picks):
        still, may_end = K.open_picks(dec, picks)
        assert still or may_end, (dec, picks)
        for i in still:
            if len(picks) < 5:
                ends(dec, picks + [i])

    import itertools
    for w in itertools.product(range(4), repeat=3):
        for total, lo, rep in itertools.product(range(5), range(4), (False, True)):
            dec = {"form": "set", "opts": d["opts"], "min": lo, "max": 3, "rep": rep,
                   "cond": {"budget": {"total": total, "w": list(w)}}}
            if K.answers(dec):
                ends(dec, [])


def test_an_ask_with_nothing_to_choose_is_an_empty_forced_set():
    """The engine asks for one of no cards (a sacrifice with nothing to
    sacrifice). It is written as a forced set of nothing, whatever the row's form."""
    cb = next(k for k in K.catalogue()["callbacks"] if k.startswith("chooseSingleEntityForEffect("))
    dec = {"k": "dec", "s": 3, "t": 1, "ph": "MAIN1", "p": 0, "cb": cb, "form": "set", "opts": [],
           "min": 0, "max": 0, "forced": True}
    K.validate(dec)
    assert K.check_ask(dec) == [] and K.check_answer(dec, {"picks": []}) == []


def test_a_stopped_game_may_end_on_the_ask_it_stopped_at():
    f = frame()
    cut = f.index(by_s(f, 4, "ret"))
    end = {**f[-1], "cause": "stop"}
    assert not any("no answer" in b for b in K.check_frame(f[:cut] + [end]))
    assert any("no answer" in b for b in K.check_frame(f[:cut] + [f[-1]]))


def test_a_seat_sees_its_own_face_down_permanent():
    card = {"e": 1, "z": "battlefield", "c": 0, "fd": 1}
    assert K.sees(card, 0) and not K.sees(card, 1)


def test_a_probed_callback_is_marked_in_the_catalogue():
    rows = K.catalogue()["callbacks"]
    probed = sorted(k.split("(")[0] for k, r in rows.items() if r.get("probed"))
    assert probed == ["chooseCardsForConvokeOrImprovise", "chooseCardsToDelve", "chooseSingleStaticAbility"]
    assert all(rows[k]["d"] == "ask" for k in rows if rows[k].get("probed"))



# --- what real frames added (interface version 3) ----------------------------------


def test_an_option_points_at_a_card_the_observation_shows_the_seat():
    """A seat is given no label, so an option on a card that its observation
    does not hold would reach it with nothing behind it."""
    f = frame()
    ask = next(r for r in f if r["k"] == "dec" and r.get("obs") and r["form"] == "one" and r["p"] == 0)
    hidden = next(c for c in ask["obs"]["ents"] if c["z"] == "hand" and not K.sees(c, 0))
    ask["opts"] = [{"id": {"e": hidden["e"]}}, {"id": {"e": 99999}}] + ask["opts"]
    assert K.unshown_options(ask) == [hidden["e"], 99999]
    assert any("its observation does not show the seat" in b for b in K.check_frame(f))
    spell = by_s(frame(), 6)
    assert K.unshown_options(spell) == []
    spell["obs"]["stack"] = spell["obs"]["stack"][:1]
    assert K.unshown_options(spell) == [149]


def test_an_events_printed_text_reaches_no_seat():
    """The engine's text names cards by engine id and by name, whoever may see
    them, so a seat's history holds none of it."""
    text = {k: v["text"] for part in ("bus", "added") for k, v in K.events()[part].items() if v.get("text")}
    assert text["AddLog"] == ["message"] and text["SpellResolved"] == ["stackDescription"]
    for kind, fields in text.items():
        assert set(fields) <= set({**K.events()["bus"], **K.events()["added"]}[kind]["fields"])
    view = K.SeatView(FRAME[0], 0)
    ev = {"k": "ev", "c": 0, "s": -1, "t": 1, "ph": "MAIN1", "kind": "SpellResolved",
          "f": {"spell": {"e": 11, "n": "Change the Equation"}, "hasFizzled": False,
                "stackDescription": "Change the Equation (11) - counter Swords to Plowshares (41)"}}
    out = view.event(ev)
    assert "stackDescription" not in out["f"] and out["f"]["hasFizzled"] is False


def test_an_observation_before_the_first_turn_has_no_active_player():
    obs = copy.deepcopy(by_s(FRAME, 4)["obs"])
    del obs["glob"]["ap"]
    dec = dict(by_s(frame(), 4), obs=obs)
    K.validate(dec)
    assert "ap" not in K.SeatView(FRAME[0], 0).obs(obs)["glob"]


def test_a_card_first_met_in_an_option_is_refused():
    """Three copies of a spell are ordered before any of them is anywhere a
    seat can see. Named by their engine ids they would take aliases in the
    engine's order, and the seat's answer would then carry that order."""
    view = K.SeatView(FRAME[0], 0)
    obs = copy.deepcopy(by_s(FRAME, 4)["obs"])
    ask = {"k": "dec", "s": 0, "t": 1, "ph": "MAIN1", "p": 0, "cb": "orderSimultaneousSa(List)", "form": "order",
           "min": 2, "max": 2, "obs": obs,
           "opts": [{"id": {"ak": "a102067aec1e63db", "e": 235}}, {"id": {"ak": "a102067aec1e63db", "e": 236}}]}
    before = (dict(view._alias), dict(view._sg), dict(view._order), view._draw.getstate())
    with pytest.raises(K.Refusal, match="has not been shown"):
        view.ask(ask)
    # The view is as it was: a refusal is counted and the view is not half made.
    assert before == (view._alias, view._sg, view._order, view._draw.getstate())
    ask["opts"] = [{"id": {"ak": "a102067aec1e63db"}, "occ": {"n": n}} for n in (0, 1)]
    assert [o["occ"]["n"] for o in K.SeatView(FRAME[0], 0).ask(ask)["opts"]] == [0, 1]


# --- what the review of version 3 found (interface version 4) -------------------


def _ev(kind, f, **more):
    return {"k": "ev", "c": 0, "s": 0, "t": 3, "ph": "MAIN1", "kind": kind, "f": f, **more}


def test_only_a_move_tells_a_seat_that_a_hidden_card_took_part():
    """The bus says a card's stats changed for cards in hands and libraries
    too. A marker for each would tell a seat how many of the other seat's
    hidden cards change with the board, which no player could know."""
    hidden = {"e": 44, "n": "Barrowgoyf", "see": [1]}
    seen = {"e": 9, "n": "Thundering Falls"}
    view = K.SeatView(FRAME[0], 0)
    got = view.event(_ev("CardStatsChanged", {"cards": [dict(hidden), dict(seen), dict(hidden)], "transform": False}))
    assert [c.get("n") for c in got["f"]["cards"]] == ["Thundering Falls"] and "hid" not in json.dumps(got)
    assert view.event(_ev("CardStatsChanged", {"cards": [dict(hidden)], "transform": False})) is None
    # A hidden card that stands alone in a field: the event is not the seat's.
    assert view.event(_ev("CardTapped", {"card": dict(hidden), "tapped": True})) is None
    assert view.event(_ev("PlayerLivesChanged", {"player": {"pi": 1}, "oldLives": 40, "newLives": 38})) is not None
    # An event the seat is not given leaves nothing behind, an action's number included.
    acts = dict(view._acts)
    assert view.event(_ev("CardTapped", {"card": dict(hidden), "tapped": True}, act=77)) is None and view._acts == acts
    # A move is public: the seat is told a card it may not see moved.
    moved = view.event(_ev("CardChangeZone", {"card": dict(hidden), "from": {"z": "library", "pi": 1},
                                              "to": {"z": "hand", "pi": 1}}))
    assert moved["f"]["card"] == {"hid": 1}
    other = K.SeatView(FRAME[0], 1).event(_ev("CardStatsChanged", {"cards": [dict(hidden)]}))
    assert other["f"]["cards"][0]["n"] == "Barrowgoyf"
    kinds = {**K.events()["bus"], **K.events()["added"]}
    assert not kinds["CardStatsChanged"].get("hid") and kinds["CardChangeZone"]["hid"] and kinds["Shown"]["hid"]


def test_a_values_printed_text_reaches_no_seat():
    """The engine's notice of a value is a printed sentence that may hold the
    players' lobby names, and those hold the deck ids."""
    ev = _ev("Value", {"source": {"e": 9, "n": "Thundering Falls"},
                       "value": "Heur(1)-dc-864203 picked Heur(2)-dc-863947", "val": [{"pi": 1}]})
    got = K.SeatView(FRAME[0], 0).event(ev)
    assert "dc-86" not in json.dumps(got) and got["f"]["val"] == [{"pi": 1}]


def test_cards_first_met_in_an_event_take_no_alias_from_the_engines_order():
    """A seat shown another seat's hand is given the cards in the order they
    entered it. The aliases, and so every later observation, would carry it."""
    cards = [{"e": 300 + i, "n": n} for i, n in enumerate(["Sauron's Ransom", "Force Spike", "Change the Equation"])]
    ev = _ev("Shown", {"cards": cards, "zone": "hand", "owner": {"pi": 1}, "how": "look"}, see=[0])
    a, b = K.SeatView(FRAME[0], 0), K.SeatView(FRAME[0], 0)
    a.event(copy.deepcopy(ev))
    ev["f"]["cards"].reverse()
    b.event(ev)
    assert a._alias == b._alias and a.history() == [] == b.history()
    ev["f"]["cards"].reverse()
    a.feed(copy.deepcopy(ev))
    ev["f"]["cards"].reverse()
    b.feed(ev)
    # The list itself reaches the seat in the order of its aliases, not the engine's.
    assert a.history() == b.history() and len(a.history()[0]["f"]["cards"]) == 3
    # Cards that look alike are told apart by the game's seeded draw, not by their place.
    twins = [{"e": 400, "n": "Island"}, {"e": 401, "n": "Island"}]
    got = set()
    for seed in range(40):
        v = K.SeatView({**FRAME[0], "seed": seed}, 0)
        v.event(_ev("Shown", {"cards": copy.deepcopy(twins), "zone": "hand", "owner": {"pi": 1}, "how": "look"}))
        got.add(v._alias[(400, 0)] < v._alias[(401, 0)])
    assert got == {True, False}


def test_a_showing_hides_no_card_from_the_seat_it_shows_it_to():
    f = frame()
    ev = next(r for r in f if r["k"] == "ev" and r["kind"] == "Shown" and r.get("see") == [1])
    assert K.check_frame(f) == []
    ev["f"]["cards"][0]["see"] = [0]
    assert any("hides from a seat it shows them to" in b for b in K.check_frame(f))


def test_the_frames_check_and_the_reader_agree_on_what_is_refused():
    """A frame that passes `check_frame` is one the reader makes every seat's
    input from, so the store's checker and the trainer cannot disagree. An
    ability option whose source the seat has never met passes the option rule
    of point 13, which exempts an ability's host, and is refused by the reader."""
    f = frame()
    ask = by_s(f, 10)
    for i, o in enumerate(ask["opts"]):
        o["id"]["e"] = 700 + i
    assert K.unshown_options(ask) == []
    assert any("has not been shown" in b for b in K.check_frame(f))
    with pytest.raises(K.Refusal):
        view = K.SeatView(f[0], 0)
        for r in f[1:]:
            view.ask(r) if r["k"] == "dec" else view.feed(r)
