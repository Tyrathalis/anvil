"""The v2 interface freeze holds together (ADR-0144, point 1).

These tests are what the fork, the network and the store sessions share: the
catalogue covers the engine's callbacks at the pin, the fixture frame fits the
schema, an option is known by its identity and never by its label, and a seat's
view of a frame does not change when only what is hidden from it changes
(contracts 2.9, 3.4, 4.5).
"""

from __future__ import annotations

import collections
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


def test_catalogue_covers_every_cost_part_and_leaves_none_unread():
    """Every cost part has its asks, read from the fork's cost decision: a part is a list of steps, each a
    set of cards or one player, and an ask names its step as the part's name and the step's."""
    cat = K.catalogue()
    parts = cat["cost_parts"]
    assert set(parts) == set(K.engine_list("cost_parts"))
    cb = "getCostDecisionMaker(Player,SpellAbility,boolean,String)"
    for name, part in parts.items():
        assert set(part) <= {"asks", "via"} and isinstance(part["asks"], list), name
        steps = [a["step"] for a in part["asks"]]
        assert len(set(steps)) == len(steps), name
        for a in part["asks"]:
            assert (a["form"], a["ids"]) in (("set", ["entity"]), ("one", ["player"])), name
            row = K.ask_row({"cb": cb, "step": f"{name}.{a['step']}"})
            assert row == {"d": "ask", "step": f"{name}.{a['step']}", "form": a["form"], "ids": a["ids"],
                           "task": "cost"}
        if "via" in part:
            assert any(k.startswith(part["via"] + "(") and cat["callbacks"][k]["d"] == "ask"
                       for k in cat["callbacks"]), name
        # the part's name alone, or a step the part does not have, is no ask
        assert K.ask_row({"cb": cb, "step": name}) is None
        assert K.ask_row({"cb": cb, "step": f"{name}.nothing"}) is None
    assert sum(bool(p["asks"]) for p in parts.values()) == 23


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
    assert {r["m"] for r in FRAME if r["k"] == "mark"} == {
        "commit", "undo", "redo", "rollback", "drop", "replay", "replay_failed"}
    # It holds every shape of interface version 5 (the program that writes it lists them).
    decs = [r for r in FRAME if r["k"] == "dec"]
    opts = [o for r in decs for o in r.get("opts", [])]
    assert all(isinstance(r["call"], int) and isinstance(r["ci"], int) for r in decs)
    assert any(r.get("catt") for r in decs) and any("par" in r for r in decs)
    assert any("need" in r for r in decs if r["cb"].startswith("payManaCost("))
    assert any(o["id"] == {"sy": "U", "sp": "mana"} for o in opts) and any(o["id"] == {"lit": "life"} for o in opts)
    assert any((o.get("f") or {}).get("n", 0) >= 2 for o in opts)
    assert any("at" in o["id"] for o in opts)
    assert any(r["by"] == "fault" and "ans" not in r for r in FRAME if r["k"] == "ret")
    ents = [c for r in decs if r.get("obs") for c in r["obs"]["ents"]]
    assert any(c.get("ph") for c in ents)
    assert any(len(p.get("cdmg", ())) == 2 for r in decs if r.get("obs") for p in r["obs"]["players"])
    assert any(t.get("ns") == "stack" for r in decs if r.get("obs") for st in r["obs"]["stack"]
               for node in st.get("nodes", ()) for t in node.get("tgt", ()))
    assert FRAME[0]["asks"] == {"plain_taps": False, "cost_order": False}


def test_the_fixture_is_what_its_program_writes():
    out = subprocess.run([sys.executable, "scripts/v2_fixture.py", "--check"], capture_output=True, text=True,
                         cwd=K.HERE.parents[2])
    assert out.returncode == 0, out.stdout + out.stderr


