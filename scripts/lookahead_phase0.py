"""Phase 0 of the lookahead pilot, steps 1 and 2 (docs/design/v2-lookahead-pilot.md, "Phase 0").

    uv run python scripts/lookahead_phase0.py \
        --runs data/runs/la405pinarm-s0-20261205-203953 data/runs/la405pinarm-s1-20261205-203953 \
        --teacher data/training/big-run/iter-405/train/last.pt \
        --abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 --out scratch/lookahead-phase0

It reads searched games already on disk, a game at a time from the runs' worker directories
(anvil.training.lookahead_join), and plays nothing.

Step 1, the reconciliation table: the searched rows, how many each join method matched, the rows
set aside by reason, the candidates mapped, the windows with two or more candidates in S under
each label rule, the repeated labels, and the fired rows whose natural and applied options are
both in S.

Step 2, the dose table: the frozen teacher, read as the loader builds its windows (no plan
vector and no schedule tokens, which is the no-carry serving), over the eligible windows. For
each temperature at full weight it prints the gain across rolls with errors clustered by game and
by unordered matchup, the divergence of the target from the teacher, total variation overall and
on fired, unfired and floor windows, the share of windows whose top candidate changes, the
movement of pass probability in each direction, and the gain of a placebo that shuffles the
values among the members of S.

The table is printed for each configuration named in `--configs`:

    pilot       the allocation-sequence join; a label is dropped when different candidates share it
    older-rule  the allocation-sequence join; every repeated label is dropped (`--label-rule all`)
    reviewers   the old matcher (search_join.match_rows) alone, every repeated label dropped,
                crashed games kept: the data path of the two 12-13 reviews, for the acceptance
                check against their figures (the plan's table on 91,273 windows). It is not the
                older rule: the older rule on the allocation join is `older-rule` (90,644 windows
                on the 12-05 runs), printed beside it.

`--join` and `--label-rule` run one configuration of the caller's choosing instead. The printed
tables are also written as <out>/phase0.json, with the per-window statistics of each
configuration beside it as <out>/windows-<config>.npz.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from anvil.store.trajectories import OversizeFrame  # noqa: E402
from anvil.training.lookahead_data import (  # noqa: E402
    SearchedWindows,
    _pack,
    _unpack,
    choice_state,
    collate_lookahead,
    make_featurizer,
    searched_game_windows,
    split_counts,
    teacher_seats,
    tilt_fields,
)
from anvil.training.lookahead_join import (  # noqa: E402
    PRIORITY,
    BadFrame,
    WorkerReader,
    frame_error,
    join_game,
    run_games,
    run_outcomes,
)
from anvil.training.lookahead_target import (  # noqa: E402
    clustered_mean,
    cross_roll_gain,
    movement,
    shuffle_in_s,
    tilt_batch,
)

TEMPERATURES = (0.01, 0.025, 0.05, 0.10)
CONFIGS = {
    "pilot": {"join": "alloc", "rule": "cross", "keep_crashed": False},
    "older-rule": {"join": "alloc", "rule": "all", "keep_crashed": False},
    "reviewers": {"join": "old", "rule": "all", "keep_crashed": True},
}
# the two reviews' figures at full weight on 91,273 windows (the plan's table)
REFERENCE = {
    0.01: {"gain": 1.823, "kl": 0.60, "top": 29.0},
    0.025: {"gain": 1.359, "kl": 0.24, "top": 19.0},
    0.05: {"gain": 0.922, "kl": 0.094, "top": 12.0},
    0.10: {"gain": 0.551, "kl": 0.030, "top": 7.0},
}
PLACEBO_SEED = 20261213

# ------------------------------------------------------------------ step 1

_PW = None
_PW_ARGS: tuple = ()


def _init_worker(embed: str, abilities: str, surface_tasks: str) -> None:
    global _PW, _PW_ARGS
    _PW_ARGS = (embed, abilities, surface_tasks)
    _PW = make_featurizer(embed, abilities, surface_tasks, lookup_only=True)


def _reconcile_dir(args: tuple[str, str, list[int]]) -> Counter:
    """The reconciliation counts of one worker directory's games (the seeds the run's list gives it)."""
    run_dir, wd, seeds = args
    c: Counter = Counter()
    with WorkerReader(wd, run_outcomes(run_dir)) as reader:
        for seed in seeds:
            try:
                game = reader.game(seed)
            except (BadFrame, OversizeFrame) as e:
                c["frames_set_aside:" + frame_error(e)] += 1
                continue
            gj = join_game(game)
            c["games"] += 1
            c["rows_all_games"] += gj.counts["rows"]
            for j in gj.rows:
                if j.fired:
                    c["rows_fired_all_games"] += 1
                    c["fired_all_applied:" + str(j.row.get("applied"))] += 1
            if game.crashed:
                c["games_crashed"] += 1
                c["rows_in_crashed_games"] += gj.counts["rows"]
                continue
            c.update(gj.counts)
            c["games_census_capped"] += game.census_capped
            c["games_search_option_cap:" + str((game.header.get("search") or {}).get("opts"))] += 1
            for j in gj.rows:
                if j.fired:
                    c["fired_crash_free_applied:" + str(j.row.get("applied"))] += 1
                if j.row.get("by") == "nat_ambiguous":
                    c["rows_nat_ambiguous"] += 1
            for j in gj.rows:
                if j.reason is not None and j.fired:
                    c["fired_set_aside:" + j.reason] += 1
            seats = teacher_seats(game.header)
            for i, d in enumerate(game.decisions):
                if d.get("m") == PRIORITY and d.get("p") in seats and (i in gj.retries or i in gj.forced):
                    kind = "forced_asks" if i in gj.forced else "veto_retries"
                    c[kind] += 1
                    c[kind + "_no_return"] += choice_state(d, i in gj.retries) == "out"
            by_seq = {game.decisions[i]["s"]: (i, j) for i, j in gj.kept().items()}
            assert _PW is not None, "the worker's featurizer is built by _init_worker"
            for ex in searched_game_windows(_PW, game, gj, "searched", "cross", counts=c):
                i, j = by_seq[ex["meta_s"]]
                older = tilt_fields(j, dict(ex), game.decisions[i].get("opts") or [], "all")
                c["windows_s2_rule_all"] += older.n >= 2
                c["candidates_in_s_rule_all"] += older.n
    return c


def reconcile(runs: list[str], embed: str, abilities: str, surface_tasks: str, procs: int,
              only: list[str] | None = None) -> Counter:
    total: Counter = Counter()
    jobs: list[tuple[str, str, list[int]]] = []
    for r in runs:
        refs, listed = run_games(r, only)  # one attempt of a seed in a run
        total.update({"frames_reissued": listed["frames_reissued"], "frames_incomplete": listed["frames_incomplete"]})
        by_dir: dict[str, list[int]] = {}
        for wd, seed in refs:
            by_dir.setdefault(wd, []).append(seed)
        jobs += [(r, wd, seeds) for wd, seeds in by_dir.items()]
    with get_context("forkserver").Pool(procs, _init_worker, (embed, abilities, surface_tasks)) as pool:
        for c in pool.imap_unordered(_reconcile_dir, jobs):
            total.update(c)
    return total


def print_reconciliation(c: Counter) -> list[tuple[str, int]]:
    caps = {k.split(":", 1)[1] for k in c if k.startswith("games_search_option_cap:") and c[k]}
    # with no option cap (`opts` 0) every option the search left out is a mana ability
    unsearched = ("not searched: a mana ability (no option cap)" if caps <= {"0"}
                  else "not searched: a mana ability, or past the option cap")
    reasons = sorted(k for k in c if k.startswith("set_aside:"))
    frames = sorted(k for k in c if k.startswith("frames_set_aside:"))
    game_reasons = sorted(k for k in c if k.startswith("games_set_aside:"))
    events = sorted(k for k in c if k.startswith("alloc_events:"))
    lines: list[tuple[str, int]] = [
        ("games read", c["games"]),
        ("frames of a seed past its first (reissued; not read)", c["frames_reissued"]),
        ("frames cut short, oversize or corrupt (not read)", c["frames_incomplete"] + sum(c[k] for k in frames)),
        ("games with a crash (left out below)", c["games_crashed"]),
        ("searched rows, every game", c["rows_all_games"]),
        ("  of them where the rule fired", c["rows_fired_all_games"]),
        ("    applied as a forced play", c["fired_all_applied:act"]),
        ("    applied as a pass", c["fired_all_applied:pass"]),
        ("    the natural pick sampled", c["fired_all_applied:natural"]),
        ("    the forced play void, the natural line played", c["fired_all_applied:act_void"]),
        ("searched rows in crashed games", c["rows_in_crashed_games"]),
        ("allocation events in the census, crash-free games", sum(c[k] for k in events)),
    ]
    lines += [(f"  {k[13:]}", c[k]) for k in events]
    fired_cf = sorted(k for k in c if k.startswith("fired_crash_free_applied:"))
    lines += [("searched rows where the rule fired, crash-free games", sum(c[k] for k in fired_cf))]
    lines += [(f"  applied {k[25:]}", c[k]) for k in fired_cf]
    lines += [
        ("skipped-window rows (ev: alloc), crash-free games", c["alloc_rows"]),
        ("games whose census stops at its byte cap", c["games_census_capped"]),
        ("games set aside whole", sum(c[k] for k in game_reasons)),
    ]
    lines += [(f"  {k[16:]}", c[k]) for k in game_reasons]
    lines += [
        ("searched rows, crash-free games", c["rows"]),
        ("matched by the allocation sequence, checks passed", c["matched_alloc"]),
        ("matched by search_join.match_rows", c["matched_old"]),
        ("  naming the same decision", c["both_same_dec"]),
        ("kept", c["kept"]),
        ("  identity rows kept where match_rows names another decision", c["identity_kept_old_differs"]),
        ("  identity rows kept where match_rows names none", c["identity_kept_old_unmatched"]),
        ("set aside, in all", sum(c[k] for k in reasons)),
    ]
    for k in reasons:
        lines.append((f"  {k[10:]}", c[k]))
        lines.append(("    of them fired", c["fired_set_aside:" + k[10:]]))
    lines += [
        ("veto retries where the frame rule and the census differ", c["retry_rule_differs_census"]),
        ("forced asks of the teacher's seat", c["forced_asks"]),
        ("  with no return (left out; the rest have the choice loss off)", c["forced_asks_no_return"]),
        ("veto retries of the teacher's seat", c["veto_retries"]),
        ("  with no return (left out; the rest have the choice loss off)", c["veto_retries_no_return"]),
        ("kept rows with a window built", c["windows_built"]),
        ("kept rows whose window could not be built",
         sum(n for k, n in c.items() if k.startswith("window_error:")) + c["kept_row_without_window"]),
        ("searched options above pass", c["options"]),
        ("  with a candidate", c["options"] - c["options_no_candidate"]),
        ("  with no candidate (unmapped)", c["options_no_candidate"]),
        ("  with two valued rolls", c["options_two_rolls"]),
        ("  with one valued roll", c["options_one_roll"]),
        ("  void on every roll, one at least not by identity (unplayable)", c["options_void"]),
        ("  void on every roll by identity alone (not offered as indexed)", c["options_identity_void_only"]),
        ("  with no value for another cause", c["options_unvalued"]),
        ("candidates of the kept windows, pass included", c["candidates"]),
        ("  in S", c["cand_why:in_s"]),
        ("  outside S: the option void, unplayable (tilt_void)", c["cand_why:void"]),
        ("  outside S: the option void by identity alone (tilt_idvoid)", c["cand_why:identity_void"]),
        ("  outside S: one valued roll", c["cand_why:one_roll"]),
        ("  outside S: no value for another cause", c["cand_why:unvalued"]),
        (f"  outside S: {unsearched}", c["cand_why:unsearched"]),
        ("  outside S: a repeated label", c["cand_why:repeated_label"]),
        ("windows with two or more options valued on both rolls", c["windows_two_valued_options"]),
        ("windows with a repeated label", c["windows_with:labels_repeated"]),
        ("  repeated on one candidate (windows)", c["windows_with:labels_repeated_same"]),
        ("  repeated across candidates (windows)", c["windows_with:labels_repeated_cross"]),
        ("windows with a label shared with an unsearched option's candidate",
         c["windows_with:labels_shared_with_unsearched"]),
        ("windows with a candidate valued by several distinct plays", c["windows_with:candidates_several_plays"]),
        ("kept rows whose natural pick is one of several like options", c["nat_option_ambiguous"]),
        ("kept rows whose applied play is one of several like options", c["act_option_ambiguous"]),
        ("windows with S of two or more, narrowed rule", c["windows_s2"]),
        ("  candidates in S, narrowed rule", c["candidates_in_s"]),
        ("windows with S of two or more, every repeated label dropped", c["windows_s2_rule_all"]),
        ("  candidates in S, every repeated label dropped", c["candidates_in_s_rule_all"]),
        ("fired rows kept", c["fired"]),
        ("  applied as a forced play", c["fired_applied:act"]),
        ("  applied as a pass", c["fired_applied:pass"]),
        ("  the natural pick sampled", c["fired_applied:natural"]),
        ("  the forced play void, the natural line played", c["fired_applied:act_void"]),
        ("  with S of two or more", c["fired_s2"]),
        ("  natural pick identified (candidate)", c["fired_nat_identified"]),
        ("  applied choice identified (candidate)", c["fired_act_identified"]),
        ("  attempted choice identified (candidate)", c["fired_tried_identified"]),
        ("  natural pick in S", c["fired_nat_in_s"]),
        ("  applied choice in S", c["fired_act_in_s"]),
        ("  attempted choice in S", c["fired_tried_in_s"]),
        ("  natural and applied both in S", c["fired_nat_and_act_in_s"]),
        ("rows applied as a forced play", c["applied_act"]),
        ("  the sampled option is the option played", c["applied_act_tried_option_is_applied"]),
        ("  the sampled option's candidate is the candidate played", c["applied_act_tried_is_applied"]),
        ("rows the fork marks nat_ambiguous", c["rows_nat_ambiguous"]),
        ("searched options a copy did not offer as indexed (id_unresolved, no_option)", c["options_identity_void"]),
        ("rows with option identity", c["identity_rows"]),
        ("  identity and label maps differ", c["identity_label_differs"]),
        ("  candidates with several searched options (the first is read)",
         c["candidates_several_searched"]),
        ("    of them with options of different ability keys", c["candidates_several_keys"]),
        ("    whose first option has no two values and another has", c["candidates_first_unvalued_other_valued"]),
    ]
    print("\n== Step 1: reconciliation (narrowed rule unless said) ==")
    for name, n in lines:
        print(f"{name:<68} {n:>9,}")
    return lines


# ------------------------------------------------------------------ step 2

MODEL_SKIP = ("tilt_", "choice_on", "matchup", "fold_dev", "stream", "game", "seed_base", "seed_index", "seat",
              "dec_seq")


def _main_collate(batch: list[dict]) -> dict:
    return collate_lookahead(_unpack(batch))


@torch.no_grad()
def dose_pass(teacher, ds: SearchedWindows, device: str, precision: str, batch_size: int, procs: int) -> dict:
    """The teacher over one configuration's tilted windows; the per-window statistics as arrays."""
    from torch.utils.data import DataLoader

    ds.emit_counts = True  # what the workers left out comes back with the windows
    loader = DataLoader(ds, batch_size=batch_size, collate_fn=_pack, num_workers=procs)
    cols: dict[str, list] = {}
    left_out: Counter = Counter(ds.counts)

    def put(k: str, t: torch.Tensor) -> None:
        cols.setdefault(k, []).append(t.detach().cpu().numpy())

    for packed in loader:
        packed, counted = split_counts(packed)
        left_out.update(counted)
        if not packed:
            continue
        batch = _main_collate(packed)
        feed = {k: v.to(device) for k, v in batch.items() if not k.startswith(MODEL_SKIP)}
        if precision == "bf16":
            with torch.autocast(device, dtype=torch.bfloat16):
                out = teacher(feed)
        else:
            out = teacher(feed)
        logits = out["policy_logits"].float().masked_fill(~feed["cand_mask"], float("-inf"))
        logp = torch.log_softmax(logits.double(), dim=-1)
        s = batch["tilt_s"].to(device)
        v = batch["tilt_v"].to(device)  # NaN outside S; no value that is not finite is read
        # the placebo's draw for a window is seeded by (the placebo seed, the game, the decision)
        keys = torch.stack([batch["game"], batch["dec_seq"]], dim=1)
        v_sh, moved = shuffle_in_s(v.cpu(), batch["tilt_s"], keys, PLACEBO_SEED)
        v_sh = v_sh.to(device)
        p = torch.exp(logp)
        for k in ("game", "matchup", "seed_base", "seed_index", "tilt_fired", "tilt_floor", "seat", "dec_seq",
                  "tilt_nat", "tilt_act", "tilt_tried"):
            put(k, batch[k])
        put("n_s", s.sum(-1))
        put("mass_s", (p * s).sum(-1))
        put("mass_void", (p * batch["tilt_void"].to(device)).sum(-1))
        put("mass_idvoid", (p * batch["tilt_idvoid"].to(device)).sum(-1))
        put("teacher_top_in_s", s.gather(1, p.argmax(-1, keepdim=True)).squeeze(1))
        put("placebo_moved", moved)
        for t in TEMPERATURES:
            tag = f"{t:g}"
            put(f"gain@{tag}", cross_roll_gain(logp, v, s, t))
            put(f"placebo_gain@{tag}", cross_roll_gain(logp, v, s, t, v_target=v_sh))
            y = tilt_batch(logp, v.mean(-1), s, t)
            for k, x in movement(logp, y).items():
                put(f"{k}@{tag}", x)
            put(f"placebo_tv@{tag}", movement(logp, tilt_batch(logp, v_sh.mean(-1), s, t))["tv"])
    out: dict[str, Any] = {k: np.concatenate(v) for k, v in cols.items()}
    out["_left_out"] = {k: int(n) for k, n in left_out.items()
                        if k.startswith(("frames_", "games_", "window_error", "kept_row_without_window"))}
    return out


