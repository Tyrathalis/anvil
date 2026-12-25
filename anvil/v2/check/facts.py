"""Line 19 of the bar: every public fact reaches the input."""

from __future__ import annotations

import collections
import copy
import random
import re
from pathlib import Path
from typing import Any, Callable, Iterator

import yaml

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check.found import Counts, Records


def _flag(v: Any) -> Any:
    return None if v else 1


def _set(word: str) -> Callable[[Any], Any]:
    return lambda v: sorted(set(v or []) ^ {word})


def _choice(key: str, one: Any, two: Any) -> Callable[[Any], Any]:
    return lambda v: {**(v or {}), key: two if (v or {}).get(key) == one else one}


def card_changes(seats: int, other: int) -> dict[str, Callable[[Any], Any]]:
    """A change to each public field of a card; `None` takes the field away. `other` is another card's id."""
    def ref(v: Any) -> Any:
        return [x for x in v or [] if x.get("e") != other] + ([] if any(
            x.get("e") == other for x in v or []) else [{"e": other}])
    return {
        "card.n": lambda v: "Another Name", "card.z": lambda v: "graveyard" if v == "battlefield" else "battlefield",
        "card.c": lambda v: (v + 1) % seats, "card.o": lambda v: ((v or 0) + 1) % seats,
        "card.tap": _flag, "card.sick": _flag, "card.tok": _flag, "card.ph": _flag, "card.fd": _flag,
        "card.pt": lambda v: [(v or [0, 0])[0] + 1, (v or [0, 0])[1]],
        "card.pt (toughness)": lambda v: [(v or [0, 0])[0], (v or [0, 0])[1] + 1],
        "card.cnt": lambda v: {**(v or {}), "CHARGE": (v or {}).get("CHARGE", 0) + 1},
        "card.dmg": lambda v: (v or 0) + 1,
        "card.att": lambda v: other if v != other else None,
        "card.attp": lambda v: ((v or 0) + 1) % seats, "card.prot": lambda v: ((v or 0) + 1) % seats,
        "card.atk": lambda v: {"pi": 0} if v != {"pi": 0} else {"pi": 1},
        "card.blk": lambda v: sorted(set(v or []) ^ {other}) or None,
        "card.ty": _set("Golem"), "card.col": _set("U"), "card.kw": _set("Shroud"),
        "card.link": lambda v: ref(v) or None,
        "card.st": lambda v: _set("monstrous")(v) or None, "card.st (door)": lambda v: _set("door:Vault")(v) or None,
        "card.st (exerted)": lambda v: _set("exerted")(v) or None,
        "card.st (detained)": lambda v: _set("detained")(v) or None,
        "card.goad": lambda v: sorted(set(v or []) ^ {1}) or None,
        "card.cp": _flag, "card.shield": lambda v: (v or 0) + 1,
        "card.used": lambda v: sorted(set(v or []) ^ {"3" * 16}) or None,
        "card.link (a player)": lambda v: [x for x in v or [] if x != {"pi": 1}] + (
            [] if {"pi": 1} in (v or []) else [{"pi": 1}]) or None,
        "card.st (kicked)": lambda v: _set("kicked")(v) or None,
        "card.kw (hidden)": _set("CARDNAME can't block."),
        "card.room": lambda v: "Another Room", "card.lvl": lambda v: (v or 1) + 1,
        "card.cho.col": _choice("col", ["red"], ["blue"]), "card.cho.typ": _choice("typ", "Elf", "Golem"),
        "card.cho.typ2": _choice("typ2", "Elf", "Golem"), "card.cho.num": _choice("num", 3, 4),
        "card.cho.pl": _choice("pl", {"pi": 0}, {"pi": 1}), "card.cho.ent": _choice("ent", [{"e": other}], []),
        "card.cho.nam": _choice("nam", ["Counterspell"], ["Opt"]),
        "card.cho.mode": _choice("mode", ["Khans"], ["Dragons"]), "card.cho.parity": _choice("parity", "even", "odd"),
    }


def _count(key: str, first: str) -> Callable[[Any], Any]:
    return lambda v: {**(v or {}), first: (v or {}).get(first, 0) + 1}


