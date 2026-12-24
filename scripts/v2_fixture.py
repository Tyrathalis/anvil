"""Write the hand-written frame of the v2 contract (a utility; ADR-0144, point 1).

    uv run python scripts/v2_fixture.py [--check]

The frame is `anvil/v2/contract/fixtures/frame.jsonl`, at the contract's
interface version. It is one short game that holds every shape a reader and a
writer must agree on, and it is no game the engine could play: the
observation barely changes from ask to ask. It holds every pick form and every
answerer but a handover, and by the count of its asks (`s`):

- 4 to 7, an action of four asks that is undone: a mode, a target on the stack
  where two entries have one host and one entry targets another, and a payment
  that says what is left to pay and offers a merged source, a unit of floating
  mana and life;
- 8, the next attempt, committed;
- 9 to 15, a number, an order whose options share an identity, a forced ask, a
  fault with the stock answer applied, a coverage answer, a card name and a
  cost part;
- 16 to 22, an attack of several steps refused whole and asked again, a step
  of the second attempt that came to a fault and has no answer, and the stock
  declaration's rows;
- 23 and 24, a heuristic seat's cast that the engine rolled back after it
  showed the card, and the seat's pass;
- 25 to 28, a committed cast whose payment has an ask of another call between
  its two steps, made inside the payment's call and naming it; the second
  step is forced;
- 29, a yes-or-no that decides a payment and says the mana of the cost;
- 30, an observation with a phased-out permanent and commander damage;
- 31 to 36, interface version 6: an X refused at 5, its undo naming the ask
  of the failed prefix (`fail`), the option asked again with 5 excluded
  (`out`) and a set ask whose empty answer is excluded, a mana activation
  that did not stand inside the cast that did (`drop`), and a priority ask
  that names an option closed whole (`trunc`); a face-up creature an effect
  gave flying (`ty`, `col`, `kw`) and a face-down spell on the stack whose
  own key is held in `face` for its controller;
- 39 to 47, interface version 7: a recorded heuristic seat's cast that the
  model's road replayed alike (`replay`), with a target ask and a payment, an
  X, two targets with a division and what was paid, on the stack entry and on
  the cast's event; a play whose replay the rules refused (`replay_failed`); a
  name the heuristic chose from hidden cards (`reads_hidden`); a mode choice
  by pawprints with a budget; a prompt that names the card and the zone it is
  about (`about`); a discard of two or of one of a type; and a vote. Their
  board holds each new public field: the first player, speed, the Ring,
  restricted mana, an enchanted seat, links seen and unseen, a dungeon's
  room, a Class's level, a Room's open door, public marks and goad, the land plays, hand
  size and extra turns where they are not the usual, a battle's protector and
  a chosen mode and parity.

`--check` writes nothing and fails when the file on disk is not what this
program writes. The checked-in file is the record; this program saves
hand-editing it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import contract as K  # noqa: E402

OUT = K.HERE / "fixtures" / "frame.jsonl"
A, B, C2, D2, E2 = ("a655b13306dd4e76", "71137e6fc3d17b5a", "8e82d2ba8df8c712", "6263bd32bff0e2ec",
                    "0001d2b4d431d2d1")
ISLAND, SWORDS, FALLS = "00000000000000aa", "00000000000000bb", "00000000000000cc"
PAY = "payManaCost(ManaCost,CostPartMana,SpellAbility,String,ManaConversionMatrix,boolean)"
PRIORITY = "chooseSpellAbilityToPlay()"
ATTACK = "declareAttackers(Player,Combat)"
YN = [{"id": {"lit": "no"}}, {"id": {"lit": "yes"}}]


def obs(ph: str = "MAIN1", stage: int = 0) -> dict[str, Any]:
    """The observation. Stage 1 adds the board the attack is declared on, with
    a phased-out permanent and commander damage; stage 2 has seat 0 know the
    card that seat 1's rolled-back cast showed it."""
    ents = [
        {"e": 9, "n": "Thundering Falls", "z": "hand", "c": 0},
        {"e": 11, "n": "Change the Equation", "z": "hand", "c": 0},
        {"e": 13, "n": "Command Tower", "z": "battlefield", "c": 0},
        {"e": 40, "n": "Counterspell", "z": "hand", "c": 1, "vis": [0, 1]},
        {"e": 41, "n": "Swords to Plowshares", "z": "hand", "c": 1, **({"vis": [0, 1]} if stage >= 2 else {})},
        {"e": 50, "n": "Island", "z": "library", "c": 0, "vis": [0], "top": 0},
        {"e": 60, "n": "Plains", "z": "library", "c": 1, "vis": [1], "top": 0},
        # a face-down card's choice is as hidden as its face (interface version 6, point 12: the swap varies it)
        {"e": 70, "n": "Hidden Agenda Card", "z": "battlefield", "c": 1, "fd": 1, "vis": [1], "cho": {"col": ["blue"]}}]
    players: list[dict[str, Any]] = [{"life": 40, "hand": 2, "lib": 5}, {"life": 40, "hand": 2, "lib": 6}]
    if stage >= 1:
        ents += [
            {"e": 20, "n": "Runeclaw Bear", "z": "battlefield", "c": 0, "pt": [2, 2]},
            {"e": 21, "n": "Grizzly Bears", "z": "battlefield", "c": 0, "pt": [2, 2]},
            {"e": 71, "n": "Jace Beleren", "z": "battlefield", "c": 1, "cnt": {"LOYALTY": 3}},
            {"e": 72, "n": "Teferi's Isle", "z": "battlefield", "c": 1, "ph": 1}]
        # Damage from seat 1's commander, and from seat 0's own while another seat controlled it.
        players[0].update(life=33, cdmg=[{"o": 1, "k": 0, "n": 5}, {"o": 0, "k": 0, "n": 2}])
    return {
        "glob": {"turn": 1, "ph": ph, "ap": 0}, "players": players, "ents": ents,
        "rest": [{"s": 0, "o": 0, "n": ["Arcane Signet", "Forest", "Mountain", "Sol Ring"], "whole": True},
                 {"s": 0, "o": 1, "n": ["Brainstorm"]},
                 {"s": 1, "o": 1, "n": ["Brainstorm", "Path to Exile", "Swamp", "Tundra", "Wrath of God"],
                  "whole": True}],
        "stack": []}


