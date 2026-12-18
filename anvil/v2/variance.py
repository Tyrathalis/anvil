"""A read's variance split into game, deck and training run (`O-078`).

A read's figure is a mean over games. The games are not independent draws
of one thing: the games of one deck move together, so do the games of one
fit of a recipe, and two runs read on one seed share the deal. The split
says how much of the figure's variance each source carries, so a read's
design can be chosen (more games, more decks or more fits) and a difference
between two fits is not read as a difference between two recipes.

The model is the crossed random-effects one,

    y = mean + run + deck + run_x_deck + seed + game,

with every effect drawn independently with mean zero. `seed` is what the
games of one pairing key (a seed with its decks and seat) share across runs;
it is in the model only when the caller names the keys. Half the squared
difference of two games has an expectation that depends only on what the two
share (`PAIR_KINDS`):

    same run, same deck                 game + seed
    same run, other deck                game + seed + deck + run_x_deck
    other run, same deck, other seed    game + seed + run  + run_x_deck
    other run, same deck, same seed     game        + run  + run_x_deck
    other run, other deck               game + seed + run  + deck + run_x_deck

The pair means of the kinds a design has are solved for the components. The
estimate is unbiased for any cell sizes, since every pair of a kind has the
same expectation, and it can be negative: it is printed as it comes and
never cut at zero, because a cut estimate is biased upward. Runs that share
seeds and are split without their keys read the shared deal as deck
variance, and the interaction comes out negative.

What a design cannot separate is said and not guessed. A sum of components
is estimable when it is a combination of the pair means on hand; the split
reports the finest sums that are (`holds`: one run gives `deck +
run_x_deck` under the deck's name and no run figure; one game a cell gives
`game + run_x_deck`), and a component in no estimable sum is `None`.

`of_the_mean` is each figure's part of the pooled mean's variance under the
design at hand, `component * sum(w^2)` over the component's groups with `w`
a group's share of the games. Three errors of the mean are built from it,
because which sources are samples depends on the question:

- `se_games`: the games alone (game and seed). The decks and the fits are
  taken as given: this pool, these weights.
- `se_runs`: with the run and its interaction. The fits are a sample of
  what the recipe gives; the decks are still this pool's.
- `se_all`: every source the design shows, the decks too, for a figure meant
  to speak of decks like these and not of these decks (a held-out set).

A component is printed uncut, and an error of the mean is not: a variance
below zero is the noise of a component that is near zero, and adding it
would put the error with the runs as a sample under the error over games.
Each error is at least the one with fewer sources.

The split has one deck factor. A game has two decks, so `se_all` under the
unit "deck" takes a deck's games in the read seat as independent of its
games across the table, and is not the error of a mean with the decks as a
sample (`anvil.v2.reads.dyadic_se` is).

The standard errors of the components are a delete-one-deck jackknife:
decks are the units a read samples many of. Runs are few, and no resampling
of decks says what a third fit would do, so the run component has no
jackknife error: it has R - 1 degrees of freedom for R runs, and
`run_range95` is the factor range a variance on that many degrees of freedom
is known to within (for 2 runs, 0.2 to about 1,000 times the estimate).
"""

from __future__ import annotations

import itertools
import math
from typing import Any, Hashable, Sequence

import numpy as np

COMPONENTS = ("game", "seed", "deck", "run", "run_x_deck")
# What each kind of pair differs in, as a row over COMPONENTS.
PAIR_KINDS = {
    "same_run_same_deck": (1, 1, 0, 0, 0),
    "same_run_other_deck": (1, 1, 1, 0, 1),
    "other_run_same_deck": (1, 1, 0, 1, 1),
    "other_run_same_seed": (1, 0, 0, 1, 1),
    "other_run_other_deck": (1, 1, 1, 1, 1),
}
# A sum of components is printed under the first of these it holds.
LABEL_ORDER = ("game", "deck", "run", "seed", "run_x_deck")

Sums = list[float]            # a group's count, sum and sum of squares
PQ = tuple[float, float]      # pairs, and the sum over them of the squared difference


def _add(t: Sums, y: float) -> None:
    t[0] += 1
    t[1] += y
    t[2] += y * y


