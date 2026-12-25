"""The v2 encoder: a seat's position as tokens of typed leaves.

Build 2 of docs/design/m14-plan.md. The input is a `store.Position`, which is
what `SeatView` gave the seat and nothing else of a frame. The output is a
sequence of tokens with no fixed width anywhere (contracts 4.1.2):

    state | global | ask | a player each | a card each | a stack entry each |
    an unplaced card each (by owner and name, with its count) |
    an event each (the history's window) | a pending pick each | an option each

An option that is a card's name is not in the sequence: it is a loose token,
the same bag of leaves with a place after the trunk's (`Encoded.n_loose`). It
says nothing of the position that its card's table row does not, and a menu
of names can be longer than any position (6,864 on the precon pool). The
network scores it as every option is scored, without the trunk's pass over it
(interface version 7, point 16).

**Every token is a bag of leaves, and a leaf is a field's path with a value.**
The value is a symbol, a number, a card (a row of the card table), an ability
(a row of the ability table) or a pointer to another token of the same
position. One rule turns any value the view gives into leaves, so the module
holds no game vocabulary: a zone, a phase, a counter, an event kind and an
event's field names are strings of the data and are hashed (contracts 3.3.5).

Every field has a rule. The closed records of the contract (the global part, a
player, a card, a stack entry, an ask, an option) are read against a table, and
a field with no entry raises `Unread`; a value inside an open part (an event's
fields, an occurrence, a choice) is read by its JSON type, so nothing in it can
be dropped. What the tables cannot hold is counted and still encoded: a card
name outside the card table and an ability key outside the ability table become
symbols of their own (`counts`).

A number option is never a token: its candidates are made after the trunk from
the legal range (`decode.number_plan`), so a range of any size costs no trunk
width. What stays bounded is a position's size, as a registered limit whose
breach is `OverLimit`, the fault `memory` (contracts 4.1.3).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from anvil.v2 import contract as C
from anvil.v2.store import Position

SYM, NUM, CARD, PTR, ABIL = 0, 1, 2, 3, 4
KINDS = ("sym", "num", "card", "ptr", "abil")
CHOSEN_NAMES = "nam"          # the card names among what was chosen for a card
N_BUCKETS = 1 << 13           # the hashed symbol table's rows; two hashes a symbol
LIST_INDEX_MAX = 32           # a positional list's places past this share one path
# What a reference to a card, a seat or a stack entry may hold. A list of references is a set: each names its
# token by a pointer, and the view has put a list of cards in an order of its own.
REFERENCE = frozenset(("e", "n", "hid", "pi", "stk", "ns", "at"))


class Unread(ValueError):
    """A field the encoder has no rule for. Nothing is dropped silently: the
    position is not encoded, and the caller counts it by the field."""


class OverLimit(ValueError):
    """A position over a registered limit: the fault `memory` in serving and a
    counted skip in training (contracts 4.1.3)."""


@dataclass(frozen=True)
class Limits:
    """The registered limits of one position. They bound a batch's memory and
    cut nothing: a position over one is refused whole."""

    tokens: int = 2048
    leaves: int = 32768
    pointers: int = 1024      # tokens another token may point at (cards and stack entries)
    span: int = 64            # the widest number range answered in one pick


def _hash2(s: str) -> tuple[int, int]:
    d = hashlib.blake2b(s.encode(), digest_size=8).digest()
    return (int.from_bytes(d[:4], "little") % N_BUCKETS,
            int.from_bytes(d[4:], "little") % N_BUCKETS)


# The tables of the live pool (`data/pool/CURRENT`), by their stems: what a trainer reads unless it is told others.
CARDS = "data/embeddings/cf2ca6ba-qwen3"
ABILITIES = "data/embeddings/abil-cf2ca6ba-m14-qwen3"


@dataclass
class Tables:
    """The public vocabularies a position is read against: the card table's
    names and the ability table's keys, each a row of a frozen embedding
    table. `card_spaces` are the symbol spaces whose symbols are card names.
    `face_row` gives a card's other faces the card's row, whose text holds
    them: a card is named by the face that is up (interface version 7), and a
    table has a row for a front face alone."""

    card_row: dict[str, int]
    abil_row: dict[str, int]
    card_stem: str = ""
    abil_stem: str = ""
    card_spaces: tuple[str, ...] = ("card",)
    face_row: dict[str, int] = field(default_factory=dict)

    @classmethod
    def load(cls, card_stem: str | Path, abil_stem: str | Path) -> "Tables":
        names = json.loads(Path(f"{card_stem}.json").read_text())["names"]
        keys = json.loads(Path(f"{abil_stem}.json").read_text())["keys"]
        rows = {n: i for i, n in enumerate(names)}
        return cls(rows, {k: i for i, k in enumerate(keys)}, str(card_stem), str(abil_stem),
                   face_row=other_faces(card_stem, rows))


OTHER_FACE = "--- other face ---\nName: "       # how `anvil.encoder.cardtext` puts a card's other face in its text


def other_faces(card_stem: str | Path, card_row: dict[str, int]) -> dict[str, int]:
    """The row of each face that has no row of its own, read from the texts the card table was made of
    (`<pool>-texts.json` beside it). A table with no such file has none, and a face's name is then a
    hashed symbol, which the encoder counts."""
    stem = Path(card_stem)
    path = stem.with_name(f"{stem.name.rsplit('-', 1)[0]}-texts.json")
    if not path.exists():
        return {}
    out: dict[str, int] = {}
    for name, text in sorted(json.loads(path.read_text()).items()):
        for part in text.split(OTHER_FACE)[1:]:
            face = part.split("\n", 1)[0].strip()
            if face not in card_row and name in card_row:
                out.setdefault(face, card_row[name])
    return out


@dataclass
class Encoded:
    """One position as arrays. A leaf belongs to a token (`leaf_tok`), has a
    path (`leaf_path`, two hashed rows; for a symbol the value is in the hash),
    a kind, and a number or a table row. `n_tok` counts the trunk's tokens and
    `n_loose` the options outside it, whose places follow the trunk's.
    `opt_tok` are the option tokens in the view's order; a number ask has none
    and carries its range."""

    n_tok: int
    leaf_tok: np.ndarray
    leaf_kind: np.ndarray
    leaf_path: np.ndarray
    leaf_num: np.ndarray
    leaf_row: np.ndarray
    ask_tok: int
    opt_tok: np.ndarray
    form: str
    lo: int = 0
    hi: int = 0
    n_loose: int = 0

    @property
    def n_leaves(self) -> int:
        return len(self.leaf_tok)


# --- the closed records' rules --------------------------------------------------
# kind of each field: sym, num, flag, player, alias, aliases, name, abil, value (read by
# type), symnum (a map from a symbol to a number), nums (a short list of numbers by place),
# cdmg (commander damage: a number for each owner and place), nodes (an ability's nodes with
# their targets), manar (a count for each mana and restriction), choice (what was chosen for a
# card, its names read by the card table), players (a set of seats), abils (a set of ability keys), objects (references by
# their place), need (what is left of a cost:
# a count for each symbol and the generic amount), or a reason in brackets for a field that
# is no input.

GLOB_RULES = {"turn": "num", "ph": "sym", "ap": "player", "mono": "player", "init": "player",
              "day": "sym", "first": "player", "xt": "flag"}
PLAYER_RULES = {"life": "num", "hand": "num", "lib": "num", "cmdcast": "nums", "lands": "num",
                "cnt": "symnum", "mana": "symnum", "lost": "value", "cdmg": "cdmg", "speed": "num", "ring": "num",
                "manar": "manar", "landmax": "num", "handmax": "num", "xturns": "num",
                "cast": "num", "drawn": "num"}
CARD_RULES = {"z": "sym", "c": "player", "o": "player", "tap": "flag", "sick": "flag",
              "tok": "flag", "fd": "flag", "ph": "flag", "hid": "flag", "cnt": "symnum", "dmg": "num",
              "att": "alias", "atk": "value", "blk": "aliases", "n": "name", "cho": "choice",
              "attp": "player", "prot": "player", "link": "value", "room": "sym", "lvl": "num", "st": "value", "goad": "players",
              "cp": "flag", "shield": "num", "used": "abils",
              "pt": "nums", "e": "[self]", "top": "num",
              # a card's public types, colours and keywords where they are not its name's row's: a face-down
              # card's, or a face-up card's an effect changed (interface version 6, point 4); with `ty` present,
              # an absent `col` or `kw` is none, which the `ty` leaf itself tells the network
              "ty": "value", "col": "value", "kw": "value"}
STACK_RULES = {"e": "alias", "c": "player", "ak": "abil", "face": "value", "occ": "value", "nodes": "nodes",
               "x": "num", "paid": "symnum"}
ASK_RULES = {"t": "num", "ph": "sym", "p": "[the seat itself]", "cb": "sym", "step": "sym",
             "form": "sym", "min": "num", "max": "num", "rep": "flag", "lo": "num", "hi": "num",
             "forced": "flag", "skip": "sym", "ai": "num", "att": "num", "q": "sym",
             "ci": "num", "catt": "num", "need": "need",
             "call": "[joins the seat's answers of one engine call; the reader's]",
             "par": "[the call an ask's call was made inside; no reader uses it]",
             "act": "[marks the open action's events]", "host": "alias", "ak": "abil", "face": "value",
             "subj": "value", "about": "objects", "opts": "[option tokens]", "obs": "[the observation's tokens]",
             "out": "[the excluded answers: closed in the decoder's mask, and on each option a flag]",
             "trunc": "value",
             "cond": "[whole: a flag; budget: a number here and one on each option]"}
OPTION_RULES = {"id": "value", "occ": "value", "f": "value"}
REST_RULES = {"o": "player", "n": "[an unplaced card each]", "whole": "flag"}
EVENT_RULES = {"t": "[turns ago]", "ph": "sym", "kind": "sym", "act": "[open action]",
               "call": "[a flag: the record is of a refused call]", "f": "value"}
HEADER_RULES = {"fmt": "sym", "seats": "num", "knows_list": "flag", "cmd": "[on each player]",
                "caps": "symnum", "stops": "[the environment's, contracts 2.10.4]", "asks": "value"}
OBS_RULES = ("glob", "players", "ents", "stack", "rest")
PENDING_RULES = {"cb": "sym", "step": "sym", "form": "sym", "host": "alias", "ak": "abil",
                 "face": "value", "subj": "value", "about": "objects", "ai": "num", "att": "num", "ci": "num", "catt": "num", "q": "sym",
                 "picks": "[a token each]", "num": "num"}


@dataclass
class Encoder:
    """Turns positions into arrays against one pair of tables. `counts` holds
    what was read with a loss the tables explain; `paths` every path a leaf
    was written under, which the reader's proof reports."""

    tables: Tables
    limits: Limits = field(default_factory=Limits)
    counts: Counter = field(default_factory=Counter)
    paths: Counter = field(default_factory=Counter)
    track_paths: bool = False

    def __post_init__(self) -> None:
        self._h: dict[str, tuple[int, int]] = {}
        self._past = False              # an event's value is being read: a place on the stack is not the present one

    # --- leaves ---------------------------------------------------------------

    def _path(self, s: str) -> tuple[int, int]:
        h = self._h.get(s)
        if h is None:
            h = self._h[s] = _hash2(s)
        return h

    def _leaf(self, tok: int, kind: int, path: str, num: float = 0.0, row: int = -1) -> None:
        if self.track_paths:
            self.paths[f"{KINDS[kind]}:{path.split('=')[0]}"] += 1
        h = self._path(path)
        self._lt.append(tok)
        self._lk.append(kind)
        self._lp.append(h)
        self._ln.append(num)
        self._lr.append(row)

    def _sym(self, tok: int, path: str, value: Any) -> None:
        # The value is written with its type, so the text "True" is not the flag.
        self._leaf(tok, SYM, f"{path}={value!r}")

    def _num(self, tok: int, path: str, value: float) -> None:
        self._leaf(tok, NUM, path, num=float(value))

    def _player(self, tok: int, path: str, pi: int) -> None:
        self._sym(tok, path, f"p{(pi - self._seat) % self._seats}")

    def _name(self, tok: int, path: str, name: str) -> None:
        row = self.tables.card_row.get(name)
        if row is None and " // " in name:
            # the card table names a split card by its first face (anvil.encoder.cardtext)
            row = self.tables.card_row.get(name.split(" // ")[0])
        if row is None and name in self.tables.face_row:
            # A path of its own: the row's text begins with the card's front, and this is not it.
            self.counts["name_of_another_face"] += 1
            self._leaf(tok, CARD, f"{path}.other_face", row=self.tables.face_row[name])
        elif row is None:
            self.counts["name_outside_table"] += 1
            self._sym(tok, path, name)
        else:
            self.counts["name_in_table"] += 1
            self._leaf(tok, CARD, path, row=row)

    def _abil(self, tok: int, path: str, key: str) -> None:
        if key == C.FACE_DOWN_KEY:
            # The one key every face-down card's abilities share: a symbol of the contract's, not a row of
            # the ability table (interface version 6, point 4).
            self.counts["ability_face_down"] += 1
            self._sym(tok, path, "face_down")
            return
        row = self.tables.abil_row.get(key)
        if row is None:
            self.counts["ability_outside_table"] += 1
            self._sym(tok, path, key)
        else:
            self.counts["ability_in_table"] += 1
            self._leaf(tok, ABIL, path, row=row)

    def _alias(self, tok: int, path: str, alias: int, stack: bool = False) -> None:
        """A pointer to a card, or with `stack` to the stack entry of that host.
        A stack entry that has left is read as its card, wherever the card is
        now: the path says it was a spell or an ability, and which one it was is
        known by its card and name."""
        here, there = self._ent_row.get(alias), self._stack_row.get(alias)
        row = here if there is None or here is not None and not stack else there
        if row is None:
            self.counts["reference_not_in_observation"] += 1
            self._sym(tok, path, "absent")
        else:
            if stack and there is None:
                self.counts["stack_entry_gone"] += 1
                self._sym(tok, path, "gone")
            self._leaf(tok, PTR, path, row=row)

    def _stack_at(self, tok: int, path: str, at: int, host: Any) -> None:
        """A pointer to the stack entry at a place counted from the bottom. The
        observation lists the stack from the top (`contract.stack_index`). An
        earlier answer may name an entry the present stack no longer holds, its
        place past the end or another host's: it is then read by its host, as
        an event's is, with its place."""
        i = self._n_stack - 1 - at
        if 0 <= i < self._n_stack and (host is None or self._stack_host[i] in (None, host)):
            self._leaf(tok, PTR, path, row=self._n_ents + i)
        elif isinstance(host, int):
            self._num(tok, f"{path}.at", at)
            self._alias(tok, path, host, stack=True)
        else:
            self.counts["reference_not_in_observation"] += 1
            self._sym(tok, path, "absent")
            self._num(tok, f"{path}.at", at)

    def _value(self, tok: int, path: str, v: Any) -> None:
        """Any value the view gives, read by its shape: an identity's fields by
        their meaning, everything else by its JSON type."""
        if isinstance(v, dict):
            rest = dict(v)
            if rest.pop("hid", None):
                self._sym(tok, path, "hid")
            stack = bool(rest.pop("stk", None)) | (rest.get("ns") == "stack")
            if "ns" in rest:
                self._sym(tok, f"{path}.ns", rest.pop("ns"))
            if self._past and "at" in rest:
                # An event names a stack entry by the place it had then: the pointer goes by its host.
                self._num(tok, f"{path}.at", rest.pop("at"))
            elif stack and isinstance(rest.get("at"), int):
                # A stack entry named by its place: the pointer is to that entry and no other of its host.
                self._stack_at(tok, f"{path}.e", rest.pop("at"), rest.pop("e", None))
            if isinstance(rest.get("e"), int):
                self._alias(tok, f"{path}.e", rest.pop("e"), stack)
            if isinstance(rest.get("n"), str):
                self._name(tok, f"{path}.n", rest.pop("n"))
            if isinstance(rest.get("pi"), int):
                self._player(tok, f"{path}.pi", rest.pop("pi"))
            if isinstance(rest.get("ak"), str):
                self._abil(tok, f"{path}.ak", rest.pop("ak"))
            if "sy" in rest:
                space, sy = rest.pop("sp", ""), rest.pop("sy")
                if space in self.tables.card_spaces:
                    self._name(tok, f"{path}.sy:{space}", sy)
                else:
                    self._sym(tok, f"{path}.sy:{space}", sy)
            if "lit" in rest:
                self._sym(tok, f"{path}.lit", rest.pop("lit"))
            if "nodes" in rest:
                self._nodes(tok, f"{path}.nodes", rest.pop("nodes"))
            for k, x in rest.items():
                self._value(tok, f"{path}.{k}", x)
        elif isinstance(v, list):
            # A token is the sum of its leaves, so the fields of two records in
            # one list would be told apart by nothing: a list of records or of
            # tuples keeps each element's place in the path. A list of plain
            # values is a set and has none, and so is a list of references.
            if v and all(isinstance(x, dict) and x and REFERENCE.issuperset(x) for x in v):
                for x in v:
                    self._value(tok, f"{path}[]", x)
            elif any(isinstance(x, (list, dict)) for x in v):
                for i, x in enumerate(v):
                    if i >= LIST_INDEX_MAX:
                        self.counts["list_place_shared"] += 1
                    self._value(tok, f"{path}[{min(i, LIST_INDEX_MAX)}]", x)
            else:
                for x in v:
                    self._value(tok, f"{path}[]", x)
        elif isinstance(v, bool) or v is None or isinstance(v, str):
            self._sym(tok, path, v)
        elif isinstance(v, (int, float)):
            self._num(tok, path, v)
        else:
            raise Unread(f"{path}: a value of type {type(v).__name__} has no rule")

    def _record(self, tok: int, what: str, row: dict[str, Any], rules: dict[str, str]) -> None:
        for k, v in row.items():
            rule = rules.get(k)
            if rule is None:
                raise Unread(f"{what}: field {k!r} has no rule")
            path = f"{what}.{k}"
            if rule == "sym":
                self._sym(tok, path, v)
            elif rule == "flag":
                if v:
                    self._sym(tok, path, 1)
            elif rule == "num":
                self._num(tok, path, v)
            elif rule == "player":
                self._player(tok, path, v)
            elif rule == "alias":
                self._alias(tok, path, v)
            elif rule == "aliases":
                for x in v:
                    self._alias(tok, f"{path}[]", x)
            elif rule == "name":
                self._name(tok, path, v)
            elif rule == "abil":
                self._abil(tok, path, v)
            elif rule == "abils":
                for x in v:
                    self._abil(tok, f"{path}[]", x)
            elif rule == "symnum":
                for name, x in v.items():
                    self._num(tok, f"{path}.{name}", x)
            elif rule == "nums":
                for i, x in enumerate(v):
                    self._num(tok, f"{path}.{min(i, LIST_INDEX_MAX)}", x)
            elif rule == "value":
                self._value(tok, path, v)
            elif rule == "cdmg":
                # Damage from each commander, under its owner's seat as this seat counts seats and its
                # place among the owner's commanders: the place a player token's commander names have.
                for x in v:
                    self._num(tok, f"{path}.p{(x['o'] - self._seat) % self._seats}.{min(x['k'], LIST_INDEX_MAX)}",
                              x["n"])
            elif rule == "need":
                self._need(tok, path, v)
            elif rule == "nodes":
                self._nodes(tok, path, v)
            elif rule == "manar":
                for x in v:
                    if set(x) != {"m", "n", "r"}:
                        raise Unread(f"{path}: fields {sorted(x)} have no rule")
                    self._num(tok, f"{path}.{x['m']}:{x['r']}", x["n"])
            elif rule == "choice":
                for key, x in v.items():
                    if key == CHOSEN_NAMES:
                        for name in x:
                            self._name(tok, f"{path}.{key}[]", name)
                    else:
                        self._value(tok, f"{path}.{key}", x)
            elif rule == "players":
                for x in v:
                    self._player(tok, f"{path}[]", x)
            elif rule == "objects":
                self._objects(tok, path, v)
            elif not rule.startswith("["):
                raise Unread(f"{what}: rule {rule!r} of field {k!r} is not a rule")

    def _objects(self, tok: int, path: str, v: list[Any]) -> None:
        """References whose places say what each is: a callback's objects, a node's targets."""
        for i, x in enumerate(v):
            if i >= LIST_INDEX_MAX:
                self.counts["list_place_shared"] += 1
            self._value(tok, f"{path}[{min(i, LIST_INDEX_MAX)}]", x)

    def _nodes(self, tok: int, path: str, v: list[dict[str, Any]]) -> None:
        """An ability's nodes in resolution order: each one's key, its targets in the order
        chosen, and each target's share of a divided amount under the target's own path, so
        that a target is read with its node and a share with its target."""
        for i, node in enumerate(v):
            extra = set(node) - C.NODE_FIELDS
            if extra:
                raise Unread(f"{path}: fields {sorted(extra)} have no rule")
            at = f"{path}[{min(i, LIST_INDEX_MAX)}]"
            self._abil(tok, f"{at}.ak", node["ak"])
            self._objects(tok, f"{at}.tgt", node.get("tgt", []))
            for j, share in enumerate(node.get("div", [])):
                self._num(tok, f"{at}.tgt[{min(j, LIST_INDEX_MAX)}].div", share)

    def _need(self, tok: int, path: str, v: list[dict[str, Any]]) -> None:
        """What is left to pay is a multiset: a count for each symbol and the generic amount."""
        for (space, sy), n in sorted(Counter((x["sp"], x["sy"]) for x in v if "sy" in x).items()):
            self._num(tok, f"{path}.sy:{space}:{sy}", n)
        for x in v:
            if "num" in x:
                self._num(tok, f"{path}.generic", x["num"])

    def _token(self, kind: str) -> int:
        tok = self._n
        self._n += 1
        self._sym(tok, "token", kind)
        return tok

    # --- a position -------------------------------------------------------------

    def encode(self, pos: Position) -> Encoded:
        """A position as arrays, or a refusal: `OverLimit` over a registered
        limit, `Unread` for a field with no rule or a value of a shape its
        rule does not expect. Nothing else is raised and nothing is guessed."""
        try:
            return self._encode(pos)
        except (Unread, OverLimit):
            raise
        except Exception as e:
            raise Unread(f"a value of a shape no rule expects ({type(e).__name__}: {str(e)[:80]})") from e

    def _encode(self, pos: Position) -> Encoded:
        self._lt, self._lk, self._lp, self._ln, self._lr = [], [], [], [], []
        self._n = 0
        self._past = False
        self._seat, self._seats = pos.seat, pos.header["seats"]
        ask = pos.ask
        obs = ask.get("obs")
        if obs is None:
            raise Unread("an ask with no observation is not a position")
        extra = set(obs) - set(OBS_RULES)
        if extra:
            raise Unread(f"observation: fields {sorted(extra)} have no rule")
        ents, stack = obs["ents"], obs.get("stack", [])
        # What a reference may point at: a card by its alias, and a stack entry by its place
        # (an option, a target) or, where a record names only its source, by the source's alias.
        self._n_ents, self._n_stack = len(ents), len(stack)
        self._ent_row = {c["e"]: i for i, c in enumerate(ents) if "e" in c}
        self._stack_host = [st.get("e") for st in stack]
        self._stack_row = {}
        for i, st in enumerate(stack):
            if isinstance(st.get("e"), int):
                if st["e"] in self._stack_row:
                    self.counts["stack_entries_alike"] += 1     # O-120
                self._stack_row.setdefault(st["e"], len(ents) + i)
        if len(ents) + len(stack) > self.limits.pointers:
            raise OverLimit(f"{len(ents) + len(stack)} cards and stack entries")

        self._token("state")
        g = self._token("global")
        self._record(g, "glob", obs["glob"], GLOB_RULES)
        self._record(g, "header", pos.header, HEADER_RULES)
        if pos.cut:
            self._num(g, "history.cut", pos.cut)
        a = self._token("ask")
        self._record(a, "ask", ask, ASK_RULES)
        for depth, need in enumerate(pos.paying):
            # What is left of each payment the ask was made inside, the nearest first (interface version 6,
            # point 15): a colour picked for a source is picked against the cost it pays.
            self._sym(a, f"ask.paying.{min(depth, LIST_INDEX_MAX)}", 1)
            self._need(a, f"ask.paying.{min(depth, LIST_INDEX_MAX)}", need)
        task = C.task_of(ask)
        self._sym(a, "ask.task", task)
        if task is None:
            self.counts["ask_outside_catalogue"] += 1
        cond = ask.get("cond") or {}
        extra = set(cond) - {"whole", "budget"}
        if extra:
            raise Unread(f"condition: fields {sorted(extra)} have no rule")
        if cond.get("whole"):
            self._sym(a, "ask.cond.whole", 1)
        budget = cond.get("budget")
        if budget:
            self._num(a, "ask.cond.budget.total", budget["total"])
        out = ask.get("out") or []
        if out:
            # The answers failed prefixes excluded (point 1): their count here, each excluded number, and on
            # each option the count of excluded answers that hold it; the decoder's mask closes them
            # (contract.open_picks, contract.number_out).
            self._num(a, "ask.out.n", len(out))
            for v in out:
                if isinstance(v, int):
                    self._num(a, "ask.out[]", v)
                elif not v:
                    self._sym(a, "ask.out.none", 1)

        for i, p in enumerate(obs["players"]):
            t = self._token("player")
            self._player(t, "player", i)
            self._record(t, "player", p, PLAYER_RULES)
            for k, name in enumerate(pos.header["cmd"][i]):
                # The place `cmdcast` and `cdmg` count a commander by (interface version 7, point 16).
                self._name(t, f"player.cmd[{min(k, LIST_INDEX_MAX)}]", name)
        for i, c in enumerate(ents):
            t = self._token("card")
            self._record(t, "card", c, CARD_RULES)
            self._leaf(t, PTR, "self", row=i)
        for i, st in enumerate(stack):
            t = self._token("stack")
            self._record(t, "stack", st, STACK_RULES)
            self._num(t, "stack.place", i)
            self._leaf(t, PTR, "self", row=len(ents) + i)
        for x in obs.get("rest", []):
            extra = set(x) - set(REST_RULES)
            if extra:
                raise Unread(f"unplaced cards: fields {sorted(extra)} have no rule")
            # An owner with no unplaced card still says so: a whole list that is empty tells
            # the seat that it has placed every card the owner owns.
            for name, n in sorted(Counter(x["n"]).items()) or [(None, 0)]:
                t = self._token("rest")
                self._player(t, "rest.o", x["o"])
                if name is None:
                    self._sym(t, "rest.empty", 1)
                else:
                    self._name(t, "rest.n", name)
                    self._num(t, "rest.count", n)
                if x.get("whole"):
                    self._sym(t, "rest.whole", 1)
        turn = obs["glob"].get("turn", 0)
        for i, e in enumerate(pos.history):
            extra = set(e) - set(EVENT_RULES)
            if extra:
                raise Unread(f"event {e.get('kind')}: fields {sorted(extra)} have no rule")
            t = self._token("event")
            self._sym(t, "event.kind", e["kind"])
            self._sym(t, "event.ph", e.get("ph"))
            self._num(t, "event.turns_ago", turn - e.get("t", turn))
            self._num(t, "event.ago", len(pos.history) - 1 - i)
            if "act" in e and e["act"] == ask.get("act"):
                self._sym(t, "event.open_action", 1)
            if "call" in e:
                self._sym(t, "event.of_call", 1)
            self._past = True
            self._value(t, f"event.f:{e['kind']}", e.get("f") or {})
            self._past = False
        for i, item in enumerate(pos.pending):
            picks = item.get("picks")
            ctx = {k: v for k, v in item.items() if k != "picks"}
            for j, opt in enumerate(picks if picks else [None]):
                t = self._token("pending")
                self._record(t, "pending", ctx, PENDING_RULES)
                self._num(t, "pending.ask", len(pos.pending) - 1 - i)
                if opt is None:
                    if picks is not None:
                        self._sym(t, "pending.empty", 1)
                    continue
                self._num(t, "pending.place", j)
                self._option(t, "pending.pick", opt)
        opts = ask.get("opts", [])
        opt_tok = [0] * len(opts)
        nums = [o["id"]["num"] for o in opts if "num" in o["id"]]
        # The options that are names come last, each a loose token past the trunk's, and the trunk is told how
        # many there are.
        names = [i for i, o in enumerate(opts) if "sy" in o["id"] and o["id"].get("sp") in self.tables.card_spaces]
        if names:
            self._num(a, "ask.names", len(names))
        for i in sorted(range(len(opts)), key=set(names).__contains__):
            opt = opts[i]
            t = self._token("option")
            self._option(t, "opt", opt)
            if budget:
                self._num(t, "opt.w", budget["w"][i])
            if [i] in out:
                self._sym(t, "opt.out", 1)
            held = sum(1 for v in out if isinstance(v, list) and i in v)
            if held:
                self._num(t, "opt.out.in", held)
            if "num" in opt["id"]:
                self._range(t, "opt", opt["id"]["num"], min(nums), max(nums))
            opt_tok[i] = t
        n_tok = self._n - len(names)
        if n_tok > self.limits.tokens:
            raise OverLimit(f"{n_tok} tokens")
        if len(self._lt) > self.limits.leaves:
            raise OverLimit(f"{len(self._lt)} leaves")
        self.counts["positions"] += 1
        return Encoded(
            n_tok, np.asarray(self._lt, np.int32), np.asarray(self._lk, np.int8),
            np.asarray(self._lp, np.int32).reshape(-1, 2), np.asarray(self._ln, np.float32),
            np.asarray(self._lr, np.int32), a, np.asarray(opt_tok, np.int32), ask["form"],
            int(ask.get("lo", 0)), int(ask.get("hi", 0)), len(names))

    def _option(self, tok: int, path: str, opt: dict[str, Any]) -> None:
        extra = set(opt) - set(OPTION_RULES)
        if extra:
            raise Unread(f"option: fields {sorted(extra)} have no rule")
        self._record(tok, path, opt, OPTION_RULES)

    def _range(self, tok: int, path: str, value: int, lo: int, hi: int) -> None:
        """A number's place in its legal range (contracts 4.1.3): the distance
        to each end and the two end flags, beside the value itself."""
        self._num(tok, f"{path}.to_lo", value - lo)
        self._num(tok, f"{path}.to_hi", hi - value)
        if value == lo:
            self._sym(tok, f"{path}.is_lo", 1)
        if value == hi:
            self._sym(tok, f"{path}.is_hi", 1)