PLAYER_CHANGES: dict[str, Callable[[Any], Any]] = {
    "player.life": lambda v: v - 1, "player.hand": lambda v: v + 1, "player.lib": lambda v: v + 1,
    "player.lands": lambda v: (v or 0) + 1, "player.lost": _flag,
    "player.cmdcast": lambda v: [(v or [0])[0] + 1, *(v or [0])[1:]],
    "player.cnt": _count("cnt", "POISON"), "player.mana": _count("mana", "R"),
    "player.cdmg": lambda v: [x for x in v or [] if (x["o"], x["k"]) != (0, 0)] + [
        {"o": 0, "k": 0, "n": 1 + next((x["n"] for x in v or [] if (x["o"], x["k"]) == (0, 0)), 0)}],
    "player.speed": lambda v: (v or 0) + 1, "player.ring": lambda v: (v or 0) + 1,
    "player.landmax": lambda v: 2 if v is None else None if v == 2 else v + 3,
    "player.landmax (no limit)": lambda v: None if v == -1 else -1,
    "player.handmax": lambda v: 5 if v is None else None if v == 5 else v + 9,
    "player.handmax (no limit)": lambda v: None if v == -1 else -1, "player.xturns": lambda v: (v or 0) + 1,
    "player.cast": lambda v: (v or 0) + 1, "player.drawn": lambda v: (v or 0) + 1,
    "player.manar": lambda v: (v or []) + [{"m": "G", "n": 1, "r": "Spell.Creature"}],
}
GLOB_CHANGES: dict[str, Callable[[Any], Any]] = {
    "glob.turn": lambda v: v + 1, "glob.ph": lambda v: "END_OF_TURN" if v != "END_OF_TURN" else "MAIN1",
    "glob.ap": lambda v: 1 - v if v in (0, 1) else 0, "glob.mono": lambda v: 1 if v == 0 else 0,
    "glob.init": lambda v: 1 if v == 0 else 0, "glob.first": lambda v: 1 if v == 0 else 0, "glob.xt": _flag,
    "glob.day": lambda v: "night" if v == "day" else "day",
}


def _node(change: Callable[[dict[str, Any]], Any], j: int = 0) -> Callable[[Any], Any]:
    def make(v: Any) -> Any:
        nodes = copy.deepcopy(v) or [{"ak": "0" * 16}]
        change(nodes[j])
        return nodes
    return make


def node_changes(j: int) -> dict[str, Callable[[Any], Any]]:
    """The changes to one node of an entry, by its place."""
    return {
        "stack.nodes (key)": _node(lambda n: n.update(ak="1" * 16), j),
        "stack.nodes (a target)": _node(lambda n: n.update(tgt=[*n.get("tgt", []), {"pi": 1}]), j),
        "stack.nodes (a share)": _node(lambda n: n.update(tgt=n.get("tgt") or [{"pi": 1}], div=[
            x + 1 for x in n.get("div") or [0] * len(n.get("tgt") or [1])]), j),
    }


STACK_CHANGES: dict[str, Callable[[Any], Any]] = {
    "stack.c": lambda v: 1 - v if v in (0, 1) else 0,
    "stack.ak": lambda v: "1" * 16, "stack.face": lambda v: "Another Face",
    "stack.x": lambda v: 0 if v is None else v + 1, "stack.paid": _count("paid", "R"),
    "stack.occ": lambda v: {**(v or {}), "opt": [*(v or {}).get("opt", []), "Multikicker"]},
    **node_changes(0),
    "stack.nodes (a mode)": lambda v: [*(v or []), {"ak": "2" * 16}],
}


def fact_fields() -> set[str]:
    """Every field `facts` changes, without the part in brackets."""
    every = [*card_changes(2, 0), *PLAYER_CHANGES, *GLOB_CHANGES, *STACK_CHANGES]
    return {".".join(k.split(" ")[0].split(".")[:2]) for k in every}


def _put(row: dict[str, Any], key: str, value: Any) -> None:
    if value is None:
        row.pop(key, None)
    else:
        row[key] = value


def fork(o: Any) -> Any:
    """A reader, or its view, that an ask may be fed to with the first left as it was: an ask changes what the
    reader's own containers hold and nothing inside a record, so those are copied and the records are shared."""
    new = copy.copy(o)
    for k, v in vars(o).items():
        if isinstance(v, (dict, list, set)):
            setattr(new, k, copy.copy(v))
        elif isinstance(v, random.Random):
            draw = random.Random()
            draw.setstate(v.getstate())
            setattr(new, k, draw)
        elif isinstance(v, C.SeatView):
            setattr(new, k, fork(v))
    return new


def places_of(dec: dict[str, Any], seat: int) -> dict[tuple[Any, ...], str]:
    """The places of an ask where a public fact stands: a card of each zone, the seat's own, another's and one the
    seat does not know, each stack entry and each of its nodes, the players and the turn. Each is a key and what it
    is called."""
    out: dict[tuple[Any, ...], str] = {("players",): "the players", ("turn",): "the turn"}
    for c in dec["obs"]["ents"]:
        seen = C.sees(c, seat)
        if not seen and c["z"] in C.HIDDEN_ZONES:
            continue
        out.setdefault(("card", c["z"], c["c"] == seat, seen),
                       f"a card of the {c['z']}" + ("" if seen else " the seat does not know"))
    for i, s in enumerate(dec["obs"].get("stack") or ()):
        out[("entry", i)] = "the stack's top" if i == 0 else "an entry below the stack's top"
        for j in range(1, len(s.get("nodes") or ())):
            out[("node", i, j)] = "a node past an entry's root"
    return out


