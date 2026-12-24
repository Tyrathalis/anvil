"""The bar's lines 18 to 21 of interface version 7 and the writer behind them, read from real frames.

The earlier checks ask whether a seat is shown what it must not see
(`scripts/v2_frame_check.py`). These ask whether what a seat is shown is right
and enough (docs/design/v2-interface.md, "The bar's new lines"). Each is a
rule a frame can break, and `tests/test_v2_bar.py` breaks each one with the
fault of interface version 6 it is for.

- **answers** (line 18): an ask's input does not hold the ask's own answer.
  Two parts. *The mutation*: a set answer's picks put in another order in the
  record, and an answer changed for another legal one, must leave the input of
  that ask, of every ask before it and, for the order, of every ask after it
  as it was. *The screen*: every relation the input has to an option (a card
  the subject attacks, a target of a stack entry, what `about` or `need`
  names, a mark or a number that changed on the card) is counted with whether
  that option was picked, and compared with the options of the same kind that
  do not hold it, so that a habit of the seat is no alarm. A relation that all
  but names the pick over the run fails, unless `EXPLAINED` gives its reason.
  For a yes or a no, what stands at each path is read against the answer. The
  mutation finds a leak the reader makes and the screen one the writer makes.
- **facts** (line 19): every public field of a card in every zone, a player,
  every stack entry and node, and the turn, changed alone or added where it is
  absent, must change the encoded input. `contract/public_facts.yaml` says
  which of the engine's public state each field carries and names what no
  field does; `--engine-source` holds that list to a checkout of the fork.
- **surfaces** (line 20): the asks of the recorded seats and of the served
  seats are compared by surface, a callback with its step. A surface, a form,
  a kind of option, a zone, a field of the ask or a shape of its limits that
  one side shows and the other never does fails, where the other side had
  enough asks, or for a whole surface enough seat-games, to show it. A
  recorded ask counts where its play was replayed and the replay ended alike,
  or where no replay was owed.
- **words** (line 21): every permanent's characteristics can be recovered. A
  permanent with no `ty` stands on its name's row, so it must be no token and
  no copy, its name must have a row and be a card's front face, that face must
  be a permanent, and it must have a power and toughness where the face is a
  creature and at no other time.
- **writer**: the four lines read one frame and believe it. This one holds what
  the writer wrote to another source of the same frame: X, a node's targets
  and what was paid to the seat's answers and the mana that left the pool, a
  stack entry to its cast, tap, damage, counters, attachments and links to
  the engine's events, and written types, colours and keywords to the script.

`--self-test` weakens the writer and the reader in the ways a review of 12-23
found the lines to pass (`WEAK_WRITERS`, `WEAK_READERS`), and fails where one
is not caught. A game that does not read is named, the others are read, and
the command fails.

    uv run python scripts/v2_bar_check.py <run> [<run> ...] [--games N] [--jobs N] [--only answers,facts] [--self-test]

It prints what each line stands on and exits 1 when one fails, 3 when a line
that was asked for had nothing to read. `surfaces` reads the recorded and the
served seats of all the runs given together.
"""

from __future__ import annotations

import argparse
import collections
import copy
import itertools
import json
import math
import multiprocessing
import random
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterator

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v2_frame_check as F  # noqa: E402

from anvil.v2 import contract as C  # noqa: E402
from anvil.v2 import encode, store  # noqa: E402

LINES = ("answers", "facts", "surfaces", "words", "writer")
Records = list[dict[str, Any]]
Counts = collections.Counter[Any]

# --- line 18: no ask shows its own answer --------------------------------------

# A relation that names the pick and is no leak: (callback, step or None, the relation) and why.
EXPLAINED = {
    ("chooseStartingPlayer", None, "event FlipCoin.flipper"):
        "the heuristic that won the flip always plays first, and the flip is public",
}
SCREEN_MIN = 20         # options, or asks, that hold a relation before the screen judges it
SCREEN_BASE = 5         # options of a kind without the relation, from which that kind's own rate is read
SCREEN_NAMES = 0.98     # the share of the holding options that were picked, from which a relation names the pick
SCREEN_REST = 0.5       # and the share of like options without it at most
SCREEN_ASKS = 40        # the asks with a yes or a no before the screen judges a field that says them
SCREEN_ALONE = 0.9      # the share of yes or no answers the ability alone may say, where a field says them all
ALL = ("every surface", "")     # a writer's fault is of no one surface, and a rare one has too few asks of its own


def inputs(records: Records, seat: int, tables: encode.Tables) -> dict[int, Any]:
    """The encoded input of each of a seat's asks, by the ask's number."""
    reader = store.SeatReader(records[0], seat)
    enc = encode.Encoder(tables)
    out: dict[int, Any] = {}
    for r in records[1:]:
        if r["k"] == "end":
            break
        pos = reader.take(r)
        if pos is None or r["k"] != "dec" or "obs" not in pos.ask:
            continue
        try:
            out[r["s"]] = encode.network_input(enc.encode(pos))
        except encode.OverLimit as e:
            out[r["s"]] = str(e)
    return out


