"""Value-head-only fine-tune on corrected outcome labels (M2 D4).

Why it exists: the obs end-record's winner field is derived from the
post-elimination live player list in the fork — ~always 0, wrong for
~50% of games — so a value head trained on it learns seat noise (measured
against TRUE outcomes: AUC 0.506 = chance). The loader joins the true
winner from games.jsonl (TrajectoryStore.winner_seat).

This script is the cheap re-baseline: load a checkpoint, freeze everything
except the value-head MLP, train on corrected labels. Because only
value_head changes, the policy/target/X heads — the RL init — are untouched
by construction; the result measures how much outcome signal the (policy-
trained) trunk already carries. The full-visibility asymmetric critic (D4
proper) is the next rung; this number is its lower baseline.

  uv run python -m anvil.training.finetune_value \\
      --ckpt data/training/d2-sa/last.pt --out data/training/d4-valuefix

M2 D4 second rung — the full-visibility asymmetric critic (design §4):
`--full-vis --trainable all` trains the whole net as a critic tower on
full-visibility windows (opponent hands visible; the info-set gate bypassed
— critic instrument only, never a policy input). Init from the BC
checkpoint (warm board-reading trunk); the resulting checkpoint is a CRITIC,
its policy heads are off-distribution garbage — never serve from it.

  uv run python -m anvil.training.finetune_value \\
      --ckpt data/training/d2-sa/last.pt --full-vis --trainable all \\
      --lr 1e-4 --steps 100000 --out data/training/d4-critic-fullvis

ADR-0125 layer 2 — the era's critic. A loop's stores number their games from
overlapping seed streams, so `--store` (one corpus) cannot join them;
`--store-glob` reads any set of stores through `critic_data.StoreSetWindows`
(a hash split by store and game, a fraction of each game's windows, a shuffle
buffer). `--bank` names rollout-truth banks (`value_pretrain bank-run
--full-vis` for a critic) whose holdout and contested Spearman are logged at
every eval, so the run reads against truth and not against its own outcomes.

  uv run python -m anvil.training.finetune_value \
      --ckpt data/training/big-run/iter-405/train/last.pt --full-vis --trainable all \
      --store-glob 'data/trajectories/m13-nosearch-i*' --keep 0.15 --shuffle-buffer 4096 \
      --bank data/runs/run-holdout-seg4-fv --lr 1e-4 --steps 60000 --out data/training/m13-critic

A multi-step target (with --store-glob). The outcome alone never constrains V(s_t+1) - V(s_t): a critic
trained on it is calibrated and still moves from one window to the next, which biases a bootstrapped
advantage. `--td-weight W` mixes the outcome with a truncated lambda-return over the same seat's next
`--td-horizon` windows, valued without gradient by a target network (an exponential moving average of
the trainable parameters, `--td-ema`); the loss stays cross-entropy against the mixed target.
`--cap-as-loss` keeps the games that ended without a winner as a loss for both seats, the policy
trainer's reward. Every eval logs the value's mean one-step change on the validation windows.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from anvil.torch.utils import get_torch_device
from anvil.training.critic_data import split_successors
from anvil.training.dataset import PriorityWindows, collate, default_methods
from anvil.training.train import build_net
from anvil.training.vram import park_for_cotenant


def _auc(scores: np.ndarray, labels: np.ndarray) -> float:
    pos = labels == 1
    n1, n0 = int(pos.sum()), int((~pos).sum())
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = np.empty(len(scores))
    r[np.argsort(scores, kind="stable")] = np.arange(1, len(scores) + 1)
    return float((r[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


VALUE_PATH = ("cards.", "assemble.", "trunk.", "value_head.")


def value_logit(net, batch: dict):
    """The value logit of a batch. A net marked `value_path_only` (--trainable value_path) runs only the
    modules the value reads (cards, the assembler with its stack rows, the trunk, the value head) and
    skips the policy, target, combat and surface decoders; main() checks the two agree at start."""
    if not getattr(net, "value_path_only", False):
        return net(batch)["value_logit"]
    net._fill_stack(batch)
    tokens, pad = net.assemble(net.cards(batch["ent_emb"]), batch)
    return net.value_head(net.trunk(tokens, src_key_padding_mask=pad)[:, 0]).squeeze(-1)


def midrank_spearman(a, b) -> float:
    """Spearman with tied values given their average rank. Rollout winrates at K = 8 take nine values, and
    `value_pretrain.spearman` ranks ties in array order: it reads the seg-4 bank about 0.015 low and moves
    with the rows' order."""
    from scipy.stats import rankdata

    ra, rb = rankdata(np.asarray(a, dtype=float)), rankdata(np.asarray(b, dtype=float))
    ra, rb = ra - ra.mean(), rb - rb.mean()
    den = math.sqrt(float((ra**2).sum() * (rb**2).sum()))
    return float((ra * rb).sum() / den) if den > 0 else float("nan")


