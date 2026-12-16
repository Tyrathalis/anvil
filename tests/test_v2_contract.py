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
                                  "stray_literal"])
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
        by_s(f, 4, "ret")["mdl"]["logp"] = []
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
    assert K.open_picks(order, []) == ([0, 1], False)
    assert K.open_picks(order, [1]) == ([0], False)
    assert K.open_picks(order, [1, 0]) == ([], True)
    a_set = {"form": "set", "min": 1, "max": 2, "opts": [{"id": {"e": i}} for i in range(3)]}
    assert K.open_picks(a_set, []) == ([0, 1, 2], False)
    assert K.open_picks(a_set, [2]) == ([0, 1], True)
    assert K.check_answer(a_set, {"picks": [2, 2]}) != []
    assert K.check_answer({**a_set, "rep": True}, {"picks": [2, 2]}) == []
    assert K.check_answer(by_s(FRAME, 9), {"num": 6}) == ["a number outside the range"]
    assert K.answers({"form": "set", "min": 0, "max": 0, "opts": a_set["opts"]}) == 1
    assert K.answers({"form": "number", "lo": 3, "hi": 3}) == 1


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