def set_orders_turned(records: Records) -> tuple[Records, int]:
    """The frame with the picks of every set answer turned round, and how many moved."""
    form = {r["s"]: r["form"] for r in records if r["k"] == "dec"}
    out, n = [], 0
    for r in records:
        picks = (r.get("ans") or {}).get("picks") if r["k"] == "ret" else None
        if picks and form.get(r["s"]) == "set" and picks != picks[::-1]:
            r = {**r, "ans": {"picks": picks[::-1]}}
            n += 1
        out.append(r)
    return out, n


def other_answer(dec: dict[str, Any], ans: dict[str, Any]) -> dict[str, Any] | None:
    """Another legal answer of an ask, or None where a short search finds none."""
    if "num" in ans:
        return next(({"num": v} for v in (dec["lo"], dec["hi"]) if v != ans["num"]
                     and not C.check_answer(dec, {"num": v})), None)
    picks = ans.get("picks")
    if picks is None:
        return None
    if dec["form"] == "order":
        return {"picks": picks[::-1]} if len(picks) > 1 else None
    n = len(dec["opts"])
    for new in itertools.chain(([i] for i in range(n)), itertools.combinations(range(min(n, 8)), max(1, len(picks)))):
        if sorted(new) != sorted(picks) and not C.check_answer(dec, {"picks": list(new)}):
            return {"picks": list(new)}
    return None


def answer_mutations(records: Records, seat: int, tables: encode.Tables, tries: int = 3) -> tuple[list[str], Counts]:
    """The mutation: the asks whose input moved with an answer it may not show."""
    bad, n = [], collections.Counter()
    base = inputs(records, seat, tables)
    turned, moved = set_orders_turned(records)
    n["set answers turned"] += moved
    if moved:
        for s, x in inputs(turned, seat, tables).items():
            if x != base[s]:
                bad.append(f"ask {s}: its input moved with the order an earlier set was picked in")
    decs = {r["s"]: r for r in records if r["k"] == "dec" and r["p"] == seat}
    free = [r for r in records if r["k"] == "ret" and r["s"] in base and "ans" in r
            and not decs[r["s"]].get("forced")]
    rng = random.Random(len(records))
    for r in rng.sample(free, min(tries, len(free))):
        new = other_answer(decs[r["s"]], r["ans"])
        if new is None:
            continue
        n["answers changed"] += 1
        # the records after the answer are the game that answer made: the reader is fed no further
        at = next(i for i, x in enumerate(records) if x is r)
        early = records[:at] + [{**r, "ans": new}]
        for s, x in inputs(early, seat, tables).items():
            if x != base[s]:
                bad.append(f"ask {s}: its input moved with the answer of ask {r['s']}")
    return bad, n


def named(v: Any, path: str, out: list[tuple[str, Any]]) -> None:
    """Every thing a value names, by its path: a card, a player, an ability's key, a symbol, a number."""
    if isinstance(v, dict):
        for k, tag in (("e", "e"), ("pi", "p"), ("ak", "ak"), ("num", "num"), ("sy", "sy")):
            if k in v and not isinstance(v[k], (dict, list)):
                out.append((path, (tag, v[k])))
        for k, x in v.items():
            named(x, f"{path}.{k}", out)
    elif isinstance(v, list):
        for x in v:
            named(x, path + "[]", out)
    elif isinstance(v, str):
        out.append((path, ("sy", v)))
    elif isinstance(v, int) and not isinstance(v, bool):
        out.append((path, ("num", v)))


def option_names(opt: dict[str, Any], play: bool = False) -> list[Any]:
    i = opt["id"]
    if "ak" in i:
        # a mode's host is every option's alike, and a play's or a source's is its own
        return [("ak", i["ak"])] + ([("e", i["e"])] if play and "e" in i else [])
    return [(tag, i[k]) for k, tag in (("e", "e"), ("pi", "p"), ("num", "num"), ("sy", "sy")) if k in i]


CARD_AS = {"att": "e", "blk": "e", "goad": "p", "attp": "p", "prot": "p", "used": "ak"}     # card fields that name a thing bare
CARD_HAS = ("tap", "sick", "atk", "blk", "fd", "st", "goad", "link", "cho", "dmg", "cnt", "ty", "cp", "shield", "used", "ph")
CARD_NUMS = ("pt", "dmg", "cnt", "shield", "lvl", "top")
ASK_SAYS = ("about", "need", "subj")


def total(v: Any) -> int:
    return v or 0 if not isinstance(v, (list, dict)) else sum(v.values() if isinstance(v, dict) else v)


class Last:
    """What a seat's last ask showed of each card: a field a writer sets only at the ask it gives away is one that
    changed since."""

    def __init__(self) -> None:
        self.cards: dict[int, dict[str, Any]] = {}

    def changed(self, c: dict[str, Any]) -> list[str]:
        was = self.cards.get(c["e"])
        if was is None or was["z"] != c["z"]:
            return []
        out = [k for k in {*was, *c} if k != "e" and was.get(k) != c.get(k)]
        return out + [f"{k} ({'up' if total(c.get(k)) > total(was.get(k)) else 'down'})" for k in out if k in CARD_NUMS]

    def take(self, pos: store.Position) -> None:
        self.cards = {c["e"]: c for c in pos.ask["obs"]["ents"] if "e" in c}


