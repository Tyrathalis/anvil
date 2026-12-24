"""The bar's lines 18 to 21 of interface version 7, read from real frames.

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
  the subject attacks, a target of a stack entry, a number on the stack) is
  counted with whether that option was picked. A relation that all but names
  the pick over the run fails, unless `EXPLAINED` gives its reason. The
  mutation finds a leak the reader makes and the screen one the writer makes.
- **facts** (line 19): every public field of a card, a player, the stack and
  the turn, changed alone or added where it is absent, must change the encoded
  input. `contract/public_facts.yaml` says which of the engine's public state
  each field carries and names what no field does; `--engine-source` holds
  that list to a checkout of the fork.
- **surfaces** (line 20): the asks of the recorded seats and of the served
  seats are compared by surface, a callback with its step. A surface, a form,
  a kind of option, a zone, a field of the ask or a shape of its limits that
  one side shows and the other never does fails, where the other side had
  enough asks to show it. A recorded ask counts where its play was replayed
  and the replay ended alike, or where no replay was owed.
- **words** (line 21): every permanent's characteristics can be recovered. A
  permanent with no `ty` stands on its name's row, so it must be no token and
  no copy, its name must have a row and be a card's front face, that face must
  be a permanent, and it must have a power and toughness where the face is a
  creature and at no other time.

    uv run python scripts/v2_bar_check.py <run> [<run> ...] [--games N] [--jobs N] [--only answers,facts]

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

LINES = ("answers", "facts", "surfaces", "words")
Records = list[dict[str, Any]]
Counts = collections.Counter[Any]

# --- line 18: no ask shows its own answer --------------------------------------

# A relation that names the pick and is no leak: (callback, step or None, the relation) and why.
EXPLAINED = {
    ("chooseStartingPlayer", None, "event FlipCoin.flipper"):
        "the heuristic that won the flip always plays first, and the flip is public",
}
SCREEN_MIN = 20         # options that hold a relation, and options that do not, before the screen judges it
SCREEN_NAMES = 0.98     # the share of the holding options that were picked, from which a relation names the pick
SCREEN_REST = 0.5       # and the share of the others at most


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


def option_names(opt: dict[str, Any]) -> list[Any]:
    i = opt["id"]
    if "ak" in i:
        return [("ak", i["ak"])]            # a mode or a play: its host is every option's alike
    return [(tag, i[k]) for k, tag in (("e", "e"), ("pi", "p"), ("num", "num"), ("sy", "sy")) if k in i]


CARD_AS = {"att": "e", "blk": "e", "goad": "p", "attp": "p", "prot": "p"}          # card fields that name a thing by a bare number


def relations(pos: store.Position) -> dict[Any, set[str]]:
    """What the seat's input says of each thing it names: the paths that name it."""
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
            if k in ("tap", "sick", "atk", "blk", "fd", "st", "goad", "link", "cho") and e is not None:
                rel[("e", e)].add(f"has {k}")
    for i, s in enumerate(ask["obs"].get("stack", [])):
        add({k: v for k, v in s.items() if k not in ("e", "ak", "c", "face")}, "", "stack top" if i == 0 else "stack")
    for item in pos.pending:
        for pick in item.get("picks") or []:
            add(pick["id"], "", f"pending {item['cb'].split('(')[0]}:{item.get('step', '')}")
        if "num" in item:
            rel[("num", item["num"])].add(f"pending {item['cb'].split('(')[0]}:{item.get('step', '')}.num")
    for ev in pos.history[-3:]:
        add(ev.get("f") or {}, "", f"event {ev['kind']}")
    return rel


def screen(positions: list[store.Position]) -> Counts:
    """The counts the screen stands on. For a pick ask, (surface, relation, 0 or 1): the options that hold the
    relation and those of them that were picked, with `*` for all options. For an order and a number, how often
    the input's own order or number was the answer, and how often chance would make it so."""
    t: Any = collections.Counter()
    for pos in positions:
        ans = (pos.answer or {}).get("ans") or {}
        if not pos.decision or not pos.stood or "obs" not in pos.ask or (pos.answer or {}).get("by") not in (
                "stock", "model"):
            continue
        ask = pos.ask
        at = (ask["cb"].split("(")[0], ask.get("step", ""))
        if pos.task == store.PRIORITY_TASK:
            continue                        # every play of a turn is a free choice over what the board shows
        if ask["form"] == "order":
            n = len(ans["picks"])
            shown = [[json.dumps(p["id"], sort_keys=True) for p in item.get("picks") or []] for item in pos.pending]
            given = [json.dumps(ask["opts"][i]["id"], sort_keys=True) for i in ans["picks"]]
            for q, hit, can in (("the options' own order", ans["picks"] == sorted(ans["picks"]), True),
                                ("the last pending order", bool(shown) and shown[-1] == given,
                                 bool(shown) and sorted(shown[-1]) == sorted(given))):
                if n > 1 and can:
                    t[(at, "=" + q, 0)] += 1
                    t[(at, "=" + q, 1)] += hit
                    t[(at, "=" + q, "chance")] += 1 / math.factorial(n)
            continue
        rel = relations(pos)
        if "num" in ans:
            lo, hi = ask["lo"], ask["hi"]
            for (tag, v), paths in rel.items():
                if tag == "num" and lo <= v <= hi:
                    for q in paths:
                        t[(at, "=" + q, 0)] += 1
                        t[(at, "=" + q, 1)] += v == ans["num"]
                        t[(at, "=" + q, "chance")] += 1 / (hi - lo + 1)
            continue
        for i, opt in enumerate(ask["opts"]):
            hit = i in ans["picks"]
            t[(at, "*", 0)] += 1
            t[(at, "*", 1)] += hit
            for q in set().union(*(rel.get(k, ()) for k in option_names(opt)), ()):
                t[(at, q, 0)] += 1
                t[(at, q, 1)] += hit
    return t