def dose_table(w: dict) -> dict:
    """The dose table of one configuration from its per-window statistics."""
    n = int(w["game"].size)
    fired, floor = w["tilt_fired"].astype(bool), w["tilt_floor"].astype(bool)
    out: dict = {
        "windows": n, "fired": int(fired.sum()), "floor": int(floor.sum()),
        "games": int(np.unique(w["game"]).size), "matchups": int(np.unique(w["matchup"]).size),
        "mean_mass_on_s": float(w["mass_s"].mean()) if n else float("nan"),
        "mean_mass_on_void": float(w["mass_void"].mean()) if n else float("nan"),
        "mean_mass_on_identity_void": float(w["mass_idvoid"].mean()) if n and "mass_idvoid" in w else float("nan"),
        "seed_pairs": int(np.unique(np.stack([w["seed_base"], w["seed_index"]], 1), axis=0).shape[0]) if n else 0,
        "left_out": w.get("_left_out", {}),
        "teacher_top_in_s": float(w["teacher_top_in_s"].mean()) if n else float("nan"),
        "placebo_shuffles_that_move": float(w["placebo_moved"].mean()) if n else float("nan"),
        "doses": {},
    }
    top_in_s = w["teacher_top_in_s"].astype(bool)
    for t in TEMPERATURES:
        tag = f"{t:g}"
        g, pg = w[f"gain@{tag}"] * 100.0, w[f"placebo_gain@{tag}"] * 100.0
        d = w[f"d_pass@{tag}"] * 100.0
        tv = w[f"tv@{tag}"]
        row = {
            "gain": g.mean(), "gain_se_game": clustered_mean(g, w["game"])[1],
            "gain_se_matchup": clustered_mean(g, w["matchup"])[1],
            # paired seat arms share a seed base and a seed index; the index alone would merge tranches
            "gain_se_seed_pair": clustered_mean(g, np.stack([w["seed_base"], w["seed_index"]], 1))[1],
            "placebo_gain": pg.mean(), "placebo_gain_se_game": clustered_mean(pg, w["game"])[1],
            "placebo_gain_se_matchup": clustered_mean(pg, w["matchup"])[1],
            "gain_minus_placebo": (g - pg).mean(),
            "gain_minus_placebo_se_matchup": clustered_mean(g - pg, w["matchup"])[1],
            "kl": w[f"kl@{tag}"].mean(), "tv": tv.mean(),
            "tv_fired": tv[fired].mean() if fired.any() else float("nan"),
            "tv_unfired": tv[~fired].mean() if (~fired).any() else float("nan"),
            "tv_floor": tv[floor].mean() if floor.any() else float("nan"),
            "tv_share_unfired": tv[~fired].sum() / tv.sum() if tv.sum() > 0 else float("nan"),
            "placebo_tv": w[f"placebo_tv@{tag}"].mean(),
            "top_changed": w[f"top_changed@{tag}"].mean() * 100.0,
            # The same count over the windows whose top candidate under the teacher is in S, as a
            # share of every window: a change that starts from a candidate outside S is left out.
            "top_changed_top_in_s": (w[f"top_changed@{tag}"] * top_in_s).mean() * 100.0 if n else float("nan"),
            # ... and as a share of those windows alone
            "top_changed_given_top_in_s": (w[f"top_changed@{tag}"][top_in_s].mean() * 100.0
                                           if top_in_s.any() else float("nan")),
            "d_pass": d.mean(), "d_pass_toward": np.maximum(d, 0).mean(), "d_pass_away": np.minimum(d, 0).mean(),
        }
        out["doses"][tag] = {k: float(x) for k, x in row.items()}
    return out


