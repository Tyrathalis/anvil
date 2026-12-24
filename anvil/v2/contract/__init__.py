"""The v2 interface freeze: what the fork, the network and the store build against.

ADR-0144, point 1. The prose is docs/design/v2-contracts.md; these files are its
executable form, and docs/design/v2-interface.md says what each fixes:

- `wire.proto`: the bridge's wire schema, an envelope around store records.
- `store.schema.json`: a game frame's records, schema version 7.
- `callbacks.yaml`: every engine callback and cost part, with its pick form and task.
- `events.yaml`: the event kinds, the engine's and the ones the fork adds.
- `engine_*.txt`: the engine's own lists at the pin (scripts/v2_engine_callbacks.py).
- `fixtures/`: a hand-written frame every reader and writer can be tested on.

This module is the reference reading of those files: an option's identity, what
makes an ask and an answer well formed, and what a seat may see of a frame. A
v2 reader takes these functions and does not write its own. The module holds
no game vocabulary; names of callbacks, tasks, zones and events are data.
"""

from __future__ import annotations

import collections
import hashlib
import json
import math
import random
from functools import cache
from pathlib import Path
from typing import Any, Iterable

INTERFACE_VERSION = 7
STORE_SCHEMA = 7
HERE = Path(__file__).resolve().parent

# The ability key the fork writes for every ability of a face-down card a seat may not know (V2Frame.akField,
# AbilityKey.key of "H:\nFaceDown"); the card's own key stands beside it in `face` (interface version 6, point 4).
FACE_DOWN_KEY = "e50e6979a92c2c49"

FORMS = ("one", "yes_no", "set", "order", "number")
YES_NO = [{"lit": "no"}, {"lit": "yes"}]
# The literals an ask may offer unless its catalogue row names its own (`lits`).
LITERALS = ("pass", "none", "yes", "no")


@cache
def catalogue() -> dict[str, Any]:
    import yaml

    return yaml.safe_load((HERE / "callbacks.yaml").read_text())


@cache
def events() -> dict[str, Any]:
    import yaml

    return yaml.safe_load((HERE / "events.yaml").read_text())


@cache
def store_schema() -> dict[str, Any]:
    return json.loads((HERE / "store.schema.json").read_text())


def catalogue_sha256() -> str:
    return hashlib.sha256((HERE / "callbacks.yaml").read_bytes()).hexdigest()


def engine_list(name: str) -> list[str]:
    """The lines of one of the engine's lists at the pin, comments dropped."""
    lines = (HERE / f"engine_{name}.txt").read_text().splitlines()
    return [ln for ln in lines if ln and not ln.startswith("#")]


# --- identity ---------------------------------------------------------------


def identity_kind(ident: dict[str, Any]) -> str:
    if "ak" in ident:
        return "ability"
    if "e" in ident:
        return "entity"
    for field, kind in (("pi", "player"), ("num", "number"), ("sy", "symbol"), ("lit", "literal")):
        if field in ident:
            return kind
    raise ValueError(f"not an identity: {ident!r}")


def identity_key(ident: dict[str, Any]) -> tuple:
    """A hashable form of an identity. Two options are the same option exactly
    when their keys are equal; a label never takes part (contracts 4.5)."""
    kind = identity_kind(ident)
    if kind == "ability":
        # A face-down card's abilities share the face-down key; the seat that is asked knows the face (point 4).
        return (kind, ident.get("e"), ident["ak"], (ident.get("face") or {}).get("ak"))
    if kind == "entity":
        # A stack entry is named by its place beside its host: two entries of one host are two options.
        return (kind, ident["e"], ident.get("ns"), ident.get("at"))
    if kind == "symbol":
        return (kind, ident["sp"], ident["sy"])
    field = {"player": "pi", "number": "num", "literal": "lit"}[kind]
    return (kind, ident[field])


def option_key(opt: dict[str, Any]) -> tuple:
    """What one option of an ask is: its identity and, where two options share
    one, what the engine holds that tells them apart (`occ`). The label never
    takes part, and the frame holds no engine object id."""
    occ = opt.get("occ") or {}
    return (identity_key(opt["id"]), json.dumps(occ, sort_keys=True, separators=(",", ":")))


def option_index(dec: dict[str, Any], ident: dict[str, Any],
                 occ: dict[str, Any] | None = None) -> int:
    """The place of an option in an ask, by identity and occurrence. A row
    that gives a label and no identity is refused here, by every v2 reader."""
    key = option_key({"id": ident, "occ": occ})
    hits = [i for i, o in enumerate(dec["opts"]) if option_key(o) == key]
    if len(hits) != 1:
        raise KeyError(f"option {key!r} is in {len(hits)} options of ask {dec.get('s')}")
    return hits[0]


# --- asks and answers ---------------------------------------------------------


def ask_row(dec: dict[str, Any]) -> dict[str, Any] | None:
    """The catalogue's entry for an ask's callback and step, with its
    disposition under `d`; None when the catalogue has no such ask."""
    row = catalogue()["callbacks"].get(dec["cb"])
    if row is None:
        return None
    step = dec.get("step", "")
    part, _, name = step.partition(".")
    if row["d"] == "procedure" and part in catalogue()["cost_parts"]:
        # A cost part's ask: the step is the part's name and the step's, as CostSacrifice.cards.
        for ask in catalogue()["cost_parts"][part]["asks"]:
            if ask["step"] == name:
                return {"d": "ask", **ask, "step": step, "task": "cost"}
        return None
    for ask in row.get("asks", []):
        if ask["step"] == step:
            return {"d": row["d"], **ask}
    return {"d": row["d"]} if row["d"] == "unenumerated" else None


def reads_hidden(cb: str) -> bool:
    """Whether the heuristic's answer to a callback reads cards the seat may not know."""
    return bool(catalogue()["callbacks"].get(cb, {}).get("stock_reads_hidden"))


def task_of(dec: dict[str, Any]) -> str | None:
    row = ask_row(dec)
    return row.get("task") if row else None


def answers(dec: dict[str, Any]) -> int:
    """How many whole legal answers an ask has, counted up to 2: enough to say
    whether it is a decision (contracts 2.3.1)."""
    form = dec["form"]
    if form == "number":
        return min(2, dec["hi"] - dec["lo"] + 1 - len(number_out(dec)))
    n = len(dec["opts"])
    if (dec.get("cond") or {}).get("budget") or dec.get("out"):
        return _count_sets(dec, [], 0)
    if form in ("one", "yes_no"):
        return min(2, n)
    if form == "order":
        return 2 if n > 1 else 1
    if dec["max"] == 0:
        return 1 if dec["min"] == 0 else 0
    if dec.get("rep"):
        if n == 0:
            return 1 if dec["min"] == 0 else 0
        return 2 if n > 1 else min(2, dec["max"] - dec["min"] + 1)
    hi = min(dec["max"], n)
    if dec["min"] > hi:
        return 0
    return 1 if (hi == dec["min"] and dec["min"] in (0, n)) else 2


def _count_sets(dec: dict[str, Any], picks: list[int], found: int) -> int:
    """Whole answers of a set ask under its conditions, counted up to 2, each
    set once (picks in rising order)."""
    still, may_end = open_picks(dec, picks)
    if may_end:
        found += 1
    for i in still:
        if found >= 2:
            break
        if not picks or i > picks[-1] or (dec.get("rep") and i == picks[-1]):
            found = _count_sets(dec, picks + [i], found)
    return min(found, 2)


