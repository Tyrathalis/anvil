"""A read's variance split into game, deck and training run (`anvil.v2.variance`; `O-078`).

The data here is made with known components, so each claim of the module is
held against the truth and not against the module's own arithmetic: the
estimates are unbiased on unbalanced designs, the parts of the mean's
variance add up to the variance the mean really has, the jackknife's error
is the spread the estimate really has, and a design that cannot separate two
sources says which figure holds both.
"""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from anvil.v2 import variance

TRUE = {"game": 0.20, "deck": 0.010, "run": 0.004, "run_x_deck": 0.006}
FOUR = tuple(TRUE)          # the sources of a split made without keys


def make(rng, runs=4, decks=30, mean_games=3.0, true=TRUE, binary=False, drop=0.15):
    """Games of a crossed design with unequal cells: a cell's games are
    Poisson, and some cells are empty."""
    a = rng.normal(0, math.sqrt(true["run"]), runs)
    b = rng.normal(0, math.sqrt(true["deck"]), decks)
    c = rng.normal(0, math.sqrt(true["run_x_deck"]), (runs, decks))
    ys, rs, ds = [], [], []
    for r in range(runs):
        for d in range(decks):
            n = 0 if rng.random() < drop else int(rng.poisson(mean_games))
            p = 0.5 + a[r] + b[d] + c[r, d]
            for _ in range(n):
                y = float(rng.random() < p) if binary else p + rng.normal(0, math.sqrt(true["game"]))
                ys.append(y)
                rs.append(f"fit{r}")
                ds.append(f"deck{d}")
    return ys, rs, ds


def brute(ys, rs, ds):
    """The four pair means, every pair looked at."""
    acc = {(sr, sd): [0.0, 0] for sr in (True, False) for sd in (True, False)}
    for i, j in itertools.combinations(range(len(ys)), 2):
        t = acc[(rs[i] == rs[j], ds[i] == ds[j])]
        t[0] += (ys[i] - ys[j]) ** 2 / 2
        t[1] += 1
    return {k: (s / n if n else None) for k, (s, n) in acc.items()}


def test_the_components_are_the_four_pair_means_solved():
    ys, rs, ds = make(np.random.default_rng(0), runs=3, decks=7)
    d = brute(ys, rs, ds)
    ss, sd, dsame, dd = d[(True, True)], d[(True, False)], d[(False, True)], d[(False, False)]
    s = variance.split(ys, rs, ds)
    assert s["components"]["game"] == pytest.approx(ss)
    assert s["components"]["run"] == pytest.approx(dd - sd)
    assert s["components"]["deck"] == pytest.approx(dd - dsame)
    assert s["components"]["run_x_deck"] == pytest.approx(sd + dsame - dd - ss)
    assert s["holds"] == {} and sum(s["pairs"].values()) == len(ys) * (len(ys) - 1) // 2


def test_the_estimates_are_unbiased_on_unbalanced_designs():
    rng = np.random.default_rng(1)
    got = {k: [] for k in FOUR}
    for _ in range(400):
        s = variance.split(*make(rng))
        for k in FOUR:
            got[k].append(s["components"][k])
    for k, xs in got.items():
        mean, se = np.mean(xs), np.std(xs, ddof=1) / math.sqrt(len(xs))
        assert abs(mean - TRUE[k]) < 4 * se, (k, mean, TRUE[k], se)
        assert se < 0.25 * TRUE[k]              # the test can tell the truth from half of it
    # an estimate is not cut at zero: a small component reads negative in some designs
    assert min(got["run"]) < 0


def test_the_parts_of_the_means_variance_add_up_to_the_variance_the_mean_has():
    rng = np.random.default_rng(2)
    means, claimed = [], []
    for _ in range(1500):
        ys, rs, ds = make(rng, runs=3, decks=12, mean_games=2.0)
        means.append(np.mean(ys))
        s = variance.split(ys, rs, ds)
        claimed.append(s["mean_variance"])
        assert s["mean_variance"] == pytest.approx(sum(v for v in s["of_the_mean"].values() if v is not None))
    real = np.var(means, ddof=1)
    # the variance of a variance over 1,500 draws: about 4% of itself
    assert np.mean(claimed) == pytest.approx(real, rel=0.12)
    # the per-game error alone would have missed most of it
    assert TRUE["game"] / 60 < 0.6 * real