def test_a_reader_refuses_a_version_it_does_not_know():
    old = frame()
    old[0]["sv"] = 4
    assert K.check_frame(old) == [f"schema version 4 is not {K.STORE_SCHEMA}"]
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

    # Seat 1's rolled-back cast shows seat 0 the Swords at ask 23: it is hidden from seat 0 before that.
    for r in b:
        if r["k"] == "dec" and r.get("obs") and r["s"] < 23:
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
    # Plains and Swords to Plowshares are not swapped here: seat 0 is shown them before the game ends.
    swap = {"Hidden Agenda Card": "Another Card", "Tundra": "Scrubland", "Time Warp": "Time Stretch"}

    def remake(v, key=None):
        if isinstance(v, list):
            return sorted(str(remake(x, "n")) for x in v) if key == "n" else [remake(x, key) for x in v]
        if isinstance(v, dict):
            hidden_list = isinstance(v.get("n"), list) and v.get("s") == 0
            return {k: (x if hidden_list and k == "n" else remake(x, k)) for k, x in v.items()}
        if key in ("e", "host", "att") and isinstance(v, int):
            return 5000 - v          # every engine id moves, and so does their order
        if key == "lbl":
            return "another label"
        if key == "n" and isinstance(v, str):
            return swap.get(v, v)
        return v

    for i, r in enumerate(b):
        if r["k"] == "dec":
            if r.get("obs"):
                r["obs"] = remake(r["obs"])
            for k in ("opts", "host", "subj", "about", "trunc"):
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
    assert "lbl" not in flat and "enters tapped" not in flat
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
                            "occ": {"cause": [{"k": "Card", "r": dict(hidden)}]}, "nodes": [{"ak": "00000000000000aa", "tgt": [dict(hidden)]}]}]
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
    the seats, the count of actions across the seats and the count of engine
    calls across the seats are the engine's, and none of them reaches a seat.
    Neither does the engine's order of a cost's parts or of the commanders."""
    a, b = frame(), frame()
    for r in b:
        if r["k"] == "dec" and r.get("obs"):
            # Cards of one name keep their order among themselves: the view tells alike cards apart by a draw
            # that goes with their place, and an option that stands for alike sources names the first of them.
            r["obs"]["ents"].sort(key=lambda c: c["n"], reverse=True)
            for pl in r["obs"]["players"]:
                if "cdmg" in pl:
                    pl["cdmg"].reverse()
        if isinstance(r.get("s"), int) and r["s"] >= 4 and r["k"] in ("dec", "ret", "ev", "mark"):
            r["s"] += 100
        if "from" in r:
            r["from"] += 100
        if "act" in r:
            r["act"] += 50
        for k in ("call", "par"):
            if k in r:
                r[k] = r[k] * 3 + 70
        if "need" in r:
            r["need"].reverse()
    assert K.check_frame(b) == []
    assert seat_input(a, 0) == seat_input(b, 0)
    flat = json.dumps(seat_input(a, 0)[1:])
    assert '"s":' not in flat
    # A call is named by its place among the seat's calls, and so is the call an ask's call was made inside.
    view = K.SeatView(FRAME[0], 0)
    asks = {r["s"]: view.ask(r) or {} for r in FRAME if r["k"] == "dec" and r["p"] == 0}
    assert [asks[s]["call"] for s in (0, 1, 3, 4)] == [0, 1, 2, 3]
    assert asks[26]["call"] == asks[28]["call"] == asks[27]["par"] != asks[27]["call"]
    assert [asks[s]["ci"] for s in (26, 27, 28)] == [0, 0, 1] and "par" not in asks[26]
    other = K.SeatView(FRAME[0], 1)
    assert (other.ask(by_s(FRAME, 2)) or {})["call"] == 0       # seat 1's first call, whatever the frame's count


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
    # A rolled-back action did not stand and what it did happened: the seat keeps what it was given.
    mid, after, aliases = run("rollback")
    assert mid == ([], 0) and [e["kind"] for e in after] == ["LandPlayed"] and aliases == 1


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
           "min": 0, "max": 0, "forced": True, "call": 3, "ci": 0}
    K.validate(dec)
    assert K.check_ask(dec) == [] and K.check_answer(dec, {"picks": []}) == []


def test_a_stopped_game_may_end_on_the_ask_it_stopped_at():
    f = frame()
    cut = f.index(by_s(f, 4, "ret"))
    end = {**f[-1], "cause": "stop"}
    assert not any("no answer" in b for b in K.check_frame(f[:cut] + [end]))
    assert any("no answer" in b for b in K.check_frame(f[:cut] + [f[-1]]))


def test_a_game_a_loop_cap_ended_may_end_on_the_ask_and_inside_the_action_it_capped():
    """Interface version 6, point 7: the cap fires inside the callback it counts. A turn cap does not."""
    f = frame()
    cut = f.index(by_s(f, 4, "ret"))
    for reason in ("loop:chooseNumber", "loop:probe:canPlayAndPayFor"):
        end = {**f[-1], "cause": "cap", "reason": reason}
        got = K.check_frame(f[:cut] + [end])
        assert not any("no answer" in b or "not closed" in b for b in got), got
    turn = K.check_frame(f[:cut] + [{**f[-1], "cause": "cap", "reason": "turn"}])
    assert any("no answer" in b for b in turn)


def test_a_seat_sees_its_own_face_down_permanent():
    card = {"e": 1, "z": "battlefield", "c": 0, "fd": 1}
    assert K.sees(card, 0) and not K.sees(card, 1)


def test_a_triggers_cause_holds_the_face_of_a_face_down_card_for_the_seats_that_know_it():
    """Interface version 6, point 4: the cause's key is the face-down key and the card's own stands beside it. The
    schema allowed the face on an option's identity alone; games of the precon pool showed it (12-22)."""
    f = frame()
    dec = next(r for r in f if r["k"] == "dec" and any(
        "ak" in c.get("r", {}) or "e" in c.get("r", {}) for o in r.get("opts", []) for c in o.get("occ", {}).get("cause", [])))
    cause = next(c for o in dec["opts"] for c in o.get("occ", {}).get("cause", []) if "e" in c.get("r", {}))
    own = "98803061a15725ff"
    cause["r"] = {"ak": K.FACE_DOWN_KEY, "e": cause["r"]["e"], "face": {"ak": own, "see": [1]}}
    jsonschema.validate(dec, K.store_schema())
    assert own in json.dumps(K.SeatView(f[0], 1)._ref([cause["r"]]))
    seen = json.dumps(K.SeatView(f[0], 0)._ref([cause["r"]]))
    assert own not in seen and "face" not in seen and K.FACE_DOWN_KEY in seen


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
    # An option on a stack entry points at the entry at its place, counted from the bottom.
    spell = by_s(frame(), 6)
    assert K.unshown_options(spell) == [] and K.misplaced_stack_refs(spell) == []
    assert [K.stack_index(spell["obs"], o["id"]["at"]) for o in spell["opts"]] == [2, 1, 0]
    spell["obs"]["stack"] = spell["obs"]["stack"][1:]
    assert K.misplaced_stack_refs(spell) == [(149, 2)]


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
           "min": 2, "max": 2, "obs": obs, "call": 0, "ci": 0,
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


# --- interface version 5: calls, marks, faults and the stack's places ---------------


def mark(records, kind, n=0):
    return [r for r in records if r["k"] == "mark" and r["m"] == kind][n]


def swap_records(f, a, b):
    i, j = f.index(a), f.index(b)
    f[i], f[j] = f[j], f[i]


