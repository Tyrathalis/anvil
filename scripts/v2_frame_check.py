"""Check real version-4 frames against the v2 interface freeze (ADR-0144, point 1).

The fork's frame writer (`-v2frame`, docs/design/v2-interface.md) writes one
zstd frame a game. This reads a run's frames one game at a time and runs the
contract's own reference functions on each: the schema on every record,
`check_frame` on the whole frame, `SeatView` for every seat, and the swap
test, which remakes the frame with everything a seat may not know changed,
and nothing hidden left equal to anything else hidden, and holds that seat's
input equal. It also holds the hidden-card tracker to four rules a frame can
show from outside (`knowledge`): a seat knows a hidden card only after it
was disclosed to that seat, keeps no card of a library across its shuffle,
keeps no card of another seat's hand across a departure it could not see,
and meets a card it lost sight of as a new card. `consistency` holds a frame
to the agreements the freeze's second review found `check_frame` does not
look at. `writer_rules` and `input_scan` hold what the review of interface
version 3 found: no engine id in a name or in a seat's input, no lobby or
deck name in a seat's input, and no `Zone` event that names a card its move
hides (docs/ops/opus-v2-interface-v3-review-2026-12-16.md).

`--self-test` weakens the reader thirteen ways over the first six games and
reports whether the swap catches each; a swap that passes a weakened reader
proves nothing.

    uv run python scripts/v2_frame_check.py data/runs/<run> [--games N] [--no-schema]

It prints counts by problem and the first examples, and exits 1 when a frame
fails. It holds one game in memory at a time.
"""

from __future__ import annotations

import argparse
import collections
import copy
import io
import itertools
import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Iterator

import jsonschema
import jsonschema.exceptions
import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import contract as C  # noqa: E402

SEES = C.sees       # the remake's own reading of who sees a card, held apart from the reader under test


