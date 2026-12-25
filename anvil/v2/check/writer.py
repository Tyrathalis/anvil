"""The frame's writer, held to the frame's other sources."""

from __future__ import annotations

import collections
import copy
import re
from typing import Any, Callable

from anvil.v2.check.found import Counts, Found, Records
from anvil.v2.check.words import Faces

WRITER_LEAST = 5        # checks of a fact before its share of misses is read
# The share of a fact's checks that may miss, by how the fact's name ends. An effect that made a card's words be written
# may have taken a printed one; a target that left the stack is in its cast and not in the entry; and the engine takes
# damage off a permanent with no event. The others missed nowhere in 64 games (12-23).
WRITER_MISSES = {"while it asks to be paid": 0.0, "by the script": 0.4, "by its cast": 0.01, "damage, by the events": 0.01, "": 0.001}
COLOUR = {"WHITE": "W", "BLUE": "U", "BLACK": "B", "RED": "R", "GREEN": "G", "COLORLESS": "C"}
LINKING = re.compile(r"ExiledWith|UntilHostLeavesPlay|UntilLoseControlOfHost")
ENTRY = ("nodes", "x", "paid", "occ")


def same_thing(ref: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in ref.items() if k in ("e", "pi", "ns", "at")}


def writer_facts(records: Records, faces: "Faces | None") -> tuple[list[tuple[str, str]], Counts]:
    """What the observation, the stack and a cast's event say, each held to another source of the same frame: the
    answers the seat gave, the engine's own events, and the card's script. A fact is checked only where the other
    source speaks of it, and `n` counts those checks. A miss is a fact and where."""
    bad: list[tuple[str, str]] = []
    n: Counts = collections.Counter()

    def hold(fact: str, ok: bool, where: str) -> None:
        n[fact] += 1
        if not ok:
            bad.append((fact, where))

    decs = {r["s"]: r for r in records if r["k"] == "dec"}
    answers: list[tuple[dict[str, Any], dict[str, Any]]] = []       # the open answers a cast may show, by ask
    spent: dict[Any, Counts] = collections.defaultdict(collections.Counter)
    payers: dict[Any, set[Any]] = collections.defaultdict(set)      # an action: whose payments it held
    casts: list[tuple[Any, dict[str, Any]]] = []                    # the casts on the stack: whose, and the event
    finality: set[Any] = set()          # the cards with that counter, which an effect gives as the card enters
    here: dict[str, dict[Any, Any]] = {"tap": {}, "dmg": {}, "cnt": {}, "att": {}, "link": {}}
    at_open: dict[Any, dict[str, Any]] = {}
    exiled: list[tuple[int, Any]] = []      # cards exiled since the last resolution, cast or priority, each with its action
    worded: set[Any] = set()
    tapped_at: dict[Any, int] = {}          # the ask a card's last tap or untap stands after

    for r in records[1:]:
        k, act = r["k"], r.get("act")
        if k in ("dec", "ev") and act is not None and act not in at_open:
            at_open[act] = copy.deepcopy(here)
        if k == "mark" and r["m"] in ("undo", "rollback"):
            here = at_open.pop(r["act"], here)
            answers = [x for x in answers if x[0].get("act") != r["act"]]
            spent.pop(r["act"], None)
            payers.pop(r["act"], None)
            exiled = []
        elif k == "mark" and r["m"] == "redo":
            answers = [x for x in answers if x[0].get("call") != r["call"]]
        elif k == "mark" and r["m"] == "drop":
            for e in [e for e, s in tapped_at.items() if r["from"] <= s <= r["s"]]:
                here["tap"].pop(e, None)        # a source was taken back with no event of its own
        elif k == "ret" and "ans" in r and r["s"] in decs:
            answers.append((decs[r["s"]], r["ans"]))
        elif k == "ev":
            f, kind = r["f"], r["kind"]
            e = (f.get("card") or {}).get("e") if isinstance(f.get("card"), dict) else None
            if kind in ("CardTapped", "TappedDirect"):
                here["tap"][e] = bool(f["tapped"])
                tapped_at[e] = r["s"]
            elif kind == "CardChangeZone":
                final = (f.get("from") or {}).get("z") == "battlefield" and e in finality
                if (f.get("to") or {}).get("z") != "battlefield":
                    finality.discard(e)
                for d in here.values():
                    d.pop(e, None)
                for linked in here["link"].values():
                    linked.discard(e)
                # a card that goes from exile to exile was on its way elsewhere, and what replaced that move exiled it;
                # so was a permanent that dies with a finality counter, whatever ability had it die
                if not final and (f.get("to") or {}).get("z") == "exile" and (f.get("from") or {}).get("z") != "exile" and e is not None:
                    exiled.append((e, act))
            elif kind == "CardDamaged" and f.get("type") == "Normal":
                here["dmg"][e] = here["dmg"].get(e, 0) + f["amount"]
            elif kind == "CardRegenerated":
                for c in f["cards"]:
                    here["dmg"].pop(c.get("e"), None)       # regeneration removes the damage
            elif kind in ("CardCounters", "CountersDirect"):
                now = here["cnt"].setdefault(e, {})[f["type"]] = f["newValue"] if "newValue" in f else f["new"]
                if f["type"] == "FINALITY":
                    (finality.add if now else finality.discard)(e)
            elif kind == "CardAttachment":
                here["att"][f["equipment"]["e"]] = same_thing(f.get("newTarget") or {})
            elif kind == "TurnEnded" or kind == "TurnPhase" and f.get("phase") == "CLEANUP":
                here["dmg"] = {}
            elif kind == "ManaPool" and f["mode"] == "Removed" and act is not None:
                spent[act].update(COLOUR.get(c, c) for c in f["colors"])
            elif kind in ("SpellResolved", "SpellAbilityCast"):
                ref = f["spell"] if kind == "SpellResolved" else f["sa"]
                # a cast exiled what its own action did, as a cost: what an effect exiled just before is not its doing
                mine = {x for x, of in exiled if kind == "SpellResolved" or act is not None and of == act}
                if mine and faces is not None and LINKING.search(faces.script(ref.get("n", ""))):
                    here["link"].setdefault(ref.get("e"), set()).update(mine)
                exiled = []
                if kind == "SpellAbilityCast":
                    _cast(r, answers, spent, payers, casts, hold)
                    answers = [x for x in answers if x[0].get("host") != ref.get("e")]
                    spent.pop(act, None)
                    casts.append(((ref.get("e"), ref.get("ak")), f))
            elif kind == "SpellRemovedFromStack":
                # an entry still being cast has no event of its own yet, and is not held to an earlier cast's
                left = [i for i, (of, _) in enumerate(casts) if of[0] == (f.get("sa") or {}).get("e")]
                if left:
                    del casts[left[-1]]
        elif k == "dec":
            if r["cb"].startswith("payManaCost"):
                payers[act].add(r.get("host"))
            if r["cb"].startswith("chooseSpellAbilityToPlay"):
                exiled = []         # a seat has priority: nothing resolves, and what was exiled has its cause behind it
            if r.get("obs"):
                _board(r, here, casts, hold)
                if faces is not None:
                    _words(r, faces, worded, hold)
    return bad, n


