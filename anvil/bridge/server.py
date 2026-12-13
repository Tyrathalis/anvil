"""Anvil decision server: answers DecisionBridge sessions over gRPC.

Modes:
- echo   -- echo the worker's pre-drawn answer back (bridge-tax instrument:
            gRPC-arm games are bit-identical to local-arm games, so the
            throughput delta isolates serialization + transport).
- random -- answer uniformly at random server-side, seeded per game from
            GameStart.seed (deterministic per seed).
- model  -- featurize the wire observation (same code path as the training
            loader), run AnvilNet.act, answer. --ckpt required; --pass-delta
            is the calibration arm knob (pass_calibration.json "delta").

What the model mode serves follows the checkpoint. MODEL_TAGS are always
served. Combat, payment and the decision surfaces are served only when the
checkpoint carries those trained heads (COMBAT_TAGS, PAY_TAGS, SURFACE_TAGS).
The search-leaf value ask and the allocation ask ride every model server
(VALUE_TAG, ALLOC_TAG; the allocation ask is declined without a fit record).
--certify-rate adds inline certification (CERTIFY_TAG). --tags overrides the
list. The target decoder serves masked unless --no-target-mask (ADR-0122).
--sample serves the behavior policy and writes its records to --mu-out.

Run: uv run python -m anvil.bridge.server [--port 50051] [--mode echo]
     [--tags mtg.priority,mtg.mulligan_keep,...]
     [--ckpt <last.pt> --pass-delta 0.0] [--servers N]

One bidirectional stream per worker; one outstanding request per stream by
construction (the worker's game thread blocks), so the servicer is a plain
loop. Worker streams featurize in parallel and one batcher thread runs the
model on micro-batches (`_Batcher`; --max-batch, --window-ms). SIGTERM and
Ctrl-C both end in the stats line and the counts dump.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import signal
import sys
import threading
import time
from collections import Counter
from concurrent import futures
from pathlib import Path

import grpc

from anvil.bridge.certify import CERTIFY_TAG, Certifier
from anvil.bridge.pb import anvil_bridge_pb2 as pb
from anvil.bridge.pb import anvil_bridge_pb2_grpc as pb_grpc
from anvil.encoder.target_mask import apply_target_mask
from anvil.torch.utils import get_torch_device

# The search-leaf value ask (ADR-0101 §1). The worker sends the
# leaf window's peek record (obs + opts + the copy session's hist) under this
# tag with INT_IN_RANGE [0, 1e6]; the answer is the MASKED value head's win
# probability for the peek's seat in micro-units (information-set principle:
# the policy checkpoint's own head on the seat's own observation; full-vis
# never serves). Search-copy sessions (game_id "g<i>.s<w>r<r>o<c>") are
# served GREEDY (argmax, no noise, no mu) whatever the server's sampling mode
# — fork A's "intermediate decisions played greedily by both seats".
VALUE_TAG = "anvil.value"
# The allocation ask (ADR-0109 item 2) — the worker's search directive
# asks P(the search acts here) at every candidate window; served only from a
# checkpoint carrying an alloc_fit record (else declined: the worker searches
# at its uniform rate, by=unserved)
ALLOC_TAG = "anvil.alloc"
# a parity diagnostic: ANVIL_WIRE_DUMP=<path> appends every ask's raw
# wire observation + header as one JSON line (off unless set)
_WIRE_DUMP = open(os.environ["ANVIL_WIRE_DUMP"], "a", buffering=1) if os.environ.get("ANVIL_WIRE_DUMP") else None


def is_search_session(game_id: str) -> bool:
    return ".s" in game_id

PROTOCOL_VERSION = 0
DEFAULT_TAGS = "mtg.priority,mtg.mulligan_keep,mtg.mulligan_tuck,mtg.trigger,mtg.binary,mtg.number"
# mtg.mulligan_tuck is served by the target decoder (ADR-0105)
MODEL_TAGS = "mtg.priority,mtg.mulligan_keep,mtg.mulligan_tuck,mtg.trigger,mtg.binary,mtg.number"
# advertised only when the checkpoint carries TRAINED combat heads —
# load_compat fresh-inits them for pre-D5 checkpoints, which must never serve
COMBAT_TAGS = "mtg.attack,mtg.block"
# advertised only when the checkpoint carries the pay_ params (M9 rung 3) —
# pre-M9 checkpoints must decline so the worker's echo answers AUTO
PAY_TAGS = "mtg.pay_mana_class"
# ADR-0105: served only by a checkpoint whose surface decoder
# was fitted (surf_ params present; the has_pay never-serve-fresh-init rule)
SURFACE_TAGS = "mtg.surface.entity_one,mtg.surface.entity_set,mtg.surface.mode,mtg.surface.order,mtg.surface.damage,mtg.surface.target"
_HOST_ID = re.compile(r"\((\d+)\)$")  # "Name (id)" labels (mirrors featurize._HOST_ID)
def decode_player_ref(pos: int, seats: list[int]) -> int:
    """A target decoder player position -> the registered seat the engine
    indexes (ADR-0116). Out-of-range positions raise: the realizer would
    otherwise resolve a dangling ref silently."""
    if pos < 0 or pos >= len(seats):
        raise ValueError(f"player position {pos} outside the seat list {seats}")
    return int(seats[pos])


def check_player_target_convention(cfg: dict, where: str) -> str:
    """Refuse a checkpoint trained under a DIFFERENT player-position
    convention; warn once on a legacy checkpoint that records none (its
    target head learned the pre-09-21 mixed label and is served through the
    corrected decode until refit — ADR-0116)."""
    from anvil.encoder.transform import PLAYER_TARGET_CONVENTION

    conv = cfg.get("player_target_convention")
    if conv is None:
        print(f"[ckpt] {where}: no player_target_convention recorded — a legacy target head "
              f"(registered-index labels); served through the {PLAYER_TARGET_CONVENTION} decode; "
              f"refit before relying on its player targets", flush=True)
        return "legacy"
    if conv != PLAYER_TARGET_CONVENTION:
        raise RuntimeError(f"{where}: player_target_convention {conv!r} != this code's "
                           f"{PLAYER_TARGET_CONVENTION!r}; refusing to serve or train from it")
    return conv


SURFACE_TAG_OF_TASK = {"surf_one": "mtg.surface.entity_one", "surf_set": "mtg.surface.entity_set",
                       "surf_mode": "mtg.surface.mode", "surf_order": "mtg.surface.order",
                       "surf_damage": "mtg.surface.damage", "surf_target": "mtg.surface.target"}


SLOW_ASK_S = 2.0  # an answer slower than this prints one SLOW ASK line (--slow-ask-ms)
SLOW_LINE_CAP = 200  # per process and per kind; one notice when the cap is reached


class AskClock:
    """Phase marks for one ask on its stream thread. `answer()` marks the end
    of each phase; the servicer prints `line()` when the whole answer was
    slow. The forward is one phase of several: the featurizer and the
    schedule hooks run on the stream thread, outside the batcher, so a stall
    there never shows in the batcher's stats."""

    __slots__ = ("t0", "marks")

    def __init__(self) -> None:
        self.t0 = time.monotonic()
        self.marks: list[tuple[str, float]] = []

    def mark(self, phase: str) -> None:
        self.marks.append((phase, time.monotonic()))

    def total(self) -> float:
        return time.monotonic() - self.t0

    def line(self, what: str) -> str:
        parts, prev = [], self.t0
        for phase, t in self.marks:
            parts.append(f"{phase} {t - prev:.2f}")
            prev = t
        tail = time.monotonic() - prev
        if tail >= 0.01 or not parts:
            parts.append(f"rest {tail:.2f}")
        return f"SLOW ASK {what}: {self.total():.1f}s ({', '.join(parts)})"