def names_the_pick(t: Counts) -> tuple[list[str], list[str]]:
    """The relations of the screen that name the pick, and those of them that are explained."""
    bad, told = [], []
    for at, q in sorted({k[:2] for k in t}, key=str):
        n, hit = t[(at, q, 0)], t[(at, q, 1)]
        if q == "*" or n < SCREEN_MIN:
            continue
        where = f"{at[0]}{':' + at[1] if at[1] else ''}"
        if q.startswith("="):
            chance = t[(at, q, "chance")] / n
            if hit / n < SCREEN_NAMES or chance > SCREEN_REST:
                continue
            line = f"{where}: {q[1:]} is the answer in {hit} of {n} asks, and chance gives {chance:.2f}"
        else:
            m = t[(at, "*", 0)] - n
            rest = (t[(at, "*", 1)] - hit) / m if m else 0.0
            share = hit / n
            if m < SCREEN_MIN or not (share >= SCREEN_NAMES and rest <= SCREEN_REST
                                      or share <= 1 - SCREEN_NAMES and rest >= SCREEN_NAMES):
                continue
            line = f"{where}: '{q}' holds {n} options, {share:.3f} of them picked, and {rest:.3f} of the {m} others"
        why = EXPLAINED.get((at[0], at[1], q)) or EXPLAINED.get((at[0], None, q))
        (told if why else bad).append(line + (f" ({why})" if why else ""))
    return bad, told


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
    "player.manar": lambda v: (v or []) + [{"m": "G", "n": 1, "r": "Spell.Creature"}],
}
GLOB_CHANGES: dict[str, Callable[[Any], Any]] = {
    "glob.turn": lambda v: v + 1, "glob.ph": lambda v: "END_OF_TURN" if v != "END_OF_TURN" else "MAIN1",
    "glob.ap": lambda v: 1 - v if v in (0, 1) else 0, "glob.mono": lambda v: 1 if v == 0 else 0,
    "glob.init": lambda v: 1 if v == 0 else 0, "glob.first": lambda v: 1 if v == 0 else 0, "glob.xt": _flag,
    "glob.day": lambda v: "night" if v == "day" else "day",
}


def _node(change: Callable[[dict[str, Any]], Any]) -> Callable[[Any], Any]:
    def make(v: Any) -> Any:
        nodes = copy.deepcopy(v) or [{"ak": "0" * 16}]
        change(nodes[0])
        return nodes
    return make