def _cast(r: dict[str, Any], answers: list[Any], spent: dict[Any, Counts], payers: dict[Any, set[Any]],
          casts: list[tuple[Any, dict[str, Any]]], hold: Callable[[str, bool, str], None]) -> None:
    """A cast's event against the seat's answers for it, the mana that left the pool and the engine's own line."""
    f, act = r["f"], r.get("act")
    host, nodes = f["sa"].get("e"), f.get("nodes", [])
    where = f"event {r['c']}, {f['sa'].get('n')!r}"
    mine = [(d, a) for d, a in answers if d.get("host") == host and d.get("act") == act]
    xs = [a["num"] for d, a in mine if d["cb"].startswith("announceRequirements") and "num" in a]
    if xs:
        hold("x, by the seat's answer", f.get("x") == xs[-1], f"{where}: {xs[-1]} was announced, and it says {f.get('x')}")
    chosen: dict[Any, list[Any]] = {}
    for d, a in mine:
        if d["cb"].startswith("chooseTargetsFor(") and d.get("step") == "target" and "picks" in a:
            chosen.setdefault(d.get("ak"), []).extend(same_thing(d["opts"][i]["id"]) for i in a["picks"])
    for ak, picks in chosen.items():
        given = [[same_thing(x) for x in node.get("tgt", [])] for node in nodes if node["ak"] == ak]
        hold("a node's targets in order, by the seat's answers", picks in given or not picks and not any(given),
             f"{where}: node {ak} was given {picks}, and it says {given}")
    line = f.get("targetDescription", "")
    if re.fullmatch(r"\[([^\[\]]+ \(\d+\)(, )?)+\]", line):
        have = {x["e"] for node in nodes for x in node.get("tgt", []) if "e" in x}
        ids = {_named_in_line(text, int(e), have, casts) for text, e in re.findall(r"([^\[\]]+?) \((\d+)\)(?:, |\])", line)}
        hold("the targets, by the engine's line", ids == have, f"{where}: the line names {sorted(ids)}, the nodes {sorted(have)}")
    if act is not None and payers.get(act) == {host}:
        paid = dict(spent.get(act, {}))
        hold("paid, by the mana that left the pool", f.get("paid", {}) == paid,
             f"{where}: {paid} left the pool, and it says {f.get('paid')}")