def relations(pos: store.Position, last: Last | None = None) -> dict[Any, set[str]]:
    """What the seat's input says of each thing it names: the paths that name it, the marks and the numbers of a
    card itself, and which of its fields changed since the seat's last ask."""
    ask, rel = pos.ask, collections.defaultdict(set)
    subj = (ask.get("subj") or {}).get("e") if isinstance(ask.get("subj"), dict) else None

    def add(v: Any, path: str, prefix: str) -> None:
        got: list[tuple[str, Any]] = []
        named(v, path, got)
        for p, x in got:
            rel[x].add(prefix + p)

    for c in ask["obs"]["ents"]:
        e = c.get("e")
        who = "card" if e is None else "subject" if e == subj else "host" if e == ask.get("host") else "card"
        for k, v in c.items():
            if k in CARD_AS:
                for x in v if isinstance(v, list) else [v]:
                    rel[(CARD_AS[k], x)].add(f"{who}.{k}")
            elif k in ("atk", "link", "cho"):
                add(v, f".{k}", who)
            if k in CARD_HAS and e is not None:
                rel[("e", e)].add(f"has {k}")
        if who != "card":
            rel[("e", e)].add(f"is the {who}")
            for k in CARD_NUMS:
                add(c.get(k), f".{k}", who)
        if last is not None and e is not None:
            for k in last.changed(c):
                rel[("e", e)].add(f"changed {k}")
    for k in ("ap", "mono", "init", "first"):
        if k in ask["obs"]["glob"]:
            rel[("p", ask["obs"]["glob"][k])].add(f"turn.{k}")
    for i, s in enumerate(ask["obs"].get("stack", [])):
        add({k: v for k, v in s.items() if k not in ("e", "ak", "c", "face")}, "", "stack top" if i == 0 else "stack")
    for k in ASK_SAYS:
        add(ask.get(k), "", k)
    for item in pos.pending:
        for pick in item.get("picks") or []:
            add(pick["id"], "", f"pending {item['cb'].split('(')[0]}:{item.get('step', '')}")
        if "num" in item:
            rel[("num", item["num"])].add(f"pending {item['cb'].split('(')[0]}:{item.get('step', '')}.num")
    for ev in pos.history[-3:]:
        add(ev.get("f") or {}, "", f"event {ev['kind']}")
    return rel


def kind_of(opt: dict[str, Any], cards: dict[Any, dict[str, Any]], seat: int) -> tuple[Any, ...]:
    """What an option is compared with: the options of its kind. A player is the seat or another, a card is one of
    a zone and of the seat's or another's, a symbol is of a space and a literal is itself."""
    i = opt["id"]
    kind = C.identity_kind(i)
    if "pi" in i:
        return kind, i["pi"] == seat
    if "lit" in i or "sy" in i:
        return kind, i.get("lit") or i.get("sp", "")
    c = cards.get(i.get("e"))
    return (kind, i.get("ns"), c["z"], c["c"] == seat) if c else (kind, i.get("ns"))


def said(rel: dict[Any, set[str]], seat: int) -> dict[str, Any]:
    """The input of an ask by path, for an answer that names nothing: what stands at each path, with a card
    counted and not named, since a card is another in every game."""
    at: dict[str, list[str]] = collections.defaultdict(list)
    for (tag, v), paths in rel.items():
        what = "a card" if tag == "e" else f"seat {v == seat}" if tag == "p" else f"{tag} {v}"
        for q in paths:
            if not q.endswith(".n"):        # a card's name is as rare as the card
                at[q].append(what)
    return {q: tuple(sorted(v)) for q, v in at.items()}


def screen(positions: list[store.Position]) -> Counts:
    """The counts the screen stands on. For a pick ask, (surface, relation, kind, 0 or 1): the options of a kind
    that hold the relation and those of them that were picked, with `*` for all options of the kind. For an order
    and a number, how often the input's own order or number was the answer, and how often chance would make it so.
    For a yes or a no, (surface, "?" and a path, the asked ability, what stands at the path, the answer)."""
    t: Any = collections.Counter()
    last = Last()
    for pos in positions:
        if "obs" not in pos.ask:
            continue
        ans = (pos.answer or {}).get("ans") or {}
        if not pos.decision or not pos.stood or (pos.answer or {}).get("by") not in ("stock", "model"):
            last.take(pos)
            continue
        ask = pos.ask
        at = (ask["cb"].split("(")[0], ask.get("step", ""))
        rel = relations(pos, last)
        last.take(pos)
        if ask["form"] == "order":
            n = len(ans["picks"])
            key = lambda ref: json.dumps({k: v for k, v in ref.items() if k in encode.REFERENCE and k != "n"}, sort_keys=True)
            given = [key(ask["opts"][i]["id"]) for i in ans["picks"]]
            shown = [[key(p["id"]) for p in item.get("picks") or []] for item in pos.pending]
            about = [key(x) for x in ask.get("about") or [] if isinstance(x, dict)]
            for q, hit, can in (("the options' own order", ans["picks"] == sorted(ans["picks"]), True),
                                ("the last pending order", bool(shown) and shown[-1] == given,
                                 bool(shown) and sorted(shown[-1]) == sorted(given)),
                                ("the order of `about`", about == given, sorted(about) == sorted(given))):
                if n > 1 and can:
                    t[(at, "=" + q, 0)] += 1
                    t[(at, "=" + q, 1)] += hit
                    t[(at, "=" + q, "chance")] += 1 / math.factorial(n)
            continue
        if "num" in ans:
            lo, hi = ask["lo"], ask["hi"]
            for (tag, v), paths in rel.items():
                if tag == "num" and lo <= v <= hi:
                    for q in paths:
                        t[(at, "=" + q, 0)] += 1
                        t[(at, "=" + q, 1)] += v == ans["num"]
                        t[(at, "=" + q, "chance")] += 1 / (hi - lo + 1)
            continue
        if all("lit" in o["id"] for o in ask["opts"]):
            which = (at, ask.get("ak") or ask.get("q"))
            for q, v in said(rel, pos.seat).items():
                for w in (at, ALL):
                    t[(w, "?" + q, which, v, ans["picks"][0] if ans["picks"] else -1)] += 1
            continue
        cards = {c["e"]: c for c in ask["obs"]["ents"] if "e" in c}
        play = pos.task == store.PRIORITY_TASK or ask.get("step") == "source"
        for i, opt in enumerate(ask["opts"]):
            hit = i in ans["picks"]
            kind = kind_of(opt, cards, pos.seat)
            held = set().union(*(rel.get(k, ()) for k in option_names(opt, play)), ())
            for w, x in ((at, kind), (ALL, (at, kind))):
                for q in ("*", *held):
                    t[(w, q, x, 0)] += 1
                    t[(w, q, x, 1)] += hit
    return t


