"""The remake of version-4 frames at version 5 (`scripts/v2_upgrade_v4.py`; registry `O-096`).

The frames it writes are for the frame check and for tests. What is held here is that a version-4 frame comes
back as a frame the version-5 rules pass, with the calls, the refusals and the faults that version 4 left to
be inferred, and that a frame version 4 does not say enough of is refused and not guessed.
"""

from __future__ import annotations

import collections
import copy
import json
import sys
from pathlib import Path

import pytest

from anvil.v2 import contract as C
from tests._v2_runs import write_frames

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import v2_upgrade_v4 as U  # noqa: E402

FIXTURE = [json.loads(ln) for ln in (C.HERE / "fixtures" / "frame.jsonl").read_text().splitlines() if ln.strip()]
COMMANDERS = {(0, 0): 900, (1, 0): 901}          # a card id for each seat's commander


def as_version_4(records: list[dict]) -> list[dict]:
    """The part of the fixture version 4 could write, as version 4 wrote it: the opening, the asks outside
    an action and the attack that is declared three times. A call has no name, a refused declaration no mark,
    a faulted step no answer, a commander is named by its card, and an option and a stack entry carry the
    engine's own numbers."""
    names = {e: records[0]["players"][o]["cmd"][k] for (o, k), e in COMMANDERS.items()}
    out = [{k: v for k, v in records[0].items() if k != "asks"} | {"sv": 4, "iv": 4}]
    for r in copy.deepcopy(records[1:-1]):
        s = r.get("s", -1)
        if not (s <= 3 or 9 <= s <= 22):
            continue
        if r["k"] == "mark" and r["m"] == "redo":
            continue
        if r["k"] == "ret" and "ans" not in r:
            continue
        if r["k"] == "dec":
            for key in ("call", "ci", "catt", "par"):
                r.pop(key, None)
            for n, o in enumerate(r.get("opts", ())):
                o["eng"] = 500 + n
            if r.get("obs"):
                r["obs"]["ents"] = [{k: v for k, v in c.items() if k != "ph"} for c in r["obs"]["ents"]]
                r["obs"]["ents"] += [{"e": e, "n": names[e], "z": "command", "c": 0 if e == 900 else 1}
                                     for e in sorted(names)]
                for pl in r["obs"]["players"]:
                    if "cdmg" in pl:
                        pl["cdmg"] = [{"e": COMMANDERS[x["o"], x["k"]], "n": x["n"]} for x in pl["cdmg"]]
        out.append(r)
    end = copy.deepcopy(records[-1])
    end["n"]["whole_refused:declareAttackers(Player,Combat)"] = 1
    return out + [end]


def test_a_version_4_frame_comes_back_as_a_frame_version_5_passes():
    old = as_version_4(FIXTURE)
    kept = copy.deepcopy(old)
    notes: collections.Counter = collections.Counter()
    new = U.upgrade(old, notes)
    assert old == kept                                               # the records are not changed in place
    assert C.check_frame(new) == []
    assert (new[0]["sv"], new[0]["iv"], new[0]["asks"]) == (C.STORE_SCHEMA, C.INTERFACE_VERSION, {"plain_taps": False, "cost_order": False})
    decs = {r["s"]: r for r in new if r["k"] == "dec"}
    assert not any("eng" in o for d in decs.values() for o in d.get("opts", ()))
    # the calls: one an ask, but the steps of one declaration, which are one call
    want = {s: FIXTURE_DECS[s] for s in decs}
    calls = sorted({d["call"] for d in decs.values()})
    assert calls == list(range(len(calls)))
    for s, d in decs.items():
        assert (d["ci"], d.get("catt")) == (want[s]["ci"], want[s].get("catt")), s
    assert [[s for s, d in decs.items() if d["call"] == c] for c in calls if c >= decs[16]["call"]] == [
        [16, 17, 18], [19, 20], [21, 22]]
    # the refusals and the fault's answer are the fixture's own
    marks = [(r["s"], r["call"], r["why"]) for r in new if r["k"] == "mark"]
    assert marks == [(18, decs[16]["call"], "refused"), (20, decs[19]["call"], "fault:invalid_reply")]
    assert [r for r in new if r["k"] == "ret" and r["s"] == 20] == [{"k": "ret", "s": 20, "by": "fault",
                                                                      "why": "invalid_reply"}]
    # commander damage is by the owner's seat and the commander's place
    assert decs[16]["obs"]["players"][0]["cdmg"] == [{"o": 1, "k": 0, "n": 5}, {"o": 0, "k": 0, "n": 2}]
    assert notes["redo made (refused): declareAttackers(Player,Combat)"] == 1
    assert notes["redo made (fault): declareAttackers(Player,Combat)"] == 1
    assert notes["answer made for an ask with none"] == 1
    assert not notes["frames whose refused redos are not the end record's whole_refused count"]


FIXTURE_DECS = {r["s"]: r for r in FIXTURE if r["k"] == "dec"}


def test_a_frame_version_4_does_not_say_enough_of_is_refused():
    with pytest.raises(U.CannotUpgrade, match="not a version-4 frame"):
        U.upgrade(FIXTURE)
    old = as_version_4(FIXTURE)
    # a commander whose name no seat's list holds
    lost = copy.deepcopy(old)
    lost[0]["players"][1]["cmd"] = ["Another Commander"]
    with pytest.raises(U.CannotUpgrade, match="commander damage from 'Commander B'"):
        U.upgrade(lost)
    # a stack option where two entries have one host: version 4 does not say which was meant
    spell = copy.deepcopy(next(r for r in FIXTURE if r["k"] == "dec" and r["s"] == 6))
    for key in ("call", "ci", "act", "ai", "att"):
        spell.pop(key)
    spell["s"] = 9
    for o in spell["opts"]:
        o["id"].pop("at")
    two = [r for r in old if r.get("s", -1) < 9] + [spell, {"k": "ret", "s": 9, "by": "stock", "ans": {"picks": [0]}},
                                                     old[-1]]
    with pytest.raises(U.CannotUpgrade, match="a stack option of host 149, which 2 entries"):
        U.upgrade(two)
    # one entry of the host: the option gets its place from the bottom
    spell["opts"] = [o for o in spell["opts"] if o["id"]["e"] != 149]
    spell.update(max=1)
    made = next(r for r in U.upgrade(two) if r["k"] == "dec" and r["s"] == 9)
    assert [o["id"] for o in made["opts"]] == [{"e": 27, "ns": "stack", "at": 0}]


def test_a_run_is_remade_one_game_at_a_time(tmp_path):
    old = as_version_4(FIXTURE)
    bad = copy.deepcopy(old)
    bad[0].update(g=1, sv=3)
    run = write_frames(tmp_path / "run", [old, bad])
    notes = U.write(run, tmp_path / "out")
    assert notes["games written"] == 1 and notes["NOT UPGRADED: not a version-4 frame (sv 3)"] == 1
    back = list(U.frames(tmp_path / "out"))
    assert [(w, g) for w, g, _ in back] == [("inv-0000", 0)] and back[0][2] == U.upgrade(old)
