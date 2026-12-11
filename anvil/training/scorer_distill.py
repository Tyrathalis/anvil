"""The scorer pilot's fit: a fresh ScorerNet distilled from a served AnvilNet
(docs/design/v2-scorer-pilot.md; registry O-071).

    uv run python -m anvil.training.scorer_distill \
        --teacher data/training/big-run/iter-405/train/last.pt \
        --stores data/trajectories/onp405-0-…,data/trajectories/onp405-1-… \
        --out data/training/v2-scorer-pilot --steps 200000

The teacher and the student run teacher-forced on the same batch of the
teacher's own games and the student matches the teacher's distribution at
every decision factor (anvil.training.scorer_loss). The stored pick only fixes
the path both nets are forced along; it is never a label.

Windows come from PriorityWindows, the loader that reads every served task
from a store's decision records (the mulligan tuck and the option-set surfaces
included, which the policy-gradient loader does not yield). They pass through
a shuffle buffer, since the loader walks one game at a time. The teacher reads
them as the loader builds them: with no plan vector and no schedule tokens,
which the server carries for a checkpoint that has those parameters. `--check-mu`
measures what that costs on a sampled store before a fit is trusted.

The checkpoint is the server's shape ({step, model, config}) with
config["arch"] = "scorer", so `anvil.bridge.server --ckpt` plays it. `--save-at`
writes extra checkpoints at fractions of the budget (the plan's reads at a
quarter, a half and the whole).
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader, IterableDataset, get_worker_info

from anvil.policy.surfaces import AbilityCache
from anvil.torch.utils import get_torch_device
from anvil.training.dataset import TASKS, PriorityWindows, collate, default_methods
from anvil.training.scorer_loss import distill_loss, merge_stats, summarize
from anvil.training.train import build_net

# the tasks the teacher serves and the pilot distils; payment is not served
PILOT_TASKS = ("priority", "mull_keep", "mull_tuck", "trigger", "binary", "number", "attack", "block")


class Shuffled(IterableDataset):
    """A shuffle buffer over an iterable dataset, one buffer per worker."""

    def __init__(self, ds: IterableDataset, size: int, seed: int = 0):
        self.ds, self.size, self.seed = ds, size, seed
        self._epoch = 0

    def __iter__(self):
        wi = get_worker_info()
        rng = random.Random(self.seed + 7919 * self._epoch + (wi.id if wi else 0))
        self._epoch += 1
        buf: list = []
        for ex in self.ds:
            if len(buf) < self.size:
                buf.append(ex)
                continue
            i = rng.randrange(self.size)
            buf[i], ex = ex, buf[i]
            yield ex
        rng.shuffle(buf)
        yield from buf


def load_teacher(path: str, device: str, abilities: str | None):
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    cfg = ckpt["config"]
    net = build_net(cfg["embed"], cfg["pool_manifest"], len(default_methods()),
                    n_sa=cfg.get("sa_vocab_size", 0), arch=cfg.get("arch")).to(device)
    net.load_compat(ckpt["model"])
    net.eval()
    for p in net.parameters():
        p.requires_grad_(False)
    stem = abilities or cfg["abilities"]
    net.set_ability_table(AbilityCache(stem).vectors)
    return net, cfg, int(ckpt.get("step", -1)), stem


def windows(stores: list[str], cfg: dict, abil_stem: str, split: str | None, seed: int,
            games_per_pair: int, max_games: int | None, shuffle: bool) -> PriorityWindows:
    tasks = set(PILOT_TASKS) | {t for t in str(cfg.get("surface_tasks") or "").split(",") if t in TASKS}
    return PriorityWindows(
        stores, cfg["embed"], default_methods(), split=split, seed=seed, shuffle_games=shuffle,
        games_per_pair=games_per_pair, max_games=max_games, tasks=tasks, abilities_stem=abil_stem,
    )


@torch.no_grad()
def evaluate(teacher, student, loader, device: str, max_batches: int) -> dict:
    student.eval()
    acc: dict = {}
    for i, batch in enumerate(loader):
        if i >= max_batches:
            break
        batch = {k: v.to(device) for k, v in batch.items()}
        with torch.autocast(device, dtype=torch.bfloat16):
            t_out = teacher(dict(batch))
            s_out = student(dict(batch))
        merge_stats(acc, distill_loss(t_out, s_out, batch)[1])
    student.train()
    return summarize(acc)


def check_mu(teacher, stores: list[str], cfg: dict, abil_stem: str, device: str, max_games: int) -> dict:
    """How far the teacher as the loader feeds it sits from the teacher as it
    was served, on the priority pick of a sampled store: the mean of
    (the recorded log-probability of the sampled pick - the offline one) is a
    sample estimate of the divergence from the served distribution to the
    offline one. A served checkpoint with plan or schedule parameters read
    carried inputs the loader does not rebuild."""
    from anvil.store.trajectories import open_store

    out = {}
    for sd in stores:
        mu = {}
        for ln in open(Path(sd) / "mu.jsonl"):
            r = json.loads(ln)
            if r.get("task") == "priority" and "lp" in r and "choice" in r["lp"]:
                mu[(r["g"], r["s"])] = (r["c"], r["lp"]["choice"])
        ds = PriorityWindows(sd, cfg["embed"], default_methods(), shuffle_games=False,
                             max_games=max_games, tasks={"priority"}, abilities_stem=abil_stem)
        ds.emit_meta = True
        store = open_store(sd)
        n = same = 0
        dsum = d2 = 0.0
        absd = 0.0
        for g in ds._epoch_games(store):
            exs = [ex for ex in ds._examples(store, g) if (g, ex["meta_s"]) in mu]
            for i in range(0, len(exs), 256):
                chunk = exs[i : i + 256]
                batch = {k: v.to(device) for k, v in collate(chunk).items()}
                with torch.autocast(device, dtype=torch.bfloat16):
                    lg = teacher(batch)["policy_logits"].float()
                lp = torch.log_softmax(lg, -1)
                for j, ex in enumerate(chunk):
                    c, rec = mu[(g, ex["meta_s"])]
                    if int(ex["label"]) != c:
                        continue  # the loader's candidate index is not the served one
                    d = rec - float(lp[j, c])
                    n += 1
                    dsum += d
                    d2 += d * d
                    absd += abs(d)
                    same += int(lg[j].argmax()) == c
        if n:
            m = dsum / n
            out[sd] = {"n": n, "mean_logp_gap": m, "se": math.sqrt(max(d2 / n - m * m, 0) / n),
                       "mean_abs_gap": absd / n, "offline_top_is_pick": same / n}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--teacher", required=True)
    ap.add_argument("--stores", required=True, help="comma-separated trajectory stores of the teacher's games")
    ap.add_argument("--out", required=True)
    ap.add_argument("--abilities", default=None, help="ability table stem; default the teacher config's")
    ap.add_argument("--games-per-pair", type=int, default=2, help="the stores' games per deck pair (the val split)")
    ap.add_argument("--max-games", type=int, default=None)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--value-weight", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--shuffle-buffer", type=int, default=4096)
    ap.add_argument("--eval-every", type=int, default=2000)
    ap.add_argument("--eval-batches", type=int, default=60)
    ap.add_argument("--final-eval-batches", type=int, default=400)
    ap.add_argument("--save-at", default="0.25,0.5", help="fractions of --steps that get a checkpoint of their own")
    ap.add_argument("--resume", action="store_true", help="continue from <out>/last.pt when it exists")
    ap.add_argument("--check-mu", type=int, default=0, metavar="GAMES",
                    help="only measure the offline teacher against its served record on this many games a store")
    ap.add_argument("--eval-only", default=None, metavar="CKPT",
                    help="only read this scorer checkpoint against the teacher on the val split "
                         "(--final-eval-batches batches); writes <out>/eval.json")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    torch.manual_seed(a.seed)
    device = get_torch_device()
    stores = [s for s in a.stores.split(",") if s]
    teacher, tcfg, tstep, abil_stem = load_teacher(a.teacher, device, a.abilities)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if a.check_mu:
        res = check_mu(teacher, stores, tcfg, abil_stem, device, a.check_mu)
        (out_dir / "check_mu.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(res, indent=1))
        return

    if a.eval_only:
        ck = torch.load(a.eval_only, map_location="cpu", weights_only=False)
        student = build_net(tcfg["embed"], tcfg["pool_manifest"], len(default_methods()),
                            n_sa=tcfg.get("sa_vocab_size", 0), arch="scorer").to(device)
        student.load_state_dict(ck["model"])
        student.set_ability_table(AbilityCache(abil_stem).vectors)
        val_ds = windows(stores, tcfg, abil_stem, "val", a.seed, a.games_per_pair, None, False)
        val = DataLoader(val_ds, batch_size=a.batch, collate_fn=collate, num_workers=min(4, a.workers))
        ev = {"ckpt": a.eval_only, "step": int(ck["step"]), "stores": stores,
              "factors": evaluate(teacher, student, val, device, a.final_eval_batches)}
        (out_dir / "eval.json").write_text(json.dumps(ev, indent=1) + "\n")
        print(json.dumps(ev["factors"], indent=1))
        return

    student = build_net(tcfg["embed"], tcfg["pool_manifest"], len(default_methods()),
                        n_sa=tcfg.get("sa_vocab_size", 0), arch="scorer").to(device)
    student.set_ability_table(AbilityCache(abil_stem).vectors)
    n_params = sum(p.numel() for p in student.parameters() if p.requires_grad)

    train_ds = Shuffled(
        windows(stores, tcfg, abil_stem, "train", a.seed, a.games_per_pair, a.max_games, True),
        a.shuffle_buffer, a.seed,
    )
    val_ds = windows(stores, tcfg, abil_stem, "val", a.seed, a.games_per_pair, None, False)
    train = DataLoader(train_ds, batch_size=a.batch, collate_fn=collate, num_workers=a.workers,
                       persistent_workers=a.workers > 0, prefetch_factor=4 if a.workers else None)
    val = DataLoader(val_ds, batch_size=a.batch, collate_fn=collate, num_workers=min(4, a.workers))

    opt = torch.optim.AdamW(student.parameters(), lr=a.lr, weight_decay=0.01)

    def lr_at(step: int) -> float:
        if step < a.warmup:
            return a.lr * (step + 1) / a.warmup
        t = (step - a.warmup) / max(a.steps - a.warmup, 1)
        return a.lr * 0.5 * (1 + math.cos(math.pi * min(t, 1.0)))

    keep = ("embed", "pool_manifest", "sa_vocab_size", "sa_vocab_version", "methods_version",
            "transform_version", "embed_meta", "player_target_convention", "global_features",
            "surface_tasks")
    config = {
        **{k: tcfg[k] for k in keep if k in tcfg},
        "arch": "scorer",
        "abilities": abil_stem,
        "params": n_params,
        "distill": {**{k: v for k, v in vars(a).items() if k != "out"}, "teacher_step": tstep, "stores": stores},
    }
    (out_dir / "config.json").write_text(json.dumps(config, indent=1, default=str) + "\n")

    step = 0
    seen = 0
    last = out_dir / "last.pt"
    if a.resume and last.exists():
        ck = torch.load(last, map_location=device, weights_only=False)
        student.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        step, seen = int(ck["step"]), int(ck.get("windows", 0))
        print(f"[scorer] resumed at step {step}", flush=True)
    metrics = open(out_dir / "metrics.jsonl", "a")
    save_steps = {max(1, round(float(f) * a.steps)): f for f in a.save_at.split(",") if f}
    print(f"[scorer] {n_params / 1e6:.1f}M params, teacher step {tstep}, {len(stores)} store(s) -> {out_dir}", flush=True)

    def save(path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        torch.save({"step": step, "windows": seen, "model": student.state_dict(), "config": config,
                    "opt": opt.state_dict()}, tmp)
        tmp.replace(path)

    student.train()
    t0 = time.time()
    step0 = step
    acc: dict = {}
    nonfinite = 0
    while step < a.steps:
        for batch in train:
            if step >= a.steps:
                break
            for g in opt.param_groups:
                g["lr"] = lr_at(step)
            batch = {k: v.to(device, non_blocking=True) for k, v in batch.items()}
            with torch.autocast(device, dtype=torch.bfloat16):
                with torch.no_grad():
                    t_out = teacher(dict(batch))
                s_out = student(dict(batch))
            loss, stats = distill_loss(t_out, s_out, batch, value_weight=a.value_weight)
            if not torch.isfinite(loss):
                nonfinite += 1
                print(f"[scorer] step {step}: non-finite loss skipped ({nonfinite} so far)", flush=True)
                continue
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(student.parameters(), 1.0)
            opt.step()
            merge_stats(acc, stats)
            seen += batch["task"].shape[0]
            step += 1

            if step % 100 == 0:
                s = summarize(acc)
                acc = {}
                row = {"step": step, "split": "train", "loss": s["policy"]["kl"] + a.value_weight * s["value"]["kl"],
                       "lr": lr_at(step), "windows": seen, "wall_s": round(time.time() - t0, 1),
                       "factors": s}
                metrics.write(json.dumps(row) + "\n")
                metrics.flush()
                if step % 500 == 0:
                    rate = (step - step0) / (time.time() - t0)
                    print(f"[scorer] step {step}: policy {s['policy']['kl']:.4f} choose {s['choose']['kl']:.4f} "
                          f"agree {s['choose']['agree']:.4f} value {s['value']['kl']:.4f} ({rate:.2f} step/s)",
                          flush=True)
            if step in save_steps:
                save(out_dir / f"frac-{save_steps[step]}.pt")
            if step % a.eval_every == 0 or step == a.steps:
                nb = a.final_eval_batches if step == a.steps else a.eval_batches
                ev = evaluate(teacher, student, val, device, nb)
                metrics.write(json.dumps({"step": step, "split": "val", "factors": ev}) + "\n")
                metrics.flush()
                print(f"[eval] step {step}: " + " ".join(
                    f"{k} {v['kl']:.4f}/{v['agree']:.3f}" for k, v in ev.items() if k not in ("policy", "value_abs", "choose")),
                    flush=True)
                save(last)
    print(f"[scorer] done: {step} steps, {seen} windows, {(time.time() - t0) / 3600:.2f}h", flush=True)


if __name__ == "__main__":
    main()