def names_the_pick(t: Counts) -> tuple[list[str], list[str]]:
    """The relations of the screen that name the pick, and those of them that are explained. The options that hold a
    relation are compared with the options of the same kinds that do not, so that what a seat picks whatever is
    shown, such as mana that floats, is a habit and no relation's doing."""
    bad, told = [], []
    by: dict[Any, dict[Any, Any]] = collections.defaultdict(dict)
    for k, v in t.items():
        if k[1] != "*":
            by[k[:2]][k[2:]] = v
    said_already: set[str] = set()
    for (at, q), rows in sorted(by.items(), key=lambda kv: (kv[0][0] == ALL, str(kv[0]))):
        if at == ALL and q in said_already:
            continue
        where = f"{at[0]}{':' + at[1] if at[1] else ''}"
        if q.startswith("="):
            n, hit, chance = rows[(0,)], rows.get((1,), 0), rows[("chance",)] / rows[(0,)]
            if n < SCREEN_MIN or hit / n < SCREEN_NAMES or chance > SCREEN_REST:
                continue
            line = f"{where}: {q[1:]} is the answer in {hit} of {n} asks, and chance gives {chance:.2f}"
        elif q.startswith("?"):
            found = answers_by(rows)
            if found is None:
                continue
            line = f"{where}: '{q[1:]}' says the answer in {found[0]} of {found[1]} asks of abilities answered both ways"
        else:
            n = hit = others = 0
            like = 0.0
            for kind in {r[0] for r in rows}:
                k = rows[(kind, 0)]
                m = t[(at, "*", kind, 0)] - k
                if m >= SCREEN_BASE:
                    n, hit, others = n + k, hit + rows.get((kind, 1), 0), others + m
                    like += k * (t[(at, "*", kind, 1)] - rows.get((kind, 1), 0)) / m
            if n < SCREEN_MIN:
                continue
            share, rest = hit / n, like / n
            if not (share >= SCREEN_NAMES and rest <= SCREEN_REST or share <= 1 - SCREEN_NAMES and rest >= SCREEN_NAMES):
                continue
            line = (f"{where}: '{q}' holds {n} options, {share:.3f} of them picked, and {rest:.3f} is the rate of the "
                    f"{others} like them without it")
        said_already.add(q)
        why = EXPLAINED.get((at[0], at[1], q)) or EXPLAINED.get((at[0], None, q))
        (told if why else bad).append(line + (f" ({why})" if why else ""))
    return bad, told


def answers_by(rows: dict[Any, int]) -> tuple[int, int] | None:
    """Whether what stands at a path says a yes or a no, over the asks of an ability that is answered both ways: each
    ask is guessed by the other asks of its ability that show the same. None where it does not, or where the same
    guess from the ability alone does as well."""
    by: dict[Any, Counts] = collections.defaultdict(collections.Counter)
    alone: dict[Any, Counts] = collections.defaultdict(collections.Counter)
    for (which, v, a), n in rows.items():
        by[(which, v)][a] += n
        alone[which][a] += n
    n = hit = plain = 0
    seen: Counts = collections.Counter()
    for (which, v), c in by.items():
        if len(alone[which]) < 2 or sum(c.values()) < 2:
            continue
        for a, k in c.items():
            n += k
            seen[a] += k
            hit += k * (k - 1 > max((x for b, x in c.items() if b != a), default=0))
            plain += k * (alone[which][a] - 1 > max(x for b, x in alone[which].items() if b != a))
    if n < SCREEN_ASKS or sum(k >= SCREEN_ASKS / 4 for k in seen.values()) < 2:
        return None
    return (hit, n) if hit / n >= SCREEN_NAMES and plain / n <= SCREEN_ALONE else None