def game_groups(games: list[str]) -> list[np.ndarray]:
    by: dict[str, list[int]] = {}
    for i, g in enumerate(games):
        by.setdefault(g, []).append(i)
    return [np.array(v) for v in by.values()]


def _train_batch(net, batch: dict, device: str, denom: int) -> float:
    """Forward+backward one training batch; returns the mean loss value.

    VRAM elasticity: on CUDA OOM the batch is split in half
    along the batch dim and gradient-ACCUMULATED — each half contributes
    its sum-loss / denom, so the accumulated gradient equals the whole
    batch's mean-BCE gradient and the effective batch size (a training
    hyperparameter, unlike rl.py's seg) is preserved exactly."""
    b = next(iter(batch.values())).shape[0]
    try:
        with torch.autocast(device, dtype=torch.bfloat16):
            vl = value_logit(net, batch)
            m = batch["has_outcome"].bool()
            if not m.any():
                return 0.0
            # `td_target` (--td-weight) is a soft target in [0, 1] the training loop computed; without
            # it the target is the game's outcome
            target = batch["td_target"][m] if "td_target" in batch else batch["won"][m].float()
            loss = (
                torch.nn.functional.binary_cross_entropy_with_logits(
                    vl[m], target, reduction="sum"
                )
                / denom
            )
        loss.backward()
        return float(loss.detach())
    except torch.cuda.OutOfMemoryError:
        if b < 2:
            # scale-to-zero: at b=1 the fixed footprint
            # dominates — nothing left to split. Park ONLY for genuine
            # cotenant scarcity; a floor OOM
            # with VRAM free re-raises (fragmentation/bug — not parkable)
            if park_for_cotenant("critic finetune"):
                return _train_batch(net, batch, device, denom)
            raise
        torch.cuda.empty_cache()
        print(f"[vfix] OOM at batch {b} -> gradient-accumulating halves")
        h = b // 2
        return _train_batch(
            net, {k: v[:h] for k, v in batch.items()}, device, denom
        ) + _train_batch(net, {k: v[h:] for k, v in batch.items()}, device, denom)


@torch.no_grad()
def value_probs(net, batch: dict, device: str, what: str = "critic eval", chunk: int = 0) -> torch.Tensor:
    """The value probability of every row of a batch, without gradient, with the same OOM elasticity
    as _train_batch — a forward without gradient carries no hyperparameter semantics, so splitting is
    free; at b=1 park for the cotenant (scale-to-zero). `chunk` above 0 runs the rows that many at a
    time: a batch of successors is K times the training batch."""
    b = next(iter(batch.values())).shape[0]
    if 0 < chunk < b:
        return torch.cat([
            value_probs(net, {k: v[i:i + chunk] for k, v in batch.items()}, device, what)
            for i in range(0, b, chunk)
        ])
    try:
        with torch.autocast(device, dtype=torch.bfloat16):
            vl = value_logit(net, batch)
        return torch.sigmoid(vl.float())
    except torch.cuda.OutOfMemoryError:
        torch.cuda.empty_cache()
        if b < 2:
            if park_for_cotenant(what):
                return value_probs(net, batch, device, what)
            raise
        print(f"[vfix] {what}: OOM at batch {b} -> halves")
        h = b // 2
        return torch.cat([
            value_probs(net, {k: v[:h] for k, v in batch.items()}, device, what),
            value_probs(net, {k: v[h:] for k, v in batch.items()}, device, what),
        ])