def check_ask(dec: dict[str, Any]) -> list[str]:
    """What is wrong with an ask; an empty list when it is well formed."""
    bad: list[str] = []
    row = ask_row(dec)
    if row is None:
        return [f"no ask {dec['cb']!r} step {dec.get('step', '')!r} in the catalogue"]
    form = dec["form"]
    nothing = form == "set" and not dec.get("opts") and dec.get("min") == dec.get("max") == 0
    if row["d"] == "ask" and row["form"] not in (form, "unread") and not nothing:
        bad.append(f"form {form} where the catalogue has {row['form']}")
    if form == "number":
        if dec["lo"] > dec["hi"]:
            bad.append("an empty range")
    else:
        opts = dec["opts"]
        keys = [option_key(o) for o in opts]
        if len(set(keys)) != len(keys):
            bad.append("two options the frame cannot tell apart")
        if form != "order" and any("n" in (o.get("occ") or {}) for o in opts):
            bad.append("an ordinal outside an order: options alike in everything are one option")
        kinds = {k[0][0] for k in keys}
        if row["d"] == "ask" and not kinds <= set(row["ids"]):
            bad.append(f"identity kinds {sorted(kinds)} outside {row['ids']}")
        if form == "yes_no" and [o["id"] for o in opts] != YES_NO:
            bad.append("a yes-or-no ask whose options are not no, yes")
        lits = {o["id"]["lit"] for o in opts if "lit" in o["id"]} - set(row.get("lits") or LITERALS)
        if row["d"] == "ask" and lits:
            bad.append(f"literals {sorted(lits)} that the catalogue's row does not take")
        if form in ("one", "yes_no") and (dec["min"], dec["max"]) != (1, 1):
            bad.append("a single pick whose min and max are not 1")
        if form == "order" and not dec["min"] == dec["max"] == len(opts):
            bad.append("an order that does not take every option")
        if form == "set" and dec["min"] > dec["max"]:
            bad.append("min above max")
        budget = (dec.get("cond") or {}).get("budget")
        if budget and (form != "set" or len(budget["w"]) != len(opts)):
            bad.append("a budget that is not one weight for each option of a set")
    out = dec.get("out")
    if out is not None:
        if form == "number":
            if not out or any(not isinstance(v, int) or not dec["lo"] <= v <= dec["hi"] for v in out):
                bad.append("an excluded number outside the range")
        elif form == "order":
            bad.append("an order with excluded answers")
        elif not out or any((not o and form != "set") or any(not 0 <= i < len(dec["opts"]) for i in o)
                            for o in out):
            bad.append("an excluded answer that names no option")
    if row.get("need") and "need" not in dec:
        bad.append("an ask that pays and does not say what is left to pay")
    n = answers(dec)
    if n == 0:
        bad.append("no legal answer")
    if n == 1 and not (dec.get("forced") or dec.get("skip")):
        bad.append("one legal answer and not marked forced")
    if n > 1 and dec.get("forced"):
        bad.append("marked forced with more than one legal answer")
    return bad


def number_out(dec: dict[str, Any]) -> set[int]:
    """The values of a number ask's range that a failed prefix excludes
    (`out`, interface version 6, point 1): no answer of the ask."""
    return {v for v in dec.get("out", ()) if dec["lo"] <= v <= dec["hi"]}


def number_run_open(dec: dict[str, Any], u: int, v: int) -> bool:
    """Whether a run [u, v] of a number ask's range holds a value that is not
    excluded: a decoder's coarse pick is closed where every value under it is."""
    return v - u + 1 > sum(1 for x in number_out(dec) if u <= x <= v)


def _out_sets(dec: dict[str, Any]) -> set[tuple[int, ...]]:
    return {tuple(sorted(o)) for o in dec.get("out", ())}


def _completions(dec: dict[str, Any], picks: list[int], cap: int) -> int:
    """The whole answers of a set, one or order ask that hold `picks`, by its
    sizes and its budget and without `out`, counted until the count passes
    `cap`. An answer is a set of options, or a multiset with `rep`."""
    n, rep = len(dec["opts"]), dec["form"] == "set" and bool(dec.get("rep"))
    lo, top = _sizes(dec)
    m = len(picks)
    budget = (dec.get("cond") or {}).get("budget")
    if budget is None:
        total = 0
        for k in range(max(lo, m), top + 1):
            total += math.comb(n + k - m - 1, k - m) if rep else math.comb(n - m, k - m)
            if total > cap:
                break
        return total
    w = budget["w"]
    left = budget["total"] - sum(w[i] for i in picks)
    if left < 0:
        return 0
    # ways[(r, u)]: the ways to add r more picks that weigh u, over the options taken into account so far.
    ways: collections.Counter[tuple[int, int]] = collections.Counter({(0, 0): 1})
    for i in range(n):
        if not rep and i in picks:
            continue
        most = top - m if rep else 1
        new: collections.Counter[tuple[int, int]] = collections.Counter()
        for (r, u), c in ways.items():
            for times in range(min(most, top - m - r) + 1):
                if u + times * w[i] > left:
                    break
                new[r + times, u + times * w[i]] += c
        ways = new
    return min(cap + 1, sum(c for (r, _), c in ways.items() if m + r >= lo))


def _sizes(dec: dict[str, Any]) -> tuple[int, int]:
    """The least and the most picks an answer can have."""
    n = len(dec["opts"])
    if dec["form"] == "order":
        return n, n
    return dec["min"], dec["max"] if dec["form"] == "set" and dec.get("rep") else min(dec["max"], n)


def _legal_out(dec: dict[str, Any]) -> list[tuple[int, ...]]:
    """The excluded answers that the ask's sizes and budget allow: only these
    take something from the count of whole answers."""
    lo, top = _sizes(dec)
    rep = dec["form"] == "set" and bool(dec.get("rep"))
    budget = (dec.get("cond") or {}).get("budget")
    return [o for o in _out_sets(dec) if lo <= len(o) <= top and (rep or len(set(o)) == len(o))
            and (budget is None or sum(budget["w"][i] for i in o) <= budget["total"])]


def _holds(whole: tuple[int, ...], part: list[int]) -> bool:
    """Whether a set answer holds the picks `part`, as a multiset."""
    left = collections.Counter(whole)
    left.subtract(part)
    return min(left.values(), default=0) >= 0


def open_picks(dec: dict[str, Any], picks: list[int]) -> tuple[list[int], bool]:
    """After `picks`, the option indices open to the next pick and whether the
    answer may end here. Every answer is decoded one pick at a time against
    this (the charter's decision 3), and a decision record's "options open at
    that pick" are these (contracts 4.4.1).

    **A pick is open exactly where some whole legal answer holds it with the
    picks before it.** A whole legal answer has a size the ask allows, weighs
    no more than its budget (`cond.budget`) and is not excluded (`out`). The
    three are judged together, so no pick leads to a place with no way on: the
    answers that hold the picks are counted under the sizes and the budget,
    and the pick is closed where every one of them is excluded. The stop is
    open where the picks are themselves a whole legal answer. The trainer, the
    server, the frame check and the fork (`V2Ask.open`) mask alike."""
    if dec["form"] == "number":
        raise ValueError("a number ask has no picks")
    lo, top = _sizes(dec)
    budget = (dec.get("cond") or {}).get("budget")
    may_end = (len(picks) >= lo and tuple(sorted(picks)) not in _out_sets(dec)
               and (budget is None or sum(budget["w"][i] for i in picks) <= budget["total"]))
    if len(picks) >= top:
        return [], may_end
    taken = set() if (dec["form"] == "set" and dec.get("rep")) else set(picks)
    still = [i for i in range(len(dec["opts"])) if i not in taken]
    if budget is not None or dec.get("out"):
        out = _legal_out(dec)

        def kept(i: int) -> bool:
            nxt = picks + [i]
            held = sum(1 for o in out if _holds(o, nxt))
            return _completions(dec, nxt, held) > held

        still = [i for i in still if kept(i)]
    return still, may_end


def decoder_steps(dec: dict[str, Any], picks: list[int]) -> int:
    """The steps a decoder takes to give `picks`: one for each pick, and one
    for the stop where the answer could have gone on. A generating network
    writes one log probability a step (contracts 4.4.1); a step with one way
    forward is still a step, at log probability 0."""
    steps, done = 0, []
    for p in picks:
        steps += 1
        done.append(p)
    still, may_end = open_picks(dec, done)
    return steps + (1 if still and may_end else 0)


def check_answer(dec: dict[str, Any], ans: dict[str, Any]) -> list[str]:
    """What is wrong with an answer to an ask; `invalid_reply` when not empty."""
    if dec["form"] == "number":
        if "num" not in ans:
            return ["picks where a number is asked"]
        if ans["num"] in number_out(dec):
            return ["a number a failed prefix excludes"]
        return [] if dec["lo"] <= ans["num"] <= dec["hi"] else ["a number outside the range"]
    if "picks" not in ans:
        return ["a number where picks are asked"]
    done: list[int] = []
    for p in ans["picks"]:
        if p not in open_picks(dec, done)[0]:
            return [f"pick {p} is not open after {done}"]
        done.append(p)
    return [] if open_picks(dec, done)[1] else [f"the answer ends after {len(done)} picks"]