# --- line 19: every public fact reaches the input ---------------------------------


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


# --- line 20: a recorded ask is a served ask ----------------------------------------

SURFACE_MIN = 200       # asks of a surface on a side before what it never shows is said to be missing
SURFACE_SHOWN = 20      # asks on the other side that show it
# The seat-games that would show a surface at the other side's rate, before a side that never does is said to miss it.
# A surface's asks stand together in a few games, and the two sides play unlike each other: over 240 games of 12-22 the
# heuristic's seats met chooseSingleEntityForEffect in 83 of 240 and the served network's in 20 of 240.
SURFACE_GAMES = 12
ASK_SHAPE = ("need", "par", "about", "subj", "host", "ak", "face", "abil", "cond", "rep", "trunc")


def _size(n: Any) -> str:
    return "none" if n is None else str(n) if n < 3 else "3 or more"


def ask_features(dec: dict[str, Any]) -> Iterator[str]:
    """What a surface's asks are compared by. An option closed whole after refused answers (`trunc`, `closed_whole`)
    is a trace of a refusal, as `out` is, and a recorded action is never refused: it is not compared."""
    yield f"form {dec['form']}"
    if dec["form"] != "number":
        opts = dec.get("opts", [])
        yield f"min {_size(dec.get('min'))}"
        yield "max " + ("every option" if dec.get("max") == len(opts) and len(opts) > 1 else _size(dec.get("max")))
        zone = {c["e"]: c["z"] for c in (dec.get("obs") or {}).get("ents", [])}
        for o in opts:
            i = o["id"]
            yield f"option {C.identity_kind(i)}" + (f" {i['lit']}" if "lit" in i else "") + (
                f" {i.get('sp', '')}" if "sy" in i else "")
            if i.get("ns") != "stack" and i.get("e") in zone:
                yield f"option's zone {zone[i['e']]}"
            for k in o.get("occ") or {}:
                yield f"option's occ.{k}"
    for k in ASK_SHAPE:
        if dec.get(k) and not (k == "trunc" and dec[k].get("why") == "closed_whole"):
            yield f"field {k}" + (f" ({', '.join(sorted(dec[k]))})" if k == "cond" else "")


def surface_counts(records: Records) -> Counts:
    """(side, surface) -> asks, the same with "in", "seat-games" -> the seat-games that have one, and
    (side, surface, feature) -> asks that show it. An ask counts where the seat
    chose, its play stood and, on a recorded seat, its replay did not fail. (side, surface, "in", "faulted") -> the
    asks that were put to the seat and answered by a fault."""
    t: Counts = collections.Counter()
    side = ["recorded" if p.get("ans") == "stock" else "served" for p in records[0]["players"]]
    out: set[int] = set()
    decs = [r for r in records if r["k"] == "dec"]
    for r in records:
        if r["k"] != "mark":
            continue
        if r["m"] in ("undo", "rollback"):
            out |= {d["s"] for d in decs if d.get("act") == r["act"] and d["p"] == r["p"]}
        elif r["m"] == "redo":
            out |= {d["s"] for d in decs if d.get("call") == r["call"] and d["s"] <= r["s"]}
        elif r["m"] in ("drop", C.REPLAY_FAILED):
            out |= {d["s"] for d in decs if d["p"] == r["p"] and r["from"] <= d["s"] <= r["s"]}
    by = {r["s"]: r["by"] for r in records if r["k"] == "ret"}
    met: set[Any] = set()
    for d in decs:
        if d.get("forced") or d.get("skip") or d["s"] in out or by.get(d["s"]) not in ("stock", "model", "fault"):
            continue
        at = (side[d["p"]], d["cb"].split("(")[0] + (":" + d["step"] if d.get("step") else ""))
        if by[d["s"]] == "fault":
            t[(*at, "in", "faulted")] += 1
            continue
        t[at] += 1
        if (d["p"], at) not in met:
            met.add((d["p"], at))
            t[(*at, "in", "seat-games")] += 1
        for f in set(ask_features(d)):
            t[(*at, f)] += 1
    return t


def surfaces_apart(t: Counts, games: dict[str, int], least: int = SURFACE_MIN, shown: int = SURFACE_SHOWN,
                   open_: list[str] | None = None) -> list[str]:
    """What one side shows and the other never does, where the other had `least` asks of the surface to show it. A
    surface one side never asks is a line where that side has the seat-games to show it (`SURFACE_GAMES`), and
    goes into `open_` where it has not. A surface the other side was asked and answered by faults alone (the network
    had no fit for its task) goes into `open_` too: the ask is there, and its shape is not compared."""
    bad = []
    pair = ("recorded", "served")
    for at in sorted({k[1] for k in t}):
        n = {s: t[(s, at)] for s in pair}
        for a, b in (pair, pair[::-1]):
            if n[a] >= shown and not n[b]:
                of = t[(a, at, "in", "seat-games")]
                expect = of * games.get(b, 0) / max(1, games.get(a, 0))
                line = f"{at}: {n[a]} {a} asks in {of} of {games.get(a, 0)} seat-games and no {b} one in {games.get(b, 0)}"
                faulted = t[(b, at, "in", "faulted")]
                if expect >= SURFACE_GAMES and not faulted:
                    bad.append(line)
                elif open_ is not None:
                    open_.append(line + (f", but {faulted} answered by a fault" if faulted else ""))
            elif n[b] >= least:
                for f in sorted({k[2] for k in t if len(k) == 3 and k[:2] == (a, at)}):
                    x = t[(a, at, f)]
                    if x >= shown and not t[(b, at, f)] and x / n[a] * n[b] >= shown:
                        bad.append(f"{at}: '{f}' in {x} of {n[a]} {a} asks and in none of {n[b]} {b} ones")
    return bad