def lambda_return(v: torch.Tensor, lam: float) -> torch.Tensor:
    """The truncated lambda-return of each row of `v` (B, K): `v[:, n-1]` is the value n windows on,
    already the game's outcome wherever the seat's game has ended by then.

        G = (1 - lam) * sum_{n=1..K-1} lam^(n-1) v_n + lam^(K-1) v_K

    The weights sum to 1; K = 1 is the one-step target and lam = 1 the K-step one."""
    k = v.shape[1]
    w = torch.tensor([(1.0 - lam) * lam ** n for n in range(k - 1)] + [lam ** (k - 1)], dtype=v.dtype, device=v.device)
    return v @ w


def successor_values(p_succ: torch.Tensor | None, succ_n: torch.Tensor, outcome: torch.Tensor, k: int) -> torch.Tensor:
    """(B, K) values of each window's K following windows: its successors' values in order
    (`collate_successors`' row order, `succ_n` of them a window), then the game's outcome for every
    index past the seat's last window."""
    v = outcome.float().unsqueeze(1).repeat(1, k)
    if p_succ is not None and p_succ.numel():
        rows = torch.repeat_interleave(torch.arange(succ_n.shape[0], device=succ_n.device), succ_n)
        first = torch.cumsum(succ_n, 0) - succ_n
        cols = torch.arange(rows.shape[0], device=succ_n.device) - first[rows]
        v[rows, cols] = p_succ.to(v.dtype)
    return v


@torch.no_grad()
def td_target(target_net, batch: dict, succ: dict, succ_n: torch.Tensor, device: str,
              weight: float, lam: float, k: int) -> torch.Tensor:
    """(1 - weight) * outcome + weight * G: G is the truncated lambda-return over the seat's next k
    windows, valued by the target network (no gradient reaches either network through it)."""
    won = batch["won"].float()
    p_succ = value_probs(target_net, succ, device, "critic td target", chunk=won.shape[0]) if succ else None
    g = lambda_return(successor_values(p_succ, succ_n, won, k), lam)
    return (1.0 - weight) * won + weight * g


@torch.no_grad()
def ema_update(target_net, net, decay: float) -> None:
    """target <- decay * target + (1 - decay) * online, over the online network's trainable parameters
    (every other parameter is the starting checkpoint's in both)."""
    for pt, p in zip(target_net.parameters(), net.parameters()):
        if p.requires_grad:
            pt.mul_(decay).add_(p.detach(), alpha=1.0 - decay)


def _value_stats(p: np.ndarray, y: np.ndarray) -> dict:
    eps = 1e-7
    pc = np.clip(p, eps, 1 - eps)
    return {
        "value_bce": float(-(y * np.log(pc) + (1 - y) * np.log(1 - pc)).mean()),
        "value_auc": _auc(p, y),
        "n_value": int(len(y)),
        "pred_std": float(p.std()),
    }


