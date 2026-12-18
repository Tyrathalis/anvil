"""Score a run of v2 frames through `anvil.outcome` (ADR-0141, point 8; `O-093`).

Prints the mean score of the seats one answerer played, with its standard
error over games and clustered by matchup, and beside it the games by kind,
the caps by reason and the voids by cause. With `--against`, prints the
paired difference from a second run joined on seed, decks and seat.

    uv run python scripts/v2_game_score.py data/runs/<frames> --answerer stock
    uv run python scripts/v2_game_score.py <arm> --against <reference> --answerer model
"""

from __future__ import annotations

import argparse
import json

from anvil.v2 import reads


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--against", default=None, help="a second run to pair with")
    ap.add_argument("--answerer", default="model", help="whose seats to score (the game record's `ans`)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    games = list(reads.ends(args.run))
    out = {"run": args.run, "seat": reads.seat_scores(games, args.answerer)}
    if args.against:
        out["against"] = args.against
        out["paired"] = reads.paired(games, reads.ends(args.against), args.answerer)
    if args.json:
        print(json.dumps(out, indent=1))
        return 0
    s = out["seat"]
    t = s["tally"]
    print(f"{args.run}: {t['games']} games, {t['scored']} scored; kinds {t['kinds']}; "
          f"caps {t['caps'] or 'none'}; voids {t['voids'] or 'none'}; stops {t['stops'] or 'none'}")
    if s["n"]:
        print(f"the {args.answerer} seat's score: {s['mean']:.4f} +/- {s['se']:.4f} over {s['n']} games "
              f"(+/- {s['se_matchup']:.4f} clustered on {s['matchups']} matchups)")
    if s["no_single_seat"]:
        print(f"{s['no_single_seat']} games have no single {args.answerer} seat and are not in the figure")
    if args.against:
        p = out["paired"]
        print(f"paired with {args.against}: {100 * p['mean']:+.2f} +/- {100 * p['se']:.2f}pp over {p['n']} pairs "
              f"(+/- {100 * p['se_matchup']:.2f}pp clustered on {p['matchups']} matchups); "
              f"joined {p['joined']}, only here {p['only_a']}, only there {p['only_b']}, "
              f"unscored in {p['unscored_in'] or 'neither'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