def frames(run: Path) -> Iterator[tuple[str, int, list[dict[str, Any]]]]:
    """Every game of a run: the worker, the game index and its records."""
    for idx_path in sorted(run.glob("workers/inv-*/v2.idx.jsonl")):
        store = idx_path.with_name("v2.zst")
        with open(store, "rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                records = [json.loads(ln) for ln in io.BytesIO(raw)]
                yield idx_path.parent.name, row["g"], records


def seat_input(records: list[dict[str, Any]], seat: int) -> dict[str, Any]:
    """Everything `SeatView` gives one seat of a frame: each of its asks with
    the history before it, each of its answers, and the history at the end."""
    view = C.SeatView(records[0], seat)
    asks, answers, open_asks, shown, twins = [], [], {}, {}, []
    for r in records[1:]:
        if r["k"] == "dec":
            a = view.ask(r)
            open_asks[r["s"]] = r
            if a is not None:
                a.pop("s", None)
                asks.append({"ask": a, "history": len(view.history())})
                shown[r["s"]] = a.get("opts")
        elif r["k"] == "ret":
            a = view.answer(open_asks.pop(r["s"]), r)
            if a is not None:
                answers.append(a)
                twins.append(first_twin(shown.get(r["s"])))
            shown.pop(r["s"], None)
        else:
            view.feed(r)
    return {"header": view.header, "asks": asks, "answers": answers, "history": view.history(), "twins": twins}


def first_twin(opts: list[Any] | None) -> list[int] | None:
    """For each option the seat is shown, the index of the first option that is the same to it; None when no
    two are the same. Two triggers of one ability whose causes the seat cannot see are such a pair."""
    if not opts:
        return None
    first: dict[str, int] = {}
    out = [first.setdefault(json.dumps(o, sort_keys=True), i) for i, o in enumerate(opts)]
    return out if any(j != i for i, j in enumerate(out)) else None


def twins_folded(made: dict[str, Any]) -> dict[str, Any]:
    """A seat's input with each pick of an option moved to the first option that is the same to the seat. Which
    of two such options an answer names is not something the seat's input holds, and turning the options round
    moves it, so the swap test compares the inputs folded."""
    answers = []
    for a, t in zip(made["answers"], made["twins"], strict=True):
        picks = (a.get("ans") or {}).get("picks")
        if t is not None and isinstance(picks, list) and all(isinstance(x, int) and 0 <= x < len(t) for x in picks):
            a = {**a, "ans": {**a["ans"], "picks": [t[x] for x in picks]}}
        answers.append(a)
    return {**{k: v for k, v in made.items() if k != "twins"}, "answers": answers}


def unseen_commanders(ask: dict[str, Any]) -> int:
    """How many entries of commander damage in a seat's ask name a commander the ask does not show the seat. The
    frame at interface version 4 names the commander by its card, with no room for `see`, so when the commander
    is in a hand or a library the seat has lost sight of, the reader gives the seat a number for a card it is
    not shown (registry O-163). That number is taken from the count of cards the seat has met, and it stays
    the card's when the card is shown again, so every later number can move with what the seat may not see. The
    swap test is not run on a seat of a game that holds such an ask, and the seats left out are counted."""
    obs = ask.get("obs")
    if not obs:
        return 0
    shown = {c.get("e") for c in obs["ents"]}
    return sum(c["e"] not in shown for p in obs["players"] for c in p.get("cdmg", ()))


# --- the swap --------------------------------------------------------------


def remake(records: list[dict[str, Any]], seat: int) -> list[dict[str, Any]]:
    """The same game with everything `seat` may not see changed: every engine
    id moved (and so the order the ids give), every ask's options turned
    round with the answer's picks moved to match, every label, printed text,
    engine object id and stack-entry id changed, and the name of every card
    renamed wherever the seat is not shown it. If the seat's input depends on
    any of these, the two frames give it different inputs.

    A second pass breaks equality (the review of interface version 3): every
    occurrence of a thing the seat may not know takes a fresh id, name and
    ability key of its own, a hidden library card a random place and a random
    list of the other seats who know it, and the other seats' unplaced lists
    fresh names, so that a reader cannot pass by reading which hidden things
    are the same thing. An event's lists of cards are turned round, an event
    of a kind that is not a move loses the cards the seat may not see, and the
    lobby names and deck names of the game record are changed."""

    def move(e: int) -> int:
        return 1_000_000 - e

    def name(s: str) -> str:
        return "~" + s[::-1]

    def walk(v: Any, hidden: bool, card: bool = False) -> Any:
        if isinstance(v, list):
            return [walk(x, hidden) for x in v]
        if not isinstance(v, dict):
            return v
        here = hidden or ("see" in v and seat not in v["see"])
        out = {}
        for k, x in v.items():
            if k in ("e", "host") and isinstance(x, int):
                out[k] = move(x)
            elif k == "att" and card and isinstance(x, int):    # a card's attachment; an ask's `att` is a count
                out[k] = move(x)
            elif k == "blk" and isinstance(x, list):
                out[k] = [move(i) for i in x]
            elif k in ("eng", "si") and isinstance(x, int):
                out[k] = x + 77
            elif k == "lbl":
                out[k] = "label " + str(len(str(x)))
            elif k == "n" and isinstance(x, str) and here:
                out[k] = name(x)
            else:
                out[k] = walk(x, here)
        return out

    kinds = {k: v for part in ("bus", "added") for k, v in C.events()[part].items()}
    text = {k: set(v.get("text", ())) for k, v in kinds.items()}
    rnd = random.Random(7)
    fresh_id = itertools.count(5_000_000)
    seats = len(records[0]["players"])
    others = [x for x in range(seats) if x != seat]

    def unseen(v: Any) -> bool:
        return isinstance(v, dict) and "see" in v and seat not in v["see"]

    def fresh(v: Any) -> Any:
        """Every reference the seat may not see, as a thing of its own."""
        if isinstance(v, list):
            return [fresh(x) for x in v]
        if not isinstance(v, dict):
            return v
        if unseen(v):
            out_v = dict(v)
            if isinstance(out_v.get("e"), int):
                out_v["e"] = next(fresh_id)
            if "n" in out_v:
                out_v["n"] = f"#hidden-{next(fresh_id)}"
            if "ak" in out_v:
                out_v["ak"] = f"{rnd.getrandbits(64):016x}"
            if "sg" in out_v:
                out_v["sg"] = [x if i == seat else rnd.randrange(5) for i, x in enumerate(out_v["sg"])]
            return out_v
        return {k: fresh(x) for k, x in v.items()}

    def turn_lists(v: Any) -> Any:
        """An event's lists of cards put in another order: their order is the
        engine's. Cards that look alike keep their order among themselves. The
        reader tells those apart by a draw that goes with the place in the list,
        which says nothing of the order to a seat that does not know the draw,
        but is not the same input when two alike cards change places."""
        if isinstance(v, dict):
            return {k: turn_lists(x) for k, x in v.items()}
        if isinstance(v, list):
            v = [turn_lists(x) for x in v]
            if v and all(isinstance(x, dict) and isinstance(x.get("e"), int) for x in v):
                v.sort(key=lambda x: json.dumps({k: y for k, y in x.items() if k not in ("e", "see", "sg", "eng", "si")
                                                 and not isinstance(y, (dict, list))}, sort_keys=True), reverse=True)
        return v

    def shown_only(f: dict[str, Any]) -> dict[str, Any] | None:
        """An event of a kind that is not a move, without the cards the seat
        may not see; None when it has nothing left to tell the seat. Written
        apart from the reader's own rule, which it tests."""
        state = {"dropped": 0, "lone": False, "cards": 0}

        def strip(v: Any) -> Any:
            if isinstance(v, list):
                state["dropped"] += sum(unseen(x) for x in v)
                return [strip(x) for x in v if not unseen(x)]
            if isinstance(v, dict):
                state["lone"] = state["lone"] or any(unseen(x) for x in v.values())
                state["cards"] += isinstance(v.get("e"), int)
                return {k: strip(x) for k, x in v.items()}
            return v

        out_f = strip(f)
        return None if state["lone"] or (state["dropped"] and not state["cards"]) else out_f

    turned: dict[int, int] = {}
    out = []
    for r in records:
        r = copy.deepcopy(r)
        if r["k"] == "game":
            r["players"] = [{**pl, **{k: f"{k}-{i}-changed" for k in ("name", "deck") if k in pl}}
                            for i, pl in enumerate(r["players"])]
            out.append(r)
            continue
        if r["k"] == "dec" and r.get("obs"):
            obs = r["obs"]
            ents = []
            for ent in obs["ents"]:
                e = walk(ent, False, card=True)
                if not SEES(ent, seat):
                    e["n"] = f"#hidden-{next(fresh_id)}"
                    if "cho" in ent:
                        e["cho"] = walk(ent["cho"], True)
                    if ent["z"] in C.HIDDEN_ZONES:
                        e["e"] = next(fresh_id)
                        if "top" in e and seat not in ent.get("ordv", ent.get("vis", [])):
                            e["top"] = rnd.randrange(200)
                        for k in ("vis", "ordv"):
                            if k in e:
                                e[k] = sorted(rnd.sample(others, rnd.randrange(len(others) + 1)))
                ents.append(e)
            # another order; cards of one name keep theirs among themselves (see turn_lists)
            order = sorted(range(len(ents)), reverse=True,
                           key=lambda i: obs["ents"][i]["n"] if SEES(obs["ents"][i], seat) else "")
            obs["ents"] = [ents[i] for i in order]
            obs["players"] = fresh(walk(obs["players"], False))
            obs["stack"] = fresh([walk(st, False) for st in obs.get("stack", [])])
            if "rest" in obs:
                obs["rest"] = [x if x["s"] == seat else
                               {**x, "n": sorted(f"#hidden-{next(fresh_id)}" for _ in x["n"])}
                               for x in obs["rest"]]
            rest = {k: v for k, v in r.items() if k != "obs"}
            r = {**fresh(walk(rest, r["p"] != seat)), "obs": obs}
            if "abil" in r:
                r["abil"] = [{**a, "host": "host", "txt": "text"} for a in r["abil"]]
        elif r["k"] == "dec":
            r = walk(r, r["p"] != seat)
        elif r["k"] == "ret" and "picks" in r["ans"] and r["s"] in turned:
            r["ans"] = {"picks": [turned[r["s"]] - 1 - p for p in r["ans"]["picks"]]}
        if r["k"] == "dec" and r["form"] not in ("number", "yes_no"):
            # the engine's order of the options is not the seat's to see
            turned[r["s"]] = len(r["opts"])
            r["opts"] = r["opts"][::-1]
            budget = (r.get("cond") or {}).get("budget")
            if budget:
                budget["w"] = budget["w"][::-1]
        if r["k"] == "ev":
            hidden = "see" in r and seat not in r["see"]
            f = walk(r["f"], hidden)
            for k in text.get(r["kind"], ()):       # printed text is for people: any change must go unseen
                if k in f:
                    f[k] = name(str(f[k]))
            if not hidden and not kinds.get(r["kind"], {}).get("hid"):
                f = shown_only(f)                   # which hidden cards an event names is not the seat's
                if f is None:
                    continue
            r = {**r, "f": turn_lists(fresh(f))}
        out.append(r)
    return out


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
        if r["k"] == "mark" and r.get("m") in ("commit", "undo"):
            # an undone action is as if it had not been played: the fork puts the tracker back to the action's
            # mark, so what an ask inside it showed is not known afterwards
            was = at_open.pop(r.get("act"), None)
            if was is not None and r["m"] == "undo":
                told, before, shuffled, unseen_out, reshown, last_sg, gap, phased = was
            continue
        if r["k"] == "ev":
            f = r["f"]
            if r["kind"] == "Shuffle":
                shuffled.add(f["player"]["pi"])
            elif r["kind"] == "CardPhased" and isinstance((f.get("card") or {}).get("e"), int):
                # the observation leaves a phased-out permanent out (the frame has no word for it, O-163); the
                # seat was told it phased out and has not lost it, so its return is no second sight of it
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


def consistency(records: list[dict[str, Any]]) -> list[str]:
    """Whether a frame agrees with itself where `check_frame` does not look.
    These are the mutations the freeze's second review found `check_frame`
    accepts (docs/ops/opus-v2-interface-review-2026-12-16.md), turned into
    checks: a real frame should have none of them, whether or not the
    contract comes to refuse them. Who won is not read here: a game's end is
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
    last_s, last_c = -1, -1
    opened: dict[int, int] = {}         # action -> its seat
    closed: set[int] = set()
    step: dict[int, int] = {}           # action -> its last ask's index in the action
    for r in records[1:-1]:
        k = r["k"]
        if k == "ev":
            if r["s"] != last_s:
                bad.append(f"event {r['c']}: stands after ask {last_s} and says ask {r['s']}")
            if r["c"] <= last_c:
                bad.append(f"event {r['c']}: counter does not rise")
            last_c = r["c"]
            if "act" in r and r["act"] not in opened:
                bad.append(f"event {r['c']}: belongs to action {r['act']}, which no ask opened")
            if not set(r.get("see", ())) <= seats:
                bad.append(f"event {r['c']}: `see` names a seat that is not in the game")
        elif k == "mark" and r["m"] in ("commit", "undo"):
            if opened.get(r["act"]) != r["p"]:
                bad.append(f"mark {r['m']} at ask {r['s']}: action {r['act']} is seat {opened.get(r['act'])}'s and the mark says {r['p']}")
            if r["m"] == "undo" and not r.get("why"):
                bad.append(f"mark undo at ask {r['s']}: no reason")
            closed.add(r["act"])
        elif k == "dec":
            last_s = r["s"]
            if "act" in r:
                a = r["act"]
                if a in closed:
                    bad.append(f"ask {r['s']}: belongs to action {a}, which is closed")
                if r["ai"] == 0:
                    opened.setdefault(a, r["p"])
                elif r["ai"] != step.get(a, -9) + 1:
                    bad.append(f"ask {r['s']}: step {r['ai']} of action {a} follows step {step.get(a)}")
                if opened.get(a) != r["p"]:
                    bad.append(f"ask {r['s']}: seat {r['p']} asked inside seat {opened.get(a)}'s action")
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
            for key in ("host",):
                if isinstance(r.get(key), int) and r[key] not in ids:
                    bad.append(f"ask {r['s']}: its {key} is not among the cards")
            if isinstance(r.get("subj"), dict) and "e" in r["subj"] and r["subj"]["e"] not in seen:
                bad.append(f"ask {r['s']}: its subject is a card the asked seat is not shown")
        elif k == "ret":
            dec = decs[r["s"]] if r["s"] < len(decs) and decs[r["s"]]["s"] == r["s"] else None
            if dec is not None and "picks" in r["ans"] and dec["form"] != "number":
                picks: list[int] = []
                for i in r["ans"]["picks"]:
                    still, _ = C.open_picks(dec, picks)
                    if i not in still:
                        bad.append(f"ask {r['s']}: the decoder would not offer a pick the answer holds")
                        break
                    picks.append(i)
                else:
                    if not C.open_picks(dec, picks)[1]:
                        bad.append(f"ask {r['s']}: the decoder may not stop where the answer stops")
    return bad


ENGINE_ID = re.compile(r"\(\d+\)")


def writer_rules(records: list[dict[str, Any]]) -> list[str]:
    """Rules for the fork's writer that the review of interface version 3
    found broken: a name holds no engine id, and a `Zone` event names no card
    to a seat that the move's own `CardChangeZone` hides from it."""
    bad: list[str] = []
    seats = range(len(records[0]["players"]))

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


SELF_TEST_GAMES = 6


def self_test(games: list[list[dict[str, Any]]]) -> list[str]:
    """Whether the swap catches a weakened reader, over the first games of
    the run (not every game holds what a weakening reads). Each line should
    say `caught`."""
    out = []

    def passes() -> bool:
        try:
            return all(twins_folded(seat_input(remake(records, s), s)) == twins_folded(seat_input(records, s))
                       for records in games for s in range(len(records[0]["players"])))
        except ValueError:      # a weakened reader that the reader's own guards stop is caught
            return False

    out.append(f"the reader as it is: {'passes' if passes() else 'FAILS'}")
    keep = C.sees
    C.sees = lambda ent, seat: True                                 # every card shown to every seat
    out.append(f"a reader that shows every card: {'NOT caught' if passes() else 'caught'}")
    C.sees = keep
    alias = C.SeatView._a
    C.SeatView._a = lambda self, e: e                               # the engine's ids in place of aliases
    out.append(f"a reader that gives engine ids: {'NOT caught' if passes() else 'caught'}")
    C.SeatView._a = alias
    ref = C.SeatView._ref

    def blind(self: Any, v: Any) -> Any:                            # `see` ignored
        if isinstance(v, list):
            return [blind(self, x) for x in v]
        if isinstance(v, dict):
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else blind(self, x))
                    for k, x in v.items() if k not in ("see", "sg", "eng", "si")}
        return v

    C.SeatView._ref = blind
    out.append(f"a reader that ignores `see`: {'NOT caught' if passes() else 'caught'}")
    C.SeatView._ref = ref
    event = C.SeatView.event

    def texty(self: Any, r: dict[str, Any]) -> Any:                 # printed text passed on
        keep_text, self._text = self._text, {k: set() for k in self._text}
        try:
            return event(self, r)
        finally:
            self._text = keep_text

    C.SeatView.event = texty
    out.append(f"a reader that passes printed text: {'NOT caught' if passes() else 'caught'}")
    C.SeatView.event = event
    order = C.SeatView.ask

    def engine_order(self: Any, dec: dict[str, Any]) -> Any:        # options in the engine's order
        out_ask = order(self, dec)
        if out_ask is not None and "opts" in out_ask and dec["form"] != "yes_no":
            back = sorted(range(len(self._order[dec["s"]])), key=lambda i: self._order[dec["s"]][i])
            out_ask["opts"] = [out_ask["opts"][i] for i in back]
        return out_ask

    C.SeatView.ask = engine_order
    out.append(f"a reader that keeps the engine's option order: {'NOT caught' if passes() else 'caught'}")
    C.SeatView.ask = order

    # The weakenings of the review of interface version 3, which read which hidden things are equal.
    obs = C.SeatView.obs

    def linked(self: Any, v: Any) -> Any:                           # hidden references linked by engine id
        if isinstance(v, list):
            return [linked(self, x) for x in v]
        if isinstance(v, dict):
            if "see" in v and self.seat not in v["see"]:
                tok = self.__dict__.setdefault("_tok", {})
                return {"hid": 1, "tok": tok.setdefault(v["e"], len(tok))} if isinstance(v.get("e"), int) else {"hid": 1}
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else linked(self, x))
                    for k, x in v.items() if k not in ("see", "sg", "eng", "si")}
        return v

    def keyed(self: Any, v: Any) -> Any:                            # the ability key kept in a hidden reference
        if isinstance(v, list):
            return [keyed(self, x) for x in v]
        if isinstance(v, dict):
            if "see" in v and self.seat not in v["see"]:
                return {"hid": 1, **({"ak": v["ak"]} if "ak" in v else {})}
            self._lost(v)
            return {k: (self._a(x) if k == "e" and isinstance(x, int) else keyed(self, x))
                    for k, x in v.items() if k not in ("see", "sg", "eng", "si")}
        return v

    def with_obs(extra: Any) -> Any:
        def weak(self: Any, o: dict[str, Any]) -> Any:
            made = obs(self, o)
            made["extra"] = extra(self, o)
            return made
        return weak

    def twins(self: Any, o: dict[str, Any]) -> Any:                 # which hidden hand cards share a name
        return sorted(collections.Counter(c["n"] for c in o["ents"]
                                          if not keep(c, self.seat) and c["z"] == "hand").values())

    def shape(self: Any, o: dict[str, Any]) -> Any:                 # the copies in other seats' unplaced lists
        return sorted((x["s"], x["o"], sorted(collections.Counter(x["n"]).values()))
                      for x in o.get("rest", []) if x["s"] != self.seat)

    def places(self: Any, o: dict[str, Any]) -> Any:                # a hidden library card's place and knowers
        return sorted((c["c"], c.get("top", -1), c.get("vis", [])) for c in o["ents"]
                      if c["z"] == "library" and not keep(c, self.seat))

    for label, attr, weak in (
            ("links hidden references by engine id", "_ref", linked),
            ("keeps the ability key of a hidden reference", "_ref", keyed),
            ("tells which hidden hand cards share a name", "obs", with_obs(twins)),
            ("gives the copies in other seats' unplaced lists", "obs", with_obs(shape)),
            ("keeps a hidden library card's place and who knows it", "obs", with_obs(places)),
            ("keeps a hidden card's marker in every kind of event", "_shown_only", lambda self, f: f),
            ("gives aliases in an event's list order", "_meet", lambda self, v: None)):
        kept = getattr(C.SeatView, attr)
        setattr(C.SeatView, attr, weak)
        out.append(f"a reader that {label}: {'NOT caught' if passes() else 'caught'}")
        setattr(C.SeatView, attr, kept)
    in_order = C._cards_in_order
    C._cards_in_order = lambda v: v
    out.append(f"a reader that keeps the engine's order of an event's lists: {'NOT caught' if passes() else 'caught'}")
    C._cards_in_order = in_order
    return out


