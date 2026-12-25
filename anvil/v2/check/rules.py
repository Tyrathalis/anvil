"""The rules a real frame can break that the contract's `check_frame` does not hold."""

from __future__ import annotations

import collections
import copy
import json
import re
from typing import Any, Iterator

from anvil.v2 import contract as C
from anvil.v2.check.swap import SEES


def disclosure(records: list[dict[str, Any]], seat: int) -> list[str]:
    """The cards a seat is given by name in another seat's hand or library that nothing in its input showed it
    before: no event of its history and no earlier observation. The tracker is held to this rule on the frame
    (`knowledge`); this holds the reader to it on what the seat is given. A reader that drops what a rolled-back
    action showed fails it, and the swap cannot tell such a reader: it gives the seat less, and nothing hidden."""
    view = C.SeatView(records[0], seat)
    met: set[int] = set()
    read = 0
    bad = []

    def aliases(v: Any) -> Iterator[int]:
        if isinstance(v, list):
            for x in v:
                yield from aliases(x)
        elif isinstance(v, dict):
            if isinstance(v.get("e"), int):
                yield v["e"]
            for x in v.values():
                yield from aliases(x)

    for r in records[1:]:
        if r["k"] == "dec":
            before = view.history()
            a = view.ask(r)
            if a is None or "obs" not in a:
                continue
            # the history only grows but for an undone action's events, which showed the seat nothing it keeps
            for e in before[min(read, len(before)):]:
                met.update(aliases(e.get("f")))
            read = len(before)
            for c in a["obs"]["ents"]:
                if "e" not in c:
                    continue
                if c["z"] in C.HIDDEN_ZONES and c["c"] != seat and c["e"] not in met:
                    bad.append(f"ask {r['s']}: seat {seat} is given a card of seat {c['c']}'s {c['z']} "
                               "that nothing in its input showed it")
                met.add(c["e"])
            met.update(aliases([a.get("subj"), a.get("opts")]))
        elif r["k"] != "ret":
            view.feed(r)
    return bad


