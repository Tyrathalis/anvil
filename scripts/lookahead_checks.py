"""The lookahead pilot's checks on the real checkpoint and real stores
(docs/design/v2-lookahead-pilot.md, build items 5 and 6; the fit is
anvil.training.lookahead_distill).

    uv run python scripts/lookahead_checks.py identity  --stores <store> --out scratch/identity
    uv run python scripts/lookahead_checks.py coverage  --stores <store>,<store>:0 [--precision fp32]
    uv run python scripts/lookahead_checks.py roundtrip --stores <store>,<store>:0 --out scratch/roundtrip
    uv run python scripts/lookahead_checks.py roundtrip --stores ... --out ... --live HOST:PORT,HOST:PORT

identity   With the tilt off, runs the fit's own optimizer path for `--steps`
           steps at `--lr` and reports how far any parameter moved, in each
           precision, for the ordinary differentiable loss (`before`) and for
           the loss the fit uses (`after`), at `--batch` 64 by default, which
           fits in fp32. `after` must be zero, and the
           teacher's bits unchanged after every fit; the command exits 1 when
           either fails. Each fit also runs its own first-batch guard
           (`lookahead_distill.identity_guard`).
coverage   Perturbs the student and, a factor at a time, asks whether the
           factor's loss alone puts a gradient on the parameters, on real
           batches that contain the factor, until each factor has `--per-factor`
           batches with a gradient, in `--precision` (bf16 by default) and at
           `--batch` 32 by default, which fits in either precision. Reports
           every factor it could not exercise.
           A batch whose only choices of a factor are among copies of one
           option gives exactly zero and is counted apart (`zero_batches`).
roundtrip  Saves a step-zero checkpoint, loads it and the teacher the way the
           server does (ModelBackend, without the carry), replays stored
           decisions of both seats through the server's session handler and
           compares the two nets' logits and answers: once as the server runs,
           where the teacher asked twice gives the noise floor, and once with
           torch's deterministic algorithms on, bit for bit. `--live` sends the same
           requests to two running servers instead (the teacher's first, the
           student's second), for a check through the wire; in that mode only
           the answers are compared, and a server's forward is not
           deterministic, so an answer at a near tie may differ. Run the
           in-process check first (it writes `<out>/step-0.pt`), then start
           the servers with
           `python -m anvil.bridge.server --mode model --ckpt <ckpt> --no-carry --port <port>`
           and `--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3` on the
           teacher's; the student's checkpoint names the table itself. The
           live mode has not been run.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import torch

from anvil.training.lookahead_distill import (
    PRECISIONS,
    fit,
    forward_pair,
    freeze,
    load_nets,
    same_path,
    store_batches,
    to_device,
)
from anvil.training.lookahead_loss import ANCHORED, lookahead_loss

DATA = Path("/home/tyrathalis/Everything/Projects/Anvil/data")
TEACHER = str(DATA / "training/big-run/iter-405/train/last.pt")
ABILITIES = "data/embeddings/abil-cf2ca6ba-m13-qwen3"


def _moved(student, ref: dict) -> dict:
    """How far the student's parameters sit from `ref`: the largest absolute difference, how many
    tensors differ in value and how many differ in bits."""
    worst, by_value, by_bits, worst_name = 0.0, 0, 0, None
    for name, p in student.named_parameters():
        d = float((p.detach() - ref[name]).abs().max())
        if d > worst:
            worst, worst_name = d, name
        by_value += d > 0
        by_bits += not torch.equal(p.detach().view(torch.int32), ref[name].view(torch.int32))
    return {"max_abs_move": worst, "tensors_moved": by_value, "tensors_bits_changed": by_bits,
            "tensors": len(ref), "worst": worst_name}


def identity(a) -> int:
    out: dict = {"stores": a.stores, "steps": a.steps, "lr": a.lr, "warmup": a.warmup, "batch": a.batch, "runs": {}}
    failed = False
    for precision in a.precision.split(","):
        for exact in (False, True):
            torch.manual_seed(a.seed)
            teacher, student, cfg, _ = load_nets(a.teacher, a.device, a.abilities)
            ref = {n: p.detach().clone() for n, p in student.named_parameters()}
            tref = {n: p.detach().clone() for n, p in teacher.named_parameters()}
            batches = store_batches(a.stores, cfg, a.abilities, "train", a.batch, a.seed, max_games=a.max_games,
                                    workers=a.workers, shuffle_buffer=4096)
            freeze(student, cfg)
            same_path(teacher, student)
            first = to_device(next(iter(batches)), a.device)
            with torch.no_grad():
                t_out, s_out = forward_pair(teacher, student, first, a.device, precision)
            logit_gap = max(float((t_out[k].float() - s_out[k].float()).abs().max()) for k in t_out
                            if isinstance(t_out[k], torch.Tensor) and t_out[k].is_floating_point())
            res = fit(teacher, student, batches, Path(a.out) / f"{precision}-{'after' if exact else 'before'}",
                      cfg, a.abilities, steps=a.steps, lr=a.lr, warmup=a.warmup, precision=precision,
                      device=a.device, exact=exact, save=False, log_every=max(a.steps // 4, 1))
            teacher_moved = _moved(teacher, tref)
            row = {**_moved(student, ref), "teacher_tensors_bits_changed": teacher_moved["tensors_bits_changed"],
                   "teacher_max_abs_move": teacher_moved["max_abs_move"], "logit_gap_at_step_zero": logit_gap,
                   "steps": res["step"], "nonfinite": res["nonfinite"], "trainable": res["trainable"],
                   "guard": res["identity"], "steps_per_s": round(res["steps_per_s"], 2)}
            out["runs"][f"{precision}/{'after' if exact else 'before'}"] = row
            print(f"[identity] {precision} {'exact' if exact else 'ordinary'}: {json.dumps(row)}", flush=True)
            if row["teacher_tensors_bits_changed"]:
                failed = True
            if exact and (row["tensors_bits_changed"] or row["steps"] < a.steps or logit_gap != 0.0):
                failed = True
            del teacher, student, batches
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "identity.json").write_text(json.dumps(out, indent=1) + "\n")
    print("[identity] FAILED" if failed else "[identity] every parameter is bit-identical after the exact fits, "
          "and the teacher after every fit")
    return 1 if failed else 0


def coverage(a) -> int:
    torch.manual_seed(a.seed)
    teacher, student, cfg, _ = load_nets(a.teacher, a.device, a.abilities)
    freeze(student, cfg)
    same_path(teacher, student)
    with torch.no_grad():  # a student a little way from the teacher, so every residual is nonzero
        for p in student.parameters():
            if p.requires_grad:
                p.add_(a.noise * p.std() * torch.randn_like(p) if p.numel() > 1 else a.noise * torch.randn_like(p))
    params = [(n, p) for n, p in student.named_parameters() if p.requires_grad]
    batches = store_batches(a.stores, cfg, a.abilities, "train", a.batch, a.seed, max_games=a.max_games,
                            workers=a.workers, shuffle_buffer=4096)
    # a surface the checkpoint does not serve has no windows in any store
    surfaces = set((cfg.get("surface_tasks") or "").split(","))
    unserved = [name for name in ANCHORED if name.startswith("surf_") and name not in surfaces]
    rows: dict[str, dict] = {name: {"batches": 0, "zero_batches": 0, "choices": 0, "grad_min": None, "grad_max": 0.0,
                                    "top": None} for name in ANCHORED if name not in unserved}
    seen = 0
    for batch in batches:
        seen += 1
        batch = to_device(batch, a.device)
        t_out, s_out = forward_pair(teacher, student, batch, a.device, a.precision)
        _, stats = lookahead_loss(t_out, s_out, batch)
        for name, r in rows.items():
            n = stats.get(name, (0.0, 0.0, 0.0))[1]
            if n == 0 or r["batches"] >= a.per_factor:
                continue
            objective, _ = lookahead_loss(t_out, s_out, batch, only={name})
            grads = torch.autograd.grad(objective, [p for _, p in params], retain_graph=True, allow_unused=True)
            norms = {pn: float(g.norm()) for (pn, _), g in zip(params, grads) if g is not None}
            total = sum(v * v for v in norms.values()) ** 0.5
            if total == 0.0:
                # every choice of the factor in this batch is among candidates the net cannot tell
                # apart (copies of one option): both nets are uniform there under any weights
                r["zero_batches"] += 1
                continue
            r["batches"] += 1
            r["choices"] += int(n)
            r["grad_min"] = total if r["grad_min"] is None else min(r["grad_min"], total)
            r["grad_max"] = max(r["grad_max"], total)
            r["top"] = max(norms, key=lambda name: norms[name])
        if all(r["batches"] >= a.per_factor for r in rows.values()) or seen >= a.max_batches:
            break
    missing = [n for n, r in rows.items() if r["batches"] == 0 and r["zero_batches"] == 0]
    dead = [n for n, r in rows.items() if r["batches"] == 0 and r["zero_batches"] > 0]
    for name, r in rows.items():
        print(f"[coverage] {name}: {json.dumps(r)}")
    print(f"[coverage] {seen} batches; not served by the checkpoint: {unserved or 'none'}; not exercised: "
          f"{missing or 'none'}; never a nonzero gradient: {dead or 'none'}")
    if a.out:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        (Path(a.out) / "coverage.json").write_text(json.dumps(
            {"stores": a.stores, "batches": seen, "batch": a.batch, "precision": a.precision, "noise": a.noise,
             "factors": rows, "not_served": unserved,
             "not_exercised": missing, "zero_gradient": dead}, indent=1) + "\n")
    return 1 if dead or missing else 0


# ---------------------------------------------------------------- the round trip


def _requests(stores: str, per_task: int, max_games: int, seed: int, feat=None):
    """Stored decisions as the worker would send them: (store, game, header, [(task, request)]) a
    game. Each bridged decision of a kept seat becomes a request with its observation and the wire
    history rebuilt from the store, until every task has `per_task` requests from each seat. With
    a featurizer, an ask it finds nothing to decide in (which the server declines) is left out."""
    import random

    from anvil.bridge import server as srv
    from anvil.bridge.featurize import TAG_TASK, store_wire_hist
    from anvil.policy.surfaces import surface_task
    from anvil.store.trajectories import obs_of, open_store
    from anvil.training.scorer_distill import SCORER_METHODS, parse_stores

    pb = srv.pb
    tag_of = {task: tag for tag, task in TAG_TASK.items()}
    have: Counter = Counter()
    for path, seat in parse_stores(stores):
        store = open_store(path)
        games = store.game_indices()
        random.Random(seed).shuffle(games)
        for g in games[:max_games]:
            try:
                traj = store.game(g)
            except Exception as e:  # a quarantined frame (the store's policy)
                if "did not decompress" in str(e):
                    continue
                raise
            reqs = []
            for i, dec in enumerate(traj.decisions):
                if dec.get("by") != "bridge" or (seat is not None and dec.get("p") != seat):
                    continue
                task = SCORER_METHODS.get(dec.get("m") or "") or surface_task(dec)
                if task is None or task not in tag_of or obs_of(dec) is None:
                    continue
                if task == "trigger" and (dec.get("args") or {}).get("isMandatory"):
                    continue
                key = (task, dec.get("p"))
                # a cast with a target or an X counts as its own kind, so the sample holds them
                ret = dec.get("ret")
                plan = ret[0] if task == "priority" and isinstance(ret, list) and ret and isinstance(ret[0], dict) else {}
                if plan.get("tgt"):
                    key = ("priority+target", dec.get("p"))
                if plan.get("x") is not None:
                    key = ("priority+x", dec.get("p"))
                if have[key] >= per_task:
                    continue
                wire = {k: v for k, v in dec.items() if not k.startswith("_") and k != "ret"}
                if "hist" not in wire:
                    wire["hist"] = store_wire_hist(traj.decisions[:i], dec["_pos"])
                if feat is not None:
                    try:
                        feat.example(json.loads(json.dumps(wire)), traj.header, task)
                    except ValueError:
                        continue
                have[key] += 1
                req = pb.DecisionRequest(game_id=f"g{g}", decision_seq=int(dec["s"]), decision_tag=tag_of[task],
                                         observation=json.dumps(wire).encode())
                args = dec.get("args") or {}
                if task == "mull_tuck":
                    req.shape = pb.SELECT_K
                    req.constraints.k = len(ret) if isinstance(ret, list) else 0
                elif task == "number":
                    req.shape = pb.INT_IN_RANGE
                    req.constraints.min, req.constraints.max = int(args.get("min", 0)), int(args.get("max", 0))
                elif task == "surf_mode":
                    req.constraints.repeat = bool(args.get("allowRepeat"))
                reqs.append((key, req))
            if reqs:
                yield path, g, traj.header, reqs
    print(f"[roundtrip] requests by kind and seat: {dict(sorted(have.items(), key=str))}", flush=True)


def _session_msgs(pb, g: int, header: dict, reqs: list):
    yield pb.WorkerMsg(hello=pb.WorkerHello(worker_id="lookahead-roundtrip"))
    yield pb.WorkerMsg(game_start=pb.GameStart(game_id=f"g{g}", seed=int(header.get("seed", 0)) & (2**64 - 1),
                                               header=json.dumps(header).encode()))
    for _, req in reqs:
        yield pb.WorkerMsg(request=req)


def roundtrip(a) -> int:
    from anvil.bridge import server as srv
    from anvil.bridge.featurize import TAG_TASK
    from anvil.encoder.target_mask import apply_target_mask

    pb = srv.pb
    out_dir = Path(a.out)
    student_ckpt = out_dir / "step-0.pt"
    if not (a.live and student_ckpt.exists()):  # a live check reads the checkpoint its server already holds
        teacher, student, cfg, _ = load_nets(a.teacher, a.device, a.abilities)
        freeze(student, cfg)
        fit(teacher, student, [], out_dir, cfg, a.abilities, steps=0, lr=0.0, device=a.device,
            provenance={"teacher": a.teacher, "note": "lookahead_checks roundtrip"})
        del teacher, student
    saved = torch.load(student_ckpt, map_location="cpu", weights_only=False)
    raw = torch.load(a.teacher, map_location="cpu", weights_only=False)
    same = [k for k, v in raw["model"].items() if k in saved["model"] and v.shape == saved["model"][k].shape
            and torch.equal(v.view(torch.int32) if v.dtype == torch.float32 else v,
                            saved["model"][k].view(torch.int32) if v.dtype == torch.float32 else saved["model"][k])]
    report: dict = {
        "checkpoint": str(student_ckpt), "config_abilities": saved["config"].get("abilities"),
        "config_has_alloc_fit": "alloc_fit" in saved["config"],
        "teacher_tensors": len(raw["model"]), "teacher_tensors_bit_identical_in_checkpoint": len(same),
        "config_keys_dropped": sorted(set(raw["config"]) - set(saved["config"])),
        "config_keys_added": sorted(set(saved["config"]) - set(raw["config"])),
    }
    del saved, raw

    if a.live:
        import grpc

        addrs = a.live.split(",")
        stubs = [srv.pb_grpc.DecisionBridgeStub(grpc.insecure_channel(addr)) for addr in addrs]
        ask = [lambda msgs, s=s: s.Session(msgs) for s in stubs]
        backends = None
    else:
        # the teacher is served with the table as an override, the student with its own config's
        backends = [
            srv.ModelBackend(a.teacher, 0.0, device=a.device, abilities=a.abilities, no_carry=True, stats_every=0),
            srv.ModelBackend(str(student_ckpt), 0.0, device=a.device, no_carry=True, stats_every=0),
        ]
        report["student_alloc_served"] = bool(backends[1].alloc_fit)
        tags = (srv.MODEL_TAGS + "," + srv.COMBAT_TAGS + "," + backends[0].surface_tags).split(",")
        servicers = [srv.DecisionServicer("model", tags, backend=b) for b in backends]
        ask = [lambda msgs, s=s: s.Session(msgs, None) for s in servicers]

    games = list(_requests(a.stores, a.per_task, a.max_games, a.seed, backends[0].feat if backends else None))

    def answers_of(side, g, header, reqs) -> list:
        got = [m.response for m in side(_session_msgs(pb, g, header, reqs)) if m.WhichOneof("msg") == "response"]
        if len(got) != len(reqs):
            raise SystemExit(f"[roundtrip] game {g}: {len(reqs)} requests and {len(got)} answers")
        return got

    def tensors_of(be, req, header) -> dict:
        """The ask straight to a backend's net: every output tensor of act()."""
        dec = json.loads(req.observation)
        ex, aux = be.feat.example(dec, header, TAG_TASK[req.decision_tag])
        apply_target_mask(ex, aux, mask=be.target_mask, prune=be.prune_unfit)
        return {k: v for k, v in be.batcher.submit(ex, 0.0, None).items() if isinstance(v, torch.Tensor)}

    def gap_of(x: dict, y: dict) -> tuple[list[str], float]:
        keys, worst = [], 0.0
        for k, v in x.items():
            if not torch.equal(v, y[k]):
                keys.append(k)
            if v.is_floating_point():
                d = (v.float() - y[k].float()).abs()
                d = d[torch.isfinite(d)]
                worst = max(worst, float(d.max()) if d.numel() else 0.0)
        return keys, worst

    def one_pass() -> dict:
        n, declined, answers_differ, tensors_differ = Counter(), 0, Counter(), Counter()
        gap = self_gap = 0.0
        self_differ = 0
        for _, g, header, reqs in games:
            r_t, r_s = (answers_of(side, g, header, reqs) for side in ask)
            for (key, req), r0, r1 in zip(reqs, r_t, r_s):
                n[key] += 1
                declined += bool(r0.fallback) + bool(r1.fallback)
                if r0.SerializeToString(deterministic=True) != r1.SerializeToString(deterministic=True):
                    answers_differ[f"{key[0]}:seat{key[1]}"] += 1
                if backends is None:
                    continue
                t1, s1, t2 = (tensors_of(be, req, header) for be in (backends[0], backends[1], backends[0]))
                keys, worst = gap_of(t1, s1)
                gap = max(gap, worst)
                for k in keys:
                    tensors_differ[k] += 1
                keys, worst = gap_of(t1, t2)  # the teacher asked twice: the server's own noise
                self_gap = max(self_gap, worst)
                self_differ += bool(keys)
        return {"asks": {f"{k[0]}:seat{k[1]}": v for k, v in sorted(n.items(), key=str)}, "asks_total": sum(n.values()),
                "declined": declined, "answers_differ": dict(answers_differ), "tensors_differ": dict(tensors_differ),
                "max_output_gap": gap, "teacher_twice_asks_differ": self_differ, "teacher_twice_max_gap": self_gap}

    if a.live:
        live = one_pass()
        report.update({"mode": "live " + a.live, **live})
        ok = not live["answers_differ"] and live["declined"] < live["asks_total"]
    else:
        # Two passes. The first is the server as it runs: its forward is not deterministic (the
        # assembler's scatter_add), so the teacher asked twice shows the noise an equal student is
        # read against. The second turns torch's deterministic algorithms on, and there the two
        # nets' outputs are compared bit for bit.
        torch.use_deterministic_algorithms(False)
        as_served = one_pass()
        torch.use_deterministic_algorithms(True, warn_only=True)
        exact = one_pass()
        report.update({"mode": "in process", "as_served": as_served, "deterministic": exact})
        # the as-served pass is held to its answers; its output gap is reported beside the
        # teacher's own and is not a verdict, both being the largest of a few noisy asks
        ok = (not exact["answers_differ"] and not exact["tensors_differ"] and not exact["declined"]
              and exact["asks_total"] > 0 and not as_served["answers_differ"] and not as_served["declined"])
    ok = (ok and not report["config_has_alloc_fit"]
          and report["teacher_tensors_bit_identical_in_checkpoint"] == report["teacher_tensors"])
    report["ok"] = bool(ok)
    (out_dir / ("roundtrip-live.json" if a.live else "roundtrip.json")).write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
    print("[roundtrip] identical logits and answers" if ok else "[roundtrip] FAILED")
    return 0 if ok else 1


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("identity", "coverage", "roundtrip"):
        p = sub.add_parser(name)
        p.add_argument("--teacher", default=TEACHER)
        p.add_argument("--abilities", default=ABILITIES)
        p.add_argument("--stores", required=True)
        p.add_argument("--out", default=None)
        p.add_argument("--device", default="cuda")
        p.add_argument("--seed", type=int, default=0)
        # coverage keeps every factor's graph for one batch at a time, and identity runs fp32 too: 32 and 64
        # fit in either precision (fp32 at 256 needs more than 20 GB on combat-heavy batches)
        p.add_argument("--batch", type=int, default={"coverage": 32, "identity": 64}.get(name, 256))
        p.add_argument("--workers", type=int, default=12)
        p.add_argument("--max-games", type=int, default=None)
        if name == "identity":
            p.add_argument("--steps", type=int, default=200)
            p.add_argument("--lr", type=float, default=3e-5)
            p.add_argument("--warmup", type=int, default=150)
            p.add_argument("--precision", default=",".join(PRECISIONS))
        if name == "coverage":
            p.add_argument("--precision", default="bf16", choices=PRECISIONS)
            p.add_argument("--noise", type=float, default=0.01, help="the perturbation, in each tensor's own spread")
            p.add_argument("--per-factor", type=int, default=3, help="batches to try each factor on")
            p.add_argument("--max-batches", type=int, default=400)
        if name == "roundtrip":
            p.add_argument("--per-task", type=int, default=40, help="asks of each kind from each seat")
            p.add_argument("--live", default=None, metavar="TEACHER_ADDR,STUDENT_ADDR")
    a = ap.parse_args()
    if a.cmd in ("identity", "roundtrip") and not a.out:
        ap.error(f"{a.cmd} needs --out")
    if a.cmd == "roundtrip" and a.max_games is None:
        a.max_games = 40
    sys.exit({"identity": identity, "coverage": coverage, "roundtrip": roundtrip}[a.cmd](a))


if __name__ == "__main__":
    main()