# Each name is one rule of `check_frame`: the change that breaks it, and a word of what the check says.
BROKEN_V5 = {
    "no_call": (lambda f: by_s(f, 9).pop("call"), "no engine call"),
    "no_step": (lambda f: by_s(f, 9).pop("ci"), "no engine call"),
    "call_opens_late": (lambda f: by_s(f, 9).update(ci=1), "opens at step 1"),
    "step_skipped": (lambda f: by_s(f, 18).update(ci=3), "follows step 1"),
    "step_repeated": (lambda f: by_s(f, 18).update(ci=1), "follows step 1"),
    "call_of_two_seats": (lambda f: by_s(f, 2).update(call=by_s(f, 1)["call"], ci=1), "is seat 0's call"),
    "call_of_two_callbacks": (lambda f: by_s(f, 17).update(cb="declareBlockers(Player,Combat)", step="blocker"),
                              "call of declareAttackers"),
    "redo_of_no_call": (lambda f: mark(f, "redo").update(call=999), "which has no ask"),
    "redo_of_another_seats_call": (lambda f: mark(f, "redo").update(p=1), "and the call is seat 0's"),
    "redo_before_its_answer": (lambda f: swap_records(f, mark(f, "redo"), by_s(f, 18, "ret")), "have no answer"),
    "redo_of_an_earlier_call": (lambda f: mark(f, "redo").update(call=by_s(f, 7)["call"]),
                                "is no step of that call"),
    "redo_twice": (lambda f: f.insert(f.index(mark(f, "redo")), dict(mark(f, "redo"))), "is closed twice"),
    "ask_after_its_calls_redo": (lambda f: by_s(f, 19).update(call=by_s(f, 16)["call"], ci=3, catt=0),
                                 "which a redo closed"),
    "no_count_after_a_redo": (lambda f: [by_s(f, s).pop("catt") for s in (19, 20)],
                              "attempt count 0 after 1 refused calls"),
    "wrong_count_after_a_redo": (lambda f: [by_s(f, s).update(catt=2) for s in (19, 20)],
                                 "attempt count 2 after 1 refused calls"),
    "count_with_no_redo": (lambda f: by_s(f, 9).update(catt=1), "no refused call of its callback"),
    "count_changes_in_a_call": (lambda f: by_s(f, 20).update(catt=3), "in a call whose count is 1"),
    "no_answer_and_no_fault": (lambda f: by_s(f, 9, "ret").pop("ans"), "holds no answer and its answerer is model"),
    "stack_place_outside": (lambda f: by_s(f, 6)["opts"][2]["id"].update(at=3), "names stack entries [(149, 3)]"),
    "stack_host_disagrees": (lambda f: by_s(f, 6)["opts"][0]["id"].update(e=149, at=0),
                             "names stack entries [(149, 0)]"),
    "stack_target_outside": (lambda f: by_s(f, 6)["obs"]["stack"][0]["nodes"][0]["tgt"][0].update(at=5),
                             "names stack entries [(27, 5)]"),
    "ask_after_a_rollback": (lambda f: by_s(f, 24).update(act=3, ai=1), "of action 3, which is closed"),
    "rollback_then_commit": (lambda f: f.insert(f.index(mark(f, "rollback")) + 1,
                                                {**mark(f, "rollback"), "m": "commit"}), "is closed twice"),
    "rollback_taken_out": (lambda f: f.remove(mark(f, "rollback")), "action 3 is a play and is not closed"),
    "commit_taken_out": (lambda f: f.remove(mark(f, "commit")), "action 2 is a play and is not closed"),
    "undo_taken_out": (lambda f: f.remove(mark(f, "undo")), "action 1 is a play and is not closed"),
    "mark_of_another_seat": (lambda f: mark(f, "commit").update(p=1), "and the action is seat 0's"),
    "mark_of_another_attempt": (lambda f: mark(f, "undo").update(att=4), "and the action is seat 0's, attempt 0"),
    "mark_before_an_answer": (lambda f: swap_records(f, mark(f, "undo"), by_s(f, 7, "ret")),
                              "which has an ask with no answer"),
    "action_of_two_seats": (lambda f: by_s(f, 24).update(act=5, att=0), "in action 5"),
    "parent_unknown": (lambda f: by_s(f, 27).update(par=999), "made inside call 999"),
    "parent_is_itself": (lambda f: by_s(f, 27).update(par=by_s(f, 27)["call"]), "which no earlier ask is a step of"),
    "parent_changes_in_a_call": (lambda f: by_s(f, 28).update(par=by_s(f, 4)["call"]), "at this step and inside call"),
    "payment_says_no_need": (lambda f: by_s(f, 7).pop("need"), "does not say what is left to pay"),
    "life_outside_a_payment": (lambda f: by_s(f, 4)["opts"].append({"id": {"lit": "life"}}),
                               "literals ['life'] that the catalogue's row does not take"),
    "pass_inside_a_payment": (lambda f: by_s(f, 7)["opts"].append({"id": {"lit": "none"}}),
                              "literals ['none'] that the catalogue's row does not take"),
    "no_settings_of_the_asks": (lambda f: f[0].pop("asks"), "does not name the settings of the asks"),
}


@pytest.mark.parametrize("name", sorted(BROKEN_V5))
def test_a_frame_that_breaks_a_rule_of_version_5_is_refused(name):
    change, says = BROKEN_V5[name]
    f = frame()
    assert K.check_frame(f) == []
    change(f)
    got = K.check_frame(f)
    assert any(says in b for b in got), got


def test_after_a_faults_redo_the_next_call_of_the_callback_may_be_a_new_one():
    """The third proof chain of 12-19: a fault's redo owes no attempt. A declaration's heuristic rows carry the
    count; a target's, a cost's or a damage step's stock answer is not written, and the next call of the
    callback (another target of the same spell) is a new call at 0. A refusal's redo still owes the count."""
    f = frame()
    for s in (21, 22):
        by_s(f, s).pop("catt")
    assert K.check_frame(f) == []
    g = frame()
    mark(g, "redo", 1)["why"] = "refused"
    for s in (21, 22):
        by_s(g, s).pop("catt")
    assert any("attempt count 0 after 2 refused calls" in b for b in K.check_frame(g))


def test_a_crashed_game_may_end_on_one_open_ask_and_no_more():
    f = frame()
    crash = {**f[-1], "cause": "crash", "reason": "wire_void"}
    cut = f.index(by_s(f, 9, "ret"))
    assert not any("no answer" in b for b in K.check_frame(f[:cut] + [crash]))
    assert any("ask 9 has no answer" in b for b in K.check_frame(f[:cut] + [f[-1]]))
    # two open asks: only the one the game was lost in may stand
    two = [r for r in f[:f.index(by_s(f, 10, "ret"))] if not (r["k"] == "ret" and r["s"] == 9)]
    assert [b for b in K.check_frame(two + [crash]) if "no answer" in b] == ["ask 9 has no answer"]
    # a stopped or a crashed game may end inside the action it opened last, and no other game may
    inside = f[:f.index(by_s(f, 7))]
    assert not any("is not closed" in b for b in K.check_frame(inside + [crash]))
    assert any("action 1 is a play and is not closed" in b for b in K.check_frame(inside + [f[-1]]))


