"""Read the two arms of the proof of v2's undo point (registry O-096, O-155; scripts/b1_ctl_proof.sh).

Each worker's log holds one `[v2-proof] game ...` line a game and, at its close, `total`, `why`, `at` and
`field` lines. The report prints the arms' totals, the reasons of the refusals, where the injections fell,
what the whole-state walk found, and every game whose digest, status or count of asks differs between arms.
It also compares, game by game, the id counters and the statics each arm ended on. A line of the proof that
does not parse misses the bar.

An injection is planned at a callback of the open action: one the heuristic answers for the seat, an ask the
seat's own answerer is put (`O-167`), or the opening of a step of the seat's (a cost part, a payment, an
announcement, a target), which the proof is given by the name the step's asks are filed under. The proof's
`at` lines say where each one planned at the seat's own landed (interface version 6, point 13; `O-192`; the
fork's `V2Controller.Proof.landing`):

    after <callback>                  a throw that followed the answer to an ask of <callback> and landed once
                                      the game had gone on from it
    landed at <name>                  where such a throw landed: a callback's name, or `the action's end`
    cancel after <callback>           a cancel given at the end of a step whose ask was written and answered
    no ask before throw <callback>    a throw or a cancel at a step that put no ask, which is a refusal after
    no ask before cancel <callback>   no answer and is counted apart

The report says how many were planned at an ask the model answers, callback by callback, and the bar needs one
at the least. A place is such an ask when its callback is one the catalogue asks (the cost decision's among
them, whose asks are the cost parts') and the inject arm's frames count no answer of the heuristic's for it on
v2's seat (`stock:<callback>`). An arm aimed at some callbacks (`--aim`) needs `--least` refusals after the
answer to an ask of each kind it aims at, throws and cancels together, and one of each at the least where the
kind's step reads a cancel. A refusal that followed no ask counts toward neither.

    uv run python scripts/b1_ctl_proof_report.py --inject <run> --oracle <run> --games 240 \
        --statics <the proof's directory> --require

With `--require` the exit code is 3 when the bar of the chain script's header is missed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from anvil.v2 import contract as C  # noqa: E402

GAME = re.compile(r"^\[v2-proof\] game (\d+) seed (-?\d+) digest ([0-9a-f]+) status (\S+) (.*)$")
OTHER = re.compile(r"^\[v2-proof\] (why|at|field) (\d+) (.*)$")


TEXT = ("ids",)  # a hash, compared between the arms and never summed


def read_arm(run: Path) -> tuple[dict[int, dict], dict[str, Counter], list[str]]:
    """The arm's games by index, its `why`, `at` and `field` counts summed over the workers, and the lines of
    the proof that did not parse."""
    games: dict[int, dict] = {}
    sums: dict[str, Counter] = {"why": Counter(), "at": Counter(), "field": Counter()}
    unread: list[str] = []
    for log in sorted(run.glob("workers/*/out.log")):
        with log.open(errors="replace") as f:
            for line in f:
                if not line.startswith("[v2-proof] "):
                    continue
                m = GAME.match(line.rstrip("\n"))
                if m:
                    words = m.group(5).split()
                    row: dict = {"seed": m.group(2), "digest": m.group(3), "status": m.group(4)}
                    try:
                        for k, v in zip(words[::2], words[1::2], strict=False):
                            row[k] = v if k in TEXT else int(v)
                    except ValueError:
                        unread.append(line.rstrip("\n"))
                        continue
                    if len(words) % 2 or int(m.group(1)) in games:
                        unread.append(line.rstrip("\n"))
                        continue
                    games[int(m.group(1))] = row
                    continue
                m = OTHER.match(line.rstrip("\n"))
                if m:
                    sums[m.group(1)][m.group(3)] += int(m.group(2))
                elif not line.startswith("[v2-proof] total "):
                    unread.append(line.rstrip("\n"))
    return games, sums, unread


def results(run: Path) -> dict[int, tuple]:
    """What the harness recorded of each game, whole, but for its wall time and its count of bridge windows."""
    out: dict[int, tuple] = {}
    path = run / "games.jsonl"
    if not path.exists():
        return out
    with path.open() as f:
        for line in f:
            d = json.loads(line)
            out[d["i"]] = tuple(sorted((k, json.dumps(v)) for k, v in d.items() if k not in ("ms", "windows")))
    return out


def statics(path: Path) -> dict[str, str] | None:
    """A game's static counters as an arm ended it, by name."""
    if not path.exists():
        return None
    out: dict[str, str] = {}
    for line in path.read_text().split("\n"):
        name, eq, value = line.partition("=")
        if eq:
            out[name] = value
    return out