class _Batcher:
    """GPU micro-batching (D6 groundwork): worker streams featurize in
    parallel and submit examples here; one thread drains up to max_batch
    items inside window_ms, collates, runs a single act(), and hands each
    caller a per-item view (batch dim kept, so answer translation indexes
    [0] unchanged). Measured motivation: batch-1 tops out at 59 rps — below
    the ~81 rps both-seats-bridged self-play needs at w=8. pass_delta rides
    per item as a (B,1) tensor (mixed priority/other batches). The batcher
    thread is the sole GPU user; the old per-request lock is gone."""

    def __init__(
        self,
        net,
        torch_mod,
        device: str,
        counts: Counter,
        max_batch: int = 16,
        window_ms: float = 3.0,
        temperature: float = 1.0,
        autocast: bool = True,
        stats_every: float = 60.0,
        slow_forward_s: float = SLOW_ASK_S,
    ):
        import queue

        # one batch slower than this prints a SLOW FORWARD line with its size
        # and phase times (0 = off); the stats line only carries the mean
        self.slow_forward_s = slow_forward_s
        self._slow_lines = 0
        self._phase = (0.0, 0.0)  # the last group's (collate + to-device, act) seconds
        self.net = net
        self.torch = torch_mod
        self.device = device
        # bf16 autocast around the forward (off: --no-autocast — a device
        # without a bf16 path, e.g. the Mac users' mps/cpu serve)
        self.autocast = autocast
        self.counts = counts
        self.max_batch = max_batch
        self.window_ms = window_ms
        self.temperature = temperature
        self.q: "queue.Queue[dict]" = queue.Queue()
        self._queue_mod = queue
        # M10 v2: run the greedy emission decode in act() (set by the
        # backend when the ckpt carries sched params; per-window use is the
        # SchedServe's decision — the decode itself is cheap pointer steps)
        self.sched_decode = False
        # occupancy telemetry — queue wait per item (put -> drained), items
        # per batch, queue depth at each drain — and a periodic
        # `[server] stats` line so a driver can see saturation in the log
        self._stat_lock = threading.Lock()
        self._waits: list[float] = []
        self._items = 0
        self._batches = 0
        self._depth_max = 0
        self._forward_s = 0.0
        self.stats_every = stats_every
        threading.Thread(target=self._loop, daemon=True, name="gpu-batcher").start()
        if stats_every and stats_every > 0:
            threading.Thread(target=self._stats_loop, daemon=True, name="gpu-stats").start()

    def _stats_loop(self) -> None:
        # ONE `stats: idle` line when the server goes idle, then silence until work
        # resumes. This log sits under the launcher's stall tick (the loop's
        # iter-K/server.log, a read's <name>-arm-server.log), and an idle line every
        # minute would keep the newest-file tick fresh through any generation hang —
        # a wedged worker fleet would read as a live run for as long as its servers were up.
        # A busy window always prints: asks served are work, and the line says how much.
        idle = False
        while True:
            time.sleep(self.stats_every)
            line = self.stats_line(reset=True)
            was_idle, idle = idle, line == "stats: idle"
            if idle and was_idle:
                continue
            print("[server] " + line, flush=True)

    def stats_line(self, reset: bool = False) -> str:
        with self._stat_lock:
            waits = sorted(self._waits)
            items, batches, depth, fwd = self._items, self._batches, self._depth_max, self._forward_s
            if reset:
                self._waits, self._items, self._batches, self._depth_max, self._forward_s = [], 0, 0, 0, 0.0
        if not batches:
            return "stats: idle"
        p = lambda q: waits[min(int(q * len(waits)), len(waits) - 1)] * 1000 if waits else 0.0
        return (
            f"stats: {items} asks in {self.stats_every:.0f}s ({items / self.stats_every:.0f} rps), "
            f"mean batch {items / batches:.2f}, wait p50 {p(0.5):.1f} / p90 {p(0.9):.1f} / "
            f"p99 {p(0.99):.1f} ms, forward {fwd / batches * 1000:.1f} ms/batch "
            f"({fwd / self.stats_every * 100:.0f}% busy), queue max {depth}"
        )

    def submit(self, ex: dict, pass_delta: float, noise: "dict | None" = None) -> dict:
        slot = {"ex": ex, "pd": pass_delta, "nz": noise, "ev": threading.Event(), "t": time.monotonic()}
        self.q.put(slot)
        slot["ev"].wait()
        if "err" in slot:
            raise slot["err"]
        return slot["out"]

    def _forward_group(self, slots: list, collate, pad_noise) -> None:
        """One act() over `slots` (all sampled or all greedy); each slot gets
        its per-item view. An exception marks every slot of the group."""
        import contextlib

        t0 = t1 = time.monotonic()
        try:
            batch = {k: v.to(self.device) for k, v in collate([s["ex"] for s in slots]).items()}
            t1 = time.monotonic()
            pd = self.torch.tensor(
                [[s["pd"]] for s in slots], device=self.device, dtype=self.torch.float32
            )
            nz = (
                pad_noise([s["nz"] for s in slots], batch, self.device)
                if slots[0]["nz"] is not None
                else None
            )
            amp = (
                self.torch.autocast(self.device, dtype=self.torch.bfloat16)
                if self.autocast
                else contextlib.nullcontext()
            )
            with amp:
                out = self.net.act(
                    batch,
                    pass_delta=pd,
                    noise=nz,
                    temperature=self.temperature,
                    sched_decode=self.sched_decode,
                )
            for i, s in enumerate(slots):
                # per-item views keep the batch dim; scalars are shared
                # (n_ent/stop_idx are batch-padded dims by construction)
                s["out"] = {
                    k: (v[i : i + 1] if self.torch.is_tensor(v) else v) for k, v in out.items()
                }
        except Exception as e:
            for s in slots:
                s["err"] = e
        finally:
            c, a = self._phase
            self._phase = (c + t1 - t0, a + time.monotonic() - t1)

    def _slow_forward_line(self, slots: list, dt: float, depth: int) -> "str | None":
        """The SLOW FORWARD line for one batch, or None (fast, off, capped)."""
        if not self.slow_forward_s or dt < self.slow_forward_s or self._slow_lines > SLOW_LINE_CAP:
            return None
        self._slow_lines += 1
        if self._slow_lines > SLOW_LINE_CAP:
            return f"SLOW FORWARD: {SLOW_LINE_CAP} lines printed, further ones suppressed"
        tasks: Counter = Counter()
        for s in slots:
            t = s["ex"].get("task") if isinstance(s["ex"], dict) else None
            tasks[int(t) if t is not None else -1] += 1
        ents = [int(s["ex"]["entities"].shape[0]) for s in slots
                if isinstance(s["ex"], dict) and "entities" in s["ex"]]
        collate_s, act_s = self._phase
        return (
            f"SLOW FORWARD: {dt:.1f}s batch {len(slots)} (collate {collate_s:.2f}, act {act_s:.2f}, "
            f"other {max(dt - collate_s - act_s, 0.0):.2f}), tasks {dict(sorted(tasks.items()))}, "
            f"max entities {max(ents) if ents else 0}, queue behind {depth}"
        )

    def _loop(self) -> None:
        from anvil.policy.sampling import pad_noise
        from anvil.training.dataset import collate

        queue = self._queue_mod
        while True:
            slots = [self.q.get()]
            deadline = time.monotonic() + self.window_ms / 1000
            while len(slots) < self.max_batch:
                t = deadline - time.monotonic()
                if t <= 0:
                    break
                try:
                    slots.append(self.q.get(timeout=t))
                except queue.Empty:
                    break
            self.counts[f"gpu_batch_{min(len(slots), 16)}"] += 1
            now = time.monotonic()
            with self._stat_lock:
                self._waits.extend(now - s["t"] for s in slots)
                self._items += len(slots)
                self._batches += 1
                self._depth_max = max(self._depth_max, self.q.qsize())
            self._phase = (0.0, 0.0)
            try:
                # ADR-0113: a sampled server's queue MIXES sampled mainline
                # asks with greedy ones (the search copies, the value /
                # allocation wire, the tuck and surface tags), so noise is per
                # group, not per batch — one forward per group. An all-or-none
                # rule would run a whole batch greedy off its first slot, or
                # pad over a None, and every sampled answer in it would decline
                groups = [
                    [s for s in slots if s["nz"] is not None],
                    [s for s in slots if s["nz"] is None],
                ]
                for group in groups:
                    if group:
                        self._forward_group(group, collate, pad_noise)
            except Exception as e:
                for s in slots:
                    if "out" not in s:
                        s["err"] = e
            finally:
                dt = time.monotonic() - now
                with self._stat_lock:
                    self._forward_s += dt
                for s in slots:
                    s["ev"].set()
                line = self._slow_forward_line(slots, dt, self.q.qsize())
                if line:
                    print("[server] " + line, flush=True)


def complete_tuck(decoded: list[int], n_hand: int, k: int) -> tuple[list[int], int]:
    """The mulligan tuck's k hand indices: the decoder's picks first, then hand
    order for any it left unfilled. Returns the indices (fewer than k when the
    hand is too small) and how many of them hand order supplied."""
    idxs = list(decoded[:k])
    for i in range(n_hand):
        if len(idxs) >= k:
            break
        if i not in idxs:
            idxs.append(i)
    return idxs, len(idxs) - min(len(decoded), k)


