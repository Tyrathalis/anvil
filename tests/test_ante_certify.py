"""The Ante certifier's figures with the seed as the unit (`anvil.ante.certify.by_seed`; `O-023`)."""

from __future__ import annotations

import copy

import numpy as np
import pytest

from anvil.ante import certify


def ledgers(rng: np.random.Generator, seeds: int, copies: int, shared: float = 0.0) -> list[dict]:
    """Games whose luck moves their outcome. `shared` is the weight of the part of the luck and of
    the outcome that every game of a seed has in common."""
    out = []
    for s in range(seeds):
        luck_s, noise_s = rng.normal(), rng.normal()
        for c in range(copies):
            luck = shared * luck_s + (1 - shared) * rng.normal()
            noise = shared * noise_s + (1 - shared) * rng.normal()
            nodes = [{"p": int(rng.integers(0, 2)), "cls": cls, "corr": float(v)}
                     for cls, v in (("opener", 0.1 * luck), ("draw", 0.05 * luck), ("draw", 0.02 * rng.normal()))]
            for r in nodes:
                r["corr"] *= 1.0 if r["p"] == 0 else -1.0     # the seat-0 sum is the luck
            out.append({"g": len(out), "seed": 1000 + s, "winner": 0 if luck + noise > 0 else 1,
                        "on_play": int(rng.integers(0, 2)), "decks": ["a", "b"], "nodes": nodes})
    return out


def test_one_game_a_seed_gives_the_game_level_figures():
    rng = np.random.default_rng(0)
    L = ledgers(rng, 400, 1)
    rep = certify.aggregate(L, bootstrap=200)
    s = rep["by_seed"]
    assert s["seeds"] == 400 and s["games_a_seed_max"] == 1
    for k in ("raw_winrate", "raw_se", "corrected_winrate", "corrected_se", "corrected_cv_winrate", "corrected_cv_se",
              "beta_hat", "ledger_mean", "ledger_se", "ledger_t", "var_ratio", "var_ratio_cv"):
        assert s[k] == rep[k], k
    for c in certify.CLASSES:
        for k in ("corr_mean_node", "seat0_sum_mean_game", "seat0_sum_se_game", "t_game"):
            assert s["classes"][c][k] == rep["classes"][c][k], (c, k)
    # the draw class has two nodes a game, which a game holds together: its node error is the game's
    assert s["classes"]["opener"]["corr_se_node"] == rep["classes"]["opener"]["corr_se_node"]


def test_the_top_level_figures_do_not_move_when_the_block_is_added():
    L = ledgers(np.random.default_rng(1), 60, 4, shared=0.7)
    with_seeds = certify.aggregate(L, bootstrap=300)
    bare = copy.deepcopy(L)
    for g in bare:
        del g["seed"]
    without = certify.aggregate(bare, bootstrap=300)
    assert "by_seed" not in without
    assert {k: v for k, v in with_seeds.items() if k != "by_seed"} == {k: v for k, v in without.items() if k != "by_seed_absent"}
    assert without["by_seed_absent"] == f"{len(L)} of {len(L)} ledgers name no seed"


def test_the_clustered_error_is_the_spread_of_the_mean_where_the_game_level_one_is_too_small():
    rng = np.random.default_rng(2)
    raws, game_se, seed_se = [], [], []
    for _ in range(300):
        rep = certify.aggregate(ledgers(rng, 60, 4, shared=0.9), bootstrap=10)
        raws.append(rep["by_seed"]["raw_winrate"])
        game_se.append(rep["raw_se"])
        seed_se.append(rep["by_seed"]["raw_se"])
    true = float(np.std(raws, ddof=1))
    assert np.mean(seed_se) == pytest.approx(true, rel=0.12)
    assert np.mean(game_se) < 0.75 * true