def stock_counts(run: Path) -> tuple[Counter, int]:
    """The heuristic's answers on v2's seat as a run's end records count them, by callback, and the count of
    frames read."""
    out: Counter = Counter()
    frames = 0
    for idx_path in sorted(run.glob("workers/*/v2.idx.jsonl")):
        with open(idx_path.with_name("v2.zst"), "rb") as f:
            for line in idx_path.read_text().splitlines():
                row = json.loads(line)
                f.seek(row["off"])
                raw = zstandard.ZstdDecompressor().decompress(f.read(row["clen"]), max_output_size=row["rlen"] + 1)
                end = json.loads(raw.rstrip(b"\n").rsplit(b"\n", 1)[-1])
                frames += 1
                for k, v in (end.get("n") or {}).items():
                    if k.startswith("stock:"):
                        out[k[len("stock:"):]] += v
    return out, frames


def asked_callbacks() -> set[str]:
    """The callbacks whose asks a seat's answerer is put: every row the catalogue asks, and the cost
    decision's, whose asks are the cost parts'."""
    rows = C.catalogue()["callbacks"]
    return {cb for cb, row in rows.items() if row["d"] == "ask" or cb.startswith("getCostDecisionMaker(")}


def at_model_asks(at: Counter, stock: Counter) -> tuple[Counter, Counter, dict[str, Counter]]:
    """The injections planned at an ask the model answers, by callback; those at a callback the catalogue
    asks that the heuristic also answered on v2's seat, which are counted for neither; and where the refusals
    planned at the seat's own landed (point 13), by the callback of the ask they followed: `throw` and `cancel`
    after an answer, and `none` for those at a step that put no ask, by the step's callback."""
    asked = asked_callbacks()
    mine: Counter = Counter()
    mixed: Counter = Counter()
    landed: dict[str, Counter] = {"throw": Counter(), "cancel": Counter(), "none": Counter()}
    for key, n in at.items():
        for prefix, kind in (("after ", "throw"), ("cancel after ", "cancel"), ("no ask before throw ", "none"),
                             ("no ask before cancel ", "none")):
            cb = key[len(prefix):]
            if key.startswith(prefix) and cb in asked and not stock[cb]:
                landed[kind][cb] += n
        how, _, cb = key.partition(" ")
        if how not in ("throw", "cancel") or cb not in asked:
            continue
        (mixed if stock[cb] else mine)[cb] += n
    return mine, mixed, landed


# the kinds of ask version 5 added, by the name their asks are filed under and the proof aims at
KINDS = {"payment": "payManaCost", "cost part": "getCostDecisionMaker", "target": "chooseTargetsFor"}


