"""The read of the undo measurement (registry O-095 and O-100): prints, from the forkcheck runs that
`scripts/undo_measure_chain.sh` makes, the figures `docs/ops/undo-measurement-2026-12-16.md` quotes.

Usage: uv run python scripts/undo_measure_report.py [--proof DIR] [--noop DIR] [--real DIR] [--copydiff DIR]
           [--baseline DIR] [--top N]

Each DIR holds a `results.jsonl` (one row a game) and, for the undo runs, `undo-moments.csv` (one row a measured
moment). A run that was sharded holds the concatenation of its parts. Every figure is printed with its
denominator. Exit 0 unless `--require-identical` is given and the proof run is not identical to the baseline.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

FC = Path("data/forkcheck")
BASE = FC / "run-20261215-mergefix-baseline"  # ADR-0142
DIVERGENT = ("divergence", "outcome_mismatch")
csv.field_size_limit(sys.maxsize)


def load(d: Path) -> dict[int, dict]:
    out = {}
    for line in open(d / "results.jsonl"):
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        out[r["seed"]] = r
    return out


def opaque(d: Path, top: int) -> None:
    """What the snapshot met and could not compare (`opaque`) or compared beyond the memento's walk (`beyond`)."""
    f = d / "undo-opaque.txt"
    if not f.exists():
        return
    rows = [line.rstrip("\n").split("\t") for line in open(f)]
    for tag, title in (("beyond", "fields whose value the memento treats as a leaf and the snapshot walked"),
                       ("opaque", "fields whose value neither the memento nor the snapshot looks into")):
        sel = sorted(((int(r[0]), r[2]) for r in rows if len(r) == 3 and r[1] == tag), reverse=True)
        print(f"  {title}: {len(sel)} (encounters over all snapshots, field : class)")
        for n, name in sel[:top]:
            print(f"    {n:>11}  {name}")


def against(c: dict[int, dict], b: dict[int, dict], label: str) -> bool:
    common = sorted(set(c) & set(b))
    main = sum(c[s]["mainTraceHash"] == b[s]["mainTraceHash"] for s in common)
    fork = sum(c[s]["forkTraceHash"] == b[s]["forkTraceHash"] for s in common)
    status = sum(c[s]["status"] == b[s]["status"] for s in common)
    print(f"{label}: {len(c)} rows, {len(common)} in common with the baseline")
    print(f"  mainline trace hashes identical: {main}/{len(common)}")
    print(f"  copy trace hashes identical:     {fork}/{len(common)}")
    print(f"  status identical:                {status}/{len(common)}")
    print(f"  status mix: {dict(Counter(r['status'] for r in c.values()))}")
    for s in common:
        if c[s]["mainTraceHash"] != b[s]["mainTraceHash"] or c[s]["forkTraceHash"] != b[s]["forkTraceHash"]:
            print(f"  DIFF seed {s}: main {c[s]['mainTraceHash']} vs {b[s]['mainTraceHash']}, "
                  f"copy {c[s]['forkTraceHash']} vs {b[s]['forkTraceHash']}, "
                  f"status {c[s]['status']} vs {b[s]['status']}")
    return len(common) == len(b) == len(c) and main == fork == status == len(common)


def pct(v: list[float] | list[int], q: float) -> float:
    if not v:
        return float("nan")
    v = sorted(v)
    return v[min(len(v) - 1, int(q * len(v)))]


def times(rows: list[dict], col: str, label: str) -> None:
    v = [int(r[col]) / 1e6 for r in rows if r.get(col) not in (None, "", "-1")]
    if not v:
        return
    print(f"  {label}: n={len(v)} median {pct(v, 0.5):.2f} ms, p90 {pct(v, 0.9):.2f}, p99 {pct(v, 0.99):.2f}, "
          f"max {max(v):.1f}, mean {sum(v) / len(v):.2f}")