def places(records: list[dict[str, Any]]) -> list[str]:
    """Each place in a library a seat is given (`top`) held to the library moves the frame proves (interface
    version 6, point 12). Between two observations of a seat, a card's place moves only by a move the events
    prove: the turn's draw, the first card the active player takes from its library to its hand in its draw
    step before any ask of the step, which takes the top card and moves every other up by one. Any other move
    into or out of a library, a shuffle, a reordering, a scry or a surveil, and an undo or a rollback leave the
    places unproved until the seat's next observation; a `Shown` and a `ZoneReordered` carry no position, so
    what they place is held by the fork's scenarios and not here. Within one observation the places are
    distinct and inside the library."""
    bad: list[str] = []
    known: dict[tuple[int, int], dict[int, int] | None] = {}    # (seat, owner) -> card -> its place, proved
    ap: int | None = None
    drawn: set[Any] = set()                                     # turns whose draw is read
    asked: set[tuple[Any, Any]] = set()                         # (turn, step) with an ask

    def lose(owner: int | None = None) -> None:
        for key in known:
            if owner is None or key[1] == owner:
                known[key] = None

    for r in records:
        k = r["k"]
        if k == "dec":
            asked.add((r.get("t"), r.get("ph")))
            obs = r.get("obs")
            if not obs:
                continue
            seat = r["p"]
            libs = [p.get("lib", 0) for p in obs["players"]]
            given: dict[int, dict[int, int]] = {o: {} for o in range(len(libs))}
            for ent in obs["ents"]:
                if ent["z"] != "library" or "top" not in ent or seat not in ent.get("ordv", ent.get("vis", [])):
                    continue
                o, e, t = ent["c"], ent["e"], ent["top"]
                if not 0 <= t < libs[o]:
                    bad.append(f"ask {r['s']}: seat {seat} is given place {t} in a library of {libs[o]} cards")
                if t in given[o].values():
                    bad.append(f"ask {r['s']}: seat {seat} is given two cards at place {t} of seat {o}'s library")
                was = (known.get((seat, o)) or {}).get(e)
                if was is not None and was != t:
                    bad.append(f"ask {r['s']}: seat {seat} is given place {t} for a card of seat {o}'s library "
                               f"that the moves since its last observation put at {was}")
                given[o][e] = t
            for o, m in given.items():
                known[(seat, o)] = m
        elif k == "mark" and r["m"] in ("undo", "rollback"):
            lose()
        elif k == "ev":
            f = r.get("f") or {}
            kind = r["kind"]
            if kind == "TurnBegan":
                ap = ((f.get("turnOwner") or {}).get("pi"))
            elif kind == "CardChangeZone":
                fr, to = f.get("from") or {}, f.get("to") or {}
                if to.get("z") == "library":
                    lose(to.get("pi"))
                if fr.get("z") != "library":
                    continue
                o = fr.get("pi")
                t = r.get("t")
                draw = (to.get("z") == "hand" and to.get("pi") == o == ap and r.get("ph") == "DRAW"
                        and t not in drawn and (t, "DRAW") not in asked)
                if not draw:
                    lose(o)
                    continue
                drawn.add(t)
                e = (f.get("card") or {}).get("e")
                for (seat, owner), m in known.items():
                    if owner != o or m is None:
                        continue
                    if e in m and m[e] != 0:
                        bad.append(f"turn {t}: seat {seat} knew the card seat {o} drew at place {m[e]}")
                    elif e not in m and 0 in m.values():
                        bad.append(f"turn {t}: seat {seat} knew another card on top of the library seat {o} drew from")
                    known[(seat, owner)] = {x: p - 1 for x, p in m.items() if x != e}
            elif kind in ("Shuffle", "Scry", "Surveil"):
                lose((f.get("player") or {}).get("pi"))
            elif kind == "ZoneReordered" or (kind == "Zone" and f.get("zoneType") == "Library"
                                               and f.get("mode") not in ("Removed", "Added")):
                lose((f.get("player") or {}).get("pi"))
    return bad


def mirrored(records: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """The frame with every library place a seat is given mirrored, bottom for top (the review of version 5,
    finding 3): a writer the place rule must refuse. None where no place is given."""
    out, any_ = [], False
    for r in records:
        if r["k"] == "dec" and r.get("obs"):
            r = copy.deepcopy(r)
            libs = [p.get("lib", 0) for p in r["obs"]["players"]]
            for ent in r["obs"]["ents"]:
                if ent["z"] == "library" and "top" in ent and libs[ent["c"]] > 1:
                    new = libs[ent["c"]] - 1 - ent["top"]
                    any_ = any_ or new != ent["top"]
                    ent["top"] = new
        out.append(r)
    return out if any_ else None


def public_changes(records: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]], dict[str, list[dict[str, Any]]]] | None:
    """Positive controls (interface version 6, point 12): a public change to a card a seat does not know must
    change the seat's input. The base turns one creature of the other seat face down at one observation of a
    seat, since a smoke's decks seldom play one; the controls change that card's power and toughness and give
    it ward. A face-down card's power and toughness, types and keywords are public (rule 708.2). None where no
    observation has a creature of the other seat with a power and toughness; else the observing seat, the
    base and the controls."""
    for i, r in enumerate(records):
        if r["k"] != "dec" or not r.get("obs"):
            continue
        for j, ent in enumerate(r["obs"]["ents"]):
            if ent["z"] != "battlefield" or ent["c"] == r["p"] or "pt" not in ent:
                continue
            base = copy.deepcopy(records)
            card = base[i]["obs"]["ents"][j]
            card["fd"] = 1
            card.pop("vis", None)
            out: dict[str, list[dict[str, Any]]] = {}
            for what in ("power and toughness", "ward"):
                moved = copy.deepcopy(base)
                c = moved[i]["obs"]["ents"][j]
                if what == "ward":
                    c["kw"] = sorted(c.get("kw", []) + ["Ward:3"])
                else:
                    c["pt"] = [x + 1 for x in c["pt"]]
                out[what] = moved
            return r["p"], base, out
    return None