def validate(record: dict[str, Any]) -> None:
    """Raise if a record does not fit the store's schema. For tests and
    fixtures; a reader in a hot path checks `sv` and nothing else."""
    import jsonschema

    jsonschema.Draft202012Validator(store_schema()).validate(record)


def unmarked_refs(dec: dict[str, Any], met: dict[int, bool] | None = None) -> list[int]:
    """The cards an ask names, outside an option's identity, that its
    observation does not show the asking seat and that carry no `see`. The
    fork writes `see` on every such reference; one without it would reach the
    seat as a card it knows. `met` holds each card the frame has
    shown in a public zone, true where that is the last place it was: a token
    that died, or that left for a hand or a library, is named as any public
    thing is. One that has since left for a
    hidden zone is named as it was, and its reference says so by its `sg`
    (interface version 7, point 3)."""
    met = met or {}
    obs = dec.get("obs") or {}
    shown = {c["e"] for c in obs.get("ents", [])
             if sees(c, dec["p"]) or c["z"] not in HIDDEN_ZONES}
    found: list[int] = []

    def walk(v: Any) -> None:
        if isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            # A reference to a stack entry names it by its host and its place: the entry is public.
            if (isinstance(v.get("e"), int) and "see" not in v and v.get("ns") != "stack"
                    and v["e"] not in shown and not (met.get(v["e"]) or v["e"] in met and "sg" in v)):
                found.append(v["e"])
            for x in v.values():
                walk(x)

    for o in dec.get("opts", []):
        walk([o.get("occ"), o.get("f")])
    for st in obs.get("stack", []):
        walk([st.get("occ"), st.get("nodes")])
    walk([c.get("link") for c in obs.get("ents", [])])
    walk([dec.get("subj"), dec.get("about")])
    return found


def unshown_options(dec: dict[str, Any]) -> list[int]:
    """The cards an ask offers as options that its observation does not show
    the asked seat. An option that is a card points at a card of the
    observation: the seat is given no label, so a card that is not there would
    reach it as an option with nothing behind it. A choice among cards
    discloses them, so the fork shows a seat the cards of a hidden zone before
    it asks (events.yaml, `Shown`). An option in the stack's namespace is held
    by `misplaced_stack_refs`. An ability's host is not held to this: it
    may have left the game."""
    obs = dec.get("obs") or {}
    shown = {c["e"] for c in obs.get("ents", [])
             if sees(c, dec["p"]) or c["z"] not in HIDDEN_ZONES}
    return [o["id"]["e"] for o in dec.get("opts", [])
            if isinstance(o["id"].get("e"), int) and "ak" not in o["id"]
            and o["id"].get("ns") != "stack" and o["id"]["e"] not in shown]


def stack_index(obs: dict[str, Any], at: Any) -> int | None:
    """The index, in an observation's stack, of the entry at place `at`. The
    frame lists the stack from the top and an option counts from the bottom,
    so that an entry keeps its place while others are put above it. None when
    the place is outside the stack."""
    n = len(obs.get("stack") or ())
    return n - 1 - at if isinstance(at, int) and not isinstance(at, bool) and 0 <= at < n else None


def misplaced_stack_refs(dec: dict[str, Any]) -> list[tuple[int, Any]]:
    """The references in the stack's namespace, among an ask's options and its
    stack entries' targets, that do not point at an entry of the ask's
    observation: a place (`at`) outside the stack, or a host that is not the
    host of the entry at that place. Each is given as its host and its place.
    An ask with no observation has none: there is nothing to hold it to."""
    obs = dec.get("obs")
    if not obs:
        return []                # a forced ask carries no observation to place its options in
    refs = [o["id"] for o in dec.get("opts", [])] + list(dec.get("about") or ())
    refs += [t for st in obs.get("stack") or () for node in st.get("nodes") or () for t in node.get("tgt") or ()]
    out = []
    for ident in refs:
        if ident.get("ns") != "stack":
            continue
        i = stack_index(obs, ident.get("at"))
        if i is None or obs["stack"][i].get("e") != ident.get("e"):
            out.append((ident.get("e"), ident.get("at")))
    return out


def refusals(records: list[dict[str, Any]]) -> list[str]:
    """What stops the reader from making a seat's input of the frame. A frame
    that passes `check_frame` is one `SeatView` reads for every seat."""
    bad = []
    for seat in range(len(records[0]["players"])):
        view = SeatView(records[0], seat)
        try:
            for r in records[1:]:
                if r["k"] == "dec":
                    view.ask(r)
                else:
                    view.feed(r)
        except ValueError as e:
            bad.append(f"seat {seat}: {e}")
    return bad