@torch.no_grad()
def eval_value(net, loader, device: str, max_batches: int) -> dict:
    """Loss, AUC and spread of the value on the loader's windows with an outcome.

    A loader of `collate_successors` batches adds the value's one-step change over the windows that
    have a following window of their seat: `step_abs`, the mean of |V(s_t+1) - V(s_t)|, and
    `step_mean`, the mean of V(s_t+1) - V(s_t), which is near zero for a value consistent on its own
    policy's games (`n_step` windows). Examples that carry `decisive` (--cap-as-loss) add the same four
    statistics on the decisive games' windows under `decisive`."""
    net.eval()
    probs, wons, decisive, steps = [], [], [], []
    for i, batch in enumerate(loader):
        if i >= max_batches:
            break
        batch, succ, succ_n = split_successors({k: v.to(device) for k, v in batch.items()})
        p = value_probs(net, batch, device)
        m = batch["has_outcome"].bool()
        if m.any():
            probs.append(p[m].cpu().numpy())
            wons.append(batch["won"][m].cpu().numpy())
            if "decisive" in batch:
                decisive.append(batch["decisive"][m].cpu().numpy())
        if succ and succ_n is not None:
            # each window's first successor is the row at its offset
            first = (torch.cumsum(succ_n, 0) - succ_n)[succ_n > 0]
            p_next = value_probs(net, succ, device)[first]
            steps.append((p_next - p[succ_n > 0]).cpu().numpy())
    p = np.concatenate(probs)
    y = np.concatenate(wons).astype(np.float64)
    out = _value_stats(p, y)
    if decisive:
        d = np.concatenate(decisive).astype(bool)
        out["decisive"] = _value_stats(p[d], y[d])
    if steps:
        s = np.concatenate(steps)
        out.update({"step_abs": float(np.abs(s).mean()), "step_mean": float(s.mean()), "n_step": int(len(s))})
    return out


def _eval_line(ev: dict) -> str:
    line = f"bce {ev['value_bce']:.4f} auc {ev['value_auc']:.4f} pred_std {ev['pred_std']:.4f}"
    if "decisive" in ev:
        d = ev["decisive"]
        line += f" | decisive games: bce {d['value_bce']:.4f} auc {d['value_auc']:.4f} (n={d['n_value']})"
    if "step_abs" in ev:
        line += f" | one-step change: abs {ev['step_abs']:.4f} mean {ev['step_mean']:+.4f} (n={ev['n_step']})"
    return line


def bank_rows(bank_dirs: list[str], n_global: int, fmt: str = "Commander") -> list[dict]:
    """Each bank's examples (re-laid onto the net's globals), labels and split rows, loaded once."""
    from anvil.training.value_pretrain import eval_split_rows, widen_globals

    out = []
    for d in bank_dirs:
        state = torch.load(Path(d) / "bank-state.pt", weights_only=False)
        meta = state["meta"]
        out.append({
            "name": Path(d).name,
            "examples": widen_globals(state["examples"], n_global, fmt),
            "idx": np.array([m["idx"] for m in meta]),
            "wr": np.array([m["wr"] for m in meta], dtype=np.float32),
            "games": [m["game"] for m in meta],
            "splits": {sp: eval_split_rows(meta, sp) for sp in ("holdout", "contested")},
        })
    return out


