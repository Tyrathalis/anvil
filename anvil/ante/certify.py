"""Ante certification runner (design §7 + m2-rl-plan D4).

Streams a trajectory store through the v0 ledger (anvil/ante/ledger.py) and
reports the two certification statistics:

  1. **Zero-mean**: every correction class sums to ~0 (per-node pooled AND
     game-clustered SEs — a bias here is a ledger bug, since corrections are
     zero-mean by construction).
  2. **Convergence**: corrected winrate reaches the truth no slower than raw
     (variance ratio + bootstrap CI; on an identical-deck mirror store the
     truth is 50% and the report adds |running mean − 0.5| curves).

The play/draw ("die") correction uses a leave-one-out empirical on-play
winrate per game — c_i computed from every OTHER game — so it stays exactly
zero-mean over the die roll while removing the play-advantage variance.

Games that share a seed share their deal (the common-random-number stores
play one seed under several salts), so they are not independent draws. The
report's top-level figures treat every game as one draw and are kept as they
were, so a report on file reproduces. Its `by_seed` block is the same read
with the seed as the unit: the split-half beta is fitted on the other half of
the SEEDS, every standard error is clustered on the seed, and the bootstrap
resamples seeds. Where a seed holds more than one game, `by_seed` is the read
(docs/ops/neon-bars-review-2026-12-09.md, finding 1 of its code notes).

The block holds two variance ratios, and they answer two questions.
`var_ratio` is the per-game one, as at the top level, with an interval over
seeds. `var_ratio_of_mean` is the ratio of the clustered variances of the
MEAN, corrected over raw: it says how many seeds a corrected read saves, and
it is the lower of the two where the corrections take out what a seed's
games share. `var_ratio_insample` is the ratio at the beta fitted on the
very games it corrects, with that fit repeated in each resample; it is 1
minus a squared correlation, so it cannot pass 1 and flatters, and it is
printed to bound the split-half figure from below and not as the read.
A block on few seeds, or on one seed that holds most of the games, carries a
`warning`; a store whose ledgers name no seed gets `by_seed_absent` and its
reason in place of the block.

Works on any obs store (zero-mean + variance ratio are mirror-agnostic; the
50%-truth checks activate when every game is deck-vs-same-deck):

  uv run python -m anvil.ante.certify \\
      --store data/trajectories/<mirror-run> \\
      --ckpt data/training/d2-sa/last.pt \\
      --out data/runs/ante-cert.json
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path

import numpy as np

from anvil.ante.ledger import MC_SAMPLES, ValueEvaluator, game_ledger
from anvil.store.trajectories import open_store
from anvil.training.dataset import _split_of

CLASSES = ("opener", "draw")


def _mean_se(x: np.ndarray) -> tuple[float, float]:
    if len(x) == 0:
        return float("nan"), float("nan")
    return float(x.mean()), float(x.std(ddof=1) / max(len(x), 2) ** 0.5)


def _cluster_mean_se(total: np.ndarray, count: np.ndarray) -> tuple[float, float]:
    """A mean over units from each cluster's sum and unit count, with its
    cluster-robust standard error (the ratio estimator's linearisation)."""
    k, n = len(total), float(count.sum())
    if n == 0 or k < 2:
        return float("nan"), float("nan")
    m = float(total.sum() / n)
    e = total - m * count
    return m, float(np.sqrt(k / (k - 1) * float((e**2).sum())) / n)


def by_seed(
    raw: np.ndarray, lsum: np.ndarray, luck: np.ndarray, class_game: dict[str, np.ndarray],
    class_node: dict[str, tuple[np.ndarray, np.ndarray]], seeds: list, bootstrap: int = 2000, seed: int = 0,
) -> dict:
    """The certification figures with the seed as the unit (module docstring).

    `class_node[c]` is each game's sum of the class's node corrections and its
    node count. A seed's half is its rank among the sorted seeds, so the block
    does not depend on the order the games were read in. `lsum` carries the
    die term as `aggregate` computed it, which leaves out the game and not its
    seed: a game's on-play rate reads its seed's other games, at a weight of
    (games a seed - 1) / (games - 1).
    """
    uniq = sorted(set(seeds), key=lambda s: (type(s).__name__, s))    # seeds of two types still sort
    rank = {s: i for i, s in enumerate(uniq)}
    cl = np.array([rank[s] for s in seeds])
    k, n = len(uniq), len(seeds)
    ones = np.ones(n)

    def sums(z: np.ndarray) -> np.ndarray:
        return np.bincount(cl, weights=z, minlength=k)

    size = sums(ones)
    half = cl % 2
    beta_of = {}
    for h in (0, 1):
        m = half == h
        v = lsum[m].var(ddof=1) if m.sum() > 1 else 0.0
        beta_of[1 - h] = float(np.cov(raw[m], lsum[m])[0, 1] / v) if v > 1e-12 else 0.0
    beta_arr = np.where(half == 0, beta_of[0], beta_of[1])
    corrected, corrected_cv = raw - lsum, raw - beta_arr * lsum

    # the bootstrap draws seeds; a drawn seed brings all its games. A variance
    # over the drawn games is computed from the seeds' sums of z and z squared.
    rng = np.random.default_rng([seed, 1])  # its own stream: the game-level draws stay as they were
    draw = rng.integers(0, k, size=(bootstrap, k))
    cnt = size[draw].sum(axis=1)

    def boot_moments(z: np.ndarray, w: np.ndarray) -> np.ndarray:
        return sums(z * w)[draw].sum(axis=1)

    def boot_cov(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        return (boot_moments(a, b) - boot_moments(a, ones) * boot_moments(b, ones) / cnt) / (cnt - 1)

    rv = boot_cov(raw, raw)
    ok = rv > 1e-6

    def ci(b: np.ndarray) -> list[float]:
        b = b[ok & np.isfinite(b)]
        return [round(float(np.quantile(b, q)), 4) for q in (0.05, 0.95)] if len(b) else [float("nan")] * 2

    def vr(z: np.ndarray) -> tuple[float, list[float]]:
        return round(float(z.var(ddof=1) / raw.var(ddof=1)), 4), ci(boot_cov(z, z) / rv)

    # beta fitted on the games it corrects, again in every resample: the in-sample ratio, 1 - r^2
    c_rl, v_l = boot_cov(raw, lsum), boot_cov(lsum, lsum)
    with np.errstate(divide="ignore", invalid="ignore"):
        refit = np.where(v_l > 1e-12, (rv - c_rl**2 / v_l) / rv, 1.0)
    v_full = lsum.var(ddof=1)
    insample = 1.0 - (float(np.cov(raw, lsum)[0, 1]) ** 2 / (v_full * raw.var(ddof=1)) if v_full > 1e-12 else 0.0)

    # the ratio of the clustered variances of the mean: seeds' sums about the mean, corrected over raw
    n_draw = size[draw]

    def boot_about(z: np.ndarray) -> np.ndarray:
        s = sums(z)[draw]
        return ((s - n_draw * (s.sum(axis=1) / cnt)[:, None]) ** 2).sum(axis=1)

    about_raw = boot_about(raw)

    def of_mean(z: np.ndarray, se_z: float, se_raw: float) -> tuple[float, list[float]]:
        with np.errstate(divide="ignore", invalid="ignore"):
            b = boot_about(z) / about_raw
        return round((se_z / se_raw) ** 2, 4) if se_raw > 0 else float("nan"), ci(b)

    def mean_se(z: np.ndarray) -> tuple[float, float]:
        return _cluster_mean_se(sums(z), size)

    classes = {}
    for c, game in class_game.items():
        node_sum, node_n = class_node[c]
        nm, nse = _cluster_mean_se(sums(node_sum), sums(node_n))
        gm, gse = mean_se(game)
        classes[c] = {
            "corr_mean_node": round(nm, 6), "corr_se_node": round(nse, 6),
            "t_node": round(nm / nse, 2) if nse > 0 else None,
            "seat0_sum_mean_game": round(gm, 6), "seat0_sum_se_game": round(gse, 6),
            "t_game": round(gm / gse, 2) if gse > 0 else None,
        }
    rm, rse = mean_se(raw)
    cm, cse = mean_se(corrected)
    vm, vse = mean_se(corrected_cv)
    lm, lse = mean_se(luck)
    vr1, vr1_ci = vr(corrected)
    vrb, vrb_ci = vr(corrected_cv)
    om1, om1_ci = of_mean(corrected, cse, rse)
    omb, omb_ci = of_mean(corrected_cv, vse, rse)
    share = float(size.max() / n)
    warning = None
    if k < 20 or share > 0.2:
        warning = (f"{k} seeds, and the largest holds {100 * share:.0f}% of the games: the seed halves and the "
                   "bootstrap over seeds say little")
    return {
        "seeds": k,
        "games_a_seed_max": int(size.max()),
        "largest_seed_share": round(share, 4), "warning": warning,
        "raw_winrate": round(rm, 4), "raw_se": round(rse, 4),
        "corrected_winrate": round(cm, 4), "corrected_se": round(cse, 4),
        "corrected_cv_winrate": round(vm, 4), "corrected_cv_se": round(vse, 4),
        "beta_hat": [round(beta_of[0], 4), round(beta_of[1], 4)],
        "ledger_mean": round(lm, 6), "ledger_se": round(lse, 6),
        "ledger_t": round(lm / lse, 2) if lse > 0 else None,
        "var_ratio": vr1, "var_ratio_ci90": vr1_ci,
        "var_ratio_cv": vrb, "var_ratio_cv_ci90": vrb_ci,
        "var_ratio_of_mean": om1, "var_ratio_of_mean_ci90": om1_ci,
        "var_ratio_of_mean_cv": omb, "var_ratio_of_mean_cv_ci90": omb_ci,
        "var_ratio_insample": round(insample, 4), "var_ratio_insample_ci90": ci(refit),
        "classes": classes,
    }


def aggregate(ledgers: list[dict], bootstrap: int = 2000, seed: int = 0) -> dict:
    n = len(ledgers)
    raw = np.array([1.0 if L["winner"] == 0 else 0.0 for L in ledgers])
    luck = np.zeros(n)  # seat0 luck from opener+draw corrections
    per_class_node = {c: [] for c in CLASSES}
    per_class_game = {c: np.zeros(n) for c in CLASSES}  # signed seat0 sums
    for i, L in enumerate(ledgers):
        for r in L["nodes"]:
            sign = 1.0 if r["p"] == 0 else -1.0
            luck[i] += sign * r["corr"]
            per_class_node[r["cls"]].append(r["corr"])
            per_class_game[r["cls"]][i] += sign * r["corr"]

    # die: leave-one-out on-play winrate
    onp = np.array([L["on_play"] if L["on_play"] is not None else -1 for L in ledgers])
    have = onp >= 0
    onp_win = np.where(onp == np.array([L["winner"] for L in ledgers]), 1.0, 0.0)
    die = np.zeros(n)
    if have.sum() > 1:
        s, m = onp_win[have].sum(), int(have.sum())
        c_i = (s - onp_win) / (m - 1)  # leave-one-out c per game
        die = np.where(have, np.where(onp == 0, c_i - 0.5, 0.5 - c_i), 0.0)

    lsum = luck + die
    corrected = raw - lsum
    # Fitted control-variate coefficient (split-half, so each game's beta is
    # out-of-sample): with a noisy critic the raw AIVAT corrections (beta=1)
    # can ADD variance; beta* = cov(raw, L)/var(L) is the optimal shrinkage
    # and converges to 1 as the critic sharpens. Zero-mean is preserved for
    # any beta independent of the game's own chance outcomes.
    half = np.arange(n) % 2
    beta_of = {}
    for h in (0, 1):
        m = half == h
        v = lsum[m].var(ddof=1)
        beta_of[1 - h] = float(np.cov(raw[m], lsum[m])[0, 1] / v) if v > 1e-12 else 0.0
    beta_arr = np.where(half == 0, beta_of[0], beta_of[1])
    corrected_cv = raw - beta_arr * lsum

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n, size=(bootstrap, n))
    rv = raw[idx].var(axis=1, ddof=1)
    ok = rv > 1e-6  # drop degenerate resamples (near-constant raw outcomes)

    def _vr(z: np.ndarray) -> tuple[float, list[float]]:
        b = z[idx].var(axis=1, ddof=1)[ok] / rv[ok] if ok.any() else np.array([float("nan")])
        return (
            round(float(z.var(ddof=1) / raw.var(ddof=1)), 4),
            [round(float(np.quantile(b, q)), 4) for q in (0.05, 0.95)],
        )

    classes = {}
    for c in CLASSES:
        node = np.array(per_class_node[c])
        game = per_class_game[c]
        nm, nse = _mean_se(node)
        gm, gse = _mean_se(game)
        classes[c] = {
            "n_nodes": int(len(node)),
            "corr_mean_node": round(nm, 6),
            "corr_se_node": round(nse, 6),
            "t_node": round(nm / nse, 2) if nse > 0 else None,
            "seat0_sum_mean_game": round(gm, 6),
            "seat0_sum_se_game": round(gse, 6),
            "t_game": round(gm / gse, 2) if gse > 0 else None,
            "corr_abs_mean": round(float(np.abs(node).mean()), 6) if len(node) else None,
        }

    rm, rse = _mean_se(raw)
    cm, cse = _mean_se(corrected)
    vm, vse = _mean_se(corrected_cv)
    lm, lse = _mean_se(luck)
    vr1, vr1_ci = _vr(corrected)
    vrb, vrb_ci = _vr(corrected_cv)
    mirror = all(L["decks"][0] == L["decks"][1] for L in ledgers)
    out = {
        "games": n,
        "mirror": mirror,
        "raw_winrate": round(rm, 4),
        "raw_se": round(rse, 4),
        "corrected_winrate": round(cm, 4),
        "corrected_se": round(cse, 4),
        "corrected_cv_winrate": round(vm, 4),
        "corrected_cv_se": round(vse, 4),
        "beta_hat": [round(beta_of[0], 4), round(beta_of[1], 4)],
        "corr_raw_lsum": round(float(np.corrcoef(raw, lsum)[0, 1]), 4) if lsum.var() > 0 else None,
        "ledger_mean": round(lm, 6),
        "ledger_se": round(lse, 6),
        "ledger_t": round(lm / lse, 2) if lse > 0 else None,
        "die_onplay_winrate": round(float(onp_win[have].mean()), 4) if have.any() else None,
        "die_n": int(have.sum()),
        "var_ratio": vr1,
        "var_ratio_ci90": vr1_ci,
        "var_ratio_cv": vrb,
        "var_ratio_cv_ci90": vrb_ci,
        "effective_sample_multiplier": round(
            float(raw.var(ddof=1) / max(corrected_cv.var(ddof=1), 1e-12)), 3
        ),
        "classes": classes,
    }
    if mirror:
        # bootstrap RMSE-to-truth (0.5) grid: the convergence-rate comparison
        grid = [g for g in (50, 100, 200, 400, 800, 1600, 3200, 6400, 12800) if g <= n]
        curves = {"n": grid, "raw_rmse": [], "corrected_rmse": [], "corrected_cv_rmse": []}
        for g in grid:
            sub = rng.integers(0, n, size=(500, g))
            for key, z in (
                ("raw_rmse", raw),
                ("corrected_rmse", corrected),
                ("corrected_cv_rmse", corrected_cv),
            ):
                curves[key].append(
                    round(float(np.sqrt(((z[sub].mean(axis=1) - 0.5) ** 2).mean())), 4)
                )
        out["convergence"] = curves
    unseeded = sum(1 for L in ledgers if L.get("seed") is None)
    if unseeded:
        out["by_seed_absent"] = f"{unseeded} of {len(ledgers)} ledgers name no seed"
    elif len({L["seed"] for L in ledgers}) < 4:
        out["by_seed_absent"] = "fewer than four seeds"
    else:
        node = {
            c: (
                np.array([sum(r["corr"] for r in L["nodes"] if r["cls"] == c) for L in ledgers]),
                np.array([float(sum(1 for r in L["nodes"] if r["cls"] == c)) for L in ledgers]),
            )
            for c in CLASSES
        }
        out["by_seed"] = by_seed(raw, lsum, luck, per_class_game, node, [L["seed"] for L in ledgers], bootstrap, seed)
    return out


def load_ledgers(path: Path) -> tuple[list[dict], int]:
    """Re-aggregation input: per-game ledger JSONL from a prior run, with
    v1.1 semantics applied (re-deal opener nodes dropped by per-player deal
    index — pre-v1.1 ledgers contain them; see ledger.py)."""
    ledgers = []
    dropped = 0
    for line in path.read_text().splitlines():
        L = json.loads(line)
        deal_idx: Counter = Counter()
        kept = []
        for r in L["nodes"]:
            if r["cls"] == "opener":
                if deal_idx[r["p"]] > 0:
                    dropped += 1
                    deal_idx[r["p"]] += 1
                    continue
                deal_idx[r["p"]] += 1
            kept.append(r)
        L["nodes"] = kept
        ledgers.append(L)
    return ledgers, dropped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=None, help="store dir (comma-list ok)")
    ap.add_argument("--ckpt", default="data/training/d2-sa/last.pt")
    ap.add_argument("--split", default=None, choices=[None, "val", "valpair", "train"])
    ap.add_argument("--max-games", type=int, default=None)
    ap.add_argument("--mc", type=int, default=MC_SAMPLES)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--out", required=True, help="JSON report path")
    ap.add_argument(
        "--ledger-out", default=None, help="per-game ledger JSONL (default: <out>.ledger.jsonl)"
    )
    ap.add_argument(
        "--from-ledger",
        default=None,
        help="re-aggregate a prior run's per-game ledger JSONL "
        "(no GPU; applies current estimator + node semantics)",
    )
    ap.add_argument(
        "--full-vis",
        action="store_true",
        help="score the ledger on full-visibility windows whatever the ckpt's fine-tune stamp "
        "says (an Ante re-measure: a policy checkpoint's value head read as an omniscient "
        "critic — a VALUE instrument only, never a policy read)",
    )
    a = ap.parse_args()

    if a.from_ledger:
        ledgers, dropped = load_ledgers(Path(a.from_ledger))
        report = {
            "from_ledger": a.from_ledger,
            "skips": {"opener_redeal_filtered": dropped},
            **aggregate(ledgers),
        }
        Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
        _print_report(report)
        print(f"[ante] report -> {a.out}")
        return
    if not a.store:
        ap.error("--store is required unless --from-ledger is given")

    ev = ValueEvaluator(a.ckpt, batch=a.batch, full_vis=True if a.full_vis else None)
    store = open_store(a.store)
    games = store.game_indices()
    if a.split:
        games = [g for g in games if _split_of(g) == a.split]
    if a.max_games:
        games = games[: a.max_games]
    print(
        f"[ante] ckpt step {ev.step}, {len(games)} games from {a.store}"
        f"{f' (split={a.split})' if a.split else ''}"
    )

    ledger_path = Path(a.ledger_out or f"{a.out}.ledger.jsonl")
    ledgers: list[dict] = []
    skips: Counter = Counter()
    n_nodes = 0
    t0 = time.time()
    with open(ledger_path, "w") as lf:
        for j, g in enumerate(games):
            try:
                traj = store.game(g)
            except Exception as e:
                if "did not decompress" in str(e):
                    skips["quarantined_frame"] += 1
                    continue
                raise
            L = game_ledger(ev, traj, store.winner_seat(g), mc=a.mc)
            if L is None:
                skips["non_decisive"] += 1
                continue
            ledgers.append(L)
            skips.update(L["skips"])
            n_nodes += len(L["nodes"])
            lf.write(json.dumps(L) + "\n")
            if (j + 1) % 100 == 0 or j + 1 == len(games):
                dt = time.time() - t0
                print(
                    f"[ante] {j + 1}/{len(games)} games, {n_nodes} nodes, "
                    f"{dt / (j + 1):.2f} s/game",
                    flush=True,
                )

    report = {
        "ckpt": ev.ckpt,
        "step": ev.step,
        "full_vis": ev.full_vis,
        "store": a.store,
        "split": a.split,
        "mc_samples": a.mc,
        "wall_s": round(time.time() - t0, 1),
        "skips": dict(skips),
        "emb_misses": dict(ev.emb_misses.most_common(20)),
        **aggregate(ledgers),
    }
    Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
    _print_report(report)
    print(f"[ante] report -> {a.out}\n[ante] per-game ledger -> {ledger_path}")