def kind_of(name: str) -> str:
    if "view:" in name:
        return "view"
    if name.startswith("blind:lazy "):
        return "lazy"
    if name.startswith("blind:"):
        return "beyond"
    return "walked"


def fields(rows: list[dict], key: str, sub: str, moments: int, top: int) -> None:
    by = defaultdict(lambda: [0, 0, 0])  # moments, occurrences, games
    for r in rows:
        for name, v in r[key][sub].items():
            by[name][0] += v[0]
            by[name][1] += v[1]
            by[name][2] += 1
    for cls in ("walked", "beyond", "lazy", "view"):
        names = sorted((n for n in by if kind_of(n) == cls), key=lambda n: (-by[n][0], n))
        print(f"  [{cls}] {len(names)} names")
        for n in names[:top]:
            m, occ, g = by[n]
            print(f"    {m:>8} moments ({100 * m / max(1, moments):6.2f}%) {occ:>9} occurrences {g:>4} games  {n}")
        if len(names) > top:
            print(f"    ... {len(names) - top} more")


def noop(d: Path, base: dict[int, dict], top: int) -> None:
    c = load(d)
    print("=" * 100)
    print(f"NO-OP MARK AND RESTORE IN THE MAINLINE  ({d})")
    against(c, base, "with a mark and a restore at every priority ask")
    rows = [r for r in c.values() if "undo" in r]
    tot = Counter()
    for r in rows:
        for k, v in r["undo"].items():
            if isinstance(v, int):
                tot[k] += v
    m = tot["moments"]
    print(f"  games {len(rows)}, priority asks {tot['events']}, measured moments {m}")
    for k in ("refused", "unclean", "problems", "rawProblems", "errors", "drawMoments", "draws",
              "instrDrawMoments", "textDiffMoments"):
        print(f"  {k}: {tot[k]}")
    print(f"  the memento alone (capture, restore): moments with any difference {tot['rawDiffMoments']}/{m}, "
          f"with one in what it walks outside the views {tot['rawGameDiffMoments']}/{m}")
    print(f"  the undo manager (markForRollback, rollbackTo): moments with any difference {tot['diffMoments']}/{m}, "
          f"with one in what the memento walks outside the views {tot['gameDiffMoments']}/{m}, "
          f"with one beyond the walk {tot['blindDiffMoments']}/{m}")
    print("  differing names, the memento alone:")
    fields(rows, "undo", "rawFields", m, top)
    print("  differing names, the undo manager:")
    fields(rows, "undo", "fields", m, top)
    mom = [r for r in csv.DictReader(open(d / "undo-moments.csv")) if r["mode"] == "noop"]
    print(f"  moment rows {len(mom)}")
    times(mom, "raw_mark_ns", "GameMemento.capture")
    times(mom, "raw_restore_ns", "GameMemento.restore")
    times(mom, "mark_ns", "UndoManager.markForRollback")
    times(mom, "restore_ns", "UndoManager.rollbackTo")
    obj = [int(r["objects"]) for r in mom if r["objects"] not in ("", "0")]
    print(f"  objects in a mark: median {pct(obj, 0.5):.0f}, p99 {pct(obj, 0.99):.0f}, max {max(obj)}")
    per_game = defaultdict(float)
    for r in mom:
        per_game[r["seed"]] += (int(r["mark_ns"]) + max(0, int(r["restore_ns"]))) / 1e9
    v = list(per_game.values())
    print(f"  a game's marks and rollbacks together: median {pct(v, 0.5):.1f} s, p99 {pct(v, 0.99):.1f} s; "
          f"asks a game: median {pct([r['undo']['events'] for r in rows], 0.5)}")
    opaque(d, top)


def step_class(kind: str) -> str:
    k = kind.split(":", 1)[1] if ":" in kind else kind
    parts = k.split("+")
    for name in ("attack", "block", "cast", "land", "resolve"):
        if name in parts:
            return name if name in ("attack", "block") else ("cast" if "cast" in parts else name)
    if "turn" in parts:
        return "turn"
    if "phase" in parts:
        return "phase"
    return "pass"


