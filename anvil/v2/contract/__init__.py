"""The v2 interface freeze: what the fork, the network and the store build against.

ADR-0144, point 1. The prose is docs/design/v2-contracts.md; these files are its
executable form, and docs/design/v2-interface.md says what each fixes:

- `wire.proto`: the bridge's wire schema, an envelope around store records.
- `store.schema.json`: a game frame's records, schema version 4.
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

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Any, Iterable

INTERFACE_VERSION = 1
STORE_SCHEMA = 4
HERE = Path(__file__).resolve().parent

FORMS = ("one", "yes_no", "set", "order", "number")
YES_NO = [{"lit": "no"}, {"lit": "yes"}]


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
        return (kind, ident.get("e"), ident["ak"])
    if kind == "entity":
        return (kind, ident["e"], ident.get("ns"))
    if kind == "symbol":
        return (kind, ident["sp"], ident["sy"])
    field = {"player": "pi", "number": "num", "literal": "lit"}[kind]
    return (kind, ident[field])


def option_index(dec: dict[str, Any], ident: dict[str, Any]) -> int:
    """The place of an identity in an ask's options. A row that gives a label
    and no identity is refused here, by every v2 reader."""
    key = identity_key(ident)
    hits = [i for i, o in enumerate(dec["opts"]) if identity_key(o["id"]) == key]
    if len(hits) != 1:
        raise KeyError(f"identity {key!r} is in {len(hits)} options of ask {dec.get('s')}")
    return hits[0]


# --- asks and answers ---------------------------------------------------------


def ask_row(dec: dict[str, Any]) -> dict[str, Any] | None:
    """The catalogue's entry for an ask's callback and step, with its
    disposition under `d`; None when the catalogue has no such ask."""
    row = catalogue()["callbacks"].get(dec["cb"])
    if row is None:
        return None
    step = dec.get("step", "")
    if row["d"] == "procedure" and step in catalogue()["cost_parts"]:
        form = catalogue()["cost_parts"][step]["form"]
        return {"d": "ask", "step": step, "form": form, "task": "cost", "ids": ["entity", "symbol"]}
    for ask in row.get("asks", []):
        if ask["step"] == step:
            return {"d": row["d"], **ask}
    return {"d": row["d"]} if row["d"] == "unenumerated" else None


def task_of(dec: dict[str, Any]) -> str | None:
    row = ask_row(dec)
    return row.get("task") if row else None


def answers(dec: dict[str, Any]) -> int:
    """How many whole legal answers an ask has, counted up to 2: enough to say
    whether it is a decision (contracts 2.3.1)."""
    form = dec["form"]
    if form == "number":
        return min(2, dec["hi"] - dec["lo"] + 1)
    n = len(dec["opts"])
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


def check_ask(dec: dict[str, Any]) -> list[str]:
    """What is wrong with an ask; an empty list when it is well formed."""
    bad: list[str] = []
    row = ask_row(dec)
    if row is None:
        return [f"no ask {dec['cb']!r} step {dec.get('step', '')!r} in the catalogue"]
    form = dec["form"]
    if row["d"] == "ask" and row["form"] not in (form, "unread"):
        bad.append(f"form {form} where the catalogue has {row['form']}")
    if form == "number":
        if dec["lo"] > dec["hi"]:
            bad.append("an empty range")
    else:
        opts = dec["opts"]
        keys = [identity_key(o["id"]) for o in opts]
        if len(set(keys)) != len(keys):
            bad.append("two options with one identity")
        kinds = {k[0] for k in keys}
        if row["d"] == "ask" and not kinds <= set(row["ids"]):
            bad.append(f"identity kinds {sorted(kinds)} outside {row['ids']}")
        if form == "yes_no" and [o["id"] for o in opts] != YES_NO:
            bad.append("a yes-or-no ask whose options are not no, yes")
        if form in ("one", "yes_no") and (dec["min"], dec["max"]) != (1, 1):
            bad.append("a single pick whose min and max are not 1")
        if form == "order" and not dec["min"] == dec["max"] == len(opts):
            bad.append("an order that does not take every option")
        if form == "set" and dec["min"] > dec["max"]:
            bad.append("min above max")
    n = answers(dec)
    if n == 0:
        bad.append("no legal answer")
    if n == 1 and not (dec.get("forced") or dec.get("skip")):
        bad.append("one legal answer and not marked forced")
    if n > 1 and dec.get("forced"):
        bad.append("marked forced with more than one legal answer")
    return bad


def open_picks(dec: dict[str, Any], picks: list[int]) -> tuple[list[int], bool]:
    """After `picks`, the option indices open to the next pick and whether the
    answer may end here. Every answer is decoded one pick at a time against
    this (the charter's decision 3), and a decision record's "options open at
    that pick" are these (contracts 4.4.1)."""
    form = dec["form"]
    if form == "number":
        raise ValueError("a number ask has no picks")
    n = len(dec["opts"])
    hi = n if form == "order" else dec["max"]
    lo = n if form == "order" else dec["min"]
    if len(picks) >= hi:
        return [], True
    taken = set() if (form == "set" and dec.get("rep")) else set(picks)
    return [i for i in range(n) if i not in taken], len(picks) >= lo


def check_answer(dec: dict[str, Any], ans: dict[str, Any]) -> list[str]:
    """What is wrong with an answer to an ask; `invalid_reply` when not empty."""
    if dec["form"] == "number":
        if "num" not in ans:
            return ["picks where a number is asked"]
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


def check_frame(records: list[dict[str, Any]]) -> list[str]:
    """What is wrong with a whole frame beyond its records' shapes."""
    bad: list[str] = []
    if not records or records[0].get("k") != "game":
        return ["the frame does not open with a game record"]
    game = records[0]
    if game.get("sv") != STORE_SCHEMA:
        return [f"schema version {game.get('sv')} is not {STORE_SCHEMA}"]
    if records[-1].get("k") != "end":
        bad.append("the frame does not close with an end record")
    kinds = set(events()["bus"]) | set(events()["added"])
    waiting: dict[int, dict[str, Any]] = {}
    last_s, last_c, acts = -1, -1, set()
    for r in records[1:]:
        k = r["k"]
        if k == "dec":
            if r["s"] <= last_s:
                bad.append(f"ask {r['s']} is out of order")
            last_s = r["s"]
            waiting[r["s"]] = r
            bad += [f"ask {r['s']}: {b}" for b in check_ask(r)]
            if not (r.get("forced") or r.get("obs")):
                bad.append(f"ask {r['s']}: a decision with no observation")
            rest = (r.get("obs") or {}).get("rest", [])
            if len({(x["s"], x["o"]) for x in rest}) != len(rest):
                bad.append(f"ask {r['s']}: two lists of unplaced cards for one seat and owner")
            if any(x["n"] != sorted(x["n"]) for x in rest):
                bad.append(f"ask {r['s']}: unplaced cards out of name order")
            if "act" in r:
                acts.add(r["act"])
        elif k == "ret":
            dec = waiting.pop(r["s"], None)
            if dec is None:
                bad.append(f"answer {r['s']} has no open ask")
                continue
            bad += [f"answer {r['s']}: {b}" for b in check_answer(dec, r["ans"])]
            seat = game["players"][dec["p"]]["ans"]
            row = ask_row(dec) or {}
            unforced = not (dec.get("forced") or dec.get("skip"))
            if (r["by"] == "forced") == unforced:
                bad.append(f"answer {r['s']}: answerer {r['by']} on an ask that is "
                           f"{'a decision' if unforced else 'forced'}")
            if r["by"] == "model" and seat != "model":
                bad.append(f"answer {r['s']}: the model answered a seat that is not its own")
            if r["by"] == "stock" and seat != "stock":
                bad.append(f"answer {r['s']}: the heuristic answered the model's seat with no handover")
            if r["by"] == "model" and not r.get("mdl", {}).get("logp") and "picks" in r["ans"]:
                bad.append(f"answer {r['s']}: a model answer with no log probabilities")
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
        elif k == "mark" and r["m"] in ("commit", "undo") and r["act"] not in acts:
            bad.append(f"a {r['m']} of action {r['act']}, which has no ask")
    bad += [f"ask {s} has no answer" for s in waiting]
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
    return not ent.get("fd")


def view_obs(obs: dict[str, Any], seat: int) -> dict[str, Any]:
    """An observation as one seat may see it. A card the seat does not know
    keeps its zone, its controller and its public state and loses its name and
    its choices; in a hand or a library it loses its id as well, so nothing
    links it to a card seen before or after. `rest` keeps the seat's own
    lists: for each owner, the cards the seat has identified and cannot place."""
    ents = []
    for ent in obs["ents"]:
        out = {k: v for k, v in ent.items() if k not in ("vis", "ordv")}
        if not sees(ent, seat):
            for k in ("n", "cho") + (("e",) if ent["z"] in HIDDEN_ZONES else ()):
                out.pop(k, None)
            out["hid"] = 1
        if "top" in ent and seat not in ent.get("ordv", ent.get("vis", [])):
            out.pop("top")
        ents.append(out)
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


SHOWN_KINDS = ("Shown", "Value")


def view_events(records: Iterable[dict[str, Any]], seat: int) -> list[dict[str, Any]]:
    """The events of a frame, so far, as one seat may know them (contracts
    3.2.5, 3.2.6). An identity the seat may not see becomes `{"hid": 1}`. Of an
    action that was undone, the acting seat keeps one `Refused` record and any
    other seat keeps only what it was shown while the action ran."""
    records = list(records)
    undone = {r["act"]: r for r in records if r["k"] == "mark" and r["m"] == "undo"}
    out = []
    for r in records:
        if r["k"] == "mark" and r["m"] == "undo" and r["p"] == seat:
            out.append({"k": "ev", "kind": "Refused", "s": r["s"], "t": r["t"],
                        "act": r["act"], "f": {"why": r.get("why")}})
        if r["k"] != "ev" or ("see" in r and seat not in r["see"]):
            continue
        if r.get("act") in undone and r["kind"] not in SHOWN_KINDS:
            continue
        out.append({k: _strip(v, seat) for k, v in r.items() if k != "see"})
    return out