def test_a_fault_may_hold_no_answer_and_says_why():
    f = frame()
    ret = by_s(f, 20, "ret")
    assert ret == {"k": "ret", "s": 20, "by": "fault", "why": "invalid_reply"}
    K.validate(ret)
    for bad in ({**ret, "by": "model", "mdl": {"logp": [-0.1], "temp": 1.0}}, {k: v for k, v in ret.items() if k != "why"},
                {**ret, "by": "stock"}):
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)
    view = K.SeatView(f[0], 0)
    for r in f[1:f.index(ret)]:
        view.ask(r) if r["k"] == "dec" else None if r["k"] == "ret" else view.feed(r)
    assert view.answer(by_s(f, 20), ret) == {"by": "fault"}


def test_the_marks_of_version_5_fit_the_schema_and_no_other_shape_does():
    redo, rollback = mark(FRAME, "redo"), mark(FRAME, "rollback")
    assert redo == {"k": "mark", "m": "redo", "s": 18, "t": 1, "call": by_s(FRAME, 16)["call"], "p": 0,
                    "why": "refused"}
    assert mark(FRAME, "redo", 1)["why"] == "fault:invalid_reply"
    assert rollback == {"k": "mark", "m": "rollback", "s": 23, "t": 1, "act": 3, "att": 0, "p": 1, "why": "cannot_pay"}
    K.validate({**redo, "why": "dead_end"})
    for bad in ({**redo, "act": 3}, {k: v for k, v in redo.items() if k != "call"}, {**redo, "why": "tired"},
                {**redo, "why": "fault:tired"}, {k: v for k, v in redo.items() if k != "why"},
                {k: v for k, v in rollback.items() if k != "act"}):
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)


def test_the_new_shapes_of_a_record_fit_the_schema_and_the_old_ones_do_not():
    pay = by_s(frame(), 7)
    K.validate(pay)
    for change in (lambda d: d["opts"][0].update(eng=5), lambda d: d["obs"]["players"][0].update(cdmg=[{"e": 1, "n": 2}]),
                   lambda d: d["obs"]["ents"][0].update(ph=0), lambda d: d["opts"][1]["f"].update(n=1),
                   lambda d: d["need"].append({"num": 2}), lambda d: d["need"].append({"sy": "U", "sp": "color"}),
                   lambda d: d["need"].append({"num": 0}), lambda d: d.update(catt=0), lambda d: d.pop("ci")):
        bad = copy.deepcopy(pay)
        change(bad)
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)
    spell = by_s(frame(), 6)
    for change in (lambda d: d["obs"]["stack"][0].update(si=4), lambda d: d["opts"][0]["id"].pop("at"),
                   lambda d: d["opts"][0]["id"].pop("ns")):
        bad = copy.deepcopy(spell)
        change(bad)
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)
    game = frame()[0]
    for change in (lambda g: g.pop("asks"), lambda g: g["asks"].pop("cost_order"), lambda g: g["asks"].update(plain_taps=1)):
        bad = copy.deepcopy(game)
        change(bad)
        with pytest.raises(jsonschema.ValidationError):
            K.validate(bad)
    # two stack entries of one host are two options, told apart by their places
    a, b = spell["opts"][1]["id"], spell["opts"][2]["id"]
    assert a["e"] == b["e"] and K.identity_key(a) != K.identity_key(b) and K.check_ask(spell) == []


def view_of(seat, upto=None):
    """A seat's view fed the fixture, and each of its asks as the view gave it."""
    view, asks = K.SeatView(FRAME[0], seat), {}
    for r in FRAME[1:upto]:
        if r["k"] == "dec":
            got = view.ask(r)
            if got is not None:
                asks[r["s"]] = got
        elif r["k"] != "ret":
            view.feed(r)
    return view, asks


def test_a_seat_is_given_the_fields_of_version_5_each_by_its_rule():
    view, asks = view_of(0)
    assert view.header["asks"] == {"plain_taps": False, "cost_order": False}
    # what is left to pay, in an order of its own
    pay = asks[7]
    assert pay["need"] == sorted(by_s(FRAME, 7)["need"], key=lambda x: json.dumps(x, sort_keys=True))
    assert pay["need"] != by_s(FRAME, 7)["need"]
    # a merged source's count, a unit of floating mana and life are options like any other
    ids = [o["id"] for o in pay["opts"]]
    assert {"sy": "U", "sp": "mana"} in ids and {"lit": "life"} in ids
    assert [o["f"] for o in pay["opts"] if "f" in o] == [{"n": 2}]
    # a stack entry's place is kept, and the stack is in the frame's order: the place names the same entry
    spell = asks[6]
    for o in spell["opts"]:
        entry = spell["obs"]["stack"][K.stack_index(spell["obs"], o["id"]["at"])]
        assert entry["e"] == o["id"]["e"] and o["id"]["ns"] == "stack"
    assert sorted(o["id"]["at"] for o in spell["opts"]) == [0, 1, 2]
    aimed = spell["obs"]["stack"][0]["nodes"][0]["tgt"][0]
    assert aimed == {"e": spell["obs"]["stack"][2]["e"], "ns": "stack", "at": 0}
    # a phased-out permanent is public, and commander damage comes by owner and place
    board = asks[16]["obs"]
    assert [c.get("n") for c in board["ents"] if c.get("ph")] == ["Teferi's Isle"]
    assert board["players"][0]["cdmg"] == [{"o": 0, "k": 0, "n": 2}, {"o": 1, "k": 0, "n": 5}]
    other, theirs = view_of(1)
    assert [c.get("ph") for c in theirs[24]["obs"]["ents"] if c.get("ph")] == [1]
    assert theirs[24]["obs"]["players"][0]["cdmg"] == board["players"][0]["cdmg"]
    # the counts of a call are the seat's own
    assert (asks[19]["ci"], asks[19]["catt"], asks[20]["ci"], asks[20]["catt"]) == (0, 1, 1, 1)
    assert "catt" not in asks[16]


