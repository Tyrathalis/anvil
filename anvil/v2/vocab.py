"""The names and ability keys a run's games hold, and the text of each that a table lacks (`O-142`).

The encoder reads a card name against the card table and an ability key against
the ability table, and gives one outside its table a hashed symbol with no
text (`encode.Encoder`). This module finds what is outside, so that both
tables can be extended before a fit (`scripts/extend_v2_tables.py`).

**`sweep`** reads frames as bytes and takes every name and every key at any
place the encoder reads one. It can hold a name no seat was given; it lacks
none that a seat was, which `tests/test_v2_vocab.py` holds against the encoder.

**`Texts`** gives a name its text from the engine's own files. A name is one of:

- a card or a card's face: the text the card table has for it;
- a token: what all token scripts of that name agree on. `Spirit Token` is 23
  scripts, so its size is left out; the observation gives a token's own size,
  types, colours and keywords beside its name;
- something the engine makes from a card and names after it (`Stomp's Effect`,
  `Airbend Tithe Taker`), by the card's name or by the other name it is printed
  under (`Arvinox, the Mind Flail`, which a card's script or an edition's file gives), or that a card's script gives a name of its
  own (`ApproachingSuns`, `Prisoner Zero`): its own name, and then that card's text;
- one of the engine's own objects (`The Monarch`): its name and the words of
  the abilities the frames say it hosts;
- empty: a token that copies a face-down creature has no name.

Any other name has no text, and the caller must stop: a new way the engine
makes names is a rule to add here and not a gap to pass over.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from anvil.encoder.cardtext import parse_faces, render
from anvil.v2 import contract as C
from anvil.v2 import store
from anvil.v2.encode import CHOSEN_NAMES, Tables

_STR = rb'"(?:[^"\\]|\\.)*"'
_NAMED = re.compile(rb'"(?:n|' + CHOSEN_NAMES.encode() + rb')": ?(' + _STR + rb'|\[ ?' + _STR + rb'(?:, ?' + _STR + rb')* ?\])')
_SYMBOL = re.compile(rb'\{[^{}]*"sy": ?' + _STR + rb'[^{}]*\}')
_KEY = re.compile(rb'"h": ?"[0-9a-f]{16}"|"([0-9a-f]{16})"')      # an `h` is a row of the texts' own list, and no mention

# What the engine names after a card, with the card's name in it (`createEffect` and its callers in forge-game).
MADE_FROM = (re.compile(r"^(?:Airbend|Warped|Emblem —) (?P<card>.+)$"),
             re.compile(r"^(?P<card>.*)'s (?:Effect|Heist Effect|Boon|Adventure|Prepared Spell|Regeneration)(?: — .+)?$"))
# The engine's own objects, which no script file names.
ENGINE = frozenset(("Commander Effect", "The Monarch", "The Initiative", "The Ring", "City's Blessing",
                    "Keyword Effects", "Static Effect", "Reconfigure Effect", "Start Your Engines!", "Max Speed!", "Amass Effect",
                    "Radiation", "Unearth Effect", "An Enduring Story", "Contraption Sprockets"))
NAMELESS = "Text: It has no name."
# A printing's line in an edition file, where it gives the card another name: `284 U Containment Construct @Artist
# ${"flavorName": "Awesome Android"}`.
_PRINTED = re.compile(r'^\S+ (?:[A-Z] )?(?P<card>[^@$|]+?)\s*(?:@[^$]*)?\$\{.*"flavorName": ?(?P<name>"(?:[^"\\]|\\.)*")')
_PLAYER = re.compile(r"Player\.PlayerUID_\d+(?::[^|,\n]*)?")
LAST_ASK = b'{"k":"dec"'
MADE_FROM_TITLE = "\nMade from this card:\n"
OTHER_HALF = "\n--- its other half ---\n"      # not the card table's own mark, which `encode.other_faces` reads


@dataclass
class Found:
    """The names and keys of some games, by how often each stands there, and the ability rows that give the keys'
    text: host, kind and text under each key."""

    names: Counter[str] = field(default_factory=Counter)
    keys: Counter[str] = field(default_factory=Counter)
    abilities: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    games: int = 0

    def add(self, other: "Found") -> None:
        self.names.update(other.names)
        self.keys.update(other.keys)
        for k, row in other.abilities.items():
            self.abilities.setdefault(k, row)
        self.games += other.games


def sweep(raw: bytes) -> Found:
    """Every name and key of one game's frame, up to its last ask: no seat is given what comes after it."""
    out = Found(games=1)
    raw = raw[: raw.find(b"\n", raw.rfind(LAST_ASK)) + 1]
    for text, n in Counter(m.group(1) for m in _NAMED.finditer(raw)).items():
        v = json.loads(text)
        for name in v if isinstance(v, list) else (v,):
            out.names[name] += n
    for text, n in Counter(m.group(0) for m in _SYMBOL.finditer(raw)).items():
        v = json.loads(text)
        if v.get("sp") in Tables.card_spaces:
            out.names[v["sy"]] += n
    out.keys.update(k.decode() for k in _KEY.findall(raw) if k)
    for line in raw.split(b"\n"):
        if b'"abil"' in line:
            for a in json.loads(line).get("abil") or ():
                out.abilities.setdefault(a["h"], (a["host"], a["kind"], a["txt"]))
    game = json.loads(raw.split(b"\n", 1)[0])
    for player in game["players"]:
        out.names.update(player.get("cmd", ()))
    return out