class ModelBackend:
    """Loads a D7 checkpoint and answers decisions. Import of torch/model
    machinery is deferred to here so echo/random sessions stay lightweight."""

    def __init__(
        self,
        ckpt_path: str,
        pass_delta: float,
        device: str = "cuda",
        sample: bool = False,
        temperature: float = 1.0,
        pay_bar: "float | None" = None,
        pay_gate: "float | None" = None,
        serve_init_pay: bool = False,
        mu_path: "str | None" = None,
        instrument: bool = False,
        sched_binding: str = "off",
        bind_trace: "str | None" = None,
        empty_rev: str = "hold",
        land_first: bool = True,
        bind_slots: int = 0,
        empty_emit: str = "hold",
        sched_basis: str = "legal",
        ability_table: "str | None" = None,
        abilities: "str | None" = None,
        no_carry: bool = False,
        confirm_yes: bool = False,
        autocast: bool = True,
        max_batch: int = 16,
        window_ms: float = 3.0,
        stats_every: float = 60.0,
        target_mask: bool = True,
        prune_unfit: bool = False,
        slow_ask_s: float = SLOW_ASK_S,
    ):
        if confirm_yes and sample:
            # the behaviour record is written from the net's own answer, before the
            # override, so it would name an action the server did not return
            raise ValueError("confirm_yes forces an answer the mu record would not show: not with sample")
        import torch

        from anvil.bridge.featurize import Featurizer
        from anvil.training.dataset import default_methods
        from anvil.training.train import build_net

        self.torch = torch
        ckpt = torch.load(ckpt_path, map_location=device, weights_only=False)
        cfg = ckpt["config"]
        check_player_target_convention(cfg, str(ckpt_path))
        # sa_vocab_size absent = pre-D2 host-level checkpoint: the model has
        # no SA descriptor and answers host_level=True (Java runs the full
        # disambiguation ladder). D2+ checkpoints name the SA themselves.
        self.n_sa = cfg.get("sa_vocab_size", 0)
        # trained combat heads present? (D5 checkpoints; pre-D5 ones get
        # fresh-init heads from load_compat and must not serve combat tags)
        self.has_combat = any(k.startswith(("atk_", "blk_", "cmb_")) for k in ckpt["model"])
        # pay_ params present? (M9 rung 3; same never-serve-fresh-init rule —
        # except pay_bias's +2.0 init is BY DESIGN safe, so the gate is about
        # the untrained pointer keys, not the bias)
        # ADR-0104: the never-serve-fresh-init rule covers the pay head —
        # serving the +2.0-init head costs strength (measured 2.56 ± 1.88pp:
        # its pointer residuals deviate on 2.7% of windows, inside every
        # search copy too); the tag is advertised only for a FITTED head (the
        # checkpoint's pay_fit record, written by anvil.training.pay_fit
        # --build), or under --serve-init-pay for an explicit ablation arm
        self.has_pay = any(k.startswith("pay_") for k in ckpt["model"]) and (
            "pay_fit" in ckpt.get("config", {}) or serve_init_pay
        )
        # a fitted surface decoder (surface_fit --build records
        # the tasks + the ability table stem in the config)
        # the tags advertised = the shapes the checkpoint was fitted on
        # (surface_fit --build records them): a shape never fitted is never served
        self.surface_tags = ",".join(
            SURFACE_TAG_OF_TASK[t] for t in str(cfg.get("surface_tasks") or "").split(",") if t in SURFACE_TAG_OF_TASK
        )
        self.has_surf = bool(cfg.get("surface_tasks")) and any(
            k.startswith("surf_task_emb") for k in ckpt["model"]
        )
        # plan-carry params present? (M9 D6; the graft ckpt saves them even at
        # zero-init, so the carry activates exactly when the ckpt was built
        # for it — the has_pay/never-serve-fresh-init convention)
        self.carry_plan = any(
            k.startswith(("plan_", "assemble.plan_proj")) for k in ckpt["model"]
        )
        # M10 v2 schedule-carry params present? (m10-build-spec §3; the same
        # graft-saves-them-at-init convention as carry_plan)
        self.carry_sched = any(
            k.startswith(("sched_", "assemble.sched_")) for k in ckpt["model"]
        )
        # a diagnostic: every confirmTrigger ask is answered yes (registry O-080)
        self.confirm_yes = confirm_yes
        if no_carry:
            # the scorer pilot's carry read: the net is served as the pilot's
            # teacher was run, with no plan vector and no schedule tokens
            self.carry_plan = False
            self.carry_sched = False
        if cfg.get("arch") == "scorer":
            # the v2 scorer pilot's net (anvil.policy.scorer): every decision is
            # the one scorer, so its parameters carry no head prefixes to read.
            # It serves combat and the shapes its config names; it has no plan
            # latent and no schedule to carry.
            self.has_combat = True
            self.has_surf = bool(cfg.get("surface_tasks"))
            self.carry_plan = False
            self.carry_sched = False
        self.net = build_net(
            cfg["embed"], cfg["pool_manifest"], len(default_methods()), n_sa=self.n_sa,
            arch=cfg.get("arch"),
        ).to(device)
        self.net.load_compat(ckpt["model"])
        self.net.eval()
        abil_stem = None
        if self.has_surf:
            from anvil.policy.surfaces import AbilityCache

            # --abilities overrides the ckpt config's stem (ADR-0110: a superset
            # table whose base rows are byte-identical serves an older build with
            # the keys the merge added; the loader and the net share the cache)
            abil_stem = str(Path(abilities or cfg["abilities"]))
            if not Path(abil_stem).is_absolute():
                abil_stem = str(Path(__file__).resolve().parents[2] / abil_stem)
            self.net.set_ability_table(AbilityCache(abil_stem).vectors)
            print(f"[server] ability table {abil_stem}" + (" (override)" if abilities else ""), flush=True)
        self.feat = Featurizer(
            cfg["embed"], default_methods(),
            ability_table=ability_table if sched_basis == "hand" else None,
            abilities=abil_stem,
        )
        if self.n_sa and self.n_sa != len(self.feat.sa_vocab):
            raise ValueError(
                f"checkpoint sa_vocab_size {self.n_sa} != pinned sa_vocab "
                f"{len(self.feat.sa_vocab)} — serve/train vocab skew"
            )
        self.pass_delta = pass_delta
        # ADR-0122: the target pointer masked to the chosen option's legal-
        # target union (off = the paired read's control arm); the unfit prune
        # drops candidates the fork says cannot fit. The prune is not composed
        # with sched binding (bind() replaces cand_allow after it).
        self.target_mask = target_mask
        self.prune_unfit = prune_unfit
        if prune_unfit and sched_binding != "off":
            raise ValueError("--prune-unfit is not composed with --sched-binding (bind replaces cand_allow)")
        self.device = device
        self.counts: Counter[str] = Counter()
        self.batcher = _Batcher(
            self.net, torch, device, self.counts, max_batch=max_batch, window_ms=window_ms,
            temperature=temperature, autocast=autocast, stats_every=stats_every,
            slow_forward_s=slow_ask_s,
        )
        # sampling mode (M2 D6): Gumbel-max instead of argmax, behavior-policy
        # record per answered decision -> mu.jsonl, joined at ingest on (g, s)
        self.sample = sample
        from anvil.policy.sampling import sampled_tasks

        self.sampled_tasks = sampled_tasks()
        self.temperature = temperature
        # ADR-0105: the payment margin bar (log-prob units; None = off)
        self.pay_bar = pay_bar
        # the deviation gate (ADR-0105): a served goal stands
        # only where the fitted gate's P(positive window) clears p*; requires a
        # checkpoint whose pay_fit record fitted the gate (an unfitted gate
        # sits at the base rate and would silence every deviation)
        # the allocation head serves only with its fit record
        self.alloc_fit = ckpt.get("config", {}).get("alloc_fit")
        if self.alloc_fit:
            print(f"[server] alloc head: fitted ({self.alloc_fit.get('n')} windows, "
                  f"AUC {self.alloc_fit.get('auc_oof')}) — anvil.alloc served")
        else:
            print("[server] alloc head: no alloc_fit record — anvil.alloc declined (uniform rate)")
        self.pay_gate = pay_gate
        if pay_gate is not None and not ckpt.get("config", {}).get("pay_fit", {}).get("gate"):
            raise ValueError("--pay-gate needs a checkpoint whose pay_fit record fitted the gate")
        self.serve_init_pay = serve_init_pay
        # M7 forced-branch instrument mode: wire-only fork sessions (g=-1)
        # may be SAMPLED without mu records — forced-branch completions are
        # measurement, never training data (m7-plan D2 pin 3). Off, the
        # standing guard below raises as before.
        self.instrument = instrument
        # D6 plan carry (m9-d6-plan-latent-spec §3): {(g, seat): (turn, vec)}.
        # Emission = the first request of a (g, seat, turn) group (has_plan=0,
        # the emitted out["plan"] is cached); later same-turn requests feed it
        # back (has_plan=1). Wire-only fork headers (g<0) never carry — their
        # g collides across streams. Capped FIFO: finished games just age out.
        self.plan_carry: dict[tuple, tuple] = {}
        self.plan_lock = threading.Lock()
        self._plan_cap = 4096
        # M10 v2 discrete schedule carry (revise-on-trigger; sched_serve.py)
        self.sched_serve = None
        self.sched_binding = sched_binding
        # ADR-0094 diagnostics: one JSON line per BOUND window (wire
        # sessions included — they never write mu), for the adjudication
        # of a day-zero read: what did binding mask, under which plan
        self.bind_trace = open(bind_trace, "a", buffering=1) if bind_trace else None
        if self.carry_sched:
            from anvil.bridge.sched_serve import SchedServe

            self.sched_serve = SchedServe(
                self.feat, binding=sched_binding, empty_rev=empty_rev,
                land_first=land_first, bind_slots=bind_slots, empty_emit=empty_emit,
                basis=sched_basis,
            )
            self.batcher.sched_decode = True
        elif sched_binding != "off":
            print(
                f"[server] WARNING: --sched-binding {sched_binding} on a ckpt "
                "without schedule params — no schedule, nothing binds"
            )
        self.mu_file = None
        self.fork_mu_file = None
        self.mu_lock = threading.Lock()
        if sample:
            if not mu_path:
                raise ValueError("--sample requires --mu-out")
            self.mu_file = open(mu_path, "a", buffering=1)
            if instrument:
                # Forced asks on fork copies (the option-against-option read, 12-08): one row per
                # ask with the picked option's label and its log-probability among the options
                # offered. Never training data; the main log stays mainline-only.
                self.fork_mu_file = open(str(mu_path) + ".forced", "a", buffering=1)
            self.mu_file.write(
                json.dumps(
                    {
                        "k": "meta",
                        "ckpt": str(ckpt_path),
                        "step": ckpt.get("step"),
                        "pass_delta": pass_delta,
                        "temperature": temperature,
                    }
                )
                + "\n"
            )
        print(
            f"[server] model {ckpt_path} step={ckpt.get('step')} "
            f"pass_delta={pass_delta} device={device} "
            f"sample={sample} temperature={temperature} "
            f"target_mask={target_mask} prune_unfit={prune_unfit} "
            f"sched_binding={sched_binding if self.carry_sched else 'n/a'} "
            f"micro-batch<= {self.batcher.max_batch} window {self.batcher.window_ms}ms"
        )

    def warmup(self, n: int = 3) -> None:
        """Cold-start guard (ADR-0094 hazard list): the first forward pays
        CUDA/cuDNN/autocast initialization (seconds), and under batched
        serving every worker's first request lands in that one micro-batch
        — 8 workers x 1 deadline miss = the poison wave (heuristic fallback
        on the emission window; under binding a whole turn plays natural).
        Runs n synthetic priority windows through the batcher before the
        port opens. Best-effort: a featurizer error here is logged, never
        fatal (the wave is a QoS hazard, not a correctness one).

        The synthetic windows go to the batcher directly, so they do not
        cover the stream-thread hooks of `answer()`. The one slow lazy load
        among those is the schedule surface's card table (every Forge card
        script, parsed); a checkpoint that carries the schedule builds it
        here, before the first real own-turn window asks for it."""
        if getattr(self, "sched_serve", None) is not None:
            t0 = time.monotonic()
            try:
                from anvil.training.sched_targets import card_table

                n_cards = len(card_table())
                print(f"[server] warm-up: card table {n_cards} entries in {time.monotonic() - t0:.2f}s")
            except Exception as e:  # noqa: BLE001 — best-effort, as below
                print(f"[server] warm-up: card table skipped: {e!r}")
        dec = {
            "p": 0, "t": 1, "s": 0, "m": "chooseSpellAbilityToPlay",
            "obs": {
                "glob": {"turn": 1, "ph": "MAIN1", "ap": 0},
                "players": [{"life": 40, "hand": 7, "lib": 92, "lands": 0},
                            {"life": 40, "hand": 7, "lib": 92, "lands": 0}],
                # one visible entity: a zero-entity window has no entity
                # axis for the trunk's gathers (setStorage on size 0)
                "ents": [{"e": 1, "n": "Plains", "z": "hand", "c": 0}],
            },
            "opts": [{"e": -1, "sa": "Pass"}, {"e": 1, "sa": "Play Plains", "kind": "land"}],
            "hist": [],
        }
        from anvil.store.trajectories import OBS_SCHEMA_VERSION as _SV

        header = {"k": "game", "sv": _SV, "g": -1, "seed": 0, "fmt": "Commander",
                  "players": [{"name": "warmup-0"}, {"name": "warmup-1"}]}
        t0 = time.monotonic()
        try:
            ex, _aux = self.feat.example(dec, header, "priority")
            for _ in range(n):
                self.batcher.submit(ex, 0.0, None)
            print(f"[server] warm-up: {n} forwards in {time.monotonic() - t0:.2f}s")
        except Exception as e:  # noqa: BLE001 — best-effort by design
            print(f"[server] warm-up skipped: {e!r}")

    def value(self, req: pb.DecisionRequest, header: dict | None) -> pb.DecisionResponse | None:
        """anvil.value: the masked head's win probability for the peek's seat,
        in micro-units on the INT_IN_RANGE answer. None = decline (NaN at the
        worker, the leaf is counted "unserved")."""
        if not req.observation or header is None:
            return None
        dec = json.loads(req.observation)
        ex, _aux = self.feat.example(dec, header, "priority")
        out = self.batcher.submit(ex, 0.0, None)
        win = float(out["win"][0])
        self.counts["value"] += 1
        resp = pb.DecisionResponse(decision_seq=req.decision_seq)
        resp.value = int(round(max(0.0, min(1.0, win)) * 1_000_000))
        return resp

    def alloc(self, req: pb.DecisionRequest, header: dict | None) -> pb.DecisionResponse | None:
        """anvil.alloc: the allocation head's P(the search acts at
        this window) for the peek's seat, micro-units on the INT_IN_RANGE
        answer. None = decline (no fit record / no observation): the worker
        searches at its uniform rate and tags the window unserved."""
        if not self.alloc_fit or not req.observation or header is None:
            return None
        dec = json.loads(req.observation)
        ex, _aux = self.feat.example(dec, header, "priority")
        out = self.batcher.submit(ex, 0.0, None)
        p = float(out["alloc"][0])
        self.counts["alloc"] += 1
        resp = pb.DecisionResponse(decision_seq=req.decision_seq)
        resp.value = int(round(max(0.0, min(1.0, p)) * 1_000_000))
        return resp

    def answer(
        self,
        req: pb.DecisionRequest,
        header: dict | None,
        game_seed: int | None = None,
        greedy: bool = False,
        clock: "AskClock | None" = None,
    ) -> pb.DecisionResponse | None:
        """None = decline (worker falls back, tagged). Any exception is the
        caller's to turn into a loud decline — silence would poison an arm.
        `clock` takes the phase marks the servicer's SLOW ASK line prints."""
        from anvil.bridge.featurize import TAG_TASK

        clk = clock if clock is not None else AskClock()
        task = TAG_TASK.get(req.decision_tag)
        if task is None or not req.observation or header is None:
            return None
        dec = json.loads(req.observation)
        if _WIRE_DUMP is not None:
            # ANVIL_WIRE_DUMP=<path>: the raw wire observation + header per
            # ask (a parity diagnostic: diff against the store's dec)
            _WIRE_DUMP.write(json.dumps({"tag": req.decision_tag, "seq": req.decision_seq, "g": header.get("g"),
                                         "dec": dec, "header": header}) + "\n")
        if req.retry_of:
            # Re-ask after a realizer veto (d6-vtrace-loop §6b). Telemetry
            # only: the re-asked dec carries a fresh s and reduced opts, so
            # the mu record and answer path need nothing special.
            self.counts["reask"] += 1
        ex, aux = self.feat.example(dec, header, task)
        apply_target_mask(ex, aux, mask=self.target_mask, prune=self.prune_unfit)  # -> aux["tm"], the mu row
        clk.mark("featurize")
        plan_key, plan_emit = self._plan_inject(ex, header, dec)
        sched_ctx = None
        if self.sched_serve is not None and (
            header.get("g", -1) >= 0 or header.get("wid") is not None
        ):
            # store-indexed games AND wire sessions (fork completions,
            # instrument/certify lanes — keyed by wid in SchedServe; the
            # pre-reset g>=0 gate left every completion schedule-less)
            if req.retry_of:
                dec["retry_of"] = True  # trigger-1 detector (m10-build-spec §3)
            sched_ctx = self.sched_serve.inject(ex, aux, dec, header, task)
        clk.mark("sched_inject")
        delta = self.pass_delta if task == "priority" else 0.0
        if req.forbid_decline and task == "priority":
            # M7 forced-branch act ask: mask the pass logit so the sampled/
            # argmax pick must be a cast. -1e9 dominates any real logit in
            # both modes; the calibration delta is irrelevant under the mask.
            delta -= 1e9
            self.counts["forbid_decline"] += 1
        wire_fork = header.get("g", -1) < 0
        noise = None
        if greedy:
            self.counts["greedy"] += 1
        # ADR-0113: a task without a sampled head (the tuck,
        # the surfaces) is served greedy on a sampled server and writes no
        # mu record — it is not a factor of the composite action
        sampled = self.sample and not greedy and task in self.sampled_tasks
        if self.sample and not greedy and not sampled:
            self.counts["greedy_task"] += 1
        if sampled:
            if wire_fork and not self.instrument:
                # A wire-only fork header (g=-1): every completion would share
                # (g, s) mu keys AND the parent's noise seed. Sampled drill
                # serving requires -forkobs (synthetic unique g, per-completion
                # announced seed) — or instrument mode, where the worker
                # announces per-completion seeds and mu is skipped below.
                # Raising -> loud decline -> heuristic fallback with NO mu
                # record, so nothing poisoned can train.
                raise ValueError(
                    "sampled serving needs a store-indexed header "
                    "(fork sessions require -forkobs or "
                    "--fork-instrument)"
                )
            from anvil.policy.sampling import make_noise, noise_seed

            noise = make_noise(
                ex, task, self.temperature, seed=noise_seed(game_seed or 0, dec["s"])
            )
        bind_row = None
        plan_row = None
        if sched_ctx is not None and sched_ctx["bind"] and task == "priority":
            if sched_ctx["decode"]:
                # binding two-pass (ADR-0094): the emission/revision decode
                # is consumed FIRST (the planner's action at this window),
                # then the answer is taken under the NEW plan's mask — the
                # plan binds from the window it was made at, so a MAIN1
                # emission or an absent-slot revision never costs the phase.
                out0 = self.batcher.submit(ex, delta, noise)
                plan_row = self.sched_serve.after(sched_ctx, out0, aux, dec, track=False)
                sched_ctx = {**sched_ctx, "decode": False}
                self.counts["sched_bind_twopass"] += 1
            bind_row = self.sched_serve.bind(sched_ctx, ex, aux, dec)
        out = self.batcher.submit(ex, delta, noise)
        clk.mark("queue+forward")
        if plan_emit and plan_key is not None:
            self._plan_store(plan_key, dec.get("t", 0), out["plan"][0].float().cpu())
        sched_row = None
        if sched_ctx is not None:
            sched_row = self.sched_serve.after(sched_ctx, out, aux, dec)
            if plan_row is not None:
                sched_row = dict(sched_row or {})
                sched_row.update(
                    {k: v for k, v in plan_row.items()
                     if k in ("emit", "rev", "trigger", "new", "lp")}
                )
            if bind_row is not None:
                sched_row = dict(sched_row or {})
                sched_row["bind"] = bind_row["kind"]
                sched_row["allow"] = bind_row["allow"]
                if bind_row["slot"] is not None:
                    sched_row["slot"] = bind_row["slot"]
                if self.bind_trace is not None:
                    with self.mu_lock:
                        self.bind_trace.write(json.dumps({
                            "g": header.get("g", -1), "wid": header.get("wid"),
                            "s": dec.get("s"), "p": dec.get("p"), "t": dec.get("t"),
                            "ph": dec["obs"].get("glob", {}).get("ph"),
                            "kind": bind_row["kind"], "slot": bind_row["slot"],
                            "spells_masked": bind_row["spells_masked"],
                            "plan_len": bind_row["plan_len"], "plan_left": bind_row["plan_left"],
                            "quiescent": bind_row["quiescent"],
                            "trigger": (plan_row or {}).get("trigger"),
                            "new_len": len((plan_row or {}).get("new") or []) if plan_row else None,
                            "choice": int(out["choice"][0]),
                            "n_cands": len(aux["cand_first_opt"]),
                        }) + "\n")
        clk.mark("sched_after")
        if sampled and not wire_fork:
            self._write_mu(header["g"], dec, task, ex, aux, out, sched=sched_row)
        if (sampled and wire_fork and task == "priority" and req.forbid_decline
                and self.fork_mu_file is not None and "logp_choice" in out):
            c = int(out["choice"][0])
            # req.options carries the pass at index 0; cand_first_opt is 0-based over the rest
            opt = aux["cand_first_opt"][c] + 1 if c > 0 else 0
            row = {
                "wid": header.get("wid"), "s": dec.get("s"), "retry": bool(req.retry_of),
                "n_opt": len(req.options), "n_cand": len(aux["cand_first_opt"]) - 1,
                "opt": opt, "label": req.options[opt].label if 0 <= opt < len(req.options) else None,
                "logp": round(float(out["logp_choice"][0]), 5),
            }
            with self.mu_lock:
                self.fork_mu_file.write(json.dumps(row) + "\n")
        resp = pb.DecisionResponse(decision_seq=req.decision_seq)
        if task == "priority":
            resp.construct.cast_plan.CopyFrom(self._castplan(out, aux))
        elif task == "attack":
            resp.construct.attack_map.CopyFrom(self._attackmap(out, aux))
        elif task == "block":
            resp.construct.block_map.CopyFrom(self._blockmap(out, aux))
        elif task == "pay_class":
            # SELECT_ONE over {auto} ∪ goal options: choice 0 = auto = wire
            # index 0; goal candidates are positional (cand_first_opt)
            c = int(out["choice"][0])
            if self.pay_gate is not None and c != 0:
                # the deviation gate: below p* the natural line (auto) plays
                if float(out["pay_gate"][0]) < self.pay_gate:
                    self.counts["pay_gate_auto"] += 1
                    c = 0
                else:
                    self.counts["pay_gate_goal"] += 1
            if self.pay_bar is not None and c != 0:
                # ADR-0105: the serve-side margin bar — a goal
                # stands only where its log-prob clears auto's by the bar
                # (the head was distilled on an asymmetric target: auto on
                # ties); below it the natural line (auto) plays
                lp = self.torch.log_softmax(out["policy_logits"][0].float(), dim=-1)
                if float(lp[c] - lp[0]) < self.pay_bar:
                    self.counts["pay_bar_auto"] += 1
                    c = 0
                else:
                    self.counts["pay_bar_goal"] += 1
            resp.index = 0 if c == 0 else aux["cand_first_opt"][c]
        elif task in ("mull_keep", "trigger", "binary"):
            resp.flag = bool(out["bool"][0])
            if self.confirm_yes and dec.get("m") == "confirmTrigger":
                self.counts["confirm_yes_forced"] += 0 if resp.flag else 1
                resp.flag = True
        elif task == "mull_tuck":
            # SELECT_K over the hand: the target
            # decoder's entity picks -> ids -> hand indices (the dec's opts are
            # the hand labels "Name (id)"; the wire sends no labels); exactly
            # k, the decoder's order first, then hand order
            k = int(req.constraints.k)
            id_of: dict[int, int] = {}
            for i, lab in enumerate(dec.get("opts") or []):
                m = _HOST_ID.search(str(lab))
                if m:
                    id_of.setdefault(int(m.group(1)), i)
            n_ent, stop = int(out["n_ent"]), int(out["stop_idx"])
            idxs = []
            for t in range(out["tgt_picks"].shape[1]):
                pick = int(out["tgt_picks"][0, t])
                if pick == stop:
                    break
                i = id_of.get(aux["row_min_id"].get(pick, -1)) if pick < n_ent else None
                if i is not None and i not in idxs:
                    idxs.append(i)
            n_hand = len(dec.get("opts") or [])
            idxs, filled = complete_tuck(idxs, n_hand, k)
            if len(idxs) < k:
                raise ValueError(f"mull_tuck: {len(idxs)} of {k} picks resolvable over {n_hand} hand labels")
            # asks where hand order supplied a pick the decoder did not
            self.counts["tuck_filled"] += 1 if filled else 0
            resp.indices.indices.extend(sorted(idxs))
        elif task.startswith("surf_"):
            # ADR-0105: the option-set decoder's picks (STOP = the batch
            # option width; this item's own options are the first O slots)
            O = int(ex["opt_row"].shape[0])
            picks = [int(v) for v in out["surf_picks"][0].tolist()]
            idxs: list[int] = []
            repeat = task == "surf_mode" and bool(req.constraints.repeat)
            for v in picks:
                if v >= O or (v in idxs and not repeat):
                    break
                idxs.append(v)
            if task == "surf_one":
                if not idxs:
                    raise ValueError("surface decoder returned no pick")
                resp.index = idxs[0]
            elif task == "surf_order":
                # ORDER_N: a full permutation; a decoder that stopped early is
                # completed in option order (counted)
                if len(idxs) < O:
                    self.counts["order_filled"] += 1
                    idxs += [i for i in range(O) if i not in idxs]
                resp.ordering.indices.extend(idxs)
            elif task == "surf_damage":
                # ORDER_N as a kill order over blockers; under trample the
                # defender is the last option and closes the sequence (the
                # fork rejects a defender pick anywhere else)
                if not idxs:
                    raise ValueError("surface decoder returned no pick")
                if (dec.get("args") or {}).get("trample") and (O - 1) in idxs:
                    idxs = idxs[: idxs.index(O - 1) + 1]
                resp.ordering.indices.extend(idxs)
            else:
                resp.indices.indices.extend(sorted(idxs))
        elif task == "number":
            n = int(out["num"][0])
            if req.shape == pb.SELECT_ONE:
                # list-variant chooseNumber: labels are the values; nearest wins
                try:
                    vals = [int(o.label) for o in req.options]
                except ValueError:
                    return None
                resp.index = min(range(len(vals)), key=lambda i: abs(vals[i] - n))
            else:
                c = req.constraints
                v = max(int(c.min), min(n, int(c.max))) if c.max > c.min else int(c.min)
                if v != n:
                    self.counts["num_clamped"] += 1
                resp.value = v
        return resp

    def _plan_inject(self, ex: dict, header: dict, dec: dict) -> tuple:
        """D6 carry lookup (m9-d6-plan-latent-spec §3): fills ex's
        plan_vec/has_plan and returns (key, emit). Emission = no cached
        vector for this (g, seat, turn); wire-fork headers (g<0) never
        carry (their g collides across streams)."""
        if not self.carry_plan or header.get("g", -1) < 0:
            return None, False
        key = (header["g"], dec.get("p", -1))
        turn = dec.get("t", 0)
        with self.plan_lock:
            st = self.plan_carry.get(key)
        if st is not None and st[0] == turn:
            ex["plan_vec"] = st[1]
            ex["has_plan"] = 1.0
            return key, False
        ex["plan_vec"] = self.torch.zeros(self.net.assemble.plan_tok.shape[-1])
        ex["has_plan"] = 0.0
        return key, True

    def _plan_store(self, key: tuple, turn: int, vec) -> None:
        with self.plan_lock:
            self.plan_carry[key] = (turn, vec)
            while len(self.plan_carry) > self._plan_cap:
                self.plan_carry.pop(next(iter(self.plan_carry)))

    def _write_mu(
        self, g: int, dec: dict, task: str, ex: dict, aux: dict, out: dict,
        sched: "dict | None" = None,
    ) -> None:
        """One behavior-policy record (M2 D6) -> mu.jsonl, joined at ingest
        on (g, s). Record construction lives in sampling.mu_record. The M10
        `sched` field is the discrete carry's verbatim serialization
        (m10-build-spec §1) — the loader reconstructs, never derives."""
        from anvil.policy.sampling import mu_record

        rec = mu_record(g, dec["s"], task, ex, aux, out)
        if sched is not None:
            rec["sched"] = sched
        with self.mu_lock:
            self.mu_file.write(json.dumps(rec) + "\n")

    def _castplan(self, out: dict, aux: dict) -> pb.CastPlan:
        cp = pb.CastPlan()
        choice = int(out["choice"][0])
        if choice == 0:
            self.counts["pass"] += 1
            return cp  # spell_option 0 = pass (label-space convention)
        cp.spell_option = aux["cand_first_opt"][choice] + 1
        # SA-level model (D2+): the option index IS the chosen SA — the Java
        # ladder skips its kind/order rungs (shape->pay only). Host-level
        # checkpoints keep the full ladder.
        cp.host_level = self.n_sa == 0
        n_ent, stop = int(out["n_ent"]), int(out["stop_idx"])
        for t in range(out["tgt_picks"].shape[1]):
            pick = int(out["tgt_picks"][0, t])
            if pick == stop:
                break
            ref = cp.target_refs.add()
            if pick < n_ent:
                # dedup-group row -> deterministic representative (lowest id)
                eid = aux["row_min_id"].get(pick, -1)
                ref.entity = eid
                if eid in aux["stack_ids"]:
                    ref.ns = 1
            else:
                # ADR-0116: the pick is a model position (self first, then
                # turn order) -> the registered seat through the aux seat
                # list. A bare `pick - n_ent` would hand the engine a
                # registered index from a self-first row: from seat 1 the
                # model's "opponent" would be itself.
                ref.player = decode_player_ref(pick - n_ent, aux["seats"])
        cand_has_x = aux.get("cand_has_x") if aux else None
        has_x = bool(cand_has_x[choice]) if (cand_has_x is not None and choice < len(cand_has_x)) else True
        if has_x:
            x = int(out["x_cls"][0])
            cp.has_x = True
            # class 17 = ">16" overflow bucket; clamp + count
            cp.x_value = min(x, 16)
            if x >= 17:
                self.counts["x_overflow_clamped"] += 1
        self.counts["cast"] += 1
        return cp

    def _attackmap(self, out: dict, aux: dict) -> "pb.AttackMap":
        """Per-row picks -> entity-ref assignments. Dedup rows expand to the
        count head's k first-fit members; player positions (self-first, the
        combat-head convention) map back to registered indices via seats."""
        am = pb.AttackMap()
        n_ent = int(out["n_ent"])
        for i, row in enumerate(aux["cmb_rows"]):
            if not bool(out["atk_yes"][0, i]):
                continue
            ids = aux["cmb_members"][row]
            k = 1 if len(ids) == 1 else min(int(out["cmb_count"][0, i]), len(ids))
            tgt = int(out["atk_tgt"][0, i])
            for eid in ids[:k]:
                a = am.assignments.add()
                a.attacker.entity = eid
                if tgt < n_ent:
                    a.defender.entity = aux["row_min_id"].get(tgt, -1)
                else:
                    a.defender.player = aux["seats"][tgt - n_ent]
            self.counts["attack_rows"] += 1
        if not am.assignments:
            self.counts["attack_empty"] += 1
        return am

    def _blockmap(self, out: dict, aux: dict) -> "pb.BlockMap":
        """blk_pick slot M (the batch none column) = no block; otherwise the
        slot names an attacker row — first-fit member is the engine-side tie
        (multiset semantics, same as the labels). Group blocks expand to the
        count head's j members."""
        bm = pb.BlockMap()
        slots = aux["blk_atk_rows"]
        for i, row in enumerate(aux["cmb_rows"]):
            s = int(out["blk_pick"][0, i])
            if s >= len(slots):  # the none slot (index M) or a padded column
                continue
            ids = aux["cmb_members"][row]
            j = 1 if len(ids) == 1 else min(int(out["cmb_count"][0, i]), len(ids))
            # attacker rows are the opponent's — resolve via the all-rows map
            atk_id = aux["row_min_id"].get(slots[s], -1)
            for eid in ids[:j]:
                a = bm.assignments.add()
                a.blocker.entity = eid
                a.attacker.entity = atk_id
            self.counts["block_rows"] += 1
        return bm


