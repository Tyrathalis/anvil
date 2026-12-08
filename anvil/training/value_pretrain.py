"""The value head's rollout-label banks, its fit inside the shared trunk, and the state-ranking read.

Subcommands and what else is imported from here:

  bank      build the three label banks (below) under --out.
  fit       fit the value head and the top-N trunk layers on the banks.
            --fold K is one cross-fit fold; --build trains on every window
            and saves a checkpoint to --ckpt-out.
  read      pool the fold results under --out and print the verdict against
            BARS (ADR-0101 §3, ADR-0102 item 6).
  eval      the state-ranking read on any checkpoint: the bank's frozen
            holdout scored by that checkpoint's value head (Spearman against
            rollout winrate). The self-play loop runs it every iteration.
  bank-run  freeze a run-distribution holdout: an all-holdout state bank
            drawn from rollout-label stores (ADR-0124). The loop reads it as
            a second Spearman row (--state-bank-run).
  ValueAnchor  the RL learner's value anchor: the fit's replay terms on the
            banked labels, one mini-batch per optimizer step (ADR-0119).

The fit keeps the policy heads in place with a KL anchor to the frozen
teacher on live priority windows. It moves the value head on three label
families:

  state    labelset rows: the K_ROLLS-rollout winrate at the first
           observation-carrying decision of a turn (the ADR-0036 / ADR-0041
           benchmark). RankNet over pairs, weighted by the winrate gap and
           gated at PAIR_GATE_WR, plus a small BCE term on the winrate. The
           held-out rows are the state-ranking read's frozen holdout.
  leaf     post-action states of the lookahead completions, one per
           (window, arm, roll). Two targets: the full-visibility critic's
           value, distilled into the masked head as a soft BCE, and the
           paired composite, ranked over arms within a (window, roll,
           horizon) group.
  outcome  priority windows sampled from the OUTCOME_STORES games, with
           their terminal outcomes: BCE on won, and the policy anchor
           KL(teacher || student) on the pointer logits.

Contract and traps:

- Every split is a hash of the game, never of the row (held_out, leaf_fold,
  outcome_held). The one-ply read is cross-fit: each fold's windows are read
  by the model that never trained on them, then pooled.
- The anchor trains on the non-holdout state rows only. The holdout stays
  the audit's, so `eval` on an anchored checkpoint is still out of sample.
- The default assets (CKPT, LABELSET, CL2_*, OUTCOME_STORES) belong to one
  era (ERA; obs sv=2, pool cf2ca6ba). A bank's globals are narrower than a
  later net's; widen_globals pads them at load.
- bank-run's labels depend on the checkpoint that served the labelling run.
  --label-ckpt records it; the labelling itself is
  scripts/run_holdout_bank.py label.
- eval and bank-run default to the CPU so a read never takes the GPU from a
  running fleet.
- Mint per-arm rows carry no stored post-action state and are not banked.

Usage:
  uv run python -m anvil.training.value_pretrain bank --out <bank dir>
  uv run python -m anvil.training.value_pretrain fit  --out <bank dir> --fold 0
  uv run python -m anvil.training.value_pretrain fit  --out <bank dir> --build \\
      --ckpt-out <ckpt dir>
  uv run python -m anvil.training.value_pretrain read --out <bank dir>
  uv run python -m anvil.training.value_pretrain eval --out <bank dir> \\
      --ckpt <last.pt> [--ckpt ...] [--device cpu] [--write <rows.jsonl>]
  uv run python -m anvil.training.value_pretrain bank-run --out <holdout dir> \\
      --stores '<rollout-label store glob>' --label-ckpt <the labelling ckpt> --n 2000
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import hashlib
import json
import math
import random
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from anvil.torch.utils import get_torch_device

REPO = Path(__file__).resolve().parents[2]
CKPT = "data/training/d6-run11/iter-019/train/last.pt"
LABELSET = "data/runs/labelset-c2-v3/dataset.jsonl"
CL2_READ = "data/runs/critic-lookahead-cl2/lookahead-read.json"
CL2_FORKS = "data/trajectories/critic-lookahead-cl2-forks"
OUTCOME_STORES = (
    "data/trajectories/m9-rebaselinearm-s0-20260821-164002",
    "data/trajectories/m9-rebaselinearm-s1-20260821-170608",
)
ERA = "c2"
K_ROLLS = 8
ROLLS = tuple(range(K_ROLLS))
N_FOLDS = 5
PAIR_GATE_WR = 0.2  # K=8 labels quantize at 1/8; one-step pairs are noise
PAIR_GATE_COMP = 1.0  # composite in dev units (creatures + lands - hand ...)
COMP_SCALE = 6.0  # pair weight = min(|dcomp|, COMP_SCALE) / COMP_SCALE
BARS = {"oneply_go": 0.35, "state_go": 0.50, "kill": 0.32}
HEADLINE = "eot/k1"


# ------------------------------------------------------------- splits


def _h(s: str) -> bytes:
    return hashlib.sha256(s.encode()).digest()


def held_out(store: str, g: int) -> bool:
    """The frozen holdout of the state benchmark — identical to
    critic_calibration._held_out / frozen_probe._held_out."""
    return _h(f"{store}:{g}")[0] % 5 == 0


def inner_val(game: str) -> bool:
    """unfreeze_probe._inner_val — game-grouped early-stop split."""
    return _h(f"uvval:{game}")[0] % 7 == 0


def leaf_fold(store_base: str, g: int) -> int:
    return _h(f"b1fold:{store_base}:{g}")[0] % N_FOLDS


def leaf_inner(store_base: str, g: int) -> bool:
    return _h(f"b1inner:{store_base}:{g}")[0] % 8 == 0


def outcome_held(store_base: str, g: int) -> bool:
    return _h(f"b1out:{store_base}:{g}")[0] % 5 == 0


def seat_of(store: str) -> int:
    if "-s0-" in store:
        return 0
    if "-s1-" in store:
        return 1
    raise ValueError(f"no seat marker in store name: {store}")


def spearman(a, b) -> float:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    ra, rb = ra - ra.mean(), rb - rb.mean()
    den = math.sqrt((ra**2).sum() * (rb**2).sum())
    return float((ra * rb).sum() / den) if den > 0 else float("nan")


# ------------------------------------------------------------- featurize


def _evaluator(full_vis: bool | None = False):
    from anvil.ante.ledger import ValueEvaluator

    return ValueEvaluator(str(REPO / CKPT), full_vis=full_vis)


def fork_example(ev, dec: dict, header: dict, perspective: int) -> dict:
    """critic_lookahead_read.Critic.example — the fork frame's own wire
    history instead of a store-side reconstruction."""
    import torch

    from anvil.bridge.featurize import wire_history
    from anvil.encoder.transform import HISTORY_K, assemble

    out = assemble(
        dec,
        header,
        perspective=perspective,
        history=wire_history(dec.get("hist"), perspective),
        full_vis=ev.full_vis,
    )
    ex = ev.example(dec, header, perspective, [])
    row_of = out["entity_row_of"]
    hist = np.full((HISTORY_K, 3), -1, dtype=np.int64)
    for j, h in enumerate(out["history"][-HISTORY_K:]):
        hist[j] = (ev.methods.id(h["m"]), h["self"], row_of.get(h["e"], -1))
    ex["history"] = torch.from_numpy(hist)
    return ex


def pick_windows(decs: list[dict], tt: int) -> dict[str, dict | None]:
    """eot = first obs-carrying decision of turn tt+1; h2 = the completion's
    last obs-carrying decision (critic_lookahead_read._pick_windows)."""
    eot = last = None
    for d in decs:
        obs = d.get("obs")
        if not obs:
            continue
        turn = obs.get("glob", {}).get("turn", -1)
        if eot is None and turn >= tt + 1:
            eot = d
        last = d
    return {"eot": eot, "h2": last}


# ------------------------------------------------------------- bank


def bank_state(ev, out_dir: Path, smoke: int | None) -> None:
    """(store, g, t) -> masked-path window at the first obs-carrying decision
    of turn t (unfreeze_probe.collect_examples, loud on any miss)."""
    import torch

    from anvil.store.trajectories import TrajectoryStore

    rows = [json.loads(ln) for ln in (REPO / LABELSET).open()]
    rows = [r for r in rows if r["era"] == ERA]
    if smoke:
        rows = rows[:smoke]
    positions = sorted({(r["store"], r["g"], r["t"]) for r in rows})
    by_store: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for store, g, t in positions:
        by_store[store].append((g, t))
    keys, exs, missed = [], [], []
    t0 = time.time()
    for store, wants in sorted(by_store.items()):
        ts = TrajectoryStore(REPO / "data/trajectories" / store)
        seat = seat_of(store)
        for g in sorted({g for g, _ in wants}):
            traj = ts.game(g)
            first_of_turn: dict[int, int] = {}
            seen = -1
            for i, dec in enumerate(traj.decisions):
                obs = dec.get("obs")
                if obs is None:
                    continue
                turn = obs["glob"].get("turn", 0)
                if turn < 1 or turn == seen:
                    continue
                seen = turn
                first_of_turn[turn] = i
            for g2, t in wants:
                if g2 != g:
                    continue
                i = first_of_turn.get(t)
                if i is None:
                    missed.append((store, g, t))
                    continue
                keys.append(f"{store}:{g}:{t}")
                exs.append(ev.example(traj.decisions[i], traj.header, seat, traj.decisions[:i]))
            del traj
    if missed:
        raise SystemExit(
            f"[bank state] {len(missed)} positions missed the turn join, e.g. {missed[:3]}"
        )
    key_idx = {k: i for i, k in enumerate(keys)}
    meta = [
        {
            "idx": key_idx[f"{r['store']}:{r['g']}:{r['t']}"],
            "wr": r["wr"],
            "game": f"{r['store']}:{r['g']}",
            "src": r["src"],
            "holdout": held_out(r["store"], r["g"]),
            "inner": inner_val(f"{r['store']}:{r['g']}"),
        }
        for r in rows
    ]
    torch.save(
        {"examples": exs, "meta": meta, "ckpt": CKPT, "labelset": LABELSET},
        out_dir / "bank-state.pt",
    )
    print(
        f"[bank state] {len(rows)} rows -> {len(exs)} windows "
        f"(holdout {sum(m['holdout'] for m in meta)}) in {time.time() - t0:.0f}s",
        flush=True,
    )


def bank_leaf(ev, out_dir: Path, smoke: int | None) -> None:
    """Every cl2 completion's eot + h2 window from the acting seat, with the
    banked full-vis value and the paired composite. Streams one completion
    at a time (the whole set does not fit in memory); windows without a banked value (the
    completion ended inside the arm's turn) are skipped."""
    import torch

    from anvil.store.trajectories import TrajectoryStore

    d = json.loads((REPO / CL2_READ).read_text())
    windows = d["windows"]
    if smoke:
        windows = windows[:smoke]
    comp: dict[tuple, list[tuple]] = defaultdict(list)
    for ln in (REPO / CL2_FORKS / "games.jsonl").open():
        r = json.loads(ln)
        fk = r.get("fork") or {}
        if "a" in fk:
            comp[(fk["pg"], fk["tt"])].append((fk["a"], fk["r"], r["i"]))
    st = TrajectoryStore(REPO / CL2_FORKS)
    exs, meta, wmeta = [], [], []
    tally: dict[str, int] = defaultdict(int)
    t0 = time.time()
    for wi, w in enumerate(windows):
        base = Path(w["store"]).name
        wmeta.append(
            {
                "wi": wi,
                "store": base,
                "g": w["g"],
                "t": w["t"],
                "seat": w["seat"],
                "fold": leaf_fold(base, w["g"]),
                "inner": leaf_inner(base, w["g"]),
                "certified_lane": bool(w.get("certified_lane")),
                "comp": w["comp"],
            }
        )
        void = {str(a) for a in w.get("void", [])}
        for a, r, gid in comp.get((w["g"], w["t"]), []):
            if str(a) in void:
                continue
            try:
                traj = st.game(gid)
            except Exception as e:  # noqa: BLE001
                tally[f"undecodable_{type(e).__name__}"] += 1
                continue
            picks = pick_windows(traj.decisions, w["t"])
            for hz, dec in picks.items():
                fv = w["vals"]["fullvis"].get(f"{a}:{r}:{hz}")
                if dec is None or fv is None:
                    tally[f"no_{hz}"] += 1
                    continue
                try:
                    ex = fork_example(ev, dec, traj.header, w["seat"])
                except Exception as e:  # noqa: BLE001
                    tally[f"featurize_{type(e).__name__}"] += 1
                    continue
                exs.append(ex)
                meta.append(
                    {
                        "wi": wi,
                        "arm": int(a),
                        "roll": int(r),
                        "hz": hz,
                        "fv": float(fv),
                        "comp": w["comp"].get(f"{a}:{r}"),
                    }
                )
            del traj
        if (wi + 1) % 50 == 0:
            print(
                f"[bank leaf] {wi + 1} windows, {len(exs)} leaves, {time.time() - t0:.0f}s",
                flush=True,
            )
    torch.save(
        {"examples": exs, "meta": meta, "windows": wmeta, "ckpt": CKPT, "tally": dict(tally)},
        out_dir / "bank-leaf.pt",
    )
    print(
        f"[bank leaf] {len(windows)} windows -> {len(exs)} leaves, tally {dict(tally)}, {time.time() - t0:.0f}s",
        flush=True,
    )


def bank_outcome(out_dir: Path, per_store: int, keep: float, seed: int, smoke: int | None) -> None:
    """Priority windows with terminal outcomes + full candidate fields (the
    KL anchor needs the pointer set), sampled from the rebaseline stores."""
    import torch

    from anvil.training.dataset import PriorityWindows, default_methods

    ck = torch.load(REPO / CKPT, map_location="cpu", weights_only=False)
    cfg = ck["config"]
    rng = random.Random(seed)
    exs, meta = [], []
    t0 = time.time()
    for store in OUTCOME_STORES:
        base = Path(store).name
        ds = PriorityWindows(
            str(REPO / store), cfg["embed"], default_methods(), tasks={"priority"}, seed=seed
        )
        n_store = n_games = 0
        cap = smoke or per_store
        from anvil.store.trajectories import open_store

        st = open_store(ds.store_dir)
        games = ds._epoch_games(st)
        for g in games:
            n_games += 1
            for ex in ds._examples(st, g):
                if not int(ex["has_outcome"]):
                    continue
                if rng.random() > keep:
                    continue
                exs.append(ex)
                meta.append({"store": base, "g": g, "held": outcome_held(base, g)})
                n_store += 1
                if n_store >= cap:
                    break
            if n_store >= cap:
                break
        print(
            f"[bank outcome] {base}: {n_store} windows from {n_games} games, {time.time() - t0:.0f}s",
            flush=True,
        )
    torch.save(
        {"examples": exs, "meta": meta, "ckpt": CKPT, "stores": list(OUTCOME_STORES)},
        out_dir / "bank-outcome.pt",
    )
    print(f"[bank outcome] {len(exs)} windows (held {sum(m['held'] for m in meta)})", flush=True)


def bank(args: argparse.Namespace) -> None:
    out_dir = REPO / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    ev = _evaluator(False)
    assert not ev.full_vis, "Build 1 trains the MASKED path"
    fams = set(args.families.split(","))
    if "state" in fams:
        bank_state(ev, out_dir, args.smoke)
    if "leaf" in fams:
        bank_leaf(ev, out_dir, args.smoke)
    if "outcome" in fams:
        bank_outcome(out_dir, args.outcome_per_store, args.outcome_keep, args.seed, args.smoke)


# ------------------------------------------------------------- the run-distribution holdout


# ADR-0124: a SECOND, frozen holdout drawn from the run's own games. The
# Build 1 bank's holdout is drawn from the same bank the anchor trains on,
# so its Spearman reads generalization inside that bank's state distribution
# (states from an earlier checkpoint's play); this bank's rows are fork
# points of games the run's own checkpoint played, labelled by the fork's
# rollout labeler, every row `holdout`, nothing trains on it (the anchor must
# never name it). The on-disk form is the Build 1 bank's (`bank-state.pt`:
# examples + meta with `idx` / `wr` / `holdout`), so `value_pretrain eval` and
# the loop's `_state_ranking` read it unchanged; `manifest.json` beside it
# carries the provenance (stores, seed, strata, the labelling checkpoint).
#
# The labeler cannot restore a stored state: it forks LIVE games at quiescent
# MAIN1 priority windows on sampled turns (AnvilRun -rollout K -points M) and
# writes one labels row per fork point, keyed to the mainline by a `fork` mark
# in the store frame. "The run's own games" is therefore the labelling run:
# the checkpoint of record playing the loop's game mix (mirror + heuristic
# seats), recorded with --obs and ingested — scripts/run_holdout_bank.py.
RUN_BANK_KIND = "run-distribution holdout (ADR-0124 addendum 2026-11-02)"


def stratified_draw(strata: list, n: int, seed: int) -> list[int]:
    """Indices of a seeded, stratum-balanced draw of `n` candidates, one
    hashable stratum key per candidate. Equal quotas per stratum; a stratum
    short of its quota gives everything it has and the slack is re-dealt
    (seeded order) to the strata with rows left, so the draw is as flat across
    strata as the pool allows. Sorted, so the bank's row order is stable."""
    rng = np.random.default_rng(seed)
    by: dict = defaultdict(list)
    for i, k in enumerate(strata):
        by[k].append(i)
    keys = sorted(by, key=repr)
    for k in keys:
        rng.shuffle(by[k])
    remaining = min(int(n), len(strata))
    take = {k: 0 for k in keys}
    while remaining > 0:
        open_ = [k for k in keys if take[k] < len(by[k])]
        if not open_:
            break
        order = [open_[j] for j in rng.permutation(len(open_))]
        q = max(1, remaining // len(open_))
        for k in order:
            d = min(q, len(by[k]) - take[k], remaining)
            take[k] += d
            remaining -= d
            if remaining == 0:
                break
    return sorted(i for k in keys for i in by[k][: take[k]])


def model_seats_of(ts, store_name: str) -> "set[int]":
    """The model-driven seats of a labelled store: the parent run's
    `bridge_seats` (data/runs/<run_id>/run.json) when it exists, else the
    seat marker in the store's name (`h0` / `h1` = the heuristic-seat batches'
    purposes, `-s0-` / `-s1-` = the arm convention), else both."""
    rj = REPO / "data/runs" / str(ts.manifest.get("run_id") or store_name) / "run.json"
    if rj.exists():
        try:
            bs = json.loads(rj.read_text()).get("bridge_seats")
            if bs is not None:
                return {int(x) for x in str(bs).split(",") if x.strip()}
        except (OSError, ValueError):
            pass
    base = store_name.split("-20")[0]
    if base.endswith("h0") or "-s0-" in store_name:
        return {0}
    if base.endswith("h1") or "-s1-" in store_name:
        return {1}
    return {0, 1}


def fork_point_candidates(ts, store_name: str, labels: list[dict], model_seats: "set[int]",
                          min_n: int = 1) -> tuple[list[dict], dict]:
    """One candidate per labels row of a rollout-label store: the mainline
    window the fork keyed (the first obs-carrying decision after the `fork`
    mark with the row's `fp`) and the label's win rate from the perspective
    seat — the model seat of a heuristic-seat store, the window's own player
    in a mirror store. `wr` = w[seat] / (w[0] + w[1] + draw), the labelset's
    definition (grindstone: model_wins / n; draws count as non-wins). Rows
    whose completions all crashed (n < min_n) are skipped; the tally of every
    skip comes back beside the candidates."""
    by_game: dict[int, list[dict]] = defaultdict(list)
    for r in labels:
        by_game[int(r["i"])].append(r)
    cands: list[dict] = []
    tally: dict[str, int] = defaultdict(int)
    for g in sorted(by_game):
        try:
            traj = ts.game(g)
        except KeyError:
            tally["game_missing"] += len(by_game[g])
            continue
        fp_mark = {int(m.get("fp", -1)): m for m in traj.marks if m.get("m") == "fork"}
        for r in by_game[g]:
            n = int(sum(r["w"]) + r.get("draw", 0))
            if n < max(1, int(min_n)):
                tally["no_completion"] += 1
                continue
            m = fp_mark.get(int(r["fp"]))
            if m is None:
                tally["no_mark"] += 1
                continue
            dec_i = next((i for i, d in enumerate(traj.decisions)
                          if d.get("_pos", -1) > m["_pos"] and d.get("obs")), None)
            if dec_i is None:
                tally["no_window"] += 1
                continue
            dec = traj.decisions[dec_i]
            glob = dec["obs"].get("glob", {})
            p = dec.get("p")
            if len(model_seats) == 1:
                seat = min(model_seats)
            else:
                seat = int(p) if isinstance(p, int) and p in (0, 1) else int(glob.get("ap", 0))
            cands.append({
                "store": store_name, "g": g, "fp": int(r["fp"]), "t": int(r["t"]),
                "tt": int(r.get("tt", r["t"])), "turn": int(glob.get("turn", r["t"])), "ph": glob.get("ph"),
                "seat": seat, "wr": float(r["w"][seat]) / n, "n": n, "k": int(r.get("k", n)),
                "crash": int(r.get("crash", 0)), "dec_i": dec_i,
            })
        del traj
    return cands, dict(tally)


def _strata_count(cands: list[dict]) -> dict:
    out: dict[str, int] = defaultdict(int)
    for c in cands:
        out[f"t{c['turn']}|{c['ph']}"] += 1
    return dict(sorted(out.items(), key=lambda kv: (int(kv[0][1:].split("|")[0]), kv[0])))


def bank_run_holdout(stores: list, out_dir, n: int, seed: int, label_ckpt: str,
                     featurize_ckpt: str = CKPT, device: str = "cpu", min_n: int = 1,
                     featurize=None, strata_of=None, full_vis: bool = False) -> dict:
    """Build the run-distribution holdout bank at `out_dir` from rollout-label
    stores (ingested with their labels.jsonl): candidates = every labelled fork
    point, a seeded stratum-balanced draw of `n` by (turn, phase), each state
    featurized on the masked path as the Build 1 bank's were (ValueEvaluator
    .example at the window, the game's prior decisions as history), every row
    `holdout`. Writes bank-state.pt (the Build 1 layout) + manifest.json and
    returns the manifest. `featurize(store, cand) -> example` and
    `strata_of(cand) -> key` are injection points (tests). `full_vis` featurizes
    the same draw on full-visibility windows (ADR-0125 layer 2: the bank a
    critic is read on; the rows and labels are the masked bank's, since the
    draw does not depend on the featurizer)."""
    from anvil.store.trajectories import TrajectoryStore

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    strata_of = strata_of or (lambda c: (c["turn"], c["ph"]))
    t0 = time.time()
    opened: dict[str, object] = {}
    cands: list[dict] = []
    store_rows: list[dict] = []
    for sp in stores:
        sp = Path(sp)
        ts = TrajectoryStore(sp)
        lp = sp / "labels.jsonl"
        if not lp.exists():
            raise SystemExit(f"[bank-run] {sp}: no labels.jsonl — not a rollout-label store "
                             "(ingest a --rollout-k run; its labels ride along)")
        labels = [json.loads(ln) for ln in lp.read_text().splitlines() if ln.strip()]
        seats = model_seats_of(ts, sp.name)
        cs, tally = fork_point_candidates(ts, sp.name, labels, seats, min_n)
        opened[sp.name] = ts
        cands.extend(cs)
        run = ts.manifest.get("run", {})
        store_rows.append({
            "path": str(sp), "run_id": ts.manifest.get("run_id"), "games": len(ts), "labels": len(labels),
            "candidates": len(cs), "skipped": tally, "model_seats": sorted(seats),
            "fork_commit": run.get("fork_commit"), "jar_sha256": run.get("jar_sha256"),
            "anvil_commit": run.get("anvil_commit"), "seed_base": run.get("seed_base"),
            "bridge": run.get("bridge"),
        })
        print(f"[bank-run] {sp.name}: {len(labels)} labels -> {len(cs)} candidates (skipped {tally})",
              flush=True)
    if not cands:
        raise SystemExit("[bank-run] no candidates")
    pick = stratified_draw([strata_of(c) for c in cands], n, seed)
    chosen = [cands[i] for i in pick]

    if featurize is None:
        ev = _evaluator_cpu(featurize_ckpt, device, full_vis=full_vis)

        def featurize(ts, c):
            traj = ts.game(c["g"])
            return ev.example(traj.decisions[c["dec_i"]], traj.header, c["seat"],
                              traj.decisions[: c["dec_i"]])

    exs, meta = [], []
    for j, c in enumerate(chosen):
        exs.append(featurize(opened[c["store"]], c))
        meta.append({
            "idx": j, "wr": c["wr"], "game": f"{c['store']}:{c['g']}", "src": "run-holdout",
            "holdout": True, "inner": False,
            "t": c["t"], "turn": c["turn"], "ph": c["ph"], "seat": c["seat"], "n": c["n"], "k": c["k"],
            "fp": c["fp"],
        })
        if (j + 1) % 200 == 0:
            print(f"[bank-run] featurized {j + 1}/{len(chosen)} ({time.time() - t0:.0f}s)", flush=True)

    nh: dict[str, int] = defaultdict(int)
    for c in chosen:
        nh[str(c["n"])] += 1
    manifest = {
        "kind": RUN_BANK_KIND,
        "split": "holdout",
        "frozen": True,
        "note": "every row is holdout; nothing trains on this bank — never name it in --value-anchor; "
                "one bank per segment boundary, never regenerated mid-segment (the labels depend on the "
                "labelling checkpoint)",
        "created": _dt.datetime.now().isoformat(timespec="seconds"),
        "seed": int(seed),
        "n_requested": int(n),
        "n_rows": len(meta),
        "n_candidates": len(cands),
        "label_ckpt": label_ckpt,
        "rollout_k": sorted({c["k"] for c in chosen}),
        "n_completions": dict(sorted(nh.items(), key=lambda kv: int(kv[0]))),
        "wr_mean": round(float(np.mean([c["wr"] for c in chosen])), 4),
        "strata_sampled": _strata_count(chosen),
        "strata_pool": _strata_count(cands),
        "stratify_by": "turn, phase (the window's glob at the fork point)",
        "perspective": "the model seat of a heuristic-seat store; the window's own player in a mirror store",
        "featurize_ckpt": featurize_ckpt,
        "full_vis": bool(full_vis),
        "anvil_commit": _git_head(),
        "stores": store_rows,
        "wall_s": round(time.time() - t0, 1),
    }
    import torch

    torch.save(
        {"examples": exs, "meta": meta, "ckpt": featurize_ckpt,
         "labelset": "run-holdout:" + ",".join(Path(s).name for s in stores), "manifest": manifest},
        out_dir / "bank-state.pt",
    )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"[bank-run] {len(meta)} rows (of {len(cands)} candidates, {len(manifest['strata_sampled'])} "
          f"strata) -> {out_dir} in {manifest['wall_s']}s", flush=True)
    return manifest


def _evaluator_cpu(ckpt: str, device: str = "cpu", full_vis: bool = False):
    """The masked-path featurizer (full-visibility when asked: a critic's bank), on CPU by default
    (a GPU featurizer beside a running fleet trips the harness's yield)."""
    from anvil.ante.ledger import ValueEvaluator

    ev = ValueEvaluator(str(_p(ckpt)), device=device, full_vis=full_vis)
    assert ev.full_vis == full_vis
    return ev


def _git_head() -> "str | None":
    try:
        import subprocess

        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True,
                              timeout=10).stdout.strip() or None
    except Exception:
        return None


