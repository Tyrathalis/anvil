"""The scorer pilot's fit: a fresh ScorerNet distilled from a served AnvilNet
(docs/design/v2-scorer-pilot.md; registry O-071).

    uv run python -m anvil.training.scorer_distill \
        --teacher data/training/big-run/iter-405/train/last.pt \
        --abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 \
        --stores data/trajectories/onp405-0-…,data/trajectories/v2t405-h0x0-…:0 \
        --out data/training/v2-scorer-pilot/stable --steps 93000 --save-at 21000,45000

The teacher and the student run teacher-forced on the same batch of the
teacher's own games and the student matches the teacher's distribution at
every decision factor (anvil.training.scorer_loss). The stored pick only fixes
the path both nets are forced along; it is never a label.

Stores. A store is named `path` or `path:seat`; the second form keeps one
seat's windows, for a store whose other seat the teacher did not play. Game
indices may repeat across stores. A deck pair's games are held out together:
pair p of a store (games_per_pair games) is held out when p % 50 == 0, and
every other game trains.

Windows come from PriorityWindows, the loader that reads every served task
from a store's decision records (the mulligan tuck and the option-set surfaces
included, which the policy-gradient loader does not yield). Games are drawn in
one shuffled order across all stores and windows pass through a shuffle
buffer. The teacher reads them as the loader builds them: with no plan vector
and no schedule tokens, which the server carries for a checkpoint that has
those parameters. `--check-mu` measures that gap on a sampled store's
priority picks; it does not see the other factors or what the gap costs in
play. It joins the server's records to the loader's windows by decision, a
store and seat at a time, and prints how many joined and how many of those it
left out: sampled choices the engine vetoed, and choices whose loader candidate
index is not the served one.

`--coverage` counts the decision records stamped for the bridge by callback:
those the featurizer builds a window for, those it maps to a task and builds
none for, and those it maps to no task. For a surface the stamp says a bridge
was there for the surface's tag, not that it was asked: the engine stamps
before it checks for a choice, so a surface with fewer than two options is
stamped and never sent (`trivial`). A built window may still hold no real
choice under the loss; the count does not see that. `none` does not tell an
unmapped callback from a filtered record (a null return, a mandatory trigger),
`dropped` does not tell a window that is no decision from one whose
construction failed, and a quarantined frame stops the count as it would stop
`--check-mu`.

Schedule. The learning rate warms up and then holds. `--decay-steps N` brings
it to zero by a cosine over the last N steps. `--save-at` writes
`step-<n>.pt` at those steps with the optimizer's state, and `--init` starts
from such a checkpoint, so a checkpoint to be read is a short annealed branch
off the held run (--init step-21000.pt --steps 24000 --decay-steps 3000) and
the held run can be extended without waste.

Every evaluation reads the whole held-out split, so two of them compare. It
also decodes combat on the student's own picks (`*_free` in the output). The
last one is written to <out>/eval.json. `--eval-only` reads a checkpoint on
`--split` (`val`, or `all` for a store of someone else's games); with
`--max-games` it reads that many games of the split, drawn by `--seed`, and
eval.json names the subset under `sample`.

Drift. `--eval-only <ckpt> --drift` also writes the priority decision by game
(<out>/drift_games.jsonl) and its summary (<out>/drift.json): agreement where
the teacher acts with a play asked again counted once, the raw rate beside it,
both directions of pass-against-act error, and a split by the teacher's
margin, each with a standard error over clusters. `--cluster game` (the
default) takes a stored game as a cluster; `--cluster index` takes the game
index across stores, for a read given as its two seat stores (s0:0,s1:1). The
rules and the comparison of two such outputs are in
anvil.training.scorer_drift. The pass is the same forward pass as the
evaluation's, so eval.json is the same file with or without the flag, and the
summary's `agree_teacher_acts` is eval.json's `choose_act`.

The checkpoint is the server's shape ({step, model, config}) with
config["arch"] = "scorer", so `anvil.bridge.server --ckpt` plays it.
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
from anvil.store.trajectories import open_store
from anvil.torch.utils import get_torch_device
from anvil.training.dataset import TASK_OF_METHOD, TASKS, PriorityWindows, collate, default_methods
from anvil.training.scorer_drift import format_summary, game_rows, priority_windows, summarize_drift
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


# The callbacks the scorer's trainer gives a window for: the shared map and confirmTrigger.
SCORER_METHODS = {**TASK_OF_METHOD, "confirmTrigger": "trigger"}


def load_teacher(path: str, device: str, abilities: str):
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    cfg = ckpt["config"]
    net = build_net(cfg["embed"], cfg["pool_manifest"], len(default_methods()),
                    n_sa=cfg.get("sa_vocab_size", 0), arch=cfg.get("arch")).to(device)
    net.load_compat(ckpt["model"])
    net.eval()
    for p in net.parameters():
        p.requires_grad_(False)
    net.set_ability_table(AbilityCache(abilities).vectors)
    return net, cfg, int(ckpt.get("step", -1))


def parse_stores(spec: str) -> list[tuple[str, int | None]]:
    out = []
    for s in spec.split(","):
        if not s:
            continue
        path, _, seat = s.partition(":")
        out.append((path, int(seat) if seat else None))
    return out


def held_out(g: int, games_per_pair: int) -> bool:
    return (g // games_per_pair) % 50 == 0


class StoreWindows(IterableDataset):
    """The windows of a set of stores, one shuffled game order across all of
    them. split: "train", "val" or "all". With `ids` each example also carries
    its identity (`meta_store` the store's position, `meta_g` the game, and the
    featurizer's `meta_*` fields), which `collate_ids` keeps; the tensors are
    the same either way."""

    def __init__(self, stores: list[tuple[str, int | None]], cfg: dict, abil_stem: str, split: str,
                 seed: int, games_per_pair: int, max_games: int | None, shuffle: bool, ids: bool = False):
        self.stores, self.split, self.seed, self.shuffle = stores, split, seed, shuffle
        tasks = set(PILOT_TASKS) | {t for t in str(cfg.get("surface_tasks") or "").split(",") if t in TASKS}
        # one featurizer for every store; it is handed each game's store
        self.pw = PriorityWindows(stores[0][0], cfg["embed"], default_methods(), tasks=tasks,
                                  abilities_stem=abil_stem)
        # Forge asks about an optional trigger through two callbacks under one tag, and the server
        # answers both. The shared map lists playTrigger alone (the first fit trained on no
        # confirmation and declined 19% of them in play; registry O-080).
        self.pw.task_of_method = dict(SCORER_METHODS)
        self.ids = self.pw.emit_meta = ids
        games = []
        for si, (path, _) in enumerate(stores):
            for g in open_store(path).game_indices():
                if split == "all" or held_out(g, games_per_pair) == (split == "val"):
                    games.append((si, g))
        if max_games is not None:
            random.Random(seed).shuffle(games)
            games = sorted(games[:max_games])
        self.games = games
        self._epoch = 0

    def __iter__(self):
        wi = get_worker_info()
        games = self.games if wi is None else self.games[wi.id :: wi.num_workers]
        if self.shuffle:
            games = list(games)
            random.Random(self.seed + 100003 * self._epoch + (wi.id if wi else 0)).shuffle(games)
        self._epoch += 1
        handles: dict = {}
        for si, g in games:
            path, seat = self.stores[si]
            if si not in handles:
                handles[si] = open_store(path)
            self.pw.only_seats = None if seat is None else {seat}
            try:
                for ex in self.pw._examples(handles[si], g):
                    if self.ids:
                        ex["meta_store"], ex["meta_g"] = si, g
                    yield ex
            except Exception as e:
                if "did not decompress" in str(e):
                    continue  # a quarantined frame (the store's policy)
                raise


META_KEYS = ("meta_store", "meta_g", "meta_p", "meta_s", "meta_t", "meta_cand_keys")


def collate_ids(batch: list[dict]) -> dict:
    """`collate`, with each window's identity beside the tensors as lists."""
    out: dict = collate(batch)
    for k in META_KEYS:
        out[k] = [x[k] for x in batch]
    return out


def coverage(ds: "StoreWindows", max_games: int) -> dict:
    """Every decision record stamped for the bridge in up to max_games of the dataset's games, by
    callback: `windows`, the featurizer builds one; `dropped`, it maps the record to a task and
    builds none (a surface with one option or a forced answer, an answer that does not resolve);
    `none`, it maps the record to no task. `trivial` counts the surface records among the last two
    with fewer than two options, which the engine stamps and never sends. What is left of `dropped`
    and `none` after `trivial` is a decision the student may be served and is not trained on."""
    out: dict[str, dict[str, int]] = {}
    handles: dict = {}
    for si, g in ds.games[:max_games] if max_games else ds.games:
        path, seat = ds.stores[si]
        if si not in handles:
            handles[si] = open_store(path)
        traj = handles[si].game(g)
        has_outcome, winner, decisive = ds.pw._outcome(handles[si], g)
        for i, dec in enumerate(traj.decisions):
            if dec.get("by") != "bridge" or (seat is not None and dec.get("p") != seat):
                continue
            row = out.setdefault(str(dec.get("m")), {"windows": 0, "dropped": 0, "none": 0, "trivial": 0})
            task = ds.pw._task_of(dec)
            what = "none"
            if task is not None:
                try:
                    ex = ds.pw._window(traj, i, task, traj.decisions[:i], g, has_outcome, winner, decisive)
                except ValueError:  # a stored pick that is not among the candidates
                    ex = None
                what = "windows" if ex is not None else "dropped"
            row[what] += 1
            if what != "windows" and (dec.get("args") or {}).get("surf") and len(dec.get("opts") or []) < 2:
                row["trivial"] += 1
    return out


@torch.no_grad()
def evaluate(teacher, student, loader, device: str, max_batches: int = 0, windows: list | None = None) -> dict:
    """Every batch of the loader (max_batches 0), teacher-forced, plus combat
    decoded on the student's own picks. `windows`, with a loader that collates
    through `collate_ids`, is filled with the priority windows of
    scorer_drift.priority_windows from the same forward pass."""
    student.eval()
    acc: dict = {}
    for i, batch in enumerate(loader):
        if max_batches and i >= max_batches:
            break
        meta = {k: v for k, v in batch.items() if not isinstance(v, torch.Tensor)}
        batch = {k: v.to(device) for k, v in batch.items() if isinstance(v, torch.Tensor)}
        with torch.autocast(device, dtype=torch.bfloat16):
            t_out = teacher(dict(batch))
            s_out = student(dict(batch))
            free = student.combat_free(dict(batch)) if "atk_n_logits" in s_out else None
        merge_stats(acc, distill_loss(t_out, s_out, batch, free_combat=free, served=True)[1])
        if windows is not None:
            windows.extend(priority_windows(t_out["policy_logits"], s_out["policy_logits"], batch, meta))
    student.train()
    return summarize(acc)


def store_identity(path: str) -> dict:
    """What a drift row carries of its store: the path, the manifest's run id (the name stored
    games are paired on; the directory's name without one) and its seed base and pairs hash."""
    try:
        manifest = json.loads((Path(path) / "manifest.json").read_text())
    except (OSError, ValueError):
        manifest = {}
    run = manifest.get("run") or {}
    return {"store": path, "store_id": manifest.get("run_id") or Path(path).name,
            "seed_base": run.get("seed_base"), "pairs_sha256": run.get("pairs_sha256")}


def check_mu(teacher, stores: list[tuple[str, int | None]], cfg: dict, abil_stem: str, device: str,
             max_games: int) -> dict:
    """How far the teacher as the loader feeds it sits from the teacher as it
    was served, on the priority pick of a sampled store: the mean of
    (the recorded log-probability of the sampled pick - the offline one) is a
    sample estimate of the divergence from the served distribution to the
    offline one. A served checkpoint with plan or schedule parameters read
    carried inputs the loader does not rebuild.

    One entry a store and seat (`path` or `path:seat`). Of the server's
    priority records in the sampled games (`records`), `seat_records` are the
    asked seat's and `joined` those with a loader window. Two kinds of joined
    record have no offline log-probability to compare and are left out:
    `vetoed`, a sampled choice above pass whose stored return is null (the
    engine refused it, and the loader reads a pass); `unresolved`, a stored
    pick the loader could not match to a candidate; and `mismatched`, a
    matched candidate whose index is not the served one. The figures are
    over the `n` left; `se` is clustered by game."""
    out = {}
    for sd, seat in stores:
        ds = PriorityWindows(sd, cfg["embed"], default_methods(), shuffle_games=False,
                             max_games=max_games, tasks={"priority"}, abilities_stem=abil_stem)
        ds.emit_meta = True
        ds.only_seats = None if seat is None else {seat}
        store = open_store(sd)
        games = ds._epoch_games(store)
        in_sample = set(games)
        mu = {}
        with open(Path(sd) / "mu.jsonl") as f:
            for ln in f:
                r = json.loads(ln)
                if r.get("task") == "priority" and "lp" in r and "choice" in r["lp"] and r["g"] in in_sample:
                    mu[(r["g"], r["s"])] = (r["c"], r["lp"]["choice"])
        n = same = joined = mismatched = unresolved = vetoed = seat_records = 0
        dsum = absd = 0.0
        by_game: list[tuple[float, int]] = []
        for g in games:
            gsum, gn = 0.0, 0
            decs = {d["s"]: d for d in store.game(g).decisions if (g, d.get("s")) in mu}
            seat_records += sum(1 for d in decs.values() if seat is None or d.get("p") == seat)
            exs = [ex for ex in ds._examples(store, g) if (g, ex["meta_s"]) in mu]
            joined += len(exs)
            for i in range(0, len(exs), 256):
                chunk = exs[i : i + 256]
                batch = {k: v.to(device) for k, v in collate(chunk).items()}
                with torch.autocast(device, dtype=torch.bfloat16):
                    lg = teacher(batch)["policy_logits"].float()
                lp = torch.log_softmax(lg, -1)
                for j, ex in enumerate(chunk):
                    c, rec = mu[(g, ex["meta_s"])]
                    if int(ex["label"]) != c:
                        if c > 0 and decs[ex["meta_s"]].get("ret") is None:
                            vetoed += 1
                        elif int(ex["label"]) < 0:
                            unresolved += 1
                        else:
                            mismatched += 1
                        continue
                    d = rec - float(lp[j, c])
                    gsum += d
                    gn += 1
                    absd += abs(d)
                    same += int(lg[j].argmax()) == c
            n += gn
            dsum += gsum
            by_game.append((gsum, gn))
        row: dict = {"records": len(mu), "seat_records": seat_records, "joined": joined, "vetoed": vetoed,
                     "unresolved": unresolved, "mismatched": mismatched, "n": n}
        if n:
            m, k = dsum / n, len(by_game)
            several = sum(1 for _, gc in by_game if gc > 0) > 1
            se = math.sqrt(k / (k - 1) * sum((gs - m * gc) ** 2 for gs, gc in by_game)) / n if several else None
            row.update({"mean_logp_gap": m, "se": se, "mean_abs_gap": absd / n, "offline_top_is_pick": same / n})
        out[sd if seat is None else f"{sd}:{seat}"] = row
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--teacher", required=True)
    ap.add_argument("--stores", required=True,
                    help="comma-separated trajectory stores of the teacher's games; path:seat keeps one seat")
    ap.add_argument("--out", required=True)
    ap.add_argument("--abilities", required=True,
                    help="ability table stem, the one the teacher is served with (its config may name an older one)")
    ap.add_argument("--games-per-pair", type=int, default=2, help="the stores' games per deck pair (the held-out split)")
    ap.add_argument("--max-games", type=int, default=None,
                    help="train on, or with --eval-only read, this many games drawn by --seed")
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--warmup", type=int, default=1000)
    ap.add_argument("--steps", type=int, default=20000, help="the step this run ends at")
    ap.add_argument("--decay-steps", type=int, default=0,
                    help="cosine the learning rate to zero over the last N steps; 0 holds it")
    ap.add_argument("--weight-decay", type=float, default=0.01, help="on weight matrices; never on embeddings, norms or biases")
    ap.add_argument("--value-weight", type=float, default=1.0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--shuffle-buffer", type=int, default=16384, help="windows, per worker")
    ap.add_argument("--eval-every", type=int, default=4000)
    ap.add_argument("--save-at", default="", help="steps that get a checkpoint of their own, step-<n>.pt")
    ap.add_argument("--init", default=None, help="start from this scorer checkpoint (model, optimizer, step)")
    ap.add_argument("--resume", action="store_true", help="continue from <out>/last.pt when it exists")
    ap.add_argument("--coverage", type=int, default=0, metavar="GAMES",
                    help="count the records stamped for the bridge in this many games by callback, by whether "
                         "the featurizer builds a window, and stop")
    ap.add_argument("--check-mu", type=int, default=0, metavar="GAMES",
                    help="only measure the offline teacher against its served record on this many games a store")
    ap.add_argument("--eval-only", default=None, metavar="CKPT",
                    help="only read this scorer checkpoint against the teacher; writes <out>/eval.json")
    ap.add_argument("--split", default="val", choices=("val", "all"), help="the games --eval-only reads")
    ap.add_argument("--drift", action="store_true",
                    help="with --eval-only: also write the priority decision by game, drift_games.jsonl and "
                         "drift.json (anvil.training.scorer_drift)")
    ap.add_argument("--cluster", default="game", choices=("game", "index"),
                    help="with --drift: a standard error's cluster, the stored game or the game index across "
                         "stores (a read given as its two seat stores)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    if a.drift and not a.eval_only:
        ap.error("--drift reads a checkpoint: it needs --eval-only")

    torch.manual_seed(a.seed)
    device = get_torch_device()
    stores = parse_stores(a.stores)
    abil_stem = a.abilities
    teacher, tcfg, tstep = load_teacher(a.teacher, device, abil_stem)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    if a.coverage:
        ds = StoreWindows(stores, tcfg, abil_stem, "all", a.seed, a.games_per_pair, None, shuffle=False)
        random.Random(a.seed).shuffle(ds.games)
        res = coverage(ds, a.coverage)
        (out_dir / "coverage.json").write_text(json.dumps(res, indent=1, sort_keys=True) + "\n")
        for m, r in sorted(res.items(), key=lambda kv: kv[1]["trivial"] - kv[1]["none"] - kv[1]["dropped"]):
            print(f"[coverage] {m}: {r['windows']} with a window, {r['dropped']} mapped to a task and not built, "
                  f"{r['none']} mapped to none; {r['trivial']} of the last two have fewer than two options")
        return

    if a.check_mu:
        res = check_mu(teacher, stores, tcfg, abil_stem, device, a.check_mu)
        (out_dir / "check_mu.json").write_text(json.dumps(res, indent=1) + "\n")
        print(json.dumps(res, indent=1))
        return

    student = build_net(tcfg["embed"], tcfg["pool_manifest"], len(default_methods()),
                        n_sa=tcfg.get("sa_vocab_size", 0), arch="scorer").to(device)
    student.set_ability_table(AbilityCache(abil_stem).vectors)
    n_params = sum(p.numel() for p in student.parameters() if p.requires_grad)

    def val_loader(split: str, max_games: int | None = None, ids: bool = False) -> DataLoader:
        ds = StoreWindows(stores, tcfg, abil_stem, split, a.seed, a.games_per_pair, max_games, False, ids=ids)
        return DataLoader(ds, batch_size=a.batch, collate_fn=collate_ids if ids else collate,
                          num_workers=min(4, a.workers))

    if a.eval_only:
        ck = torch.load(a.eval_only, map_location="cpu", weights_only=False)
        student.load_state_dict(ck["model"])
        windows: list | None = [] if a.drift else None
        loader = val_loader(a.split, a.max_games, a.drift)
        head = {"ckpt": a.eval_only, "step": int(ck["step"]), "split": a.split, "stores": a.stores}
        if a.max_games is not None:  # a subset of the split: its size and the seed that drew it
            head["sample"] = {"max_games": a.max_games, "seed": a.seed, "games": len(loader.dataset.games)}  # type: ignore[attr-defined]
        ev = {**head, "factors": evaluate(teacher, student, loader, device, windows=windows)}
        (out_dir / "eval.json").write_text(json.dumps(ev, indent=1) + "\n")
        print(json.dumps(ev["factors"], indent=1))
        if windows is not None:
            rows = game_rows(windows, [{**store_identity(p), "seat": seat} for p, seat in stores])
            try:
                summary = {**head, **summarize_drift(rows, a.cluster)}
            except ValueError as e:
                raise SystemExit(f"[drift] {e}") from e
            act = ev["factors"].get("choose_act", {"n": 0, "agree": 0.0})
            got = summary["rates"]["agree_teacher_acts"]
            if got["den"] != act["n"] or round(got["num"]) != round(act["agree"] * act["n"]):
                raise SystemExit(f"[drift] the game rows count {got['num']:g} of {got['den']:g} where the teacher "
                                 f"acts and eval.json counts {act['agree'] * act['n']:g} of {act['n']}")
            with open(out_dir / "drift_games.jsonl", "w") as f:
                for r in rows:
                    f.write(json.dumps(r) + "\n")
            (out_dir / "drift.json").write_text(json.dumps(summary, indent=1) + "\n")
            print(format_summary(summary))
        return

    decay = [p for n, p in student.named_parameters() if p.ndim >= 2 and "emb" not in n]
    no_decay = [p for n, p in student.named_parameters() if not (p.ndim >= 2 and "emb" not in n)]
    opt = torch.optim.AdamW(
        [{"params": decay, "weight_decay": a.weight_decay}, {"params": no_decay, "weight_decay": 0.0}], lr=a.lr
    )

    def lr_at(step: int) -> float:
        if step < a.warmup:
            return a.lr * (step + 1) / a.warmup
        start = a.steps - a.decay_steps
        if a.decay_steps and step >= start:
            return a.lr * 0.5 * (1 + math.cos(math.pi * min((step - start) / a.decay_steps, 1.0)))
        return a.lr

    step = 0
    seen = 0
    last = out_dir / "last.pt"
    src = last if a.resume and last.exists() else (Path(a.init) if a.init else None)
    if src is not None:
        ck = torch.load(src, map_location=device, weights_only=False)
        student.load_state_dict(ck["model"])
        opt.load_state_dict(ck["opt"])
        step, seen = int(ck["step"]), int(ck.get("windows", 0))
        print(f"[scorer] starting from {src} at step {step}", flush=True)

    # a run that starts mid-way draws a game order of its own, not the first one again
    train_ds = Shuffled(
        StoreWindows(stores, tcfg, abil_stem, "train", a.seed + step, a.games_per_pair, a.max_games, True),
        a.shuffle_buffer, a.seed + step,
    )
    train = DataLoader(train_ds, batch_size=a.batch, collate_fn=collate, num_workers=a.workers,
                       persistent_workers=a.workers > 0, prefetch_factor=4 if a.workers else None)
    val = val_loader("val")

    keep = ("embed", "pool_manifest", "sa_vocab_size", "sa_vocab_version", "methods_version",
            "transform_version", "embed_meta", "player_target_convention", "global_features",
            "surface_tasks")
    config = {
        **{k: tcfg[k] for k in keep if k in tcfg},
        "arch": "scorer",
        "abilities": abil_stem,
        "params": n_params,
        "distill": {**{k: v for k, v in vars(a).items() if k not in ("out", "drift", "cluster")}, "teacher_step": tstep,
                    "start_step": step, "train_games": len(train_ds.ds.games)},  # type: ignore[attr-defined]
    }
    (out_dir / "config.json").write_text(json.dumps(config, indent=1, default=str) + "\n")
    metrics = open(out_dir / "metrics.jsonl", "a")
    save_steps = {int(x) for x in a.save_at.split(",") if x}
    print(f"[scorer] {n_params / 1e6:.1f}M params, teacher step {tstep}, {len(stores)} store(s), "
          f"{len(train_ds.ds.games)} training games -> {out_dir}", flush=True)  # type: ignore[attr-defined]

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
                       "lr": lr_at(step), "windows": seen, "run_wall_s": round(time.time() - t0, 1),
                       "factors": s}
                metrics.write(json.dumps(row) + "\n")
                metrics.flush()
                if step % 500 == 0:
                    rate = (step - step0) / (time.time() - t0)
                    print(f"[scorer] step {step}: policy {s['policy']['kl']:.4f} choose {s['choose']['kl']:.4f} "
                          f"agree {s['choose']['agree']:.4f} value {s['value']['kl']:.4f} ({rate:.2f} step/s)",
                          flush=True)
            if step in save_steps:
                save(out_dir / f"step-{step}.pt")
            if step % a.eval_every == 0 or step == a.steps:
                ev = evaluate(teacher, student, val, device)
                metrics.write(json.dumps({"step": step, "split": "val", "factors": ev}) + "\n")
                metrics.flush()
                print(f"[eval] step {step}: " + " ".join(
                    f"{k} {v['kl']:.4f}/{v['agree']:.3f}" for k, v in ev.items() if k not in ("policy", "value_abs")),
                    flush=True)
                save(last)
                if step == a.steps:
                    (out_dir / "eval.json").write_text(json.dumps(
                        {"ckpt": str(last), "step": step, "split": "val", "stores": a.stores, "factors": ev},
                        indent=1) + "\n")
    print(f"[scorer] done: {step} steps, {seen} windows, {(time.time() - t0) / 3600:.2f}h this run", flush=True)


if __name__ == "__main__":
    main()