def public_facts(records: Records, tables: encode.Tables, every: int = 40,
                 encoder: type[encode.Encoder] = encode.Encoder) -> tuple[list[str], Counts, Counts]:
    """Line 19 on one game: each fact changed alone, at the board, the players, the turn and the stack of every
    `every`-th ask of each seat, and at any other place, a zone, an entry or a node, where the seat first meets it
    and at the same asks after. Returned with the tries by fact and by the kind of place."""
    bad: list[str] = []
    tried: Counts = collections.Counter()
    where_tried: Counts = collections.Counter()
    seats = len(records[0]["players"])
    for seat in range(seats):
        reader = store.SeatReader(records[0], seat)
        enc = encoder(tables)
        n = 0
        met: set[Any] = set()
        for r in records[1:]:
            if r["k"] == "end":
                break
            if r["k"] == "dec" and r["p"] == seat and r.get("obs"):
                n += 1
                places = places_of(r, seat)
                usual = n % every == 1 or every == 1
                at = {k: v for k, v in places.items() if k not in met or usual and (
                    k[0] != "card" or k[1] == "battlefield" or every == 1)}
                met |= set(places)
                for fact, where, moved in _facts_at(r, seat, seats, at, reader, enc) if at else ():
                    tried[fact] += 1
                    where_tried[where] += 1
                    if not moved:
                        bad.append(f"ask {r['s']}: {fact} of {where} changed and seat {seat}'s input did not")
            reader.take(r)
    return bad, tried, where_tried


def _facts_at(dec: dict[str, Any], seat: int, seats: int, places: dict[tuple[Any, ...], str], reader: store.SeatReader,
              enc: encode.Encoder) -> Iterator[tuple[str, str, bool]]:
    def read(d: dict[str, Any]) -> Any:
        pos = fork(reader).take(d)
        assert pos is not None
        try:
            return encode.network_input(enc.encode(pos))
        except encode.OverLimit as e:
            return str(e)

    base = read(dec)
    ents = dec["obs"]["ents"]

    def changed(row: Callable[[dict[str, Any]], dict[str, Any]], key: str, make: Callable[[Any], Any]) -> bool:
        d = {**dec, "obs": copy.deepcopy(dec["obs"])}
        at = row(d["obs"])
        _put(at, key, make(at.get(key)))
        return read(d) != base

    for place, where in places.items():
        facts: dict[str, Callable[[Any], Any]]
        rows: list[Callable[[dict[str, Any]], dict[str, Any]]]
        seen, down = True, False
        if place[0] == "card":
            seen = place[3]
            i = next(i for i, c in enumerate(ents) if (c["z"], c["c"] == seat, C.sees(c, seat)) == place[1:])
            other = next((c["e"] for j, c in enumerate(ents) if j != i and C.sees(c, seat)), None)
            if other is None:
                continue
            down = bool(ents[i].get("fd"))
            facts, rows = card_changes(seats, other), [lambda obs, i=i: obs["ents"][i]]
        elif place[0] == "players":
            facts, rows = PLAYER_CHANGES, [lambda obs, p=p: obs["players"][p] for p in range(seats)]
        elif place[0] == "turn":
            facts, rows = GLOB_CHANGES, [lambda obs: obs["glob"]]
        else:
            facts = STACK_CHANGES if place[0] == "entry" else node_changes(place[2])
            rows = [lambda obs, i=place[1]: obs["stack"][i]]
        for fact, make in facts.items():
            key = fact.split(" ")[0].split(".")[1]
            if place[0] == "card":
                if not seen and (key in C.CARD_KNOWN or "door" in fact):
                    continue
                if key == "fd" and (not seen or place[1] != "battlefield" or down) or key == "z" and not seen:
                    continue        # turning a card face down changes who knows it: `swap` and `public_changes` read it
            for row in rows:
                yield fact, where, changed(row, key, make)


def facts_table() -> dict[str, dict[str, Any]]:
    d = yaml.safe_load((C.HERE / "public_facts.yaml").read_text())
    d.pop("version")
    return d


def fields_of(v: Any) -> list[str]:
    return [v] if isinstance(v, str) else v if isinstance(v, list) else []


VIEW_SECTIONS = {"//Card": "card", "//Card State": "state", "//Player": "player", "//SpellAbility": "ability",
                 "//StackItem": "stack", "//Combat": "combat", "//Game": "game"}


def engine_view_state(forge: Path) -> list[str]:
    """The engine's list of the state its view tracks, read from a checkout's source."""
    text = (forge / "forge-game/src/main/java/forge/trackable/TrackableProperty.java").read_text()
    out, part = [], None
    for ln in text[:text.index("public enum FreezeMode")].splitlines():
        ln = ln.strip()
        part = VIEW_SECTIONS.get(ln, part)
        m = re.match(r"([A-Z]\w*)\(TrackableTypes", ln)
        if m and part:
            out.append(f"{part}.{m[1]}")
    return out
