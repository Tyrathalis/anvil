"""The action-value gate: can a regressed per-option win probability rank two options as rollouts do?

M13 running record, 12-09; ADR-0125. The truth set is the option-against-option read of 12-08
(`data/runs/m13-fbpair`, record entries of 12-08 06:24, 08:57 and 15:38): at each fork point two of the
policy's own non-land first-main options, A and B, were each played to the game's end 12 or more times
on paired seeds. This tool fits a priority action-value head on a frozen policy checkpoint
(`anvil.training.qhead`) and scores Q(A) - Q(B) against the rollouts' mean outcome difference.

Three steps, each a subcommand:

  values   run a full-visibility critic over the games of self-play stores and cache its value at every
           window (one file per store under --cache). The critic is evaluated as
           `finetune_value --full-vis` evaluates it (see `anvil.training.qhead`).
  fit      train the head on the priority windows of the cached games. Only the taken candidate's
           logit has a target: the critic's value at the seat's next window (`next`), a truncated
           lambda-return of its values (`lam`), its value at the seat's first window of the next turn
           (`eot`), or the game's outcome (`outcome`). The policy net is frozen.
  score    score fitted heads on the fork points, beside the frozen policy's log-odds of the two
           options, and write `<out>.json` and `<out>.md`. Every interval is a bootstrap over games.

  uv run python scripts/qhead_gate.py values --store-glob 'data/trajectories/m13-nosearch-i1[0-7][0-9]-*' \\
      --cache data/runs/m13-gate3/values
  uv run python scripts/qhead_gate.py fit --store-glob 'data/trajectories/m13-nosearch-i1[0-7][0-9]-*' \\
      --cache data/runs/m13-gate3/values --target lam --out data/runs/m13-gate3/fit-lam
  uv run python scripts/qhead_gate.py score --head data/runs/m13-gate3/fit-lam/head.pt \\
      --out data/runs/m13-gate3/gate

Self-play stores are the ones whose name carries no h0/h1/m0/m1 suffix; a glob that matches another
store is refused. The same seed, worker count and device give the same games, windows and batches.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import random
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch.utils.data import DataLoader

from anvil.torch.utils import get_torch_device
from anvil.training import qhead as Q
from anvil.training.critic_data import model_seats, select_stores
from anvil.training.dataset import PriorityWindows, collate, default_methods

POLICY = "data/training/big-run/iter-405/train/last.pt"
CRITIC = "data/training/m13-critic-sp/best.pt"
ABILITIES = "data/embeddings/abil-cf2ca6ba-m13-qwen3"  # the table the truth set's servers ran with
POINTS_RUN = "data/runs/fbpair-main7-20261208-085631"
FORCED_GLOB = "data/runs/m13-fbpair/mu-main7.jsonl*.forced"
UNCERTAIN = (0.2, 0.5)  # the policy's share of the less likely option within the pair
BIG_GAP = 0.25


def _seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def _stores(ap: argparse.ArgumentParser, patterns: list[str]) -> list[str]:
    stores = select_stores(patterns)
    if not stores:
        ap.error(f"--store-glob {patterns}: no stores")
    other = [s for s in stores if model_seats(Path(s).name) is not None]
    if other:
        ap.error(f"--store-glob matches {len(other)} stores that are not self-play (first: {Path(other[0]).name})")
    return stores


# ---------------------------------------------------------------------------------------------------


def cmd_values(ap: argparse.ArgumentParser, a: argparse.Namespace) -> None:
    _seed(a.seed)
    device = get_torch_device()
    stores = _stores(ap, a.store_glob)
    pairs = Q.pick_games(stores, a.max_games, a.seed)
    cache = Path(a.cache)
    meta = {"critic_ckpt": a.critic_ckpt, "max_games": a.max_games, "seed": a.seed}
    old = Q.ValueCache(cache).meta
    if old and any(old.get(k) != v for k, v in meta.items()):
        ap.error(f"{cache} was written for {({k: old.get(k) for k in meta})}; use a new --cache for {meta}")
    critic, ck = Q.load_frozen(a.critic_ckpt, device)
    setattr(critic, "value_path_only", True)  # the value reads the trunk alone; the other decoders are not run
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "meta.json").write_text(json.dumps(
        {**meta, "critic_step": ck.get("step"), "full_vis": True, "stores": [Path(s).name for s in stores]}, indent=1))
    print(f"[qhead] values: {len(stores)} stores, {len(pairs)} games, critic {a.critic_ckpt}", flush=True)
    r = Q.critic_values(critic, stores, pairs, ck["config"]["embed"], cache, device, a.batch, a.workers)
    print(f"[qhead] values done: {json.dumps(r)}", flush=True)


# ---------------------------------------------------------------------------------------------------


@torch.no_grad()
def _val(net, head, loader, device: str) -> dict:
    head.eval()
    ps, ts = [], []
    for b in loader:
        bt = Q.tensors(b, device)
        with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
            state, ent_out = Q.trunk_forward(net, bt)
        logits = head(net, state.float(), ent_out.float(), bt)
        use = bt["label"] >= 0
        taken = logits.gather(1, bt["label"].clamp(min=0).unsqueeze(1)).squeeze(1)
        ps.append(taken[use].cpu().numpy())
        ts.append(bt["q_target"][use].cpu().numpy())
    head.train()
    if not ps:
        return {"n": 0}
    z, t = np.concatenate(ps).astype(np.float64), np.concatenate(ts).astype(np.float64)
    bce = float(np.mean(np.logaddexp(0.0, z) - t * z))
    m = min(max(float(t.mean()), 1e-6), 1 - 1e-6)
    # the loss of the best constant prediction, and of the targets themselves (the floor of a soft target)
    const = float(np.mean(-(t * math.log(m) + (1 - t) * math.log(1 - m))))
    tc = np.clip(t, 1e-7, 1 - 1e-7)
    floor = float(np.mean(-(t * np.log(tc) + (1 - t) * np.log(1 - tc))))
    p = 1.0 / (1.0 + np.exp(-z))
    return {"n": int(len(z)), "bce": bce, "bce_constant": const, "bce_floor": floor,
            "pearson": Q._pearson(p, t), "pred_sd": float(p.std()), "target_sd": float(t.std())}


def cmd_fit(ap: argparse.ArgumentParser, a: argparse.Namespace) -> None:
    _seed(a.seed)
    device = get_torch_device()
    stores = _stores(ap, a.store_glob)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    net, ck = Q.load_frozen(a.ckpt, device, a.abilities)
    embed, methods = ck["config"]["embed"], default_methods()
    common: dict[str, Any] = dict(stores=stores, cache_dir=a.cache, embedding_stem=embed, methods=methods,
                  abilities_stem=a.abilities, target=a.target, lam=a.lam, horizon=a.horizon,
                  value_windows=a.value_windows, min_cands=a.min_cands, seed=a.seed, pass_keep=a.pass_keep)
    train_ds = Q.QTrainWindows(**common, split="train", buffer=a.shuffle_buffer, cycle=True, max_games=a.max_games)
    val_ds = Q.QTrainWindows(**common, split="val", shuffle=False, max_games=a.val_games)
    if len(train_ds) == 0:
        ap.error(f"{a.cache} holds no training game of these stores; run `values` first")
    head = Q.QHead.for_net(net, a.init).to(device)
    n_train = sum(p.numel() for p in head.parameters())
    assert not any(p.requires_grad for p in net.parameters())
    cfg = {**vars(a), "policy_step": ck.get("step"), "cache_meta": Q.ValueCache(a.cache).meta,
           "train_games": len(train_ds), "val_games_read": len(val_ds), "head_params": n_train,
           "n_stores": len(stores)}
    cfg.pop("fn", None)
    (out / "config.json").write_text(json.dumps(cfg, indent=1))
    print(f"[qhead] fit: target {a.target}, init {a.init}, {len(train_ds)} train games, {len(val_ds)} val games, "
          f"{n_train} head parameters, policy {a.ckpt}", flush=True)
    train = DataLoader(train_ds, batch_size=a.batch, collate_fn=Q.q_collate, num_workers=a.workers, drop_last=True,
                       **({"persistent_workers": True, "prefetch_factor": 4} if a.workers > 0 else {}))
    val = DataLoader(val_ds, batch_size=a.batch, collate_fn=Q.q_collate, num_workers=min(2, a.workers))
    opt = torch.optim.AdamW(head.parameters(), lr=a.lr, weight_decay=a.weight_decay)

    def lr_at(step: int) -> float:
        if step < a.warmup:
            return a.lr * (step + 1) / a.warmup
        return a.lr * 0.5 * (1 + math.cos(math.pi * (step - a.warmup) / max(1, a.steps - a.warmup)))

    log = open(out / "metrics.jsonl", "w")

    def emit(row: dict) -> None:
        log.write(json.dumps(row) + "\n")
        log.flush()
        print(f"[qhead] {json.dumps(row)}", flush=True)

    if a.eval_every:
        emit({"step": 0, "split": "val", **_val(net, head, val, device)})
    head.train()
    t0 = time.monotonic()
    t_first = None
    windows = 0
    run_loss, run_n = 0.0, 0
    step = 0
    for b in train:
        if step >= a.steps:
            break
        bt = Q.tensors(b, device)
        with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
            state, ent_out = Q.trunk_forward(net, bt)
        logits = head(net, state.float(), ent_out.float(), bt)
        loss, n = Q.taken_loss(logits, bt["label"], bt["q_target"])
        for g in opt.param_groups:
            g["lr"] = lr_at(step)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        if a.clip:
            torch.nn.utils.clip_grad_norm_(head.parameters(), a.clip)
        opt.step()
        step += 1
        windows += n
        run_loss += float(loss.detach())
        run_n += 1
        if t_first is None:
            t_first = time.monotonic()  # the first batch waits for the shuffle buffers to fill
        if step % a.log_every == 0 or step == a.steps:
            dt = time.monotonic() - t_first
            emit({"step": step, "loss": run_loss / run_n, "lr": lr_at(step), "windows": windows,
                  "wall_s": round(time.monotonic() - t0, 1),
                  "steps_per_s": round((step - 1) / dt, 3) if dt > 0 and step > 1 else None})
            run_loss, run_n = 0.0, 0
        if a.eval_every and (step % a.eval_every == 0 or step == a.steps):
            emit({"step": step, "split": "val", **_val(net, head, val, device)})
    torch.save({"head": head.state_dict(), "config": cfg, "step": step}, out / "head.pt")
    print(f"[qhead] fit done: {step} steps, {windows} windows, {time.monotonic() - t0:.0f} s, {out / 'head.pt'}", flush=True)


# ---------------------------------------------------------------------------------------------------


def map_points(pts: list[dict], frames: Q.RunFrames, pw: PriorityWindows) -> tuple[list[dict], dict]:
    """Join each point to its stored window and its two candidates. Returns the mapped points (each with
    its featurized example `ex`, candidates `ca` and `cb`, and an `ambiguous` flag) and the counts of
    the points lost at each step."""
    why = {"no_frame": 0, "no_window": 0, "label_not_among_options": 0, "same_candidate": 0, "window_not_featurized": 0}
    by_game: dict[int, list[dict]] = {}
    for p in pts:
        by_game.setdefault(p["i"], []).append(p)
    have = set(frames.game_indices())
    mapped = []
    for g in sorted(by_game):
        if g not in have:
            why["no_frame"] += len(by_game[g])
            continue
        traj = frames.game(g)
        decs = {}
        for p in by_game[g]:
            dec = Q.fork_window(traj, p["fp"], p["seat"])
            if dec is None:
                why["no_window"] += 1
            else:
                decs[id(p)] = dec
        want = {dec["s"] for dec in decs.values()}
        exs = {ex["meta_s"]: ex for ex in pw._examples(frames, g) if ex["meta_s"] in want}
        for p in by_game[g]:
            dec = decs.get(id(p))
            if dec is None:
                continue
            ex = exs.get(dec["s"])
            if ex is None:
                why["window_not_featurized"] += 1
                continue
            opts = dec.get("opts") or []
            ca = Q.label_candidates(opts, ex["meta_cand_opts"], p["pair"][0])
            cb = Q.label_candidates(opts, ex["meta_cand_opts"], p["pair"][1])
            if not ca or not cb:
                why["label_not_among_options"] += 1
                continue
            if ca[0] == cb[0]:
                why["same_candidate"] += 1
                continue
            mapped.append({**p, "s": dec["s"], "ex": ex, "ca": ca[0], "cb": cb[0],
                           "ambiguous": len(ca) > 1 or len(cb) > 1})
    return mapped, why


def _fmt(st: dict, key: str) -> str:
    v = st[key]
    if v["est"] != v["est"]:
        return "n/a"
    return f"{v['est']:+.3f} ± {v['se']:.3f} [{v['lo']:+.3f}, {v['hi']:+.3f}]"


def cmd_score(ap: argparse.ArgumentParser, a: argparse.Namespace) -> None:
    _seed(a.seed)
    device = get_torch_device()
    net, ck = Q.load_frozen(a.ckpt, device, a.abilities)
    heads = {}
    for h in a.head or []:
        hk = torch.load(h, map_location="cpu", weights_only=False)
        if hk["config"].get("ckpt") != a.ckpt:
            ap.error(f"{h} was fitted on {hk['config'].get('ckpt')}, not on --ckpt {a.ckpt}")
        head = Q.QHead.for_net(net, "fresh")
        head.load_state_dict(hk["head"])
        name = Path(h).parent.name
        heads[name] = (head.to(device).eval(), {k: hk["config"].get(k) for k in
                                                ("target", "init", "steps", "batch", "lr", "lam", "horizon",
                                                 "value_windows", "min_cands", "pass_keep", "seed", "train_games")})
    if a.pointer_init_check:
        heads["pointer-init (unfitted)"] = (Q.QHead.for_net(net, "pointer").to(device).eval(), {"init": "pointer", "steps": 0})

    pts, counts = Q.load_points(a.points_run)
    forced = Q.load_forced(glob.glob(a.forced_glob))
    pw = PriorityWindows(a.points_run[0], ck["config"]["embed"], default_methods(), shuffle_games=False,
                         abilities_stem=a.abilities, tasks={"priority"}, value_only=True)
    pw.emit_meta = True
    mapped: list[dict] = []
    why: dict[str, int] = {}
    for run in a.points_run:
        m, w = map_points(pts if len(a.points_run) == 1 else Q.load_points([run])[0], Q.RunFrames(run), pw)
        mapped.extend(m)
        for k, v in w.items():
            why[k] = why.get(k, 0) + v
    print(f"[qhead] score: {counts['points']} points, {len(mapped)} mapped, lost {why}", flush=True)

    # one forward of the frozen trunk per batch of fork windows; the policy's pointer and every head read it
    pol = np.zeros((len(mapped), 2))
    qs = {name: np.zeros((len(mapped), 2)) for name in heads}
    with torch.no_grad():
        for i0 in range(0, len(mapped), a.batch):
            chunk = mapped[i0 : i0 + a.batch]
            bt = Q.tensors(collate([p["ex"] for p in chunk]), device)
            with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                state, ent_out = Q.trunk_forward(net, bt)
            state, ent_out = state.float(), ent_out.float()
            pl = net._pointer_logits(state, ent_out, bt).cpu().numpy()
            hl = {name: h(net, state, ent_out, bt).cpu().numpy() for name, (h, _) in heads.items()}
            for j, p in enumerate(chunk):
                pol[i0 + j] = pl[j, p["ca"]], pl[j, p["cb"]]
                for name in heads:
                    qs[name][i0 + j] = hl[name][j, p["ca"]], hl[name][j, p["cb"]]

    # ---- the mapping check: the recomputed log-odds of (A, B) against the served ones ----
    lo_re = pol[:, 0] - pol[:, 1]
    lo_log = np.full(len(mapped), np.nan)
    tol = np.full(len(mapped), np.nan)
    for i, p in enumerate(mapped):
        lp = Q.logged_probs(p, forced)
        if lp is not None and lp[0] > 0 and lp[1] > 0:
            lo_log[i] = math.log(lp[0]) - math.log(lp[1])
            # the server rounds a log-probability to 5 places; p(B) carries the rounding of 1 - p(A)
            tol[i] = a.match_tol + 1e-5 * (1.0 + lp[0] / max(1.0 - lp[0], 1e-6))
    has_log = ~np.isnan(lo_log)
    diff = np.abs(lo_re - lo_log)
    match = has_log & (diff <= tol)
    amb = np.array([p["ambiguous"] for p in mapped], dtype=bool)
    check = {
        "mapped": len(mapped), "with_served_probabilities": int(has_log.sum()), "matched": int(match.sum()),
        "match_rate": float(match.sum() / max(1, has_log.sum())), "tolerance_log_odds": a.match_tol,
        "within_0.05": int((has_log & (diff <= 0.05)).sum()), "within_0.1": int((has_log & (diff <= 0.1)).sum()),
        "abs_diff_median": float(np.median(diff[has_log])) if has_log.any() else None,
        "abs_diff_p90": float(np.quantile(diff[has_log], 0.9)) if has_log.any() else None,
        "abs_diff_max": float(diff[has_log].max()) if has_log.any() else None,
        "sign_agree": float(np.mean(np.sign(lo_re[has_log]) == np.sign(lo_log[has_log]))) if has_log.any() else None,
        "pearson_log_odds": Q._pearson(lo_re[has_log], lo_log[has_log]) if has_log.sum() > 2 else None,
        "ambiguous_labels": int(amb.sum()), "ambiguous_matched": int((match & amb).sum()),
        "ambiguous_with_served": int((has_log & amb).sum()),
    }
    print(f"[qhead] mapping check: {json.dumps(check)}", flush=True)

    # ---- the points scored: mapped, and not contradicted by the served probabilities ----
    keep = ~(has_log & ~match) if a.drop_mismatched else np.ones(len(mapped), dtype=bool)
    d = np.array([p["d_mean"] for p in mapped])
    nv = np.array([p["noise_var"] for p in mapped])
    games = np.array([p["i"] for p in mapped])
    lo_share = np.where(has_log, lo_log, lo_re)  # the served share where it was logged, else the recomputed one
    share_a = 1.0 / (1.0 + np.exp(-lo_share))
    less = np.minimum(share_a, 1.0 - share_a)
    subsets = {"all": keep, "uncertain": keep & (less >= UNCERTAIN[0]) & (less <= UNCERTAIN[1])}
    sig = lambda z: 1.0 / (1.0 + np.exp(-z))  # noqa: E731
    scores: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for name in heads:
        scores[f"head {name}: Q(A) - Q(B), probability"] = (sig(qs[name][:, 0]) - sig(qs[name][:, 1]), np.ones(len(mapped), bool))
        scores[f"head {name}: Q(A) - Q(B), logit"] = (qs[name][:, 0] - qs[name][:, 1], np.ones(len(mapped), bool))
    scores["policy log-odds, recomputed from the checkpoint"] = (lo_re, np.ones(len(mapped), bool))
    scores["policy log-odds, served (logged)"] = (np.nan_to_num(lo_log), has_log)
    table: dict[str, dict] = {}
    for sname, smask in subsets.items():
        table[sname] = {}
        for name, (x, ok) in scores.items():
            m = smask & ok
            table[sname][name] = Q.gate_stats(x[m], d[m], nv[m], games[m], boot=a.boot, seed=a.seed, big=BIG_GAP)
    truth = {}
    for sname, smask in subsets.items():
        dm, nm = d[smask], nv[smask]
        var_true = float(dm.var(ddof=1) - nm.mean()) if len(dm) > 1 else float("nan")
        truth[sname] = {"points": int(smask.sum()), "games": int(len(np.unique(games[smask]))),
                        "sd_observed": float(dm.std(ddof=1)) if len(dm) > 1 else None,
                        "noise_sd": float(math.sqrt(nm.mean())) if len(dm) else None,
                        "sd_true": float(math.sqrt(max(var_true, 0.0))) if var_true == var_true else None,
                        "mean_a_minus_b": float(dm.mean()) if len(dm) else None,
                        "gaps_at_least_0.25": int((np.abs(dm) >= BIG_GAP).sum())}
    report = {
        "tool": "scripts/qhead_gate.py score", "policy_ckpt": a.ckpt, "policy_step": ck.get("step"),
        "abilities": a.abilities, "points_run": a.points_run, "forced_glob": a.forced_glob, "seed": a.seed,
        "boot": a.boot, "funnel": {**counts, "lost": why, "mapped": len(mapped),
                                   "dropped_as_mismatched": int((~keep).sum()), "scored": int(keep.sum())},
        "mapping_check": check, "truth": truth, "heads": {n: c for n, (_, c) in heads.items()},
        "critic_successor_baseline": "not available: the pair read stored the mainline's observations only "
                                     "(no obs-forks.zst), so the states after forcing A and B are not on disk",
        "stats": table,
        "points": [{"i": p["i"], "t": p["t"], "fp": p["fp"], "seat": p["seat"], "s": p["s"], "ca": p["ca"], "cb": p["cb"],
                    "ambiguous": p["ambiguous"], "d_mean": p["d_mean"], "noise_var": p["noise_var"], "n_rolls": len(p["d"]),
                    "lo_recomputed": float(lo_re[i]), "lo_served": None if np.isnan(lo_log[i]) else float(lo_log[i]),
                    "scored": bool(keep[i]),
                    **{f"q:{n}": [float(qs[n][i, 0]), float(qs[n][i, 1])] for n in heads}}
                   for i, p in enumerate(mapped)],
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(report, indent=1))

    md = [f"# Action-value gate{' (' + a.title + ')' if a.title else ''}", "",
          f"Policy `{a.ckpt}`; truth set {', '.join('`' + r + '`' for r in a.points_run)}; "
          f"{a.boot} bootstrap draws over games, seed {a.seed}. Each cell is the estimate ± its bootstrap "
          "standard error with the 2.5% and 97.5% quantiles.", "",
          "## Points", "",
          f"- Fork points with at least {counts['min_pairs']} paired rolls: {counts['points']} "
          f"(of {counts['fork_points']} rows, {counts['pair_fixed']} with a pair fixed).",
          f"- Mapped to a stored window and two candidates: {len(mapped)}. Lost: "
          + ", ".join(f"{k} {v}" for k, v in why.items()) + ".",
          f"- Served probabilities logged for both options: {check['with_served_probabilities']}; the recomputed "
          f"log-odds of (A, B) match the served ones within {a.match_tol} at {check['matched']} "
          f"({100 * check['match_rate']:.1f}%). Median absolute difference {check['abs_diff_median']:.4f}, "
          f"90th percentile {check['abs_diff_p90']:.4f}, largest {check['abs_diff_max']:.3f}."
          if has_log.any() else "- No served probabilities were found.",
          f"- Labels shared by more than one candidate: {check['ambiguous_labels']} points "
          f"({check['ambiguous_matched']} of {check['ambiguous_with_served']} with served probabilities match).",
          f"- Scored: {int(keep.sum())} ({int((~keep).sum())} dropped because the served probabilities contradict the mapping).",
          "- The critic's value difference between the two successor states is not reported: the pair read "
          "stored the mainline's observations only, so those states are not on disk.", ""]
    for sname, smask in subsets.items():
        t = truth[sname]
        title = "All scored points" if sname == "all" else \
            f"Uncertain pairs (the policy's share of the less likely option in [{UNCERTAIN[0]}, {UNCERTAIN[1]}])"
        md += [f"## {title}", ""]
        if t["points"] > 1:
            md += [f"{t['points']} points in {t['games']} games. Observed SD of the rollout difference {t['sd_observed']:.3f}, "
                   f"noise SD per point {t['noise_sd']:.3f}, SD of the true difference {t['sd_true']:.3f}; "
                   f"{t['gaps_at_least_0.25']} points have an observed gap of at least {BIG_GAP}.", ""]
        md += ["| score | n | Pearson | Spearman | Pearson / ceiling | Spearman / ceiling | sign agreement, gap ≥ 0.25 (n) |",
               "|---|---|---|---|---|---|---|"]
        for name, st in table[sname].items():
            md.append(f"| {name} | {st['n']} | {_fmt(st, 'pearson')} | {_fmt(st, 'spearman')} | {_fmt(st, 'pearson_ceil')} | "
                      f"{_fmt(st, 'spearman_ceil')} | {_fmt(st, 'sign')} ({st['n_big']}) |")
        any_st = next(iter(table[sname].values()), None)
        if any_st is not None:
            md += ["", f"Reliability ceiling of a correlation with these rollouts: {_fmt(any_st, 'ceiling')}.", ""]
    if heads:
        md += ["## Heads", ""] + [f"- `{n}`: {json.dumps(c)}" for n, (_, c) in heads.items()] + [""]
    out.with_suffix(".md").write_text("\n".join(md))
    print("\n".join(md))
    print(f"[qhead] wrote {out.with_suffix('.json')} and {out.with_suffix('.md')}", flush=True)


# ---------------------------------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("values", help="cache a full-visibility critic's values per game")
    v.add_argument("--store-glob", nargs="+", required=True)
    v.add_argument("--critic-ckpt", default=CRITIC)
    v.add_argument("--cache", required=True, help="the value cache directory (one file per store)")
    v.add_argument("--max-games", type=int, default=None, help="a seeded subset of the stores' games")
    v.add_argument("--batch", type=int, default=256)
    v.add_argument("--workers", type=int, default=12)
    v.add_argument("--seed", type=int, default=0)
    v.set_defaults(fn=cmd_values)

    f = sub.add_parser("fit", help="fit the action-value head on cached games")
    f.add_argument("--store-glob", nargs="+", required=True)
    f.add_argument("--cache", required=True)
    f.add_argument("--out", required=True)
    f.add_argument("--ckpt", default=POLICY, help="the frozen policy checkpoint")
    f.add_argument("--abilities", default=ABILITIES, help="the ability table the policy is served with")
    f.add_argument("--init", choices=["fresh", "pointer"], default="fresh")
    f.add_argument("--target", choices=Q.TARGETS, required=True)
    f.add_argument("--lam", type=float, default=0.9)
    f.add_argument("--horizon", type=int, default=8)
    f.add_argument("--value-windows", choices=["all", "priority"], default="all",
                   help="which of the seat's later windows count as successors: every decision the critic "
                        "was trained on, or priority windows alone")
    f.add_argument("--min-cands", type=int, default=2,
                   help="train on windows with at least this many candidates, PASS included (2 leaves out "
                        "the windows where passing is the only option; 1 keeps them)")
    f.add_argument("--pass-keep", type=float, default=1.0,
                   help="the fraction of windows with a taken PASS that are trained on. A taken pass trains the "
                        "pass read-out alone, and four in five windows with a choice are a pass (8 games, 12-09)")
    f.add_argument("--steps", type=int, default=10000)
    f.add_argument("--batch", type=int, default=256)
    f.add_argument("--lr", type=float, default=3e-4)
    f.add_argument("--weight-decay", type=float, default=0.01)
    f.add_argument("--warmup", type=int, default=200)
    f.add_argument("--clip", type=float, default=1.0)
    f.add_argument("--workers", type=int, default=12)
    f.add_argument("--shuffle-buffer", type=int, default=4096, help="windows held per loader worker")
    f.add_argument("--max-games", type=int, default=None, help="a seeded subset of the cached training games")
    f.add_argument("--val-games", type=int, default=200)
    f.add_argument("--eval-every", type=int, default=1000, help="0 = no validation reads")
    f.add_argument("--log-every", type=int, default=100)
    f.add_argument("--seed", type=int, default=0)
    f.set_defaults(fn=cmd_fit)

    s = sub.add_parser("score", help="score heads and the policy's log-odds on the fork points")
    s.add_argument("--head", nargs="*", default=[], help="head.pt files from `fit`")
    s.add_argument("--out", required=True, help="the report's path without a suffix (.json and .md are written)")
    s.add_argument("--ckpt", default=POLICY)
    s.add_argument("--abilities", default=ABILITIES)
    s.add_argument("--points-run", nargs="+", default=[POINTS_RUN], help="pair-read run directories")
    s.add_argument("--forced-glob", default=FORCED_GLOB, help="the servers' forced-ask logs")
    s.add_argument("--match-tol", type=float, default=0.3,
                   help="a point's mapping is verified when the recomputed log-odds are within this of the served "
                        "ones. bf16 arithmetic alone moves a log-odds by 0.03 at the median and 0.16 at most "
                        "(79 points, 12-09), and a wrong candidate moves it by whole units")
    s.add_argument("--keep-mismatched", dest="drop_mismatched", action="store_false",
                   help="score the points whose served probabilities contradict the mapping too")
    s.add_argument("--pointer-init-check", action="store_true",
                   help="also score an unfitted pointer-initialized head (its logits are the policy's)")
    s.add_argument("--boot", type=int, default=2000)
    s.add_argument("--batch", type=int, default=64)
    s.add_argument("--title", default="")
    s.add_argument("--seed", type=int, default=0)
    s.set_defaults(fn=cmd_score)

    a = ap.parse_args()
    a.fn(ap, a)


if __name__ == "__main__":
    main()