# --- line 21: every permanent's characteristics --------------------------------------

PERMANENT = {"Artifact", "Battle", "Creature", "Enchantment", "Land", "Planeswalker", "Dungeon", "Plane"}
PT_TYPES = ("Creature", "Vehicle", "Spacecraft")


COLOUR_WORDS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def script_words(part: str) -> dict[str, set[str]]:
    """The types, colours and plain keywords one face's script prints. A keyword with a parameter is left out: the
    engine writes some of those for rules no card prints."""
    line = dict(ln.split(":", 1) for ln in part.splitlines()[::-1] if ":" in ln)
    kw = {ln[2:].strip() for ln in part.splitlines() if ln.startswith("K:") and ":" not in ln[2:]}
    col = {COLOUR_WORDS[x] for x in line["Colors"].strip().split(",") if x in COLOUR_WORDS} if "Colors" in line \
        else set(line.get("ManaCost", "")) & set("WUBRG") if line.get("ManaCost", "").strip() != "no cost" else set()
    return {"ty": set(line.get("Types", "").split()), "col": set() if "Devoid" in kw else col, "kw": kw}


class Faces:
    """The front faces a reader has a row for: the card table's names, with each one's printed types."""

    CARD_TYPES = PERMANENT | {"Instant", "Sorcery", "Kindred"}

    def __init__(self, rows: set[str], types: dict[str, str], backs: set[str],
                 scripts: dict[str, tuple[str, str]] | None = None, tokens: Path | None = None) -> None:
        """`scripts` gives a face's own part of its card's script, and the whole; `tokens` is their folder."""
        self.rows, self.types, self.backs = rows, types, backs
        self.scripts, self.tokens = scripts or {}, tokens
        self._tokens: dict[str, list[str]] | None = None

    def script(self, name: str) -> str:
        """The whole script of the card a face belongs to, or of a split card's first half."""
        return self.scripts.get(name, self.scripts.get(name.split(" // ")[0], ("", "")))[1]

    def printed(self, name: str, token: bool) -> dict[str, list[set[str]]]:
        """The types, the colours and the plain keywords a script prints under a name, each in every way it is
        printed: tokens share names. A split card's are both halves'."""
        parts = [[self.scripts[x][0]] for x in ([name] if name in self.scripts else name.split(" // ")) if x in self.scripts]
        if not parts and token:
            parts = [self._token_scripts().get(name, [])]
        out: dict[str, list[set[str]]] = {}
        for ways in itertools.product(*parts) if parts else ():
            got = [script_words(x) for x in ways]
            for k in ("ty", "col", "kw"):
                words = set().union(*(g[k] for g in got))
                if words:
                    out.setdefault(k, []).append(words)
        return out

    def _token_scripts(self) -> dict[str, list[str]]:
        if self._tokens is None:
            self._tokens = {}
            for path in sorted(self.tokens.glob("*.txt")) if self.tokens else ():
                text = path.read_text(encoding="utf-8", errors="replace")
                self._tokens.setdefault(text.split("Name:", 1)[-1].split("\n", 1)[0].strip(), []).append(text)
        return self._tokens

    @classmethod
    def load(cls, stem: str) -> "Faces":
        from anvil.encoder.cardtext import _scan_files, normalize, parse_faces
        from anvil.pool import CARDSFOLDER
        rows = set(json.loads(Path(f"{stem}.json").read_text())["names"])
        files = _scan_files()
        types: dict[str, str] = {}
        backs: set[str] = set()
        scripts: dict[str, tuple[str, str]] = {}
        for name in rows:
            path = files.get(normalize(name.split(" // ")[0]))
            if path is None:
                continue
            text = Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            front, *rest = parse_faces(text)
            for face, part in zip((front, *rest), text.split("\nALTERNATE\n")):
                scripts[face["name"]] = (part, text)
            types[front["name"]] = types[name] = front.get("types", "")
            backs |= {f["name"] for f in rest}
        return cls(rows, types, backs - set(types), scripts, CARDSFOLDER.parent / "tokenscripts")

    def why_not(self, name: str, pt: bool) -> str | None:
        """Why a permanent of this name, with no `ty`, does not say what it is; None where its row says it."""
        front = name if name in self.rows else name.split(" // ")[0]
        if name in self.backs:
            return "a back face"
        if front not in self.rows:
            return "a name with no row"
        types = self.types.get(front)
        if types is None:
            return None                     # a row whose script this checkout does not have: nothing to hold it to
        if not PERMANENT & set(types.split()):
            return "a front face that is no permanent"
        if pt and not any(x in types for x in PT_TYPES):
            return "a power and toughness on a front face that has none"
        if not pt and "Creature" in types.split():
            return "no power and toughness on a creature's front face"
        return None


