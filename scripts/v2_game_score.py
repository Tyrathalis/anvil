"""Score v2 runs through `anvil.outcome` (ADR-0141, point 8; `O-093`, `O-078`).

Prints the mean score of the seats one answerer played, with its standard
error over games and clustered by matchup, and beside it the games by kind,
the caps by reason, the voids by cause and the games a fault answered in.
Then the split of the score's variance into game, deck and run.

A positional argument is one **fit**: the runs of one checkpoint, joined by
commas (a read is usually one run a seat). Several fits of one recipe are
given as several arguments, and the split then has a run source. A run that
wrote v2 frames is read from them; an old-bridge run is read from its
`games.jsonl`, by the same module.

With `--against`, prints the paired difference from the reference joined on
seed, decks and seat, the same difference restated with every lost game
counted against the first side, and the split of the difference. One
reference is paired with every fit; several are paired with the fits in order.

    uv run python scripts/v2_game_score.py data/runs/<frames> --answerer stock
    uv run python scripts/v2_game_score.py <fit1-s0>,<fit1-s1> <fit2-s0>,<fit2-s1> --against <ref-s0>,<ref-s1>
"""

from __future__ import annotations

import argparse
import json
import math

from anvil.v2 import reads, variance


def load(fit: str, source: str) -> list[reads.GameEnd]:
    return [g for run in fit.split(",") if run for g in reads.run_ends(run, source)]


def tally_line(name: str, t: dict) -> str:
    return (f"{name}: {t['games']} games, {t['scored']} scored; kinds {t['kinds']}; caps {t['caps'] or 'none'}; "
            f"voids {t['voids'] or 'none'}; stops {t['stops'] or 'none'}; "
            f"faulted games {t['faulted_games']}" + (f" ({t['faults']})" if t["faults"] else "")
            + (f"; games with an ask handed over {t['handed_games']} ({t['handed']})" if t["handed"] else ""))


def report(fits: list[str], against: list[str], answerer: str, unit: str, source: str) -> dict:
    """Everything the script prints, as data."""
    if against and len(against) not in (1, len(fits)):
        raise SystemExit("--against takes one reference, or one for each fit")
    games = {fit: load(fit, source) for fit in fits}
    if len(games) != len(fits):
        raise SystemExit("a fit is given twice")
    out: dict = {"answerer": answerer, "unit": unit, "fits": {f: reads.seat_scores(g, answerer) for f, g in games.items()}}
    rows = {f: reads.seat_rows(g, answerer)[0] for f, g in games.items()}
    out["pooled"] = reads.pooled(rows, unit)
    if against:
        refs = {ref: load(ref, source) for ref in set(against)}
        pairs, infos = {}, {}
        for i, fit in enumerate(fits):
            ref = against[i if len(against) > 1 else 0]
            pairs[fit], infos[fit] = reads.paired_rows(games[fit], refs[ref], answerer)
            infos[fit]["against"] = ref
        out["paired"] = {"pooled": reads.pooled(pairs, unit), "by_fit": infos,
                         "shared_reference": len(against) == 1 and len(fits) > 1}
    return out


def _json_safe(x):
    if isinstance(x, float) and not math.isfinite(x):
        return None
    if isinstance(x, dict):
        return {str(k): _json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_json_safe(v) for v in x]
    return x


def _decks(fig: dict, scale: float = 1.0, unit: str = "") -> str:
    """A figure's error with the decks as a sample, and the short error where rows share keys."""
    se = fig.get("se_decks")
    out = (f"; +/- {scale * se:.{2 if unit else 4}f}{unit} with the decks as a sample" if se is not None and math.isfinite(se)
           else "; no error with the decks as a sample")
    if fig.get("se_rows") is not None:
        out += (f"; a key two fits share is one draw (+/- {scale * fig['se_rows']:.{2 if unit else 4}f}{unit} taking "
                "the rows as independent, which is short)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fits", nargs="+", help="one fit each: its runs joined by commas")
    ap.add_argument("--against", nargs="+", default=[], help="the reference's runs joined by commas")
    ap.add_argument("--answerer", default="model", help="whose seats to score (the game record's `ans`)")
    ap.add_argument("--unit", default="deck", choices=("deck", "matchup", "opponent"),
                    help="what a deck group of the variance split is: the read seat's deck, the matchup, or the "
                         "deck it faced")
    ap.add_argument("--source", default="auto", choices=("auto", "frames", "rows"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    out = report(args.fits, args.against, args.answerer, args.unit, args.source)
    if args.json:
        print(json.dumps(_json_safe(out), indent=1))
        return 0
    for fit, s in out["fits"].items():
        print(tally_line(fit, s["tally"]))
        if s["n"]:
            print(f"  the {args.answerer} seat's score: {s['mean']:.4f} +/- {s['se']:.4f} over {s['n']} games "
                  f"(+/- {s['se_matchup']:.4f} clustered on {s['matchups']} matchups{_decks(s)})")
        if s["no_single_seat"]:
            print(f"  {s['no_single_seat']} games have no single {args.answerer} seat and are not in the figure")
    p = out["pooled"]
    if len(out["fits"]) > 1 and p["n"]:
        print(f"the {len(out['fits'])} fits pooled: {p['mean']:.4f} +/- {p['se']:.4f} over {p['n']} games{_decks(p)}")
    if p["n"]:
        print("\n".join(variance.lines(p["split"], args.unit, 100, "score, in points")))
    if args.against:
        for fit, info in out["paired"]["by_fit"].items():
            f = out["paired"]["pooled"]["by_run"][fit]
            r = info["restated"]
            print(f"{fit} paired with {info['against']}: {100 * f['mean']:+.2f} +/- {100 * f['se']:.2f}pp over "
                  f"{f['n']} pairs (+/- {100 * f['se_matchup']:.2f}pp clustered on {f['matchups']} matchups"
                  f"{_decks(f, 100, 'pp')}), "
                  f"t {reads.t_of(f):+.2f}; joined {info['joined']}, only here {info['only_a']}, only there "
                  f"{info['only_b']}, unscored in {info['unscored_in'] or 'neither'}")
            print(f"  restated with every lost game against it: {100 * r['mean']:+.2f} +/- {100 * r['se']:.2f}pp "
                  f"over {r['n']} keys, t {reads.t_of(r):+.2f}; counted against {r['counted_against'] or 'nothing'}")
            ia, ib = info["identity"]["a"], info["identity"]["b"]
            if ia != ib:
                print(f"  the sides differ in what they state of the engine, pool or format: {ia} against {ib}")
        q = out["paired"]["pooled"]
        if len(out["fits"]) > 1 and q["n"]:
            print(f"the {len(out['fits'])} pairings pooled: {100 * q['mean']:+.2f} +/- {100 * q['se']:.2f}pp over "
                  f"{q['n']} pairs, t {reads.t_of(q):+.2f}{_decks(q, 100, 'pp')}")
            if out["paired"]["shared_reference"]:
                print("  every fit is paired with one reference, so the run source below is the fits' alone")
        if q["n"]:
            print("\n".join(variance.lines(q["split"], args.unit, 100, "paired difference, in points")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