class DecisionServicer(pb_grpc.DecisionBridgeServicer):
    def __init__(
        self,
        mode: str,
        bridged_tags: list[str],
        deadline_ms: int = 5000,
        backend: ModelBackend | None = None,
        drill_backend: ModelBackend | None = None,
        certifier=None,
        slow_ask_s: float = SLOW_ASK_S,
        seat_backends: "dict[int, ModelBackend] | None" = None,
    ):
        # --seat-ckpt (the head-to-head read): {registered seat: backend}.
        # An ask from one of these seats is answered by that seat's
        # checkpoint; every other seat stays on `backend`. Empty = one
        # checkpoint for every bridged seat, as before.
        self.seat_backends = dict(seat_backends or {})
        self.seat_requests: Counter[int] = Counter()
        self.seat_unrouted = 0
        # an answer slower than this prints a SLOW ASK line (0 = off)
        self.slow_ask_s = slow_ask_s
        self._slow_lines = 0
        self.mode = mode
        self.bridged_tags = bridged_tags
        self.deadline_ms = deadline_ms
        self.backend = backend
        # M10 reset Fork 3: inline certification — the worker's fork-point
        # "which arms?" ask (anvil.certify) is answered here, model-free
        # (rate gate + eligibility + the sweep's arm enumeration); None = the
        # tag is not served (an ask would fall back = no rollouts).
        self.certifier = certifier
        # Dual-policy drill serving (M4 D2.4): fork wire sessions (wid
        # contains ".f", e.g. "g42.f0r3") are answered by drill_backend while
        # the mainline replay stays on the pinned backend — per-checkpoint
        # drill evals need the replay policy frozen to reach the fork at all.
        self.drill_backend = drill_backend
        self.drill_requests = 0
        self.requests_by_tag: Counter[str] = Counter()
        self.fallbacks: Counter[str] = Counter()
        # answers the model raised on, by tag; each is also a fallback
        self.model_errors: Counter[str] = Counter()
        self._err_traces: dict[str, int] = {}
        self.games = 0
        self.t0 = time.monotonic()

    def _answer(self, req: pb.DecisionRequest, rng: random.Random) -> pb.DecisionResponse:
        if self.mode == "echo" and req.HasField("echo_answer"):
            resp = pb.DecisionResponse()
            resp.CopyFrom(req.echo_answer)
            resp.decision_seq = req.decision_seq
            return resp
        resp = pb.DecisionResponse(decision_seq=req.decision_seq)
        n = len(req.options)
        c = req.constraints
        if req.shape == pb.SELECT_ONE:
            resp.index = rng.randrange(n) if n > 1 else 0
        elif req.shape == pb.SELECT_K:
            k = min(c.k or c.min, n)
            resp.indices.indices.extend(sorted(rng.sample(range(n), int(k))))
        elif req.shape == pb.INT_IN_RANGE:
            resp.value = rng.randint(c.min, c.max) if c.max > c.min else c.min
        elif req.shape == pb.BOOL:
            resp.flag = rng.random() < 0.5
        elif req.shape == pb.ORDER_N:
            order = list(range(n))
            rng.shuffle(order)
            resp.ordering.indices.extend(order)
        else:
            resp.fallback = True  # echo and random do not answer CONSTRUCT
        return resp

    def Session(self, request_iterator, context):
        rng = random.Random(0)
        worker = "?"
        header: dict | None = None
        game_seed = 0
        use_drill = False
        greedy = False
        for msg in request_iterator:
            kind = msg.WhichOneof("msg")
            if kind == "hello":
                worker = msg.hello.worker_id
                yield pb.ServerMsg(
                    hello=pb.ServerHello(
                        protocol_version=PROTOCOL_VERSION,
                        bridged_tags=self.bridged_tags,
                        default_deadline_ms=self.deadline_ms,
                        one_shot_cast=self.mode == "model",
                    )
                )
            elif kind == "game_start":
                self.games += 1
                game_seed = msg.game_start.seed
                rng = random.Random(game_seed)
                # Requests belong to the stream's last-announced game; the
                # worker re-announces the mainline after each fork block.
                use_drill = self.drill_backend is not None and ".f" in msg.game_start.game_id
                greedy = is_search_session(msg.game_start.game_id)
                header = None
                if msg.game_start.header:
                    try:
                        header = json.loads(msg.game_start.header)
                    except ValueError:
                        print(f"[server] worker={worker}: unparseable game header")
            elif kind == "request":
                self.requests_by_tag[msg.request.decision_tag] += 1
                if use_drill:
                    self.drill_requests += 1
                routed = self.backend
                if self.seat_backends and msg.request.decision_tag != CERTIFY_TAG:
                    routed = self._seat_backend(msg.request)
                if msg.request.decision_tag == CERTIFY_TAG:
                    yield pb.ServerMsg(response=self._certify_answer(msg.request, game_seed))
                elif routed is None and self.seat_backends:
                    yield pb.ServerMsg(response=self._unrouted(msg.request, worker))
                elif msg.request.decision_tag == VALUE_TAG:
                    yield pb.ServerMsg(response=self._value_answer(msg.request, header, backend=routed))
                elif msg.request.decision_tag == ALLOC_TAG:
                    yield pb.ServerMsg(response=self._value_answer(msg.request, header, "alloc", backend=routed))
                elif self.mode == "model":
                    yield pb.ServerMsg(
                        response=self._model_answer(
                            msg.request,
                            header,
                            game_seed,
                            self.drill_backend if use_drill else routed,
                            greedy=greedy,
                            worker=worker,
                        )
                    )
                else:
                    yield pb.ServerMsg(response=self._answer(msg.request, rng))
            elif kind == "game_end":
                pass  # the worker-side logs are authoritative
            elif kind == "ping":
                yield pb.ServerMsg(ping=msg.ping)
        print(f"[server] stream closed: worker={worker}")

    def _certify_answer(self, req: pb.DecisionRequest, game_seed: int) -> pb.DecisionResponse:
        """anvil.certify: the fork point's arm set as index lists; empty (no
        index_lists) = no rollouts. Any error is a loud empty answer — a
        missed certification costs a label, never a game."""
        resp = pb.DecisionResponse(decision_seq=req.decision_seq)
        if self.certifier is None or not req.observation:
            self.fallbacks[req.decision_tag] += 1
            return resp
        try:
            peek = json.loads(req.observation)
            labels = [o.label for o in req.options]
            arms = self.certifier.arms(peek, labels, game_seed)
        except Exception as e:  # noqa: BLE001
            print(f"[server] CERTIFY ERROR seq={req.decision_seq}: {e!r}")
            self.fallbacks[req.decision_tag] += 1
            return resp
        for arm in arms:
            resp.index_lists.add().indices.extend(arm)
        return resp

    def _seat_backend(self, req: pb.DecisionRequest) -> "ModelBackend | None":
        """The backend for this ask under --seat-ckpt: the asking seat (the
        observation's `p`, a registered seat index) picks it. None = the
        seat cannot be read, and the caller declines: an answer from the
        wrong checkpoint would be a silent error in a head-to-head read."""
        if not req.observation:
            return self.backend  # no observation: every backend declines it
        try:
            p = int(json.loads(req.observation)["p"])
        except (ValueError, KeyError, TypeError):
            return None
        self.seat_requests[p] += 1
        return self.seat_backends.get(p, self.backend)

    def _unrouted(self, req: pb.DecisionRequest, worker: str) -> pb.DecisionResponse:
        """A loud decline for an ask whose seat --seat-ckpt could not read."""
        self.seat_unrouted += 1
        if self.seat_unrouted <= 5:
            print(f"[server] SEAT UNROUTED {req.decision_tag} seq={req.decision_seq} worker={worker}: "
                  "no seat in the observation; declined")
        self.fallbacks[req.decision_tag] += 1
        return pb.DecisionResponse(decision_seq=req.decision_seq, fallback=True)

    def _value_answer(self, req: pb.DecisionRequest, header: dict | None,
                      kind: str = "value", backend: "ModelBackend | None" = None) -> pb.DecisionResponse:
        """anvil.value: the masked head at a search leaf; any
        error is a loud decline (the worker counts the leaf unserved).
        kind="alloc": the allocation head on the same wire.
        `backend` is the --seat-ckpt route (default: the server's own)."""
        if backend is None:
            backend = self.backend
        try:
            if self.mode != "model":
                resp = None
            elif kind == "alloc":
                resp = backend.alloc(req, header)
            else:
                resp = backend.value(req, header)
        except Exception as e:  # noqa: BLE001
            print(f"[server] {kind.upper()} ERROR seq={req.decision_seq}: {e!r}")
            resp = None
        if resp is None:
            self.fallbacks[req.decision_tag] += 1
            return pb.DecisionResponse(decision_seq=req.decision_seq, fallback=True)
        return resp

    def _model_answer(
        self,
        req: pb.DecisionRequest,
        header: dict | None,
        game_seed: int = 0,
        backend: ModelBackend | None = None,
        greedy: bool = False,
        worker: str = "?",
    ) -> pb.DecisionResponse:
        if backend is None:
            backend = self.backend
        clk = AskClock()
        try:
            resp = backend.answer(req, header, game_seed, greedy=greedy, clock=clk)
        except Exception as e:  # loud decline; a silent wrong answer poisons the arm
            print(f"[server] MODEL ERROR on {req.decision_tag} seq={req.decision_seq}: {e!r}")
            self.model_errors[req.decision_tag] += 1
            n_tr = self._err_traces.get(req.decision_tag, 0)
            if n_tr < 3:
                # the first few per tag carry their traceback: a decline is
                # undiagnosable from the one-line record alone
                import traceback

                self._err_traces[req.decision_tag] = n_tr + 1
                traceback.print_exc()
            resp = None
        self._slow_ask(clk, req, header, worker)
        if resp is None:
            self.fallbacks[req.decision_tag] += 1
            return pb.DecisionResponse(decision_seq=req.decision_seq, fallback=True)
        return resp

    def _slow_ask(self, clk: AskClock, req: pb.DecisionRequest, header: dict | None, worker: str) -> None:
        """One line for an answer that took `slow_ask_s` or longer: which ask,
        and where on the stream thread the time went. The worker's bridge
        deadline (20 s under the harness) fails the game without a word on
        the server side; this line is the server's half of that story."""
        if not self.slow_ask_s or clk.total() < self.slow_ask_s or self._slow_lines > SLOW_LINE_CAP:
            return
        self._slow_lines += 1
        if self._slow_lines > SLOW_LINE_CAP:
            print(f"[server] SLOW ASK: {SLOW_LINE_CAP} lines printed, further ones suppressed", flush=True)
            return
        h = header or {}
        what = f"{req.decision_tag} seq={req.decision_seq} worker={worker} g={h.get('g')}"
        if h.get("wid") is not None:
            what += f" wid={h['wid']}"
        print("[server] " + clk.line(what), flush=True)

    def stats(self) -> str:
        dt = time.monotonic() - self.t0
        total = sum(self.requests_by_tag.values())
        lines = [f"{self.games} games, {total} requests in {dt:.0f}s ({total / dt:.0f} rps)"]
        if self.drill_backend is not None:
            lines.append(f"  drill-policy requests: {self.drill_requests}")
        lines += [f"  {t}: {n}" for t, n in self.requests_by_tag.most_common()]
        if self.fallbacks:
            lines += [f"  FALLBACK {t}: {n}" for t, n in self.fallbacks.most_common()]
        if self.certifier is not None:
            lines += [f"  certify {k}: {n}" for k, n in self.certifier.counts.most_common()]
        if self.backend is not None:
            lines += [f"  model {k}: {n}" for k, n in self.backend.counts.most_common()]
        if self.seat_backends:
            for p, n in sorted(self.seat_requests.items()):
                who = "--seat-ckpt" if p in self.seat_backends else "--ckpt"
                lines.append(f"  seat {p} requests ({who}): {n}")
            lines.append(f"  seat unrouted: {self.seat_unrouted}")
            for p, b in sorted(self.seat_backends.items()):
                lines += [f"  seat {p} model {k}: {n}" for k, n in b.counts.most_common()]
        return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=50051)
    ap.add_argument("--mode", choices=["echo", "random", "model"], default="echo")
    ap.add_argument(
        "--certify-rate",
        type=float,
        default=0.0,
        help="M10 reset Fork 3 inline certification: answer the worker's "
        "fork-point anvil.certify ask with schedule arms at this rate "
        "(deterministic in game seed/turn/seat; 0 = off = the tag is not "
        "served). 0.02 is the pinned rate (draft §D.3).",
    )
    ap.add_argument("--certify-arm-cap", type=int, default=None,
                    help="arms per certified point (default sched_pins.ARM_CAP)")
    ap.add_argument("--certify-salt", type=int, default=0,
                    help="rate-gate salt (a second harvest of the same games picks other windows)")
    ap.add_argument(
        "--tags",
        default=None,
        help=f"default: {DEFAULT_TAGS} (echo/random) or {MODEL_TAGS} (model)",
    )
    ap.add_argument("--ckpt", default="data/training/d7-ep3/last.pt")
    ap.add_argument(
        "--pass-delta",
        type=float,
        default=0.0,
        help="PASS-logit offset (pass_calibration.json delta; arm knob)",
    )
    ap.add_argument("--device", default=get_torch_device())
    ap.add_argument(
        "--servers", type=int, default=1,
        help="run N servers on ports --port..--port+N-1 behind one "
        "supervisor (anvil.bridge.fleet); the harness takes the matching --bridge comma list. "
        "Per-child outputs (--mu-out/--drill-mu-out/--bind-trace/--counts-out) are merged at shutdown.",
    )
    ap.add_argument("--max-batch", type=int, default=16, help="micro-batch cap (the batcher drains up to this)")
    ap.add_argument("--window-ms", type=float, default=3.0, help="micro-batch gather window")
    ap.add_argument(
        "--stats-every", type=float, default=60.0,
        help="seconds between `[server] stats` occupancy lines (asks, mean batch, queue wait, busy %%); 0 = off",
    )
    ap.add_argument(
        "--slow-ask-ms", type=float, default=SLOW_ASK_S * 1000,
        help="print one `SLOW ASK` line for any answer slower than this, with "
        "its phase times on the stream thread (featurize, schedule hooks, "
        "queue + forward), and one `SLOW FORWARD` line for any batch slower "
        "than this (0 = off; at most %d lines of each per process)" % SLOW_LINE_CAP,
    )
    ap.add_argument(
        "--no-autocast",
        action="store_true",
        help="serve without the bf16 autocast (a device without a bf16 path: mps / cpu)",
    )
    ap.add_argument(
        "--sample",
        action="store_true",
        help="Gumbel-max sampling instead of argmax (D6 actors); "
        "writes behavior-policy records to --mu-out",
    )
    ap.add_argument(
        "--temperature", type=float, default=1.0, help="sampling temperature (with --sample)"
    )
    ap.add_argument(
        "--noise-salt", type=int, default=0,
        help="key the sampling noise on this salt as well as the game seed: the same seeds "
        "sampled another way (0 = the unsalted stream)",
    )
    ap.add_argument(
        "--serve-init-pay", action="store_true",
        help="advertise the pay tag on a checkpoint WITHOUT a pay_fit record (the ablation arm; never a read's default)",
    )
    ap.add_argument(
        "--pay-bar", type=float, default=None,
        help="a served payment goal stands only where its log-prob clears auto's by this margin",
    )
    ap.add_argument(
        "--pay-gate", type=float, default=None,
        help="the deviation gate: a served payment goal stands only where the fitted gate's "
        "P(positive window) clears this threshold (needs a gate-fitted checkpoint)",
    )
    ap.add_argument(
        "--mu-out", default=None, help="behavior-policy mu.jsonl path (required with --sample)"
    )
    ap.add_argument(
        "--drill-ckpt",
        default=None,
        help="dual-policy drill serving (M4 D2.4): fork wire "
        "sessions (wid contains '.f') are answered by this "
        "checkpoint; the mainline replay stays on --ckpt. "
        "Model mode only. Argmax unless --drill-sample.",
    )
    ap.add_argument(
        "--drill-sample",
        action="store_true",
        help="sample the drill backend (M4 D3 training "
        "generation: fork completions sampled with mu "
        "records at --temperature, mainline stays argmax); "
        "requires --drill-ckpt and --drill-mu-out, and the "
        "run must use -forkobs",
    )
    ap.add_argument(
        "--drill-mu-out",
        default=None,
        help="drill backend's behavior-policy mu.jsonl (required with --drill-sample)",
    )
    ap.add_argument(
        "--sched-binding",
        choices=["off", "all", "forks"],
        default="off",
        help="M10 reset (ADR-0094) binding execution of the carried "
        "schedule: off = advisory (slot tokens only), all = every bridged "
        "seat binds (generation), forks = wire-fork sessions only, the "
        "seat that opened each (the paired strength read's candidate "
        "side; the mainline replay stays advisory-exact). Applies to "
        "--ckpt and --drill-ckpt alike.",
    )
    ap.add_argument(
        "--sched-empty-rev",
        choices=["hold", "noop", "release"],
        default="hold",
        help="under binding, an EMPTY revision decode with slots still "
        "pending: hold (the ADR-0094 pin: spells bind closed), noop (keep "
        "the remaining plan) or release (an empty re-decode at any revision "
        "trigger hands the rest of the turn to the executor) — the day-zero "
        "adjudication instruments",
    )
    ap.add_argument(
        "--sched-basis",
        choices=["legal", "hand"],
        default="legal",
        help="the planner's key space: legal = the window's option list; "
        "hand = the m10-reset-draft §I superset (virtual candidates from "
        "the mined ability table; binding WAITs for held-but-not-yet-legal "
        "slots; land-first off — the plan orders the drop)",
    )
    ap.add_argument(
        "--no-target-mask", dest="target_mask", action="store_false",
        help="ADR-0122: serve the target decoder UNMASKED (the control arm of the mask's paired read); "
        "default: the pointer is masked to the chosen option's legal-target union when the record carries it",
    )
    ap.add_argument(
        "--prune-unfit", action="store_true",
        help="ADR-0122: drop candidates whose required target node has no legal candidate (the fork's "
        "tz flag) from the choice; not composed with --sched-binding",
    )
    ap.add_argument("--abilities", default=None, help="ability table stem override (default: the ckpt config's; ADR-0110)")
    ap.add_argument(
        "--ability-table",
        default=str(Path(__file__).resolve().parents[2] / "data/pool/ability-table.json"),
    )
    ap.add_argument(
        "--sched-empty-emit",
        choices=["hold", "release"],
        default="hold",
        help="an EMPTY first-window emission: hold (the ADR-0094 pin — an "
        "emitted empty plan binds spells closed for the turn) or release "
        "(binds nothing; only non-empty plans ever force)",
    )
    ap.add_argument(
        "--sched-no-land-first",
        action="store_true",
        help="isolation: lands are never forced under binding (rule 1 off; "
        "a land option stays open alongside the bound answer)",
    )
    ap.add_argument(
        "--sched-bind-slots",
        type=int,
        default=0,
        help="isolation: only the first N slots of an emitted plan bind, "
        "then the turn is released to the executor (0 = all)",
    )
    ap.add_argument(
        "--bind-trace",
        default=None,
        help="ADR-0094 diagnostics: append one JSON line per BOUND window "
        "(kind, masked spells, plan length/left, trigger) — wire sessions "
        "included; the day-zero adjudication instrument",
    )
    ap.add_argument(
        "--counts-out",
        default=None,
        help="write the backend + SchedServe counters here at shutdown "
        "(default: beside --mu-out as <mu>.counts.json when sampling; "
        "instrument/read servers have no mu file and name it explicitly)",
    )
    ap.add_argument(
        "--seat-ckpt",
        action="append",
        default=[],
        metavar="SEAT=CKPT",
        help="the head-to-head read: asks from registered seat SEAT are answered by CKPT, "
        "every other seat by --ckpt (repeatable). Both checkpoints are served under this "
        "server's flags and must announce the same tags. Argmax serving only: refused with "
        "--sample and --drill-ckpt. Run the harness with every seat bridged.",
    )
    ap.add_argument(
        "--confirm-yes",
        action="store_true",
        help="answer every confirmTrigger ask yes, whatever the net says (the scorer "
        "pilot's trigger diagnostic; registry O-080). Argmax serving only: refused with --sample",
    )
    ap.add_argument(
        "--no-carry",
        action="store_true",
        help="serve the main checkpoint without its plan vector and schedule "
        "tokens (the scorer pilot's carry read; docs/design/v2-scorer-pilot.md)",
    )
    ap.add_argument(
        "--no-warmup",
        action="store_true",
        help="skip the cold-start warm-up forwards (default: 3 synthetic "
        "priority windows per backend before the port opens)",
    )
    ap.add_argument(
        "--fork-instrument",
        action="store_true",
        help="M7 forced-branch instrument mode: sampled serving "
        "for wire-only fork sessions (no -forkobs) with NO "
        "mu records — the worker announces per-completion "
        "seeds; forced-branch completions never train",
    )
    args = ap.parse_args()
    if args.confirm_yes and args.sample:
        ap.error("--confirm-yes with --sample: the mu record would name the net's answer, not the forced one")

    # before any model loads: a second server on a live port would share its workers
    from anvil.bridge.fleet import check_ports_free

    try:
        check_ports_free(args.port, max(args.servers, 1))
    except RuntimeError as e:
        raise SystemExit(f"[server] {e}")
    if args.noise_salt:
        from anvil.policy.sampling import set_noise_salt

        set_noise_salt(args.noise_salt)
        print(f"[server] noise salt {args.noise_salt}")
    if args.servers > 1:
        from anvil.bridge.fleet import supervise

        raise SystemExit(supervise(sys.argv[1:], args.servers, args.port))

    backend = None
    drill_backend = None
    seat_backends: dict[int, ModelBackend] = {}
    if args.mode == "model":
        # one serve regime for --ckpt and every --seat-ckpt backend
        serve_kw = dict(
            temperature=args.temperature,
            pay_bar=args.pay_bar,
            pay_gate=args.pay_gate,
            serve_init_pay=args.serve_init_pay,
            target_mask=args.target_mask,
            prune_unfit=args.prune_unfit,
            instrument=args.fork_instrument,
            sched_binding=args.sched_binding,
            bind_trace=args.bind_trace,
            empty_rev=args.sched_empty_rev,
            land_first=not args.sched_no_land_first,
            bind_slots=args.sched_bind_slots,
            empty_emit=args.sched_empty_emit,
            sched_basis=args.sched_basis,
            ability_table=args.ability_table,
            abilities=args.abilities,
            no_carry=args.no_carry,
            confirm_yes=args.confirm_yes,
            autocast=not args.no_autocast,
            max_batch=args.max_batch,
            window_ms=args.window_ms,
            stats_every=args.stats_every,
            slow_ask_s=args.slow_ask_ms / 1000,
        )
        backend = ModelBackend(
            args.ckpt, args.pass_delta, args.device, sample=args.sample, mu_path=args.mu_out, **serve_kw
        )
        for spec in args.seat_ckpt:
            seat_s, _, path = spec.partition("=")
            if not seat_s.isdigit() or not path:
                raise SystemExit(f"--seat-ckpt {spec!r}: expected SEAT=CKPT")
            if args.sample or args.drill_ckpt:
                raise SystemExit("--seat-ckpt serves argmax reads only: not with --sample or --drill-ckpt")
            sb = ModelBackend(path, args.pass_delta, args.device, **serve_kw)
            for cap in ("has_combat", "has_pay", "has_surf", "surface_tags"):
                if getattr(sb, cap, None) != getattr(backend, cap, None):
                    raise SystemExit(
                        f"--seat-ckpt {path}: {cap} differs from --ckpt's; one server announces one tag list"
                    )
            seat_backends[int(seat_s)] = sb
            print(f"[server] seat routing: seat {int(seat_s)} -> {path}; every other seat -> {args.ckpt}")
        if args.drill_ckpt:
            drill_backend = ModelBackend(
                args.drill_ckpt,
                args.pass_delta,
                args.device,
                autocast=not args.no_autocast,
                max_batch=args.max_batch,
                window_ms=args.window_ms,
                stats_every=args.stats_every,
                slow_ask_s=args.slow_ask_ms / 1000,
                sample=args.drill_sample,
                temperature=args.temperature,
                mu_path=args.drill_mu_out,
                instrument=args.fork_instrument,
                sched_binding=args.sched_binding,
                bind_trace=args.bind_trace,
                empty_rev=args.sched_empty_rev,
                land_first=not args.sched_no_land_first,
                bind_slots=args.sched_bind_slots,
                empty_emit=args.sched_empty_emit,
                sched_basis=args.sched_basis,
                ability_table=args.ability_table,
                abilities=args.abilities,
            )
        if not args.no_warmup:
            for b in (backend, drill_backend, *seat_backends.values()):
                if b is not None:
                    b.warmup()
    tags = (
        args.tags
        if args.tags is not None
        else (
            (
                MODEL_TAGS
                + ("," + COMBAT_TAGS if backend.has_combat else "")
                + ("," + PAY_TAGS if backend.has_pay else "")
                + ("," + backend.surface_tags if backend.has_surf else "")
            )
            if args.mode == "model"
            else DEFAULT_TAGS
        )
    )
    if args.mode == "model":
        tags = tags + "," + VALUE_TAG  # the search-leaf value ask
        tags = tags + "," + ALLOC_TAG  # the allocation ask (declined without a fit record)
    certifier = None
    if args.certify_rate > 0:
        certifier = Certifier(args.certify_rate, arm_cap=args.certify_arm_cap, salt=args.certify_salt)
        tags = tags + "," + CERTIFY_TAG
        print(f"[server] inline certification ON: rate {args.certify_rate} arm cap {certifier.arm_cap}")
    servicer = DecisionServicer(
        args.mode, tags.split(","), backend=backend, drill_backend=drill_backend,
        certifier=certifier, slow_ask_s=args.slow_ask_ms / 1000, seat_backends=seat_backends,
    )
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=32))
    pb_grpc.add_DecisionBridgeServicer_to_server(servicer, server)
    server.add_insecure_port(f"127.0.0.1:{args.port}")
    server.start()
    print(f"[server] mode={args.mode} port={args.port} tags={servicer.bridged_tags}")

    # SIGTERM behaves like SIGINT (background servers ignore SIGINT under
    # non-interactive shells — the standing lesson): both converge on the
    # stats + counts-dump path.
    def _term(_sig, _frm):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _term)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("\n[server] " + servicer.stats())
        # M10 v2: machine-readable counts beside the mu file — the driver's
        # telemetry pickup (m10-build-spec §5 families 2/3 ride the
        # SchedServe counters; log parsing is not an interface)
        counts_path = args.counts_out or (str(args.mu_out) + ".counts.json" if args.mu_out else None)
        if backend is not None and counts_path:
            dump = dict(backend.counts)
            if backend.sched_serve is not None:
                dump.update(backend.sched_serve.counts)
            if drill_backend is not None:
                # the paired read serves the candidate through the drill
                # backend: its counters are the read's serve telemetry
                dump.update({"drill_" + k: v for k, v in drill_backend.counts.items()})
                if drill_backend.sched_serve is not None:
                    dump.update({"drill_" + k: v for k, v in drill_backend.sched_serve.counts.items()})
            dump["fallbacks"] = dict(servicer.fallbacks)
            dump["model_errors"] = dict(servicer.model_errors)
            if seat_backends:
                # the head-to-head driver's routing check reads these
                dump["seat_requests"] = {str(p): n for p, n in servicer.seat_requests.items()}
                dump["seat_unrouted"] = servicer.seat_unrouted
                for p, b in seat_backends.items():
                    dump.update({f"seat{p}_{k}": v for k, v in b.counts.items()})
            if servicer.certifier is not None:
                dump.update({"certify_" + k: v for k, v in servicer.certifier.counts.items()})
            Path(counts_path).write_text(json.dumps(dump, indent=1) + "\n")
        server.stop(grace=1)


if __name__ == "__main__":
    main()