def read_kinds(mine: Counter, landed: dict[str, Counter], aim: set[str], least: int) -> tuple[list[str], list[str]]:
    """The lines and the misses of the bar on each kind of ask. One count over every kind of ask let two
    injections at a cost part stand for the cost parts (an independent review, 12-19): each kind is read and
    needs `least` injections planned at it. An arm aimed at some kinds is read for those alone, and there the
    bar is on the refusals that landed after the answer to an ask of the kind (point 13): `least` of them, and
    a throw and a cancel among them where the kind's step reads a cancel."""
    lines: list[str] = []
    bad: list[str] = []

    def of(counts: Counter, name: str) -> int:
        return sum(v for cb, v in counts.items() if cb.split("(")[0] == name)

    for kind, name in KINDS.items():
        if aim and name not in aim:
            continue
        n = of(mine, name)
        lines.append(f"inject: injections planned at an ask of a {kind} the model answers: {n}")
        if n < least:
            bad.append(f"inject: {n} injections were planned at an ask of a {kind}, and the bar needs {least}")
        throws, cancels, none = of(landed["throw"], name), of(landed["cancel"], name), of(landed["none"], name)
        lines.append(f"inject: refusals after the answer to an ask of a {kind}: {throws} throws that landed once "
                     f"the game had gone on, {cancels} cancels at the step's end; {none} at a step that put no ask")
        if not aim:
            continue
        if throws + cancels < least:
            bad.append(f"inject: {throws + cancels} refusals landed after the answer to an ask of a {kind}, and "
                       f"the bar needs {least}")
        if not throws or (name in CANCELLABLE and not cancels):
            bad.append(f"inject: {throws} throws and {cancels} cancels landed after the answer to an ask of a "
                       f"{kind}, and the bar needs one of each")
    return lines, bad


def total(games: dict[int, dict], key: str) -> int:
    return sum(g.get(key, 0) for g in games.values())