def real(d: Path, base: dict[int, dict], top: int) -> None:
    c = load(d)
    print("=" * 100)
    print(f"ROLLBACK OF A PLAYED STEP, IN A COPY  ({d})")
    against(c, base, "with a copy and a rollback at every Nth priority ask")
    rows = [r for r in c.values() if "real" in r]
    tot = Counter()
    kinds = defaultdict(lambda: [0] * 5)
    statics = Counter()
    errors = Counter()
    for r in rows:
        for k, v in r["real"].items():
            if isinstance(v, int):
                tot[k] += v
        for k, v in r["real"]["kinds"].items():
            for i in range(5):
                kinds[k][i] += v[i]
        for k, v in r["real"]["statics"].items():
            statics[k] += v
        if r["real"]["firstError"]:
            errors[r["real"]["firstError"][:160]] += 1
    m = tot["measured"]
    print(f"  games {len(rows)}, priority asks {tot['events']}, copies tried {tot['attempts']}, "
          f"steps measured {m}")
    for k in ("copyCrash", "refused", "unclean", "errors", "textDiffMoments", "restoreDraws"):
        print(f"  {k}: {tot[k]}")
    for e, n in errors.most_common(5):
        print(f"    first error in {n} games: {e}")
    print(f"  steps with a difference in what the memento walks, outside the views: {tot['gameDiffMoments']}/{m}")
    print(f"  steps with a difference beyond the memento's walk: {tot['blindDiffMoments']}/{m} "
          f"({100 * tot['blindDiffMoments'] / max(1, m):.2f}%)")
    print(f"  steps that drew from the random stream: {tot['drawSteps']}/{m} "
          f"({100 * tot['drawSteps'] / max(1, m):.2f}%), {tot['draws']} draws")
    print(f"  replays: {tot['replayed']} played again, {tot['replayMatch']} reached the same digest "
          f"({tot['replayed'] - tot['replayMatch']} did not)")
    print("  by span and kind of step: steps, walked-differs, beyond-differs, replayed, replay same")
    for k in sorted(kinds):
        v = kinds[k]
        print(f"    {k:<36} {v[0]:>7} {v[1]:>5} {v[4]:>7} {v[2]:>7} {v[3]:>7}")
    cls = defaultdict(lambda: [0] * 5)
    for k, v in kinds.items():
        for i in range(5):
            cls[step_class(k)][i] += v[i]
    print("  by class of step (attack and block first, then cast, land, resolve, turn, phase, pass):")
    for k in sorted(cls):
        v = cls[k]
        print(f"    {k:<10} steps {v[0]:>7}  walked-differs {v[1]:>5}  beyond-differs {v[4]:>7} "
              f"({100 * v[4] / max(1, v[0]):5.1f}%)  replayed {v[2]:>7}  replay differs {v[2] - v[3]:>6} "
              f"({100 * (v[2] - v[3]) / max(1, v[2]):5.2f}%)")
    print(f"  static counters that moved inside a step, of {m} steps:")
    for k, v in statics.most_common():
        print(f"    {v:>8} ({100 * v / max(1, m):6.2f}%)  {k}")
    print("  differing names:")
    fields(rows, "real", "fields", m, top)
    mom = [r for r in csv.DictReader(open(d / "undo-moments.csv")) if r["mode"] == "real"]
    print(f"  moment rows {len(mom)}")
    times(mom, "mark_ns", "UndoManager.markForRollback, in a copy")
    times(mom, "restore_ns", "UndoManager.rollbackTo, in a copy")
    # the replays that differed, against what lay beyond the memento's walk at that step
    table = Counter()
    for r in mom:
        if not r["replay"]:
            continue
        names = [n for n in (r["names"] or "").split("|") if n and not n.startswith("blind:lazy ")]
        combat = any("Combat." in n for n in names)
        other = int(r["nblind"]) > 0
        table[(r["replay"], "combat" if combat else ("other-beyond" if other else "none"))] += 1
    print("  replay result against what differed beyond the walk at the step (combat = a Combat.* name other "
          "than a lazy one; the names column is cut at 600 characters):")
    for key in sorted(table):
        print(f"    replay {'same  ' if key[0] == '1' else 'differs'}  {key[1]:<13} {table[key]}")
    with_draws = Counter((r["replay"], int(r["draws"]) > 0) for r in mom if r["replay"])
    print(f"  replay result against a random draw inside the step: "
          f"{ {('same' if k[0] == '1' else 'differs') + (' draws' if k[1] else ' no-draw'): v for k, v in sorted(with_draws.items())} }")
    opaque(d, top)


