"""The report of the event subscriber's smoke (scripts/b1_event_smoke.sh; m14-plan.md, Build 1).

Reads the two arms named in <dir>/arms.txt, the same games with the subscriber off and on, and prints:
whether the two arms are the same games; the frame's raw and compressed bytes with and without events;
events a game by kind; the longest run of events between two asks and the longest history window; the
workers' memory; and the games an hour. The history window is the turn of an ask and the turn before
it (contracts 3.3.3, two seats), counted once with every kind and once with the kinds events.yaml marks
as history. A window here counts every such event, whoever may see it, so it is an upper bound on what
one seat reads.

    uv run python scripts/b1_event_smoke_report.py data/runs/m14-b1/event-smoke
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml
import zstandard

REPO = Path(__file__).resolve().parent.parent
# what a game row holds beside wall time: the game itself, by the harness's own fields
SAME_KEYS = ("seed", "turns", "windows", "first", "decks", "profiles")


def arms(d: Path) -> dict[str, dict]:
    out = {}
    for line in (d / "arms.txt").read_text().splitlines():
        arm, run, *_, ts0, ts1 = line.split()
        wall = (datetime.fromisoformat(ts1) - datetime.fromisoformat(ts0)).total_seconds()
        out[arm] = {"run": REPO / run, "wall": wall, "ts0": ts0, "ts1": ts1}
    return out


def games(run: Path) -> dict[int, dict]:
    out = {}
    for p in sorted(run.glob("workers/inv-*/games.jsonl")):
        for line in p.open():
            r = json.loads(line)
            out[r["i"]] = r
    return out


def frames(run: Path):
    dctx = zstandard.ZstdDecompressor()
    for p in sorted(run.glob("workers/inv-*/obs.idx.jsonl")):
        with (p.parent / "obs.zst").open("rb") as f:
            for line in p.open():
                r = json.loads(line)
                f.seek(r["off"])
                yield r, dctx.decompress(f.read(r["clen"]), max_output_size=r["rlen"])


def pct(xs: list[int], q: float) -> int:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else 0


def main() -> None:
    d = Path(sys.argv[1])
    a = arms(d)
    kinds = yaml.safe_load((REPO / "anvil/v2/contract/events.yaml").read_text())
    history = {k for k, v in kinds["bus"].items() if v.get("history")}
    g_off, g_on = games(a["off"]["run"]), games(a["on"]["run"])
    same = sum(1 for i in g_off if i in g_on and all(g_off[i].get(k) == g_on[i].get(k) for k in SAME_KEYS))
    print(f"games: {len(g_off)} off, {len(g_on)} on; the same game by {', '.join(SAME_KEYS)}: {same}/{len(g_off)}")

    # the subscriber only reads: with its records taken out, an arm's frame is the other arm's
    def body(run: Path) -> dict[int, list[bytes]]:
        out = {}
        for r, raw in frames(run):
            out[r["g"]] = [x for x in raw.split(b"\n") if x and not x.startswith((b'{"k":"ev"', b'{"k":"end"'))]
        return out

    b_off, b_on = body(a["off"]["run"]), body(a["on"]["run"])
    alike = sum(1 for g in b_off if b_on.get(g) == b_off[g])
    if "off2" in a:
        # the null: the off arm launched again. A game it does not repeat is not the subscriber's doing.
        b_null = body(a["off2"]["run"])
        unstable = sorted(g for g in b_off if b_null.get(g) != b_off[g])
        moved = sorted(g for g in b_off if b_on.get(g) != b_off[g])
        print(f"null, the off arm launched twice: {len(b_off) - len(unstable)}/{len(b_off)} frames the same; "
              f"games that differ: {unstable}")
        print(f"games that differ with the subscriber on: {moved}; of them not in the null: "
              f"{sorted(set(moved) - set(unstable))}")
    print(f"frames with the event records taken out (and the end record, which holds wall time): "
          f"{alike}/{len(b_off)} the same in both arms")

    size = {}
    for arm in ("off", "on"):
        raw = comp = n = 0
        for r, _ in frames(a[arm]["run"]):
            raw, comp, n = raw + r["rlen"], comp + r["clen"], n + 1
        size[arm] = (raw / n, comp / n)
        print(f"frame, events {arm}: {raw / n / 1e6:.2f} MB raw and {comp / n / 1e3:.1f} KB compressed a game ({n} games)")
    print(f"events add {100 * (size['on'][0] / size['off'][0] - 1):.1f}% to the raw frame and "
          f"{100 * (size['on'][1] / size['off'][1] - 1):.1f}% to the compressed one")

    by_kind: Counter = Counter()
    ev_bytes = n_games = n_asks = 0
    runs_between: list[int] = []
    win_all: list[int] = []
    win_hist: list[int] = []
    per_game: list[int] = []
    for _, raw in frames(a["on"]["run"]):
        n_games += 1
        per_turn_all: Counter = Counter()
        per_turn_hist: Counter = Counter()
        run_len = n_ev = 0
        for line in raw.split(b"\n"):
            if not line:
                continue
            if line.startswith(b'{"k":"ev"'):
                e = json.loads(line)
                by_kind[e["kind"]] += 1
                ev_bytes += len(line) + 1
                n_ev += 1
                run_len += 1
                per_turn_all[e["t"]] += 1
                if e["kind"] in history:
                    per_turn_hist[e["t"]] += 1
            elif line.startswith(b'{"k":"dec"'):
                # the turn is early in the record; the observation is not parsed
                head = line[:120].decode("utf-8", "replace")
                t = int(head.split('"t":', 1)[1].split(",", 1)[0])
                n_asks += 1
                runs_between.append(run_len)
                run_len = 0
                win_all.append(per_turn_all[t] + per_turn_all[t - 1])
                win_hist.append(per_turn_hist[t] + per_turn_hist[t - 1])
        per_game.append(n_ev)
    total = sum(by_kind.values())
    print(f"events: {total / n_games:.0f} a game (median {statistics.median(per_game):.0f}, most {max(per_game)}), "
          f"{n_asks / n_games:.0f} asks a game, {ev_bytes / n_games / 1e3:.0f} KB of raw event records a game")
    print("events a game by kind: " + ", ".join(f"{k} {n / n_games:.0f}" for k, n in by_kind.most_common(12))
          + f", and {len(by_kind) - 12} more kinds" * (len(by_kind) > 12))
    unknown = sorted(set(by_kind) - set(kinds["bus"]))
    print(f"kinds fired: {len(by_kind)} of the bus's {len(kinds['bus'])}; kinds not in events.yaml: {unknown or 'none'}")
    print(f"longest run of events between two asks: {max(runs_between)} (p99 {pct(runs_between, 0.99)}, median {pct(runs_between, 0.5)})")
    print(f"history window at an ask, every kind: most {max(win_all)}, p99 {pct(win_all, 0.99)}, median {pct(win_all, 0.5)}")
    print(f"history window at an ask, history kinds only: most {max(win_hist)}, p99 {pct(win_hist, 0.99)}, median {pct(win_hist, 0.5)}")

    for arm in ("off", "on"):
        g = games(a[arm]["run"])
        ms = [r["ms"] for r in g.values()]
        print(f"time, events {arm}: {statistics.mean(ms):.0f} ms a game in play (median {statistics.median(ms):.0f}); "
              f"{a[arm]['wall']:.0f} s of wall for {len(g)} games, {3600 * len(g) / a[arm]['wall']:.0f} games an hour with JVM starts")
    mem = sorted(d.glob("memory.jsonl"))
    if mem:
        for arm in ("off", "on"):
            peak = 0.0
            for line in mem[0].open():
                r = json.loads(line)
                # the watchdog's stamp has no zone; the arm's stamps are local time with one
                if a[arm]["ts0"][:19] <= r["ts"] <= a[arm]["ts1"][:19] and r["count"].get("java"):
                    peak = max(peak, r["rss_mb"]["java"] / r["count"]["java"])
            print(f"memory, events {arm}: {peak:.0f} MB resident a worker JVM at the highest sample")
    else:
        print("memory: no memory.jsonl beside the arms (the run was not launched through anvil.runs)")


if __name__ == "__main__":
    main()