def _pq(t: Sequence[float]) -> PQ:
    n, s, q = t
    return n * (n - 1) / 2, n * q - s * s


def _less(t: Sequence[float], u: Sequence[float]) -> Sums:
    return [t[0] - u[0], t[1] - u[1], t[2] - u[2]]


def _kinds(cell: PQ, run: PQ, deck: PQ, key: PQ, whole: PQ) -> dict[str, PQ]:
    """Pairs and summed squared differences of each kind, from the sums over
    cells, runs, decks, keys and everything. A key's pairs are pairs of one
    deck in two runs."""
    return {
        "same_run_same_deck": cell,
        "same_run_other_deck": (run[0] - cell[0], run[1] - cell[1]),
        "other_run_same_deck": (deck[0] - cell[0] - key[0], deck[1] - cell[1] - key[1]),
        "other_run_same_seed": key,
        "other_run_other_deck": (whole[0] - run[0] - deck[0] + cell[0], whole[1] - run[1] - deck[1] + cell[1]),
    }


def _plan(have: tuple[str, ...], comps: tuple[str, ...]) -> dict[str, tuple[tuple[str, ...], np.ndarray]]:
    """What the pair kinds on hand can estimate: for each printed name, the
    components its figure is the sum of and the weights on the pair means that
    give it. The finest estimable sums are taken, smallest first."""
    if not have:
        return {}
    a = np.array([[PAIR_KINDS[k][COMPONENTS.index(c)] for c in comps] for k in have], dtype=float)
    plan: dict[str, tuple[tuple[str, ...], np.ndarray]] = {}
    left = list(comps)
    for size in range(1, len(comps) + 1):
        for block in itertools.combinations([c for c in LABEL_ORDER if c in comps], size):
            if not all(c in left for c in block):
                continue
            v = np.array([1.0 if c in block else 0.0 for c in comps])
            lam, *_ = np.linalg.lstsq(a.T, v, rcond=None)
            if np.abs(a.T @ lam - v).max() < 1e-9:
                plan[block[0]] = (block, lam)
                left = [c for c in left if c not in block]
    return plan


def _estimate(kinds: dict[str, PQ], comps: tuple[str, ...]):
    have = tuple(k for k in PAIR_KINDS if kinds[k][0] > 0)
    plan = _plan(have, comps)
    d = np.array([kinds[k][1] / (2 * kinds[k][0]) for k in have])
    return have, {name: (block, float(lam @ d)) for name, (block, lam) in plan.items()}


def _chi2_range(df: int) -> tuple[float, float] | None:
    """The factors a variance estimated on `df` degrees of freedom lies within
    at 95%: the truth is between `lo` and `hi` times the estimate."""
    if df < 1:
        return None
    from scipy.stats import chi2

    return df / float(chi2.ppf(0.975, df)), df / float(chi2.ppf(0.025, df))


def _root(total: float | None) -> float | None:
    if total is None:
        return None
    return math.sqrt(total) if total >= 0 else float("nan")