def copydiff(d: Path, base: dict[int, dict], top: int) -> None:
    c = load(d)
    print("=" * 100)
    print(f"THE COPY AGAINST ITS MAINLINE AT THE FORK POINT  ({d})")
    against(c, base, "with the comparison on")
    rows = [r for r in c.values() if "copydiff" in r and r["copydiff"]["done"]]
    div = [r for r in rows if r["status"] in DIVERGENT]
    cln = [r for r in rows if r["status"] == "clean"]
    errs = [r for r in c.values() if "copydiff" in r and r["copydiff"]["error"]]
    print(f"  games compared {len(rows)} (clean {len(cln)}, divergent {len(div)}), "
          f"comparison errors {len(errs)}")
    for r in errs[:3]:
        print(f"    seed {r['seed']}: {r['copydiff']['error'][:200]}")
    for key in ("pairs", "mainObjects", "copyObjects", "aiMemory"):
        v = [r["copydiff"][key] for r in rows]
        dv = [r["copydiff"][key] for r in div]
        cv = [r["copydiff"][key] for r in cln]
        print(f"  {key}: median {pct(v, 0.5)}, clean mean {sum(cv) / max(1, len(cv)):.1f}, "
              f"divergent mean {sum(dv) / max(1, len(dv)):.1f}")
    nz_c = sum(r["copydiff"]["aiMemory"] > 0 for r in cln)
    nz_d = sum(r["copydiff"]["aiMemory"] > 0 for r in div)
    print(f"  the mainline's AI card memory is not empty at the fork in {nz_d}/{len(div)} divergent and "
          f"{nz_c}/{len(cln)} clean games (the copy's is always empty)")
    games = Counter()
    occ = Counter()
    gd = Counter()
    gc = Counter()
    for r in rows:
        for name, n in r["copydiff"]["fields"].items():
            games[name] += 1
            occ[name] += n
            if r["status"] in DIVERGENT:
                gd[name] += 1
            elif r["status"] == "clean":
                gc[name] += 1
    def where(n: str) -> str:
        if n.startswith("view:"):
            return "view"
        if n.endswith("[detached]"):
            return "detached"
        return "alias" if n.endswith(":alias") else "game"

    titles = {
        "game": "on objects that are in their games",
        "alias": "one object held by both games",
        "detached": "under a card object that is in neither game (a last-known-information copy, an earlier object)",
        "view": "in the view layer",
    }
    print(f"  differing names: {len(games)}; in every compared game: {sum(v == len(rows) for v in games.values())}")
    for w, title in titles.items():
        names = sorted((n for n in games if where(n) == w), key=lambda n: (-games[n], n))
        every = sum(games[n] == len(rows) for n in names)
        print(f"  [{w}] {title}: {len(names)} names, {every} of them in every game")
        print("    games (of all), occurrences, divergent games, clean games, name")
        for name in names:
            print(f"    {games[name]:>4} {occ[name]:>8} {gd[name]:>3}/{len(div)} {gc[name]:>4}/{len(cln)}  {name}")
    print("  names on objects in their games, by how much more often they differ in a divergent game than in a "
          "clean one (rate divergent - rate clean):")
    live = [n for n in games if where(n) in ("game", "alias")]
    lift = sorted(live, key=lambda n: -(gd[n] / max(1, len(div)) - gc[n] / max(1, len(cln))))
    for name in lift[:top]:
        rd, rc = gd[name] / max(1, len(div)), gc[name] / max(1, len(cln))
        print(f"    {100 * rd:6.1f}% vs {100 * rc:6.1f}%  ({gd[name]}/{len(div)} vs {gc[name]}/{len(cln)})  {name}")
    only_div = [n for n in live if gc[n] == 0 and gd[n] > 0]
    print(f"  names on objects in their games that differ in a divergent game and in no clean one: {len(only_div)}")
    for name in sorted(only_div, key=lambda n: -gd[n]):
        print(f"    {gd[name]}/{len(div)}  {name}")
    always = {n for n in live if games[n] == len(rows)}
    covered = sum(any(n in r["copydiff"]["fields"] for n in only_div) for r in div)
    print(f"  divergent games with at least one such name: {covered}/{len(div)}")
    extra_d = [sum(1 for n in r["copydiff"]["fields"] if n in live and n not in always) for r in div]
    extra_c = [sum(1 for n in r["copydiff"]["fields"] if n in live and n not in always) for r in cln]
    print(f"  names a game has beyond the {len(always)} every game has: divergent median {pct(extra_d, 0.5)}, "
          f"clean median {pct(extra_c, 0.5)}")
    unp = Counter()
    for r in rows:
        for name, n in r["copydiff"]["unpaired"].items():
            unp[name] += n
    print("  not compared (occurrences over all games):")
    for name, n in unp.most_common(top):
        print(f"    {n:>9}  {name}")