def check_frame(records: list[dict[str, Any]]) -> list[str]:
    """What is wrong with a whole frame beyond its records' shapes.

    Every ask is a step of one engine call (`call`, `ci`): a call is one seat's
    and one callback's, and its steps count from 0 and rise by one, with the
    asks of a call made inside it free to stand between them. A `redo` closes
    a call the engine refused whole, once every ask of it is answered, and the
    call that asks again carries the count of refused calls before it (`catt`).
    A redo names the call of the ask before it, or a call that one was made
    inside. An ask of the seat's callback right after the redo is the counted
    call; the engine may also give the call up, and only a call of the same
    turn and phase, before one of the seat's actions closes, may carry the
    count. A call made
    inside another names it (`par`), on every ask alike. An action is one
    seat's and one attempt's. On a recorded heuristic seat a play that stood was
    given to the model's road first, and a `replay` or a `replay_failed` names
    its asks (`_check_replay`); a name choice is marked `reads_hidden`. An `undo` or a `rollback` closes an action as a
    `commit` does, for the action's seat and attempt and with every ask of it
    answered, and every action that took an option other than the pass is
    closed. Every ask has an answer, but for the one a stopped or a crashed
    game ended on, and only a fault's answer may hold nothing."""
    bad: list[str] = []
    if not records or records[0].get("k") != "game":
        return ["the frame does not open with a game record"]
    game = records[0]
    if game.get("sv") != STORE_SCHEMA:
        return [f"schema version {game.get('sv')} is not {STORE_SCHEMA}"]
    if not isinstance(game.get("asks"), dict):
        return ["the game record does not name the settings of the asks"]
    if records[-1].get("k") != "end":
        bad.append("the frame does not close with an end record")
    kinds = set(events()["bus"]) | set(events()["added"])
    waiting: dict[int, dict[str, Any]] = {}
    last_s, last_c = -1, -1
    acts: dict[Any, dict[str, Any]] = {}                # an action's seat, attempt, first ask and asks
    closed: set[int] = set()
    calls: dict[Any, dict[str, Any]] = {}               # a call's seat, callback, last step and attempt count
    redone: set[int] = set()
    asked: dict[int, dict[str, Any]] = {}               # every ask by its count
    replayed: set[int] = set()                          # the asks a replay's mark names
    stood: set[int] = set()                             # the actions a commit closed
    last_call: int | None = None                        # the call of the last ask
    met: dict[int, bool] = {}                           # the cards once in a public zone: whether they are yet
    tokens: set[int] = set()                            # the tokens an observation held in a public zone
    refused: dict[tuple[int, str], dict[str, Any]] = {}  # (seat, callback) -> the refused calls a new call owes
    last_t = 0
    if sum(r.get("k") == "end" for r in records) > 1:
        bad.append("more than one end record")
    for r in records[1:]:
        k = r["k"]
        if not (k == "mark" and r["m"] == "redo"):
            # Only the record right after a redo must be the counted call, where it asks the callback again.
            for key, owed in refused.items():
                owed["next"] = owed["next"] and k == "dec" and (r["p"], r["cb"]) == key
        if k in ("dec", "ev", "mark") and isinstance(r.get("t"), int):
            if r["t"] < last_t:
                bad.append(f"turn {r['t']} after turn {last_t}")
            last_t = max(last_t, r["t"])
        if k == "ev" and r["kind"] == "CardChangeZone":
            e, was, now = (r["f"].get("card") or {}).get("e"), *(
                (r["f"].get(x) or {}).get("z") not in HIDDEN_ZONES for x in ("from", "to"))
            if e is not None and (was or now):
                met[e] = now or e in tokens     # a token that leaves for a hidden zone ceases to exist, as one that dies
        if k == "dec":
            if not 0 <= r["p"] < len(game["players"]):
                bad.append(f"ask {r['s']}: seat {r['p']} is not in the game")
                continue
            if r["s"] <= last_s:
                bad.append(f"ask {r['s']} is out of order")
            last_s = r["s"]
            waiting[r["s"]] = asked[r["s"]] = r
            bad += [f"ask {r['s']}: {b}" for b in check_ask(r)]
            if not (r.get("forced") or r.get("obs")):
                bad.append(f"ask {r['s']}: a decision with no observation")
            for c in (r.get("obs") or {}).get("ents", []):
                if c.get("tok") and c["z"] not in HIDDEN_ZONES:
                    tokens.add(c["e"])
                if c["z"] not in HIDDEN_ZONES or c["e"] in met:
                    met[c["e"]] = c["z"] not in HIDDEN_ZONES
            if r.get("obs") and unmarked_refs(r, met):
                bad.append(f"ask {r['s']}: names cards {unmarked_refs(r, met)} the seat is not shown, with no `see`")
            if r.get("obs") and unshown_options(r):
                bad.append(f"ask {r['s']}: offers cards {unshown_options(r)} its observation does not show the seat")
            if misplaced_stack_refs(r):
                bad.append(f"ask {r['s']}: names stack entries {misplaced_stack_refs(r)} that are not at "
                           "those places of its observation's stack")
            rest = (r.get("obs") or {}).get("rest", [])
            if len({(x["s"], x["o"]) for x in rest}) != len(rest):
                bad.append(f"ask {r['s']}: two lists of unplaced cards for one seat and owner")
            if any(x["n"] != sorted(x["n"]) for x in rest):
                bad.append(f"ask {r['s']}: unplaced cards out of name order")
            if "act" in r:
                act = acts.setdefault(r["act"], {"p": r["p"], "att": r.get("att"), "first": r["s"], "asks": []})
                act["asks"].append(r["s"])
                if r["act"] in closed:
                    bad.append(f"ask {r['s']}: of action {r['act']}, which is closed")
                if (r["p"], r.get("att")) != (act["p"], act["att"]):
                    bad.append(f"ask {r['s']}: seat {r['p']}, attempt {r.get('att')}, in action {r['act']} "
                               f"of seat {act['p']}, attempt {act['att']}")
            bad += [f"ask {r['s']}: {b}" for b in _check_call(r, calls, redone, refused)]
            last_call = r.get("call") if isinstance(r.get("call"), int) else None
        elif k == "ret":
            dec = waiting.pop(r["s"], None)
            if dec is None:
                bad.append(f"answer {r['s']} has no open ask")
                continue
            ans = r.get("ans")
            if acts.get(dec.get("act"), {}).get("first") == r["s"]:
                # An action is a play unless its first answer is the pass alone.
                picked = [dec["opts"][i]["id"] for i in (ans or {}).get("picks", ()) if i < len(dec.get("opts", ()))]
                acts[dec["act"]]["play"] = ans is not None and picked != [{"lit": "pass"}]
            if ans is None:
                if r["by"] != "fault":
                    bad.append(f"answer {r['s']}: holds no answer and its answerer is {r['by']}")
                ans = {}
            else:
                bad += [f"answer {r['s']}: {b}" for b in check_answer(dec, ans)]
            seat = game["players"][dec["p"]]["ans"]
            row = ask_row(dec) or {}
            unforced = not (dec.get("forced") or dec.get("skip"))
            if (r["by"] == "forced") == unforced:
                bad.append(f"answer {r['s']}: answerer {r['by']} on an ask that is "
                           f"{'a decision' if unforced else 'forced'}")
            if r["by"] == "stock" and reads_hidden(dec["cb"]) and not r.get("reads_hidden"):
                bad.append(f"answer {r['s']}: the heuristic's answer to {dec['cb']} is not marked reads_hidden")
            if r["by"] == "model" and seat != "model":
                bad.append(f"answer {r['s']}: the model answered a seat that is not its own")
            if r["by"] == "stock" and seat != "stock":
                bad.append(f"answer {r['s']}: the heuristic answered the model's seat with no handover")
            if r["by"] == "model" and "picks" in ans and len(
                    r.get("mdl", {}).get("logp", [])) != decoder_steps(dec, ans["picks"]):
                bad.append(f"answer {r['s']}: not one log probability for each step of the decoder")
            logp = r.get("mdl", {}).get("logp", [])
            if any(x > 0 for x in logp):
                bad.append(f"answer {r['s']}: a log probability above 0")
            if r["by"] == "model" and "picks" not in ans and len(logp) != 1:
                bad.append(f"answer {r['s']}: not one log probability for a number")
            if r["by"] == "handover" and dec["cb"] not in game["handover"]:
                bad.append(f"answer {r['s']}: a handover that the game record does not list")
            if r["by"] == "coverage" and row.get("d") != "unenumerated":
                bad.append(f"answer {r['s']}: coverage on a callback the catalogue enumerates")
            if row.get("d") == "unenumerated" and r["by"] in ("model", "fault", "handover"):
                bad.append(f"answer {r['s']}: {r['by']} on an unenumerated callback")
        elif k == "ev":
            if r["c"] <= last_c:
                bad.append(f"event {r['c']} is out of order")
            last_c = r["c"]
            if r["kind"] not in kinds:
                bad.append(f"event {r['c']}: unknown kind {r['kind']!r}")
            if not game["events"]:
                bad.append("an event in a frame whose header says it holds none")
            if r["kind"] == "Shown":
                to = set(r.get("see", range(len(game["players"]))))
                unseen = [c.get("e") for c in r["f"].get("cards", [])
                          if isinstance(c, dict) and "see" in c and not to <= set(c["see"])]
                if unseen:
                    bad.append(f"event {r['c']}: shows cards {unseen} that it hides from a seat it shows them to")
        elif k == "mark" and r["m"] in CLOSES:
            act = acts.get(r["act"])
            if act is None:
                bad.append(f"a {r['m']} of action {r['act']}, which has no ask")
            elif (r.get("p"), r.get("att")) != (act["p"], act["att"]):
                bad.append(f"a {r['m']} of action {r['act']} for seat {r.get('p')}, attempt {r.get('att')}, "
                           f"and the action is seat {act['p']}'s, attempt {act['att']}")
            if act is not None and any(s in waiting for s in act["asks"]):
                bad.append(f"a {r['m']} of action {r['act']}, which has an ask with no answer")
            if r["act"] in closed:
                bad.append(f"action {r['act']} is closed twice")
            closed.add(r["act"])
            if r["m"] == "commit":
                stood.add(r["act"])
            # A refused call inside an action is not asked again once the action is closed.
            for key in [key for key in refused if key[0] == r.get("p")]:
                del refused[key]
        elif k == "mark" and r["m"] in REPLAYS:
            bad += _check_replay(r, game, asked, waiting, acts, replayed)
        elif k == "mark" and r["m"] == "redo":
            call = calls.get(r.get("call"))
            if call is None:
                bad.append(f"a redo of call {r.get('call')}, which has no ask")
            elif r["call"] in redone:
                bad.append(f"call {r['call']} is closed twice")
            else:
                if call["p"] != r.get("p"):
                    bad.append(f"a redo of call {r['call']} for seat {r.get('p')}, and the call is seat {call['p']}'s")
                unanswered = sorted(s for s, d in waiting.items() if d.get("call") == r["call"])
                if unanswered:
                    bad.append(f"a redo of call {r['call']}, whose asks {unanswered} have no answer")
                inside = last_call
                while inside is not None and inside != r["call"]:
                    inside = calls.get(inside, {}).get("par")
                if inside is None:
                    bad.append(f"a redo of call {r['call']}, and the ask before it is no step of that call "
                               "or of a call made inside it")
                redone.add(r["call"])
                # Only a refusal owes the next call of the callback its count (version 5, point 2). After a
                # fault the heuristic finishes the call: a declaration's rows carry the count, and a target's,
                # a cost's or a damage step's are not written, so the next call may be a new one at 0.
                refused[(call["p"], call["cb"])] = {"n": call["catt"] + 1, "t": call["t"], "ph": call["ph"],
                                                    "next": r.get("why", "refused") == "refused"}
    ended = records[-1].get("cause") if records[-1].get("k") == "end" else None
    # A loop cap fires inside the callback it counts (interface version 6, point 7), so it may end the game
    # on an ask and inside an action, as a stop or a crash may.
    if ended == "cap" and str(records[-1].get("reason", "")).startswith("loop"):
        ended = "loop_cap"
    open_asks = sorted(waiting)
    if ended in ENDS_ON_AN_ASK and open_asks:
        open_asks.pop()             # a stopped or a crashed game may end on the ask it was lost in
    bad += [f"ask {s} has no answer" for s in open_asks]
    # A play is committed, undone or rolled back. A game that was stopped or that crashed may end inside
    # the last action it opened.
    left = [a for a, act in acts.items() if act.get("play") and a not in closed]
    if ended in ENDS_ON_AN_ASK and left and left[-1] == max(acts):
        left.pop()
    bad += [f"action {a} is a play and is not closed" for a in left]
    bad += [f"action {a} is a recorded play that stood, and no replay mark names its asks" for a in sorted(stood)
            if a in acts and acts[a].get("play") and game["players"][acts[a]["p"]]["ans"] == "stock"
            and acts[a]["first"] not in replayed]
    if not bad:
        bad += refusals(records)
    return bad