def test_each_part_is_weighted_by_the_groups_its_source_varies_over():
    """With the interaction the largest source, the mean's variance is right
    only if the interaction is spread over cells and not over decks or runs."""
    true = {"game": 0.02, "deck": 0.002, "run": 0.001, "run_x_deck": 0.08}
    rng = np.random.default_rng(12)
    means, claimed, parts = [], [], []
    for _ in range(1500):
        ys, rs, ds = make(rng, runs=4, decks=10, mean_games=4.0, true=true)
        means.append(np.mean(ys))
        s = variance.split(ys, rs, ds)
        claimed.append(s["mean_variance"])
        parts.append(s["of_the_mean"]["run_x_deck"])
    real = np.var(means, ddof=1)
    assert np.mean(claimed) == pytest.approx(real, rel=0.12)
    assert np.mean(parts) > 0.4 * real          # the interaction is most of it, so its weight is what is tested


def test_the_jackknife_over_decks_is_the_spread_the_estimate_has():
    rng = np.random.default_rng(3)
    est, se = {k: [] for k in ("game", "deck", "run_x_deck")}, {k: [] for k in ("game", "deck", "run_x_deck")}
    for _ in range(300):
        s = variance.split(*make(rng, runs=4, decks=40))
        for k in est:
            est[k].append(s["components"][k])
            se[k].append(s["se"][k])
    for k in est:
        assert np.mean(se[k]) == pytest.approx(np.std(est[k], ddof=1), rel=0.25), k


def test_one_large_read_recovers_each_component_within_its_error():
    s = variance.split(*make(np.random.default_rng(4), runs=6, decks=400, mean_games=4.0))
    for k in ("game", "deck", "run_x_deck"):
        assert abs(s["components"][k] - TRUE[k]) < 3.5 * s["se"][k], k
    # six fits say little of the fit-to-fit variance, and the report says how little
    lo, hi = s["run_range95"]
    assert s["run_df"] == 5 and lo == pytest.approx(0.3896, abs=1e-3) and hi == pytest.approx(6.015, abs=1e-2)
    assert lo * s["components"]["run"] < TRUE["run"] < hi * s["components"]["run"]


def test_win_or_loss_games_split_the_same_way():
    """A game's own variance is p(1 - p): with wins and losses the game
    component is its mean over the cells, and the others are the effects'."""
    rng = np.random.default_rng(5)
    true = {"game": 0.0, "deck": 0.010, "run": 0.004, "run_x_deck": 0.006}
    got = {k: [] for k in FOUR}
    for _ in range(300):
        s = variance.split(*make(rng, true=true, binary=True))
        for k in FOUR:
            got[k].append(s["components"][k])
    want = {**true, "game": 0.25 - (true["deck"] + true["run"] + true["run_x_deck"])}
    for k, xs in got.items():
        assert abs(np.mean(xs) - want[k]) < 4 * np.std(xs, ddof=1) / math.sqrt(len(xs)), k


def test_one_run_gives_no_run_figure_and_says_what_the_deck_figure_holds():
    rng = np.random.default_rng(6)
    got = []
    s: dict = {}
    for _ in range(300):
        ys, rs, ds = make(rng, runs=1, decks=60)
        s = variance.split(ys, rs, ds)
        assert s["components"]["run"] is None and s["components"]["run_x_deck"] is None
        assert s["run_range95"] is None and s["not_estimable"] == ["run"]
        assert s["holds"] == {"deck": "deck + run_x_deck"}
        assert s["se_runs"] is None and s["se_games"] > 0 and s["components"]["seed"] is None
        got.append(s["components"]["deck"])
    assert abs(np.mean(got) - (TRUE["deck"] + TRUE["run_x_deck"])) < 4 * np.std(got, ddof=1) / math.sqrt(300)
    text = "\n".join(variance.lines(s))
    assert "run: not estimable from this design" in text and "holds deck + run_x_deck" in text