def load_shards(d: Path) -> dict[int, dict]:
    out = {}
    for f in sorted(d.glob("shard-*/results.jsonl")) or [d / "results.jsonl"]:
        for line in open(f):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            out[r["seed"]] = r
    return out


def diag(prefix: str, real_dir: Path, base: dict[int, dict]) -> None:
    """The three diagnostic replays of games whose mainline changed under the rolled-back-step measurement."""
    ref = load_shards(real_dir)
    print("=" * 100)
    print(f"WHAT A COPY'S PLAY LEAVES IN THE MAINLINE  ({prefix}-*)")
    for name, what in (("noplay", "the copy made, ended and dropped; nothing played"),
                       ("playonly", "the step played in the copy; no mark, rollback or second play"),
                       ("statics", "the full measurement with the static counters put back"),
                       ("nostack", "the full measurement on copies made without the stack"),
                       ("playonly-nostack", "the step played in a copy made without the stack; no rollback"),
                       ("unshare", "the full measurement, the copy's hidden-keyword lists made its own"),
                       ("unshare-playonly", "the step played in a copy whose hidden-keyword lists are its own; "
                                            "no rollback; the mainline snapshotted around each copy"),
                       ("maindiff-playonly", "the step played in the copy; no rollback; the mainline snapshotted "
                                             "around each copy"),
                       ("maindiff-noplay", "the copy made, ended and dropped; nothing played; the mainline "
                                           "snapshotted around each copy")):
        d = Path(f"{prefix}-{name}")
        if not (d / "results.jsonl").exists():
            continue
        c = load(d)
        same_base = sum(c[s]["mainTraceHash"] == base[s]["mainTraceHash"] for s in c)
        in_ref = [s for s in c if s in ref]
        ref_changed = sum(ref[s]["mainTraceHash"] != base[s]["mainTraceHash"] for s in in_ref)
        same_ref = sum(c[s]["mainTraceHash"] == ref[s]["mainTraceHash"] for s in in_ref)
        copies = sum(r["real"]["attempts"] for r in c.values())
        print(f"{name}: {what}")
        print(f"  games {len(c)}, copies made {copies}; of them {ref_changed}/{len(in_ref)} had a changed mainline "
              f"under the measurement")
        print(f"  mainline trace hash identical to the baseline's: {same_base}/{len(c)}")
        print(f"  mainline trace hash identical to the measurement's: {same_ref}/{len(in_ref)}")
        if name == "statics":
            a = sum(r["real"]["replayed"] for r in c.values())
            m = sum(r["real"]["replayMatch"] for r in c.values())
            ra = sum(ref[s]["real"]["replayed"] for s in in_ref)
            rm = sum(ref[s]["real"]["replayMatch"] for s in in_ref)
            print(f"  steps played again {a}, same digest {m}; without the counters put back {ra} and {rm}")
        if name == "unshare":
            a = sum(r["real"]["replayed"] for r in c.values())
            m = sum(r["real"]["replayMatch"] for r in c.values())
            ra = sum(ref[s]["real"]["replayed"] for s in in_ref)
            rm = sum(ref[s]["real"]["replayMatch"] for s in in_ref)
            same_copy = sum(c[s]["forkTraceHash"] == base[s]["forkTraceHash"] for s in c)
            print(f"  copy trace hash identical to the baseline's: {same_copy}/{len(c)}")
            print(f"  steps played again {a}, same digest {m}; with the lists shared {ra} and {rm}")
        if any(r["real"].get("unshare") for r in c.values()):
            print(f"  hidden-keyword lists replaced in the copies: {sum(r['real']['unshared'] for r in c.values())}")
        if any(r["real"].get("mainDiff") for r in c.values()):
            main_fields(list(c.values()), 400)
        for s in sorted(c):
            print(f"    seed {s}: main {c[s]['mainTraceHash']} baseline {base[s]['mainTraceHash']} "
                  f"measurement {ref[s]['mainTraceHash'] if s in ref else '-'} status {c[s]['status']}")