def knowledge(records: list[dict[str, Any]]) -> list[str]:
    """What a frame shows of the hidden-card tracker from outside. A card's
    place is always the engine's, so the tracker can only be wrong about who
    knows a card; these are the rules a reader can hold it to."""
    n = len(records[0]["players"])
    bad: list[str] = []
    told: list[set[int]] = [set() for _ in range(n)]            # cards ever disclosed to the seat
    before: dict[tuple[int, str, int], set[int]] = {}           # (seat, zone, owner) -> cards known at the last obs
    shuffled: set[int] = set()                                  # libraries shuffled since the last obs
    unseen_out: set[tuple[int, int]] = set()                    # (seat, hand owner): a departure the seat could not name
    reshown: set[tuple[int, int]] = set()                       # (seat, card) disclosed again since the last obs
    last_sg: dict[tuple[int, int], int] = {}                    # (seat, card) -> its `sg` when the seat last saw it
    gap: set[tuple[int, int]] = set()                           # (seat, card) seen once and not seen at a later obs
    phased: set[int] = set()                                    # permanents that are phased out
    at_open: dict[Any, Any] = {}                                # action -> what was known as it opened
    for r in records[1:]:
        if r["k"] == "mark" and r.get("m") in C.CLOSES:
            # an undone action is as if it had not been played: the fork puts the tracker back to the action's
            # mark, so what an ask inside it showed is not known afterwards. A rolled-back action happened, and
            # what it showed stays shown: the knowledge stands as it is.
            was = at_open.pop(r.get("act"), None)
            if was is not None and r["m"] == "undo":
                told, before, shuffled, unseen_out, reshown, last_sg, gap, phased = was
            continue
        if r["k"] == "ev":
            f = r["f"]
            if r["kind"] == "Shuffle":
                shuffled.add(f["player"]["pi"])
            elif r["kind"] == "CardPhased" and isinstance((f.get("card") or {}).get("e"), int):
                # an observation that leaves a phased-out permanent out does not hide it: the seat was told
                # it phased out and has not lost it, so its return is no second sight of it
                (phased.add if f.get("phaseState") else phased.discard)(f["card"]["e"])
            elif r["kind"] in ("Shown", "MayLook"):
                for s in r.get("see", range(n)):
                    for c in f["cards"] if r["kind"] == "Shown" else [f["card"]]:
                        told[s].add(c["e"])
                        reshown.add((s, c["e"]))
            elif r["kind"] == "CardChangeZone":
                card, frm, to = f["card"], f.get("from") or {}, f.get("to") or {}
                for s in range(n):
                    named = "n" in card and ("see" not in card or s in card["see"])
                    if named:
                        told[s].add(card["e"])
                        if to.get("z") in C.HIDDEN_ZONES:
                            reshown.add((s, card["e"]))
                    elif frm.get("z") == "hand" and frm.get("pi") != s:
                        unseen_out.add((s, frm["pi"]))
        elif r["k"] == "dec" and r.get("obs"):
            now: dict[tuple[int, str, int], set[int]] = {}
            for ent in r["obs"]["ents"]:
                for s in range(n):
                    if not C.sees(ent, s):
                        continue
                    if ent["z"] not in C.HIDDEN_ZONES or (ent["z"] == "hand" and ent["c"] == s):
                        told[s].add(ent["e"])
                        continue
                    now.setdefault((s, ent["z"], ent["c"]), set()).add(ent["e"])
                    if ent["e"] not in told[s]:
                        bad.append(f"ask {r['s']}: seat {s} knows card {ent['e']} in seat {ent['c']}'s {ent['z']} "
                                   "and was never shown it")
                        told[s].add(ent["e"])       # once
            for (s, z, o), cards in now.items():
                kept = {e for e in cards & before.get((s, z, o), set()) if (s, e) not in reshown}
                if z == "library" and o in shuffled and kept:
                    bad.append(f"ask {r['s']}: seat {s} keeps cards {sorted(kept)} of seat {o}'s library across its shuffle")
                if z == "hand" and (s, o) in unseen_out and kept:
                    bad.append(f"ask {r['s']}: seat {s} keeps cards {sorted(kept)} of seat {o}'s hand "
                               "across a departure it could not see")
            before = now
            shuffled, unseen_out, reshown = set(), set(), set()
            # a card the seat saw, then did not, then sees again is a new card to it: `sg` rose
            here = {ent["e"]: ent for ent in r["obs"]["ents"]}
            for s in range(n):
                for e, ent in here.items():
                    if not SEES(ent, s):
                        continue
                    v = (ent.get("sg") or [0] * n)[s]
                    if (s, e) in gap and v <= last_sg[(s, e)]:
                        bad.append(f"ask {r['s']}: seat {s} lost sight of card {e} and sees it again as the same card")
                    gap.discard((s, e))
                    last_sg[(s, e)] = v
            for s, e in last_sg:
                if (e not in here and e not in phased) or (e in here and not SEES(here[e], s)):
                    gap.add((s, e))
        if r["k"] == "dec" and r.get("ai") == 0 and "act" in r and r["act"] not in at_open:
            at_open[r["act"]] = copy.deepcopy((told, before, shuffled, unseen_out, reshown, last_sg, gap, phased))
    return bad