def test_a_refused_call_is_told_to_the_seat_that_was_asked_and_to_no_other():
    mine, asks = view_of(0)
    refused = [e for e in mine.history() if e["kind"] == K.REFUSED and "call" in e]
    assert [(e["call"], e["f"]["why"]) for e in refused] == [
        (asks[16]["call"], "refused"), (asks[19]["call"], "fault:invalid_reply")]
    theirs, _ = view_of(1)
    assert not [e for e in theirs.history() if "call" in e]
    assert all("call" not in e or e["kind"] == K.REFUSED for e in mine.history())
    # the simple view of the events says the same
    assert [e["call"] for e in K.view_events(FRAME, 0) if e["kind"] == K.REFUSED and "call" in e] == [
        by_s(FRAME, 16)["call"], by_s(FRAME, 19)["call"]]
    assert not [e for e in K.view_events(FRAME, 1) if "call" in e]


def test_a_rolled_back_action_keeps_what_it_showed_and_an_undone_one_does_not():
    """Seat 1's cast is returned to its hand by the engine. Seat 0 saw the card on the stack and keeps both
    moves, and the card it is later shown in seat 1's hand is the card it saw. Had the action been undone,
    seat 0 would hold nothing of it."""
    mine, asks = view_of(0)
    moves = [e for e in mine.history() if e["kind"] == "CardChangeZone" and "n" in e["f"]["card"]]
    assert [(e["f"]["from"]["z"], e["f"]["to"]["z"]) for e in moves] == [("hand", "stack"), ("stack", "hand")]
    seen = moves[0]["f"]["card"]
    assert seen["n"] == "Swords to Plowshares" and moves[1]["f"]["card"] == seen
    assert [c["e"] for c in asks[25]["obs"]["ents"] if c.get("n") == "Swords to Plowshares"] == [seen["e"]]
    assert not [e for e in mine.history() if e["kind"] == K.ROLLED_BACK]     # the acting seat's record alone
    theirs, _ = view_of(1)
    assert [e["f"] for e in theirs.history() if e["kind"] == K.ROLLED_BACK] == [{"why": "cannot_pay"}]
    assert len([e for e in theirs.history() if e["kind"] == "CardChangeZone"
                and e["f"]["card"]["n"] == "Swords to Plowshares"]) == 2

    undone = frame()
    mark(undone, "rollback")["m"] = "undo"
    view = K.SeatView(undone[0], 0)
    for r in undone[1:]:
        view.ask(r) if r["k"] == "dec" else None if r["k"] == "ret" else view.feed(r)
    assert not [e for e in view.history() if e["kind"] == "CardChangeZone" and "n" in e["f"]["card"]]


def test_the_frame_checks_self_test_holds_on_the_fixture():
    """The weakened readers of versions 5 to 7 and the broken marks are caught on the fixture, but those the
    fixture holds no shape for: they are held on real frames."""
    v2_frame_check = frame_check()
    lines = v2_frame_check.self_test([frame()]) + v2_frame_check.broken_marks([frame()])
    assert lines[0] == "the reader as it is: passes" and len(lines) == 54
    # The fixture holds no card whose hidden place most of the older weakenings read: those are held on real
    # frames. Every reader of version 5 and every broken mark is caught on the fixture.
    first = next(i for i, ln in enumerate(lines) if "id of an engine call" in ln)
    new = lines[first:]
    # The fixture holds no hidden card with a count of lost sight and no draw that proves a place: those two
    # readers and the mirrored places are held on a run's frames. Its face-down card's choice is the only
    # hidden choice of the self-test, since no card of the live pool is cast face down (interface version 6,
    # point 12).
    held_on_runs = {"a reader that keys aliases on every seat's count of lost sight",
                    "a reader that gives a hidden card's counts of lost sight",
                    "a frame whose library places are mirrored, bottom for top"}
    failed = v2_frame_check.self_test_failed(new)
    assert len(new) == 40 and {v2_frame_check.label_of(ln) for ln in failed} == held_on_runs, failed
    # two of the refused are the call rules of the proofs' review of 12-19: a call made inside another call
    # than it was, and a payment's need that grows
    assert sum(ln.split(": ", 1)[1].startswith("caught") for ln in new) == 21
    assert sum(ln.endswith(": refused") for ln in new) == 16
    assert "a reader that gives the length of a hidden card's choices: caught (by the remake that varies lengths)" in new
    assert "a reader that gives another seat's answers as pending (the encoded input): caught" in new
    assert v2_frame_check.self_test_failed(["a reader that x: NOT caught", "the reader as it is: FAILS",
                                            "a frame: NOT refused", "a frame: no frame of the self-test has a place"])
    assert not v2_frame_check.self_test_failed([f"a reader that x: caught, {v2_frame_check.FIXTURE_ONLY}"])