# The marks that close an action, and the causes of an end that may leave one ask open.
CLOSES = ("commit", "undo", "rollback")
ENDS_ON_AN_ASK = ("stop", "crash", "loop_cap")
# The marks that say how the model's road played what a recorded heuristic seat decided (interface version 7).
REPLAY_FAILED = "replay_failed"
REPLAYS = ("replay", REPLAY_FAILED)


def _check_replay(r: dict[str, Any], game: dict[str, Any], asked: dict[int, dict[str, Any]],
                  waiting: dict[int, dict[str, Any]], acts: dict[Any, dict[str, Any]],
                  replayed: set[int]) -> list[str]:
    """What is wrong with a replay's mark. It names the asks of a recorded
    seat from its `from` to its `s`: answered, named by no other replay, and
    whole actions."""
    what, seat = f"a {r['m']} at ask {r['s']}", r.get("p")
    first = r.get("from")
    if not isinstance(first, int) or (asked.get(first) or {}).get("p") != seat or first > r["s"]:
        return [f"{what} whose first ask {first} is no earlier ask of seat {seat}"]
    bad = []
    if game["players"][seat]["ans"] != "stock":
        bad.append(f"{what} for seat {seat}, which is no recorded seat")
    named = {s for s, d in asked.items() if first <= s <= r["s"] and d["p"] == seat}
    if named & set(waiting):
        bad.append(f"{what} over asks {sorted(named & set(waiting))}, which have no answer")
    if named & replayed:
        bad.append(f"{what} over asks {sorted(named & replayed)}, which another replay names")
    for a in {asked[s]["act"] for s in named if "act" in asked[s]}:
        if not set(acts[a]["asks"]) <= named:
            bad.append(f"{what} names a part of action {a}")
    replayed |= named
    return bad


def _check_call(r: dict[str, Any], calls: dict[Any, dict[str, Any]], redone: set[int],
                refused: dict[tuple[int, str], dict[str, Any]]) -> list[str]:
    """What is wrong with an ask's place in its engine call, given the calls so far."""
    call, ci = r.get("call"), r.get("ci")
    if not (isinstance(call, int) and isinstance(ci, int)):
        return ["no engine call, or no place in it"]
    bad = []
    catt = r.get("catt", 0)
    held = calls.get(call)
    par = r.get("par")
    if par is not None and (par == call or par not in calls):
        bad.append(f"made inside call {par}, which no earlier ask is a step of")
    if held is not None and par != held["par"]:
        bad.append(f"call {call} made inside call {par} at this step and inside call {held['par']} before")
    if held is None:
        if ci != 0:
            bad.append(f"call {call} opens at step {ci}")
        owed = refused.pop((r["p"], r["cb"]), None)
        if owed is not None and (owed["t"], owed["ph"]) != (r.get("t"), r.get("ph")):
            owed = None                 # another turn or phase: the refused call was not asked again
        if owed is None and catt:
            bad.append(f"attempt count {catt} and no refused call of its callback before it")
        elif owed is not None and catt != owed["n"] and (catt or owed["next"]):
            # The engine may give a refused call up: a later call of the callback then counts from 0.
            bad.append(f"attempt count {catt} after {owed['n']} refused calls of its callback")
        calls[call] = {"p": r["p"], "cb": r["cb"], "ci": ci, "catt": catt, "par": par,
                       "t": r.get("t"), "ph": r.get("ph")}
        return bad
    if call in redone:
        bad.append(f"of call {call}, which a redo closed")
    if ci != held["ci"] + 1:
        bad.append(f"step {ci} of call {call} follows step {held['ci']}")
    if (r["p"], r["cb"]) != (held["p"], held["cb"]):
        bad.append(f"call {call} is seat {held['p']}'s call of {held['cb']}")
    if catt != held["catt"]:
        bad.append(f"attempt count {catt} in a call whose count is {held['catt']}")
    held.update(ci=ci, t=r.get("t"), ph=r.get("ph"))
    return bad


# --- what a seat may see ------------------------------------------------------

HIDDEN_ZONES = ("hand", "library")


def sees(ent: dict[str, Any], seat: int) -> bool:
    """Whether a seat knows a card's identity: the zone's default, replaced by
    `vis` when the fork wrote one (docs/design/v2-interface.md, what a seat knows)."""
    if "vis" in ent:
        return seat in ent["vis"]
    if ent["z"] == "hand":
        return ent["c"] == seat
    if ent["z"] == "library":
        return False
    return not ent.get("fd") or (ent["z"] == "battlefield" and ent["c"] == seat)


def view_obs(obs: dict[str, Any], seat: int) -> dict[str, Any]:
    """An observation as one seat may see it. A card the seat does not know
    keeps its zone, its controller and its public state and loses its name and
    its choices; in a hand or a library it loses its id as well, so nothing
    links it to a card seen before or after. `rest` keeps the seat's own
    lists: for each owner, the cards the seat has identified and cannot place."""
    ents = []
    for ent in obs["ents"]:
        if ent["z"] == "library" and not sees(ent, seat):
            continue                # point 11: no library card the seat cannot place
        out = {k: v for k, v in ent.items() if k not in ("vis", "ordv")}
        if not sees(ent, seat):
            for k in CARD_KNOWN + (("e",) if ent["z"] in HIDDEN_ZONES else ()):
                out.pop(k, None)
            _shut_doors(out)
            out["hid"] = 1
        if "top" in ent and seat not in ent.get("ordv", ent.get("vis", [])):
            out.pop("top")
        ents.append(_strip(out, seat) if "link" in out else out)
    out_obs = {**obs, "ents": ents}
    if "rest" in obs:
        out_obs["rest"] = [{k: v for k, v in x.items() if k != "s"}
                           for x in obs["rest"] if x["s"] == seat]
    return out_obs


def _strip(value: Any, seat: int) -> Any:
    if isinstance(value, list):
        return [_strip(v, seat) for v in value]
    if isinstance(value, dict):
        if "see" in value and seat not in value["see"]:
            return {"hid": 1}
        return {k: _strip(v, seat) for k, v in value.items() if k != "see"}
    return value


def _shut_doors(ent: dict[str, Any]) -> None:
    """Take the marks that name a face from a card the seat does not know."""
    if "st" in ent:
        ent["st"] = [m for m in ent["st"] if not m.startswith(DOOR)]
        if not ent["st"]:
            del ent["st"]


SHOWN_KINDS = ("Shown", "Value")
# The records the view itself writes into a seat's history: for the acting seat of an undone
# action or of a call refused whole, and for the acting seat of a rolled-back action.
REFUSED = "Refused"
ROLLED_BACK = "RolledBack"


class Refusal(ValueError):
    """A frame the reader makes no seat's input from. `check_frame` reports
    one as a fault of the frame. In training the game is void and in serving
    the ask is answered `fault`, each counted by the reason; the view that
    raised it is as it was before the record."""