def print_dose(name: str, cfg: dict, t: dict) -> None:
    print(f"\n== Step 2: dose table, configuration `{name}` (join {cfg['join']}, label rule {cfg['rule']}, "
          f"crashed games {'kept' if cfg['keep_crashed'] else 'left out'}) ==")
    print(f"windows {t['windows']:,} (fired {t['fired']:,}, floor {t['floor']:,}) in {t['games']:,} games of "
          f"{t['matchups']} unordered matchups; teacher's mass on S {t['mean_mass_on_s']:.4f}, "
          f"on unplayable (void) candidates {t['mean_mass_on_void']:.4f}, on candidates void by identity alone "
          f"{t['mean_mass_on_identity_void']:.4f}; teacher's top in S {100 * t['teacher_top_in_s']:.2f}%")
    if t.get("left_out"):
        print(f"left out while reading: {t['left_out']}")
    print("gain and pass movement in points (hundredths of win probability); ± is one standard error, "
          "clustered by game / by unordered matchup")
    print(f"{'T':>6} {'gain across rolls':>28} {'KL nats':>8} {'TV all':>7} {'fired':>7} {'unfired':>7} "
          f"{'floor':>7} {'top chg':>8} {'from S':>7} {'pass mean':>9} {'toward':>7} {'away':>7} "
          f"{'placebo gain':>24}")
    for tag, r in t["doses"].items():
        print(f"{tag:>6} {r['gain']:>+9.3f} ± {r['gain_se_game']:.3f} / {r['gain_se_matchup']:.3f}      "
              f"{r['kl']:>8.4f} {r['tv']:>7.4f} {r['tv_fired']:>7.4f} {r['tv_unfired']:>7.4f} {r['tv_floor']:>7.4f} "
              f"{r['top_changed']:>7.2f}% {r['top_changed_top_in_s']:>6.2f}% {r['d_pass']:>+9.3f} "
              f"{r['d_pass_toward']:>+7.3f} {r['d_pass_away']:>+7.3f} "
              f"{r['placebo_gain']:>+9.3f} ± {r['placebo_gain_se_game']:.3f} / {r['placebo_gain_se_matchup']:.3f}")
    print(f"the placebo's shuffle moves a member in {100 * t['placebo_shuffles_that_move']:.1f}% of windows")
    print("`top chg`: the share of every window whose top candidate differs between the teacher and the target. "
          "`from S`: the share of every window where it differs and the teacher's top candidate is in S "
          "(a change that starts outside S is left out).")
    print("top change among the windows whose teacher's top candidate is in S alone: "
          + ", ".join(f"T {tag} {r['top_changed_given_top_in_s']:.2f}%" for tag, r in t["doses"].items()))