def test_the_place_rule_holds_a_place_to_the_draw_and_refuses_a_mirrored_library():
    """A seat that knows the top of a library knows the card drawn from it (interface version 6, point 12)."""
    v2_frame_check = frame_check()
    game = {"k": "game", "players": [{}, {}]}

    def ask(s, t, ph, tops, lib=5):
        return {"k": "dec", "s": s, "t": t, "ph": ph, "p": 0,
                "obs": {"players": [{"lib": lib}, {"lib": 5}],
                        "ents": [{"z": "library", "c": 0, "e": e, "top": top, "vis": [0]} for e, top in tops]}}

    def draw(e, t):
        return {"k": "ev", "t": t, "ph": "DRAW", "kind": "CardChangeZone",
                "f": {"card": {"e": e}, "from": {"z": "library", "pi": 0}, "to": {"z": "hand", "pi": 0}}}

    began = {"k": "ev", "t": 2, "ph": "UNTAP", "kind": "TurnBegan", "f": {"turnOwner": {"pi": 0}}}
    good = [game, ask(1, 1, "MAIN1", [(7, 0), (8, 1)]), began, draw(7, 2), ask(2, 2, "MAIN1", [(8, 0)], lib=4)]
    assert v2_frame_check.places(good) == []
    # the second card did not move up with the draw
    assert v2_frame_check.places(good[:4] + [ask(2, 2, "MAIN1", [(8, 1)], lib=4)])
    # the drawn card was not the one on top
    assert v2_frame_check.places(good[:3] + [draw(8, 2), ask(2, 2, "MAIN1", [(7, 0)], lib=4)])
    # a shuffle leaves nothing proved
    shuffle = {"k": "ev", "t": 2, "ph": "DRAW", "kind": "Shuffle", "f": {"player": {"pi": 0}}}
    assert v2_frame_check.places(good[:3] + [shuffle, ask(2, 2, "MAIN1", [(8, 3)], lib=4)]) == []
    # two cards at one place, and a place outside the library
    assert v2_frame_check.places([game, ask(1, 1, "MAIN1", [(7, 0), (8, 0)])])
    assert v2_frame_check.places([game, ask(1, 1, "MAIN1", [(7, 5)])])
    flipped = v2_frame_check.mirrored(good)
    assert flipped is not None and v2_frame_check.places(flipped)


ENCODED_ON_A_VARIANT = {
    "a reader that gives a hidden card's choices as a pending answer (the encoded input)": "values",
    "a reader that gives the length of a hidden card's choices as a pending answer (the encoded input)": "lengths",
    "a reader that counts the engine ids of the hidden cards as a pending answer (the encoded input)": "aliases"}


def test_the_swap_keeps_another_seats_open_action_and_its_events_together():
    """The remake renumbers an action on its events and on the ask that opened it alike. With the ask's number left
    as it was, the reader held none of the action's events back, and the swap reported a leak in every game that
    ended inside another seat's action (the proof chain of 12-22)."""
    game = {"k": "game", "players": [{"name": "a", "deck": "a"}, {"name": "b", "deck": "b"}]}
    ev = {"k": "ev", "c": 0, "s": 0, "t": 1, "ph": "MAIN1", "kind": "CardTapped", "act": 4,
          "f": {"card": {"e": 1, "n": "Forest"}, "tapped": True}}
    dec = {"k": "dec", "s": 0, "t": 1, "ph": "MAIN1", "p": 1, "act": 4, "call": 0}
    out = frame_check().remake([game, dec, ev], 0)
    acts = {r["k"]: r["act"] for r in out if "act" in r}
    assert acts["dec"] == acts["ev"] != 4


def test_the_swap_compares_the_encoded_input_on_every_remake_variant(monkeypatch):
    """Interface version 6, point 12, after the reviews of 12-21 (`O-192`): the encoded input was compared on
    the base remake alone. Three readers leak, as a pending answer, one thing the base remake keeps and one
    variant changes. A pending answer is in the encoded input and not in the seat's input, so only the encoded
    comparison on that variant can catch each, and it does. On the base remake alone none is caught."""
    check = frame_check()
    lines = check.self_test([frame()], only=set(ENCODED_ON_A_VARIANT))
    assert lines == [f"{label}: caught (by the remake that varies {vary})"
                     for label, vary in ENCODED_ON_A_VARIANT.items()]
    monkeypatch.setattr(check, "VARIES", (None,))
    assert check.self_test([frame()], only=set(ENCODED_ON_A_VARIANT)) == [
        f"{label}: NOT caught" for label in ENCODED_ON_A_VARIANT]


def test_the_swap_of_a_seat_names_the_variant_the_encoded_input_moved_with(monkeypatch):
    """The run's own swap, seat by seat, compares the encoded input on each variant and names the one it moved
    with. The reader as it is moves with none."""
    from anvil.v2 import store

    check = frame_check()
    tables = check.every_row_tables()
    records = frame()
    assert check.swap_seat(records, 0, check.seat_input(records, 0), tables)[0] == []
    pend = store.SeatReader._pending

    def lengths(self, dec, ask):
        hidden = [c for c in (dec.get("obs") or {}).get("ents", ()) if not K.sees(c, self.seat)]
        return pend(self, dec, ask) + [{"cb": "leak", "num": sum(len(c.get("cho", ())) for c in hidden)}]

    monkeypatch.setattr(store.SeatReader, "_pending", lengths)
    problems, _ = check.swap_seat(records, 0, check.seat_input(records, 0), tables)
    assert problems == [("swap: the encoded input moved with the hidden lengths", "")]


def test_the_encoded_input_is_read_against_tables_that_hold_the_names():
    """The swap read the encoded input against empty tables, so no name and no ability key met a table row
    and the encoder's table branch was never compared (the reviews of 12-21). A run is read against the tables
    a trainer and a server read, and the fixture against tables that hold every name. The encoder's own counts
    say which branch a comparison stood on."""
    check = frame_check()
    assert (check.CARDS, check.ABILITIES) == ("data/embeddings/cf2ca6ba-qwen3",
                                              "data/embeddings/abil-cf2ca6ba-m14-qwen3")
    counts = collections.Counter()
    rows = check.encoded_input(frame(), 0, check.every_row_tables(), counts)
    assert counts["read"] == len(rows) > 0 and counts["refused"] == 0
    assert counts["name_in_table"] > 0 and counts["ability_in_table"] > 0
    assert counts["name_outside_table"] == 0 and counts["ability_outside_table"] == 0
    # the rows are in the input: the same frame against empty tables is another input
    from anvil.v2 import encode

    empty = collections.Counter()
    assert check.encoded_input(frame(), 0, encode.Tables({}, {}), empty) != rows
    assert empty["name_in_table"] == 0 and empty["name_outside_table"] == counts["name_in_table"]
    # the self-test stands on tables with rows when none is given
    assert check.TABLES is None         # no run's tables are loaded in a test
    seen = []
    kept = check.encode.Encoder

    class Spy(kept):
        def __init__(self, tables):
            seen.append(tables)
            super().__init__(tables)

    check.encode.Encoder = Spy
    try:
        check.self_test([frame()], only={"a reader that gives another seat's answers as pending (the encoded input)"})
    finally:
        check.encode.Encoder = kept
    assert seen and all(t.card_row.get("any name at all") is not None for t in seen)