def paying(o: dict[str, Any], floating: int) -> dict[str, Any]:
    """An observation with two Islands alike in everything and mana floating."""
    o["ents"] += [{"e": 15, "n": "Island", "z": "battlefield", "c": 0},
                  {"e": 16, "n": "Island", "z": "battlefield", "c": 0}]
    if floating:
        o["players"][0]["mana"] = {"U": floating}
    return o


class Frame:
    """The records as they are written, with the counters a writer keeps."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []
        self.events = 0
        self.calls = 0

    def ev(self, kind: str, f: dict[str, Any], s: int, t: int = 1, ph: str | None = "MAIN1", **kw: Any) -> None:
        self.records.append({"k": "ev", "c": self.events, "s": s, "t": t, "ph": ph, "kind": kind, "f": f, **kw})
        self.events += 1

    def dec(self, s: int, p: int, cb: str, form: str, call: int | None = None, ci: int = 0,
            o: dict[str, Any] | None = None, **kw: Any) -> None:
        """An ask. It opens a new engine call unless `call` names an open one."""
        if call is None:
            call, self.calls = self.calls, self.calls + 1
        d: dict[str, Any] = {"k": "dec", "s": s, "t": kw.pop("t", 1), "ph": kw.pop("ph", "MAIN1"), "p": p,
                             "cb": cb, "form": form, "call": call, "ci": ci, **kw}
        if form != "number":
            d.setdefault("min", 1)
            d.setdefault("max", 1)
        if not d.get("forced"):
            d["obs"] = o if o is not None else obs()
        self.records.append(d)

    def ret(self, s: int, by: str, ans: dict[str, Any] | None, **kw: Any) -> None:
        r: dict[str, Any] = {"k": "ret", "s": s, "by": by, **({} if ans is None else {"ans": ans}), **kw}
        if by == "model" and ans is not None:
            d = next(x for x in self.records if x["k"] == "dec" and x["s"] == s)
            r["mdl"] = {"logp": [-0.25] * (K.decoder_steps(d, ans["picks"]) if "picks" in ans else 1),
                        "temp": 1.0}
        self.records.append(r)

    def mark(self, m: str, s: int, **kw: Any) -> None:
        self.records.append({"k": "mark", "m": m, "s": s, "t": 1, **kw})

    @property
    def call(self) -> int:
        """The call the last ask opened."""
        return self.calls - 1


def build() -> list[dict[str, Any]]:
    f = Frame()
    f.records.append({
        "k": "game", "sv": K.STORE_SCHEMA, "iv": K.INTERFACE_VERSION, "g": 0, "seed": 20261216,
        "fmt": "Commander", "pool": "cf2ca6ba", "fork_commit": "08a27b571b",
        "players": [{"name": "Anvil(1)-deck-a", "deck": "deck-a", "cmd": ["Commander A"], "ans": "model",
                     "ckpt": "fixture", "knows_list": True},
                    {"name": "Heur(2)-deck-b", "deck": "deck-b", "cmd": ["Commander B"], "ans": "stock",
                     "knows_list": True}],
        "caps": {"turn": 52, "windows": 1650, "loop": 256, "stack": 999}, "handover": [],
        "stops": {"share": 0.05, "steps": [{"own": True, "ph": "DRAW", "empty": True}]}, "events": True,
        "asks": {"plain_taps": False, "cost_order": False}})
    f.ev("StartingLife", {"player": {"pi": 0}, "life": 40}, -1, t=0, ph=None)
    f.ev("StartingLife", {"player": {"pi": 1}, "life": 40}, -1, t=0, ph=None)
    f.dec(0, 0, "chooseStartingPlayer(boolean)", "one", t=0, ph=None, opts=[{"id": {"pi": 0}}, {"id": {"pi": 1}}])
    f.ret(0, "model", {"picks": [0]})
    f.dec(1, 0, "mulliganKeepHand(Player,int)", "yes_no", t=0, ph=None, opts=YN)
    f.ret(1, "model", {"picks": [1]})
    f.dec(2, 1, "mulliganKeepHand(Player,int)", "yes_no", t=0, ph=None, opts=YN)
    f.ret(2, "stock", {"picks": [1]})
    f.ev("TurnBegan", {"turnOwner": {"pi": 0}, "turnNumber": 1}, 2)
    # A priority ask that offers nothing but the pass is skipped at the bridge and kept (contracts 2.3.2).
    f.dec(3, 0, PRIORITY, "one", ph="UPKEEP", skip="pass_only", opts=[{"id": {"lit": "pass"}}])
    f.ret(3, "forced", {"picks": [0]})
    pri = [{"id": {"lit": "pass"}}, {"id": {"e": 9, "ak": A}, "lbl": "Play land", "f": {"kind": "land"}},
           {"id": {"e": 11, "ak": D2}, "lbl": "Change the Equation", "f": {"kind": "spell"}}]

    # An action that the engine refuses and that is undone whole (contracts 2.2.10).
    f.dec(4, 0, PRIORITY, "one", opts=pri, act=1, ai=0, att=0)
    f.ret(4, "model", {"picks": [2]})
    f.ev("SpellAbilityCast", {"sa": {"e": 11, "ak": D2}, "stackIndex": 0}, 4, act=1)
    f.ev("Shown", {"cards": [{"e": 9, "n": "Thundering Falls"}], "zone": "hand", "owner": {"pi": 0},
                   "how": "reveal"}, 4, act=1)
    f.dec(5, 0, "chooseModeForAbility(SpellAbility,List,int,int,boolean)", "set", host=11, ak=D2, act=1, ai=1,
          att=0, opts=[{"id": {"e": 11, "ak": B}, "lbl": "Counter target spell with mana value 2 or less."},
                       {"id": {"e": 11, "ak": C2},
                        "lbl": "Counter target red or green spell with mana value 6 or less."}])
    f.ret(5, "model", {"picks": [0]})
    # Three spells on the stack, listed from the top. Two have one host, and an option names an entry by
    # its place counted from the bottom. The top entry targets the bottom one, in the same way.
    spells = obs()
    spells["stack"] = [{"e": 149, "c": 1, "ak": D2, "nodes": [{"ak": D2, "tgt": [{"e": 27, "ns": "stack", "at": 0}]}]},
                       {"e": 149, "c": 1, "ak": D2, "nodes": [{"ak": D2, "tgt": [{"pi": 0}]}]}, {"e": 27, "c": 1, "ak": D2}]
    f.dec(6, 0, "chooseTargetsFor(SpellAbility)", "set", o=spells, step="target", host=11, ak=B, act=1, ai=2,
          att=0, opts=[{"id": {"e": 27, "ns": "stack", "at": 0}}, {"id": {"e": 149, "ns": "stack", "at": 1}},
                       {"id": {"e": 149, "ns": "stack", "at": 2}}])
    f.ret(6, "model", {"picks": [1]})
    # A payment: what is left to pay, and a source of each kind. The two Islands are one option.
    f.dec(7, 0, PAY, "one", o=paying(obs(), 1), step="source", host=11, ak=D2, act=1, ai=3, att=0,
          need=[{"sy": "U", "sp": "mana"}, {"sy": "U/P", "sp": "mana"}, {"num": 1}],
          opts=[{"id": {"e": 13, "ak": E2}}, {"id": {"e": 15, "ak": ISLAND}, "f": {"n": 2}},
                {"id": {"sy": "U", "sp": "mana"}}, {"id": {"lit": "life"}}])
    f.ret(7, "model", {"picks": [0]})
    f.mark("undo", 7, act=1, att=0, p=0, why="cannot_pay")

    # The seat is asked again with the refused continuation closed.
    f.dec(8, 0, PRIORITY, "one", opts=pri[:2], act=2, ai=0, att=1)
    f.ret(8, "model", {"picks": [1]})
    f.ev("LandPlayed", {"player": {"pi": 0}, "land": {"e": 9, "n": "Thundering Falls"}}, 8, act=2)
    f.mark("commit", 8, act=2, att=1, p=0)
    f.dec(9, 0, "announceRequirements(SpellAbility,int,int,String)", "number", lo=0, hi=5, host=11, ak=D2)
    f.ret(9, "model", {"num": 3})
    f.dec(10, 0, "orderSimultaneousSa(List)", "order", min=3, max=3, opts=[
        {"id": {"e": 13, "ak": A}, "occ": {"cause": [{"k": "Card", "r": {"e": 9}}]},
         "lbl": "Whenever a permanent you control enters tapped, untap it. [Thundering Falls]"},
        {"id": {"e": 13, "ak": A}, "occ": {"cause": [{"k": "Card", "r": {"e": 11}}]},
         "lbl": "Whenever a permanent you control enters tapped, untap it. [Change the Equation]"},
        {"id": {"e": 13, "ak": B}}])
    f.ret(10, "model", {"picks": [1, 0, 2]})
    # An ask whose whole legal answer is unique never reaches the server (contracts 2.3.1).
    f.dec(11, 0, "chooseSingleEntityForEffect(FCollectionView,DelayedReveal,SpellAbility,String,boolean,Player,Map)",
          "one", forced=True, opts=[{"id": {"e": 13}}])
    f.ret(11, "forced", {"picks": [0]})
    # A fault: the model's reply was outside the options, and the stock answer was applied once.
    f.dec(12, 0, "confirmTrigger(WrappedAbility)", "yes_no", opts=YN)
    f.ret(12, "fault", {"picks": [1]}, why="invalid_reply", **{"try": {"picks": [5]}})
    # A callback with no traffic at the pool is answered by the stock controller and counted as coverage.
    f.dec(13, 0, "chooseSprocket(Card,List)", "one", opts=[{"id": {"num": 1}}, {"id": {"num": 2}}])
    f.ret(13, "coverage", {"picks": [0]}, why="unenumerated")
    f.dec(14, 0, "chooseCardName(SpellAbility,Predicate,String,String)", "one", host=13, q="Card.nonLand",
          opts=[{"id": {"sy": "Counterspell", "sp": "card"}}, {"id": {"sy": "Swords to Plowshares", "sp": "card"}},
                {"id": {"sy": "Change the Equation", "sp": "card"}}])
    f.ret(14, "model", {"picks": [0]})
    f.dec(15, 0, "getCostDecisionMaker(Player,SpellAbility,boolean,String)", "set", step="CostSacrifice.cards",
          opts=[{"id": {"e": 13}}, {"id": {"e": 9}}])
    f.ret(15, "model", {"picks": [1]})
    # What a seat is shown: seat 0 looks at the top of seat 1's library; seat 1 learns only that it looked.
    f.ev("Shown", {"cards": [{"e": 60, "n": "Plains", "see": [0, 1]}], "zone": "library", "owner": {"pi": 1},
                   "how": "look"}, 15)
    f.ev("Shown", {"cards": [{"e": 41, "n": "Swords to Plowshares", "see": [1]}], "zone": "hand",
                   "owner": {"pi": 1}, "how": "look"}, 15, see=[1])
    f.ev("Shuffle", {"player": {"pi": 1}}, 15)
    f.ev("SpellResolved", {"spell": {"e": 13, "ak": E2}, "hasFizzled": False}, 15)

    # An attack is the attackers and then a defender for each that has more than one. The engine judges it
    # whole. The first declaration is refused: a redo closes its call, and the asks that follow are a new
    # call that carries the count of refused calls.
    combat = {"ph": "COMBAT_DECLARE_ATTACKERS", "cond": {"whole": True}}
    bears = [{"id": {"e": 20}}, {"id": {"e": 21}}]
    whom = [{"id": {"pi": 1}}, {"id": {"e": 71}}]

    def declare(s: int, call: int | None = None, catt: int = 0) -> None:
        more = {**combat, **({"catt": catt} if catt else {})}
        f.dec(s, 0, ATTACK, "set", call=call, o=obs("COMBAT_DECLARE_ATTACKERS", 1), step="attackers", min=0,
              max=2, opts=bears, **more)

    def defend(s: int, ci: int, attacker: int, catt: int = 0) -> None:
        more = {**combat, **({"catt": catt} if catt else {})}
        f.dec(s, 0, ATTACK, "one", call=f.call, ci=ci, o=obs("COMBAT_DECLARE_ATTACKERS", 1), step="defender",
              subj={"e": attacker}, opts=whom, **more)

    declare(16)
    f.ret(16, "model", {"picks": [0, 1]})
    defend(17, 1, 20)
    f.ret(17, "model", {"picks": [0]})
    defend(18, 2, 21)
    f.ret(18, "model", {"picks": [1]})
    f.mark("redo", 18, call=f.call, p=0, why="refused")
    declare(19, catt=1)
    f.ret(19, "model", {"picks": [0]})
    # A step that came to a fault has a row and no answer: the whole declaration becomes the stock one.
    defend(20, 1, 20, catt=1)
    f.ret(20, "fault", None, why="invalid_reply")
    f.mark("redo", 20, call=f.call, p=0, why="fault:invalid_reply")
    declare(21, catt=2)
    f.ret(21, "fault", {"picks": [0]}, why="invalid_reply")
    defend(22, 1, 20, catt=2)
    f.ret(22, "fault", {"picks": [0]}, why="invalid_reply")
    f.ev("AttackersDeclared", {"player": {"pi": 0}, "attackersMap": []}, 22, ph="COMBAT_DECLARE_ATTACKERS")

    # A heuristic seat's cast that the engine returned to its owner by its own procedure. The action did not
    # stand, and what it showed stays shown: seat 0 saw the card on the stack and knows it in the hand.
    f.dec(23, 1, PRIORITY, "one", o=obs(stage=1), act=3, ai=0, att=0,
          opts=[{"id": {"lit": "pass"}}, {"id": {"e": 41, "ak": SWORDS}, "f": {"kind": "spell"}}])
    f.ret(23, "stock", {"picks": [1]})
    swords = {"e": 41, "n": "Swords to Plowshares"}
    f.ev("CardChangeZone", {"card": dict(swords), "from": {"z": "hand", "pi": 1}, "to": {"z": "stack", "pi": 1}},
         23, act=3)
    f.ev("CardChangeZone", {"card": dict(swords), "from": {"z": "stack", "pi": 1}, "to": {"z": "hand", "pi": 1}},
         23, act=3)
    f.mark("rollback", 23, act=3, att=0, p=1, why="cannot_pay")
    # A draw: a move from a hidden zone to a hidden zone, which names the card to the hand's owner alone.
    f.ev("CardChangeZone", {"card": {"e": 95, "n": "Island", "see": [1]}, "from": {"z": "library", "pi": 1},
                            "to": {"z": "hand", "pi": 1}}, 23)
    f.dec(24, 1, PRIORITY, "one", o=obs(stage=2), act=4, ai=0, att=0,
          opts=[{"id": {"lit": "pass"}}, {"id": {"e": 41, "ak": SWORDS}, "f": {"kind": "spell"}}])
    f.ret(24, "stock", {"picks": [0]})

    # A cast that stands. Its payment is one call of two steps, and the colour its first source makes is an
    # ask of another call between them. The second step has one source left and is forced.
    late = obs(stage=2)
    f.dec(25, 0, PRIORITY, "one", o=obs(stage=2), act=5, ai=0, att=0,
          opts=[{"id": {"lit": "pass"}}, {"id": {"e": 9, "ak": FALLS}, "f": {"kind": "spell"}}])
    f.ret(25, "model", {"picks": [1]})
    f.dec(26, 0, PAY, "one", o=paying(obs(stage=2), 0), step="source", host=9, ak=FALLS, act=5, ai=1, att=0,
          need=[{"sy": "U", "sp": "mana"}, {"num": 1}],
          opts=[{"id": {"e": 13, "ak": E2}}, {"id": {"e": 15, "ak": ISLAND}, "f": {"n": 2}}])
    f.ret(26, "model", {"picks": [0]})
    payment = f.call
    f.dec(27, 0, "chooseColor(String,SpellAbility,ColorSet)", "one", o=paying(obs(stage=2), 0), host=13, ak=E2,
          act=5, ai=2, att=0, par=payment, opts=[{"id": {"sy": "U", "sp": "color"}}, {"id": {"sy": "G", "sp": "color"}}])
    f.ret(27, "model", {"picks": [0]})
    f.dec(28, 0, PAY, "one", call=payment, ci=1, step="source", host=9, ak=FALLS, act=5, ai=3, att=0,
          forced=True, need=[{"num": 1}], opts=[{"id": {"e": 15, "ak": ISLAND}, "f": {"n": 2}}])
    f.ret(28, "forced", {"picks": [0]})
    f.ev("SpellAbilityCast", {"sa": {"e": 9, "ak": FALLS}, "stackIndex": 0}, 28, act=5)
    f.mark("commit", 28, act=5, att=0, p=0)
    # A yes or a no that decides a payment says the mana of the cost.
    f.dec(29, 0, "payCostToPreventEffect(Cost,SpellAbility,boolean,FCollectionView)", "yes_no", o=obs(stage=2),
          host=13, ak=E2, need=[{"num": 2}], opts=YN)
    f.ret(29, "model", {"picks": [0]})
    f.dec(30, 0, PRIORITY, "one", o=late, ph="MAIN2", skip="pass_only", opts=[{"id": {"lit": "pass"}}])
    f.ret(30, "forced", {"picks": [0]})

    # Interface version 6. A board where an effect gave a creature flying, and a face-down spell on the stack.
    def v6() -> dict[str, Any]:
        o = obs(stage=2)
        o["glob"]["ph"] = "MAIN2"
        o["ents"].append({"e": 22, "n": "Grizzly Bears", "z": "battlefield", "c": 0, "pt": [2, 2],
                          "ty": ["Bear", "Creature"], "col": ["G"], "kw": ["Flying"]})
        o["stack"] = [{"e": 74, "c": 1, "ak": K.FACE_DOWN_KEY, "face": {"ak": C2, "see": [1]}}]
        return o
    xcast = [{"id": {"lit": "pass"}}, {"id": {"e": 11, "ak": D2}, "f": {"kind": "spell"}}]
    announce = "announceRequirements(SpellAbility,int,int,String)"
    f.dec(31, 0, PRIORITY, "one", o=v6(), ph="MAIN2", opts=xcast, act=6, ai=0, att=0)
    f.ret(31, "model", {"picks": [1]})
    f.dec(32, 0, announce, "number", o=v6(), ph="MAIN2", lo=0, hi=5, q="X", host=11, ak=D2, act=6, ai=1, att=0)
    f.ret(32, "model", {"num": 5})
    f.mark("undo", 32, act=6, att=0, p=0, why="cannot_pay", fail=32)
    # The same option again: the refused X is excluded and the action stands at 2.
    f.dec(33, 0, PRIORITY, "one", o=v6(), ph="MAIN2", opts=xcast, act=7, ai=0, att=1)
    f.ret(33, "model", {"picks": [1]})
    f.dec(34, 0, announce, "number", o=v6(), ph="MAIN2", lo=0, hi=5, q="X", host=11, ak=D2, act=7, ai=1, att=1,
          out=[5])
    f.ret(34, "model", {"num": 2})
    f.dec(35, 0, "chooseCardsForConvokeOrImprovise(SpellAbility,ManaCost,CardCollectionView,boolean,boolean,Integer)",
          "set",
          o=v6(), ph="MAIN2", min=0, max=2, host=11, ak=D2, act=7, ai=2, att=1, out=[[]],
          opts=[{"id": {"e": 20}}, {"id": {"e": 22}}])
    f.ret(35, "model", {"picks": [0]})
    f.dec(36, 0, PAY, "one", o=paying(v6(), 0), ph="MAIN2", step="source", host=11, ak=D2, act=7, ai=3, att=1,
          need=[{"sy": "U", "sp": "mana"}, {"num": 1}],
          opts=[{"id": {"e": 13, "ak": E2}}, {"id": {"e": 15, "ak": ISLAND}, "f": {"n": 2}}])
    f.ret(36, "model", {"picks": [0]})
    # The Tower's activation did not stand; the payment went on with an Island.
    f.records.append({"k": "mark", "m": "drop", "s": 36, "t": 1, "call": f.call, "from": 36, "p": 0,
                      "why": "activation_refused"})
    f.dec(37, 0, PAY, "one", call=f.call, ci=1, o=paying(v6(), 0), ph="MAIN2", step="source", host=11, ak=D2,
          act=7, ai=4, att=1, forced=True, need=[{"sy": "U", "sp": "mana"}, {"num": 1}],
          opts=[{"id": {"e": 15, "ak": ISLAND}, "f": {"n": 2}}])
    f.ret(37, "forced", {"picks": [0]})
    f.ev("SpellAbilityCast", {"sa": {"e": 11, "ak": D2}, "stackIndex": 0}, 37, ph="MAIN2", act=7)
    f.mark("commit", 37, act=7, att=1, p=0)
    # A priority ask after an option was closed whole for the window names it: the menu is not complete.
    f.dec(38, 0, PRIORITY, "one", o=v6(), ph="MAIN2", opts=[{"id": {"lit": "pass"}}], act=8, ai=0, att=0,
          skip="pass_only", trunc={"why": "closed_whole", "closed": [{"id": {"e": 9, "ak": FALLS},
                                                                       "f": {"kind": "spell"}}]})
    f.ret(38, "forced", {"picks": [0]})

    version_7(f)

    decs = [r for r in f.records if r["k"] == "dec"]
    f.records.append(dict(
        k="end", cause="win", marked=[0], winner=0, turns=1, grants=12, loop={"cb": None, "streak": 0}, ms=12,
        n={"asks": len(decs), "forced": sum(1 for d in decs if d.get("forced")),
           "skipped": sum(1 for d in decs if d.get("skip")), "events": f.events,
           # one call was refused whole, and one `redo` says so
           f"whole_refused:{ATTACK}": 1},
        faults=[{"cb": "confirmTrigger(WrappedAbility)", "why": "invalid_reply", "n": 1},
                {"cb": ATTACK, "why": "invalid_reply", "n": 1}]))
    return f.records


def board_7(stack: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The observation with every public field of interface version 7."""
    o = obs("MAIN2", stage=2)
    o["glob"].update(first=0, xt=1)
    o["players"][0].update(speed=2, ring=1, mana={"R": 2, "U": 1}, manar=[
        {"m": "R", "n": 1, "r": "Spend this mana only to cast a creature spell."}], landmax=2, xturns=1, cast=2, drawn=3)
    o["players"][1].update(landmax=-1, handmax=-1)
    o["ents"] += [
        {"e": 80, "n": "Curse of Opulence", "z": "battlefield", "c": 1, "attp": 0},
        {"e": 81, "n": "Isochron Scepter", "z": "battlefield", "c": 1, "link": [{"e": 82, "n": "Lightning Helix"}]},
        {"e": 82, "n": "Lightning Helix", "z": "exile", "c": 1},
        {"e": 83, "n": "Mosswort Bridge", "z": "battlefield", "c": 1, "link": [{"e": 84, "n": "Time Warp", "see": [1]}]},
        {"e": 84, "n": "Time Warp", "z": "exile", "c": 1, "fd": 1, "vis": [1], "st": ["door:Vault"]},
        {"e": 85, "n": "Undercity", "z": "command", "c": 0, "room": "Secret Entrance"},
        {"e": 87, "n": "Druid Class", "z": "battlefield", "c": 0, "lvl": 2},
        {"e": 88, "n": "Bottomless Pool", "z": "battlefield", "c": 0, "st": ["door:Bottomless Pool"]},
        {"e": 89, "n": "Spirit Token", "z": "battlefield", "c": 0, "tok": 1, "pt": [1, 1], "ty": ["Creature", "Spirit"],
         "col": ["W"], "kw": ["CARDNAME can't block.", "Flying"], "st": ["detained", "exerted", "suspected"], "goad": [1],
         "cp": 1, "shield": 2},
        {"e": 90, "n": "Invasion of Ikoria", "z": "battlefield", "c": 0, "prot": 1},
        {"e": 93, "n": "Artful Dodge's Effect", "z": "command", "c": 0, "tok": 1, "ty": [], "col": [], "kw": [],
         "link": [{"e": 89, "n": "Spirit Token"}, {"pi": 1}]},
        {"e": 94, "n": "Gatekeeper of Malakir", "z": "battlefield", "c": 0, "pt": [2, 2], "st": ["kicked"],
         "used": ["00000000000000aa"]},
        {"e": 91, "n": "Frostcliff Siege", "z": "battlefield", "c": 1, "cho": {"mode": ["Jeskai"]}},
        {"e": 92, "n": "Sanctum Prelate", "z": "battlefield", "c": 1, "cho": {"parity": "even"}},
        {"e": 86, "n": "Crackle with Power", "z": "stack" if stack else "hand", "c": 1}]
    o["stack"] = stack or []
    return o