def _named_in_line(text: str, e: int, have: set[Any], casts: list[tuple[Any, dict[str, Any]]]) -> int:
    """The card one entry of the engine's line of targets names. A spell cast by leave of another card's effect is
    written "Repurposing Bay by Emry, Lurker of the Loch (201)", with that other card's id, so such an entry names
    the target on the stack whose name it begins with."""
    if e in have or " by " not in text:
        return e
    return next((of[0] for of, f in casts if of[0] in have and f["sa"].get("n") and text.startswith(f["sa"]["n"] + " by ")), e)


def _board(r: dict[str, Any], here: dict[str, dict[Any, Any]], casts: list[tuple[Any, dict[str, Any]]],
           hold: Callable[[str, bool, str], None]) -> None:
    """An observation against the events so far."""
    for i, s in enumerate(r["obs"].get("stack", [])):
        own = [c for of, c in casts if of == (s.get("e"), s.get("ak"))]
        if own:
            for k in ENTRY:
                if k in s or any(k in c for c in own):
                    # a resolving ability that asks to be paid keeps its own: few asks, so they are a fact of their own
                    paying = r["cb"].startswith("payManaCost") and r.get("host") == s.get("e")
                    hold(f"a stack entry's {k}, " + ("while it asks to be paid" if paying else "by its cast"), any(c.get(k) == s.get(k) for c in own),
                         f"ask {r['s']}: entry {i} says {str(s.get(k))[:120]}, its cast {str(own[-1].get(k))[:120]}")
    zone = {c["e"]: c["z"] for c in r["obs"]["ents"]}
    for c in r["obs"]["ents"]:
        if c["z"] != "battlefield":
            continue
        e, where = c["e"], f"ask {r['s']}: {c.get('n')!r} ({c['e']})"
        if e in here["tap"]:
            hold("tap, by the events", bool(c.get("tap")) == here["tap"][e], f"{where} tap {c.get('tap')}")
        if e in here["dmg"]:
            hold("damage, by the events", c.get("dmg", 0) == here["dmg"][e],
                 f"{where} has {c.get('dmg', 0)}, the events {here['dmg'][e]}")
        for what, v in here["cnt"].get(e, {}).items():
            hold("counters, by the events", c.get("cnt", {}).get(what, 0) == v,
                 f"{where} has {c.get('cnt')}, the events {what} {v}")
        if e in here["att"]:
            has = {"e": c["att"]} if "att" in c else {"pi": c["attp"]} if "attp" in c else {}
            hold("what it is attached to, by the events", has == here["att"][e], f"{where} {has}, the events {here['att'][e]}")
        for x in here["link"].get(e, ()):
            if zone.get(x) == "exile":
                hold("links, by what its ability exiled", any(y.get("e") == x for y in c.get("link", [])),
                     f"{where} exiled {x}, and links {c.get('link')}")


def _words(r: dict[str, Any], faces: "Faces", seen: set[Any], hold: Callable[[str, bool, str], None]) -> None:
    """A card's written types, colours and keywords against its script, once for each way they are written. They are
    written where an effect changed them or the face is no front one, so a share of them differ."""
    for c in r["obs"]["ents"]:
        if "ty" not in c or c.get("fd") or c["z"] == "command":
            continue
        name = c.get("n", "")
        way = (name, *(tuple(c.get(k, ())) for k in ("ty", "col", "kw")))
        if way in seen:
            continue
        seen.add(way)
        where = f"ask {r['s']}: {name!r} ({c['e']})"
        hold("a card has a type", bool(faces.CARD_TYPES & set(c["ty"])), f"{where} has types {c['ty']}")
        for k, what in (("ty", "types"), ("col", "colours"), ("kw", "keywords")):
            printed = faces.printed(name, bool(c.get("tok"))).get(k)
            if printed:
                hold(f"{what}, by the script", any(p <= {x.split(":")[0] if k == "kw" else x for x in c.get(k, [])}
                                                   for p in printed),
                     f"{where} has {c.get(k)}, the script {[sorted(p) for p in printed][:2]}")


def writer_misses(f: "Found") -> list[str]:
    """The facts whose checks miss more often than an engine's silent road explains."""
    out = []
    for fact, n in sorted(f.table.items()):
        miss = f.bad[fact]
        if n >= WRITER_LEAST and miss / n > next(v for k, v in WRITER_MISSES.items() if fact.endswith(k)):
            out.append(f"{fact}: {miss} of {n} checks miss   first: {f.where[fact]}")
    return out
