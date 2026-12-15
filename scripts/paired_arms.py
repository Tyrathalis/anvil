"""Paired game-by-game comparison of two arms runs generated from the same
pairs file + seed base (the standing closeout comparison: matched seeds, so
per-game diffs cancel matchup/seed variance).

Scoring is `anvil.evals.game_score` (ADR-0135, late addendum of 2026-11-30): a
win 1, a loss 0, a rules draw a half, a capped game 0; a crashed or voided game
leaves the pairing. The figure with capped games at a half prints beside it.

Each side is a comma-list of run dirs (the s0,s1 mirrored pair); runs are
matched positionally and games joined on index `i`. Model win = winner
string starts with "Anvil" (the bridged seat).

Usage:
  uv run python scripts/paired_arms.py \
      --a data/runs/run6-finalarm-s0-...,data/runs/run6-finalarm-s1-... \
      --b data/runs/run3-finalarm-s0-...,data/runs/run3-finalarm-s1-...
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anvil.bridge.harness.seeds import game_seed  # noqa: E402
from anvil.evals.game_score import CAP, RULES_DRAW, VOID, game_kind, game_score  # noqa: E402


def _scores(run_dir: Path) -> tuple[dict[int, float], dict[int, float], dict[int, str]]:
    """Per game index: the gate's score (a capped game 0), the same with a
    capped game at a half, and each game's kind. A void game (a crash,
    a yield void) is in neither map, so it leaves the pairing."""
    gate, half, kinds = {}, {}, {}
    for line in (run_dir / "games.jsonl").read_text().splitlines():
        g = json.loads(line)
        kinds[g["i"]] = game_kind(g)
        s = game_score(g)
        if s is None:
            continue
        gate[g["i"]] = s
        half[g["i"]] = game_score(g, cap=0.5)
    return gate, half, kinds


def _paired(diffs: list[float]) -> tuple[float, float]:
    n = len(diffs)
    mean = sum(diffs) / n
    var = sum((d - mean) ** 2 for d in diffs) / (n - 1)
    return mean, math.sqrt(var / n)


T_BOUNDS = (1, 2)  # the by-game t's bounds a line is drawn at (the lookahead rounds' lines 1 and 4 to 6)


def exact_t(diffs: list[float], t: float) -> float:
    """The by-game t of `diffs` (`t`, the mean over its standard error as `_paired` gives them), made to stand
    where it stands against the lines' bounds. The float quotient of an exact bound can fall a unit in the last
    place under it (435 differences of +1 and 406 of -1 in 5,000 pairs is t = 1 exactly and divides to
    0.9999999999999999), and a line read on it would be read on the wrong side. A score is a whole number of
    halves, so the doubled differences are integers, and with S their sum and Q the sum of their squares
    t squared is (n - 1) S^2 / (n Q - S^2) exactly: for a positive sum, `t` is returned as the bound k itself
    when (n - 1) S^2 = k^2 (n Q - S^2), and moved to the nearest float on its own side of k when the float
    stands on the other. Every other t is returned as it was given, bit for bit; so is one that is not finite,
    and one of differences that are not halves. Every reader of a line takes its t through this function
    (scripts/lookahead_reads.py summarize, scripts/arm_close_report.py's rule bands), so two of them cannot
    read one line differently."""
    doubled = [2 * d for d in diffs]
    if not math.isfinite(t) or not all(math.isfinite(x) and x == int(x) for x in doubled):
        return t
    n, s, q = len(doubled), sum(int(x) for x in doubled), sum(int(x) ** 2 for x in doubled)
    spread = n * q - s * s
    if s <= 0 or spread <= 0:
        return t
    for k in T_BOUNDS:
        side = (n - 1) * s * s - k * k * spread  # the sign of t - k
        if side == 0:
            return float(k)
        if side < 0 and t >= k:
            return math.nextafter(float(k), -math.inf)
        if side > 0 and t <= k:
            return math.nextafter(float(k), math.inf)
    return t


def matchups_of(run_dir: Path) -> dict[int, tuple[str, str]]:
    """Per game index: its unordered matchup, the two deck files of its `games.jsonl` record sorted by name
    (a record with no decks has none)."""
    out = {}
    for line in (run_dir / "games.jsonl").read_text().splitlines():
        if line.strip():
            g = json.loads(line)
            if decks := g.get("decks"):
                a, b = (Path(d).name for d in decks)
                out[g["i"]] = (min(a, b), max(a, b))
    return out


def clustered_se(diffs: list[float], clusters: list) -> float:
    """The standard error of the mean of `diffs` with errors clustered on `clusters` (one label a value):
    the sandwich estimator over cluster sums, with the G / (G - 1) factor. NaN with fewer than two clusters."""
    n = len(diffs)
    if n == 0:
        return float("nan")
    mean = sum(diffs) / n
    sums: dict = {}
    for d, c in zip(diffs, clusters, strict=True):
        sums[c] = sums.get(c, 0.0) + (d - mean)
    g = len(sums)
    if g < 2:
        return float("nan")
    return math.sqrt(g / (g - 1) * sum(s * s for s in sums.values())) / n


# the manifest keys two runs of one pair must share, beside the seed base and the bridged seat they pair on
PAIR_KEYS = ("pairs_sha256", "n_pairs", "games_per_pair", "games", "start_index", "format", "reask", "pool_version")


def _pairing_error(msg: str) -> SystemExit:
    return SystemExit(f"paired: {msg}")


def seat_runs(dirs: list[Path], side: str) -> dict[tuple[int, str | None], tuple[Path, dict]]:
    """A side's runs by (seed base, bridged seat), from each run's manifest, the seat as text (a manifest may hold
    it as a number or as text; None when every seat is bridged); a key twice is refused."""
    out: dict[tuple[int, str | None], tuple[Path, dict]] = {}
    for d in dirs:
        path = Path(d) / "run.json"
        if not path.exists():
            raise _pairing_error(f"side {side}: {d} has no run.json")
        m = json.loads(path.read_text())
        seat = m.get("bridge_seats")
        key = (int(m["seed_base"]), None if seat is None else str(seat))
        if key in out:
            raise _pairing_error(f"side {side}: {out[key][0].name} and {Path(d).name} are both seed base {key[0]}, "
                                 f"seat {key[1]}")
        out[key] = (Path(d), m)
    return out


def scheduled_rows(run_dir: Path, m: dict, strict: bool = False) -> list[list[str]]:
    """The run's copy of its pairs file (`pairs.txt`, the decks of each row by file name), checked against the
    manifest's hash and row count. `strict` (the pilot's pairing) requires both in the manifest and keeps each
    deck's identifier whole (`anvil-precons/pc-000.dck`, not `pc-000.dck`)."""
    import hashlib

    path = run_dir / "pairs.txt"
    if not path.exists():
        raise _pairing_error(f"{run_dir.name} has no pairs.txt: its schedule is unknown")
    raw = path.read_bytes()
    if strict and not (m.get("pairs_sha256") and m.get("n_pairs")):
        raise _pairing_error(f"{run_dir.name}: its manifest names no pairs_sha256 or n_pairs: its schedule is unproven")
    if m.get("pairs_sha256") and hashlib.sha256(raw).hexdigest() != m["pairs_sha256"]:
        raise _pairing_error(f"{run_dir.name}: its pairs.txt is not the schedule its manifest names")
    rows = [[d if strict else Path(d).name for d in line.split()] for line in raw.decode().splitlines() if line.strip()]
    if not rows or (m.get("n_pairs") is not None and len(rows) != int(m["n_pairs"])):
        raise _pairing_error(f"{run_dir.name}: its pairs.txt has {len(rows)} rows, its manifest {m.get('n_pairs')}")
    return rows