def version_7(f: Frame) -> None:
    """The asks that interface version 7 adds a shape to."""
    crackle, sol = "00000000000000dd", "00000000000000ee"
    more: dict[str, Any] = {"ph": "MAIN2"}
    # The heuristic's cast, asked as the model's road asks it, and the mark that says both roads ended alike.
    f.dec(39, 1, PRIORITY, "one", o=board_7(), act=9, ai=0, att=0, **more,
          opts=[{"id": {"lit": "pass"}}, {"id": {"e": 86, "ak": crackle}, "f": {"kind": "spell"}}])
    f.ret(39, "stock", {"picks": [1]})
    f.dec(40, 1, "chooseTargetsFor(SpellAbility)", "set", o=board_7(), step="target", host=86, ak=crackle, act=9, ai=1,
          att=0, max=2, **more, opts=[{"id": {"pi": 0}}, {"id": {"e": 20}}, {"id": {"e": 89}}])
    f.ret(40, "stock", {"picks": [2, 0]})
    f.dec(41, 1, PAY, "one", step="source", host=86, ak=crackle, act=9, ai=2, att=0, forced=True, **more,
          need=[{"sy": "R", "sp": "mana"}], opts=[{"id": {"sy": "R", "sp": "mana"}}])
    f.ret(41, "forced", {"picks": [0]})
    cast: dict[str, Any] = {
        "nodes": [{"ak": crackle, "tgt": [{"e": 89, "n": "Spirit Token"}, {"pi": 0}], "div": [1, 4]}],
        "x": 1, "paid": {"R": 4, "C": 1}, "occ": {"opt": ["Kicker", "Kicker"]}}
    f.ev("SpellAbilityCast", {"sa": {"e": 86, "ak": crackle}, "stackIndex": 0, **cast}, 41, ph="MAIN2", act=9)
    f.mark("commit", 41, act=9, att=0, p=1)
    f.mark("replay", 41, **{"from": 39}, p=1)
    entry = {"e": 86, "c": 1, "ak": crackle, **cast}
    # A play the rules refuse on the model's road. The heuristic's own road played it.
    f.dec(42, 1, PRIORITY, "one", o=board_7([entry]), act=10, ai=0, att=0, **more,
          opts=[{"id": {"lit": "pass"}}, {"id": {"e": 81, "ak": sol}, "f": {"kind": "ability"}}])
    f.ret(42, "stock", {"picks": [1]})
    f.mark("commit", 42, act=10, att=0, p=1)
    f.mark("replay_failed", 42, **{"from": 42}, p=1, why="illegal")
    f.dec(43, 1, "chooseCardName(SpellAbility,Predicate,String,String)", "one", o=board_7(), host=81, **more,
          opts=[{"id": {"sy": "Counterspell", "sp": "card"}}, {"id": {"sy": "Sol Ring", "sp": "card"}}])
    f.ret(43, "stock", {"picks": [0]}, reads_hidden=True)
    f.dec(44, 0, "chooseModeForAbility(SpellAbility,List,int,int,boolean)", "set", o=board_7([entry]), host=11, ak=D2,
          min=0, max=5, rep=True, cond={"budget": {"total": 5, "w": [1, 2, 3]}}, **more,
          opts=[{"id": {"e": 11, "ak": A}}, {"id": {"e": 11, "ak": B}}, {"id": {"e": 11, "ak": C2}}])
    f.ret(44, "model", {"picks": [1, 0, 1]})
    f.dec(45, 0, "confirmReplacementEffect(ReplacementEffect,SpellAbility,GameEntity,String)", "yes_no", o=board_7(),
          host=13, ak=E2, about=[{"e": 20, "n": "Runeclaw Bear"}, {"sy": "graveyard", "sp": "zone"}], opts=YN, **more)
    f.ret(45, "model", {"picks": [1]})
    f.dec(46, 0, "chooseCardsToDiscardUnlessType(int,CardCollectionView,String[],SpellAbility)", "set", o=board_7(),
          host=81, min=1, max=2, cond={"whole": True}, opts=[{"id": {"e": 9}}, {"id": {"e": 11}}], **more)
    f.ret(46, "model", {"picks": [1, 0]})
    f.dec(47, 1, "vote(SpellAbility,String,List,ListMultimap,Player,boolean)", "one", o=board_7(), host=83, **more,
          opts=[{"id": {"e": 20}}, {"id": {"e": 81}}, {"id": {"lit": "none"}}])
    f.ret(47, "stock", {"picks": [0]})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="write nothing; fail when the file is another")
    args = ap.parse_args()
    records = build()
    for r in records:
        K.validate(r)
    wrong = K.check_frame(records)
    text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in records)
    print(f"{len(records)} records; the frame's check: {wrong or 'no problem'}")
    if args.check:
        same = OUT.read_text() == text
        print("the file on disk is this frame" if same else "the file on disk is another frame")
        return 0 if same and not wrong else 1
    OUT.write_text(text)
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