def test_a_seeds_beta_is_fitted_on_the_other_half_of_the_seeds_alone():
    L = ledgers(np.random.default_rng(3), 40, 4, shared=0.5)
    for g in L:
        g["on_play"] = None      # no die term: its leave-one-out rate reads every other game's outcome
    base = certify.aggregate(L, bootstrap=10)["by_seed"]["beta_hat"]
    order = sorted({g["seed"] for g in L})
    even = {s for i, s in enumerate(order) if i % 2 == 0}

    def flipped(seeds: set) -> list[float]:
        M = copy.deepcopy(L)
        for g in M:
            if g["seed"] in seeds:
                g["winner"] = 1 - g["winner"]
        return certify.aggregate(M, bootstrap=10)["by_seed"]["beta_hat"]

    # beta_hat[0] is what the even-ranked seeds are corrected with: it is fitted on the odd-ranked ones
    after_even, after_odd = flipped(even), flipped(set(order) - even)
    assert after_even[0] == base[0] and after_even[1] != base[1]
    assert after_odd[1] == base[1] and after_odd[0] != base[0]
    # the game-level split puts a seed's games in both halves: flipping one half of the seeds moves both betas
    top = certify.aggregate(L, bootstrap=10)["beta_hat"]
    M = copy.deepcopy(L)
    for g in M:
        if g["seed"] in even:
            g["winner"] = 1 - g["winner"]
    moved = certify.aggregate(M, bootstrap=10)["beta_hat"]
    assert moved[0] != top[0] and moved[1] != top[1]


def test_the_bootstrap_resamples_seeds_and_is_the_variance_over_the_drawn_games():
    rng = np.random.default_rng(4)
    L = ledgers(rng, 30, 3, shared=0.6)
    del L[5], L[40]                                           # seeds of unequal size
    boots = 150
    s = certify.aggregate(L, bootstrap=boots, seed=7)["by_seed"]
    raw = np.array([1.0 if g["winner"] == 0 else 0.0 for g in L])
    rep = certify.aggregate(L, bootstrap=boots, seed=7)
    order = sorted({g["seed"] for g in L})
    of = {sd: [i for i, g in enumerate(L) if g["seed"] == sd] for sd in order}
    half = np.array([order.index(g["seed"]) % 2 for g in L])
    # the luck, from the report's own corrected figures: corrected = raw - lsum
    luck = np.zeros(len(L))
    for i, g in enumerate(L):
        luck[i] = sum((1.0 if r["p"] == 0 else -1.0) * r["corr"] for r in g["nodes"])
    onp = np.array([g["on_play"] for g in L])
    win = np.array([g["winner"] for g in L])
    onp_win = (onp == win).astype(float)
    c = (onp_win.sum() - onp_win) / (len(L) - 1)
    lsum = luck + np.where(onp == 0, c - 0.5, 0.5 - c)
    beta = np.where(half == 0, s["beta_hat"][0], s["beta_hat"][1])
    assert s["beta_hat"][1] == pytest.approx(np.cov(raw[half == 0], lsum[half == 0])[0, 1] / lsum[half == 0].var(ddof=1), abs=1e-4)
    draws = np.random.default_rng([7, 1]).integers(0, len(order), size=(boots, len(order)))
    ratios = {"one": [], "cv": [], "refit": [], "mean": []}

    def about(z, d):
        """The seeds' sums about the drawn games' mean, squared and summed: the clustered variance of the mean, to a factor."""
        idx = [i for j in d for i in of[order[j]]]
        m = z[idx].mean()
        return sum((z[of[order[j]]] - m).sum() ** 2 for j in d)

    for d in draws:
        idx = np.array([i for j in d for i in of[order[j]]])
        r, l_ = raw[idx], lsum[idx]
        ratios["one"].append((r - l_).var(ddof=1) / r.var(ddof=1))
        ratios["cv"].append((r - beta[idx] * l_).var(ddof=1) / r.var(ddof=1))
        b = np.cov(r, l_)[0, 1] / l_.var(ddof=1)
        ratios["refit"].append((r - b * l_).var(ddof=1) / r.var(ddof=1))
        ratios["mean"].append(about(raw - lsum, d) / about(raw, d))
    for key, name in (("one", "var_ratio_ci90"), ("cv", "var_ratio_cv_ci90"), ("refit", "var_ratio_insample_ci90"),
                      ("mean", "var_ratio_of_mean_ci90")):
        want = [float(np.quantile(ratios[key], q)) for q in (0.05, 0.95)]
        # beta_hat is printed to four places, so the fitted-beta interval agrees to about that
        assert s[name] == pytest.approx(want, abs=2e-4 if key == "cv" else 6e-5), name
    assert rep["var_ratio"] == s["var_ratio"]                  # at beta = 1 the point figure is the same
    # the ratio of the mean's clustered variances is the square of the two clustered errors' ratio
    def cluster_var(z):
        m = z.mean()
        return sum((z[of[sd]] - m).sum() ** 2 for sd in order)

    assert s["var_ratio_of_mean"] == pytest.approx(cluster_var(raw - lsum) / cluster_var(raw), abs=6e-5)
    assert s["var_ratio_of_mean_cv"] == pytest.approx(cluster_var(raw - beta * lsum) / cluster_var(raw), abs=3e-4)
    b_all = np.cov(raw, lsum)[0, 1] / lsum.var(ddof=1)
    assert s["var_ratio_insample"] == pytest.approx((raw - b_all * lsum).var(ddof=1) / raw.var(ddof=1), abs=6e-5)
    assert s["var_ratio_insample_ci90"][1] <= 1.0