def test_one_game_a_cell_cannot_tell_a_game_from_the_interaction():
    rng = np.random.default_rng(7)
    got = {"game": [], "run": [], "deck": []}
    for _ in range(300):
        a = rng.normal(0, math.sqrt(TRUE["run"]), 4)
        b = rng.normal(0, math.sqrt(TRUE["deck"]), 30)
        ys, rs, ds = [], [], []
        for r in range(4):
            for d in range(30):
                ys.append(0.5 + a[r] + b[d] + rng.normal(0, math.sqrt(TRUE["game"] + TRUE["run_x_deck"])))
                rs.append(r)
                ds.append(d)
        s = variance.split(ys, rs, ds)
        assert s["holds"] == {"game": "game + run_x_deck"} and s["se_games"] is None and s["se_runs"] > 0
        assert s["components"]["run_x_deck"] is None and s["pairs"]["same_run_same_deck"] == 0
        for k in got:
            got[k].append(s["components"][k])
    want = {"game": TRUE["game"] + TRUE["run_x_deck"], "run": TRUE["run"], "deck": TRUE["deck"]}
    for k, xs in got.items():
        assert abs(np.mean(xs) - want[k]) < 4 * np.std(xs, ddof=1) / math.sqrt(300), k


def test_runs_that_share_no_deck_still_give_a_run_figure():
    rng = np.random.default_rng(8)
    got = {"run": [], "deck": []}
    for _ in range(300):
        ys, rs, ds = [], [], []
        for r in range(4):
            a = rng.normal(0, math.sqrt(TRUE["run"]))
            for d in range(25):
                p = 0.5 + a + rng.normal(0, math.sqrt(TRUE["deck"] + TRUE["run_x_deck"]))
                for _ in range(3):
                    ys.append(p + rng.normal(0, math.sqrt(TRUE["game"])))
                    rs.append(r)
                    ds.append((r, d))
        s = variance.split(ys, rs, ds)
        assert set(s["holds"]) == {"deck"} and s["pairs"]["other_run_same_deck"] == 0
        for k in got:
            got[k].append(s["components"][k])
    want = {"run": TRUE["run"], "deck": TRUE["deck"] + TRUE["run_x_deck"]}
    for k, xs in got.items():
        assert abs(np.mean(xs) - want[k]) < 4 * np.std(xs, ddof=1) / math.sqrt(300), k


def test_degenerate_designs_say_so_and_do_not_divide_by_nothing():
    one_deck = variance.split([1.0, 0.0, 1.0, 1.0], ["a", "a", "b", "b"], ["d"] * 4)
    assert one_deck["components"]["deck"] is None and one_deck["holds"] == {"run": "run + run_x_deck"}
    assert one_deck["run_range95"] is None          # the figure is not the run's alone
    assert one_deck["se"] == dict.fromkeys(variance.COMPONENTS)      # no deck to delete
    lonely = variance.split([1.0, 0.0], ["a", "b"], ["x", "y"])
    assert lonely["components"]["game"] == pytest.approx(0.5)
    assert lonely["holds"] == {"game": "game + deck + run + run_x_deck"}
    assert lonely["mean_variance"] == pytest.approx(0.25)
    empty = variance.split([], [], [])
    assert empty["components"] == dict.fromkeys(variance.COMPONENTS) and empty["mean_variance"] is None
    assert variance.lines(empty)[0].startswith("variance of the score")
    with pytest.raises(ValueError):
        variance.split([1.0], ["a"], [])


# --- runs read on the same seeds ---------------------------------------------------------------

SHARED = {"game": 0.12, "seed": 0.08, "deck": 0.010, "run": 0.004, "run_x_deck": 0.006}