def sweep_row(row: store.Row) -> Found:
    return sweep(store.read_raw(row))


def ability_text(text: str) -> str:
    """An ability's text as the table reads it. The engine writes a chosen player into some (True-Name Nemesis's
    protection) by its number and its lobby name, which names a deck; each is a key of its own, and all are given
    one text (`O-226`)."""
    return _PLAYER.sub("the chosen player", text)


def outside(found: Found, tables: Tables) -> tuple[Counter[str], Counter[str]]:
    """The names and keys the encoder would have no row for."""
    names = Counter({n: c for n, c in found.names.items() if tables.name_row(n) is None})
    keys = Counter({k: c for k, c in found.keys.items() if k not in tables.abil_row and k != C.FACE_DOWN_KEY})
    return names, keys


def common(faces: list[dict]) -> dict:
    """What every script of one name says: the types they share, in the first one's order, and each other line
    where all agree."""
    first = faces[0]
    out = {k: v for k, v in first.items() if all(f.get(k) == v for f in faces)}
    out["types"] = " ".join(t for t in first.get("types", "").split()
                            if all(t in f.get("types", "").split() for f in faces))
    return out


def printed_names(edition: str) -> dict[str, str]:
    """The other names an edition's file prints cards under, each with its card's own; a card of two faces gives
    each face its name."""
    out: dict[str, str] = {}
    for line in edition.splitlines():
        if (m := _PRINTED.match(line)) is None:
            continue
        name, card = json.loads(m["name"]), m["card"]
        out[name] = card
        faces = [x.strip() for x in name.split("//")], [x.strip() for x in card.split("//")]
        if len(faces[0]) == len(faces[1]):
            out.update(zip(*faces))
    return out


def _whole(script: str) -> str:
    return OTHER_HALF.join(render([f]) for f in parse_faces(script))


class Texts:
    """The text of a name the card table lacks. `scripts` gives a card's or a face's script by its name, or None;
    `tokens` is the folder of token scripts."""

    def __init__(self, scripts: Callable[[str], str | None], tokens: Path,
                 abilities: dict[str, tuple[str, str, str]], named_in: Callable[[str], str | None] = lambda _: None):
        self._script, self._named_in = scripts, named_in
        self._tokens: dict[str, list[dict]] = {}
        for path in sorted(tokens.rglob("*.txt")):
            for face in parse_faces(path.read_text(encoding="utf-8", errors="replace")):
                self._tokens.setdefault(face["name"], []).append(face)
        self._words: dict[str, set[str]] = {}
        for host, _, text in abilities.values():
            for words in re.findall(r"TriggerDescription\$([^|\n]+)|^D:(.+)$", text, re.M):
                self._words.setdefault(host, set()).add((words[0] or words[1]).strip())

    @classmethod
    def of_fork(cls, abilities: dict[str, tuple[str, str, str]]) -> "Texts":
        """Over the engine checkout's own files (`FORGE_DIR`)."""
        from anvil.encoder.cardtext import _scan_files
        from anvil.pool import CARDSFOLDER
        from anvil.pool.forge_db import load_names, normalize

        files, printed = _scan_files(), load_names()
        for path in sorted((CARDSFOLDER.parent / "editions").glob("*.txt")):
            for name, card in printed_names(path.read_text(encoding="utf-8", errors="replace")).items():
                printed.setdefault(normalize(name), card)

        def script(name: str) -> str | None:
            path = files.get(normalize(name)) or files.get(normalize(printed.get(normalize(name), "")))
            return None if path is None else Path(path).read_text(encoding="utf-8", errors="replace")

        def named_in(name: str) -> str | None:
            """The script that gives something this name of its own."""
            line = re.compile(rf"\b(?:New)?Name\$ {re.escape(name)}\s*(?:\||$)", re.M)
            texts = (Path(p).read_text(encoding="utf-8", errors="replace") for p in sorted(set(files.values())))
            return next((t for t in texts if line.search(t)), None)

        return cls(script, CARDSFOLDER.parent / "tokenscripts", abilities, named_in)

    def _object(self, name: str) -> str | None:
        """A card's or a token's own text."""
        script = self._script(name)
        if script is not None:
            return _whole(script)
        if name in self._tokens:
            return render([common(self._tokens[name])])
        return None

    def _behind(self, card: str) -> str | None:
        """The text of the card something is made from. The card can itself be made from one
        (`Yuna, Grand Summoner's Effect's Effect`), and a face-down one has no name (`'s Effect`)."""
        if not card:
            return NAMELESS
        own = self._object(card)
        found = next((m["card"] for form in MADE_FROM if (m := form.match(card))), None)
        return own if own is not None or found is None else self._behind(found)

    def of(self, name: str) -> tuple[str, str] | None:
        """The kind of name it is and its text, or None."""
        if not name:
            return "nameless", NAMELESS
        own = self._object(name)
        if own is not None:
            return ("token" if self._script(name) is None else "card"), own
        for form in MADE_FROM:
            m = form.match(name)
            made = m and self._behind(m["card"])
            if made:
                return "made from a card", f"Name: {name}{MADE_FROM_TITLE}{made}"
        if name in ENGINE:
            words = sorted(self._words.get(name, ()))
            return "engine", "\n".join([f"Name: {name}", *(f"Text: {w}" for w in words)])
        script = self._named_in(name)
        return script and ("made from a card", f"Name: {name}{MADE_FROM_TITLE}{_whole(script)}")