def leaf_paths(view_value: Any, prefix: str = "") -> set[str]:
    """Every leaf of a value the view gives, as a path. The reader's proof
    compares these with the fields the encoder's rules name."""
    out: set[str] = set()
    if isinstance(view_value, dict):
        for k, v in view_value.items():
            out |= leaf_paths(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(view_value, list):
        for v in view_value:
            out |= leaf_paths(v, f"{prefix}[]")
    else:
        out.add(prefix)
    return out


def network_input(e: Encoded) -> tuple:
    """A position as the network is given it. A token is the sum of its
    leaves, so the order of a token's leaves is no part of the input: two
    encodings are one input when each token holds the same leaves."""
    order = np.lexsort((e.leaf_row, e.leaf_num, e.leaf_path[:, 1], e.leaf_path[:, 0], e.leaf_kind,
                        e.leaf_tok))
    return (e.n_tok, e.n_loose, e.ask_tok, e.form, e.lo, e.hi, e.opt_tok.tobytes(), e.leaf_tok[order].tobytes(),
            e.leaf_kind[order].tobytes(), e.leaf_path[order].tobytes(), e.leaf_num[order].tobytes(),
            e.leaf_row[order].tobytes())


def same_input(a: Encoded, b: Encoded) -> bool:
    return network_input(a) == network_input(b)