def split(values: Sequence[float], runs: Sequence[Hashable], decks: Sequence[Hashable],
          keys: Sequence[Hashable] | None = None) -> dict[str, Any]:
    """The variance components of `values`, each with the run and the deck it
    belongs to, and their parts of the pooled mean's variance. `keys` names
    each game's seed (with whatever else makes two runs' games the same
    deal); a key belongs to one deck and is met once in a run."""
    if not (len(values) == len(runs) == len(decks)) or (keys is not None and len(keys) != len(values)):
        raise ValueError("values, runs, decks and keys are one row each")
    comps = COMPONENTS if keys is not None else tuple(c for c in COMPONENTS if c != "seed")
    cell: dict[tuple, Sums] = {}
    run: dict[Hashable, Sums] = {}
    deck: dict[Hashable, Sums] = {}
    key: dict[Hashable, Sums] = {}
    whole: Sums = [0.0, 0.0, 0.0]
    deck_of_key: dict[Hashable, Hashable] = {}
    met: set[tuple] = set()
    for i, (y, r, d) in enumerate(zip(values, runs, decks)):
        y = float(y)
        _add(cell.setdefault((r, d), [0.0, 0.0, 0.0]), y)
        _add(run.setdefault(r, [0.0, 0.0, 0.0]), y)
        _add(deck.setdefault(d, [0.0, 0.0, 0.0]), y)
        _add(whole, y)
        if keys is not None:
            k = keys[i]
            if deck_of_key.setdefault(k, d) != d:
                raise ValueError(f"the key {k!r} is met under two decks")
            if (r, k) in met:
                raise ValueError(f"the key {k!r} is met twice in the run {r!r}")
            met.add((r, k))
            _add(key.setdefault(k, [0.0, 0.0, 0.0]), y)
    n = whole[0]

    def agg(tables) -> PQ:
        p = q = 0.0
        for t in tables:
            dp, dq = _pq(t)
            p += dp
            q += dq
        return p, q

    t_cell, t_run, t_deck, t_key = agg(cell.values()), agg(run.values()), agg(deck.values()), agg(key.values())
    kinds = _kinds(t_cell, t_run, t_deck, t_key, _pq(whole))
    have, est = _estimate(kinds, comps)
    comp: dict[str, float | None] = dict.fromkeys(COMPONENTS)
    holds: dict[str, str] = {}
    for name, (block, value) in est.items():
        comp[name] = value
        if len(block) > 1:
            holds[name] = " + ".join(block)

    # Each figure's part of the pooled mean's variance. A sum of components is
    # one figure, so it has a part only where its members vary over the same
    # groups in this design, which is when they cannot be told apart.
    def w2(table: dict) -> float:
        return sum((t[0] / n) ** 2 for t in table.values())

    weights = {"game": 1 / n, "seed": w2(key), "deck": w2(deck), "run": w2(run), "run_x_deck": w2(cell)} if n else {}
    of_mean: dict[str, float | None] = dict.fromkeys(COMPONENTS)
    for name, (block, value) in est.items():
        ws = [weights[c] for c in block]
        if max(ws) - min(ws) <= 1e-9 * max(ws):
            of_mean[name] = value * ws[0]
    covered = {c for block, _ in est.values() for c in block}

    def total(within: set[str], need: set[str]) -> float | None:
        """The summed parts of the figures made only of `within`, when they
        cover `need` and each has a part."""
        names = [name for name, (block, _) in est.items() if set(block) <= within]
        got = {c for name in names for c in est[name][0]}
        if not names or not need <= got or any(of_mean[name] is None for name in names):
            return None
        return sum(of_mean[name] for name in names)        # type: ignore[misc]

    in_games = {"game", "seed"} & set(comps)
    in_runs = in_games | {"run", "run_x_deck"}
    mean_variance = total(set(comps), covered) if est else None

    # The delete-one-deck jackknife, each deck's removal taken off the sums.
    se: dict[str, float | None] = dict.fromkeys(COMPONENTS)
    cells_of: dict[Hashable, list[tuple[Hashable, Sums]]] = {}
    for (r, d), t in cell.items():
        cells_of.setdefault(d, []).append((r, t))
    keys_of: dict[Hashable, list[float]] = {}
    for k, t in key.items():
        acc = keys_of.setdefault(deck_of_key[k], [0.0, 0.0])
        dp, dq = _pq(t)
        acc[0] += dp
        acc[1] += dq
    m = len(deck)
    if m >= 3 and est:
        plan = _plan(have, comps)
        loo: dict[str, list[float]] = {name: [] for name in plan}
        for d, cells in cells_of.items():
            c_p, c_q = t_cell
            r_p, r_q = t_run
            for r, t in cells:
                dp, dq = _pq(t)
                c_p, c_q = c_p - dp, c_q - dq
                op, oq = _pq(run[r])
                np_, nq = _pq(_less(run[r], t))
                r_p, r_q = r_p - op + np_, r_q - oq + nq
            dp, dq = _pq(deck[d])
            kp, kq = keys_of.get(d, (0.0, 0.0))
            part = _kinds((c_p, c_q), (r_p, r_q), (t_deck[0] - dp, t_deck[1] - dq),
                          (t_key[0] - kp, t_key[1] - kq), _pq(_less(whole, deck[d])))
            if any(part[k][0] <= 0 for k in have):
                continue                    # without this deck the design is another one
            dv = np.array([part[k][1] / (2 * part[k][0]) for k in have])
            for name, (_, lam) in plan.items():
                loo[name].append(float(lam @ dv))
        for name, xs in loo.items():
            if len(xs) == m and name != "run":      # deleting a deck says nothing of how few the runs are
                mean = sum(xs) / m
                se[name] = math.sqrt((m - 1) / m * sum((x - mean) ** 2 for x in xs))
    v_games, v_runs = total(in_games, in_games), total(in_runs, in_runs)

    def floored(v: float | None, *under: float | None) -> float | None:
        return None if v is None else max([v] + [u for u in under if u is not None])

    n_runs = len(run)
    pure_run = comp["run"] is not None and "run" not in holds
    return {
        "n": int(n), "runs": n_runs, "decks": m, "cells": len(cell), "seeds": len(key) if keys is not None else None,
        "pairs": {k: int(p) for k, (p, _) in kinds.items()},
        "components": comp, "se": se, "holds": holds,
        "of_the_mean": of_mean, "mean_variance": mean_variance,
        "se_games": _root(v_games),
        "se_runs": _root(floored(v_runs, v_games)),
        "se_all": _root(floored(mean_variance, v_runs, v_games)),
        "not_estimable": [c for c in comps if c not in covered],
        "run_df": n_runs - 1 if pure_run else None,
        "run_range95": _chi2_range(n_runs - 1) if pure_run else None,
    }