def main_fields(rows: list[dict], top: int, changed: set[int] | None = None) -> None:
    """What differs in the mainline's own objects between a snapshot before a copy and one after it is dropped."""
    checked = sum(r["real"]["mainChecked"] for r in rows)
    steps = sum(r["real"]["mainDiffSteps"] for r in rows)
    print(f"  copies around which the mainline was snapshotted: {checked}; with a difference in the mainline: {steps}")
    by: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for r in rows:
        for name, v in r["real"]["mainFields"].items():
            by[name][0] += v[0]
            by[name][1] += v[1]
            by[name][2] += 1
            if changed is not None and r["seed"] in changed:
                by[name][3] += 1
    tail = f", games of them among the {len(changed)} whose mainline changed" if changed is not None else ""
    print(f"  names (copies, occurrences, games{tail}):")
    for name, v in sorted(by.items(), key=lambda kv: (-kv[1][0], kv[0]))[:top]:
        extra = f" {v[3]:>4}" if changed is not None else ""
        print(f"    {v[0]:>7} {v[1]:>9} {v[2]:>4}{extra}  {name}")


def maindiff(d: Path, base: dict[int, dict], top: int) -> None:
    """A pass that plays a step in a copy at every Nth priority ask and snapshots the mainline around each copy."""
    c = load(d)
    print("=" * 100)
    print(f"WHAT A COPY AND ITS PLAY CHANGE IN THE MAINLINE'S OBJECTS  ({d})")
    against(c, base, "a played copy at every Nth priority ask, no rollback")
    changed = {s for s in c if s in base and c[s]["mainTraceHash"] != base[s]["mainTraceHash"]}
    print(f"  games {len(c)}, copies made {sum(r['real']['attempts'] for r in c.values())}, "
          f"copy crashes {sum(r['real']['copyCrash'] for r in c.values())}, "
          f"errors {sum(r['real']['errors'] for r in c.values())}")
    print(f"  seeds whose mainline changed: {sorted(changed)}")
    main_fields(list(c.values()), top, changed)
    kw = "content Card.hiddenExtrinsicKeywords[]<ArrayList>"
    with_kw = {r["seed"] for r in c.values() if kw in r["real"]["mainFields"]}
    print(f"  games with '{kw}': {len(with_kw)}; of them with a changed mainline {len(with_kw & changed)}; "
          f"changed mainlines without it {len(changed - with_kw)}")
    print(f"    with the name and an unchanged mainline: {sorted(with_kw - changed)}")