def view_events(records: Iterable[dict[str, Any]], seat: int) -> list[dict[str, Any]]:
    """The events of a frame, so far, as one seat may know them (contracts
    3.2.5, 3.2.6). An identity the seat may not see becomes `{"hid": 1}`. Of an
    action that was undone, the acting seat keeps one `Refused` record and any
    other seat keeps only what it was shown while the action ran. An action
    that was rolled back keeps its events: they happened. A call refused
    whole leaves the asked seat one `Refused` record that names the call."""
    records = list(records)
    undone = {r["act"]: r for r in records if r["k"] == "mark" and r["m"] == "undo"}
    out = []
    for r in records:
        if r["k"] == "mark" and r["m"] in ("undo", "rollback") and r["p"] == seat:
            out.append({"k": "ev", "kind": REFUSED if r["m"] == "undo" else ROLLED_BACK, "s": r["s"], "t": r["t"],
                        "act": r["act"], "f": {"why": r.get("why")}})
        if r["k"] == "mark" and r["m"] == "redo" and r["p"] == seat:
            out.append({"k": "ev", "kind": REFUSED, "s": r["s"], "t": r["t"],
                        "call": r["call"], "f": {"why": r.get("why")}})
        if r["k"] != "ev" or ("see" in r and seat not in r["see"]):
            continue
        if r.get("act") in undone and r["kind"] not in SHOWN_KINDS:
            continue
        out.append({k: _strip(v, seat) for k, v in r.items() if k != "see"})
    return out


# --- the whole of what one seat's policy is given ----------------------------

# A face-down card's power and toughness, types, colours and keywords are public (rule 708.2), and so are a
# face-up card's where an effect changed them from its printed card's (interface version 6, point 4).
# What the permanent is linked to is public, and each reference hides by its own `see` (interface version 7).
CARD_PUBLIC = ("z", "c", "o", "tap", "sick", "tok", "fd", "ph", "cnt", "dmg", "att", "atk", "blk",
               "pt", "ty", "col", "kw", "attp", "prot", "link", "st", "goad", "shield")
# A dungeon's room, a Class's level, a copy and an ability's key say which card it is, as its name does.
CARD_KNOWN = ("n", "cho", "room", "lvl", "cp", "used")
DOOR = "door:"                 # the marks (`st`) that name a face: a seat that does not know the card is not given them
CARD_FIELDS = frozenset(CARD_PUBLIC + CARD_KNOWN + ("e", "vis", "top", "ordv", "sg"))
PLAYER_FIELDS = frozenset(("life", "hand", "lib", "cmdcast", "lands", "cnt", "mana", "lost", "cdmg",
                           "speed", "ring", "manar", "landmax", "handmax", "xturns", "cast", "drawn"))
GLOB_FIELDS = frozenset(("turn", "ph", "ap", "mono", "init", "day", "first", "xt"))
STACK_FIELDS = frozenset(("e", "c", "ak", "face", "lbl", "occ", "nodes", "x", "paid"))
NODE_FIELDS = frozenset(("ak", "tgt", "div"))
MANAR_FIELDS = frozenset(("m", "n", "r"))
CDMG_FIELDS = frozenset(("o", "k", "n"))
ASK_KEPT = ("t", "ph", "p", "cb", "step", "form", "min", "max", "rep", "lo", "hi",
            "forced", "skip", "ai", "att", "ci", "catt", "q")
ASK_COND = ("budget", "whole")
ASK_FIELDS = frozenset(ASK_KEPT + ("k", "s", "act", "call", "par", "need", "host", "ak", "face", "subj", "about", "opts",
                                   "abil", "out", "trunc",
                                   "obs", "cond"))
OPTION_FIELDS = frozenset(("id", "occ", "lbl", "f"))