def characteristics(records: Records, faces: Faces) -> tuple[list[tuple[str, str]], Counts]:
    """Line 21 on one game: a problem's kind and where, for each permanent of each observation."""
    bad: list[tuple[str, str]] = []
    n: Counts = collections.Counter()
    first: dict[int, str] = {}
    for r in records:
        if r["k"] != "dec" or not r.get("obs"):
            continue
        for c in r["obs"]["ents"]:
            own = first.setdefault(c["e"], c.get("n", ""))
            if c["z"] != "battlefield":
                continue
            n["permanents"] += 1
            where = f"ask {r['s']}: {c.get('n')!r} ({c['e']})"
            if "ty" in c:
                n["with words of its own"] += 1
                if not {"col", "kw"} <= set(c):
                    bad.append(("types with no colours or no keywords", where))
            elif c.get("fd"):
                bad.append(("a face-down card with no characteristics", where))
            elif c.get("tok"):
                bad.append(("a token with no characteristics", where))
            else:
                n["on its name's row"] += 1
                why = faces.why_not(c.get("n", ""), "pt" in c)
                if why is None and own != c.get("n") and own in faces.rows and c.get("n") not in own:
                    why = "a copy"          # it was another card, and no row says what the copying changed
                if why:
                    bad.append((why, where))
    return bad, n


# --- the writer, against the frame's other sources ---------------------------------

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
                for d in here.values():
                    d.pop(e, None)
                for linked in here["link"].values():
                    linked.discard(e)
                # a card that goes from exile to exile was on its way elsewhere, and what replaced that move exiled it
                if (f.get("to") or {}).get("z") == "exile" and (f.get("from") or {}).get("z") != "exile" and e is not None:
                    exiled.append((e, act))
            elif kind == "CardDamaged" and f.get("type") == "Normal":
                here["dmg"][e] = here["dmg"].get(e, 0) + f["amount"]
            elif kind == "CardRegenerated":
                for c in f["cards"]:
                    here["dmg"].pop(c.get("e"), None)       # regeneration removes the damage
            elif kind in ("CardCounters", "CountersDirect"):
                here["cnt"].setdefault(e, {})[f["type"]] = f["newValue"] if "newValue" in f else f["new"]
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


# --- the run ---------------------------------------------------------------------------


class Found:
    """What one line found over the games read."""

    def __init__(self) -> None:
        self.bad: Counts = collections.Counter()
        self.where: dict[str, str] = {}
        self.counts: Counts = collections.Counter()
        self.table: Counts = collections.Counter()

    def note(self, kind: str, where: str) -> None:
        self.bad[kind] += 1
        self.where.setdefault(kind, where)

    def add(self, o: "Found") -> None:
        self.bad.update(o.bad)
        self.counts.update(o.counts)
        self.table.update(o.table)
        for k, v in o.where.items():
            self.where.setdefault(k, v)


def read_game(records: Records, where: str, lines: set[str], tables: encode.Tables | None,
              faces: Faces | None, every: int = 40) -> dict[str, Found]:
    out = {ln: Found() for ln in lines}
    seats = range(len(records[0]["players"]))
    if "answers" in lines:
        assert tables is not None
        f = out["answers"]
        for s in seats:
            bad, n = answer_mutations(records, s, tables)
            f.counts.update(n)
            for b in bad:
                f.note(re.sub(r"\d+", "#", b), f"{where} seat {s}: {b}")
            f.table.update(screen(store.read_seat(store.Frame("", "", 0, records), s).positions))
    if "facts" in lines:
        assert tables is not None
        f = out["facts"]
        bad, tried, places = public_facts(records, tables, every)
        f.table.update(tried)
        f.counts.update(places)
        for b in bad:
            f.note(re.sub(r"\d+", "#", b), f"{where}: {b}")
    if "surfaces" in lines:
        out["surfaces"].table.update(surface_counts(records))
        for p in records[0]["players"]:
            out["surfaces"].counts["recorded" if p.get("ans") == "stock" else "served"] += 1
    if "words" in lines:
        assert faces is not None
        f = out["words"]
        found, n = characteristics(records, faces)
        f.counts.update(n)
        for kind, b in found:
            f.note(kind, f"{where}: {b}")
    if "writer" in lines:
        f = out["writer"]
        found, n = writer_facts(records, faces)
        f.table.update(n)
        for kind, b in found:
            f.note(kind, f"{where}: {b}")
    return out


def verdicts(found: dict[str, Found]) -> tuple[dict[str, list[str]], list[str]]:
    """Each line's failures, and the lines that had nothing to read."""
    out: dict[str, list[str]] = {}
    empty = []
    for ln, f in found.items():
        out[ln] = writer_misses(f) if ln == "writer" else [
            f"{n:7}  {k}   first: {f.where[k]}" for k, n in f.bad.most_common()]
        if ln == "answers":
            out[ln] += names_the_pick(f.table)[0]
        if ln == "facts":
            out[ln] += [f"{x} was never changed" for x in sorted(
                {*card_changes(2, 0), *PLAYER_CHANGES, *GLOB_CHANGES, *STACK_CHANGES} - set(f.table))] if f.table else []
        if ln == "surfaces":
            if not (f.counts["recorded"] and f.counts["served"]):
                empty.append(ln)
                continue
            out[ln] += surfaces_apart(f.table, dict(f.counts))
        if not f.table and not f.counts:
            empty.append(ln)
    return out, empty