def print_acceptance(t: dict, older: dict | None = None) -> dict:
    """The `reviewers` configuration (the old matcher, every repeated label dropped, crashed games
    kept) against the reviews' figures, with the allocation join under the older rule
    (`older-rule`) beside it when it was run: the two are different data paths."""
    print("\n== Acceptance check: configuration `reviewers` (the old matcher search_join.match_rows, every "
          "repeated label dropped, crashed games kept) against the two reviews' figures on 91,273 windows ==")
    print(f"windows here {t['windows']:,} (reference 91,273)"
          + (f"; the allocation join under the older rule (`older-rule`) {older['windows']:,}" if older else ""))
    out = {"windows": t["windows"], "reference_windows": 91273, "doses": {},
           "older_rule_windows": older["windows"] if older else None}
    print(f"{'T':>6} {'gain':>9} {'ref':>7} {'diff':>8} {'in SE':>7} | {'KL':>7} {'ref':>6} | {'top chg':>8} "
          f"{'from S':>8} {'ref':>5} | {'older-rule gain':>15} {'KL':>7}")
    for temp, ref in REFERENCE.items():
        r = t["doses"][f"{temp:g}"]
        o = older["doses"][f"{temp:g}"] if older else None
        diff = r["gain"] - ref["gain"]
        z = diff / r["gain_se_matchup"] if r["gain_se_matchup"] else float("nan")
        side = f" | {o['gain']:>+15.3f} {o['kl']:>7.4f}" if o else ""
        print(f"{temp:>6g} {r['gain']:>+9.3f} {ref['gain']:>+7.3f} {diff:>+8.3f} {z:>+7.2f} | {r['kl']:>7.4f} "
              f"{ref['kl']:>6.3f} | {r['top_changed']:>7.2f}% {r['top_changed_top_in_s']:>7.2f}% {ref['top']:>4.0f}%"
              + side)
        out["doses"][f"{temp:g}"] = {"gain": r["gain"], "ref_gain": ref["gain"], "diff": diff,
                                     "older_rule_gain": o["gain"] if o else None,
                                     "older_rule_kl": o["kl"] if o else None,
                                     "diff_in_matchup_se": z, "kl": r["kl"], "ref_kl": ref["kl"],
                                     "top_changed": r["top_changed"],
                                     "top_changed_top_in_s": r["top_changed_top_in_s"],
                                     "top_changed_given_top_in_s": r["top_changed_given_top_in_s"],
                                     "ref_top_changed": ref["top"]}
    print("`top chg` counts every window whose top candidate differs between the teacher and the target; "
          "`from S` counts those of them whose top candidate under the teacher is in S. The reference is the "
          "plan's rounded figure, which is the second count.")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", nargs="+", required=True, help="searched run directories")
    ap.add_argument("--teacher", required=True)
    ap.add_argument("--abilities", required=True)
    ap.add_argument("--out", default="scratch/lookahead-phase0")
    ap.add_argument("--steps", default="1,2")
    ap.add_argument("--configs", default="pilot,older-rule,reviewers")
    ap.add_argument("--join", choices=("alloc", "old"), help="run one configuration with this join")
    ap.add_argument("--label-rule", choices=("cross", "all"),
                    help="run one configuration with this label rule; `all` is the plan's older rule")
    ap.add_argument("--keep-crashed", action="store_true", help="with --join / --label-rule: keep crashed games")
    ap.add_argument("--precision", choices=("bf16", "fp32"), default="bf16")
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--procs", type=int, default=24)
    ap.add_argument("--workers", default="", help="comma list of worker directory names (a smoke)")
    ap.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    a = ap.parse_args()

    steps = {int(x) for x in a.steps.split(",") if x}
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_cfg = torch.load(a.teacher, map_location="cpu", weights_only=False)["config"]
    if "surface_tasks" not in ckpt_cfg:
        sys.exit(f"{a.teacher}: the checkpoint's config names no surface_tasks; the windows cannot be built as it serves")
    embed, surface_tasks = ckpt_cfg["embed"], ckpt_cfg["surface_tasks"] or ""
    report: dict = {"runs": a.runs, "teacher": a.teacher, "abilities": a.abilities, "precision": a.precision,
                    "temperatures": list(TEMPERATURES), "placebo_seed": PLACEBO_SEED}
    t0 = time.time()

    only = [w for w in a.workers.split(",") if w] or None
    if 1 in steps:
        c = reconcile(a.runs, embed, a.abilities, surface_tasks, a.procs, only)
        report["reconciliation"] = {"table": print_reconciliation(c), "counts": dict(c)}
        print(f"[{time.time() - t0:.0f}s]")

    if 2 in steps:
        from anvil.training.scorer_distill import load_teacher

        teacher, _, step = load_teacher(a.teacher, a.device, a.abilities)
        report["teacher_step"] = step
        if a.join or a.label_rule:
            configs = {"custom": {"join": a.join or "alloc", "rule": a.label_rule or "cross",
                                  "keep_crashed": a.keep_crashed}}
        else:
            configs = {k: CONFIGS[k] for k in a.configs.split(",") if k}
        report["dose"] = {}
        for name, cfg in configs.items():
            ds = SearchedWindows(a.runs, embed, a.abilities, "tilt", surface_tasks, shuffle=False,
                                 join=cfg["join"], rule=cfg["rule"], keep_crashed=cfg["keep_crashed"], workers=only)
            w = dose_pass(teacher, ds, a.device, a.precision, a.batch, a.procs)
            np.savez_compressed(out_dir / f"windows-{name}.npz", **{k: v for k, v in w.items() if k[0] != "_"})
            table = dose_table(w)
            report["dose"][name] = {"config": cfg, **table}
            print_dose(name, cfg, table)
            print(f"[{time.time() - t0:.0f}s]")
        if "reviewers" in report["dose"]:
            report["acceptance"] = print_acceptance(report["dose"]["reviewers"], report["dose"].get("older-rule"))

    (out_dir / "phase0.json").write_text(json.dumps(report, indent=1))
    print(f"\nwrote {out_dir / 'phase0.json'}")


if __name__ == "__main__":
    main()