def bank_run(args: argparse.Namespace) -> None:
    import glob as _glob

    stores = sorted(p for pat in args.stores for p in _glob.glob(str(_p(pat))))
    if not stores:
        raise SystemExit(f"[bank-run] no stores match {args.stores}")
    bank_run_holdout(stores, _p(args.out), args.n, args.seed, args.label_ckpt, args.featurize_ckpt,
                     args.device, args.min_n, full_vis=args.full_vis)


# ------------------------------------------------------------- model


def load_net(device: str):
    import torch

    from anvil.training.dataset import default_methods
    from anvil.training.train import build_net

    ck = torch.load(REPO / CKPT, map_location=device, weights_only=False)
    cfg = ck["config"]
    net = build_net(
        cfg["embed"], cfg["pool_manifest"], len(default_methods()), n_sa=cfg.get("sa_vocab_size", 0)
    ).to(device)
    net.load_compat(ck["model"])
    return net, ck


def set_trainable(net, unfreeze: str) -> int:
    n_layers = len(net.trunk.layers)
    if unfreeze == "all":
        top = set(range(n_layers))
    else:
        top = set(range(n_layers - int(unfreeze), n_layers))
    for name, p in net.named_parameters():
        p.requires_grad = name.startswith("value_head") or any(
            name.startswith(f"trunk.layers.{i}.") for i in top
        )
    return sum(p.numel() for p in net.parameters() if p.requires_grad)