def frame_check():
    sys.path.insert(0, str(K.HERE.parents[2] / "scripts"))
    try:
        import v2_frame_check
    finally:
        sys.path.pop(0)
    return v2_frame_check


def test_the_swap_owes_the_other_seat_a_change_only_where_a_card_is_hidden():
    """A game lost at its first ask, before a hand is dealt, shows neither seat anything the other may not see,
    so the swap changes nothing either sees and that is no problem (the restart read, 12-20)."""
    check = frame_check()
    full = frame()
    assert check.hides_from(full, 0, 1)         # the fixture shows seat 1 a card seat 0 may not see
    assert not check.hides_from(full, 1, 0)
    first = next(i for i, r in enumerate(full) if r["k"] == "dec")
    cut = json.loads(json.dumps(full[:first + 1]).replace('"see"', '"seen"'))
    assert not check.hides_from(cut, 0, 1) and not check.hides_from(cut, 1, 0)


def test_a_call_refused_whole_with_no_redo_mark_is_a_problem_of_the_writer():
    """The end record counts the calls the engine refused whole, callback by callback. Each is closed by a
    `redo` that says `refused`: a refused declaration that left no mark would leave its answers in the
    seat's later asks."""
    check = frame_check()
    assert check.writer_rules(frame()) == []
    unmarked = [r for r in frame() if not (r["k"] == "mark" and r["m"] == "redo" and r["why"] == "refused")]
    assert check.writer_rules(unmarked) == [
        "the end record: 1 calls refused whole and 0 redo marks that say refused, of declareAttackers(Player,Combat)"]
    uncounted = frame()
    uncounted[-1]["n"].pop("whole_refused:declareAttackers(Player,Combat)")
    assert any("0 calls refused whole and 1 redo marks" in b for b in check.writer_rules(uncounted))
    # a redo for a fault or a dead end is no refusal of the engine's and is not counted
    assert mark(frame(), "redo", 1)["why"] == "fault:invalid_reply"


def test_a_targeting_nodes_last_refusal_is_marked_as_its_fault_and_counts():
    """The fifth set the engine refuses for one node closes its call with `fault:reask_exhausted` (Shred Memory,
    12-24: a seat that mixed two graveyards five times). For any other callback that reason is no refusal."""
    check = frame_check()
    for cb, wrong in (("chooseTargetsFor(SpellAbility)", 0), ("declareAttackers(Player,Combat)", 1)):
        rs = json.loads(json.dumps(frame()))
        m = next(r for r in rs if r["k"] == "mark" and r["m"] == "redo" and r["why"] == "refused")
        for r in rs:
            if r["k"] == "dec" and r.get("call") == m["call"]:
                r["cb"] = cb
        m["why"] = "fault:reask_exhausted"
        rs[-1]["n"].pop("whole_refused:declareAttackers(Player,Combat)")
        rs[-1]["n"][f"whole_refused:{cb}"] = 1
        assert sum("calls refused whole" in b for b in check.writer_rules(rs)) == wrong


def test_a_reader_the_first_games_do_not_catch_is_tried_on_later_games(monkeypatch):
    """The self-test's first games may hold nothing a weakened reader reads wrongly. Each such reader is
    tried on the run's later games, those readers alone, until a game catches it."""
    check = frame_check()
    lines = ["the reader as it is: passes", "a reader that a: caught", f"a reader that b: {check.NO_PLACE}",
             "a reader that c: NOT caught", f"a reader that d: {check.NO_PLACE}"]
    asked = []

    def self_test(games, only=frozenset()):
        asked.append((games[0], sorted(only)))
        found = {"g1": {"a reader that b": "NOT caught"}, "g2": {"a reader that b": "caught", "a reader that c": "caught"}}
        return [f"{label}: {found.get(games[0], {}).get(label, check.NO_PLACE)}" for label in sorted(only)]

    monkeypatch.setattr(check, "self_test", self_test)
    got, read = check.widen(lines, iter(["g1", "g2", "g3"]))
    assert got == ["the reader as it is: passes", "a reader that a: caught", "a reader that b: caught, in a later game",
                   "a reader that c: caught, in a later game", f"a reader that d: {check.NO_PLACE}"]
    # every later game is read while a reader is open, each for the open readers alone
    assert read == 3 and asked[0] == ("g1", ["a reader that b", "a reader that c", "a reader that d"])
    assert asked[2] == ("g3", ["a reader that d"])
    assert check.self_test_failed(got) == [f"a reader that d: {check.NO_PLACE}"]
    # a place the swap passed stays a reader not caught, and nothing is read once every reader is caught
    got, read = check.widen(lines[:3], iter(["g1"]))
    assert got[2] == "a reader that b: NOT caught" and read == 1
    assert check.widen(lines[:2], iter(["g1", "g2"])) == (lines[:2], 0)


def test_a_weakened_reader_with_nothing_to_read_wrongly_is_told_from_one_the_swap_passes():
    """On the fixture alone some of the older weakenings have no place: no rollback mark names another
    seat. The self-test says so, and says `NOT caught` only of a reader whose input differs. Since version 6
    the fixture's face-down stack entry holds an ability key hidden from seat 0, so the reader that keeps it
    is caught on the fixture alone."""
    check = frame_check()
    by = {ln.rsplit(": ", 1)[0]: ln.rsplit(": ", 1)[1] for ln in check.self_test([frame()])}
    assert by["a reader that keeps the ability key of a hidden reference"] == "caught"
    assert check.NO_PLACE in by.values()
    assert by["a reader that gives engine ids"] == "caught"
    only = check.self_test([frame()], only={"a reader that gives engine ids"})
    assert only == ["a reader that gives engine ids: caught"]