def named_moves(records: list[dict[str, Any]]) -> list[str]:
    """Each card named to a seat as it moves from a hidden zone to a hidden zone, held to what the seat could
    know: the hand's owner sees its own hand, and another seat knows the card only where it stood in the open or
    was shown to that seat, and its library has not been shuffled since. Who put a card back into its library is
    not in the event, so there a `see` is taken at its word. A writer that leaves `see` off the reference names
    every such move to every seat."""
    n = len(records[0]["players"])
    knows: list[set[int]] = [set() for _ in range(n)]
    library: dict[int, int] = {}                                # a card moved into a library -> the owner
    bad: list[str] = []

    def told(ref: dict[str, Any], see: Any) -> None:
        if isinstance(ref.get("e"), int):
            for s in range(n):
                if s in see and s in ref.get("see", range(n)):
                    knows[s].add(ref["e"])

    for r in records[1:]:
        if r["k"] == "dec":
            for ent in (r.get("obs") or {}).get("ents", ()):
                for s in range(n):
                    if SEES(ent, s):
                        knows[s].add(ent["e"])
                if ent["z"] == "library":
                    library[ent["e"]] = ent["c"]
        if r["k"] != "ev":
            continue
        f, see = r["f"], r.get("see", range(n))
        if r["kind"] == "Shuffle":
            gone = {e for e, o in library.items() if o == f["player"]["pi"]}
            for known in knows:
                known -= gone
        elif r["kind"] in ("Shown", "MayLook"):
            for c in f["cards"] if r["kind"] == "Shown" else [f["card"]]:
                told(c, see)
        elif r["kind"] == "CardChangeZone" and isinstance(f["card"].get("e"), int):
            c, ends = f["card"], (f.get("from") or {}, f.get("to") or {})
            if all(z.get("z") in C.HIDDEN_ZONES for z in ends):
                for s in range(n):
                    if "n" in c and s in see and s in c.get("see", range(n)) and c["e"] not in knows[s] and not any(
                            z["z"] == "hand" and z.get("pi") == s for z in ends) and not (
                            "see" in c and ends[0]["z"] == ends[1]["z"] == "library"):
                        bad.append(f"event {r['c']}: seat {s} is told that card {c['e']} moved from a {ends[0]['z']} "
                                   f"to a {ends[1]['z']}, and it was never shown the card")
            told(c, see)
            library.pop(c["e"], None)
            if ends[1].get("z") == "library":
                library[c["e"]] = ends[1].get("pi", -1)
    return bad