def test_the_block_does_not_depend_on_the_order_of_the_games_and_small_reads_have_none():
    rng = np.random.default_rng(5)
    L = ledgers(rng, 25, 4, shared=0.5)
    a = certify.aggregate(L, bootstrap=100)["by_seed"]
    M = [L[i] for i in rng.permutation(len(L))]
    b = certify.aggregate(M, bootstrap=100)["by_seed"]
    assert a == b
    few = certify.aggregate(ledgers(rng, 3, 4), bootstrap=10)
    assert "by_seed" not in few and few["by_seed_absent"] == "fewer than four seeds"
    certify._print_report({**certify.aggregate(L, bootstrap=10), "skips": {}})


def test_the_ratio_of_the_mean_is_under_the_games_ratio_where_the_corrections_take_out_what_a_seed_shares():
    """The Opus review of 12-17, finding 4: `var_ratio` in the seed block is a
    game's variance ratio. What a corrected read saves in seeds is the ratio
    of the clustered variances of the mean, and it is the lower one here,
    where the luck is what a seed's games share."""
    rng = np.random.default_rng(8)
    L = []
    for sd in range(300):
        luck = rng.normal()                                    # the deal, shared by the seed's games
        for _ in range(4):
            nodes = [{"p": 0, "cls": "opener", "corr": 0.2 * float(luck)}]
            L.append({"g": len(L), "seed": sd, "winner": 0 if luck + 2.0 * rng.normal() > 0 else 1, "on_play": None,
                      "decks": ["a", "b"], "nodes": nodes})
    s = certify.aggregate(L, bootstrap=200)["by_seed"]
    assert s["var_ratio_of_mean"] < s["var_ratio"] - 0.03
    assert s["var_ratio_of_mean_ci90"][0] < s["var_ratio_of_mean"] < s["var_ratio_of_mean_ci90"][1]
    assert s["warning"] is None and s["largest_seed_share"] == pytest.approx(4 / 1200, abs=1e-4)


def test_seeds_of_two_types_sort_and_a_ledger_with_no_seed_says_why_the_block_is_absent(capsys):
    """Findings 6 and 7: one seed of another type lost the whole report, one
    ledger with no seed dropped the block without a word, and a seed that
    holds most of the games printed figures with no warning."""
    rng = np.random.default_rng(9)
    L = ledgers(rng, 30, 3)
    same = certify.aggregate(L, bootstrap=20)["by_seed"]
    L[0]["seed"] = str(L[0]["seed"])                           # one game moves to a seed of its own
    mixed = certify.aggregate(L, bootstrap=20)["by_seed"]
    assert mixed["seeds"] == same["seeds"] + 1
    L[1]["seed"] = None
    rep = certify.aggregate(L, bootstrap=20)
    assert "by_seed" not in rep and rep["by_seed_absent"] == "1 of 90 ledgers name no seed"
    certify._print_report({**rep, "skips": {}})
    assert "no seed-level block: 1 of 90 ledgers name no seed" in capsys.readouterr().out
    heavy = ledgers(rng, 4, 1) + [{**g, "seed": 7} for g in ledgers(rng, 60, 1)]
    rep = certify.aggregate(heavy, bootstrap=20)
    assert "5 seeds, and the largest holds 94% of the games" in rep["by_seed"]["warning"]
    certify._print_report({**rep, "skips": {}})
    assert "WARNING: 5 seeds" in capsys.readouterr().out