def lines(s: dict[str, Any], unit: str = "deck", scale: float = 1.0, what: str = "score") -> list[str]:
    """The split as a read's report prints it. `scale` turns the score's unit
    into the printed one (100 for points)."""
    def named(k: str) -> str:
        return k.replace("deck", unit)

    def num(x: float | None) -> str:
        return "not estimable" if x is None else "no figure (its variance estimate is below zero)" if math.isnan(x) else f"{x * scale:.4g}"

    out = [f"variance of the {what}, by source ({s['n']} games, {s['runs']} "
           f"run{'s' if s['runs'] != 1 else ''}, {s['decks']} {unit} groups"
           + (f", {s['seeds']} seeds" if s.get("seeds") else "") + "):"]
    total = s["mean_variance"]
    parts = [p for p in s["of_the_mean"].values() if p is not None]
    shares = bool(total and total > 0 and all(p >= 0 for p in parts))     # a share of a sum with a part below zero misleads
    for k in COMPONENTS:
        c, e, part = s["components"][k], s["se"][k], s["of_the_mean"][k]
        if c is None:
            continue
        sd = math.copysign(math.sqrt(abs(c)), c) * scale
        err = f" +/- {e * scale * scale:.4g}" if e is not None else ""
        share = (f"; {100 * part / total:.0f}% of the mean's variance" if shares and part is not None
                 else "")
        held = f" (holds {named(s['holds'][k])})" if k in s["holds"] else ""
        out.append(f"  {named(k)}: variance {c * scale * scale:.4g}{err} (sd {sd:+.3g}){share}{held}")
    for k in s["not_estimable"]:
        out.append(f"  {named(k)}: not estimable from this design")
    if s["components"]["game"] is not None:
        out.append(f"  the mean's standard error: {num(s['se_games'])} over games; {num(s['se_runs'])} with the runs "
                   f"as a sample of the recipe; {num(s['se_all'])} with every source the design shows, the "
                   f"{unit} groups too")
    if s["components"]["game"] is not None and unit != "matchup":
        out.append(f"  a deck is met on both sides of the table, and the last error takes the {unit} groups as "
                   "independent draws: the read's own error with the decks as a sample is the one to read")
    if s["run_range95"]:
        lo, hi = s["run_range95"]
        out.append(f"  the run figure rests on {s['runs']} runs ({s['run_df']} degree"
                   f"{'s' if s['run_df'] != 1 else ''} of freedom): the truth is within {lo:.2g} to {hi:.4g} "
                   "times it at 95%")
    return out


__all__ = ["COMPONENTS", "PAIR_KINDS", "lines", "split"]