# --- the lines tried on what they must catch ------------------------------------------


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


_STATE: dict[str, Any] = {}


def _begin(a: argparse.Namespace) -> None:
    lines = set(a.only.split(","))
    _STATE.update(lines=lines, every=a.every,
                  tables=encode.Tables.load(a.cards, a.abilities) if a.self_test or lines & {"answers", "facts"} else None,
                  faces=Faces.load(a.cards) if a.self_test or lines & {"words", "writer"} else None)


def _read(job: tuple[Path, dict[str, Any], bool]) -> tuple[dict[str, Found] | None, dict[str, Found], str | None]:
    """The lines of one game, what the self-test finds in it where the job asks for that, and why the game did not
    read, where it did not."""
    idx, row, weaken = job
    where = f"{idx.parent.parent.parent.name}/{idx.parent.name} g{row['g']}"
    try:
        records = F.frame_at(idx, row)
        found = read_game(records, where, _STATE["lines"], _STATE["tables"], _STATE["faces"], _STATE["every"])
        return found, self_test_game(records, where, _STATE["tables"], _STATE["faces"]) if weaken else {}, None
    except Exception as e:  # noqa: BLE001 - one bad game is a fault of that game, and the runs are read on
        return None, {}, f"{where}: {type(e).__name__}: {str(e)[:200]}"


def main() -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("runs", type=Path, nargs="*")
    ap.add_argument("--only", default=",".join(LINES), help="the lines to read, by name")
    ap.add_argument("--games", type=int, default=0, help="the first games of each run")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--every", type=int, default=40, help="facts: one ask in this many of each seat")
    ap.add_argument("--cards", default=F.CARDS, help="the card table of the runs' pool")
    ap.add_argument("--abilities", default=F.ABILITIES)
    ap.add_argument("--engine-source", type=Path, help="a checkout of the fork: hold the engine's list to it")
    ap.add_argument("--self-test", action="store_true",
                    help="weaken the writer and the reader on the first games of each run, and fail the command "
                         "where a line passes one of them")
    ap.add_argument("--self-test-games", type=int, default=8, help="the games of each run the self-test reads")
    a = ap.parse_args()
    if set(a.only.split(",")) - set(LINES):
        ap.error(f"the lines are {', '.join(LINES)}")
    failed = False
    if a.engine_source:
        have = (C.HERE / "engine_view_state.txt").read_text().split()
        now = engine_view_state(a.engine_source)
        for x in sorted(set(now) ^ set(have)):
            print(f"the engine's list: {x} is {'new' if x in now else 'gone'} in {a.engine_source}")
            failed = True
        print(f"the engine's list holds {len(now)} names; "
              f"{sum(str((v or {}).get('not', '')).startswith('gap') for part in facts_table().values() for v in part.values() if isinstance(v, dict))} "
              "public facts reach no field (contract/public_facts.yaml)")
    if not a.runs:
        return 1 if failed else 0 if a.engine_source else 3
    jobs = [(*j, a.self_test and i < a.self_test_games) for run in a.runs
            for i, j in enumerate(itertools.islice(F.rows(run), a.games or None))]
    found = {ln: Found() for ln in a.only.split(",")}
    weak: dict[str, Found] = {}
    unread = []
    if a.jobs <= 1:
        _begin(a)
        results: Any = map(_read, jobs)
    else:
        pool = multiprocessing.get_context("spawn").Pool(a.jobs, _begin, (a,))
        results = pool.imap(_read, jobs)
    for one, tested, why in results:
        if why is not None:
            unread.append(why)
        for ln, f in (one or {}).items():
            found[ln].add(f)
        for name, f in tested.items():
            weak.setdefault(name, Found()).add(f)
    out, empty = verdicts(found)
    print(f"{len(jobs)} games" + (f", {len(unread)} of them NOT READ" if unread else ""))
    for x in unread:
        print("    not read:", x)
    if a.self_test:
        lines = self_test_lines(weak)
        for ln, ok in lines:
            print("self-test:", ln[:300])
        held = sum(ok for _, ok in lines)
        print(f"self-test: {held} of {len(lines)} hold" + ("" if lines else ": IT DID NOT RUN"))
        failed = failed or not lines or held < len(lines)
    for ln, f in found.items():
        print(f"{ln}: " + ("NOTHING TO READ" if ln in empty else "FAILS" if out[ln] else "holds")
              + f"; {dict(f.counts) if f.counts else sum(f.table.values())}")
        for x in out[ln]:
            print("   ", x)
        if ln == "answers":
            for x in names_the_pick(f.table)[1]:
                print("    explained:", x)
        if ln == "surfaces" and ln not in empty:
            unsettled: list[str] = []
            surfaces_apart(f.table, dict(f.counts), open_=unsettled)
            for x in unsettled:
                print("    not settled:", x)
    return 1 if failed or unread or any(out.values()) else 3 if empty else 0


if __name__ == "__main__":
    raise SystemExit(main())
