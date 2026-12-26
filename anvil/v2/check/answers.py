"""Line 18 of the bar: no ask shows its own answer."""

from __future__ import annotations

import collections
import itertools
import json
import math
import random
from typing import Any

from anvil.v2 import contract as C
from anvil.v2 import encode, store
from anvil.v2.check.found import Counts, Records

# A relation that names the pick and is no leak: (callback, step or None, the relation) and why.
EXPLAINED = {
    ("chooseStartingPlayer", None, "event FlipCoin.flipper"):
        "the heuristic that won the flip always plays first, and the flip is public",
    **{("confirmReplacementEffect", None, "?" + at):
       "the heuristic lets its commander go to a hand and no other zone, and what moves it is public"
       for at in ("event SpellResolved.spell", "event SpellResolved.spell.ak", "event SpellAbilityCast.sa",
                  "event SpellAbilityCast.sa.ak", "event SpellAbilityCast.nodes[]", "event SpellAbilityCast.nodes[].ak",
                  "stack top.nodes[]", "stack top.nodes[].ak")},
    ("chooseSingleStaticAbility", None, "pending chooseSingleStaticAbility:"):
        "of cost reductions that wait on each other the heuristic takes the first listed, each time it is asked",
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