def eval_banks(net, banks: list[dict], device: str, batch: int = 256, boot: int = 200, seed: int = 0) -> dict:
    """Spearman (ties at their average rank) of the value head against rollout truth on each bank's
    holdout and contested rows, with a bootstrap SE over games. Keys are `<bank>/<split>`. The bank's rows
    are scored through `value_pretrain.scores`, which does not add stack rows: right for a bank of
    empty-stack windows (every run-holdout bank), wrong for any other."""
    from anvil.training.value_pretrain import scores

    out: dict[str, dict] = {}
    for b in banks:
        for sp, rows in b["splits"].items():
            if len(rows) < 3:
                continue
            sc = scores(net, b["examples"], b["idx"][rows], device, batch)
            y = b["wr"][rows]
            rng = np.random.default_rng(seed)
            groups = game_groups([b["games"][i] for i in rows])
            boots = []
            for _ in range(boot):
                r = np.concatenate([groups[j] for j in rng.integers(0, len(groups), len(groups))])
                boots.append(midrank_spearman(sc[r], y[r]))
            out[f"{b['name']}/{sp}"] = {"spearman": round(midrank_spearman(sc, y), 4),
                                        "se_boot": round(float(np.nanstd(boots)), 4), "n": int(len(y))}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", default="data/training/d2-sa/last.pt")
    ap.add_argument("--store", default=None, help="default: the ckpt's corpus")
    ap.add_argument("--out", default=None)
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument(
        "--schedule-steps",
        type=int,
        default=0,
        help="the cosine schedule's horizon when it is longer than --steps (0 = --steps): "
        "a short arm then follows a long run's learning rate step for step",
    )
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--eval-every", type=int, default=2000)
    ap.add_argument("--eval-batches", type=int, default=100)
    ap.add_argument("--final-eval-batches", type=int, default=600)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument(
        "--full-vis",
        action="store_true",
        help="asymmetric-critic windows (design §4): all entity "
        "identities visible; critic instrument, never policy input",
    )
    ap.add_argument(
        "--trainable",
        default="value_head",
        choices=["value_head", "all", "value_path"],
        help="value_head = frozen-trunk probe; all = critic tower "
        "(policy heads in the output ckpt become garbage — never serve); value_path = critic tower "
        "training only what the value reads (cards, assembler, trunk, value head), with the other "
        "decoders neither run nor in the optimizer (still never serve: the trunk has moved under them)",
    )
    # ---- C2a critic-phase aux (ADR-0054): drilled-point wr_K(fp) value
    # targets at fork first-windows. Pass-A values in the loop come from
    # THIS critic, so drilled accuracy entering here is what reaches the
    # V-trace advantage — the M7 mechanism-of-action channel ----
    ap.add_argument(
        "--seq-labels",
        default=None,
        help="csv of forced-seq labels.jsonl paths or campaign run dirs "
        "(wr_nat = the aux BCE target wr_K(fp))",
    )
    ap.add_argument(
        "--seq-stores",
        default=None,
        help="csv of drill fork stores carrying the fork windows",
    )
    ap.add_argument(
        "--seq-every",
        type=int,
        default=10,
        help="every Nth step trains the fork-window aux batch instead of "
        "a corpus batch (ADR-0054: capped ~10%% of critic batches)",
    )
    ap.add_argument("--store-glob", nargs="+", default=None,
                    help="globs of stores read as a set keyed by (store, game): for a loop's per-iteration "
                         "stores, whose game indices overlap (ADR-0125 layer 2); replaces --store")
    ap.add_argument("--keep", type=float, default=1.0,
                    help="with --store-glob: the fraction of each game's windows trained on (more games per step)")
    ap.add_argument("--shuffle-buffer", type=int, default=4096,
                    help="with --store-glob: windows held per worker and drawn at random (0 = stream order)")
    ap.add_argument("--max-games", type=int, default=None, help="with --store-glob: a seeded subset of games (smokes)")
    ap.add_argument("--bank", nargs="*", default=[],
                    help="rollout-truth bank dirs (bank-state.pt) scored at every eval: holdout and contested Spearman")
    ap.add_argument("--val-games", type=int, default=600,
                    help="with --store-glob: validation games, a fixed seeded subset read whole at every eval")
    ap.add_argument("--val-keep", type=float, default=0.2,
                    help="with --store-glob: the fraction of each validation game's windows read (the same windows "
                         "at every eval)")
    ap.add_argument("--clip", type=float, default=1.0, help="gradient-norm clip (0 = off)")
    ap.add_argument("--td-weight", type=float, default=0.0,
                    help="with --store-glob: W in the training target (1 - W) * outcome + W * G, where G is the "
                         "truncated lambda-return over the same seat's following windows, valued by a target "
                         "network without gradient (0 = the outcome alone, and no successor is loaded)")
    ap.add_argument("--td-lambda", type=float, default=0.9, help="with --td-weight: lambda of the return")
    ap.add_argument("--td-horizon", type=int, default=8,
                    help="with --td-weight: K, the following windows the return reads; an index past the seat's "
                         "last window takes the game's outcome")
    ap.add_argument("--td-ema", type=float, default=0.999,
                    help="with --td-weight: decay of the target network, an exponential moving average of the "
                         "trainable parameters that starts at --ckpt")
    ap.add_argument("--cap-as-loss", action="store_true",
                    help="with --store-glob: keep the games that ended without a winner (the game-length cap, a "
                         "rules draw) with outcome 0 for both seats, as rl.py rewards them; evals then report "
                         "all games and decisive games")
    a = ap.parse_args()
    if bool(a.seq_labels) != bool(a.seq_stores):
        ap.error("--seq-labels and --seq-stores go together")
    if (a.td_weight > 0 or a.cap_as_loss) and not a.store_glob:
        ap.error("--td-weight and --cap-as-loss need --store-glob")
    if not 0.0 <= a.td_weight <= 1.0 or not 0.0 <= a.td_lambda <= 1.0 or not 0.0 <= a.td_ema < 1.0 or a.td_horizon < 1:
        ap.error("--td-weight and --td-lambda are in [0, 1], --td-ema in [0, 1), --td-horizon at least 1")

    torch.manual_seed(a.seed)
    device = get_torch_device()
    ck = torch.load(a.ckpt, map_location="cpu", weights_only=False)
    cfg = ck["config"]
    store = a.store or cfg["store"]
    if a.store_glob and a.store:
        ap.error("--store-glob replaces --store")
    out_dir = Path(a.out or f"data/training/valuefix-{_dt.datetime.now():%Y%m%d-%H%M%S}")
    out_dir.mkdir(parents=True, exist_ok=True)

    methods = default_methods()
    net = build_net(
        cfg["embed"], cfg["pool_manifest"], len(methods), n_sa=cfg.get("sa_vocab_size", 0)
    ).to(device)
    net.load_compat(ck["model"])
    for name, p in net.named_parameters():
        p.requires_grad = (a.trainable == "all" or name.startswith("value_head")
                           or (a.trainable == "value_path" and name.startswith(VALUE_PATH)))
    n_train = sum(p.numel() for p in net.parameters() if p.requires_grad)

    stores: list[str] = []
    collate_train = collate_val = collate
    if a.store_glob:
        from anvil.training.critic_data import StoreSetWindows, collate_successors, select_stores

        stores = select_stores(a.store_glob)
        if not stores:
            ap.error(f"--store-glob {a.store_glob}: no stores")
        train_ds = StoreSetWindows(stores, cfg["embed"], methods, split="train", seed=a.seed, full_vis=a.full_vis,
                                   keep=a.keep, buffer=a.shuffle_buffer, max_games=a.max_games, cycle=True,
                                   successors=a.td_horizon if a.td_weight > 0 else 0,
                                   no_winner_is_loss=a.cap_as_loss)
        # the validation games are a fixed seeded subset, read in a fixed order and unbuffered
        val_ds = StoreSetWindows(stores, cfg["embed"], methods, split="val", seed=a.seed, full_vis=a.full_vis,
                                 keep=a.val_keep, buffer=0, shuffle=False,
                                 max_games=min(a.val_games, a.max_games or a.val_games),
                                 successors=1, no_winner_is_loss=a.cap_as_loss)
        # a validation window carries its seat's next window, for the one-step change every eval logs
        collate_val = collate_successors
        if a.td_weight > 0:
            collate_train = collate_successors
        # the whole validation subset at every eval, so a mid-run row and the final row are the same read
        a.eval_batches = a.final_eval_batches = 10**9
        print(f"[vfix] store set: {len(stores)} stores, {len(train_ds)} train games, {len(val_ds)} val games "
              f"(keep {a.keep}, buffer {a.shuffle_buffer})", flush=True)
    else:
        train_ds = PriorityWindows(
            store, cfg["embed"], methods, split="train", seed=a.seed, full_vis=a.full_vis
        )
        val_ds = PriorityWindows(
            store, cfg["embed"], methods, split="val", shuffle_games=False, full_vis=a.full_vis
        )
    banks = bank_rows(a.bank, net.assemble.n_global) if a.bank else []
    train = DataLoader(
        train_ds,
        batch_size=a.batch,
        collate_fn=collate_train,
        num_workers=a.workers,
        drop_last=True,  # a stream's last batch can be a handful of windows; it would take a full step
        **({"persistent_workers": True, "prefetch_factor": 4} if a.workers > 0 else {}),
    )
    val = DataLoader(val_ds, batch_size=a.batch, collate_fn=collate_val, num_workers=min(4, a.workers))

    trainable = [p for p in net.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(trainable, lr=a.lr, weight_decay=0.01)

    seq_segs = None
    if a.seq_labels:
        from anvil.training.seqlabels import build_seq_batch

        sb = build_seq_batch(
            a.seq_labels.split(","),
            a.seq_stores.split(","),
            cfg["embed"],
            methods,
            seg=a.batch,
            full_vis=a.full_vis,
        )
        if sb is None:
            print("[vfix] WARNING: seq labels joined ZERO fork windows — aux OFF this run")
        else:
            seq_segs = sb["segs_fv"] if a.full_vis else sb["segs"]
            print(
                f"[vfix] C2a aux batch: {sb['n']} fork windows / {sb['n_labels']} labels "
                f"(every {a.seq_every}th step)"
            )

    def lr_at(step: int) -> float:
        if step < a.warmup:
            return a.lr * (step + 1) / a.warmup
        t = (step - a.warmup) / max(max(a.schedule_steps, a.steps) - a.warmup, 1)
        return a.lr * 0.5 * (1 + math.cos(math.pi * min(t, 1.0)))

    config = {
        **cfg,
        "value_finetune": {
            **vars(a),
            "base_step": ck.get("step"),
            "trainable_params": n_train,
            **({"n_stores": len(stores)} if a.store_glob else {}),
            "label_fix": "winner_seat join (2026-07-11)",
        },
    }
    (out_dir / "config.json").write_text(json.dumps(config, indent=1, default=str) + "\n")
    metrics = open(out_dir / "metrics.jsonl", "a")

    if a.trainable == "value_path":
        # the lean forward must be the full forward's value before anything trains on it
        net.eval()
        with torch.no_grad():
            chk = {k: v.to(device) for k, v in next(iter(val)).items() if not k.startswith("succ")}
            full = net(chk)["value_logit"].float()
            setattr(net, "value_path_only", True)  # noqa: B010 (a plain flag on a Module)
            lean = value_logit(net, chk).float()
        gap = float((full - lean).abs().max())
        if gap > 1e-4:
            raise SystemExit(f"[vfix] the value-path forward differs from the full forward by {gap:.5f} logits")
        print(f"[vfix] value-path forward checked against the full forward (max gap {gap:.1e} on {len(full)} windows)")

    base = eval_value(net, val, device, a.eval_batches)
    print(
        f"[vfix] baseline (broken-label head vs TRUE labels): "
        f"bce {base['value_bce']:.4f} auc {base['value_auc']:.4f} "
        f"(n={base['n_value']}, pred_std {base['pred_std']:.4f})"
    )
    if "decisive" in base or "step_abs" in base:
        print(f"[vfix] baseline: {_eval_line(base)}")
    base_bank = eval_banks(net, banks, device, a.batch) if banks else {}
    for k, v in base_bank.items():
        print(f"[vfix] baseline {k}: spearman {v['spearman']} ± {v['se_boot']} (n {v['n']})")
    metrics.write(json.dumps({"step": 0, "split": "val", **base, **({"bank": base_bank} if banks else {})}) + "\n")
    metrics.flush()

    target_net = None
    if a.td_weight > 0:
        import copy

        # the target network starts as the checkpoint and is never in train mode
        target_net = copy.deepcopy(net).eval()
        for p in target_net.parameters():
            p.requires_grad = False
        print(f"[vfix] td target: weight {a.td_weight}, lambda {a.td_lambda}, horizon {a.td_horizon}, "
              f"target-network decay {a.td_ema}", flush=True)

    step, t0, seen, best_bce = 0, time.time(), 0, float("inf")
    while step < a.steps:
        for batch in train:
            if step >= a.steps:
                break
            for g in opt.param_groups:
                g["lr"] = lr_at(step)
            net.train()
            # ---- C2a aux step (ADR-0054): every Nth step trains the fork
            # windows toward wr_K(fp) INSTEAD of this corpus batch ----
            if seq_segs is not None and step > 0 and step % a.seq_every == 0:
                opt.zero_grad(set_to_none=True)
                n_aux = sum(next(iter(s.values())).shape[0] for s in seq_segs)
                aux_val = 0.0
                for sbatch in seq_segs:
                    sb_d = {k: v.to(device, non_blocking=True) for k, v in sbatch.items()}
                    with torch.autocast(device, dtype=torch.bfloat16):
                        out = net(sb_d)
                        loss = (
                            torch.nn.functional.binary_cross_entropy_with_logits(
                                out["value_logit"].float(),
                                sb_d["seq_wr"].clamp(0.0, 1.0),
                                reduction="sum",
                            )
                            / n_aux
                        )
                    loss.backward()
                    aux_val += float(loss.detach())
                opt.step()
                step += 1
                # log EVERY aux step (the smoke's %200-after-increment check
                # could never coincide with a %10 aux step — 49 silent steps)
                metrics.write(json.dumps({"step": step, "seq_aux_loss": aux_val}) + "\n")
                metrics.flush()
                continue
            batch = {k: v.to(device, non_blocking=True) for k, v in batch.items()}
            n_out = int(batch["has_outcome"].sum())
            if n_out == 0:
                continue
            if target_net is not None:
                batch, succ, succ_n = split_successors(batch)
                assert succ_n is not None
                batch["td_target"] = td_target(target_net, batch, succ, succ_n, device,
                                               a.td_weight, a.td_lambda, a.td_horizon)
            opt.zero_grad(set_to_none=True)
            loss_val = _train_batch(net, batch, device, n_out)
            if not math.isfinite(loss_val):
                print(f"[vfix] step {step}: non-finite loss, batch skipped", flush=True)
                continue
            if a.clip > 0:
                torch.nn.utils.clip_grad_norm_(trainable, a.clip)
            opt.step()
            if target_net is not None:
                ema_update(target_net, net, a.td_ema)
            seen += n_out
            step += 1
            if step % 200 == 0:
                metrics.write(
                    json.dumps(
                        {
                            "step": step,
                            "value_loss": loss_val,
                            "lr": lr_at(step),
                            "windows": seen,
                            "wall_s": round(time.time() - t0, 1),
                        }
                    )
                    + "\n"
                )
                metrics.flush()
            if step % 1000 == 0:
                print(
                    f"[vfix] step {step}: loss {loss_val:.4f} "
                    f"({seen / (time.time() - t0):.0f} win/s)"
                )
            if step % a.eval_every == 0 or step == a.steps:
                nb = a.final_eval_batches if step == a.steps else a.eval_batches
                ev = eval_value(net, val, device, nb)
                bk = eval_banks(net, banks, device, a.batch) if banks else {}
                metrics.write(json.dumps({"step": step, "split": "val", **ev, **({"bank": bk} if banks else {})}) + "\n")
                metrics.flush()
                for k, v in bk.items():
                    print(f"[vfix] eval step {step} {k}: spearman {v['spearman']} ± {v['se_boot']}")
                print(f"[vfix] eval step {step}: {_eval_line(ev)}")
                torch.save(
                    {"step": step, "model": net.state_dict(), "config": config}, out_dir / "last.pt"
                )
                # best.pt is chosen on the validation games' loss, never on a bank: a checkpoint picked on
                # the rows it is then judged on reads high. The loss is against the outcome whatever the
                # training target, and with --cap-as-loss it is over all the games kept.
                if ev["value_bce"] < best_bce:
                    best_bce = ev["value_bce"]
                    torch.save({"step": step, "model": net.state_dict(), "config": config, "val_bce": best_bce},
                               out_dir / "best.pt")
                    print(f"[vfix] best.pt <- step {step} (val bce {best_bce:.4f})")
    print(f"[vfix] done: {step} steps, {seen} outcome windows, {(time.time() - t0) / 60:.1f} min")


if __name__ == "__main__":
    main()