class SeatView:
    """Everything one seat's policy is given, made from a frame's records in
    order (docs/design/v2-interface.md, the projection). Serving feeds it the
    records an ask carries; training feeds it the same records from the store.

    Every field has a rule and a field with none raises. No card id of the
    engine leaves: a card is named by an alias, since the engine gives ids out
    in the sorted order of a deck and keeps a card's id through every zone.
    Cards first seen together take their aliases in the order of what the seat
    sees of them, with a draw seeded by the game between cards that look
    alike, and a card the seat lost sight of (`sg`, the count of times it
    did) comes back under a new alias. A reference the seat may not see (`see`) is hidden wherever it
    stands, and an event's printed text (events.yaml, `text`) is not given. Only
    an event of a kind marked `hid` tells a seat that a card it may not see
    took part, and a list of cards in an event comes in the order of the
    seat's aliases. An ask's count across the seats, an action's id across the
    seats and an engine call's id across the seats are not given; an action is
    named by its place among the actions the seat has seen and a call by its
    place among the calls the seat has been asked. Another seat's action
    reaches the history when it commits or is rolled back.
    An ask's options come in the order of their keys and not the engine's, and
    `frame_pick` turns the view's place back into the frame's.

    The fields of interface version 5, each by its rule:

    - `call` is renamed as above; `ci` and `catt` are the seat's own counts
      and are kept. `par`, the call an ask's call was made inside, is given
      by the same name when that call is the seat's own and is left out when
      it is another seat's.
    - `need`, what is left of a cost the seat is paying, is kept as a sorted
      list: the engine's order of a cost's parts is not given.
    - The `at` of a stack option, and of a stack entry's target that is
      another entry, is kept. The stack's order is public and the view gives
      the stack in the frame's order, from the top, so a place counted from
      the bottom names the same entry in the view as in the frame
      (`stack_index`).
    - `ph` on a card is public: every seat knows a permanent is phased out.
    - `cdmg` is public and holds no card; its entries come in the order of
      owner and place.
    - An option's `f.n`, the count of alike sources it stands for, is kept: the
      sources are cards the observation shows the seat.
    - A stack entry's and a cast's `nodes`, `x` and `paid` (interface version
      7) are public, and a node's targets keep the order they were chosen in.
      In an event a target on the stack is named by the place it had then.
    - `first`, `xt`, `speed`, `ring`, `landmax`, `handmax`, `xturns`, `cast`,
      `drawn`, `attp`, `prot`, `st`, `goad` and `shield` are public. `manar`
      comes in the order of its keys. `link` is public and its references
      hide one by one, as every reference does; its players come first.
      `room`, `lvl`, `cp`, `used` and an unlocked door's mark say which card
      it is and are given with the name.
    - `about` keeps the callback's order, and each reference hides as any does.
    - A `replay` or a `replay_failed` mark and an answer's `reads_hidden` are
      the trainer's: no seat is given either.
    - The game record's `asks` is in the header: it is a setting of what the
      seat is asked, the same for every seat.
    - A `redo` leaves the asked seat one `Refused` record that names the call,
      and another seat nothing. A `rollback` leaves the action's events with
      every seat that was given them, and the acting seat one `RolledBack`
      record."""

    def __init__(self, game: dict[str, Any], seat: int):
        self.seat = seat
        self._alias: dict[tuple[int, int], int] = {}
        self._order: dict[int, list[int]] = {}
        self._events: list[dict[str, Any]] = []
        self._acts: dict[int, int] = {}
        self._calls: dict[int, int] = {}
        self._owner: dict[int, int] = {}
        self._pending: dict[int, list[dict[str, Any]]] = {}
        self._sg: dict[int, int] = {}
        self._draw = random.Random(f"{game.get('g')}:{game.get('seed')}:{seat}")
        kinds = events()
        self._fields = {k: set(v["fields"]) | set(v.get("adds", ())) for part in ("bus", "added")
                        for k, v in kinds[part].items()}
        self._text = {k: set(v.get("text", ())) for part in ("bus", "added")
                      for k, v in kinds[part].items()}
        self._hid = {k for part in ("bus", "added") for k, v in kinds[part].items() if v.get("hid")}
        self.header = {
            "fmt": game["fmt"], "seats": len(game["players"]),
            "knows_list": game["players"][seat]["knows_list"],
            "cmd": [p.get("cmd", []) for p in game["players"]],
            "caps": game["caps"], "stops": game.get("stops"), "asks": dict(game["asks"]),
        }

    # references

    def _a(self, e: int) -> int:
        return self._alias.setdefault((e, self._sg.get(e, 0)), len(self._alias))

    def _lost(self, v: dict[str, Any]) -> None:
        """Take a card's count of the times this seat lost sight of it."""
        if "sg" in v and isinstance(v.get("e"), int):
            self._sg[v["e"]] = v["sg"][self.seat]

    def _act(self, act: int) -> int:
        return self._acts.setdefault(act, len(self._acts))

    def _call(self, call: int) -> int:
        """A call by its place among the calls the seat has been asked."""
        return self._calls.setdefault(call, len(self._calls))

    def _unmet(self, v: Any, met: frozenset[int] = frozenset()) -> list[int]:
        """The cards a value names to the seat that it has no alias for and
        that are not among `met`, the cards the same record shows it."""
        if isinstance(v, list):
            return [e for x in v for e in self._unmet(x, met)]
        if not isinstance(v, dict) or ("see" in v and self.seat not in v["see"]):
            return []
        out = [e for x in v.values() for e in self._unmet(x, met)]
        e = v.get("e")
        if isinstance(e, int) and e not in met and (
                e, v["sg"][self.seat] if "sg" in v else self._sg.get(e, 0)) not in self._alias:
            out.append(e)
        return out

    def _meet(self, v: Any) -> None:
        """Give aliases to the cards a value shows the seat for the first
        time, by the observation's rule: in the order of what the seat sees
        of them, and by the game's seeded draw between cards that look alike.
        The engine's order of a list is then no part of an alias."""
        fresh: dict[int, str] = {}

        def walk(x: Any) -> None:
            if isinstance(x, list):
                for y in x:
                    walk(y)
            elif isinstance(x, dict) and not ("see" in x and self.seat not in x["see"]):
                e = x.get("e")
                if isinstance(e, int):
                    self._lost(x)
                    if (e, self._sg.get(e, 0)) not in self._alias and e not in fresh:
                        fresh[e] = json.dumps({k: y for k, y in x.items()
                                               if k not in ("e", "see", "sg")
                                               and not isinstance(y, (dict, list))}, sort_keys=True)
                for y in x.values():
                    walk(y)

        walk(v)
        self._alias_by_sight([(what, e) for e, what in fresh.items()])

    def _alias_by_sight(self, fresh: list[tuple[str, int]]) -> None:
        """Aliases for cards first seen together: in the order of what the
        seat sees of them, and by a draw seeded by the game between cards
        that look alike. The draws are made after the cards are put in order,
        so only the order of alike cards among themselves meets a draw."""
        fresh = sorted(fresh, key=lambda t: t[0])
        for _, _, e in sorted((what, self._draw.random(), e) for what, e in fresh):
            self._a(e)

    def _on_stack(self, stack: Any) -> frozenset[int]:
        """The cards the seat may see that an observation's stack names."""
        return frozenset(st["e"] for st in stack
                         if isinstance(st.get("e"), int) and not self._hidden(st))

    def _hidden(self, v: Any) -> bool:
        return isinstance(v, dict) and "see" in v and self.seat not in v["see"]

    def _shown_only(self, f: dict[str, Any]) -> dict[str, Any] | None:
        """An event's fields without the cards the seat may not see, for a
        kind in which such a card is no part of what the seat is told: a list
        loses them, and the event is not the seat's (None) when one stands
        outside a list or when no card of the event is left."""
        state = {"dropped": 0, "lone": False, "cards": 0}

        def strip(v: Any) -> Any:
            if isinstance(v, list):
                state["dropped"] += sum(self._hidden(x) for x in v)
                return [strip(x) for x in v if not self._hidden(x)]
            if isinstance(v, dict):
                if any(self._hidden(x) for x in v.values()):
                    state["lone"] = True
                if isinstance(v.get("e"), int):
                    state["cards"] += 1
                return {k: strip(x) for k, x in v.items()}
            return v

        out = strip(f)
        if state["lone"] or (state["dropped"] and not state["cards"]):
            return None
        return out

    def _ref(self, v: Any) -> Any:
        """A value as the seat may hold it: a reference it may not see is
        hidden, and every card id left is turned into the seat's alias."""
        if isinstance(v, list):
            return [self._ref(x) for x in v]
        if isinstance(v, dict):
            if "see" in v and self.seat not in v["see"]:
                return {"hid": 1}
            self._lost(v)
            out = {k: (self._a(x) if k == "e" and isinstance(x, int) else self._ref(x))
                   for k, x in v.items() if k not in ("see", "sg")}
            if out.get("face") == {"hid": 1}:
                del out["face"]     # a face the seat may not see says no more than the face-down key (point 4)
            return out
        return v

    # records

    def obs(self, obs: dict[str, Any]) -> dict[str, Any]:
        _closed(obs["glob"], GLOB_FIELDS, "glob")
        fresh = []
        # A library card the seat does not know is not in its input (point 11): what another seat knows of a
        # library would otherwise show as a count of hidden cards.
        kept = [ent for ent in obs["ents"] if ent["z"] != "library" or sees(ent, self.seat)]
        for ent in obs["ents"]:
            _closed(ent, CARD_FIELDS, "card")
        for ent in kept:
            self._lost(ent)
            shown = sees(ent, self.seat) or ent["z"] not in HIDDEN_ZONES
            if shown and (ent["e"], self._sg.get(ent["e"], 0)) not in self._alias:
                what = {k: ent[k] for k in CARD_PUBLIC + (CARD_KNOWN if sees(ent, self.seat) else ())
                        if k in ent and k not in ("att", "atk", "blk", "cho", "link")}
                if not sees(ent, self.seat):
                    _shut_doors(what)
                fresh.append((json.dumps(what, sort_keys=True), ent["e"]))
        self._alias_by_sight(fresh)
        self._meet([[ent.get("link") for ent in kept], obs.get("stack", [])])
        ents = []
        for ent in kept:
            known = sees(ent, self.seat)
            out: dict[str, Any] = {k: ent[k] for k in CARD_PUBLIC if k in ent}
            if known:
                out.update({k: ent[k] for k in CARD_KNOWN if k in ent})
                if "cho" in out:
                    out["cho"] = self._ref(out["cho"])
            else:
                _shut_doors(out)
                out["hid"] = 1
            if "link" in out:
                out["link"] = sorted(self._ref(out["link"]), key=lambda x: (
                    "pi" not in x, x.get("pi", 0), "e" not in x, x.get("e", 0), json.dumps(x, sort_keys=True)))
            if "goad" in out:
                out["goad"] = sorted(out["goad"])
            if known or ent["z"] not in HIDDEN_ZONES:
                out["e"] = self._a(ent["e"])
            if "top" in ent and self.seat in ent.get("ordv", ent.get("vis", [])):
                out["top"] = ent["top"]
            for k in ("att", "blk"):
                if k in out:
                    out[k] = self._a(out[k]) if isinstance(out[k], int) else [self._a(x) for x in out[k]]
            if "atk" in out:
                out["atk"] = self._ref(out["atk"])
            ents.append(out)
        ents.sort(key=lambda c: (c["z"], c["c"], "e" not in c, c.get("e", 0),
                                 json.dumps(c, sort_keys=True)))
        players = []
        for p in obs["players"]:
            _closed(p, PLAYER_FIELDS, "player")
            seen = self._ref(p)
            if "cdmg" in seen:
                for x in seen["cdmg"]:
                    _closed(x, CDMG_FIELDS, "commander damage")
                seen["cdmg"] = sorted(seen["cdmg"], key=lambda x: (x["o"], x["k"]))
            if "manar" in seen:
                for x in seen["manar"]:
                    _closed(x, MANAR_FIELDS, "restricted mana")
                seen["manar"] = sorted(seen["manar"], key=lambda x: (x["m"], x["r"], x["n"]))
            players.append(seen)
        stack = []
        for st in obs.get("stack", []):
            _closed(st, STACK_FIELDS, "stack entry")
            for node in st.get("nodes", ()):
                _closed(node, NODE_FIELDS, "stack entry's node")
            stack.append(self._ref({k: v for k, v in st.items() if k != "lbl"}))
        out_obs: dict[str, Any] = {"glob": dict(obs["glob"]), "players": players,
                                   "ents": ents, "stack": stack}
        if "rest" in obs:
            out_obs["rest"] = [{k: v for k, v in x.items() if k != "s"}
                               for x in obs["rest"] if x["s"] == self.seat]
        return out_obs

    def ask(self, dec: dict[str, Any]) -> dict[str, Any] | None:
        """The seat's own ask as its policy receives it; None for another
        seat's ask, of which a seat knows what the events tell it."""
        if "act" in dec:
            self._owner.setdefault(dec["act"], dec["p"])
        if dec["p"] != self.seat:
            return None
        _closed(dec, ASK_FIELDS, "ask")
        if not isinstance(dec.get("call"), int):
            raise Refusal(f"ask {dec['s']}: no engine call")
        # A card met for the first time in an option would take its alias in the engine's
        # order of the options, and the seat's answer would carry that order. The frame is
        # refused before the view takes anything from the record.
        if len(dec.get("opts", ())) > 1:
            obs = dec.get("obs") or {}
            met = frozenset(c["e"] for c in obs.get("ents", ())
                            if sees(c, self.seat) or c["z"] not in HIDDEN_ZONES)
            met |= self._on_stack(obs.get("stack", ()))
            new = self._unmet([[o["id"], o.get("occ"), o.get("f")] for o in dec["opts"]], met)
            if new:
                raise Refusal(f"ask {dec['s']}: an option names cards {sorted(set(new))} "
                              "the seat has not been shown")
        out: dict[str, Any] = {k: dec[k] for k in ASK_KEPT if k in dec}
        if "act" in dec:
            out["act"] = self._act(dec["act"])
        out["call"] = self._call(dec["call"])
        if dec.get("par") in self._calls:
            out["par"] = self._calls[dec["par"]]
        if "need" in dec:
            out["need"] = sorted(dec["need"], key=lambda x: json.dumps(x, sort_keys=True))
        if dec.get("obs"):
            out["obs"] = self.obs(dec["obs"])
        self._meet([dec.get("subj"), dec.get("about"), dec.get("opts")])
        if "host" in dec:
            out["host"] = self._a(dec["host"])
        if "ak" in dec:
            out["ak"] = dec["ak"]
        if "face" in dec and self._ref(dec["face"]) != {"hid": 1}:
            # The face-down key's own ability, for the seats that know the face (point 4).
            out["face"] = self._ref(dec["face"])
        if "subj" in dec:
            out["subj"] = self._ref(dec["subj"])
        if "about" in dec:
            out["about"] = self._ref(dec["about"])
        if "opts" in dec:
            shown = []
            for i, o in enumerate(dec["opts"]):
                _closed(o, OPTION_FIELDS, "option")
                v = {"id": self._ref(o["id"])}
                if o.get("occ"):
                    v["occ"] = self._ref(o["occ"])
                if "f" in o:
                    v["f"] = self._ref(o["f"])
                shown.append((json.dumps(v, sort_keys=True), i, v))
            if dec["form"] != "yes_no":
                shown.sort(key=lambda t: t[0])
            self._order[dec["s"]] = [i for _, i, _ in shown]
            out["opts"] = [v for _, _, v in shown]
        if "out" in dec:
            # The answers a failed prefix excludes (point 1), in the view's places.
            out["out"] = (sorted(dec["out"]) if dec["form"] == "number" else
                          sorted(sorted(self.view_pick(dec["s"], i) for i in o) for o in dec["out"]))
        if "trunc" in dec:
            _closed(dec["trunc"], frozenset(("why", "closed")), "truncation")
            tr: dict[str, Any] = {"why": dec["trunc"]["why"]}
            if "closed" in dec["trunc"]:
                # An option as an option is shown: its identity, occurrence and features, never its label.
                closed = [self._ref({k: o[k] for k in ("id", "occ", "f") if k in o}) for o in dec["trunc"]["closed"]]
                tr["closed"] = sorted(closed, key=lambda v: json.dumps(v, sort_keys=True))
            out["trunc"] = tr
        if "cond" in dec:
            _closed(dec["cond"], frozenset(ASK_COND), "condition")
            cond = dict(dec["cond"])
            if "budget" in cond:
                w = cond["budget"]["w"]
                cond["budget"] = {"total": cond["budget"]["total"],
                                  "w": [w[i] for i in self._order[dec["s"]]]}
            out["cond"] = cond
        return out

    def frame_pick(self, s: int, pick: int) -> int:
        """The frame's option index for the view's `pick` of ask `s`."""
        return self._order[s][pick]

    def view_pick(self, s: int, pick: int) -> int:
        return self._order[s].index(pick)

    def answer(self, dec: dict[str, Any], ret: dict[str, Any]) -> dict[str, Any] | None:
        """The answer to the seat's own ask, in the view's option places. A
        fault that applied no answer the ask could hold has no `ans`."""
        if dec["p"] != self.seat:
            return None
        ans = ret.get("ans")
        if ans is None:
            return {"by": ret["by"]}
        if "picks" in ans:
            ans = {"picks": [self.view_pick(dec["s"], p) for p in ans["picks"]]}
        return {"by": ret["by"], "ans": ans}

    def event(self, r: dict[str, Any]) -> dict[str, Any] | None:
        if "see" in r and self.seat not in r["see"]:
            return None
        allowed = self._fields.get(r["kind"])
        if allowed is None:
            raise ValueError(f"event kind {r['kind']!r} has no rule")
        extra = set(r["f"]) - allowed
        if extra:
            raise ValueError(f"event {r['kind']}: fields {sorted(extra)} have no rule")
        # The engine's printed text is for people: it names cards by engine id.
        text = self._text[r["kind"]]
        f: dict[str, Any] | None = {k: v for k, v in r["f"].items() if k not in text}
        if r["kind"] not in self._hid:
            # Only a move tells a seat that a card it may not see took part (events.yaml, `hid`).
            f = self._shown_only(f)
            if f is None:
                return None
        out = {k: r[k] for k in ("t", "ph", "kind") if k in r}
        if "act" in r:
            out["act"] = self._act(r["act"])
        self._meet(f)
        out["f"] = _cards_in_order(self._ref(f))
        return out

    def feed(self, r: dict[str, Any]) -> None:
        """Take one record of the frame, in order. An action that is undone
        leaves the acting seat one `Refused` record and any seat only what it
        was shown while the action ran (contracts 3.2.6). An action that is
        rolled back did not stand, and what the engine did on the way
        happened: its events stay with every seat that was given them, and the
        acting seat has one `RolledBack` record. A call refused whole leaves
        the asked seat one `Refused` record and another seat nothing."""
        if r["k"] == "ev":
            act = r.get("act")
            if act is not None and self._owner.get(act, self.seat) != self.seat:
                self._pending.setdefault(act, []).append(r)     # another seat's open action
                return
            e = self.event(r)
            if e is not None:
                self._events.append(e)
        elif r["k"] == "mark" and r["m"] in CLOSES:
            held = self._pending.pop(r["act"], [])
            if r["m"] == "undo":
                held = [x for x in held if x["kind"] in SHOWN_KINDS]
                mine = self._acts.get(r["act"])
                self._events = [e for e in self._events
                                if e.get("act") != mine or mine is None or e["kind"] in SHOWN_KINDS]
            for x in held:
                e = self.event(x)
                if e is not None:
                    self._events.append(e)
            if r["m"] != "commit" and r["p"] == self.seat:
                self._events.append({"t": r["t"], "kind": REFUSED if r["m"] == "undo" else ROLLED_BACK,
                                     "act": self._act(r["act"]), "f": {"why": r.get("why")}})
        elif r["k"] == "mark" and r["m"] == "redo" and r["p"] == self.seat:
            self._events.append({"t": r["t"], "kind": REFUSED, "call": self._call(r["call"]),
                                 "f": {"why": r.get("why")}})

    def history(self) -> list[dict[str, Any]]:
        return list(self._events)


def _cards_in_order(v: Any) -> Any:
    """A seat's view of an event with every list of cards in the order of the
    seat's aliases, hidden cards last. The engine lists a shown hand in the
    order the cards entered it and a set in the order of a hash; neither is
    the seat's to see. A card's place in a library is in the observation. A
    cast's nodes keep their targets in the order chosen, which is public."""
    if isinstance(v, dict):
        return {k: x if k == "nodes" else _cards_in_order(x) for k, x in v.items()}
    if isinstance(v, list):
        v = [_cards_in_order(x) for x in v]
        if v and all(isinstance(x, dict) and (isinstance(x.get("e"), int) or x == {"hid": 1}) for x in v):
            v.sort(key=lambda x: ("e" not in x, x.get("e", 0), json.dumps(x, sort_keys=True)))
    return v


def _closed(row: dict[str, Any], allowed: frozenset[str], what: str) -> None:
    extra = set(row) - allowed
    if extra:
        raise ValueError(f"{what}: fields {sorted(extra)} have no rule for a seat's view")