def test_a_pick_is_open_exactly_where_some_answer_not_excluded_holds_it():
    """`open_picks` opens a pick exactly where some whole answer holds it that the ask's sizes and its budget allow
    and that no failed prefix excludes, and the stop where the picks are such an answer. Held against a brute force
    over both conditions together: version 6 judged them apart, and a budget with an excluded pair was a dead end
    (Astra's review of 12-23, finding 7). The fork's `V2Ask.open` owes the same rule."""
    import itertools
    import random

    rng = random.Random(20261220)
    checked = collections.Counter()
    for _ in range(2500):
        form = rng.choice(["set", "set", "one"])
        n = rng.randint(1, 4)
        rep = form == "set" and rng.random() < 0.4
        lo, hi = (1, 1) if form == "one" else sorted((rng.randint(0, 3), rng.randint(0, 4)))
        top = hi if rep else min(hi, n)
        combos = itertools.combinations_with_replacement if rep else itertools.combinations
        every = [c for k in range(lo, top + 1) for c in combos(range(n), k)]
        if not every:
            continue
        out = rng.sample(every, rng.randint(0, min(3, len(every))))
        dec = {"form": form, "opts": [{"id": {"lit": str(i)}} for i in range(n)], "min": lo, "max": hi,
               "rep": rep, **({"out": [list(o) for o in out]} if out else {})}
        allowed = set(every) - set(out)
        if form == "set" and rng.random() < 0.6:
            w, total = [rng.randint(0, 4) for _ in range(n)], rng.randint(0, 8)
            dec["cond"] = {"budget": {"total": total, "w": w}}
            allowed = {a for a in allowed if sum(w[i] for i in a) <= total}
        elif not out:
            continue
        kind = ("budget" if "cond" in dec else "") + ("out" if out else "")
        assert K.answers(dec) == min(2, len(allowed)), dec
        if not allowed:
            continue

        def holds(a, prefix):
            have = collections.Counter(a)
            return all(have[x] >= v for x, v in collections.Counter(prefix).items())

        todo = [[]]
        while todo:
            picks = todo.pop()
            still, end = K.open_picks(dec, picks)
            room = [i for i in range(n) if rep or i not in picks] if len(picks) < top else []
            assert still == [i for i in room if any(holds(a, picks + [i]) for a in allowed)], (dec, picks)
            assert end == (tuple(sorted(picks)) in allowed), (dec, picks)
            assert still or end, (dec, picks)
            checked[kind] += 1
            todo += [picks + [i] for i in still]
    assert min(checked[k] for k in ("out", "budget", "budgetout")) > 1000


def test_the_reviews_board_of_a_budget_with_an_excluded_pair_is_no_dead_end():
    """Season of Loss as version 6 had it: weights 1, 2 and 3 of 5 with {1, 2} excluded. After the first pick
    nothing leads to a place with no pick and no stop."""
    dec = {"form": "set", "opts": [{"id": {"num": i}} for i in range(3)], "min": 2, "max": 2,
           "cond": {"budget": {"total": 5, "w": [2, 2, 3]}}, "out": [[1, 2]]}
    assert K.open_picks(dec, [1]) == ([0], False) and K.open_picks(dec, [2]) == ([0], False)


def test_a_number_is_open_exactly_where_it_is_in_range_and_not_excluded():
    """The number asks of the test above (interface version 6, points 1 and 9): the values excluded, the runs a
    decoder may pick, the forced count and the answer's check, each against the values written out."""
    import random

    rng = random.Random(20261222)
    forced = 0
    for _ in range(400):
        lo = rng.randint(0, 5)
        hi = lo + rng.randint(1, 12)
        out = sorted(rng.sample(range(max(0, lo - 2), hi + 3), rng.randint(1, min(6, hi - lo))))
        dec = {"form": "number", "lo": lo, "hi": hi, "out": out}
        allowed = {v for v in range(lo, hi + 1) if v not in out}
        assert K.number_out(dec) == set(range(lo, hi + 1)) - allowed
        for u in range(lo, hi + 1):
            for v in range(u, hi + 1):
                assert K.number_run_open(dec, u, v) == any(u <= x <= v for x in allowed), (dec, u, v)
        assert K.answers(dec) == min(2, len(allowed)), dec
        forced += len(allowed) == 1
        for v in range(lo - 1, hi + 2):
            assert (K.check_answer(dec, {"num": v}) == []) == (v in allowed), (dec, v)
    assert forced


@pytest.mark.parametrize("down", [False, True])
def test_a_permanents_public_characteristics_move_the_other_seats_encoded_input(down):
    """The bar of interface version 6, Changed characteristics and Face-down cards: power and toughness, types,
    colours and keywords (a ward among them) reach the input of the seat that does not control the card, face up
    and face down. What a face-down card is does not."""
    check = frame_check()
    tables = check.every_row_tables()
    f = frame()
    f = f[:next(i for i, r in enumerate(f) if r["k"] == "dec" and any(
        e["z"] == "battlefield" and e["c"] != r["p"] for e in r.get("obs", {}).get("ents", []))) + 1]
    seat = f[-1]["p"]
    at = next(i for i, e in enumerate(f[-1]["obs"]["ents"]) if e["z"] == "battlefield" and e["c"] != seat)

    def read(**fields):
        g = copy.deepcopy(f)
        card = g[-1]["obs"]["ents"][at]
        for k in ("fd", "ty", "col", "kw", "vis", "cho"):
            card.pop(k, None)
        card.update(pt=[2, 2], ty=["Creature"], col=[], kw=[])
        if down:
            card["fd"] = 1
        card.update(fields)
        jsonschema.validate(g[-1], K.store_schema())
        got = check.encoded_input(g, seat, tables)[-1]
        assert not isinstance(got, str), got
        return got

    base = read()
    assert read() == base
    seen = [base]
    for fields in ({"pt": [2, 3]}, {"ty": ["Creature", "Land"]}, {"col": ["R"]}, {"kw": ["Flying"]},
                   {"kw": ["Ward:2"]}, {"kw": ["Ward:3"]}):
        got = read(**fields)
        assert got not in seen, fields
        seen.append(got)
    assert (read(n="Hill Giant") == base) == down