def consistency(records: list[dict[str, Any]]) -> list[str]:
    """Whether a frame agrees with itself where `check_frame` does not look:
    the end record's counts, the place of an event among the asks, the steps
    of an action, and what an observation says of its cards and seats
    (docs/ops/opus-v2-interface-review-2026-12-16.md). Who won is not read here: a game's end is
    `anvil.outcome`'s to score (ADR-0141)."""
    n = len(records[0]["players"])
    seats = set(range(n))
    bad: list[str] = []
    end = records[-1]
    decs = [r for r in records if r["k"] == "dec"]
    if end.get("k") == "end":
        want = {"asks": len(decs), "forced": sum(1 for r in decs if r.get("forced")),
                "skipped": sum(1 for r in decs if r.get("skip")),
                "events": sum(1 for r in records if r["k"] == "ev")}
        for k, v in want.items():
            if end["n"].get(k) != v:
                bad.append(f"end: counts {k} {end['n'].get(k)} and the frame holds {v}")
    last_s = -1
    opened: set[int] = set()            # the actions an ask opened
    step: dict[int, int] = {}           # action -> its last ask's index in the action
    for r in records[1:-1]:
        k = r["k"]
        if k == "ev":
            if r["s"] != last_s:
                bad.append(f"event {r['c']}: stands after ask {last_s} and says ask {r['s']}")
            if "act" in r and r["act"] not in opened:
                bad.append(f"event {r['c']}: belongs to action {r['act']}, which no ask opened")
            if not set(r.get("see", ())) <= seats:
                bad.append(f"event {r['c']}: `see` names a seat that is not in the game")
        elif k == "mark" and r["m"] == "undo" and not r.get("why"):
            bad.append(f"mark undo at ask {r['s']}: no reason")
        elif k == "dec":
            last_s = r["s"]
            if "act" in r:
                a = r["act"]
                if r["ai"] == 0:
                    opened.add(a)
                elif r["ai"] != step.get(a, -9) + 1:
                    bad.append(f"ask {r['s']}: step {r['ai']} of action {a} follows step {step.get(a)}")
                step[a] = r["ai"]
            obs = r.get("obs")
            if not obs:
                continue
            if obs["glob"].get("ap", 0) not in seats:
                bad.append(f"ask {r['s']}: the active player is not a seat")
            ids: set[int] = set()
            tops: set[tuple[int, int]] = set()
            hand = [0] * n
            lib_known = [[0] * n for _ in range(n)]         # [seat][owner]
            hidden_else = [[0] * n for _ in range(n)]
            for ent in obs["ents"]:
                if ent["e"] in ids:
                    bad.append(f"ask {r['s']}: two cards with one id")
                ids.add(ent["e"])
                if not set(ent.get("vis", ())) <= seats:
                    bad.append(f"ask {r['s']}: `vis` names a seat that is not in the game")
                if "top" in ent:
                    if ent["z"] != "library":
                        bad.append(f"ask {r['s']}: a place from the top on a card outside a library")
                    if (ent["c"], ent["top"]) in tops:
                        bad.append(f"ask {r['s']}: two cards at one place of one library")
                    tops.add((ent["c"], ent["top"]))
                if ent["z"] == "hand":
                    hand[ent["c"]] += 1
                owner = ent.get("o", ent["c"])
                for seat in seats:
                    if ent["z"] == "library" and SEES(ent, seat):
                        lib_known[seat][owner] += 1
                    elif ent["z"] != "library" and not SEES(ent, seat) and not ent.get("tok"):
                        hidden_else[seat][owner] += 1
            for i, pl in enumerate(obs["players"]):
                if pl.get("hand", 0) != hand[i]:
                    bad.append(f"ask {r['s']}: seat {i} holds {pl.get('hand', 0)} cards and the frame lists {hand[i]}")
            for x in obs.get("rest", ()):
                if x["s"] not in seats or x["o"] not in seats:
                    bad.append(f"ask {r['s']}: a list of unplaced cards for a seat that is not in the game")
                    continue
                unplaced = obs["players"][x["o"]].get("lib", 0) - lib_known[x["s"]][x["o"]] + hidden_else[x["s"]][x["o"]]
                if x.get("whole") and len(x["n"]) != unplaced:
                    bad.append(f"ask {r['s']}: a whole list of unplaced cards holds a different number from the cards unplaced")
                if len(x["n"]) > unplaced:
                    bad.append(f"ask {r['s']}: more unplaced names than cards unplaced")
            seen = {ent["e"] for ent in obs["ents"] if SEES(ent, r["p"]) or ent["z"] not in C.HIDDEN_ZONES}
            # A token that was its own ability's cost has left the game, and its ability is still on the stack.
            on_stack = {st.get("e") for st in obs.get("stack", ())}
            if isinstance(r.get("host"), int) and r["host"] not in ids | on_stack:
                bad.append(f"ask {r['s']}: its host is not among the cards")
            # -1 is the engine's stand-in for an attacked planeswalker or battle that has left the combat (rule 506.4c)
            left = r["cb"].startswith("assignCombatDamage(") and r.get("subj") == {"e": -1}
            if isinstance(r.get("subj"), dict) and "e" in r["subj"] and r["subj"]["e"] not in seen and not left:
                bad.append(f"ask {r['s']}: its subject is a card the asked seat is not shown")
    return bad