# --- the run -----------------------------------------------------------------


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--games", type=int, default=0, help="stop after this many games")
    ap.add_argument("--no-schema", action="store_true", help="skip the schema on every record")
    ap.add_argument("--no-swap", action="store_true")
    ap.add_argument("--self-test", action="store_true", help="weaken the reader on the first game and see the swap fail")
    ap.add_argument("--show", type=int, default=3, help="examples printed for each problem")
    a = ap.parse_args()

    # one schema for each record kind, so an error names the field and not the whole record
    whole = C.store_schema()
    by_kind = {k: {"$schema": whole["$schema"], "$ref": f"#/$defs/{k}", "$defs": whole["$defs"]}
               for k in ("game", "dec", "ret", "ev", "mark", "end")}
    bad: collections.Counter[str] = collections.Counter()
    held: list[list[dict[str, Any]]] = []
    examples: dict[str, list[str]] = collections.defaultdict(list)
    totals: collections.Counter[str] = collections.Counter()
    by_cb: collections.Counter[tuple[str, str, str]] = collections.Counter()
    extras: collections.Counter[str] = collections.Counter()

    def note(key: str, where: str) -> None:
        bad[key] += 1
        if len(examples[key]) < a.show:
            examples[key].append(where)

    games = 0
    for worker, g, records in frames(a.run):
        if a.games and games >= a.games:
            break
        games += 1
        where = f"{worker} g{g}"
        totals["records"] += len(records)
        for r in records:
            totals[r["k"]] += 1
            if r["k"] == "dec":
                by_cb[(r["cb"], r.get("step", ""), "forced" if r.get("forced") else r.get("skip", "ask"))] += 1
            if not a.no_schema:
                err = jsonschema.exceptions.best_match(
                    jsonschema.Draft202012Validator(by_kind[r["k"]]).iter_errors(r)) if r.get("k") in by_kind else None
                if r.get("k") not in by_kind:
                    note(f"schema: unknown record kind {r.get('k')!r}", where)
                if err is not None:
                    path = "/".join(str(p) for p in err.absolute_path)
                    note(f"schema: {r['k']} {path}: {err.message[:90]}", f"{where} s={r.get('s')} c={r.get('c')}")
        for b in C.check_frame(records):
            key = b
            for tok in b.split():
                if tok.rstrip(":").isdigit() or tok.startswith("["):
                    key = key.replace(tok, "#")
            note("frame: " + key, f"{where}: {b[:160]}")
        if a.self_test and games <= SELF_TEST_GAMES:
            held.append(records)
            if games == SELF_TEST_GAMES:
                for line in self_test(held):
                    print("self-test:", line)
                held.clear()
        for b in knowledge(records):
            key = b.split(": ", 1)[1]
            for tok in key.split():
                if tok.isdigit() or tok.startswith("["):
                    key = key.replace(tok, "#")
            note("knowledge: " + key, f"{where}: {b[:170]}")
        for b in consistency(records):
            key = b.split(": ", 1)[1]
            for tok in key.split():
                if tok.rstrip(",").isdigit():
                    key = key.replace(tok, "#", 1)
            note("consistency: " + key, f"{where}: {b[:170]}")
        for b in writer_rules(records):
            key = re.sub(r"\d+|\(.*\)", "#", b.split(": ", 1)[1])
            note("writer: " + key, f"{where}: {b[:200]}")
        end = records[-1]
        if end.get("k") == "end":
            totals["cause:" + end["cause"]] += 1
            for k, v in end["n"].items():
                extras[k] += v
        try:
            mine = [seat_input(records, s) for s in range(len(records[0]["players"]))]
            totals["seat_asks"] += sum(len(m["asks"]) for m in mine)
            totals["seat_history"] += sum(len(m["history"]) for m in mine)
            for s, made in enumerate(mine):
                for b in input_scan(records, s, made):
                    note("input: " + b.split(": ", 1)[1][:60], f"{where}: {b}")
        except Exception as e:  # noqa: BLE001
            note(f"seatview: {type(e).__name__}: {str(e)[:120]}", where)
            continue
        if a.no_swap:
            continue
        for s in range(len(mine)):
            if any(unseen_commanders(x["ask"]) for x in mine[s]["asks"]):
                totals["swap_left_out_unseen_commander"] += 1
                continue
            try:
                remade = remake(records, s)
                theirs, folded = twins_folded(seat_input(remade, s)), twins_folded(mine[s])
                if theirs != folded:
                    what = "?"
                    for part in ("header", "answers", "history", "asks"):
                        if theirs[part] != folded[part]:
                            what = part
                            if isinstance(theirs[part], list):
                                i = next((i for i, (x, y) in enumerate(zip(theirs[part], folded[part])) if x != y),
                                         min(len(theirs[part]), len(folded[part])))
                                x = json.dumps(folded[part][i], sort_keys=True) if i < len(folded[part]) else ""
                                y = json.dumps(theirs[part][i], sort_keys=True) if i < len(theirs[part]) else ""
                                j = next((j for j, (p, q) in enumerate(zip(x, y)) if p != q), 0)
                                what = f"{part}[{i}] …{x[max(0, j - 150):j + 120]} ≠ …{y[max(0, j - 60):j + 120]}"
                            break
                    note("swap: the seat's input moved with what it may not see", f"{where} seat {s}: {what}")
                else:
                    totals["swap_ok"] += 1
                    totals["swap_twins_folded"] += sum(t is not None for t in mine[s]["twins"])
                    totals["swap_names_changed"] += json.dumps(remade).count('"~')
                    other = 1 - s if len(mine) == 2 else None
                    try:
                        same = other is not None and seat_input(remade, other) == mine[other]
                    except C.Refusal:       # what the other seat sees was changed past reading: it moved
                        same = False
                    if same:
                        note("swap: the other seat's input did not move (the swap changed nothing it sees)", where)
            except Exception as e:  # noqa: BLE001
                note(f"swap: {type(e).__name__}: {str(e)[:120]}", f"{where} seat {s}")

    print(f"games {games}")
    for k in sorted(totals):
        print(f"  {k:24} {totals[k]:>10}  ({totals[k] / max(games, 1):.1f} a game)")
    print("asks by callback, step and kind (a game):")
    for (cb, step, kind), n in sorted(by_cb.items(), key=lambda t: -t[1]):
        print(f"  {n / games:9.2f}  {kind:9} {cb.split('(')[0]}{':' + step if step else ''}")
    print("the end records' counters (a game):")
    for k, v in sorted(extras.items(), key=lambda t: -t[1]):
        print(f"  {v / games:9.2f}  {k}")
    if not bad:
        print("no problem found")
        return 0
    print(f"problems: {sum(bad.values())} of {len(bad)} kinds")
    for k, n in bad.most_common():
        print(f"  {n:7}  {k}")
        for ex in examples[k]:
            print(f"           {ex}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