def value_logits(net, chunk: dict):
    """The cheap path: cards -> assemble -> trunk -> value head. Honors the
    net's value_stopgrad switch (ADR-0119 rung 2) exactly as AnvilNet.forward
    does, so the anchor term is head-only under it (without this, gn_anchor
    keeps reaching the trunk while gn_v reads 0)."""
    card_vecs = net.cards(chunk["ent_emb"])
    tokens, pad = net.assemble(card_vecs, chunk)
    h = net.trunk(tokens, src_key_padding_mask=pad)
    state = h[:, 0]
    if getattr(net, "value_stopgrad", False):
        state = state.detach()
    return net.value_head(state).squeeze(-1)


def _to(chunk: dict, device: str) -> dict:
    return {k: v.to(device, non_blocking=True) for k, v in chunk.items()}


def scores(net, examples: list, idxs, device: str, batch: int) -> np.ndarray:
    import torch

    from anvil.training.dataset import collate

    net.eval()
    out = np.empty(len(idxs), dtype=np.float64)
    with torch.no_grad():
        for i in range(0, len(idxs), batch):
            chunk = _to(collate([examples[j] for j in idxs[i : i + batch]]), device)
            with torch.autocast(device, dtype=torch.bfloat16):
                v = value_logits(net, chunk)
            out[i : i + len(v)] = v.float().cpu().numpy()
    return out


