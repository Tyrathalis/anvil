"""The bar's self-test: weakened writers and readers that a line must catch."""

from __future__ import annotations

import copy
import re
from typing import Any, Callable, Iterator

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check.answers import names_the_pick, screen
from anvil.v2.check.facts import public_facts
from anvil.v2.check.found import Found, Records
from anvil.v2.check.words import Faces
from anvil.v2.check.writer import ENTRY, writer_facts, writer_misses


def _picked(records: Records) -> Iterator[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """Each ask but a priority one, with the identities its answer picked."""
    ans = {r["s"]: r.get("ans") or {} for r in records if r["k"] == "ret"}
    for r in records:
        if r["k"] == "dec" and C.task_of(r) != store.PRIORITY_TASK:
            yield r, [r["opts"][i]["id"] for i in ans.get(r["s"], {}).get("picks") or [] if i < len(r.get("opts", []))]


def _boards(records: Records) -> Iterator[dict[str, Any]]:
    return (r["obs"] for r in records if r["k"] == "dec" and r.get("obs"))


def _on_picked(change: Callable[[dict[str, Any]], None]) -> Callable[[Records], None]:
    def weaken(records: Records) -> None:
        for r, ids in _picked(records):
            for c in (r.get("obs") or {}).get("ents", ()):
                if any(c["e"] == i.get("e") for i in ids):
                    change(c)
    return weaken


def _about_the_pick(records: Records) -> None:
    for r, ids in _picked(records):
        cards = [i for i in ids if "e" in i and "ns" not in i]
        if cards:
            r["about"] = [{k: v for k, v in cards[0].items() if k in ("e", "n", "see", "sg")}]


def _about_the_yes(records: Records) -> None:
    ans = {r["s"]: r.get("ans") or {} for r in records if r["k"] == "ret"}
    for r, _ in _picked(records):
        if r["form"] == "yes_no" and ans.get(r["s"], {}).get("picks"):
            r["about"] = [{"pi": ans[r["s"]]["picks"][0]}]


def _no_words(records: Records) -> None:
    for obs in _boards(records):
        for c in obs["ents"]:
            c.update({k: [] for k in ("ty", "col", "kw") if k in c})


def _targets_on_the_root(records: Records) -> None:
    for obs in _boards(records):
        for s in obs.get("stack", []):
            nodes = s.get("nodes") or []
            targets = [x for node in nodes for x in node.pop("tgt", [])]
            if targets:
                nodes[0]["tgt"] = targets


def _without(place: str, *keys: str) -> Callable[[Records], None]:
    def weaken(records: Records) -> None:
        for obs in _boards(records):
            for row in obs.get(place, []):
                for k in keys:
                    row.pop(k, None)
    return weaken


def _cast_without(*keys: str) -> Callable[[Records], None]:
    """The stack's entries and the casts' events are one writer's: left out of both."""
    def weaken(records: Records) -> None:
        _without("stack", *keys)(records)
        for r in records:
            if r["k"] == "ev" and r["kind"] == "SpellAbilityCast":
                for k in keys:
                    r["f"].pop(k, None)
    return weaken


def _targets_turned(records: Records) -> None:
    rows = [s for obs in _boards(records) for s in obs.get("stack", [])]
    for f in rows + [r["f"] for r in records if r["k"] == "ev" and r["kind"] == "SpellAbilityCast"]:
        for node in f.get("nodes") or []:
            for k in ("tgt", "div"):
                if k in node:
                    node[k] = node[k][::-1]


WEAK_WRITERS: dict[str, tuple[str, Callable[[Records], None]]] = {
    "`about` names the card the seat picks": ("answers", _about_the_pick),
    "a yes or a no's `about` holds its answer": ("answers", _about_the_yes),
    "the card the seat picks shows one damage more": ("answers", _on_picked(lambda c: c.update(dmg=c.get("dmg", 0) + 1))),
    "the card the seat picks shows one power more": ("answers", _on_picked(
        lambda c: c.update(pt=[c["pt"][0] + 1, c["pt"][1]]) if "pt" in c else None)),
    "the card the seat picks is marked": ("answers", _on_picked(lambda c: c.update(st=sorted({*c.get("st", []), "monstrous"})))),
    "every card's types, colours and keywords are empty": ("writer", _no_words),
    "every target is the root node's": ("writer", _targets_on_the_root),
    "no entry says its X": ("writer", _without("stack", "x")),
    "no entry says what was paid": ("writer", _without("stack", "paid")),
    "neither an entry nor a cast says its X": ("writer", _cast_without("x")),
    "neither an entry nor a cast says what was paid": ("writer", _cast_without("paid")),
    "a node's targets are turned round": ("writer", _targets_turned),
    "no card is tapped": ("writer", _without("ents", "tap")),
    "no card has damage": ("writer", _without("ents", "dmg")),
    "no card has counters": ("writer", _without("ents", "cnt")),
    "no card has links": ("writer", _without("ents", "link")),
}


def _on_the_battlefield_alone(obs: dict[str, Any]) -> None:
    for c in obs["ents"]:
        if c["z"] != "battlefield":
            for k in ("st", "link", "cnt", "cho", "ty", "col", "kw", "room", "goad"):
                c.pop(k, None)


def _the_top_entry_alone(obs: dict[str, Any]) -> None:
    for s in obs.get("stack", [])[1:]:
        for k in ENTRY:
            s.pop(k, None)


def _the_root_node_alone(obs: dict[str, Any]) -> None:
    for s in obs.get("stack", []):
        for node in (s.get("nodes") or [])[1:]:
            node.pop("tgt", None)
            node.pop("div", None)


def _no_tap(obs: dict[str, Any]) -> None:
    for c in obs["ents"]:
        c.pop("tap", None)


WEAK_READERS: dict[str, Callable[[dict[str, Any]], None]] = {
    "marks, counters, links and words are read on the battlefield alone": _on_the_battlefield_alone,
    "the stack's top entry alone is read whole": _the_top_entry_alone,
    "the targets of an entry's root node alone are read": _the_root_node_alone,
    "a tapped card is read as any": _no_tap,
}


def weak_encoder(weaken: Callable[[dict[str, Any]], None]) -> type[encode.Encoder]:
    class Weak(encode.Encoder):
        def encode(self, pos: store.Position) -> encode.Encoded:
            pos = copy.copy(pos)
            pos.ask = copy.deepcopy(pos.ask)
            weaken(pos.ask["obs"])
            return super().encode(pos)
    return Weak


def self_test_game(records: Records, where: str, tables: encode.Tables, faces: "Faces") -> dict[str, Found]:
    """What its line finds in one game under each weakened writer and reader, and under none."""
    out: dict[str, Found] = {}

    def found(line: str, rs: Records) -> Found:
        f = Found()
        if line == "answers":
            for s in range(len(rs[0]["players"])):
                f.table.update(screen(store.read_seat(store.Frame("", "", 0, rs), s).positions))
        else:
            misses, n = writer_facts(rs, faces)
            f.table.update(n)
            for kind, b in misses:
                f.note(kind, f"{where}: {b}")
        return f

    for line in ("answers", "writer"):
        out[f"{SOUND}: {line}"] = found(line, records)
    for name, (line, weaken) in WEAK_WRITERS.items():
        weak = copy.deepcopy(records)
        weaken(weak)
        out[name] = found(line, weak)
    for name, blind in WEAK_READERS.items():
        out[name] = f = Found()
        bad, tried, _ = public_facts(records, tables, 10 ** 9, weak_encoder(blind))
        f.table.update(tried)
        for b in bad:
            f.note(re.sub(r"\d+", "#", b), f"{where}: {b}")
    return out


SOUND = "the frames as they are"


def self_test_lines(found: dict[str, Found]) -> list[tuple[str, bool]]:
    """Each weakness and whether its line catches it, and whether the line holds with none."""
    out = []
    for name, f in found.items():
        line = name.split(": ")[1] if name.startswith(SOUND) else WEAK_WRITERS[name][0] if name in WEAK_WRITERS else "facts"
        bad = names_the_pick(f.table)[0] if line == "answers" else writer_misses(f) if line == "writer" else list(f.bad)
        if name.startswith(SOUND):
            out.append((f"{name} " + (f"FAILS: {bad[0]}" if bad else "holds"), not bad))
        else:
            out.append((f"{'a reader where' if line == 'facts' else 'a writer where'} {name}: "
                        + (f"caught by {line}: {bad[0]}" if bad else f"NOT CAUGHT by {line}"), bool(bad)))
    return out