def skip_set(run_dir: Path, start: int, n: int) -> set[int]:
    """The run's skipped indices (skips.json), refused unless they are distinct integers inside its range."""
    path = run_dir / "skips.json"
    if not path.exists():
        return set()
    idx = json.loads(path.read_text()).get("indices")
    if not isinstance(idx, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in idx):
        raise _pairing_error(f"{run_dir.name}: skips.json's indices are not a list of integers")
    if len(set(idx)) != len(idx) or any(not start <= i < start + n for i in idx):
        raise _pairing_error(f"{run_dir.name}: skips.json names an index twice or outside [{start}, {start + n})")
    return set(idx)


def run_games(run_dir: Path, m: dict, schedule: bool = False, strict: bool = False) -> dict[int, dict]:
    """A run's game records by index, refused unless they cover its range once each (the skipped games aside, a
    skipped game never also played), each carries the seed its seed base and index give, and with `schedule`
    each plays the ordered decks of its row of the run's pairs file (row (i // games per pair) mod rows).
    `strict` (the pilot's) also requires a positive whole games-per-pair and the jar's hash in the manifest, and
    compares the decks by their whole identifiers."""
    path = run_dir / "games.jsonl"
    if not path.exists():
        raise _pairing_error(f"{run_dir.name} has no games.jsonl (the harness did not merge its games)")
    base, start, n = int(m["seed_base"]), int(m.get("start_index", 0)), int(m["games"])
    if strict:
        gpp_m = m.get("games_per_pair")
        if not (isinstance(gpp_m, int) and not isinstance(gpp_m, bool) and gpp_m > 0):
            raise _pairing_error(f"{run_dir.name}: its manifest's games_per_pair is {gpp_m!r}, not a positive count")
        if not m.get("jar_sha256"):
            raise _pairing_error(f"{run_dir.name}: its manifest names no jar_sha256: its engine is unproven")
    rows = scheduled_rows(run_dir, m, strict) if schedule else None
    gpp = int(m.get("games_per_pair") or 1)
    games: dict[int, dict] = {}
    with open(path) as fh:
        for line in fh:
            if not line.strip():
                continue
            g = json.loads(line)
            i = int(g["i"])
            if i in games:
                raise _pairing_error(f"{run_dir.name}: game {i} twice")
            if not start <= i < start + n:
                raise _pairing_error(f"{run_dir.name}: game {i} is outside its range [{start}, {start + n})")
            if "seed" not in g:
                raise _pairing_error(f"{run_dir.name}: game {i} has no seed")
            if int(g["seed"]) != game_seed(base, i):
                raise _pairing_error(f"{run_dir.name}: game {i} has seed {g['seed']}, not seed base {base}'s")
            decks = list(g.get("decks") or []) if strict else [Path(d).name for d in g.get("decks") or []]
            if rows is not None and decks != rows[(i // gpp) % len(rows)]:
                raise _pairing_error(f"{run_dir.name}: game {i} plays {g.get('decks')}, not its scheduled row "
                                     f"{rows[(i // gpp) % len(rows)]}")
            games[i] = g
    skips = skip_set(run_dir, start, n)
    if both := sorted(skips & set(games)):
        raise _pairing_error(f"{run_dir.name}: games {both[:5]} are both skipped and played")
    if missing := set(range(start, start + n)) - set(games) - skips:
        raise _pairing_error(f"{run_dir.name}: {len(missing)} games of its range are neither played nor skipped "
                             f"(first {min(missing)})")
    return games


def validated_pairs(a_dirs: list[Path], b_dirs: list[Path], bases: list[int] | None = None,
                    mirrored: bool = True, same_jar: bool = True, schedule: bool = True, strict: bool = True) -> dict:
    """The one pairing of the lookahead pilot's live reads and its close (scripts/lookahead_reads.py,
    scripts/arm_close_report.py on a read that declares its seed bases). Each side holds exactly one run per
    (seed base, bridged seat), the same keys on both sides, both seats of every base when `mirrored`, and
    exactly the declared `bases`. The two runs of a key share the manifest's `PAIR_KEYS` (and the jar when
    `same_jar`, one jar across every base of both sides); no run is on both sides; each covers its range once
    (`run_games`) with the seeds its base gives and, with `schedule`, the ordered decks its pairs file schedules;
    and each game pairs with the game of the same index, seed and ordered decks. `strict` (the default) takes
    `run_games`'s strict checks: every manifest names its jar, its schedule's hash and row count and a positive
    games-per-pair, and decks compare by their whole identifiers. A game void on either side leaves the pairing.
    Returns the rows (base, seat, index, unordered matchup, A's score minus B's) and each side's counts."""
    A, B = seat_runs([Path(d) for d in a_dirs], "a"), seat_runs([Path(d) for d in b_dirs], "b")
    if both := sorted({d.resolve() for d, _ in A.values()} & {d.resolve() for d, _ in B.values()}):
        raise _pairing_error(f"runs on both sides: {[p.name for p in both]}")
    if strict and (none := sorted(d.name for d, m in [*A.values(), *B.values()] if not m.get("jar_sha256"))):
        raise _pairing_error(f"runs name no jar_sha256: {none}")
    if same_jar and len(jars := {m.get("jar_sha256") for _, m in [*A.values(), *B.values()]}) != 1:
        raise _pairing_error(f"the runs are on {len(jars)} jars (jar_sha256), not one")
    if set(A) != set(B):
        raise _pairing_error(f"the sides are on other (seed base, seat) keys: a {sorted(A, key=str)}, "
                             f"b {sorted(B, key=str)}")
    on = sorted({k[0] for k in A})
    if bases is not None and on != sorted(int(b) for b in bases):
        raise _pairing_error(f"the runs are on seed bases {on}, the read declares {sorted(bases)}")
    if mirrored:
        for b in on:
            if {str(k[1]) for k in A if k[0] == b} != {"0", "1"}:  # the manifest may hold the seat as text
                raise _pairing_error(f"seed base {b} lacks a seat: {sorted(str(k[1]) for k in A if k[0] == b)}")
    rows: list[dict] = []
    kinds = {"a": Counter(), "b": Counter()}
    a_scores: list[float] = []
    skipped: dict[str, dict[str, list[int]]] = {}
    for key in sorted(A, key=lambda k: (k[0], str(k[1]))):
        (ad, ma), (bd, mb) = A[key], B[key]
        for k in PAIR_KEYS + (("jar_sha256",) if same_jar else ()):
            if ma.get(k) != mb.get(k):
                raise _pairing_error(f"{ad.name} and {bd.name} differ in {k} ({ma.get(k)} != {mb.get(k)})")
        ga, gb = run_games(ad, ma, schedule, strict), run_games(bd, mb, schedule, strict)
        for side, d in (("a", ad), ("b", bd)):
            if (d / "skips.json").exists():
                skipped.setdefault(side, {})[d.name] = sorted(json.loads((d / "skips.json").read_text())["indices"])
        for side, g in (("a", ga), ("b", gb)):
            kinds[side] += Counter(game_kind(x) for x in g.values())
        a_scores += [s for x in ga.values() if (s := game_score(x)) is not None]
        for i in sorted(set(ga) & set(gb)):
            x, y = ga[i], gb[i]
            if [d if strict else Path(d).name for d in x.get("decks") or []] != \
                    [d if strict else Path(d).name for d in y.get("decks") or []]:
                raise _pairing_error(f"game {i} of {ad.name} and {bd.name} is not one game: decks "
                                     f"{x.get('decks')} and {y.get('decks')}")
            if not x.get("decks"):
                raise _pairing_error(f"game {i} of {ad.name} names no decks")
            sx, sy = game_score(x), game_score(y)
            if sx is None or sy is None:
                continue
            da, db = (Path(d).name for d in x["decks"])
            rows.append({"base": key[0], "seat": key[1], "i": i, "matchup": (min(da, db), max(da, db)),
                         "d": sx - sy})
    return {"rows": rows, "bases": on, "kinds": kinds, "a_scores": a_scores, "skipped": skipped,
            "jar_sha256": sorted({m.get("jar_sha256") or "" for _, m in A.values()}),
            "fork_commit": sorted({(m.get("fork_commit") or "")[:10] for _, m in A.values()})}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="comma-list of run dirs (side A)")
    ap.add_argument("--b", required=True, help="comma-list of run dirs (side B)")
    args = ap.parse_args()

    a_dirs = [Path(p) for p in args.a.split(",")]
    b_dirs = [Path(p) for p in args.b.split(",")]
    if len(a_dirs) != len(b_dirs):
        raise SystemExit("side A and B need the same number of run dirs")

    diffs: list[float] = []
    diffs_half: list[float] = []
    kinds_a, kinds_b = Counter(), Counter()
    for ad, bd in zip(a_dirs, b_dirs):
        aw, ah, ka = _scores(ad)
        bw, bh, kb = _scores(bd)
        # seed sanity: same index must mean the same seeded game
        sa = json.loads((ad / "run.json").read_text())
        sb = json.loads((bd / "run.json").read_text())
        for key in ("seed_base", "pairs_sha256", "n_pairs", "games_per_pair"):
            if sa.get(key) != sb.get(key):
                raise SystemExit(
                    f"{ad.name} vs {bd.name}: {key} mismatch "
                    f"({sa.get(key)} != {sb.get(key)}) — not paired"
                )
        common = sorted(set(aw) & set(bw))
        diffs += [aw[i] - bw[i] for i in common]
        diffs_half += [ah[i] - bh[i] for i in common]
        # the kinds of the paired games; a void game is in no pair and is counted on its own
        kinds_a += Counter(ka[i] for i in common) + Counter(VOID for i in ka if ka[i] == VOID)
        kinds_b += Counter(kb[i] for i in common) + Counter(VOID for i in kb if kb[i] == VOID)

    n = len(diffs)
    mean, se = _paired(diffs)
    mean_h, se_h = _paired(diffs_half)
    up = sum(1 for d in diffs if d > 0)
    down = sum(1 for d in diffs if d < 0)
    print(f"paired games: {n}")
    print(
        f"A - B: {mean * 100:+.2f}pp ± {se * 100:.2f} "
        f"(t={exact_t(diffs, mean / se) if se else float('inf'):.2f}, {up} up / {down} down)"
    )
    # beside the gate's figure: what the same pairing reads if a capped game scores a half
    print(f"capped games at a half: {mean_h * 100:+.2f}pp ± {se_h * 100:.2f}")
    for side, k in (("A", kinds_a), ("B", kinds_b)):
        print(f"{side}: {k[CAP]} capped and {k[RULES_DRAW]} rules draws among the paired games; {k[VOID]} void in the run")


if __name__ == "__main__":
    main()