def make_shared(rng, runs=3, decks=30, seeds=4, true=SHARED, drop=0.1):
    """Every run plays the same seeds of each deck, and a seed's games share
    a deal. A run misses some games."""
    a = rng.normal(0, math.sqrt(true["run"]), runs)
    b = rng.normal(0, math.sqrt(true["deck"]), decks)
    c = rng.normal(0, math.sqrt(true["run_x_deck"]), (runs, decks))
    deal = rng.normal(0, math.sqrt(true["seed"]), (decks, seeds))
    ys, rs, ds, ks = [], [], [], []
    for r in range(runs):
        for d in range(decks):
            for k in range(seeds):
                if rng.random() < drop:
                    continue
                ys.append(0.5 + a[r] + b[d] + c[r, d] + deal[d, k] + rng.normal(0, math.sqrt(true["game"])))
                rs.append(r)
                ds.append(d)
                ks.append((d, k))
    return ys, rs, ds, ks


def test_runs_on_the_same_seeds_split_the_shared_deal_from_the_game():
    rng = np.random.default_rng(20)
    got = {k: [] for k in variance.COMPONENTS}
    blind = {"deck": [], "run_x_deck": []}
    for _ in range(400):
        ys, rs, ds, ks = make_shared(rng)
        s = variance.split(ys, rs, ds, ks)
        assert s["holds"] == {} and s["seeds"] == len(set(ks))
        for k in variance.COMPONENTS:
            got[k].append(s["components"][k])
        without = variance.split(ys, rs, ds)
        for k in blind:
            blind[k].append(without["components"][k])
    for k, xs in got.items():
        assert abs(np.mean(xs) - SHARED[k]) < 4 * np.std(xs, ddof=1) / math.sqrt(len(xs)), (k, np.mean(xs))
    # without the keys the shared deal is read as deck variance, and the interaction goes negative
    assert np.mean(blind["deck"]) > SHARED["deck"] + 0.5 * SHARED["seed"] / 4
    assert np.mean(blind["run_x_deck"]) < 0


def test_the_means_variance_counts_a_shared_deal_once_for_all_its_runs():
    rng = np.random.default_rng(21)
    means, claimed, games_only = [], [], []
    for _ in range(1500):
        ys, rs, ds, ks = make_shared(rng, runs=3, decks=10, seeds=3)
        means.append(np.mean(ys))
        s = variance.split(ys, rs, ds, ks)
        claimed.append(s["mean_variance"])
        games_only.append(s["se_games"] ** 2 if not math.isnan(s["se_games"]) else 0.0)
        assert s["se_games"] != s["se_games"] or s["se_games"] <= s["se_all"] or s["components"]["run"] < 0 \
            or s["components"]["deck"] < 0 or s["components"]["run_x_deck"] < 0
    real = np.var(means, ddof=1)
    assert np.mean(claimed) == pytest.approx(real, rel=0.12)
    # games as independent draws would claim far less: a deal is one draw for three runs
    assert (SHARED["game"] + SHARED["seed"]) / 81 < 0.75 * np.mean(games_only)


def test_one_seed_a_deck_cannot_tell_the_seed_from_the_deck():
    rng = np.random.default_rng(22)
    got = {"deck": [], "run": [], "game": []}
    for _ in range(300):
        ys, rs, ds, ks = make_shared(rng, runs=4, decks=40, seeds=1, drop=0.0)
        s = variance.split(ys, rs, ds, ks)
        assert s["holds"] == {"deck": "deck + seed", "game": "game + run_x_deck"} and s["not_estimable"] == []
        for k in got:
            got[k].append(s["components"][k])
    want = {"deck": SHARED["deck"] + SHARED["seed"], "run": SHARED["run"],
            "game": SHARED["game"] + SHARED["run_x_deck"]}
    for k, xs in got.items():
        assert abs(np.mean(xs) - want[k]) < 4 * np.std(xs, ddof=1) / math.sqrt(300), k