def mainline(d: Path, base: dict[int, dict]) -> None:
    """Whether the mainline's trace depends on what its copy played: a run whose copy plays another game."""
    c = load(d)
    common = sorted(set(c) & set(base))
    print("=" * 100)
    print(f"THE MAINLINE UNDER A COPY THAT PLAYS ANOTHER GAME  ({d})")
    print(f"  games {len(c)}, in common with the baseline {len(common)}")
    changed = [s for s in common if c[s]["mainTraceHash"] != base[s]["mainTraceHash"]]
    print(f"  mainline trace hash identical to the baseline's: {len(common) - len(changed)}/{len(common)}")
    for label, pick in (("divergent in the baseline", lambda r: r["status"] in DIVERGENT),
                        ("clean in the baseline", lambda r: r["status"] == "clean"),
                        ("other in the baseline", lambda r: r["status"] not in DIVERGENT and r["status"] != "clean")):
        grp = [s for s in common if pick(base[s])]
        ch = [s for s in grp if s in set(changed)]
        print(f"  {label}: mainline changed in {len(ch)}/{len(grp)}")
    print(f"  seeds whose mainline changed: {changed}")
    print(f"  status mix here: {dict(Counter(r['status'] for r in c.values()))}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--proof", default=str(FC / "run-20261216-undo-proof"))
    ap.add_argument("--noop", default=str(FC / "run-20261216-undo-noop"))
    ap.add_argument("--real", default=str(FC / "run-20261216-undo-real"))
    ap.add_argument("--copydiff", default=str(FC / "run-20261216-undo-copydiff"))
    ap.add_argument("--baseline", default=str(BASE))
    ap.add_argument("--top", type=int, default=60)
    ap.add_argument("--mainline", help="a run whose copy plays another game; prints its read and nothing else")
    ap.add_argument("--diag", help="the prefix of the diagnostic runs; prints their read and nothing else")
    ap.add_argument("--maindiff", help="a pass with the mainline snapshotted around each copy; prints its read "
                                       "and nothing else")
    ap.add_argument("--real-shards", default=str(FC / "run-20261216-undo-real"),
                    help="the rolled-back-step run the diagnostics are compared with")
    ap.add_argument("--require-identical", action="store_true",
                    help="exit 1 unless the proof run has the baseline's rows and every hash and status is identical")
    a = ap.parse_args()
    base = load(Path(a.baseline))
    if a.mainline:
        mainline(Path(a.mainline), base)
        return
    if a.diag:
        diag(a.diag, Path(a.real_shards), base)
        return
    if a.maindiff:
        maindiff(Path(a.maindiff), base, a.top)
        return
    if (Path(a.proof) / "results.jsonl").exists():
        print("=" * 100)
        print(f"PROOF, EVERY FLAG OFF  ({a.proof})")
        same = against(load(Path(a.proof)), base, "flags off")
        print(f"  PROOF {'IDENTICAL' if same else 'NOT IDENTICAL'}")
        if a.require_identical and not same:
            sys.exit(1)
    elif a.require_identical:
        sys.exit(1)
    if (Path(a.noop) / "results.jsonl").exists():
        noop(Path(a.noop), base, a.top)
    if (Path(a.real) / "results.jsonl").exists():
        real(Path(a.real), base, a.top)
    if (Path(a.copydiff) / "results.jsonl").exists():
        copydiff(Path(a.copydiff), base, a.top)


if __name__ == "__main__":
    main()