STACK_CHANGES: dict[str, Callable[[Any], Any]] = {
    "stack.c": lambda v: 1 - v if v in (0, 1) else 0,
    "stack.ak": lambda v: "1" * 16, "stack.face": lambda v: "Another Face",
    "stack.x": lambda v: 0 if v is None else v + 1, "stack.paid": _count("paid", "R"),
    "stack.occ": lambda v: {**(v or {}), "opt": [*(v or {}).get("opt", []), "Multikicker"]},
    "stack.nodes (key)": _node(lambda n: n.update(ak="1" * 16)),
    "stack.nodes (a target)": _node(lambda n: n.update(tgt=[*n.get("tgt", []), {"pi": 1}])),
    "stack.nodes (a share)": _node(lambda n: n.update(tgt=n.get("tgt") or [{"pi": 1}], div=[
        x + 1 for x in n.get("div") or [0] * len(n.get("tgt") or [1])])),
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


def public_facts(records: Records, tables: encode.Tables, every: int = 40) -> tuple[list[str], Counts]:
    """Line 19 on one game: at every `every`-th ask of each seat, each fact changed alone. The changed cards are
    one of the seat's and one of another's that the seat sees, and one it does not know where the field is public."""
    bad: list[str] = []
    tried: Counts = collections.Counter()
    seats = len(records[0]["players"])
    for seat in range(seats):
        reader = store.SeatReader(records[0], seat)
        enc = encode.Encoder(tables)
        n = 0
        for r in records[1:]:
            if r["k"] == "end":
                break
            if r["k"] == "dec" and r["p"] == seat and r.get("obs"):
                n += 1
                if n % every == 1 or every == 1:
                    state = copy.deepcopy(reader)
                    for fact, where, moved in _facts_at(r, seat, seats, state, enc):
                        tried[fact] += 1
                        if not moved:
                            bad.append(f"ask {r['s']}: {fact} of {where} changed and seat {seat}'s input did not")
            reader.take(r)
    return bad, tried


def _facts_at(dec: dict[str, Any], seat: int, seats: int, reader: store.SeatReader,
              enc: encode.Encoder) -> Iterator[tuple[str, str, bool]]:
    def read(d: dict[str, Any]) -> Any:
        pos = copy.deepcopy(reader).take(d)
        assert pos is not None
        try:
            return encode.network_input(enc.encode(pos))
        except encode.OverLimit as e:
            return str(e)

    base = read(dec)
    ents = dec["obs"]["ents"]
    field_ = [i for i, c in enumerate(ents) if c["z"] == "battlefield"]
    picked: list[tuple[int, str, bool]] = []
    for what, ok in (("the seat's own card", lambda c: C.sees(c, seat) and c["c"] == seat),
                     ("another seat's card", lambda c: C.sees(c, seat) and c["c"] != seat),
                     ("a card the seat does not know", lambda c: not C.sees(c, seat))):
        i = next((i for i in field_ if ok(ents[i])), None)
        if i is not None:
            picked.append((i, what, C.sees(ents[i], seat)))

    def changed(change: Callable[[dict[str, Any]], None]) -> bool:
        d = copy.deepcopy(dec)
        change(d["obs"])
        return read(d) != base

    for i, what, seen in picked:
        other = next((c["e"] for j, c in enumerate(ents) if j != i and C.sees(c, seat)), None)
        if other is None:
            continue
        for fact, make in card_changes(seats, other).items():
            key = fact.split(" ")[0].split(".")[1]
            if not seen and (key in C.CARD_KNOWN or "door" in fact or key == "fd"):
                continue
            if key == "fd" or key == "z" and not seen:
                continue            # turning a card face down changes who knows it: `swap` and `public_changes` read it

            def put(obs: dict[str, Any], i: int = i, key: str = key, make: Any = make) -> None:
                _put(obs["ents"][i], key, make(obs["ents"][i].get(key)))
            yield fact, what, changed(put)
    for p in range(seats):
        for fact, make in PLAYER_CHANGES.items():
            key = fact.split(" ")[0].split(".")[1]

            def put_p(obs: dict[str, Any], p: int = p, key: str = key, make: Any = make) -> None:
                _put(obs["players"][p], key, make(obs["players"][p].get(key)))
            yield fact, f"seat {p}", changed(put_p)
    for fact, make in GLOB_CHANGES.items():
        key = fact.split(" ")[0].split(".")[1]

        def put_g(obs: dict[str, Any], key: str = key, make: Any = make) -> None:
            _put(obs["glob"], key, make(obs["glob"].get(key)))
        yield fact, "the turn", changed(put_g)
    if dec["obs"].get("stack"):
        for fact, make in STACK_CHANGES.items():
            key = fact.split(" ")[0].split(".")[1]

            def put_s(obs: dict[str, Any], key: str = key, make: Any = make) -> None:
                _put(obs["stack"][0], key, make(obs["stack"][0].get(key)))
            yield fact, "the stack's top", changed(put_s)
    face_down = next((i for i in field_ if C.sees(ents[i], seat) and not ents[i].get("fd")), None)
    if face_down is not None:
        yield "card.fd", "a card", changed(lambda obs: obs["ents"][face_down].update(fd=1))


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
ASK_SHAPE = ("need", "par", "about", "subj", "host", "ak", "face", "abil", "cond", "rep", "trunc")


def _size(n: Any) -> str:
    return "none" if n is None else str(n) if n < 3 else "3 or more"


def ask_features(dec: dict[str, Any]) -> Iterator[str]:
    """What a surface's asks are compared by."""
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
        if dec.get(k):
            yield f"field {k}" + (f" ({', '.join(sorted(dec[k]))})" if k == "cond" else "")


def surface_counts(records: Records) -> Counts:
    """(side, surface) -> asks, and (side, surface, feature) -> asks that show it. An ask counts where the seat
    chose, its play stood and, on a recorded seat, its replay did not fail."""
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
    for d in decs:
        if d.get("forced") or d.get("skip") or d["s"] in out or by.get(d["s"]) not in ("stock", "model"):
            continue
        at = (side[d["p"]], d["cb"].split("(")[0] + (":" + d["step"] if d.get("step") else ""))
        t[at] += 1
        for f in set(ask_features(d)):
            t[(*at, f)] += 1
    return t


def surfaces_apart(t: Counts, games: dict[str, int], least: int = SURFACE_MIN, shown: int = SURFACE_SHOWN) -> list[str]:
    """What one side shows and the other never does, where the other had `least` asks of the surface to show it. A
    surface one side never asks is a line where the two sides' seat-games are of a size."""
    bad = []
    pair = ("recorded", "served")
    for at in sorted({k[1] for k in t}):
        n = {s: t[(s, at)] for s in pair}
        for a, b in (pair, pair[::-1]):
            if n[a] >= shown and not n[b]:
                expect = n[a] * games.get(b, 0) / max(1, games.get(a, 0))
                if expect >= shown:
                    bad.append(f"{at}: {n[a]} {a} asks and no {b} one")
            elif n[b] >= least:
                for f in sorted({k[2] for k in t if len(k) == 3 and k[:2] == (a, at)}):
                    x = t[(a, at, f)]
                    if x >= shown and not t[(b, at, f)] and x / n[a] * n[b] >= shown:
                        bad.append(f"{at}: '{f}' in {x} of {n[a]} {a} asks and in none of {n[b]} {b} ones")
    return bad


# --- line 21: every permanent's characteristics --------------------------------------

PERMANENT = {"Artifact", "Battle", "Creature", "Enchantment", "Land", "Planeswalker", "Dungeon", "Plane"}
PT_TYPES = ("Creature", "Vehicle", "Spacecraft")


class Faces:
    """The front faces a reader has a row for: the card table's names, with each one's printed types."""

    def __init__(self, rows: set[str], types: dict[str, str], backs: set[str]) -> None:
        self.rows, self.types, self.backs = rows, types, backs

    @classmethod
    def load(cls, stem: str) -> "Faces":
        from anvil.encoder.cardtext import _scan_files, normalize, parse_faces
        rows = set(json.loads(Path(f"{stem}.json").read_text())["names"])
        files = _scan_files()
        types: dict[str, str] = {}
        backs: set[str] = set()
        for name in rows:
            path = files.get(normalize(name.split(" // ")[0]))
            if path is None:
                continue
            front, *rest = parse_faces(Path(path).read_text(encoding="utf-8", errors="replace"))
            types[front["name"]] = types[name] = front.get("types", "")
            backs |= {f["name"] for f in rest}
        return cls(rows, types, backs - set(types))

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
        bad, tried = public_facts(records, tables, every)
        f.table.update(tried)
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
    return out


def verdicts(found: dict[str, Found]) -> tuple[dict[str, list[str]], list[str]]:
    """Each line's failures, and the lines that had nothing to read."""
    out: dict[str, list[str]] = {}
    empty = []
    for ln, f in found.items():
        out[ln] = [f"{n:7}  {k}   first: {f.where[k]}" for k, n in f.bad.most_common()]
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


_STATE: dict[str, Any] = {}


def _begin(a: argparse.Namespace) -> None:
    lines = set(a.only.split(","))
    _STATE.update(lines=lines, every=a.every,
                  tables=encode.Tables.load(a.cards, a.abilities) if lines & {"answers", "facts"} else None,
                  faces=Faces.load(a.cards) if "words" in lines else None)


def _read(job: tuple[Path, dict[str, Any]]) -> dict[str, Found]:
    idx, row = job
    return read_game(F.frame_at(idx, row), f"{idx.parent.name} g{row['g']}", _STATE["lines"], _STATE["tables"],
                     _STATE["faces"], _STATE["every"])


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
    jobs = [j for run in a.runs for j in itertools.islice(F.rows(run), a.games or None)]
    found = {ln: Found() for ln in a.only.split(",")}
    if a.jobs <= 1:
        _begin(a)
        results: Any = map(_read, jobs)
    else:
        pool = multiprocessing.get_context("spawn").Pool(a.jobs, _begin, (a,))
        results = pool.imap(_read, jobs)
    for one in results:
        for ln, f in one.items():
            found[ln].add(f)
    out, empty = verdicts(found)
    print(f"{len(jobs)} games")
    for ln, f in found.items():
        print(f"{ln}: " + ("NOTHING TO READ" if ln in empty else "FAILS" if out[ln] else "holds")
              + f"; {dict(f.counts) if f.counts else sum(f.table.values())}")
        for x in out[ln]:
            print("   ", x)
        if ln == "answers":
            for x in names_the_pick(f.table)[1]:
                print("    explained:", x)
    return 1 if failed or any(out.values()) else 3 if empty else 0


if __name__ == "__main__":
    raise SystemExit(main())