ENGINE_ID = re.compile(r"\(\d+\)")


def need_size(need: list[dict[str, Any]]) -> int:
    """The units a payment's `need` holds: one for each symbol and the generic amount."""
    return sum(x.get("num", 1) for x in need)


def call_rules(records: list[dict[str, Any]]) -> list[str]:
    """Rules of version 5's calls that the contract's check only parses (an independent review, 12-19). The
    call an ask was made inside (`par`) is a call of the same seat, and when a call opens it is the call of
    the seat's last ask or a call that one was made inside: the frame holds no end of a call, so this is what
    of "the nearest call it was put inside" a frame can decide, and a `par` left off a call is not seen. And
    what is left to pay (`need`) never grows between the steps of one payment."""
    bad: list[str] = []
    calls: dict[int, tuple[int, Any]] = {}
    last: dict[int, int] = {}
    owed: dict[int, int] = {}
    for r in records:
        if r["k"] != "dec" or "call" not in r:
            continue
        call, par, p = r["call"], r.get("par"), r["p"]
        if call not in calls:
            calls[call] = (p, par)
            if par is not None and par in calls:
                if calls[par][0] != p:
                    bad.append(f"s={r['s']}: call {call} of seat {p} made inside call {par} of seat {calls[par][0]}")
                chain: list[int] = []
                x = last.get(p)
                while x is not None and x not in chain:
                    chain.append(x)
                    x = calls[x][1] if x in calls else None
                if par not in chain:
                    bad.append(f"s={r['s']}: call {call} made inside call {par}, which the seat's last ask "
                               "was not in")
        last[p] = call
        if isinstance(r.get("need"), list):
            n = need_size(r["need"])
            if call in owed and n > owed[call]:
                bad.append(f"s={r['s']}: a payment's need grew from {owed[call]} to {n} within call {call}")
            owed[call] = n
    return bad


LAST_REFUSAL = ("fault:reask_exhausted", "fault:exhausted")     # how a targeting node marks the refusal that ends it