def rank_loss(s, y, gate: float, scale: float | None):
    """RankNet pairwise logistic over pairs with y_i - y_j > gate, weighted
    by the gap (clipped at scale when given)."""
    import torch

    dy = y.unsqueeze(0) - y.unsqueeze(1)
    mask = dy > gate
    if not mask.any():
        return None
    ds = s.unsqueeze(0) - s.unsqueeze(1)
    w = dy[mask]
    if scale:
        w = w.clamp(max=scale) / scale
    return (torch.nn.functional.softplus(-ds[mask]) * w).sum() / w.sum()


# ------------------------------------------------------------- reads


def oneply_cells(vals: dict[tuple, float], windows: list[dict], wis: list[int]) -> dict:
    """critic_lookahead_read's cells on a set of windows. vals: (wi, arm,
    roll, hz) -> V. Returns per-cell per-window rhos (pooled by `read`)."""

    def pred(w, hz, roll_set):
        out = {}
        for a in sorted({int(k.split(":")[0]) for k in w["comp"]}):
            ds = []
            for r in roll_set:
                va, vn = vals.get((w["wi"], a, r, hz)), vals.get((w["wi"], 0, r, hz))
                if va is not None and vn is not None:
                    ds.append(va - vn)
            if ds:
                out[a] = sum(ds) / len(ds)
        return out

    def target(w, roll_set):
        out = {}
        for a in sorted({int(k.split(":")[0]) for k in w["comp"]}):
            cs = [w["comp"][f"{a}:{r}"] for r in roll_set if f"{a}:{r}" in w["comp"]]
            if cs:
                out[a] = sum(cs) / len(cs)
        return out

    cells = {}
    for hz in ("eot", "h2"):
        for name, rs in (("k1", (0,)), ("k8", ROLLS)):
            rhos, top1, lt3, const = [], [], 0, 0
            for wi in wis:
                w = windows[wi]
                p, y = pred(w, hz, rs), target(w, ROLLS)
                arms = [a for a in p if a in y]
                if len(arms) < 3:
                    lt3 += 1
                    continue
                rho = spearman([p[a] for a in arms], [y[a] for a in arms])
                if rho != rho:
                    const += 1
                    continue
                rhos.append((wi, rho))
                top1.append(int(max(arms, key=lambda a: p[a]) == max(arms, key=lambda a: y[a])))
            cells[f"{hz}/{name}"] = {"rhos": rhos, "top1": top1, "n_lt3": lt3, "n_const": const}
    return cells