def _print_report(report: dict) -> None:
    print(f"\n[ante] {report['games']} decisive games, mirror={report['mirror']}")
    print(f"[ante] raw          {report['raw_winrate']:.4f} ± {report['raw_se']:.4f}")
    print(
        f"[ante] corrected    {report['corrected_winrate']:.4f} ± {report['corrected_se']:.4f} "
        f"(beta=1, var ratio {report['var_ratio']}, CI90 {report['var_ratio_ci90']})"
    )
    print(
        f"[ante] corrected_cv {report['corrected_cv_winrate']:.4f} ± {report['corrected_cv_se']:.4f} "
        f"(beta_hat {report['beta_hat']}, var ratio {report['var_ratio_cv']}, "
        f"CI90 {report['var_ratio_cv_ci90']})"
    )
    print(
        f"[ante] corr(raw, ledger) {report['corr_raw_lsum']}, "
        f"effective-sample x{report['effective_sample_multiplier']}"
    )
    print(
        f"[ante] ledger mean {report['ledger_mean']:.6f} ± {report['ledger_se']:.6f} "
        f"(t={report['ledger_t']})"
    )
    for c, r in report["classes"].items():
        print(
            f"[ante]   {c}: n={r['n_nodes']}, node mean {r['corr_mean_node']} "
            f"± {r['corr_se_node']} (t={r['t_node']}), game-sum t={r['t_game']}, "
            f"|corr| mean {r['corr_abs_mean']}"
        )
    if report.get("by_seed_absent"):
        print(f"[ante] no seed-level block: {report['by_seed_absent']}; the figures above take every game as one draw")
    s = report.get("by_seed")
    if s:
        print(
            f"[ante] by seed ({s['seeds']} seeds, at most {s['games_a_seed_max']} games a seed): "
            f"raw {s['raw_winrate']:.4f} ± {s['raw_se']:.4f}, corrected_cv {s['corrected_cv_winrate']:.4f} "
            f"± {s['corrected_cv_se']:.4f}"
        )
        print(
            f"[ante]   var ratio {s['var_ratio']} CI90 {s['var_ratio_ci90']} at beta=1; {s['var_ratio_cv']} "
            f"CI90 {s['var_ratio_cv_ci90']} at beta_hat {s['beta_hat']} (a game's variance, the interval over seeds)"
        )
        print(
            f"[ante]   var ratio of the mean, clustered on the seed: {s['var_ratio_of_mean']} CI90 "
            f"{s['var_ratio_of_mean_ci90']} at beta=1; {s['var_ratio_of_mean_cv']} CI90 {s['var_ratio_of_mean_cv_ci90']} "
            "at beta_hat"
        )
        print(
            f"[ante]   in sample (beta fitted on the games it corrects; it cannot pass 1): {s['var_ratio_insample']} "
            f"CI90 {s['var_ratio_insample_ci90']}"
        )
        if s.get("warning"):
            print(f"[ante]   WARNING: {s['warning']}")
        print(f"[ante]   ledger mean {s['ledger_mean']:.6f} ± {s['ledger_se']:.6f} (t={s['ledger_t']})")
        for c, r in s["classes"].items():
            print(
                f"[ante]   {c}: node mean {r['corr_mean_node']} ± {r['corr_se_node']} (t={r['t_node']}), "
                f"game-sum t={r['t_game']}"
            )
    print(f"[ante] skips: {report.get('skips')}")


if __name__ == "__main__":
    main()