def writer_rules(records: list[dict[str, Any]]) -> list[str]:
    """Rules for the fork's writer that the review of interface version 3
    found broken: a name holds no engine id, and a `Zone` event names no card
    to a seat that the move's own `CardChangeZone` hides from it. And one of
    version 5: every call the engine refused whole is closed by a `redo` mark,
    so the marks with the reason `refused` are, callback by callback, as many
    as the end record counts (`whole_refused:<callback>`). A targeting node's
    last refusal is marked as the fault it ends in (v2-interface.md, version 5,
    point 18), so for it those marks count too. A refused call
    that left no mark would leave its answers in the seat's later asks."""
    bad: list[str] = []
    seats = range(len(records[0]["players"]))
    end = records[-1] if records[-1].get("k") == "end" else {}
    counted = {k[len("whole_refused:"):]: v for k, v in (end.get("n") or {}).items()
               if k.startswith("whole_refused:")}
    of_call = {r["call"]: r["cb"] for r in records if r["k"] == "dec" and "call" in r}
    marked = collections.Counter(of_call.get(r.get("call"), "?") for r in records
                                 if r["k"] == "mark" and r["m"] == "redo" and (
                                     r.get("why") == "refused" or r.get("why") in LAST_REFUSAL
                                     and of_call.get(r.get("call"), "").startswith("chooseTargetsFor(")))
    for cb in sorted(set(counted) | set(marked)):
        if counted.get(cb, 0) != marked[cb]:
            bad.append(f"the end record: {counted.get(cb, 0)} calls refused whole and {marked[cb]} redo marks "
                       f"that say refused, of {cb}")
    bad.extend(call_rules(records))

    def names(v: Any) -> Iterator[str]:
        if isinstance(v, list):
            for x in v:
                yield from names(x)
        elif isinstance(v, dict):
            for k, x in v.items():
                if k == "n" and isinstance(x, str):
                    yield x
                elif k == "n" and isinstance(x, list):
                    yield from (y for y in x if isinstance(y, str))
                else:
                    yield from names(x)

    block: list[dict[str, Any]] = []

    def flush() -> None:
        # the engine posts a zone's own events before the move's: each is held to the next move of its card
        for i, z in enumerate(block):
            zc = z["f"].get("card") if z["kind"] == "Zone" else None
            if not (isinstance(zc, dict) and "n" in zc):
                continue
            r = next((x for x in block[i + 1:] if x["kind"] == "CardChangeZone"
                      and isinstance(x["f"].get("card"), dict) and x["f"]["card"].get("e") == zc.get("e")), None)
            if r is None:
                continue
            card = r["f"]["card"]
            for s in seats:
                if ("see" in r and s not in r["see"]) or "see" not in card or s in card["see"]:
                    continue
                shown = any(x["kind"] == "Shown" and s in x.get("see", [s])
                            and any(c.get("e") == card["e"] and s in c.get("see", [s]) for c in x["f"]["cards"])
                            for x in block)
                if not shown and s in zc.get("see", [s]) and s in z.get("see", [s]):
                    bad.append(f"event {z['c']}: a Zone event names to seat {s} a card whose move "
                               f"({r['f']['from'].get('z')} to {r['f']['to'].get('z')}) is hidden from it")
        block.clear()

    for r in records[1:]:
        if r["k"] in ("dec", "ev"):
            where = f"ask {r['s']}" if r["k"] == "dec" else f"event {r['c']}"
            ided = [n for n in names(r.get("obs", {}) if r["k"] == "dec" else r["f"]) if ENGINE_ID.search(n)]
            if ided:
                bad.append(f"{where}: a name holds an engine id ({ided[0]!r})")
        if r["k"] == "ev":
            block.append(r)
        elif r["k"] == "dec":
            flush()
    flush()
    return bad


def input_scan(records: list[dict[str, Any]], seat: int, made: dict[str, Any]) -> list[str]:
    """Strings a seat's input must not hold: an engine id in brackets, and a
    lobby name or a deck name of the game record."""
    flat = json.dumps(made, ensure_ascii=False)
    bad = []
    if ENGINE_ID.search(flat):
        bad.append(f"seat {seat}: its input holds an engine id in brackets ({ENGINE_ID.search(flat).group(0)})")
    for pl in records[0]["players"]:
        for k in ("name", "deck"):
            if pl.get(k) and str(pl[k]) in flat:
                bad.append(f"seat {seat}: its input holds a player's {k}")
    return bad