def summarize_cell(cell: dict) -> dict:
    r = [x[1] for x in cell["rhos"]]
    n = len(r)
    if n == 0:
        return {"n": 0}
    mean = sum(r) / n
    se = (sum((x - mean) ** 2 for x in r) / max(1, n - 1)) ** 0.5 / n**0.5 if n > 1 else None
    return {
        "n": n,
        "spearman_mean": round(mean, 4),
        "spearman_se": round(se, 4) if se is not None else None,
        "spearman_median": round(sorted(r)[n // 2], 4),
        "top1": round(sum(cell["top1"]) / n, 3),
        "n_lt3": cell["n_lt3"],
        "n_const": cell["n_const"],
    }


def leaf_values(net, leaf: dict, wis: set[int], device: str, batch: int) -> dict[tuple, float]:
    idx = np.array([i for i, m in enumerate(leaf["meta"]) if m["wi"] in wis])
    if len(idx) == 0:
        return {}
    v = scores(net, leaf["examples"], idx, device, batch)
    out = {}
    for i, s in zip(idx, v):
        m = leaf["meta"][i]
        out[(m["wi"], m["arm"], m["roll"], m["hz"])] = float(1 / (1 + math.exp(-s)))
    return out


def drift_read(net, teacher, outcome: dict, idx: np.ndarray, device: str, batch: int) -> dict:
    """Policy drift vs the frozen teacher on held-out priority windows: mean
    KL(teacher || student), argmax agreement, and value BCE/AUC on won."""
    import torch
    import torch.nn.functional as F

    from anvil.training.dataset import collate

    net.eval()
    if len(idx) == 0:
        return {"n": 0}
    kls, agree, bces, probs, wons = [], [], [], [], []
    with torch.no_grad():
        for i in range(0, len(idx), batch):
            chunk = _to(collate([outcome["examples"][j] for j in idx[i : i + batch]]), device)
            with torch.autocast(device, dtype=torch.bfloat16):
                so, to = net(chunk), teacher(chunk)
            sl, tl = so["policy_logits"].float(), to["policy_logits"].float()
            lp_s, lp_t = F.log_softmax(sl, -1), F.log_softmax(tl, -1)
            kl = (lp_t.exp() * (lp_t - lp_s)).masked_fill(~chunk["cand_mask"], 0).sum(-1)
            kls += kl.tolist()
            agree += (sl.argmax(-1) == tl.argmax(-1)).float().tolist()
            v = so["value_logit"].float()
            bces += F.binary_cross_entropy_with_logits(
                v, chunk["won"].float(), reduction="none"
            ).tolist()
            probs += torch.sigmoid(v).tolist()
            wons += chunk["won"].tolist()
    p, y = np.array(probs), np.array(wons)
    pos = y == 1
    n1, n0 = int(pos.sum()), int((~pos).sum())
    auc = None
    if n1 and n0:
        r = np.empty(len(p))
        r[np.argsort(p, kind="stable")] = np.arange(1, len(p) + 1)
        auc = float((r[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))
    return {
        "n": len(idx),
        "kl_mean": round(float(np.mean(kls)), 5),
        "kl_p90": round(float(np.quantile(kls, 0.9)), 5),
        "argmax_agree": round(float(np.mean(agree)), 4),
        "value_bce": round(float(np.mean(bces)), 4),
        "value_auc": round(auc, 4) if auc is not None else None,
    }


# ------------------------------------------------------------- fit


def fit(args: argparse.Namespace) -> None:
    import torch
    import torch.nn.functional as F

    from anvil.training.dataset import collate

    out_dir = REPO / args.out
    device = get_torch_device()
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    tag = "build" if args.build else f"fold{args.fold}"
    log = (out_dir / f"fit-{tag}.jsonl").open("w")

    state = torch.load(out_dir / "bank-state.pt", weights_only=False)
    leaf = torch.load(out_dir / "bank-leaf.pt", weights_only=False)
    outcome = torch.load(out_dir / "bank-outcome.pt", weights_only=False)
    print(
        f"[fit {tag}] banks: state {len(state['examples'])} leaf {len(leaf['examples'])} outcome {len(outcome['examples'])}",
        flush=True,
    )

    # ---- splits
    sm = state["meta"]
    s_ho = np.array([m["holdout"] for m in sm])
    s_in = np.array([m["inner"] for m in sm]) & ~s_ho
    s_tr = np.where(~s_ho & ~s_in)[0]
    s_iv = np.where(s_in)[0]
    s_te = np.where(s_ho)[0]
    s_idx = np.array([m["idx"] for m in sm])
    s_y = np.array([m["wr"] for m in sm], dtype=np.float32)

    W = leaf["windows"]
    if args.build:
        w_test: list[int] = []
        w_pool = [w["wi"] for w in W]
    else:
        w_test = [w["wi"] for w in W if w["fold"] == args.fold]
        w_pool = [w["wi"] for w in W if w["fold"] != args.fold]
    w_iv = [wi for wi in w_pool if W[wi]["inner"]]
    w_tr = [wi for wi in w_pool if not W[wi]["inner"]]
    leaves_of: dict[int, list[int]] = defaultdict(list)
    for i, m in enumerate(leaf["meta"]):
        leaves_of[m["wi"]].append(i)

    om = outcome["meta"]
    o_held = np.array([m["held"] for m in om])
    o_tr = np.where(~o_held)[0]
    o_te = np.where(o_held)[0]
    if args.smoke:
        s_tr, w_tr, o_tr = s_tr[:400], w_tr[:20], o_tr[:400]
        w_iv, w_test, o_te = w_iv[:10], w_test[:20], o_te[:200]
    print(
        f"[fit {tag}] state train {len(s_tr)} inner {len(s_iv)} holdout {len(s_te)} | "
        f"leaf windows train {len(w_tr)} inner {len(w_iv)} test {len(w_test)} | "
        f"outcome train {len(o_tr)} held {len(o_te)}",
        flush=True,
    )

    # ---- nets
    net, ck = load_net(device)
    teacher, _ = load_net(device)
    teacher.eval()
    for p in teacher.parameters():
        p.requires_grad = False
    n_train_p = set_trainable(net, args.unfreeze)
    opt = torch.optim.AdamW(
        [p for p in net.parameters() if p.requires_grad], lr=args.lr, weight_decay=0.01
    )
    print(f"[fit {tag}] trainable params {n_train_p:,} (unfreeze={args.unfreeze})", flush=True)

    def inner_metrics() -> dict:
        s_rho = (
            spearman(
                scores(net, state["examples"], s_idx[s_iv], device, args.eval_batch), s_y[s_iv]
            )
            if len(s_iv)
            else float("nan")
        )
        cells = oneply_cells(leaf_values(net, leaf, set(w_iv), device, args.eval_batch), W, w_iv)
        c = summarize_cell(cells[HEADLINE])
        one = c.get("spearman_mean")
        return {
            "state_inner": round(s_rho, 4),
            "oneply_inner": one,
            "oneply_inner_n": c.get("n", 0),
        }

    base = inner_metrics()
    print(f"[fit {tag}] day-zero inner: {base}", flush=True)
    best_score, best_state, patience = -9.0, None, 0
    t0 = time.time()
    for epoch in range(1, args.max_epochs + 1):
        net.train()
        # one epoch = every training window once + state/outcome batches shuffled in
        steps = [("leaf", wi) for wi in w_tr]
        perm = rng.permutation(s_tr)
        steps += [
            ("state", perm[i : i + args.batch])
            for i in range(0, len(perm), args.batch)
            if len(perm[i : i + args.batch]) >= 8
        ]
        perm = rng.permutation(o_tr)
        steps += [
            ("out", perm[i : i + args.out_batch])
            for i in range(0, len(perm), args.out_batch)
            if len(perm[i : i + args.out_batch]) >= 8
        ]
        rng.shuffle(steps)
        acc: dict[str, list[float]] = defaultdict(list)
        for kind, sel in steps:
            if kind == "state":
                chunk = _to(collate([state["examples"][j] for j in s_idx[sel]]), device)
                y = torch.tensor(s_y[sel], device=device)
                with torch.autocast(device, dtype=torch.bfloat16):
                    v = value_logits(net, chunk).float()
                rl = rank_loss(v, y, PAIR_GATE_WR, None)
                bce = F.binary_cross_entropy_with_logits(v, y)
                loss = (rl if rl is not None else 0.0) + args.w_state_bce * bce
                acc["state_rank"].append(float(rl) if rl is not None else float("nan"))
                acc["state_bce"].append(float(bce))
            elif kind == "leaf":
                li = leaves_of[sel]
                if len(li) < 4:
                    continue
                if len(li) > args.leaf_cap:
                    li = list(rng.choice(li, args.leaf_cap, replace=False))
                chunk = _to(collate([leaf["examples"][j] for j in li]), device)
                ms = [leaf["meta"][j] for j in li]
                fv = torch.tensor([m["fv"] for m in ms], device=device)
                with torch.autocast(device, dtype=torch.bfloat16):
                    v = value_logits(net, chunk).float()
                distill = F.binary_cross_entropy_with_logits(v, fv)
                # within (roll, hz) groups: rank arms by the paired composite
                groups: dict[tuple, list[int]] = defaultdict(list)
                for k, m in enumerate(ms):
                    if m["arm"] > 0 and m["comp"] is not None:
                        groups[(m["roll"], m["hz"])].append(k)
                rls, ws = [], []
                for ks in groups.values():
                    if len(ks) < 2:
                        continue
                    ks_t = torch.tensor(ks, device=device)
                    rl = rank_loss(
                        v[ks_t],
                        torch.tensor(
                            [ms[k]["comp"] for k in ks], device=device, dtype=torch.float32
                        ),
                        PAIR_GATE_COMP,
                        COMP_SCALE,
                    )
                    if rl is not None:
                        rls.append(rl)
                        ws.append(len(ks))
                rank = sum(r * w for r, w in zip(rls, ws)) / sum(ws) if rls else None
                loss = args.w_leaf_fv * distill + (
                    args.w_leaf_rank * rank if rank is not None else 0.0
                )
                acc["leaf_distill"].append(float(distill))
                if rank is not None:
                    acc["leaf_rank"].append(float(rank))
            else:
                chunk = _to(collate([outcome["examples"][j] for j in sel]), device)
                with torch.autocast(device, dtype=torch.bfloat16):
                    so = net(chunk)
                    with torch.no_grad():
                        tl = teacher(chunk)["policy_logits"].float()
                sl = so["policy_logits"].float()
                lp_s, lp_t = F.log_softmax(sl, -1), F.log_softmax(tl, -1)
                kl = (lp_t.exp() * (lp_t - lp_s)).masked_fill(~chunk["cand_mask"], 0).sum(-1).mean()
                vb = F.binary_cross_entropy_with_logits(
                    so["value_logit"].float(), chunk["won"].float()
                )
                loss = args.w_outcome * vb + args.w_kl * kl
                acc["out_bce"].append(float(vb))
                acc["out_kl"].append(float(kl))
            opt.zero_grad(set_to_none=True)
            loss.backward()
            if args.clip:
                torch.nn.utils.clip_grad_norm_(
                    [p for p in net.parameters() if p.requires_grad], args.clip
                )
            opt.step()
        im = inner_metrics()
        s_in = im["state_inner"] if im["state_inner"] == im["state_inner"] else 0.0
        score = s_in if args.stop == "state" else s_in + (im["oneply_inner"] or 0.0)

        row = {
            "epoch": epoch,
            "steps": len(steps),
            "wall_min": round((time.time() - t0) / 60, 1),
            **{k: round(float(np.nanmean(v)), 4) for k, v in acc.items()},
            **im,
            "score": round(score, 4),
        }
        log.write(json.dumps(row) + "\n")
        log.flush()
        print(f"[fit {tag}] {row}", flush=True)
        if score > best_score:
            best_score, patience = score, 0
            best_state = {k: v.detach().clone().cpu() for k, v in net.state_dict().items()}
        else:
            patience += 1
            if patience >= args.patience:
                break
    if best_state is not None:
        net.load_state_dict(best_state)

    # ---- reads on the restored best
    res = {
        "tag": tag,
        "fold": None if args.build else args.fold,
        "unfreeze": args.unfreeze,
        "lr": args.lr,
        "stop": args.stop,
        "trainable_params": n_train_p,
        "epochs": epoch,
        "best_inner_score": round(best_score, 4),
        "day_zero_inner": base,
        "wall_min": round((time.time() - t0) / 60, 1),
    }
    res["state_holdout_spearman"] = round(
        spearman(scores(net, state["examples"], s_idx[s_te], device, args.eval_batch), s_y[s_te]), 4
    )
    res["state_holdout_n"] = int(len(s_te))
    if w_test:
        cells = oneply_cells(
            leaf_values(net, leaf, set(w_test), device, args.eval_batch), W, w_test
        )
        res["oneply_test"] = {k: summarize_cell(c) for k, c in cells.items()}
        res["oneply_test_rhos"] = {k: c["rhos"] for k, c in cells.items()}
        res["oneply_test_top1"] = {k: c["top1"] for k, c in cells.items()}
    res["drift_held"] = drift_read(net, teacher, outcome, o_te, device, args.eval_batch)
    (out_dir / f"result-{tag}.json").write_text(json.dumps(res, indent=1) + "\n")
    print(
        f"[fit {tag}] state holdout {res['state_holdout_spearman']} | one-ply test {res.get('oneply_test', {}).get(HEADLINE)} | drift {res['drift_held']}",
        flush=True,
    )

    if args.build:
        ck_out = REPO / args.ckpt_out
        ck_out.mkdir(parents=True, exist_ok=True)
        config = {
            **ck["config"],
            "value_pretrain": {
                "mode": "m12-build1",
                "base_ckpt": CKPT,
                "base_step": ck.get("step"),
                "unfreeze": args.unfreeze,
                "lr": args.lr,
                "families": {"state": LABELSET, "leaf": CL2_READ, "outcome": list(OUTCOME_STORES)},
                "weights": {
                    "state_bce": args.w_state_bce,
                    "leaf_fv": args.w_leaf_fv,
                    "leaf_rank": args.w_leaf_rank,
                    "outcome": args.w_outcome,
                    "kl": args.w_kl,
                },
                "state_holdout_spearman": res["state_holdout_spearman"],
                "drift_held": res["drift_held"],
                "created": _dt.date.today().isoformat(),
                "note": "day-zero POLICY checkpoint — policy heads kept by a KL anchor to iter-019; the masked value head is the Build 1 asset",
            },
        }
        torch.save(
            {"step": ck.get("step"), "model": net.state_dict(), "config": config},
            ck_out / "last.pt",
        )
        print(f"[fit build] -> {ck_out}/last.pt", flush=True)


# ------------------------------------------------------------- read


# ------------------------------------------------------------- eval (any checkpoint)


def _p(x: str) -> Path:
    q = Path(x)
    return q if q.is_absolute() else REPO / q


def load_net_from(ckpt: str, device: str):
    """`load_net` for an arbitrary checkpoint (the state-ranking eval); the
    ability table is set from the checkpoint's own config when it names one
    (the value path reads zeros for every -1 key either way)."""
    import torch

    from anvil.training.dataset import default_methods
    from anvil.training.train import build_net

    ck = torch.load(_p(ckpt), map_location=device, weights_only=False)
    cfg = ck["config"]
    net = build_net(
        cfg["embed"], cfg["pool_manifest"], len(default_methods()), n_sa=cfg.get("sa_vocab_size", 0)
    ).to(device)
    net.load_compat(ck["model"])
    if cfg.get("abilities"):
        from anvil.policy.surfaces import AbilityCache

        net.set_ability_table(AbilityCache(_p(cfg["abilities"])).vectors)
    net.eval()
    return net, ck


def widen_globals(examples: list, n_global: int, fmt: str) -> list:
    """The bank's examples were featurized in an older globals layout (the
    base columns + the fmt one-hot; a newer bank carries the format scalars
    too). Re-lay them onto the net's layout through the
    encoder's column map (transform.widen_globals_columns): saved columns
    keep their meaning, newer one-hot columns read zero, and the format
    scalars — when the bank predates them — are filled with the vocab's row
    for the bank's format, exactly what the loader emits for these records
    today. A checkpoint that has TRAINED those columns is read at its own
    inputs; an older one is zero-padded there by load_compat and reads the
    same either way. Loud on a width no era produced."""
    import torch

    from anvil.encoder.transform import (
        FORMAT_SCALARS,
        N_FORMAT_ONEHOT,
        Vocab,
        globals_layout,
        widen_globals_columns,
    )

    have = int(examples[0]["globals"].shape[0])
    if have == n_global:
        return examples
    if have > n_global:
        raise ValueError(f"bank globals {have} wider than the net's {n_global}")
    base, _n_fmt, has_scalars = globals_layout(have)
    cols = widen_globals_columns(have)
    sc0 = base + N_FORMAT_ONEHOT
    if sc0 + len(FORMAT_SCALARS) != n_global:
        raise ValueError(f"net globals {n_global} != today's layout {sc0 + len(FORMAT_SCALARS)}")
    tail = torch.tensor(Vocab().format_scalars(fmt), dtype=examples[0]["globals"].dtype)

    def widen(g):
        out = g.new_zeros(n_global)
        out[cols] = g
        if not has_scalars:
            out[sc0:] = tail
        return out

    return [{**e, "globals": widen(e["globals"])} for e in examples]


CONTESTED_LO, CONTESTED_HI = 0.2, 0.8  # the contested split's open interval on the rollout winrate


def eval_split_rows(meta: list, split: str, train_sample: int = 2000, seed: int = 0) -> np.ndarray:
    """ADR-0124: the bank rows a state-ranking eval scores. `holdout` = the
    frozen holdout (the audit's row, ADR-0118); `all` = every row; `train` = a
    FIXED seeded sample of the anchor's training rows (the non-holdout rows the
    anchor draws from) — the memorization meter's other side: read beside the
    holdout, a growing train − holdout gap is the anchor memorizing its bank
    (measured at 3.9 passes per iteration: all-rows 0.84 vs holdout 0.33). `contested` =
    the holdout rows whose rollout winrate lies strictly inside (0.2, 0.8): the
    states still in play. On the run-distribution bank 44% of the labels are
    exactly 0 or 1 and carry the pooled 0.76; the contested rows read 0.31 under
    every head (ADR-0124), so they are the row that can separate
    heads."""
    ho = np.array([bool(m["holdout"]) for m in meta])
    if split == "all":
        return np.arange(len(meta))
    if split == "holdout":
        return np.where(ho)[0]
    if split == "train":
        tr = np.where(~ho)[0]
        if train_sample and len(tr) > train_sample:
            tr = np.sort(np.random.default_rng(seed).choice(tr, train_sample, replace=False))
        return tr
    if split == "contested":
        wr = np.array([float(m["wr"]) for m in meta])
        return np.where(ho & (wr > CONTESTED_LO) & (wr < CONTESTED_HI))[0]
    raise ValueError(f"--split {split!r}: holdout | all | train | contested")


def eval_ckpts(args: argparse.Namespace) -> None:
    """The state-ranking read on any checkpoint: the frozen holdout of the
    state benchmark (1,197 rows — ADR-0103's cell, reference 0.27–0.48, the
    Build 1 build 0.392) scored by the checkpoint's value head. It is a
    per-arm column of a comparison and a long run's mid-run plateau tripline.
    CPU by default: a GPU eval beside a running
    fleet trips the yield and eats an arm's box time."""
    import torch

    out_dir = _p(args.out)
    state = torch.load(out_dir / "bank-state.pt", weights_only=False)
    sm = state["meta"]
    splits = [x.strip() for x in str(args.split).split(",") if x.strip()]
    s_te_of = {x: eval_split_rows(sm, x, getattr(args, "train_sample", 2000), args.seed) for x in splits}
    s_idx = np.array([m["idx"] for m in sm])
    s_y = np.array([m["wr"] for m in sm], dtype=np.float32)
    rng = np.random.default_rng(args.seed)
    rows = []
    swap_state = None
    if getattr(args, "swap_head", None):
        # ADR-0118 (the head-swap read): score the checkpoint's
        # TRUNK under another checkpoint's value-head tensors — unchanged
        # Spearman = the drift lives in the representation, not the head
        swap_state = {
            k: v for k, v in torch.load(_p(args.swap_head), map_location=args.device, weights_only=False)["model"].items()
            if k.startswith("value_head.")
        }
        if not swap_state:
            raise ValueError(f"--swap-head {args.swap_head}: no value_head.* tensors")
    for ck_path in args.ckpt:
        net, ck = load_net_from(ck_path, args.device)
        if swap_state:
            missing, unexpected = net.load_state_dict(swap_state, strict=False)
            if unexpected:
                raise ValueError(f"--swap-head: unexpected {list(unexpected)}")
            net.eval()
        exs = widen_globals(state["examples"], net.assemble.n_global, args.fmt)
        for split in splits:
            t0 = time.time()
            s_te = s_te_of[split]
            sc = scores(net, exs, s_idx[s_te], args.device, args.eval_batch)
            y = s_y[s_te]
            rho = spearman(sc, y)
            boots = [
                spearman(sc[b], y[b])
                for b in (rng.integers(0, len(y), len(y)) for _ in range(args.boot))
            ]
            row = {
                "ckpt": ck_path,
                "split": split,
                "n": int(len(y)),
                "spearman": round(rho, 4),
                "se_boot": round(float(np.std(boots)), 4),
                "iteration": ck.get("iteration"),
                **({"swap_head": args.swap_head} if swap_state else {}),
                "device": args.device,
                "wall_s": round(time.time() - t0, 1),
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            rows.append(row)
            print(
                f"[eval] {ck_path} [{split}]: state-ranking {row['spearman']} ± {row['se_boot']} "
                f"(n {row['n']}, {row['wall_s']}s)",
                flush=True,
            )
            if args.write:
                with _p(args.write).open("a") as f:
                    f.write(json.dumps(row) + "\n")
        del net
    print("\n| ckpt | split | state-ranking ρ | boot SE | n |\n|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['ckpt']} | {r['split']} | {r['spearman']} | {r['se_boot']} | {r['n']} |")


def read(args: argparse.Namespace) -> None:
    out_dir = REPO / args.out
    folds = sorted(out_dir.glob("result-fold*.json"))
    build = out_dir / "result-build.json"
    pooled: dict[str, dict] = defaultdict(
        lambda: {"rhos": [], "top1": [], "n_lt3": 0, "n_const": 0}
    )
    per_fold = []
    for f in folds:
        r = json.loads(f.read_text())
        per_fold.append(
            {
                "fold": r["fold"],
                "state_holdout": r["state_holdout_spearman"],
                "oneply": r["oneply_test"][HEADLINE].get("spearman_mean"),
                "epochs": r["epochs"],
                "drift": r["drift_held"],
            }
        )
        for k, rhos in r["oneply_test_rhos"].items():
            pooled[k]["rhos"] += rhos
            pooled[k]["top1"] += r["oneply_test_top1"][k]
            pooled[k]["n_lt3"] += r["oneply_test"][k].get("n_lt3", 0)
            pooled[k]["n_const"] += r["oneply_test"][k].get("n_const", 0)
    cells = {k: summarize_cell(c) for k, c in pooled.items()}
    one = cells.get(HEADLINE, {}).get("spearman_mean")
    state_ho = None
    drift = None
    if build.exists():
        b = json.loads(build.read_text())
        state_ho, drift = b["state_holdout_spearman"], b["drift_held"]
    elif per_fold:
        state_ho = round(sum(x["state_holdout"] for x in per_fold) / len(per_fold), 4)
    go = (one is not None and one >= BARS["oneply_go"]) or (
        state_ho is not None and state_ho >= BARS["state_go"]
    )
    kill = (one is None or one < BARS["kill"]) and (state_ho is None or state_ho < BARS["kill"])
    verdict = "GO" if go else ("KILL" if kill else "IN-BAND")
    res = {
        "bars": BARS,
        "verdict": verdict,
        "oneply_crossfit": cells,
        "state_holdout_spearman": state_ho,
        "drift_held": drift,
        "folds": per_fold,
        "reference": {"oneply_masked_eot_k1": 0.277, "state_ranking_prior": "0.27-0.48"},
    }
    (out_dir / "build1-read.json").write_text(json.dumps(res, indent=1) + "\n")
    lines = [
        f"# M12 Build 1 read — {out_dir.name}",
        "",
        f"**Verdict: {verdict}** (GO one-ply ≥ {BARS['oneply_go']} and/or state-ranking ≥ {BARS['state_go']}; KILL if neither clears {BARS['kill']})",
        "",
        f"- one-ply masked/eot/K=1 vs comp8, cross-fit over {len(folds)} folds: **{one}** ± {cells.get(HEADLINE, {}).get('spearman_se')} (n {cells.get(HEADLINE, {}).get('n')}; reference 0.277 ± 0.022)",
        f"- state-ranking frozen-holdout Spearman: **{state_ho}** (reference 0.27–0.48; rank-critic-c2v3 standalone 0.483)",
        f"- policy drift on held-out windows: {drift}",
        "",
        "| cell | n | Spearman mean ± se | median | top-1 |",
        "|---|---|---|---|---|",
    ]
    for k, c in cells.items():
        lines.append(
            f"| {k} | {c.get('n')} | {c.get('spearman_mean')} ± {c.get('spearman_se')} | {c.get('spearman_median')} | {c.get('top1')} |"
        )
    lines += [
        "",
        "| fold | state holdout | one-ply test | epochs | KL mean | argmax agree |",
        "|---|---|---|---|---|---|",
    ]
    for x in per_fold:
        lines.append(
            f"| {x['fold']} | {x['state_holdout']} | {x['oneply']} | {x['epochs']} | {x['drift']['kl_mean']} | {x['drift']['argmax_agree']} |"
        )
    (out_dir / "build1-read.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


# ------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("bank")
    p.add_argument("--out", required=True)
    p.add_argument("--families", default="state,leaf,outcome")
    p.add_argument("--outcome-per-store", type=int, default=24000)
    p.add_argument("--outcome-keep", type=float, default=1 / 6)
    p.add_argument("--seed", type=int, default=20260906)
    p.add_argument("--smoke", type=int, default=None, help="cap rows/windows per family")
    p.set_defaults(fn=bank)
    p = sub.add_parser("bank-run", help="the run-distribution holdout bank (ADR-0124): "
                                        "a frozen, all-holdout state bank from rollout-label stores")
    p.add_argument("--out", required=True, help="the bank dir (bank-state.pt + manifest.json)")
    p.add_argument("--stores", nargs="+", required=True,
                   help="rollout-label stores (globs; ingested --rollout-k runs carrying labels.jsonl)")
    p.add_argument("--n", type=int, default=2000, help="rows to draw (stratum-balanced by turn x phase)")
    p.add_argument("--seed", type=int, default=20261102)
    p.add_argument("--label-ckpt", required=True,
                   help="the checkpoint that SERVED the labelling run (provenance; the labels depend on it)")
    p.add_argument("--featurize-ckpt", default=CKPT,
                   help="the checkpoint whose embed table featurizes the windows (the Build 1 bank's default)")
    p.add_argument("--device", default="cpu")
    p.add_argument("--min-n", type=int, default=1, help="skip fork points with fewer scored completions")
    p.add_argument("--full-vis", action="store_true",
                   help="featurize on full-visibility windows: the bank a critic is read on (never a policy input)")
    p.set_defaults(fn=bank_run)
    p = sub.add_parser("fit")
    p.add_argument("--out", required=True)
    p.add_argument("--fold", type=int, default=None)
    p.add_argument(
        "--build", action="store_true", help="train on every window; save the day-zero ckpt"
    )
    p.add_argument("--ckpt-out", default="data/training/m12-build1")
    p.add_argument("--unfreeze", default="4", help="top-N trunk layers, or 'all'")
    p.add_argument("--lr", type=float, default=3e-5)
    p.add_argument("--batch", type=int, default=192)
    p.add_argument("--out-batch", type=int, default=96)
    p.add_argument("--leaf-cap", type=int, default=288)
    p.add_argument("--eval-batch", type=int, default=256)
    p.add_argument("--max-epochs", type=int, default=30)
    p.add_argument("--patience", type=int, default=5)
    p.add_argument(
        "--stop",
        default="both",
        choices=("both", "state"),
        help="early-stop signal: state inner-val + inner one-ply (default) or state inner-val only",
    )
    p.add_argument("--clip", type=float, default=1.0)
    p.add_argument("--w-state-bce", type=float, default=0.05)
    p.add_argument("--w-leaf-fv", type=float, default=1.0)
    p.add_argument("--w-leaf-rank", type=float, default=1.0)
    p.add_argument("--w-outcome", type=float, default=0.5)
    p.add_argument("--w-kl", type=float, default=2.0)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--smoke", action="store_true")
    p.set_defaults(fn=fit)
    p = sub.add_parser("read")
    p.add_argument("--out", required=True)
    p.set_defaults(fn=read)
    p = sub.add_parser("eval", help="the state-ranking read on arbitrary checkpoints (frozen holdout)")
    p.add_argument("--out", default="data/runs/m12-build1", help="the bank dir (bank-state.pt)")
    p.add_argument("--ckpt", action="append", required=True, help="repeatable")
    p.add_argument("--device", default="cpu")
    p.add_argument("--eval-batch", type=int, default=64)
    p.add_argument("--fmt", default="Commander", help="the bank's format (its format scalars)")
    p.add_argument("--split", default="holdout",
                   help="csv of holdout | all | train | contested (one row per split; contested = holdout rows with "
                        "rollout winrate in (0.2, 0.8); train = a fixed seeded sample of "
                        "--train-sample non-holdout rows — ADR-0124's memorization meter beside the holdout)")
    p.add_argument("--train-sample", type=int, default=2000,
                   help="rows in the train split's fixed sample (0 = every training row)")
    p.add_argument("--boot", type=int, default=500, help="bootstrap resamples for the SE")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--write", default=None, help="append one JSON row per checkpoint")
    p.add_argument("--swap-head", default=None, metavar="CKPT",
                   help="score each --ckpt's trunk under THIS checkpoint's value_head.* tensors "
                        "(the ADR-0118 head-swap read: unchanged rho = the drift is the trunk's)")
    p.set_defaults(fn=eval_ckpts)
    args = ap.parse_args()
    if args.cmd == "fit" and not args.build and args.fold is None:
        ap.error("fit needs --fold K or --build")
    args.fn(args)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------- the anchor


def trunk_grad_norm(term, params: list) -> float:
    """L2 norm of d(term)/d(params) without touching .grad (retain_graph so
    the step's own backward follows). Parameters the term never reaches count
    zero. The ADR-0118 addendum's per-term row: which loss moves the trunk."""
    import torch

    if term is None or not params:
        return 0.0
    gs = torch.autograd.grad(term, params, retain_graph=True, allow_unused=True)
    tot = sum((g.float() ** 2).sum() for g in gs if g is not None)
    return float(torch.sqrt(tot)) if isinstance(tot, torch.Tensor) else 0.0


class ValueAnchor:
    """ADR-0118 item 3 / ADR-0119 step 1: the value anchor for the RL loop —
    the Build 1 fit's replay terms on the banked rollout truth, one mini-batch
    per optimizer step, so the head that serves as the search's leaf stays on
    rollout truth while V-trace trains it (the loop's own value term has no
    anchor: unanchored, the trunk under the head drifts four SE in 16
    iterations). State rows: RankNet on rollout win-rate pairs
    (PAIR_GATE_WR) + w_state_bce * BCE, on the NON-holdout rows — the frozen
    holdout stays the audit's (`eval`, the per-iteration Spearman). Leaf rows:
    one window's leaves per step, the full-vis critic's fv as a BCE target +
    the composite ranking within (roll, hz) groups, as the build fit. The
    banks' older globals layout widens to the net's (`widen_globals`)."""

    def __init__(self, bank_dir: str, families: str, n_global: int, device: str, seed: int,
                 batch: int = 96, leaf_cap: int = 96, fmt: str = "Commander",
                 w_state_bce: float = 0.05, w_leaf_fv: float = 1.0, w_leaf_rank: float = 1.0):
        import torch

        self.device, self.batch, self.leaf_cap = device, batch, leaf_cap
        self.w_state_bce, self.w_leaf_fv, self.w_leaf_rank = w_state_bce, w_leaf_fv, w_leaf_rank
        self.rng = np.random.default_rng(seed)
        fams = {f.strip() for f in families.split(",") if f.strip()}
        bank = _p(bank_dir)
        self.s_ex = self.l_ex = None
        if "state" in fams:
            st = torch.load(bank / "bank-state.pt", weights_only=False)
            sm = st["meta"]
            keep = np.where([not m["holdout"] for m in sm])[0]
            self.s_ex = widen_globals(st["examples"], n_global, fmt)
            self.s_idx = np.array([m["idx"] for m in sm])[keep]
            self.s_y = np.array([m["wr"] for m in sm], dtype=np.float32)[keep]
        if "leaf" in fams and leaf_cap:
            lf = torch.load(bank / "bank-leaf.pt", weights_only=False)
            self.l_ex = widen_globals(lf["examples"], n_global, fmt)
            self.l_meta = lf["meta"]
            self.leaves_of: dict[int, list[int]] = defaultdict(list)
            for i, m in enumerate(self.l_meta):
                self.leaves_of[m["wi"]].append(i)
            self.windows = [wi for wi, li in self.leaves_of.items() if len(li) >= 4]
        if self.s_ex is None and self.l_ex is None:
            raise ValueError(f"--value-anchor {bank_dir}: no families in {families!r}")

    def describe(self) -> str:
        parts = []
        if self.s_ex is not None:
            parts.append(f"state {len(self.s_idx)} rows (holdout excluded), batch {self.batch}")
        if self.l_ex is not None:
            parts.append(f"leaf {len(self.windows)} windows, cap {self.leaf_cap}")
        return "; ".join(parts)

    def loss(self, net, amp=None):
        """One anchor mini-batch -> (loss tensor or None, {name: float})."""
        import torch
        import torch.nn.functional as F

        from anvil.training.dataset import collate

        amp = amp if amp is not None else contextlib.nullcontext()
        parts: dict[str, float] = {}
        total = None
        if self.s_ex is not None:
            sel = self.rng.choice(len(self.s_idx), min(self.batch, len(self.s_idx)), replace=False)
            chunk = _to(collate([self.s_ex[j] for j in self.s_idx[sel]]), self.device)
            y = torch.tensor(self.s_y[sel], device=self.device)
            with amp:
                v = value_logits(net, chunk).float()
            rl = rank_loss(v, y, PAIR_GATE_WR, None)
            bce = F.binary_cross_entropy_with_logits(v, y)
            st = (rl if rl is not None else 0.0) + self.w_state_bce * bce
            parts["anchor_state"] = float(st)
            total = st
        if self.l_ex is not None:
            wi = self.windows[int(self.rng.integers(len(self.windows)))]
            li = self.leaves_of[wi]
            if len(li) > self.leaf_cap:
                li = [int(x) for x in self.rng.choice(li, self.leaf_cap, replace=False)]
            chunk = _to(collate([self.l_ex[j] for j in li]), self.device)
            ms = [self.l_meta[j] for j in li]
            fv = torch.tensor([m["fv"] for m in ms], device=self.device, dtype=torch.float32)
            with amp:
                v = value_logits(net, chunk).float()
            distill = F.binary_cross_entropy_with_logits(v, fv)
            groups: dict[tuple, list[int]] = defaultdict(list)
            for k, m in enumerate(ms):
                if m["arm"] > 0 and m["comp"] is not None:
                    groups[(m["roll"], m["hz"])].append(k)
            rls, ws = [], []
            for ks in groups.values():
                if len(ks) < 2:
                    continue
                ks_t = torch.tensor(ks, device=self.device)
                rl = rank_loss(
                    v[ks_t],
                    torch.tensor([ms[k]["comp"] for k in ks], device=self.device, dtype=torch.float32),
                    PAIR_GATE_COMP, COMP_SCALE,
                )
                if rl is not None:
                    rls.append(rl)
                    ws.append(len(ks))
            rank = sum(r * w for r, w in zip(rls, ws)) / sum(ws) if rls else None
            lf = self.w_leaf_fv * distill + (self.w_leaf_rank * rank if rank is not None else 0.0)
            parts["anchor_leaf"] = float(lf)
            total = lf if total is None else total + lf
        return total, parts