# the callbacks the fork's procedure reads a cancel from (V2Controller.CANCEL): an injection there may cancel
# and the steps of the seat's own that do (V2Controller.step), the cost part's among them, which is declined
CANCELLABLE = {"chooseTargetsFor", "payManaCost", "applyManaToCost", "confirmPayment", "announceRequirements",
               "chooseModeForAbility", "getCostDecisionMaker"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--inject", type=Path, required=True)
    ap.add_argument("--oracle", type=Path, required=True)
    ap.add_argument("--games", type=int, required=True)
    ap.add_argument("--statics", type=Path, required=True,
                    help="the proof's directory, which holds statics-inject/ and statics-oracle/")
    ap.add_argument("--aim", default="",
                    help="the callbacks the inject arm aimed its injections at (-Danvil.v2.proof.at): the kinds "
                         "are read for these alone, and a cancel is owed only where one of them reads a cancel")
    ap.add_argument("--least", type=int, default=1, help="the injections each kind read needs at the least")
    ap.add_argument("--require", action="store_true")
    a = ap.parse_args()

    arms = {name: read_arm(run) for name, run in (("inject", a.inject), ("oracle", a.oracle))}
    res = {name: results(run) for name, run in (("inject", a.inject), ("oracle", a.oracle))}
    bad: list[str] = []

    keys = ("asks", "fresh", "marked", "committed", "natural", "throws", "cancels", "ends", "skipped", "walked",
            "unclean", "diff_after_undo", "diff_at_ask", "reask_digest_diff")
    short = {"diff_after_undo": "after_undo", "diff_at_ask": "at_ask", "reask_digest_diff": "reask"}
    print(f"{'arm':<8}{'games':>6}" + "".join(f"{short.get(k, k):>11}" for k in keys))
    for name, (games, _, unread) in arms.items():
        print(f"{name:<8}{len(games):>6}" + "".join(f"{total(games, k):>11}" for k in keys))
        if unread:
            bad.append(f"{name}: {len(unread)} lines of the proof did not parse, the first: {unread[0][:160]}")
        if len(games) != a.games:
            bad.append(f"{name}: {len(games)} games of {a.games}")
        if len(res[name]) != a.games:
            bad.append(f"{name}: the harness recorded {len(res[name])} games of {a.games}")
        for k in ("unclean", "diff_after_undo", "reask_digest_diff"):
            if total(games, k):
                bad.append(f"{name}: {k} {total(games, k)}")
    inject, oracle = arms["inject"][0], arms["oracle"][0]
    print("inject arm's statuses:", dict(Counter(g["status"] for g in inject.values())))

    differ = []
    for i in sorted(set(inject) | set(oracle)):
        g, o = inject.get(i), oracle.get(i)
        if g is None or o is None:
            differ.append((i, "missing in the " + ("inject" if g is None else "oracle") + " arm"))
        elif g["seed"] != o["seed"]:
            differ.append((i, f"seed: inject {g['seed']} | oracle {o['seed']}"))
        elif (g["digest"], g["status"], g.get("fresh")) != (o["digest"], o["status"], o.get("fresh")):
            differ.append((i, f"inject {g['digest']} {g['status']} fresh {g.get('fresh')} turn {g.get('turn')}"
                              f" | oracle {o['digest']} {o['status']} fresh {o.get('fresh')} turn {o.get('turn')}"))
        elif res["inject"].get(i) != res["oracle"].get(i):
            differ.append((i, f"harness record: inject {res['inject'].get(i)} | oracle {res['oracle'].get(i)}"))
    same = len(set(inject) | set(oracle)) - len(differ)
    print(f"oracle against inject: {same} of {len(set(inject) | set(oracle))} games the same")
    for i, what in differ[:12]:
        print(f"    game {i}: {what}")
    if differ:
        bad.append(f"{len(differ)} games differ between the arms")
    # what an undo could leave that neither play nor the digest shows: the counters ids are drawn from and the
    # statics, as each game ends
    for key in TEXT:
        both = [i for i in inject if i in oracle]
        apart = [i for i in both if inject[i].get(key) != oracle[i].get(key) or inject[i].get(key) is None]
        print(f"{key} as the game ends: {len(both) - len(apart)} of {len(both)} games the same")
        if apart:
            bad.append(f"{len(apart)} games end on other {key} in the two arms, the first game {apart[0]}")
    # the static counters by name: an arm lists those of the classes its marks have seen, so the names in common
    # are compared, and a game with few in common is no comparison
    names: Counter = Counter()
    fewest, unread_games = None, []
    for i in sorted(set(inject) & set(oracle)):
        g, o = statics(a.statics / "statics-inject" / f"g{i}.txt"), statics(a.statics / "statics-oracle" / f"g{i}.txt")
        if g is None or o is None:
            unread_games.append(i)
            continue
        common = set(g) & set(o)
        fewest = len(common) if fewest is None else min(fewest, len(common))
        for name in common:
            if g[name] != o[name]:
                names[name] += 1
    print(f"static counters as the game ends: {len(set(inject) & set(oracle)) - len(unread_games)} games compared,"
          f" {fewest} names in common at the least, {len(names)} names differ")
    for name, n in names.most_common(12):
        print(f"    {n:>6} games  {name}")
    if unread_games:
        bad.append(f"{len(unread_games)} games have no list of static counters in an arm, the first game"
                   f" {unread_games[0]}")
    if names:
        bad.append(f"{len(names)} static counters end on other values in the two arms")
    if fewest is not None and fewest < 7:
        bad.append(f"a game's arms have {fewest} static counters in common")
    if same == 0:
        bad.append("no game is the same in both arms")

    if total(oracle, "natural") or total(oracle, "marked") != total(oracle, "committed"):
        bad.append(f"oracle: met a refusal ({total(oracle, 'marked')} actions, {total(oracle, 'committed')} committed)")
    if total(oracle, "committed") != total(inject, "committed"):
        bad.append(f"committed actions: inject {total(inject, 'committed')}, oracle {total(oracle, 'committed')}")
    if total(inject, "walked") == 0:
        bad.append("inject: the whole state was never walked")
    if total(inject, "natural") == 0:
        bad.append("inject: no refusal of the game's own")
    aim = {x for x in a.aim.split(",") if x}
    cancels_owed = not aim or bool(aim & CANCELLABLE)
    if total(inject, "throws") == 0 or (cancels_owed and total(inject, "cancels") == 0) or total(inject, "ends") == 0:
        bad.append(f"inject: throws {total(inject, 'throws')}, cancels {total(inject, 'cancels')},"
                   f" refusals at the end {total(inject, 'ends')}")
    refusals = (total(inject, "natural") + total(inject, "throws") + total(inject, "cancels")
                + total(inject, "ends"))
    if total(oracle, "skipped") != refusals:
        bad.append(f"oracle: skipped {total(oracle, 'skipped')} attempts where the inject arm undid {refusals}")
    if total(inject, "marked") != total(inject, "committed") + refusals:
        bad.append(f"inject: {total(inject, 'marked')} marked is not {total(inject, 'committed')} committed"
                   f" and {refusals} refused")

    # An action that stood after an injection landed is refused at its end by the proof. After a cancel the engine
    # took the empty answer for an answer. After a throw the engine swallowed a refusal, which in play would leave
    # a half-made action standing, so that one misses the bar (an independent review, 12-18).
    stood = {k: v for k, v in arms["inject"][1]["at"].items() if k.startswith("stood after")}
    swallowed = sum(v for k, v in stood.items() if k.startswith("stood after throw"))
    if swallowed:
        bad.append(f"inject: {swallowed} actions stood after a throw was injected into them")

    stock, framed = stock_counts(a.inject)
    mine, mixed, landed = at_model_asks(arms["inject"][1]["at"], stock)
    print(f"\ninject: injections planned at an ask the model answers: {sum(mine.values())} "
          f"({framed} frames read for the heuristic's answers on v2's seat)")
    for cb, n in sorted(mine.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {n:>8}  {cb}")
    if mixed:
        print("inject: injections at a callback the heuristic also answered on v2's seat, counted for neither:")
        for cb, n in sorted(mixed.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {n:>8}  {cb}  (stock: {stock[cb]})")
    if framed != len(inject):
        bad.append(f"inject: {framed} frames for {len(inject)} games, so what the heuristic answered is not known")
    if not sum(mine.values()):
        bad.append("inject: no injection was planned at an ask the model answers")
    lines, missed = read_kinds(mine, landed, aim, a.least)
    print("\n".join(lines))
    bad.extend(missed)
    for what, kind in (("throws that landed after the answer to an ask", "throw"),
                       ("cancels given after the answer to an ask", "cancel"),
                       ("refusals at a step of the seat's that put no ask", "none")):
        print(f"inject: {what}, by its callback: {sum(landed[kind].values())}")
        for cb, n in sorted(landed[kind].items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {n:>8}  {cb}")
    where = {k[len("landed at "):]: v for k, v in arms["inject"][1]["at"].items() if k.startswith("landed at ")}
    print(f"inject: where the throws after an answer landed: {sum(where.values())}")
    for k, v in sorted(where.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {v:>8}  {k}")

    for name in ("inject",):
        sums = arms[name][1]
        print(f"\n{name}: refusals by reason")
        for k, v in sums["why"].most_common(12):
            print(f"  {v:>8}  {k}")
        if sums["at"]:
            print(f"{name}: injections by place")
            for k, v in sorted(sums["at"].items(), key=lambda kv: (-kv[1], kv[0]))[:30]:
                print(f"  {v:>8}  {k}")
        print(f"{name}: actions that stood after an injection landed, each refused at its end: {sum(stood.values())}")
        for k, v in sorted(stood.items(), key=lambda kv: (-kv[1], kv[0])):
            print(f"  {v:>8}  {k}")
        after = {k: v for k, v in sums["field"].items() if k.startswith("after_undo")}
        print(f"{name}: fields that differ right after an undo: {len(after)}")
        for k, v in sorted(after.items(), key=lambda kv: -kv[1])[:20]:
            print(f"  {v:>8}  {k}")
        at_ask = Counter()
        for k, v in sums["field"].items():
            if k.startswith("at_ask "):
                at_ask[re.sub(r"<.*", "", k.split(" ", 2)[-1])] += v
        print(f"{name}: at the ask that follows an undo, the engine's loop has rebuilt (by field, top 15)")
        for k, v in at_ask.most_common(15):
            print(f"  {v:>8}  {k}")

    print()
    if bad:
        print("THE BAR IS MISSED:")
        for b in bad:
            print("  " + b)
    else:
        print("the bar is met")
    return 3 if (bad and a.require) else 0


if __name__ == "__main__":
    sys.exit(main())