def test_runs_that_share_no_seed_keep_the_seed_in_the_game():
    ys, rs, ds, _ = make_shared(np.random.default_rng(23))
    s = variance.split(ys, rs, ds, list(range(len(ys))))
    assert s["holds"] == {"game": "game + seed"} and s["components"]["seed"] is None
    plain = variance.split(ys, rs, ds)
    assert s["components"]["game"] == pytest.approx(plain["components"]["game"])
    assert s["se_all"] == pytest.approx(plain["se_all"])


def test_a_key_belongs_to_one_deck_and_is_met_once_in_a_run():
    with pytest.raises(ValueError, match="two decks"):
        variance.split([1.0, 0.0], ["a", "b"], ["x", "y"], ["k", "k"])
    with pytest.raises(ValueError, match="twice in the run"):
        variance.split([1.0, 0.0], ["a", "a"], ["x", "x"], ["k", "k"])
    with pytest.raises(ValueError, match="one row each"):
        variance.split([1.0, 0.0], ["a", "a"], ["x", "x"], ["k"])


def test_the_jackknife_holds_under_shared_seeds():
    rng = np.random.default_rng(24)
    names = ("game", "seed", "deck", "run_x_deck")
    est, se = {k: [] for k in names}, {k: [] for k in names}
    for _ in range(300):
        s = variance.split(*make_shared(rng, runs=3, decks=40))
        for k in names:
            est[k].append(s["components"][k])
            se[k].append(s["se"][k])
    for k in names:
        assert np.mean(se[k]) == pytest.approx(np.std(est[k], ddof=1), rel=0.25), k


@pytest.mark.parametrize("shared", [False, True])
def test_the_jackknife_is_the_split_done_again_without_each_deck(shared):
    """The module takes a deck's removal off its sums; here every removal is
    a split of the remaining rows from nothing."""
    rng = np.random.default_rng(25)
    if shared:
        ys, rs, ds, ks = make_shared(rng, runs=3, decks=9, seeds=3)
    else:
        ys, rs, ds = make(rng, runs=3, decks=9)
        ks = None
    s = variance.split(ys, rs, ds, ks)
    decks = sorted(set(ds))
    again = {k: [] for k in variance.COMPONENTS}
    for d in decks:
        keep = [i for i, x in enumerate(ds) if x != d]
        part = variance.split([ys[i] for i in keep], [rs[i] for i in keep], [ds[i] for i in keep],
                              None if ks is None else [ks[i] for i in keep])
        for k in variance.COMPONENTS:
            again[k].append(part["components"][k])
    m = len(decks)
    for k in variance.COMPONENTS:
        if s["components"][k] is None or k == "run":
            assert s["se"][k] is None        # deleting a deck says nothing of how few the runs are
            continue
        mean = sum(again[k]) / m
        assert s["se"][k] == pytest.approx(math.sqrt((m - 1) / m * sum((x - mean) ** 2 for x in again[k])), rel=1e-9)


def test_an_error_of_the_mean_is_never_under_the_one_with_fewer_sources():
    """With no run effect the run estimate is below zero in about half of all
    reads. The component is printed as it comes; the error with the runs as a
    sample is not put under the error over games by it (the Opus review of
    12-17, finding 3)."""
    rng = np.random.default_rng(31)
    none = {**TRUE, "run": 0.0, "run_x_deck": 0.0, "deck": 0.0}
    below = 0
    for _ in range(200):
        s = variance.split(*make(rng, runs=2, decks=20, true=none))
        below += s["components"]["run"] < 0
        assert s["se_runs"] >= s["se_games"] and s["se_all"] >= s["se_runs"]
        assert s["se"]["run"] is None
    assert 40 < below < 160
    # and a part below zero prints no share of the mean's variance
    while True:
        s = variance.split(*make(rng, runs=2, decks=20, true=none))
        if s["components"]["run"] < 0:
            break
    assert not any("% of the mean" in line for line in variance.lines(s))
