"""The V-trace self-play loop driver (design: docs/design/d6-vtrace-loop.md).

Synchronous iterations on one GPU: serve ckpt_k with sampling on -> generate
a batch of both-seats-bridged games -> ingest (mu.jsonl joined) -> V-trace
train on a replay mixture of recent iteration stores -> ckpt_{k+1} -> monitor
row -> restart server on the new checkpoint. Arms vs the heuristic every N
iterations (argmax serve, paired seeds) as the progress meter.

The driver owns sequencing, provenance, and the anomaly monitor — mechanism
stays in the existing verbs (server, harness launch, store ingest, rl
learner, arms_report), each run in its own subprocess so GPU memory is
released between the serve and train phases.

Stop file: touch <out>/STOP to finish the current iteration and exit; resume
by re-running the same command (loop_state.json carries the chain).

One loop per directory: the driver holds <out>/loop.lock for its own life
(anvil.runs hold_dir_lock) and exits LOOP_LOCKED_RC without touching the
directory when another process holds it.

Wall budget (equal-box-time arms): --wall-hours H stops BETWEEN iterations
once the run's accumulated box time (loop_state wall_used_s, summed across
pauses and resumes) reaches H, then runs the closing reads like a completed
loop; WALL-STOP in <out> records it. 0 = off. Seconds the harness spent
yielding the GPU to a foreign job (its gpu-yield.json ledger) come OUT of the
budget (loop_state yielded_s), so equal box time is equal productive time; an
interim paired read is skipped once the budget is reached (the closing read
follows at once).

Guards: every iteration's monitor row passes guard_flags; a breach rejects
the checkpoint and halts the loop, or rolls back under --guard-action
rollback (guard_decision).

Serve regime and the primary read (ADR-0094): --sched-binding,
--sched-basis and --sched-empty-rev pin the serve regime every
driver-started server plays under (sched_flags). --paired-read wires the
stratified paired strength read (the PRIMARY read) at day zero (HALT below
minus the bar, exit 5) and at the terminal. Both are recorded in loop_state
and are idempotent on resume.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from anvil.bridge.fleet import bridge_addrs, check_ports_free, servers_for, wait_ports
from anvil.runs import DirLocked, hold_dir_lock
from anvil.torch.utils import get_torch_device
from anvil.training.notify import notify as _shared_notify
from anvil.training.notify import watch_register as _watch_register
from anvil.training.notify import watch_unregister as _watch_unregister

RUNS_DIR = Path("data/runs")
TRAJ_DIR = Path("data/trajectories")
REPO = Path(__file__).resolve().parents[2]


def _auto_seg(pinned: int) -> int:
    """Per-phase learner seg autotune: price GPU cotenancy at
    phase start instead of discovering it by OOM. Reads free VRAM via
    nvidia-smi (NOT torch — a CUDA context in the driver would hold ~300MB
    for the loop's lifetime, defeating the subprocess-per-phase design).
    The thresholds are measured: seg 256 OOMs with ~13GB free beside a
    resident cotenant, 128 fits. A nonzero --rl-seg pins manually;
    rl.py's OOM-halving backstops mid-phase pressure changes either way."""
    if pinned:
        return pinned
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        free_mb = int(out.stdout.split()[0])
    except Exception as e:  # noqa: BLE001
        print(f"[selfplay] seg autotune: nvidia-smi failed ({e}); using 128")
        return 128
    seg = 256 if free_mb >= 16000 else 128 if free_mb >= 9000 else 64
    print(f"[selfplay] seg autotune: {free_mb} MB free -> seg {seg}")
    return seg


def _notify(title: str, msg: str) -> None:
    """Driver-side wrapper over the shared notifier (anvil.training.notify),
    which final_read.py and any other long-running entry point also use."""
    _shared_notify(title, msg, tag="selfplay")


def _sleep_inhibitor(name: str) -> subprocess.Popen | None:
    """Driver-owned systemd-inhibit holder: the
    desktop must not sleep while a loop runs. The holder child gets
    PR_SET_PDEATHSIG so it dies with the driver on ANY exit path — crash,
    SIGKILL, guard halt — never orphaning a block on the user's laptop lid."""
    if shutil.which("systemd-inhibit") is None:
        return None

    def _die_with_parent() -> None:
        import ctypes

        PR_SET_PDEATHSIG = 1
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(PR_SET_PDEATHSIG, signal.SIGTERM)

    proc = subprocess.Popen(
        [
            "systemd-inhibit",
            "--what=sleep:idle",
            "--who=anvil-selfplay",
            f"--why=RL loop {name}",
            "--mode=block",
            "sleep",
            "infinity",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        preexec_fn=_die_with_parent,
    )
    print(f"[selfplay] sleep inhibitor held (pid {proc.pid})")
    return proc


def _wait_port(port: int, timeout: float = 300.0) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(1)
    raise TimeoutError(f"server never opened port {port}")


PORT_GRACE_S = 30.0


def _start_server(
    ckpt: str,
    port: int,
    log: Path,
    sample: bool,
    mu_out: Path | None = None,
    temperature: float = 1.0,
    drill_ckpt: str | None = None,
    drill_sample: bool = False,
    drill_mu_out: Path | None = None,
    instrument: bool = False,
    sched_flags: "list[str] | None" = None,
    device: str | None = None,
    autocast: bool = True,
    servers: int = 1,
):
    cmd = [
        sys.executable,
        "-m",
        "anvil.bridge.server",
        "--mode",
        "model",
        "--ckpt",
        ckpt,
        "--port",
        str(port),
        "--pass-delta",
        "0",
    ]
    # N servers on consecutive ports behind one
    # supervisor (anvil.bridge.fleet); the launch's --bridge carries the list
    if servers > 1:
        cmd += ["--servers", str(servers)]
    # the run's device + autocast regime (selfplay --device / --no-autocast;
    # None = the server's default, cuda): the Mac users' mps / cpu serve
    if device:
        cmd += ["--device", device]
    if not autocast:
        cmd += ["--no-autocast"]
    if sample:
        cmd += ["--sample", "--temperature", str(temperature), "--mu-out", str(mu_out)]
    if instrument:
        # M7: sampled serving for wire-only fork sessions (no -forkobs, no
        # mu) — sampled-mainline drill maps and forced-branch instruments
        cmd += ["--fork-instrument"]
    # M10 reset (ADR-0094): binding execution of the carried schedule + the
    # planner's basis / empty-revision rule (sched_flags(args))
    cmd += list(sched_flags or [])
    if drill_ckpt:
        cmd += ["--drill-ckpt", drill_ckpt]
        if drill_sample:
            # M4 D3 training generation: fork completions sampled with mu,
            # mainline replay argmax on the pinned ckpt
            cmd += ["--drill-sample", "--drill-mu-out", str(drill_mu_out)]
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    # the loop starts each fleet on the ports of the one it has just stopped
    # (generation, then the in-loop read, then generation): wait out a
    # stopped fleet's sockets before refusing the port
    check_ports_free(port, servers, grace_s=PORT_GRACE_S)
    proc = subprocess.Popen(cmd, stdout=open(log, "w"), stderr=subprocess.STDOUT, env=env)
    try:
        wait_ports(port, servers)
    except TimeoutError:
        proc.kill()
        raise
    return proc


def fleet_size(a) -> int:
    """The run's server count: --servers, else ceil(workers / 12)."""
    return servers_for(a.workers, getattr(a, "servers", 0) or 0)


def fleet_bridge(a, port: int | None = None, workers: int | None = None) -> str:
    """The harness --bridge list for the fleet on `port` (default a.port)."""
    n = servers_for(workers or a.workers, getattr(a, "servers", 0) or 0)
    return bridge_addrs(port or a.port, n)


def sched_flags(a) -> list[str]:
    """The server flags from the driver's args — ONE derivation for every
    server the driver starts (generation, arms), so the candidate always
    plays under the run's serve regime: the schedule surface's flags
    (advisory = none: the pre-reset surface), then --server-args verbatim
    (e.g. the merged engine's ability table, `--abilities <stem>`)."""
    extra = (getattr(a, "server_args", None) or "").split()
    binding = getattr(a, "sched_binding", "off")
    if binding == "off":
        return extra
    flags = ["--sched-binding", binding]
    if getattr(a, "sched_basis", "legal") != "legal":
        flags += ["--sched-basis", a.sched_basis]
        if getattr(a, "ability_table", None):
            flags += ["--ability-table", a.ability_table]
    if getattr(a, "sched_empty_rev", "hold") != "hold":
        flags += ["--sched-empty-rev", a.sched_empty_rev]
    if getattr(a, "sched_empty_emit", "hold") != "hold":
        flags += ["--sched-empty-emit", a.sched_empty_emit]
    return flags + extra


def _unlink_opt_states(paths: list, keep: "str | None") -> None:
    """Remove superseded optimizer-state files. Called only after loop_state.json
    is written, so a loop killed in between still finds the file its state names."""
    for p in paths:
        if p and p != keep:
            Path(p).unlink(missing_ok=True)


def abilities_arg(a) -> "str | None":
    """Extract the ability-table stem for the trainer: explicit `--abilities` if
    present, else `--abilities <stem>` parsed from `--server-args` so serve and
    train always use the same ability table."""
    explicit = getattr(a, "abilities", None)
    if explicit:
        return str(explicit)
    toks = (getattr(a, "server_args", None) or "").split()
    for i, tok in enumerate(toks):
        if tok == "--abilities" and i + 1 < len(toks):
            return toks[i + 1]
        if tok.startswith("--abilities="):
            return tok.split("=", 1)[1]
    return None


PAIRED_CKPT_MAIN = "data/training/d6-run11/iter-019/train/last.pt"  # the census's generating ckpt


def paired_read_cmd(a, ckpt: str, tag: str, jar: str) -> list[str]:
    """scripts/sched_paired_read.py `run` for the candidate ckpt under the
    run's serve regime (basis / empty-revision rule; side A binds, side B is
    the same ckpt advisory — the script's contract)."""
    cmd = [
        sys.executable, str(REPO / "scripts/sched_paired_read.py"), "run",
        "--plan", a.paired_read, "--name", f"{a.name}-{tag}",
        "--ckpt-main", a.paired_ckpt_main, "--ckpt", ckpt, "--jar", jar,
        "--lanes", str(a.paired_lanes), "--heap", a.paired_heap,
    ]
    if getattr(a, "sched_basis", "legal") != "legal":
        cmd += ["--basis", a.sched_basis]
    if getattr(a, "sched_empty_rev", "hold") != "hold":
        cmd += ["--empty-rev", a.sched_empty_rev]
    if getattr(a, "sched_empty_emit", "hold") != "hold":
        cmd += ["--empty-emit", a.sched_empty_emit]
    if a.paired_limit:
        cmd += ["--limit", str(a.paired_limit)]
    return cmd


PAIRED_HEARTBEAT_S = 300  # progress row cadence during a paired read (inside the launcher's stall threshold: anvil.runs --stall-min, default 60)


def _stamp() -> str:
    """Wall-clock stamp for the loop log's phase lines: without it a yielded
    harness reads as a dead stall, because nothing in the log says when."""
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _yielded_s(dirs) -> float:
    """Seconds the harness runs under `dirs` spent yielding the GPU: the sum
    of every gpu-yield.json ledger (the orchestrator's cumulative
    `yielded_s`) at or below each dir. Missing files count zero."""
    total = 0.0
    seen: set = set()
    for d in dirs:
        if d is None:
            continue
        for f in Path(d).rglob("gpu-yield.json"):
            if f in seen:
                continue
            seen.add(f)
            try:
                total += float(json.loads(f.read_text()).get("yielded_s") or 0.0)
            except (OSError, ValueError):
                continue
    return total


def _state_ranking(ckpt, bank: str, fmt: str, out_json: Path, splits: str = "holdout") -> "dict | None":
    """The state-ranking Spearman of `ckpt`'s value head on the Build 1
    frozen holdout (value_pretrain eval; ADR-0118: the per-iteration battery
    row + guard). A CPU subprocess (≈ 25 s) so it never trips the GPU yield;
    None when the bank is absent or the eval fails (logged, never fatal).
    ADR-0124: `splits` "holdout,train" adds the memorization meter — the
    anchor's training rows (a fixed seeded sample) scored beside the holdout,
    `gap` = train − holdout (a growing gap is the anchor memorizing)."""
    bank_pt = Path(bank) / "bank-state.pt"
    if not bank_pt.exists():
        return None
    cmd = [sys.executable, "-m", "anvil.training.value_pretrain", "eval", "--out", bank,
           "--ckpt", str(ckpt), "--fmt", fmt, "--device", "cpu", "--split", splits, "--write", str(out_json)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except subprocess.TimeoutExpired:
        print(f"[selfplay] state-ranking eval timed out on {ckpt}")
        return None
    if r.returncode != 0 or not out_json.exists():
        print(f"[selfplay] state-ranking eval failed on {ckpt} (rc {r.returncode}): {r.stdout[-400:]}")
        return None
    names = [x.strip() for x in splits.split(",") if x.strip()]
    rows = [json.loads(line) for line in out_json.read_text().splitlines()[-len(names):]]
    by = {row.get("split", "holdout"): row for row in rows}
    ho = by.get("holdout") or rows[-1]
    out = {k: ho.get(k) for k in ("spearman", "se_boot", "n", "wall_s")}
    tr = by.get("train")
    if tr and out["spearman"] is not None and tr.get("spearman") is not None:
        out.update(train_spearman=tr["spearman"], train_se_boot=tr.get("se_boot"), train_n=tr.get("n"),
                   gap=round(tr["spearman"] - out["spearman"], 4))
    co = by.get("contested")
    if co and co.get("spearman") is not None:
        out.update(contested_spearman=co["spearman"], contested_se_boot=co.get("se_boot"), contested_n=co.get("n"))
    return out


def _ranking_meter(args, ckpt, out_json: Path) -> "dict | None":
    """ADR-0118's holdout row + ADR-0124's memorization meter in one dict. The
    meter reads the ANCHOR's bank (its training rows are what memorizes): one
    eval with both splits when the anchor draws from the standing state bank;
    otherwise the standing holdout row plus a second eval on the anchor's bank
    (under `anchor_bank`, its `gap` lifted to the top). No anchor: holdout only.
    `--state-bank-run` (ADR-0124) adds the RUN-DISTRIBUTION
    holdout's row beside it — `spearman_run` / `se_boot_run` / `n_run`, a frozen
    bank of the run's own states nothing trains on (value_pretrain bank-run) —
    so the Build 1 series stays the continuity line and this one says whether
    its movement transfers to the states the run plays. The run row also
    carries its CONTESTED rows (rollout winrate in (0.2, 0.8)) as
    `spearman_run_contested` / `se_boot_run_contested` / `n_run_contested` —
    the pooled row is carried by decided states and separates no head."""
    if not args.state_bank:
        return None
    anchor = getattr(args, "value_anchor", None)
    same = bool(anchor) and Path(anchor).resolve() == Path(args.state_bank).resolve()
    row = _state_ranking(ckpt, args.state_bank, args.state_bank_fmt, out_json,
                         splits="holdout,train" if same else "holdout")
    if row is None:
        return row
    if anchor and not same:
        ab = _state_ranking(ckpt, anchor, args.state_bank_fmt,
                            out_json.with_name(out_json.stem + "-anchor-bank.json"), splits="holdout,train")
        if ab:
            row["anchor_bank"] = ab
            if ab.get("gap") is not None:
                row["gap"] = ab["gap"]
    run_bank = getattr(args, "state_bank_run", None)
    if run_bank:
        rr = _state_ranking(ckpt, run_bank, args.state_bank_fmt,
                            out_json.with_name(out_json.stem + "-run.json"), splits="holdout,contested")
        if rr and rr.get("spearman") is not None:
            row.update(spearman_run=rr["spearman"], se_boot_run=rr.get("se_boot"), n_run=rr.get("n"))
            if rr.get("contested_spearman") is not None:
                row.update(spearman_run_contested=rr["contested_spearman"],
                           se_boot_run_contested=rr.get("contested_se_boot"), n_run_contested=rr.get("contested_n"))
    return row


# ADR-0124: the memorization PAUSE line. A guard breach rejects the iteration;
# this does not — the iteration is accepted, then the loop stops before the next
# one (STOP, self-written and self-cleared on the relaunch) so a human reads the
# meter. One-shot per level: after a pause at gap g the line sits at g + rebase.
SELF_STOP_MARK = "pause line (self-written by the loop)"

# The loop's exit code when another loop holds <out>/loop.lock (EX_TEMPFAIL). A
# chain reads it as "not mine to run", never as a failed iteration to retry.
LOOP_LOCKED_RC = 75


def anchor_gap_pause(gap, line, last_pause_gap, rebase: float = 0.05) -> "str | None":
    """The pause reason, or None. `gap` = the anchor bank's train − holdout
    Spearman this iteration; `line` the flag (0/None = off); `last_pause_gap`
    the gap at the loop's last pause (loop_state `anchor_gap_pause`)."""
    if gap is None or not line or gap <= line:
        return None
    if last_pause_gap is not None and gap <= last_pause_gap + rebase:
        return None
    return (f"pause line: anchor memorization gap {gap} > {line}"
            + (f" (the last pause was at {last_pause_gap}; the line re-based to {round(last_pause_gap + rebase, 4)})"
               if last_pause_gap is not None else ""))


def _paired_run_dir(log: Path) -> "str | None":
    """The read script's run dir from its opening narration line, once written."""
    try:
        for line in log.read_text().splitlines():
            if line.startswith("[paired] run "):
                return line[len("[paired] run "):].split(":")[0].strip()
    except OSError:
        pass
    return None


def paired_progress(run_dir: "str | None") -> dict:
    """Per-side completed rolls + crashes from the run dir's lane outputs
    (lanes-A/lane-*.out.jsonl, one JSON row per completed roll). Empty
    counts before the run dir exists."""
    row: dict = {"rolls_a": 0, "rolls_b": 0, "crashes_a": 0, "crashes_b": 0}
    if not run_dir:
        return row
    for side in ("A", "B"):
        for f in glob.glob(str(Path(run_dir) / f"lanes-{side}" / "lane-*.out.jsonl")):
            try:
                with open(f) as fh:
                    for line in fh:
                        row[f"rolls_{side.lower()}"] += 1
                        if '"crash":true' in line:
                            row[f"crashes_{side.lower()}"] += 1
            except OSError:
                continue
    return row


def _paired_read(a, state: dict, state_path: Path, out: Path, ckpt: str, tag: str) -> dict:
    """The stratified paired strength read (ADR-0094 Fork 4; the PRIMARY
    read) on `ckpt`, recorded in loop_state under paired_<tag> (idempotent
    on resume). Returns the read's summary; the caller applies the rule."""
    key = f"paired_{tag}"
    if state.get(key):
        print(f"[selfplay] paired read {tag}: present in loop_state, skipping ({state[key]['run']})")
        return state[key]
    from anvil.bridge.harness.orchestrator import _find_jar

    jar = str(_find_jar())
    log = out / f"paired-{tag}.log"
    cmd = paired_read_cmd(a, ckpt, tag, jar)
    print(f"[selfplay] paired read {tag}: {' '.join(cmd)}")
    t0 = time.monotonic()
    # The read script narrates only at start and end; its progress lives in
    # the run dir's per-lane files under data/runs. The watcher is keyed on
    # OUR dir, so a blocking wait would read as a stall (a false STALLED
    # notice). Poll instead: every PAIRED_HEARTBEAT_S
    # append one telemetry row (per-side rolls, crashes) beside the loop —
    # the watcher's heartbeat and the read's monitor curve in one artifact.
    progress = out / f"paired-{tag}.progress.jsonl"
    run_dir = None
    with open(log, "w") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, cwd=str(REPO))
        next_beat = time.monotonic() + PAIRED_HEARTBEAT_S
        while proc.poll() is None:
            time.sleep(5.0)
            if run_dir is None:
                run_dir = _paired_run_dir(log)
            if time.monotonic() >= next_beat:
                next_beat = time.monotonic() + PAIRED_HEARTBEAT_S
                row = {"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "tag": tag,
                       "elapsed_s": round(time.monotonic() - t0), **paired_progress(run_dir)}
                with open(progress, "a") as pf:
                    pf.write(json.dumps(row) + "\n")
        rc = proc.returncode
    if rc != 0:
        raise RuntimeError(f"paired read {tag} exited {rc}; see {log}")
    run_dir = run_dir or _paired_run_dir(log)
    if run_dir is None or not (Path(run_dir) / "read.json").exists():
        raise RuntimeError(f"paired read {tag}: no read.json behind {log}")
    res = json.loads((Path(run_dir) / "read.json").read_text())
    prim = res.get("primary_v_below") or {}
    ctx = res.get("context_v_above") or {}
    rec = {
        "run": run_dir, "ckpt": ckpt, "verdict": res.get("verdict"),
        "mean": prim.get("mean"), "se": prim.get("se"), "ci95": prim.get("ci95"), "n": prim.get("n"),
        "context_mean": ctx.get("mean"), "context_se": ctx.get("se"),
        "wall_s": round(time.monotonic() - t0),
        "yield_s": round(_yielded_s([run_dir])),
    }
    state["yielded_s"] = float(state.get("yielded_s", 0.0)) + rec["yield_s"]
    state[key] = rec
    state_path.write_text(json.dumps(state, indent=2))
    shutil.copy(Path(run_dir) / "read.json", out / f"paired-{tag}.json")
    print(f"[selfplay] paired read {tag}: {rec['verdict']} dwr {rec['mean']} +/- {rec['se']} "
          f"(n {rec['n']}; context {rec['context_mean']} +/- {rec['context_se']}) -> {run_dir}")
    return rec


def _stop_server(proc) -> None:
    # SIGTERM, not SIGINT: under a detached launch (setsid/nohup) the server
    # inherits SIGINT=SIG_IGN, CPython never installs its KeyboardInterrupt
    # handler, and the stats + counts-dump exit path is skipped straight into
    # the 30s timeout + SIGKILL, losing the iteration's serve counters
    # (ADR-0085). The server's SIGTERM handler converges on the same
    # stats path by design.
    proc.send_signal(signal.SIGTERM)
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()


def _note_yield(path: Path, key: str, seconds: float) -> None:
    """Add `seconds` under `key` in an iteration's yield.json (merging; the
    file's gen_s is written after generation and read back on resume)."""
    d = json.loads(path.read_text()) if path.exists() else {}
    d[key] = round(float(d.get(key, 0.0)) + seconds, 1)
    path.write_text(json.dumps(d) + "\n")


def _count_read_yield(state: dict, it_dir: Path, dirs) -> float:
    """Take an in-loop read's yielded seconds (its run dirs' ledgers) out of
    the wall budget: add them to loop_state's `yielded_s` and note them as
    `arms_s` in the iteration's yield.json. Returns the seconds."""
    y = _yielded_s([Path(d) for d in dirs])
    if y:
        state["yielded_s"] = float(state.get("yielded_s", 0.0)) + y
        _note_yield(it_dir / "yield.json", "arms_s", y)
    return y


def _wait_gpu_free(what: str, yielder=None, sleep=time.sleep, log_every_s: float = 300.0) -> float:
    """The training step's GPU gate: the harness yields NEW chunk launches
    to a foreign GPU job (gpu_yield.py), and the trainer needs the same
    courtesy: launched into a cotenant's large job it CUDA-OOMs in
    loss.backward(), outside the learner's forward-only seg elasticity.
    Same rule, same hysteresis, with one difference: a graphics client (the
    compositor, a desktop app) counts by its memory alone, since the gate's
    reason is memory and a compositor busy drawing takes none of it. Wait
    while a foreign compute process holds the card; the seconds waited come
    OUT of the wall budget
    like the generation's yields, and the launcher's stall tick hears a
    heartbeat. Returns the seconds waited (0 when the card is quiet or
    nvidia-smi is absent)."""
    from anvil.bridge.harness.gpu_yield import GpuYield

    y = yielder if yielder is not None else GpuYield(on_s=0.0, graphics_by_memory=True)
    if not y.poll():
        return 0.0
    t0 = y.clock()
    last_log = t0
    print(f"[selfplay] {what}: GPU held by {y.describe()} — waiting for a quiet card "
          f"(the trainer would CUDA-OOM; excluded from the wall)", flush=True)
    while y.poll():
        try:
            from anvil.runs import heartbeat

            heartbeat("gpu wait: training step")
        except Exception:  # noqa: BLE001
            pass
        sleep(y.sample_s)
        if y.clock() - last_log >= log_every_s:
            last_log = y.clock()
            print(f"[selfplay] {what}: still waiting ({y.clock() - t0:.0f} s; {y.describe() or 'clearing'})",
                  flush=True)
    waited = y.clock() - t0
    print(f"[selfplay] {what}: GPU quiet after {waited:.0f} s — training", flush=True)
    return waited


def _mem_available_mb(meminfo: str = "/proc/meminfo") -> float | None:
    """MemAvailable in MB from /proc/meminfo (None where the file or the row is absent)."""
    try:
        for line in Path(meminfo).read_text().splitlines():
            if line.startswith("MemAvailable:"):
                return float(line.split()[1]) / 1024.0
    except OSError:
        return None
    return None


def _wait_host_memory(what: str, need_mb: float, reader=_mem_available_mb, sleep=time.sleep,
                      clock=time.monotonic, poll_s: float = 30.0, log_every_s: float = 300.0) -> float:
    """The training step's host-memory gate: the GPU gate's twin on
    MemAvailable. The learner holds ≈ 35 GB of host RSS at a step
    (RL_WORKERS 4; the decode state per DataLoader worker), and the box's
    other tenants — a ComfyUI offload of 17–23 GB, the user's games at
    12–22 GB — can leave less than that free; a step launched then ends in
    a systemd-oomd kill. Wait while
    MemAvailable is under `need_mb` (the launcher's memory watchdog still trips
    on a sustained floor during the step); the seconds come OUT of the wall like
    the GPU gate's, with a heartbeat for the stall tick. Returns the seconds
    waited (0 when the floor clears at once, `need_mb` is 0, or /proc/meminfo
    is unreadable)."""
    if need_mb <= 0:
        return 0.0
    avail = reader()
    if avail is None or avail >= need_mb:
        return 0.0
    t0 = clock()
    last_log = t0
    print(f"[selfplay] {what}: MemAvailable {avail:.0f} MB under the {need_mb:.0f} MB floor — waiting for host "
          f"memory (the learner needs ≈ 35 GB; excluded from the wall)", flush=True)
    while True:
        try:
            from anvil.runs import heartbeat

            heartbeat("memory wait: training step")
        except Exception:  # noqa: BLE001
            pass
        sleep(poll_s)
        avail = reader()
        if avail is None or avail >= need_mb:
            break
        if clock() - last_log >= log_every_s:
            last_log = clock()
            print(f"[selfplay] {what}: still waiting ({clock() - t0:.0f} s; MemAvailable {avail:.0f} MB)", flush=True)
    waited = clock() - t0
    print(f"[selfplay] {what}: host memory {avail if avail is not None else float('nan'):.0f} MB after "
          f"{waited:.0f} s — training", flush=True)
    return waited


def _run(cmd: list[str]) -> None:
    print(f"[selfplay] $ {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def batch_chunk(games: int, workers: int, chunk: int) -> int:
    """Per-batch chunk size: at least four chunks per worker, with args.chunk
    as the ceiling. Each generation batch (mirror / heur splits are separate
    launches) shrinks the chunk to fit. At four chunks per worker the batch's
    tail is a game, not a chunk (a JVM start per chunk is ~20 s against a
    20-min tail). A batch with too few chunks per worker is tail-bound: its
    elapsed time is the slowest worker's contiguous deck-pair block (an 11x
    finish-time spread)."""
    return max(1, min(chunk, games // (4 * workers)))


def search_bar(a) -> float:
    """The recipe's acting bar (-searchact) — the trainer's allocation label
    threshold; --search-bar overrides, 0.10 when the recipe names none."""
    if getattr(a, "search_bar", None):
        return float(a.search_bar)
    toks = (getattr(a, "search_recipe", "") or "").split()
    for i, t in enumerate(toks):
        if t == "-searchact" and i + 1 < len(toks):
            try:
                return float(toks[i + 1])
            except ValueError:
                break
    return 0.10


def alloc_tau_of(ckpt: str) -> "float | None":
    """The serving ckpt's allocation tau (its alloc_fit record; the loop
    re-derives it per iteration in rl.py) — None = no record = the head is
    unserved and the worker searches at the uniform rate."""
    try:
        import torch

        rec = torch.load(ckpt, map_location="cpu", weights_only=False).get("config", {}).get("alloc_fit") or {}
    except Exception as e:  # noqa: BLE001
        print(f"[selfplay] alloc_fit read failed on {ckpt}: {e}")
        return None
    tau = rec.get("tau")
    return float(tau) if tau is not None else None


def ckpt_carries(ckpt: str) -> dict:
    """Which serve-side carries the server will ACTIVATE for this checkpoint
    (its own rule: the params' presence — server.ModelBackend carry_plan /
    carry_sched). The loader must reconstruct every carry the server
    injects, or the recorded behavior log-probabilities are not the
    network's: one carry missed puts a few percent of priority windows off by
    more than 0.2 nats, and the tripwire drops those trajectories."""
    try:
        import torch

        keys = torch.load(ckpt, map_location="cpu", weights_only=False)["model"].keys()
    except Exception as e:  # noqa: BLE001
        print(f"[selfplay] carry probe failed on {ckpt}: {e}")
        return {"sched": False, "plan": False}
    return {
        "sched": any(k.startswith(("sched_", "assemble.sched_")) for k in keys),
        "plan": any(k.startswith(("plan_", "assemble.plan_proj")) for k in keys),
    }


def sched_carry_flags(a, ckpt: str) -> list[str]:
    """The trainer flags that reconstruct the schedule carry WITHOUT training
    the M10 surface: --sched-carry auto (the default) probes the serving
    ckpt; on forces it; off = nothing. Carry only: the aux term at frac 0,
    the surface's params frozen (lr 0), no PG pay mask. A run with --sched
    (the M10 recipe) already reconstructs it and needs none of this."""
    mode = getattr(a, "sched_carry", "auto")
    if getattr(a, "sched", False) or mode == "off":
        return []
    if mode == "on" or ckpt_carries(ckpt)["sched"]:
        return ["--sched", "--sched-frac", "0", "--sched-lr", "0", "--sched-proj-lr", "0"]
    return []


def search_forge_args(a, ckpt: "str | None" = None) -> list[str]:
    """The generation workers' verbatim AnvilRun (ADR-0113)
    flags — the recipe (--search-recipe) plus, under --search-alloc head,
    the allocation head's tau from the SERVING ckpt's record with the
    floor. [] = the pre-wiring loop (no search directive). One derivation
    for generation and the with-lookahead arms, so both play the run's
    behavior policy."""
    recipe = (getattr(a, "search_recipe", "") or "").split()
    if not recipe:
        return []
    out = list(recipe)
    if getattr(a, "search_alloc", "head") == "head" and ckpt:
        tau = alloc_tau_of(ckpt)
        if tau is not None:
            out += ["-searchalloc", f"{tau:.5f}", "-searchfloor", str(getattr(a, "search_floor", 0.1))]
    return out


def games_cmd(
    purpose: str, games: int, start_index: int, a, bridge_seats: "int | None" = None,
    forge_args: "list[str] | None" = None, heap: "str | None" = None, labels: "bool | None" = None,
) -> list[str]:
    """The harness `launch` flags for one generation batch (no interpreter,
    no verb): what `_launch_games` runs alone and what `launch_queue` puts
    in a group spec. The chunk is the batch's own (`batch_chunk`), so a
    batch is cut into the same worker invocations either way."""
    cmd = [
        "--pool",
        "--pool-format",
        getattr(a, "pool_format", "dc"),
        "--format",
        getattr(a, "format", "Commander"),
        "--games",
        str(games),
        "--games-per-pair",
        str(a.games_per_pair),
        "--start-index",
        str(start_index),
        "--workers",
        str(a.workers),
        "--chunk",
        str(batch_chunk(games, a.workers, a.chunk)),
        "--bridge",
        fleet_bridge(a),
        "--obs",
        "--census",
        "--purpose",
        purpose,
        "--seed-base",
        str(a.seed_base),
    ]
    if bridge_seats is not None:
        # §6d mixed-opponent batch: only this seat is model-driven; the
        # other seat is the heuristic AI (the eval-arm configuration).
        cmd += ["--bridge-seats", str(bridge_seats)]
    if getattr(a, "reask", False):
        cmd.append("--reask")
    if forge_args:
        # the search directive on the generation workers (ADR-0113) — the
        # rows the trainer joins (--labels: per-worker labels.jsonl, the
        # store's search.jsonl at ingest). The = form: the value starts with '-'.
        cmd += [f"--forge-args={' '.join(forge_args)}"]
    if bool(forge_args) if labels is None else labels:
        cmd += ["--labels"]
    if getattr(a, "jar", None):
        cmd += ["--jar", str(a.jar)]
    if heap:
        cmd += ["--heap", heap]
    return cmd


def drop_stale_serve_files(mu_path: Path) -> bool:
    """A fresh attempt at an iteration starts from no server files: the mu
    file, and the counts file beside it. The fleet merges new counts into an
    existing counts file, so a failed attempt's declined asks would otherwise
    be charged to the retry and could trip the first-iteration gate."""
    counts = Path(str(mu_path) + ".counts.json")
    had = mu_path.exists() or counts.exists()
    mu_path.unlink(missing_ok=True)
    counts.unlink(missing_ok=True)
    return had


def _new_run_dir(purpose: str, before: set) -> Path:
    # run dirs only: a queue's spec and record files share the purpose's prefix
    new = {d for d in set(glob.glob(str(RUNS_DIR / f"{purpose}-*"))) - before if (Path(d) / "run.json").exists()}
    if len(new) != 1:
        raise RuntimeError(f"expected one new run dir for {purpose}, got {new}")
    return Path(new.pop())


def _launch_games(
    purpose: str, games: int, start_index: int, a, bridge_seats: "int | None" = None,
    forge_args: "list[str] | None" = None, heap: "str | None" = None,
) -> Path:
    before = set(glob.glob(str(RUNS_DIR / f"{purpose}-*")))
    _run([sys.executable, "-m", "anvil.bridge.harness", "launch",
          *games_cmd(purpose, games, start_index, a, bridge_seats, forge_args, heap)])
    return _new_run_dir(purpose, before)


def queue_id(group: str) -> str:
    """A new queue's id: the group name and the launch time."""
    return f"{group}-{time.strftime('%Y%m%d-%H%M%S')}"


def launch_queue(group: str, slots: int, members: "list[tuple[str, list[str], int | None]]",
                 gid: "str | None" = None) -> list[Path]:
    """Play several harness runs through one queue (M13 Build 2; the
    harness's `launch-group`). `members` = (purpose, launch flags, cap on
    live workers or None), in queue order. Returns each member's new run
    dir, in the same order. `gid` names the queue (default `queue_id(group)`),
    so a caller can record which queue it launched before the queue exists."""
    before = {p: set(glob.glob(str(RUNS_DIR / f"{p}-*"))) for p, _, _ in members}
    gid = gid or queue_id(group)
    if (RUNS_DIR / "queues" / f"{gid}.spec.json").exists():
        raise RuntimeError(f"queue {gid} exists already")
    (RUNS_DIR / "queues").mkdir(parents=True, exist_ok=True)
    spec = RUNS_DIR / "queues" / f"{gid}.spec.json"
    spec.write_text(json.dumps(
        {"group": gid, "slots": slots,
         "members": [{"argv": argv, "max_active": cap} for _, argv, cap in members]}, indent=1) + "\n")
    _run([sys.executable, "-m", "anvil.bridge.harness", "launch-group", str(spec)])
    return [_new_run_dir(p, before[p]) for p, _, _ in members]


class GenerationPaused(Exception):
    """Generation stopped with games still to play (a STOP in a harness dir).
    The loop exits as paused and ingests nothing; the relaunch resumes it."""


def _games_done(run_dir: Path) -> "dict[str, set[int]]":
    """Each worker invocation's finished game indices: {inv dir name: {i}}."""
    done: dict[str, set[int]] = {}
    for f in sorted(Path(run_dir).glob("workers/inv-*/games.jsonl")):
        ids = set()
        for line in f.read_text().splitlines():
            try:
                ids.add(int(json.loads(line)["i"]))
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                continue
        done[f.parent.name] = ids
    return done


def batches_short(run_dirs: "list[Path]") -> "list[tuple[str, int, int]]":
    """The run dirs with games still to play: (name, finished or skipped, games)."""
    short = []
    for rd in run_dirs:
        rd = Path(rd)
        m = json.loads((rd / "run.json").read_text())
        n = len(set().union(*_games_done(rd).values()) if _games_done(rd) else set())
        skips = rd / "skips.json"
        if skips.exists():
            n += len(json.loads(skips.read_text())["indices"])
        if n < m["games"]:
            short.append((rd.name, n, m["games"]))
    return short


def resumable_runs(todo: "list[tuple[str, int, int, int]]", stores: bool = True) -> "list[Path] | None":
    """The unfinished run dirs of an interrupted generation, one per batch
    still to store, or None when the iteration must start those batches
    again. `todo` = (purpose, games, start_index, seed_base). A batch's dir
    is its newest run dir with no store; its manifest must name the same
    games, start index and seed base, so the resumed games are the ones a
    fresh launch would play. Several dirs must be members of one queue (the
    harness resumes a group as a whole); a single dir may stand alone.
    `stores=False` is for runs that are never ingested (the in-loop reads):
    a batch's dir is then its newest run dir, finished or not."""
    dirs: list[Path] = []
    for purpose, games, start, seed_base in todo:
        cands = [Path(c) for c in sorted(glob.glob(str(RUNS_DIR / f"{purpose}-*")))
                 if (Path(c) / "run.json").exists()
                 and not (stores and (TRAJ_DIR / Path(c).name / "manifest.json").exists())]
        if not cands:
            return None
        m = json.loads((cands[-1] / "run.json").read_text())
        if (m.get("games"), m.get("start_index", 0), m.get("seed_base")) != (games, start, seed_base):
            return None
        dirs.append(cands[-1])
    groups = {(json.loads((d / "run.json").read_text()).get("queue") or {}).get("group") for d in dirs}
    if len(groups) != 1:
        return None
    group = groups.pop()
    if group is None:
        return dirs if len(dirs) == 1 else None
    rec_path = RUNS_DIR / "queues" / f"{group}.queue.json"
    if not rec_path.exists():
        return None
    members = json.loads(rec_path.read_text())["runs"]
    if not {d.name for d in dirs} <= set(members) or not all((RUNS_DIR / n / "run.json").exists() for n in members):
        return None
    return dirs


def purge_partial_attempts(run_dirs: "list[Path]", mu_path: Path) -> "dict[str, int]":
    """Before a resume: drop what the interrupted games left behind. A game
    in flight at the stop is played again from its seed, and under search
    the second attempt need not repeat the first (serving numerics), so the
    first attempt's rows must not be joined to the second's frame.
    - `mu_path` (the iteration's behavior-policy records): rows of games no
      invocation finished are dropped; the replay writes them again.
    - each invocation's `labels.jsonl` (search and rollout rows): rows of
      games that invocation did not itself finish are dropped.
    An uninterrupted iteration never calls this. Returns the dropped counts."""
    dropped = {"mu": 0, "labels": 0}
    finished: set[int] = set()
    for rd in run_dirs:
        per_inv = _games_done(rd)
        for ids in per_inv.values():
            finished |= ids
        for lab in sorted(Path(rd).glob("workers/inv-*/labels.jsonl")):
            own = per_inv.get(lab.parent.name, set())
            keep, n_drop = [], 0
            for line in lab.read_text().splitlines(keepends=True):
                try:
                    i = json.loads(line).get("i")
                except (json.JSONDecodeError, AttributeError):
                    n_drop += 1  # a line cut off by the stop
                    continue
                if i is not None and int(i) not in own:
                    n_drop += 1
                    continue
                keep.append(line if line.endswith("\n") else line + "\n")
            if n_drop:
                tmp = lab.with_suffix(".jsonl.tmp")
                tmp.write_text("".join(keep))
                tmp.replace(lab)
                dropped["labels"] += n_drop
    if mu_path.exists():
        keep, n_drop = [], 0
        for line in mu_path.read_text().splitlines(keepends=True):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                n_drop += 1
                continue
            if "g" in r and int(r["g"]) not in finished:
                n_drop += 1
                continue
            keep.append(line if line.endswith("\n") else line + "\n")
        if n_drop:
            tmp = mu_path.with_suffix(".jsonl.tmp")
            tmp.write_text("".join(keep))
            tmp.replace(mu_path)
            dropped["mu"] = n_drop
    return dropped


_LINE_I = re.compile(rb'"i":\s*(-?\d+)')
_LINE_G = re.compile(rb'"g":\s*(-?\d+)')


def _indices(path: Path, pattern: "re.Pattern[bytes]", head: int = 160, only: "bytes | None" = None) -> "set[int]":
    """The game indices a worker file names, read line by line: the first match of `pattern` in each line's
    first `head` bytes (each record names its game near its start), on lines that start with `only` if given."""
    out: set[int] = set()
    if not path.exists():
        return out
    with open(path, "rb") as fh:
        for line in fh:
            if only is not None and not line.startswith(only):
                continue
            m = pattern.search(line, 0, head)
            if m:
                out.add(int(m.group(1)))
    return out


def unfinished_invocations(run_dir: Path) -> "dict[str, list[int]]":
    """A run's worker invocations that started a game they did not finish: {inv dir name: the indices}. A game
    is started by an invocation when its observation index, its census (a game's `start` record) or its labels
    name it, and finished when its own games.jsonl has a whole line for it (a crash the worker caught is a
    finished game; a worker killed or stopped mid-game leaves one unfinished). Every file is streamed."""
    out: dict[str, list[int]] = {}
    searched = False
    try:
        rj = json.loads((Path(run_dir) / "run.json").read_text())
        searched = bool(rj.get("labels")) or "-search" in str(rj.get("forge_args") or "").split()
    except (OSError, json.JSONDecodeError, AttributeError):
        pass
    for wd in sorted(Path(run_dir).glob("workers/inv-*")):
        own: set[int] = set()
        if (wd / "games.jsonl").exists():
            with open(wd / "games.jsonl", "rb") as fh:
                for line in fh:
                    if not line.endswith(b"\n"):
                        continue  # a record cut off by the stop
                    try:
                        own.add(int(json.loads(line)["i"]))
                    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                        continue
        started = (_indices(wd / "obs.idx.jsonl", _LINE_G)
                   | _indices(wd / "census.jsonl", _LINE_G, only=b'{"ev":"start"')
                   | _indices(wd / "census.jsonl", _LINE_G, only=b'{"ev": "start"')
                   | _indices(wd / "labels.jsonl", _LINE_I))
        if left := sorted(started - own):
            out[wd.name] = left
        elif searched and own and not _has_leak_tally(wd):
            # a searched worker killed between games: every game it started is finished, but it never wrote its
            # leak tally (written at a clean exit), so the leak monitor's coverage of its games is unknown and the
            # invocation is replayed whole
            out[wd.name] = sorted(own)
    return out


def _has_leak_tally(wd: Path) -> bool:
    """Whether a worker's out.log carries its `search_leaks N of M searched windows` line (streamed)."""
    log = wd / "out.log"
    if not log.exists():
        return False
    with open(log, "rb") as fh:
        return any(line.startswith(b"search_leaks ") for line in fh)


def yield_voids(run_dir: Path) -> "list[int]":
    """The game indices a run's GPU-yield guard voided (the harness's `yield-draws.jsonl`). The ledger is keyed
    by index alone, so it cannot say which attempt of a replayed game it voided."""
    f = Path(run_dir) / "yield-draws.jsonl"
    if not f.exists():
        return []
    out = []
    with open(f) as fh:
        for line in fh:
            try:
                out.append(int(json.loads(line)["i"]))
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                out.append(-1)  # an unreadable entry is a void of unknown game
    return out


def quarantine_unfinished(run_dirs: "list[Path]") -> "dict[str, int]":
    """Move every unfinished invocation of the runs out of `workers/` whole, into
    `<run>/quarantine/<time>/`, and log each move in `<run>/quarantine.jsonl`. Nothing that reads `workers/`
    (the harness's completed games, the trajectory store, the lookahead loader, the reads) sees them again,
    and the harness plays their games again on a resume, the finished ones included, so each game's frame,
    census, labels and outcome come from one invocation that finished it. The run's merged outcome files
    (`games.jsonl`, `summary.json`) are removed with them, so no reader takes an outcome of a moved attempt
    and the harness rebuilds them from the invocations that stay. A run with a GPU-yield void is refused: its
    ledger names games by index alone, and moving an attempt could carry its void to the replay.
    Returns the counts moved."""
    moved = {"invocations": 0, "games_unfinished": 0}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for rd in run_dirs:
        rd = Path(rd)
        bad = unfinished_invocations(rd)
        if not bad:
            continue
        if voids := yield_voids(rd):
            raise SystemExit(f"[quarantine] {rd.name} has GPU-yield voids {voids[:5]} and unfinished invocations "
                             f"{sorted(bad)[:5]}: reconcile it by hand (nothing was moved)")
        dest = rd / "quarantine" / stamp
        k = 0
        while dest.exists():
            k += 1
            dest = rd / "quarantine" / f"{stamp}-{k}"
        dest.mkdir(parents=True)
        for merged in ("games.jsonl", "summary.json"):
            (rd / merged).unlink(missing_ok=True)
        with open(rd / "quarantine.jsonl", "a") as log:
            for name, left in bad.items():
                (rd / "workers" / name).rename(dest / name)
                log.write(json.dumps({"inv": name, "to": str((dest / name).relative_to(rd)), "unfinished": left,
                                      "at": stamp}) + "\n")
                moved["invocations"] += 1
                moved["games_unfinished"] += len(left)
    return moved


def lost_segment_s(open_path: Path, run_dirs: "list[Path]") -> float:
    """Box time of a generation segment that ended without closing (the loop
    was killed): from the segment's recorded start to the last game any
    member finished. The relaunch charges it to the wall budget, since the
    games it produced are kept. 0.0 when there is no open segment."""
    if not open_path.exists():
        return 0.0
    try:
        t0 = float(json.loads(open_path.read_text())["t0"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return 0.0
    ends = [f.stat().st_mtime for rd in run_dirs for f in Path(rd).glob("workers/inv-*/games.jsonl")]
    return max(0.0, max(ends, default=t0) - t0)


# The Monte Carlo opponent of record (ADR-0129): the desktop mode's counts
# with the count budget at 8 rounds (5 base + 3 extra). `scripts/m13_mc.sh`
# `count_props 8` builds the same string; a test holds the two equal.
MC_PROPS = (
    "FLAT_MC_MAX_CANDIDATES=8,FLAT_MC_EXTRA_CANDIDATES=5,FLAT_MC_TARGET_VARIANTS=3,FLAT_MC_MAX_PLAYOUT_PLAYS=10"
    ",FLAT_MC_COMBO_PLAYOUT_PLAYS=20,FLAT_MC_OPPONENT_LOOKAHEAD=50,FLAT_MC_ATTACK=true,FLAT_MC_BROAD_DISCOVERY=true"
    ",FLAT_MC_PRUNING=true,FLAT_MC_CATEGORY_HOLD=true,FLAT_MC_ADAPTIVE_PLAYOUT=true,FLAT_MC_CONSIDER_HOLDING=true"
    ",FLAT_MC_MULLIGAN=true,FLAT_MC_COUNT_BUDGET=true,FLAT_MC_ROLLOUTS_PER_CANDIDATE=5,FLAT_MC_EXTRA_ROUNDS=3"
)


def iteration_batches(
    name: str, k: int, games: int, heur_frac: float, mc_frac: float = 0.0
) -> list[tuple[str, int, int, "int | None"]]:
    """§6d generation plan for one iteration: (purpose, n_games,
    start_index_offset, bridge_seats). Mirror batch first; heuristic-opponent
    games split evenly across seat assignments for symmetry. `mc_frac` of
    the iteration's games (M13 pin 7) come OUT of the heuristic-seat share
    and are played against the Monte Carlo heuristic: batches `m0` / `m1`
    after the plain ones, so the plain batches keep the offsets they had
    (`is_mc_batch` tells them apart)."""
    n_heur = int(round(games * heur_frac))
    n_mc = int(round(games * mc_frac))
    if n_mc > n_heur:
        raise ValueError(f"mc_frac {mc_frac} exceeds heur_frac {heur_frac}: the Monte Carlo share is taken "
                         "from the heuristic-seat games")
    n_plain = n_heur - n_mc
    h0 = n_plain // 2
    h1 = n_plain - h0
    m0 = n_mc // 2
    m1 = n_mc - m0
    n_mirror = games - n_heur
    out = [(f"{name}-i{k:03d}", n_mirror, 0, None)]
    off = n_mirror
    for sfx, n, seat in (("h0", h0, 0), ("h1", h1, 1), ("m0", m0, 0), ("m1", m1, 1)):
        if n:
            out.append((f"{name}-i{k:03d}{sfx}", n, off, seat))
        off += n
    return out


def mc_cap(a) -> int:
    """Live workers one Monte Carlo batch may hold: --mc-max-active, else an
    eighth of the fleet, so the two seat batches together hold a quarter."""
    return int(getattr(a, "mc_max_active", 0) or 0) or max(1, a.workers // 8)


def is_mc_batch(purpose: str) -> bool:
    """A Monte Carlo batch of `iteration_batches` (purpose `<name>-iNNNm<seat>`)."""
    return purpose[-2:] in ("m0", "m1") and purpose[-6:-2].startswith("i") and purpose[-5:-2].isdigit()


def queue_order(batches: list, mc_cap: int) -> "list[tuple[int, int | None]]":
    """The iteration's queue: (batch index, cap on live workers). Monte
    Carlo batches go first, each capped, so their long games start at the
    iteration's opening and overlap everything else; the rest follow in
    plan order, uncapped. With two Monte Carlo batches at `mc_cap` each, at
    most 2 x mc_cap workers hold a Monte Carlo game at once."""
    mc = [j for j, b in enumerate(batches) if is_mc_batch(b[0])]
    rest = [j for j, b in enumerate(batches) if not is_mc_batch(b[0])]
    return [(j, mc_cap) for j in mc] + [(j, None) for j in rest]


def drill_slice(rows: list[dict], k: int, ppi: int) -> list[dict]:
    """Rotating per-iteration window over the drill selection: iteration k
    takes ppi rows starting at (k*ppi) mod n, wrapping — every point is
    re-drilled fresh (by the then-current ckpt) once per full cycle."""
    n = len(rows)
    start = (k * ppi) % n
    return [rows[(start + i) % n] for i in range(min(ppi, n))]


def _drill_phase(
    args,
    state: dict,
    k: int,
    drill_dir: Path,
    port: int | None = None,
    workers: int | None = None,
) -> list[str]:
    """M4 D3 drill-mixed generation: a rotating slice of the selection list
    is re-drilled — mainline replay argmax on the PINNED source ckpt (the
    only policy those games replay under), completions SAMPLED by the
    current training ckpt with mu records. Fork frames ingest as their own
    drill-provenance stores and join this iteration's store group: fresh
    now, replay-aged later, exactly like game stores. Returns store paths."""
    drill_dir.mkdir(exist_ok=True)
    rows = [json.loads(line) for line in open(args.drill_selection)]
    sl = drill_slice(rows, k, args.drill_points_per_iter)
    subset = drill_dir / "slice.jsonl"
    subset.write_text("".join(json.dumps(r) + "\n" for r in sl))
    tag = f"mix{k:03d}"
    _run(
        [
            sys.executable,
            "-m",
            "anvil.grindstone",
            "plan",
            "--curation",
            str(subset),
            "--out",
            str(drill_dir / "plan"),
            "--ckpt",
            args.drill_replay_ckpt,
            "--k",
            str(args.drill_k),
            "--anchor",
            "selected",
            "--tag",
            tag,
        ]
    )
    before = set(glob.glob(str(RUNS_DIR / f"drill{tag}-*")))
    _run(
        [
            sys.executable,
            "-m",
            "anvil.grindstone",
            "generate",
            "--manifest",
            str(drill_dir / "plan"),
            "--port",
            str(port or args.port),
            "--workers",
            str(workers or args.workers),
            "--servers",
            str(servers_for(workers or args.workers, args.servers)),
            "--fork-obs",
            "--sample-forks",
            "--drill-ckpt",
            state["ckpt"],
        ]
    )
    new_dirs = sorted(set(glob.glob(str(RUNS_DIR / f"drill{tag}-*"))) - before)
    if not new_dirs:
        raise RuntimeError(f"drill phase produced no run dirs (tag {tag})")
    stores = []
    for rd in new_dirs:
        _run([sys.executable, "-m", "anvil.store", "ingest", rd, "--forks"])
        stores.append(str(TRAJ_DIR / (Path(rd).name + "-forks")))
    return stores


def _seq_phase(
    args,
    state: dict,
    k: int,
    seq_dir: Path,
    drill_dir: Path,
    port: int | None = None,
    workers: int | None = None,
) -> list[str]:
    """ADR-0054 C-seq campaign: forced-seq labels (natural/hold-N/act-N × K)
    at THIS iteration's drill slice, arms answered by the CURRENT ckpt —
    labels are policy-conditional and regenerate fresh every iteration.
    Labels-only (forced-branch pin 3): L_seq's fork windows come from the
    drill phase's fork stores at the same points; both phases replay the
    mainline argmax on the pinned replay ckpt, so labels and windows
    describe the same fork states (drift = the known ~1-2% replay class,
    absorbed as label noise; unjoined points drop in seqlabels). Returns
    the campaign run dirs (seqlabels.load_rows takes them verbatim)."""
    seq_dir.mkdir(exist_ok=True)
    tag = f"seq{k:03d}"
    _run(
        [
            sys.executable,
            "-m",
            "anvil.grindstone",
            "plan",
            "--curation",
            str(drill_dir / "slice.jsonl"),
            "--out",
            str(seq_dir / "plan"),
            "--ckpt",
            args.drill_replay_ckpt,
            "--k",
            str(args.seq_k),
            "--anchor",
            "selected",
            "--tag",
            tag,
        ]
    )
    before = set(glob.glob(str(RUNS_DIR / f"drill{tag}-*")))
    _run(
        [
            sys.executable,
            "-m",
            "anvil.grindstone",
            "generate",
            "--manifest",
            str(seq_dir / "plan"),
            "--port",
            str(port or args.port),
            "--workers",
            str(workers or args.workers),
            "--servers",
            str(servers_for(workers or args.workers, args.servers)),
            "--force-seq",
            str(args.seq_n),
            "--drill-ckpt",
            state["ckpt"],
        ]
    )
    new_dirs = sorted(set(glob.glob(str(RUNS_DIR / f"drill{tag}-*"))) - before)
    if not new_dirs:
        raise RuntimeError(f"seq campaign produced no run dirs (tag {tag})")
    n_rows = sum(
        1 for rd in new_dirs for f in Path(rd).glob("workers/inv-*/labels.jsonl") for _ in open(f)
    )
    print(f"[selfplay] iteration {k}: seq campaign {len(new_dirs)} runs, {n_rows} label rows")
    return new_dirs


def _drill_eval_phase(args, state: dict, k: int, it_dir: Path) -> None:
    """Mid-run drill-evalset decomposition (M4, post-ADR-0031): run
    `grindstone eval` on the held-out evalset with the just-accepted
    ckpt. ADVISORY by design — mechanism-flat is a judgment, not a
    drift, so this never halts; the operator answers a flat read by
    touching <out>/STOP. Per-bin paired deltas (vs the evalset's pinned
    baseline_eval re-measurement, D2.4) land in <iter>/drill-eval.json,
    stdout, and a notify ping. monitor.jsonl stays one-row-per-iteration."""
    out = it_dir / "drill-eval.json"
    if out.exists():
        print(f"[selfplay] iteration {k}: reusing drill eval")
        return
    es = Path(args.drill_eval_set)
    before = set(es.glob("eval-*.json"))
    _run(
        [
            sys.executable,
            "-m",
            "anvil.grindstone",
            "eval",
            "--evalset",
            str(es),
            "--ckpt",
            state["ckpt"],
            "--port",
            str(args.port),
            "--workers",
            str(args.workers),
            "--servers",
            str(fleet_size(args)),
        ]
    )
    new = sorted(set(es.glob("eval-*.json")) - before)
    if not new:
        raise RuntimeError(f"drill eval wrote no report under {es}")
    rep = json.loads(new[-1].read_text())
    out.write_text(json.dumps(rep, indent=2) + "\n")
    deltas = {b: round(v["winrate"] - v["baseline"], 4) for b, v in rep["per_bin"].items()}
    print(
        f"[selfplay] iteration {k}: drill-eval paired deltas {deltas} "
        f"(overall {rep['winrate']} vs baseline {rep['baseline']})"
    )
    _notify(f"anvil {args.name}: drill-eval iter {k}", json.dumps(deltas))


def replay_mixture(
    groups: list[list[str]], replay: int, fresh_weight: float, replay_weight: float
) -> tuple[list[str], list[float]]:
    """Flatten the last `replay` iteration GROUPS into rl.py's store/weight
    lists: every store of the newest group gets the fresh weight, all older
    groups' stores the replay weight (§6d: the replay window is measured in
    iterations, not stores)."""
    mix_groups = groups[-replay:]
    stores = [s for grp in mix_groups for s in grp]
    n_fresh = len(mix_groups[-1])
    weights = [replay_weight] * (len(stores) - n_fresh) + [fresh_weight] * n_fresh
    return stores, weights


def _pay_head_stats(ckpt_path) -> dict:
    """M9 D4 recipe pin 6 (second half): the payment head's own movement.

    The probe's negative branch retires the formulation, so a negative has to
    separate "the head moved and it didn't help" from "the head never moved"
    (the latter routes to dose, not to the graveyard). pay_bias starts at
    +2.0 and pay_kind_emb at exactly zero, so both series read as displacement
    from a known origin. Diagnostic only — never guarded."""
    try:
        import torch

        ck = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        m = ck["model"]
        from anvil.training.dataset import TASKS

        out = {}
        if "pay_bias" in m:
            out["bias"] = round(float(m["pay_bias"][TASKS["pay_class"]]), 4)
        if "pay_kind_emb.weight" in m:
            w = m["pay_kind_emb.weight"].float()
            out["kind_rms"] = round(float(w.pow(2).mean().sqrt()), 5)
        return out
    except Exception as e:  # diagnostic only — never break the loop
        return {"error": str(e)}


def _pay_drill_score(ckpt_path, drill_dir, embed, out_path) -> dict:
    """M9 D4 recipe pin 7: fold the payment-drill accuracy read into the loop.

    The observe frames are checkpoint-INDEPENDENT (the fork replayed to the
    window and banked the serve path's own option labels), so scoring an
    iteration is an offline featurize+argmax over ~290 banked frames — cheap
    enough to run every iteration, which makes the pre-registered gate
    readable live in analysis.md instead of at post-mortem. Scores the ckpt
    the iteration PRODUCED (the candidate), not the one it served."""
    d = Path(drill_dir)
    cmd = [
        "uv",
        "run",
        "python",
        str(REPO / "scripts" / "payment_drill_score.py"),
        "score",
        "--jobs",
        str(d / "observe-jobs.jsonl"),
        "--certout",
        str(d / "observe-certout.jsonl"),
        "--obs",
        *[str(x) for x in sorted(d.glob("observe-lane-*.obs.zst"))],
        "--ckpt",
        str(ckpt_path),
        "--embed",
        str(embed),
        "--out",
        str(out_path),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    except Exception as e:
        return {"error": str(e)}
    res: dict = {}
    for line in r.stdout.splitlines():
        t = line.split()
        # "  positive     overall: 2/64 = 0.031"
        if len(t) == 5 and t[1] == "overall:" and t[0] in ("positive", "auto_correct"):
            n, d_ = t[2].split("/")
            res[t[0]] = {"n": int(n), "d": int(d_), "acc": float(t[4])}
    if not res:
        res = {"error": (r.stderr or r.stdout)[-400:]}
    return res


def _census_tallies(run_dirs) -> dict:
    """Field semantics mirror scripts/arms_report.py: priority records carry
    veto (string reason) / pick=="pass" / else cast. Accepts one run dir or a
    list (§6d iteration batch groups); the by=bridge filter keeps every rate
    model-seat-only regardless of opponent mix. A search copy's rows (`copy`)
    count in every tally except live_first_cast, the casts guard's basis: the
    copies' rows are search volume, which follows the allocation threshold."""
    from collections import Counter

    dirs = run_dirs if isinstance(run_dirs, (list, tuple)) else [run_dirs]
    c: Counter[str] = Counter()
    for f in (f for rd in dirs for f in Path(rd).glob("workers/inv-*/census.jsonl")):
        for line in open(f):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue  # torn tail line from a killed worker (e.g. OOM)
            if r.get("by") != "bridge":
                continue
            c["bridged"] += 1
            if r.get("fallback") is True:
                c["fallback"] += 1
            if r.get("m") == "chooseSpellAbilityToPlay":
                if r.get("veto"):
                    c["veto"] += 1
                    if not r.get("reask"):
                        c["first_veto"] += 1
                elif r.get("pick") == "pass":
                    c["pass"] += 1
                else:
                    c["cast"] += 1
                    if r.get("reask"):
                        # re-ask rescue: a cast realized on attempt >0 —
                        # pre-reask this window would have been a forced pass
                        c["reask_rescued"] += 1
                    else:
                        c["first_cast"] += 1
                        if not r.get("copy"):
                            c["live_first_cast"] += 1
            if r.get("m") == "payManaCost" and r.get("pick") is not None:
                # M9 rung 3 (§3c goal surface): sampled payment-deviation
                # tally — the D4 probe's cheapest signal. Argmax deviation is
                # NOT derivable here (generation samples); it rides the
                # drill-eval pass.
                c["pay_windows"] += 1
                if r.get("pick") != "auto":
                    c["pay_deviate"] += 1
                    # M9 D4 recipe pin 6: the payment head's analogue of the
                    # veto channel. The serve path reason-codes every directed
                    # execution (directed_ok / directed_salvage /
                    # directed_fail) and records the leftover float; none of it
                    # was reaching the loop. TELEMETRY ONLY — deterrence-family
                    # pricing is closed (ADR-0062) and a priced failure would
                    # confound the probe. Spikes are anomaly-set entries.
                    ex = r.get("exec")
                    if ex:
                        c[f"pay_{ex}"] += 1
                    if r.get("float_residue"):
                        c["pay_residue_windows"] += 1
                        c["pay_residue_mana"] += int(r["float_residue"])
            for k in ("dropped", "forced"):
                if r.get(k):
                    c[f"combat_{k}"] += r[k]
    c["veto_rate"] = round(c["veto"] / max(1, c["veto"] + c["cast"]), 4)
    if c["pay_windows"]:
        c["pay_deviation_rate"] = round(c["pay_deviate"] / c["pay_windows"], 4)
    if c["pay_deviate"]:
        # denominators are DEVIATIONS, not windows: auto picks never execute a
        # directed plan, so folding them in would dilute the failure signal
        # exactly where it matters (m9-plan D4 recipe pin 6).
        c["pay_fail_rate"] = round(c["pay_directed_fail"] / c["pay_deviate"], 4)
        c["pay_salvage_rate"] = round(c["pay_directed_salvage"] / c["pay_deviate"], 4)
        c["pay_residue_rate"] = round(c["pay_residue_windows"] / c["pay_deviate"], 4)
    # M3 D1: chain-independent basis — each window contributes exactly one
    # first attempt (census "reask" marks attempts > 0 only), so re-ask chains
    # can't inflate this the way they inflate veto_rate. Done-when #1 reads it.
    c["first_veto_rate"] = round(c["first_veto"] / max(1, c["first_veto"] + c["first_cast"]), 4)
    if c.get("reask_rescued") or c.get("veto"):
        # rescue rate = vetoed intents eventually realized in the same window
        c["reask_rescue_rate"] = round(c["reask_rescued"] / max(1, c["veto"]), 4)
    return dict(c)


def _backfill_live_baseline(state: dict, name: str, runs_dir: Path | None = None) -> str | None:
    """Give a baseline that has no live_casts_per_game one, from the run's
    first iteration's run dirs. The figure is accepted only when the same dirs
    reproduce the stored casts_per_game: that is the proof they hold the
    baseline's games. Returns the line to print, or None when the baseline is
    absent or already has the figure. Without it the casts guard reads all rows."""
    base = state.get("baseline")
    if not base or base.get("live_casts_per_game") is not None:
        return None
    root = runs_dir or RUNS_DIR
    dirs = sorted(d for sfx in ("", "h0", "h1", "m0", "m1") for d in glob.glob(str(root / f"{name}-i000{sfx}-*")))
    games = _game_stats(dirs).get("games") if dirs else 0
    if not games:
        return (f"[selfplay] live casts baseline not backfilled: no games under {root}/{name}-i000*; "
                "the casts guard reads all rows")
    census = _census_tallies(dirs)
    all_rows = round(census.get("first_cast", 0) / games, 2)
    if all_rows != base.get("casts_per_game"):
        return (f"[selfplay] live casts baseline not backfilled: {name}-i000* give casts_per_game {all_rows}, "
                f"the baseline holds {base.get('casts_per_game')}; the casts guard reads all rows")
    base["live_casts_per_game"] = round(census.get("live_first_cast", 0) / games, 2)
    return (f"[selfplay] live casts baseline backfilled from {len(dirs)} run dirs: "
            f"{base['live_casts_per_game']} per game (all rows {all_rows}, as recorded)")


def serve_health(counts_path: Path) -> "dict | None":
    """The generation fleet's own account of an iteration, from the counts
    file it writes at stop: asks it declined, by tag (`fallbacks`), and the
    ones among them where the model raised (`model_errors`). None when the
    fleet left no file. The census's `fallback` is the engine's count of the
    answers it refused; this is the server's count of the asks it could not
    answer, and the two do not overlap."""
    if not counts_path.exists():
        return None
    c = json.loads(counts_path.read_text())
    fb = {t: int(n) for t, n in (c.get("fallbacks") or {}).items() if n}
    me = {t: int(n) for t, n in (c.get("model_errors") or {}).items() if n}
    return {"fallbacks": fb, "fallbacks_total": sum(fb.values()),
            "model_errors": me, "model_errors_total": sum(me.values())}


def first_iteration_gate(
    serve: "dict | None", tripwire_viol: "int | None", fallbacks_max: int = 0, tripwire_max: int = 10,
) -> list[str]:
    """The serve-path gate on the first iteration a launch completes. Any
    non-empty result halts the loop, whatever --guard-action says: these are
    faults in how the model is served or recorded, which no learning-rate
    change repairs. It reads three things a sampled server can get wrong
    without any greedy read noticing: asks the server declined, asks the
    model raised on, and behavior probabilities the trainer cannot reproduce
    (the mu tripwire). A missing counts file fails the gate, because a gate
    that was not read has not passed."""
    flags = []
    if serve is None:
        flags.append("gate: the generation server left no counts file")
    else:
        if serve["fallbacks_total"] > fallbacks_max:
            top = sorted(serve["fallbacks"].items(), key=lambda kv: -kv[1])[:4]
            flags.append(
                f"gate: server fallbacks {serve['fallbacks_total']} > {fallbacks_max} "
                f"({', '.join(f'{t} {n}' for t, n in top)}; model errors {serve['model_errors_total']})"
            )
    if tripwire_viol is not None and tripwire_viol > tripwire_max:
        flags.append(f"gate: tripwire_viol {tripwire_viol} > {tripwire_max}")
    return flags


def guard_flags(
    census: dict,
    rl: dict,
    baseline: dict | None,
    kl_max: float = 0.05,
    ent_mult: float = 2.0,
    veto_mult: float = 1.5,
    casts_floor: float = 0.8,
    seq_share_max: float | None = None,
    plan_share_max: float | None = None,
    sched_share_max: float | None = None,
    paylab_share_max: float | None = None,
    seedlab_share_max: float | None = None,
    sched_spike_mult: float | None = None,
    seedlab_spike_mult: float | None = None,
    lab_memorize_ratio: float | None = None,
    seedlab_calib_raw: float | None = None,
    paylab_calib_raw: float | None = None,
    follow_share_max: float | None = None,
    follow_calib_raw: float | None = None,
    distill_share_max: float | None = None,
    alloc_share_max: float | None = None,
    soft_share_max: float | None = None,
    surf_distill_share_max: float | None = None,
    state_spearman: float | None = None,
    spearman_floor: float | None = None,
    state_spearman_run: float | None = None,
    spearman_run_floor: float | None = None,
) -> list[str]:
    """ADR-0017 guard triplines. Any non-empty result rejects the iteration's
    checkpoint. The loop then halts, or under --guard-action rollback
    continues from the last accepted checkpoint (guard_decision). The guard
    exists because a collapse shows in monitor.jsonl long before anyone reads
    it; something has to act on the signal. kl is absolute (drift per
    iteration); entropy/veto compare against the run's iter-0 baselines.
    casts_floor (§6c anti-passivity): halt if live casts/game (the search
    copies' rows excluded) falls below this fraction of iter-0 — the cheapest
    way to zero vetoes under the rejected-intent penalty is to stop casting."""
    flags = []
    m = rl.get("mean") or {}
    # ADR-0085: share guards read the step MEDIAN (mean
    # fallback for pre-0085 rows) — the iteration mean is spike-dominated
    # under a heavy-tailed aux CE and trips on a statistic no step ever
    # showed; the spike gets its own tripline below.
    med = rl.get("med") or {}
    kl = m.get("kl_mu")
    if kl is not None and kl > kl_max:
        flags.append(f"guard: kl_mu {kl} > {kl_max}")
    # the search-row terms' shares (the plan-share twin; ADR-0113)
    for name, mx in (
        ("distill", distill_share_max),
        ("alloc", alloc_share_max),
        ("soft", soft_share_max),
        ("surf_distill", surf_distill_share_max),
    ):
        v = med.get(f"{name}_share", m.get(f"{name}_share"))
        if mx is not None and v is not None and v > mx:
            flags.append(f"guard: {name}_share {v} > {mx}")
    ss = med.get("seq_share", m.get("seq_share"))
    if seq_share_max is not None and ss is not None and ss > seq_share_max:
        # the seq term's share of PG mass is the ADR-0054
        # calibration invariant (~10%); the halt-worthy failure is the
        # term outgrowing its weight, which precedes the kl symptom
        flags.append(f"guard: seq_share {ss} > {seq_share_max}")
    ps = med.get("plan_share", m.get("plan_share"))
    if plan_share_max is not None and ps is not None and ps > plan_share_max:
        # the D6 twin of the seq-share guard: the aux term outgrowing its
        # calibrated weight precedes the kl symptom
        flags.append(f"guard: plan_share {ps} > {plan_share_max}")
    scs = med.get("sched_share", m.get("sched_share"))
    if sched_share_max is not None and scs is not None and scs > sched_share_max:
        # M10 v2 twin (same ADR-0057 invariant)
        flags.append(f"guard: sched_share {scs} > {sched_share_max}")
    pls = med.get("paylab_share", m.get("paylab_share"))
    if paylab_share_max is not None and pls is not None and pls > paylab_share_max:
        flags.append(f"guard: paylab_share {pls} > {paylab_share_max}")
    sls = med.get("seedlab_share", m.get("seedlab_share"))
    if seedlab_share_max is not None and sls is not None and sls > seedlab_share_max:
        flags.append(f"guard: seedlab_share {sls} > {seedlab_share_max}")
    if sched_spike_mult is not None:
        # decode confidence sharpening makes off-mode targets exponentially
        # surprising (measured: max step CE 7.7 -> 46.8 -> 543.5 across three
        # iterations at a stable ~3.2 median; ADR-0085)
        ce_max = (rl.get("spike") or {}).get("sched_ce_max")
        ce_med = med.get("sched_ce")
        if ce_max is not None and ce_med and ce_max > sched_spike_mult * ce_med:
            flags.append(
                f"guard: sched_ce_max {ce_max} > {sched_spike_mult}x median ({ce_med})"
            )
    if seedlab_spike_mult is not None:
        # ADR-0086: the spike tripline ported to the surviving CE term —
        # seedlab CE is a fixed certified batch, so a max/median blowup here
        # is head divergence, not off-mode target sampling
        sl_max = (rl.get("spike") or {}).get("seedlab_raw_max")
        sl_med = med.get("seedlab_raw")
        if sl_max is not None and sl_med and sl_max > seedlab_spike_mult * sl_med:
            flags.append(
                f"guard: seedlab_raw_max {sl_max} > {seedlab_spike_mult}x median ({sl_med})"
            )
    fs = med.get("follow_share", m.get("follow_share"))
    if follow_share_max is not None and fs is not None and fs > follow_share_max:
        flags.append(f"guard: follow_share {fs} > {follow_share_max}")
    if lab_memorize_ratio:
        # ADR-0088 memorization tripline (on per-step keys, and per ADR-0092
        # on the iteration MEDIAN of windowed per-step raws): a fixed batch
        # FITTED is an impulse on the trunk — per-step 2.73 -> 0.18 within
        # one iteration, measured; the share guard cannot see it (share
        # decays WITH the fit).
        lab_med = rl.get("lab_med") or {}
        for key, calib in (("seedlab_raw_step", seedlab_calib_raw),
                           ("paylab_raw_step", paylab_calib_raw),
                           ("follow_raw_step", follow_calib_raw)):
            mv = lab_med.get(key)
            if mv is not None and calib and mv < lab_memorize_ratio * calib:
                flags.append(
                    f"guard: {key} iteration-median {mv} < "
                    f"{lab_memorize_ratio}x calib ({round(calib, 5)})"
                )
    # ADR-0118: the value head's state-ranking Spearman on the frozen holdout
    # (the per-iteration row). The floor catches a head that has stopped
    # ranking states (collapse), not the drift itself: unanchored arms that
    # drifted still held 0.21–0.26, above the floor. The drift's bar (within
    # one SE of 0.374) is a pre-registered read, not a halt.
    if state_spearman is not None and spearman_floor and state_spearman < spearman_floor:
        flags.append(f"guard: state_spearman {state_spearman} < floor {spearman_floor}")
    # ADR-0124: the same collapse floor on the run-distribution holdout's row
    # (--state-bank-run); off by default. A floor is set from a measured value of
    # the row (that value minus two SE).
    if state_spearman_run is not None and spearman_run_floor and state_spearman_run < spearman_run_floor:
        flags.append(f"guard: state_spearman_run {state_spearman_run} < floor {spearman_run_floor}")
    if baseline:
        ent, ent0 = m.get("ent"), baseline.get("ent")
        if ent is not None and ent0 and ent > ent_mult * ent0:
            flags.append(f"guard: ent {ent} > {ent_mult}x iter-0 ({ent0})")
        veto, veto0 = census.get("veto_rate"), baseline.get("veto_rate")
        if veto is not None and veto0 and veto > veto_mult * veto0:
            flags.append(f"guard: veto_rate {veto} > {veto_mult}x iter-0 ({veto0})")
        basis = "live_casts_per_game"
        if census.get(basis) is None or not baseline.get(basis):
            basis = "casts_per_game"  # a baseline with no live figure (_backfill_live_baseline could not supply one)
        cpg, cpg0 = census.get(basis), baseline.get(basis)
        if cpg is not None and cpg0 and cpg < casts_floor * cpg0:
            flags.append(f"guard: {basis} {cpg} < {casts_floor}x iter-0 ({cpg0})")
    return flags


def _game_stats(run_dirs) -> dict:
    import statistics

    dirs = run_dirs if isinstance(run_dirs, (list, tuple)) else [run_dirs]
    rows = []
    for f in (f for rd in dirs for f in Path(rd).glob("workers/inv-*/games.jsonl")):
        for line in open(f):
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    # A game the yield guard voided (`yield_clock`) was never played out: it
    # leaves `games` (the casts-per-game denominator) and `statuses` (the
    # non-decisive flag's input) and is reported on its own.
    voided = sum(1 for r in rows if r.get("status") == "yield_clock")
    rows = [r for r in rows if r.get("status") != "yield_clock"]
    statuses: dict[str, int] = {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    return {
        "games": len(rows),
        "yield_voided": voided,
        "statuses": statuses,
        "turns_median": statistics.median(r["turns"] for r in rows) if rows else None,
        "seat0_wins": sum(
            1 for r in rows if r.get("status") == "won" and "(1)" in (r.get("winner") or "")
        ),
    }


def _rl_summary(train_dir: Path) -> dict:
    rows = [json.loads(line) for line in open(train_dir / "metrics.jsonl")]
    if not rows:
        return {}
    last = rows[-1]
    # per-key presence (not all-or-nothing): seq keys only appear after
    # iteration-0's calibration steps, and w_seq/seq_share only when the
    # C-seq term is active — a partial column still means something
    mean = {}
    for k in (
        "reward",
        "v0",
        "v0_masked",
        "rho_mean",
        "rho_clip",
        "kl_mu",
        "ent",
        "rej",
        "seq_raw",
        "seq_aux",
        "seq_share",
        # plan_share must be listed here: without it the ADR-0057 plan-share
        # guard reads None and can never fire
        "plan_act",
        "plan_delta",
        "plan_share",
        "sched_ce",
        "sched_live_ce",
        "sched_e",
        "sched_r",
        "sched_share",
        "paylab_raw",
        "paylab_pos",
        "paylab_auto",
        "paylab_share",
        "seedlab_raw",
        "seedlab_share",
        "seedlab_raw_step",
        "paylab_raw_step",
        "follow_raw",
        "follow_share",
        "follow_raw_step",
        # the search-row terms + the acted-window series (ADR-0113)
        "acted_frac",
        "acted_rho",
        "acted_kl",
        "distill_raw",
        "distill_share",
        # ADR-0118 / ADR-0119: the anchor's per-step terms + the trunk gradient-norm read
        "anchor_state_step",
        "anchor_leaf_step",
        "gn_pg",
        "gn_v",
        "gn_ent",
        "gn_plan",
        "gn_sched",
        "gn_distill",
        "gn_alloc",
        "gn_anchor",
        "alloc_raw",
        "alloc_pos",
        "alloc_share",
        "soft_raw",
        "soft_n",
        "soft_share",
        "gn_soft",
        "surf_distill_raw",
        "surf_distill_top1",
        "surf_distill_groups",
        "surf_distill_share",
        "gn_surf_distill",
        "ent_choice",
        "ent_tgt",
        "ent_x",
    ):
        vals = [r[k] for r in rows if k in r]
        if vals:
            mean[k] = round(sum(vals) / len(vals), 5)
    # ADR-0088 memorization tripline, on per-step keys (the acc[] row
    # values are per-trajectory ÷ traj_per_step; a guard on those halts
    # falsely) and, per ADR-0092, on the iteration
    # MEDIAN of the windowed per-step raws, not the minimum — a mixed-class
    # batch (paylab: positives ~3.7, autos ~0.35) gives auto-heavy windows a
    # low minimum by composition, not by fitting. The median still separates
    # memorization (measured: 2.73 → windows 1.68…0.18, median 0.58 = 0.21×)
    # from healthy learning (measured ≥ 0.5×); the share guards already read
    # the median (ADR-0085).
    first = {}
    lab_med = {}
    for k in ("paylab_raw_step", "seedlab_raw_step", "follow_raw_step"):
        vals = [r[k] for r in rows if k in r]
        if vals:
            first[k] = round(vals[0], 5)
            sv = sorted(vals)
            lab_med[k] = round(sv[len(sv) // 2], 5)
    # ADR-0085: the aux-share iteration MEAN is spike-dominated under a
    # heavy-tailed aux CE (a mean share of 1.50 beside a median of 0.18, from one
    # step at sched_ce 543.5 against a median of 3.2) — surface medians for the share
    # guards, and the CE max for the spike tripline.
    med = {}
    for k in (
        "seq_share",
        "plan_share",
        "sched_share",
        "paylab_share",
        "seedlab_share",
        "sched_ce",
        "seedlab_raw",
        "distill_share",
        "alloc_share",
        "soft_share",
        "surf_distill_share",
    ):
        vals = sorted(r[k] for r in rows if k in r)
        if vals:
            med[k] = round(vals[len(vals) // 2], 5)
    spike = {}
    ce_vals = [r["sched_ce"] for r in rows if "sched_ce" in r]
    if ce_vals:
        spike["sched_ce_max"] = round(max(ce_vals), 5)
    sl_vals = [r["seedlab_raw"] for r in rows if "seedlab_raw" in r]
    if sl_vals:
        spike["seedlab_raw_max"] = round(max(sl_vals), 5)
    return {
        "steps": last.get("step"),
        "traj": last.get("traj"),
        "tripwire_viol": last.get("tripwire_viol"),
        "skips": last.get("skips"),
        "mean": mean,
        "med": med,
        "spike": spike,
        "first": first,
        "lab_med": lab_med,
        "final": last,
    }


# ---- The rolling-back guard. ADR-0118 / ADR-0123 register the HALT as the
# response to a guard breach; --guard-action rollback is the unattended
# alternative for a one-off kl break that would otherwise stop the loop until
# someone relaunches it: the breached iteration is
# rejected exactly as under halt (REJECTED, the ckpt and the critic not advanced)
# and the loop continues from the last accepted ckpt with the learner's lr groups
# multiplied by --guard-lr-mult (the base --lr floored at --guard-lr-floor). A
# second breach within --guard-rollback-window iterations of the last rollback
# halts as today. The multiplier rides loop_state (lr_mult) for the rest of the
# loop; it never rises. The halt path is byte-identical with the flag off. ----
def guard_decision(
    guards: list[str],
    action: str,
    iteration: int,
    last_rollback: int | None,
    window: int,
    lr: float,
    lr_mult: float,
    mult: float,
    floor: float,
) -> tuple[str, float, dict | None]:
    """The pure decision over one iteration's guard outcome. Returns
    (kind, lr_mult_after, monitor_entry): kind is 'accept' (no breach), 'halt'
    (a breach under action=halt, or a second breach within `window` iterations
    of the rollback at `last_rollback`) or 'rollback'; the entry is the row's
    `guard_rollback` value (None unless rolling back). The new multiplier is
    lr_mult * mult, clamped so lr * lr_mult never falls below `floor` (floor
    <= 0 = no floor); at the floor a rollback still rejects the iteration and
    continues, with the lr unchanged."""
    if not guards:
        return "accept", lr_mult, None
    if action != "rollback":
        return "halt", lr_mult, None
    if last_rollback is not None and iteration - last_rollback <= window:
        return "halt", lr_mult, None
    new_mult = lr_mult * mult
    if floor > 0 and lr * new_mult < floor:
        new_mult = min(lr_mult, floor / lr)
    entry = {
        "iteration": iteration,
        "rule": "; ".join(guards),
        "lr_before": lr * lr_mult,
        "lr_after": lr * new_mult,
        "lr_mult": new_mult,
    }
    return "rollback", new_mult, entry


def main() -> None:
    ap = argparse.ArgumentParser(description="V-trace self-play loop (M2 D6)")
    ap.add_argument("--name", required=True, help="loop name (dirs key off it)")
    ap.add_argument(
        "--ckpt",
        default="data/training/d5-combat/last.pt",
        help="iteration-0 init (delta=0 by design)",
    )
    ap.add_argument("--iterations", type=int, required=True)
    ap.add_argument("--wall-hours", type=float, default=0.0,
                    help="stop between iterations once the run's accumulated box time reaches this "
                         "(loop_state wall_used_s carries across pauses); 0 = off. The closing reads still run.")
    ap.add_argument("--no-gpu-wait", action="store_true",
                    help="skip the training step's GPU gate: by default the loop waits for a foreign "
                         "GPU job (the harness's yield rule) to leave the card before launching the trainer; "
                         "the wait is excluded from the wall")
    ap.add_argument("--train-mem-floor-gb", type=float, default=40.0,
                    help="the training step's host-memory gate: wait while MemAvailable is under this "
                         "many GB before launching the trainer (it holds ≈ 35 GB at a step); 0 disables; the "
                         "wait is excluded from the wall like the GPU gate's")
    ap.add_argument("--games", type=int, default=480, help="games per iteration")
    ap.add_argument("--games-per-pair", type=int, default=2)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--chunk", type=int, default=30)
    ap.add_argument("--port", type=int, default=50063)
    ap.add_argument(
        "--servers",
        type=int,
        default=0,
        help="model servers per fleet on consecutive ports from --port (0 = ceil(workers / 12); "
        "a server carries 12 workers of network-played search copies and binds at 16)",
    )
    # the run's torch device + autocast regime, forwarded to every server the
    # driver starts and to the rl step (the Mac users' mps / cpu loop;
    # the box's default is unchanged)
    ap.add_argument("--device", default=get_torch_device(), help="torch device for the servers + the rl step")
    ap.add_argument(
        "--no-autocast",
        action="store_true",
        help="serve + train without the bf16 autocast (a device without a bf16 path)",
    )
    ap.add_argument("--seed-base", type=int, required=True)
    ap.add_argument("--temperature", type=float, default=1.0)
    ap.add_argument(
        "--replay", type=int, default=4, help="stores in the training mixture (last R iterations)"
    )
    ap.add_argument(
        "--fresh-weight",
        type=float,
        default=1.0,
        help="expected passes over the newest store per iteration",
    )
    ap.add_argument(
        "--replay-weight",
        type=float,
        default=0.33,
        help="expected passes over each older store (1.0 + 3x0.33 "
        "≈ two store-scans, 50%% fresh samples)",
    )
    ap.add_argument(
        "--rl-workers",
        type=int,
        default=12,
        help="featurize workers for the learner. Was 6 while the "
        "main process was the funnel (collate ran there, so "
        "extra workers only added shm churn and 12 measured "
        "SLOWER than 6). With worker-side collate "
        "the consumer is no longer the bottleneck and workers "
        "scale again: 2.062 -> 2.979 traj/s going 6 -> 12.",
    )
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument(
        "--pay-lr",
        type=float,
        default=None,
        help="M9 D4 (recipe pin 2): separate lr for the §3c payment params "
        "(pay_ prefix); trunk keeps --lr. At ~417 optimizer steps/iteration "
        "the fresh head cannot move at trunk lr — a probe that reads 'no "
        "movement' would be measuring the step budget, not the formulation. "
        "None = one group (v0 behavior).",
    )
    ap.add_argument(
        "--plan",
        action="store_true",
        help="M9 D6 (m9-d6-plan-latent-spec): serve the plan carry (the "
        "ckpt must be plan-grafted — d6-plan-init) and train the joint "
        "aux term; per-iteration reliance readout + kill signal armed.",
    )
    ap.add_argument(
        "--plan-lr",
        type=float,
        default=1e-3,
        help="lr group for the plan params (spec §2 — the pay-lr rationale)",
    )
    ap.add_argument(
        "--plan-proj-lr",
        type=float,
        default=1e-4,
        help="lr for the consumption proj alone (dense PG reaches it "
        "every carried window; at 1e-3 the kl guard binds at the first "
        "iteration)",
    )
    ap.add_argument("--plan-frac", type=float, default=0.1,
                    help="target aux share of PG mass (w_plan calibration)")
    ap.add_argument(
        "--plan-carry-w",
        action="store_true",
        help="carry iteration-0's w_plan for the whole run instead of the "
        "ADR-0057 default per-iteration recalibration (the --seq-carry-w "
        "twin)",
    )
    ap.add_argument(
        "--guard-plan-share",
        type=float,
        default=0.3,
        help="halt if the iteration-mean plan_share exceeds this — 3x the "
        "0.1 target (the seq-share guard twin)",
    )
    ap.add_argument(
        "--plan-reliance-store",
        default="data/trajectories/d6-run18-i000-20260821-205317",
        help="the PINNED fixed population for the per-iteration reliance "
        "readout (comparable series; day-zero banked on it)",
    )
    ap.add_argument(
        "--sched",
        action="store_true",
        help="M10 v2 schedule surface (m10-build-spec): serve the discrete "
        "schedule carry (sched-grafted ckpt), train the decode/E/R aux "
        "term, PG-mask payment windows (staged mask from birth).",
    )
    ap.add_argument("--sched-lr", type=float, default=1e-3,
                    help="lr group for the sched decode/E/R heads")
    ap.add_argument(
        "--sched-proj-lr",
        type=float,
        default=1e-4,
        help="lr for the slot-token input path (assemble.sched_*) — low for "
        "the same reason as the consumption proj's (guard posture pin)",
    )
    ap.add_argument("--sched-frac", type=float, default=0.05,
                    help="target aux share of PG mass (w_sched calibration). "
                    "Post-ADR-0086 the bundle is E/R ONLY (decode CE retired); "
                    "0.05 ~= E+R's share of the old 0.1 bundle at day zero "
                    "((0.522+1.800)/(2.609+0.522+1.800)), so E/R mass carries "
                    "unchanged through the surgery")
    ap.add_argument(
        "--sched-carry-w",
        action="store_true",
        help="carry iteration-0's w_sched for the whole run (the "
        "--plan-carry-w twin; ADR-0057 default = per-iteration recalib)",
    )
    # ---- M10 reset (ADR-0094): the serve regime every driver-started server
    # plays under, and the primary read ----
    ap.add_argument(
        "--sched-binding", choices=["off", "all", "forks"], default="off",
        help="binding execution of the carried schedule at serve (ADR-0094 "
        "Fork 1): off = advisory (the pre-reset surface); all = every bridged "
        "seat binds (generation + arms). Requires a sched-grafted ckpt.",
    )
    ap.add_argument(
        "--sched-basis", choices=["legal", "hand"], default="legal",
        help="the planner's key space (m10-reset-draft §I): hand = the "
        "superset with virtual candidates from the ability table + WAIT",
    )
    ap.add_argument(
        "--sched-empty-rev", choices=["hold", "noop", "release"], default="hold",
        help="an EMPTY revision decode under binding: release = hands the "
        "turn back to the executor (the ADR-0095 rule of record)",
    )
    ap.add_argument("--sched-empty-emit", choices=["hold", "release"], default="hold")
    ap.add_argument(
        "--ability-table", default=str(REPO / "data/pool/ability-table.json"),
        help="the mined ability table (hand basis); pinned into loop_config",
    )
    ap.add_argument(
        "--paired-read", default=None, metavar="PLAN_DIR",
        help="the stratified paired strength read's population dir "
        "(scripts/sched_paired_read.py population; ADR-0094 Fork 4). Runs "
        "at DAY ZERO on the init ckpt (below minus the bar = HALT for "
        "adjudication, exit 5 — the mid-point rule) and at the TERMINAL on "
        "the final ckpt; both recorded in loop_state (idempotent on resume).",
    )
    ap.add_argument("--paired-ckpt-main", default=PAIRED_CKPT_MAIN,
                    help="the population census's generating ckpt (mainline replay)")
    ap.add_argument("--paired-lanes", type=int, default=6, help="lanes PER SIDE")
    ap.add_argument("--paired-heap", default="3g")
    ap.add_argument("--paired-limit", type=int, default=0,
                    help="first N population windows only (smoke)")
    ap.add_argument("--paired-every", type=int, default=0,
                    help="ALSO read after every N-th iteration (informational; "
                    "the terminal read covers the last). 0 = day zero + terminal only",
    )
    ap.add_argument(
        "--guard-sched-share",
        type=float,
        default=0.3,
        help="halt if the iteration-MEDIAN sched_share exceeds this (the "
        "plan-share guard twin; median since ADR-0085 — the mean is "
        "spike-dominated under a heavy-tailed aux CE)",
    )
    ap.add_argument(
        "--guard-sched-spike",
        type=float,
        default=100.0,
        help="halt if the iteration's max step sched_ce exceeds this multiple "
        "of the median step sched_ce (ADR-0085: the decode "
        "confidence blowup — 543.5 vs median 3.2 at the third iteration, growing "
        "~e^2-3x per iteration). Inert post-ADR-0086 (sched_ce retired with "
        "the own-emission decode term); kept as the named guard class — "
        "the seedlab twin below covers the surviving CE term",
    )
    ap.add_argument(
        "--sched-reliance-store",
        default="data/trajectories/m10-reliance-pop-20260827",
        help="the PINNED fixed population for the per-iteration v2 "
        "sched-reliance readout (fresh graft-era generation, seed base "
        "20530827; day-zero presence floor banked on it)",
    )
    ap.add_argument(
        "--pay-labels",
        default=None,
        help="M10 R5: certified payment evalset dir for the supervised "
        "class-CE aux (ADR-0075/0082) — with --sched this is the pay "
        "head's only training signal (PG mask). Never the holdout dir.",
    )
    ap.add_argument(
        "--pay-observe",
        default=None,
        help="observe-frames dir for --pay-labels (post-boundary sv=2)",
    )
    ap.add_argument("--paylab-frac", type=float, default=0.1,
                    help="target pay-label share of PG mass (w_paylab calibration)")
    ap.add_argument(
        "--paylab-carry-w",
        action="store_true",
        help="carry iteration-0's w_paylab for the whole run (the "
        "--plan-carry-w twin)",
    )
    ap.add_argument(
        "--guard-paylab-share",
        type=float,
        default=0.3,
        help="halt if the iteration-mean paylab_share exceeds this",
    )
    ap.add_argument(
        "--seed-labels",
        default=None,
        help="M10 R5: minted best-arm seed labels (decode-CE enrichment)",
    )
    ap.add_argument(
        "--seed-store",
        default=None,
        help="the ceiling census store the seed labels rejoin against",
    )
    ap.add_argument("--seedlab-frac", type=float, default=0.05,
                    help="target seed-label share of PG mass. ADR-0088: 0.05 "
                    "= the retired own-emission term's EFFECTIVE decode mass "
                    "(0.1 x its ~53% share of the day-zero bundle) — the mass "
                    "that drives content_flip 0.0138 (measured); ADR-0086's 0.1 "
                    "doubles it into a memorization impulse")
    ap.add_argument(
        "--seedlab-carry-w",
        action="store_true",
        help="carry iteration-0's w_seedlab for the whole run (the "
        "--paylab-carry-w twin). ADR-0088: ON in the recipe for BOTH "
        "fixed-batch terms — per-invocation recalibration against a "
        "partially-fitted batch is the cross-iteration amplifier (measured: "
        "w_seedlab grows 12x over three iterations)",
    )
    ap.add_argument("--follow-frac", type=float, default=0.0,
                    help="ADR-0092 feed-and-follow term (CE on the priority "
                    "pointer at certified mint windows, certified arm FED): "
                    "target share of PG mass — forwarded to rl.py; built from "
                    "--seed-labels/--seed-store. 0 = off")
    ap.add_argument("--follow-carry-w", action="store_true",
                    help="carry iteration-0's w_follow for the whole run "
                    "(the --seedlab-carry-w twin)")
    ap.add_argument("--guard-follow-share", type=float, default=0.15,
                    help="halt if the iteration-MEDIAN follow_share exceeds "
                    "this (3x the 0.05 target)")
    # ---- ADR-0113: the loop runs the search — the recipe
    # on the generation workers, the trainer's search-row terms, the
    # allocation head regenerated per cycle, a with-lookahead arm ----
    ap.add_argument("--search-recipe", default="",
                    help="verbatim AnvilRun flags for the generation workers (the search "
                    "directive's recipe, e.g. '-search -searchrate 1 -searchrolls 2 -searchsurf 2 "
                    "-searchsurfcap 8 -searchact 0.10 -searchtemp 0.025 -searchactkinds "
                    "entity_one,entity_set,mode'); '' = the pre-wiring loop")
    ap.add_argument("--search-alloc", choices=["off", "head"], default="head",
                    help="with a recipe: append -searchalloc <the serving ckpt's tau> -searchfloor "
                    "<--search-floor> (a ckpt without an alloc_fit record searches at the uniform "
                    "rate); off = the uniform rate")
    ap.add_argument("--search-floor", type=float, default=0.1,
                    help="the uniform floor under the allocation head (the worker's -searchfloor; "
                    "its windows are the tau re-derivation's unbiased sample)")
    ap.add_argument("--search-bar", type=float, default=None,
                    help="the acting bar for the trainer's allocation label (default: the recipe's "
                    "-searchact, else 0.10)")
    ap.add_argument("--distill-frac", type=float, default=0.05,
                    help="target share of PG mass for the pick-distillation CE on the acted "
                    "windows (rl.py --distill-frac; 0 = off)")
    ap.add_argument("--distill-carry-w", action="store_true",
                    help="carry iteration-0's w_distill for the whole run (the --plan-carry-w twin)")
    ap.add_argument("--guard-distill-share", type=float, default=0.15,
                    help="halt if the iteration-MEDIAN distill_share exceeds this (3x the 0.05 target)")
    # ADR-0135 (M13 Build 3): the soft-targets arm
    ap.add_argument("--soft-frac", type=float, default=0.0,
                    help="target share of PG mass for the soft-target KL on the searched, un-acted "
                    "windows (rl.py --soft-frac; needs a recipe; 0 = off)")
    ap.add_argument("--soft-temp", type=float, default=0.1,
                    help="the soft target's temperature in win probability (rl.py --soft-temp)")
    ap.add_argument("--soft-carry-w", action="store_true",
                    help="carry iteration-0's w_soft for the whole run")
    ap.add_argument("--guard-soft-share", type=float, default=0.0,
                    help="halt if the iteration-MEDIAN soft_share exceeds this (0 = 3x --soft-frac)")
    ap.add_argument("--alloc-frac", type=float, default=0.02,
                    help="target share of PG mass for the allocation head's BCE on the searched "
                    "windows (rl.py --alloc-frac; 0 = the head does not train)")
    ap.add_argument("--alloc-carry-w", action="store_true",
                    help="carry iteration-0's w_alloc for the whole run")
    ap.add_argument("--guard-alloc-share", type=float, default=0.06,
                    help="halt if the iteration-MEDIAN alloc_share exceeds this (3x the 0.02 target)")
    ap.add_argument("--surf-distill-frac", type=float, default=0.0,
                    help="target share of PG mass for online surface distillation from -searchsurf "
                    "sub-rows (rl.py --surf-distill-frac; needs a recipe; 0 = off)")
    ap.add_argument("--surf-distill-temp", type=float, default=0.025,
                    help="leaf-value softmax temperature for online surface distillation")
    ap.add_argument("--surf-distill-batch", type=int, default=8,
                    help="sub-row groups per online surface distillation step")
    ap.add_argument("--surf-distill-every", type=int, default=1,
                    help="apply online surface distillation every K optimizer steps")
    ap.add_argument("--surf-distill-carry-w", action="store_true",
                    help="carry iteration-0's w_surf_distill for the whole run")
    ap.add_argument("--guard-surf-distill-share", type=float, default=0.0,
                    help="halt if the iteration-MEDIAN surf_distill_share exceeds this (0 = 3x --surf-distill-frac)")
    ap.add_argument("--no-opt-state", action="store_true",
                    help="disable carrying AdamW opt_state.pt across accepted iterations (resets moments each iter)")
    # ADR-0118: the state-ranking Spearman as a per-iteration battery row + guard
    ap.add_argument("--state-bank", default="data/runs/m12-build1",
                    help="the Build 1 state bank dir (bank-state.pt); every produced ckpt's value "
                         "head is scored on its frozen holdout (value_pretrain eval, CPU, ≈ 25 s) into "
                         "the monitor row; '' or a missing bank = off")
    ap.add_argument("--state-bank-fmt", default="Commander", help="the bank's format (its format scalars)")
    ap.add_argument("--guard-spearman-floor", type=float, default=0.15,
                    help="halt if the produced ckpt's state-ranking Spearman falls below this (a head "
                         "that stopped ranking states; unanchored heads that drifted still held 0.21–0.26); 0 = off")
    # ADR-0124: the run-distribution holdout's row beside the Build 1 one
    ap.add_argument("--state-bank-run", default=None, metavar="BANK_DIR",
                    help="a second, FROZEN state bank drawn from the run's own games (value_pretrain bank-run; "
                         "nothing trains on it): every produced ckpt is scored on it too, into the state-ranking "
                         "row's spearman_run / se_boot_run / n_run (rides beside --state-bank); off by default")
    ap.add_argument("--guard-spearman-run-floor", type=float, default=0.0,
                    help="halt if spearman_run falls below this (the --guard-spearman-floor twin on the run "
                         "bank; set at a segment boundary to the boundary value minus two SE); 0 = off")
    ap.add_argument("--alloc-recall", type=float, default=0.9,
                    help="the tau re-derivation's recall target (rl.py --alloc-recall)")
    ap.add_argument("--search-calib-steps", type=int, default=50,
                    help="optimizer steps over which w_distill / w_alloc calibrate (rl.py "
                    "--distill-calib-steps / --alloc-calib-steps); a smoke below 50 steps "
                    "never applies the terms at the default")
    ap.add_argument("--arms-lookahead", choices=["on", "off"], default="on",
                    help="with a recipe: a second mid-run arm under the recipe (the network-alone "
                    "vs with-lookahead gap, the plateau-together tripline) beside the argmax arm")
    ap.add_argument("--jar", default=None,
                    help="the run's pinned Forge jar for every harness launch (default: the "
                    "newest under the fork's target/)")
    ap.add_argument("--sched-carry", choices=["auto", "on", "off"], default="auto",
                    help="reconstruct the serve-side M10 schedule carry in the trainer when the "
                    "serving ckpt carries its params (the server injects it on every window); "
                    "carry only — no aux term, the surface's params frozen. auto = probe the ckpt")
    ap.add_argument(
        "--lab-k", type=int, default=0,
        help="ADR-0088: apply the fixed pay/seed label batches one k-window "
        "chunk per optimizer step (epoch-shuffled, without replacement) "
        "instead of full-batch — forwarded to rl.py. 0 = legacy",
    )
    ap.add_argument(
        "--lab-warmup", type=int, default=0,
        help="ADR-0088: linear warmup ramp (applied steps) on both "
        "fixed-batch terms' weights — forwarded to rl.py. 0 = off",
    )
    ap.add_argument(
        "--guard-lab-memorize",
        type=float,
        default=0.3,
        help="ADR-0088 memorization tripline: halt if a fixed-batch term's iteration-MEDIAN "
        "windowed per-step raw (seedlab_raw_step/paylab_raw_step/follow_raw_step) falls below this "
        "fraction of its per-step raw-at-calibration — a fitted batch is "
        "the memorization signature (windows 1.68..0.18, upper median 0.71 = 0.26x) "
        "while healthy learning sits above it (measured 0.84x and 0.61x). The share guard is structurally blind to fitting "
        "(share decays WITH the fit). 0 disables",
    )
    ap.add_argument(
        "--guard-seedlab-share",
        type=float,
        default=0.3,
        help="halt if the iteration-MEDIAN seedlab_share exceeds this (3x "
        "target; median per ADR-0085, mean fallback for pre-0085 rows)",
    )
    ap.add_argument(
        "--guard-seedlab-spike",
        type=float,
        default=100.0,
        help="halt if the iteration's max step seedlab_raw exceeds this "
        "multiple of its median (the --guard-sched-spike twin ported to the "
        "surviving CE term at ADR-0086 — confidence blowup is a property of "
        "any aux CE, not of the retired term)",
    )
    ap.add_argument("--ent-weight", type=float, default=3e-3)
    ap.add_argument(
        "--ent-floor",
        type=float,
        default=0.08,
        help="hinge entropy floor passed to the learner (ADR-0017)",
    )
    ap.add_argument(
        "--rl-seg",
        type=int,
        default=0,
        help="learner windows per GPU pass (rl.py --seg); "
        "activation peak scales with it, semantics don't. "
        "0 (default) = autotune per phase from free VRAM; "
        "nonzero pins it manually",
    )
    ap.add_argument(
        "--guard-kl",
        type=float,
        default=0.05,
        help="halt if an iteration's mean KL(pi||mu) exceeds this",
    )
    # the serve-path gate (first_iteration_gate above)
    ap.add_argument("--first-iter-gate", choices=("on", "off"), default="on",
                    help="halt after the first iteration this launch completes if the generation "
                         "server declined asks or the trainer could not reproduce its recorded "
                         "probabilities (the checks a sampled smoke run makes by hand)")
    ap.add_argument("--gate-fallbacks", type=int, default=0,
                    help="--first-iter-gate: the most asks the generation server may decline in "
                         "the iteration (the fallbacks in its counts file, all tags summed)")
    ap.add_argument("--gate-tripwire", type=int, default=10,
                    help="--first-iter-gate: the most mu-tripwire violations the iteration's "
                         "training may count; a sound serve path shows 0 to 5")
    # the rolling-back guard (guard_decision above)
    ap.add_argument("--guard-action", choices=("halt", "rollback"), default="halt",
                    help="on a guard breach: 'halt' (the registered response: REJECTED, exit 3, "
                         "loop_state unchanged) or 'rollback' (REJECTED, then continue from the "
                         "last accepted ckpt with the learner's lrs x --guard-lr-mult; a second "
                         "breach within --guard-rollback-window iterations halts)")
    ap.add_argument("--guard-lr-mult", type=float, default=0.5,
                    help="--guard-action rollback: the factor on the learner's lr groups (--lr, "
                         "--pay-lr, --trunk-lr, --value-head-lr) after a breach; persists in "
                         "loop_state (lr_mult) for the rest of the loop")
    ap.add_argument("--guard-lr-floor", type=float, default=1e-7,
                    help="--guard-action rollback: the base --lr never falls below this; 0 = no floor")
    ap.add_argument("--guard-rollback-window", type=int, default=5,
                    help="--guard-action rollback: a second breach within this many iterations of "
                         "the last rollback halts as under 'halt'")
    ap.add_argument(
        "--guard-ent-mult",
        type=float,
        default=2.0,
        help="halt if mean entropy exceeds this multiple of iter-0",
    )
    ap.add_argument(
        "--guard-veto-mult",
        type=float,
        default=1.5,
        help="halt if veto rate exceeds this multiple of iter-0",
    )
    ap.add_argument(
        "--guard-casts-floor",
        type=float,
        default=0.8,
        help="halt if live casts/game (search copies excluded) falls below this fraction of iter-0 (§6c anti-passivity)",
    )
    ap.add_argument(
        "--guard-seq-share",
        type=float,
        default=0.3,
        help="halt if the iteration-mean seq_share (w_seq*|L_seq| / "
        "mean|PG per traj|) exceeds this — 3x the ADR-0054 target "
        "share of 0.1. The term outgrowing its "
        "frozen weight is the cause; kl growth is the symptom.",
    )
    ap.add_argument(
        "--seq-margin",
        type=float,
        default=6.0,
        help="passed to rl.py --seq-margin (hinge on the L_seq contrast). "
        "Recorded here so launch commands pin it.",
    )
    ap.add_argument(
        "--seq-carry-w",
        action="store_true",
        help="calibrate w_seq at run start only and carry it (the "
        "ADR-0054 behavior). Default: "
        "recalibrate every iteration (ADR-0057 — tracks declining PG "
        "mass so seq_share holds ~seq_frac instead of drifting).",
    )
    ap.add_argument(
        "--penalty",
        type=float,
        default=0.0,
        help="rejected-intent penalty lambda (§6c); reward change "
        "= RL-chain boundary — do not resume a lambda=0 "
        "chain's replay mixture with a nonzero lambda. "
        "ADR-0054 pricing = 0.01 with grouping 'first'.",
    )
    ap.add_argument(
        "--penalty-grouping",
        choices=["first", "event"],
        default="first",
        help="§6c pricing basis (ADR-0054): first = one penalty per veto "
        "window; event = the superseded per-attempt pricing",
    )
    ap.add_argument(
        "--seq-n",
        type=int,
        default=0,
        help="ADR-0054 C-seq campaign horizon N (0 = campaign off). "
        "Requires the drill phase (--drill-selection): the campaign "
        "rides the drill slice — the drill fork stores supply L_seq's "
        "windows, the forced-seq labels its targets. Recipe note: "
        "the bundle run sizes --drill-points-per-iter to the campaign "
        "P (~100).",
    )
    ap.add_argument(
        "--seq-k",
        type=int,
        default=16,
        help="completions per forced-seq arm (ADR-0054: 16 — freshness "
        "beats K=32 precision on policy-conditional labels)",
    )
    ap.add_argument(
        "--drill-windows-only",
        action="store_true",
        help="recipe pin: drill fork stores serve ONLY as "
        "L_seq window sources, never the training mixture — the "
        "bundle is the sole training-signal delta (supplementation "
        "reads as a tie; ADR-0049 says it was never the "
        "missing signal). Pairs with --drill-k 2.",
    )
    ap.add_argument(
        "--overlap-campaign",
        action="store_true",
        help="run generation ‖ (drill → campaign) concurrently — both "
        "tracks serve ckpt_k so the trained gradient is recipe-"
        "identical to sequential; pure wall-clock overlap (~25%%). "
        "Fleet interference is measured, not assumed: per-track "
        "walls land in the monitor row.",
    )
    ap.add_argument(
        "--campaign-port",
        type=int,
        default=0,
        help="drill/campaign server port (default port+8, above the generation fleet's "
        "consecutive ports; must not overlap --port..--port+servers when --overlap-campaign)",
    )
    ap.add_argument(
        "--campaign-workers",
        type=int,
        default=0,
        help="drill/campaign fleet width (default = --workers). "
        "Single-fleet throughput peaks at w=24 "
        "and regresses at 32 on the 32-core box — under "
        "--overlap-campaign keep gen+campaign totals near 24 "
        "(e.g. gen 8 + campaign 16, campaign = the critical path)",
    )
    ap.add_argument(
        "--server-args", default=None,
        help="extra model-server flags for every server the loop starts (generation and arms), verbatim: on the "
        "merged engine '--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3' (a checkpoint's config names the "
        "old table; ADR-0128)",
    )
    ap.add_argument(
        "--mc-frac", type=float, default=0.0,
        help="M13 pin 7 (ADR-0129): fraction of each iteration's games played against the Monte Carlo "
        "heuristic, taken out of --heur-frac's share and split across seat assignments (0.1 with "
        "--heur-frac 0.5 = 50%% self-play, 40%% plain heuristic, 10%% Monte Carlo); 0 = none",
    )
    ap.add_argument("--mc-props", default=MC_PROPS,
                    help="the Monte Carlo seat's profile properties (-mcprops); default = the 8-round count budget")
    ap.add_argument("--mc-heap", default="3g",
                    help="worker heap for the Monte Carlo batches (a count-budget rollout exhausts the fleet's 2g)")
    ap.add_argument("--mc-max-active", type=int, default=0,
                    help="live workers one Monte Carlo seat batch may hold in the queue (0 = workers // 8, so the "
                    "two seat batches hold a quarter of the fleet); ignored under --gen-queue cells")
    ap.add_argument(
        "--gen-queue", choices=["one", "cells"], default="one",
        help="one (default, M13 Build 2): an iteration's batches share one queue of worker slots and the fleet "
        "drains once; cells: one harness launch per batch, a drain each (the pre-Build-2 loop; the paired cell's "
        "reference). The games are the same either way: a game is its seed base and index",
    )
    ap.add_argument(
        "--heur-frac",
        type=float,
        default=0.0,
        help="§6d mixed-opponent generation: fraction of each "
        "iteration's games played vs the heuristic (split "
        "evenly across seat assignments); 0 = pure mirror",
    )
    ap.add_argument(
        "--critic",
        default=None,
        help="full-vis critic init ckpt (d6-vtrace-loop §6f, e.g. "
        "data/training/d4-critic-fullvis/last.pt). Enables the "
        "per-iteration critic phase: finetune_value --full-vis "
        "--trainable all on the replay mixture, then rl.py "
        "trains against the fresh critic's values. Off = v0 "
        "masked-head bootstrap.",
    )
    ap.add_argument(
        "--critic-lr",
        type=float,
        default=1e-5,
        help="critic-phase lr (low: 480-game iterations are small for --trainable all)",
    )
    ap.add_argument(
        "--critic-steps",
        type=int,
        default=2000,
        help="critic-phase steps per iteration (~1 pass over the "
        "fresh store + replay tail at batch 256)",
    )
    ap.add_argument("--critic-batch", type=int, default=256)
    ap.add_argument("--value-weight", type=float, default=0.5)
    # ADR-0118 / ADR-0119 step 1: the value anchor (rl.py --value-anchor) + the gradient-norm row
    ap.add_argument("--value-anchor", default=None, metavar="BANK_DIR",
                    help="the Build 1 bank dir for the value anchor (rl.py --value-anchor; "
                         "e.g. data/runs/m12-build1); off by default")
    ap.add_argument("--anchor-weight", type=float, default=0.5)
    ap.add_argument("--anchor-families", default="state,leaf")
    ap.add_argument("--anchor-leaf-cap", type=int, default=96)
    # ADR-0124: the anchor's draw budget + the memorization meter's pause line
    ap.add_argument("--anchor-every", type=int, default=1,
                    help="rl.py --anchor-every: one anchor mini-batch every K optimizer steps (size K so one "
                         "iteration's draws stay under a quarter pass of the bank); 1 = every step (pre-ADR-0124)")
    ap.add_argument("--guard-anchor-gap", type=float, default=0.15,
                    help="ADR-0124's PAUSE line (not a guard): the anchor bank's training-row Spearman minus its "
                         "holdout Spearman above this pauses the loop after the iteration is ACCEPTED (STOP written, "
                         "read, then the user's call; a relaunch resumes and the line re-bases +0.05 above the "
                         "pausing gap). Reads only with --value-anchor; 0 = off")
    ap.add_argument("--grad-norm-every", type=int, default=50,
                    help="rl.py --grad-norm-every: the per-term trunk gradient-norm row cadence; 0 = off")
    ap.add_argument("--trunk-lr", type=float, default=None, help="rl.py --trunk-lr (ADR-0119 rung 2 attribution)")
    ap.add_argument("--value-head-lr", type=float, default=None, help="rl.py --value-head-lr (ADR-0119 rung 2 attribution)")
    ap.add_argument("--alloc-stopgrad-trunk", action="store_true",
                    help="rl.py --alloc-stopgrad-trunk: the allocation head's loss does not reach the trunk")
    ap.add_argument("--abil-lr", type=float, default=None, help="rl.py --abil-lr: cand_abil_proj's own lr group")
    ap.add_argument("--train-abilities", action="store_true",
                    help="the trainer loads the ability table the servers serve (--server-args --abilities), so "
                         "the text projections train. Off by default: without it they stay at zero, as in "
                         "every loop before it. Surface distillation needs it")
    ap.add_argument("--value-stopgrad-trunk", action="store_true",
                    help="rl.py --value-stopgrad-trunk (ADR-0119 ladder rung 2): the value head reads a "
                         "detached trunk read-out; no value-side gradient reaches the trunk")
    ap.add_argument("--traj-per-step", type=int, default=4)
    ap.add_argument(
        "--arms-every", type=int, default=5, help="arms vs heuristic every N iterations (0 = off)"
    )
    ap.add_argument(
        "--arms-pairs", default=None, help="pairs file for arms runs (D8 valpair schedule)"
    )
    ap.add_argument("--arms-games", type=int, default=200)
    ap.add_argument("--arms-seed-base", type=int, default=20260710)
    ap.add_argument(
        "--drill-selection",
        default=None,
        help="drill-mixed generation (M4 D3): selection.jsonl "
        "from `grindstone select` (holdout already "
        "subtracted there)",
    )
    ap.add_argument(
        "--drill-points-per-iter",
        type=int,
        default=15,
        help="rotating slice size; f = ppi*K / (games + ppi*K)",
    )
    ap.add_argument("--drill-k", type=int, default=8, help="sampled completions per drill point")
    ap.add_argument(
        "--pay-drill-dir",
        default=None,
        help="M9 D4 (recipe pin 7): observe-artifact directory of the payment "
        "drill evalset (observe-jobs.jsonl + observe-certout.jsonl + "
        "observe-lane-*.obs.zst). Set = score every iteration's produced ckpt "
        "against the pre-registered gate; the frames are ckpt-independent so "
        "this is an offline featurize+argmax, not a replay.",
    )
    ap.add_argument(
        "--pay-drill-embed",
        default=None,
        help="embedding dir for --pay-drill-dir scoring (the ckpt's own embed)",
    )
    ap.add_argument(
        "--drill-replay-ckpt",
        default=None,
        help="PINNED mainline replay ckpt (the source games' "
        "generator; required with --drill-selection)",
    )
    ap.add_argument(
        "--drill-eval-set",
        default=None,
        help="held-out drill evalset dir (grindstone evalset) for "
        "the mid-run decomposition phase — advisory per-bin "
        "reads; requires --drill-eval-every",
    )
    ap.add_argument(
        "--drill-eval-every",
        type=int,
        default=0,
        help="run the drill-eval phase every N iterations "
        "(0 = off; 10 = iters 9 and 19 on a 20-iter run — "
        "the halfway kill/continue read + the closing read)",
    )
    ap.add_argument(
        "--reask",
        action="store_true",
        help="re-ask-on-veto (d6-vtrace-loop §6b) for generation AND "
        "arms — an environment change; arms are only comparable "
        "to other -reask arms",
    )
    ap.add_argument(
        "--format",
        default="Commander",
        help="Forge GameType for generation AND arms (the harness's --format; "
        "Constructed for a 60-card pool). Pinned into loop_config.",
    )
    ap.add_argument(
        "--pool-format",
        choices=["dc", "pauper"],
        default="dc",
        help="which pool slot generation schedules pairs from (the harness's "
        "--pool-format): dc = the Commander pool, pauper = the Constructed "
        "slot (any 60-card decklists; pair with --format Constructed)",
    )
    ap.add_argument(
        "--no-inhibit", action="store_true", help="skip the systemd-inhibit sleep holder"
    )
    args = ap.parse_args()
    if args.pay_drill_dir and not args.pay_drill_embed:
        ap.error("--pay-drill-dir requires --pay-drill-embed (the ckpt's embedding dir)")
    if args.drill_selection and not args.drill_replay_ckpt:
        ap.error(
            "--drill-selection requires --drill-replay-ckpt (the pinned source-game generator)"
        )
    if bool(args.drill_eval_set) != bool(args.drill_eval_every):
        ap.error("--drill-eval-set and --drill-eval-every go together")
    if args.paired_read and not Path(args.paired_read, "sched-paired.tsv").exists():
        ap.error(f"--paired-read {args.paired_read}: no sched-paired.tsv (run `population` first)")
    if args.paired_read and args.sched_binding == "off":
        print("[selfplay] WARNING: --paired-read with --sched-binding off — the read binds "
              "the candidate on side A while generation serves advisory; the two regimes differ")
    if args.surf_distill_frac and not args.train_abilities:
        ap.error("--surf-distill-frac needs --train-abilities: the surface heads are served with the "
                 "ability table, so their training examples must carry it")
    if args.sched_basis == "hand" and not Path(args.ability_table).exists():
        ap.error(f"--sched-basis hand: no ability table at {args.ability_table}")

    # GPU cotenancy insurance (OOMs beside a resident ComfyUI):
    # reclaims allocator fragmentation for this process and all subprocesses
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

    out = Path("data/training") / args.name
    out.mkdir(parents=True, exist_ok=True)
    # One loop per directory, whatever started this one. A second loop on a live
    # loop's dir deletes its behaviour-policy log mid-generation and rewrites its
    # state. The lock is taken before anything in <out> is read or written and is
    # held for the process's life (the kernel drops it at any exit).
    try:
        loop_lock = hold_dir_lock(out)  # noqa: F841 — the reference is the lock
    except DirLocked as e:
        print(f"[selfplay] another loop is working this directory: {e}. Exiting without touching it.", flush=True)
        sys.exit(LOOP_LOCKED_RC)
    state_path = out / "loop_state.json"
    state = (
        json.loads(state_path.read_text())
        if state_path.exists()
        else {"iteration": 0, "ckpt": args.ckpt, "stores": [], "start_index": 0}
    )
    # Line-buffer our own narration: under a detached launch (stdout -> log
    # file) block buffering holds EVERY driver print in memory for the whole
    # run — "===== iteration" markers, guard text — starving the log
    # watcher, while subprocess output interleaves fine (own fds).
    sys.stdout.reconfigure(line_buffering=True)
    backfill = _backfill_live_baseline(state, args.name)
    if backfill:
        print(backfill)
    monitor = open(out / "monitor.jsonl", "a", buffering=1)
    (out / "loop_config.json").write_text(json.dumps(vars(args), indent=2))
    if not args.no_inhibit:
        _sleep_inhibitor(args.name)  # dies with the driver (PDEATHSIG)
    # Self-registration with the standing watcher: the driver reports its
    # OWN pid (never pattern-derived — the pgrep self-match class).
    # Deliberate exits unregister; a crash leaves the registration so the
    # watcher fires GONE within a tick.
    _watch_register(args.name, out)

    # ---- day-zero read (ADR-0094 Fork 4 + the mid-point rule): the init
    # ckpt under the run's serve regime vs itself advisory, BEFORE any
    # training. Below minus the bar = halt for adjudication (a bad
    # distillation wants better labels, not a training loop); flat or
    # positive = proceed. Standing rule: day-zero-gated binding. ----
    if args.paired_read and state["iteration"] == 0:
        rec = _paired_read(args, state, state_path, out, state["ckpt"], "dayzero")
        if rec["verdict"] == "HALT":
            msg = (f"day-zero read HALT: dwr {rec['mean']} +/- {rec['se']} (n {rec['n']}) "
                   f"below minus the bar — adjudication, not training; {rec['run']}")
            (out / "PAIRED-HALT").write_text(msg + "\n")
            print(f"[selfplay] !!! {msg}")
            _notify(f"anvil {args.name}: DAY-ZERO HALT", msg)
            _watch_unregister(args.name)
            sys.exit(5)
        _notify(f"anvil {args.name}: day-zero read {rec['verdict']}",
                f"dwr {rec['mean']} +/- {rec['se']} (n {rec['n']}; context {rec['context_mean']}); "
                f"proceeding to iteration 0")

    wall_base = float(state.get("wall_used_s", 0.0))
    session_t0 = time.time()
    # yielded seconds (loop_state yielded_s, cumulative over the run;
    # the harness ledgers) come out of the budget — wall_used_s stays the
    # PRODUCTIVE time, so a resume carries the right base
    yield_base = float(state.get("yielded_s", 0.0))

    def wall_used() -> float:
        session_yield = float(state.get("yielded_s", 0.0)) - yield_base
        return wall_base + (time.time() - session_t0) - session_yield

    def wall_reached() -> bool:
        return bool(args.wall_hours) and wall_used() >= args.wall_hours * 3600

    # ADR-0118: the day-zero state-ranking row (the run's own reference for
    # the battery's drift read), once
    if args.state_bank and state.get("state_ranking_dayzero") is None and state["iteration"] == 0:
        sr0 = _ranking_meter(args, state["ckpt"], out / "state-ranking-dayzero.json")
        if sr0:
            state["state_ranking_dayzero"] = sr0
            state_path.write_text(json.dumps(state, indent=2))
            print(f"[selfplay] day-zero state-ranking spearman {sr0['spearman']} ± {sr0['se_boot']}")

    if (out / "STOP").exists() and (out / "STOP").read_text().startswith(SELF_STOP_MARK):
        # ADR-0124: a STOP the loop wrote at a pause line is cleared by the relaunch
        print(f"[selfplay] clearing the loop's own pause STOP ({(out / 'STOP').read_text().strip()[:160]}) — "
              f"resuming on the relaunch {_stamp()}")
        (out / "STOP").unlink()
    def _arm_read(k: int, it_dir: Path) -> bool:
        """The in-loop read of iteration k's checkpoint (argmax serve, paired seeds,
        both seat assignments). False = it stopped with games to play and the loop
        must exit as paused; the relaunch resumes it at the game (ADR-0136)."""
        nonlocal wall_base
        arms_due = args.arms_every and (k + 1) % args.arms_every == 0 and args.arms_pairs
        pending, arms_open = it_dir / "arms-pending", it_dir / "arms-open.json"
        if arms_due and (it_dir / "arms-report.json").exists():
            print(f"[selfplay] iteration {k}: reusing the completed arm read")
            pending.unlink(missing_ok=True)
        elif arms_due:
            # the state already names iteration k + 1: this mark is what tells
            # a relaunch that iteration k's read is still owed
            pending.write_text(_stamp() + "\n")
            arm_dirs = []
            server = _start_server(
                state["ckpt"], args.port, it_dir / "arms-server.log", sample=False,
                sched_flags=sched_flags(args), device=args.device, autocast=not args.no_autocast,
                servers=fleet_size(args),
            )
            la_dirs = []
            arm_fa = search_forge_args(args, state["ckpt"]) if args.arms_lookahead == "on" else []
            try:
                arm_members = []
                for seat, la in ((0, False), (1, False), (0, True), (1, True)):
                    if la and not arm_fa:
                        continue
                    ap_purpose = f"{args.name}-arm{'la' if la else ''}-i{k:03d}-s{seat}"
                    arm_cmd = [
                        "--pairs-file",
                        args.arms_pairs,
                        "--format",
                        args.format,
                        "--games",
                        str(args.arms_games),
                        "--workers",
                        str(args.workers),
                        "--bridge",
                        fleet_bridge(args),
                        "--census",
                        "--obs",
                        "--purpose",
                        ap_purpose,
                        "--seed-base",
                        str(args.arms_seed_base),
                        "--bridge-seats",
                        str(seat),
                    ]
                    if args.reask:
                        arm_cmd.append("--reask")
                    if la:
                        # the with-lookahead arm (ADR-0113) — the same
                        # ckpt under the run's search recipe (the network-
                        # alone vs with-lookahead gap, read mid-run)
                        arm_cmd += [f"--forge-args={' '.join(arm_fa)}", "--labels"]
                    if args.jar:
                        arm_cmd += ["--jar", str(args.jar)]
                    arm_members.append((ap_purpose, arm_cmd, None, la))
                if args.gen_queue == "one" and len(arm_members) > 1:
                    arm_members.sort(key=lambda m: not m[3])
                # an interrupted read resumes at the game, as generation does (ADR-0136)
                arm_resume = resumable_runs(
                    [(m[0], args.arms_games, 0, args.arms_seed_base) for m in arm_members], stores=False)
                lost = lost_segment_s(arms_open, arm_resume) if arm_resume else 0.0
                if lost:
                    # the killed session's read time: its games are kept, so it is box time spent
                    wall_base += lost
                    print(f"[selfplay] iteration {k}: charging {lost:.0f} s of the interrupted arm read "
                          f"to the wall budget")
                arms_open.write_text(json.dumps({"t0": time.time()}))
                if arm_resume:
                    if batches_short(arm_resume):
                        n_drop = purge_partial_attempts(arm_resume, it_dir / "no-mu.jsonl")
                        print(f"[selfplay] iteration {k}: resuming the arm read at the game; "
                              f"dropped {n_drop['labels']} label rows of unfinished games")
                        _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(arm_resume[0])])
                    got = arm_resume
                elif args.gen_queue == "one" and len(arm_members) > 1:
                    # one queue across the seat arms (M13 Build 2); the
                    # with-lookahead arms go first: their games are the long ones
                    got = launch_queue(f"{args.name}-arms-i{k:03d}-q", args.workers,
                                       [m[:3] for m in arm_members])
                else:
                    got = []
                    for ap_purpose, arm_cmd, _, _ in arm_members:
                        before = set(glob.glob(str(RUNS_DIR / f"{ap_purpose}-*")))
                        _run([sys.executable, "-m", "anvil.bridge.harness", "launch", *arm_cmd])
                        got.append(_new_run_dir(ap_purpose, before))
                # arms_report reads the dirs in seat order
                for (ap_purpose, _, _, la), rd in sorted(zip(arm_members, got), key=lambda t: t[0][0]):
                    (la_dirs if la else arm_dirs).append(str(rd))
            finally:
                _stop_server(server)
            arms_open.unlink(missing_ok=True)  # the segment closed; the session clock holds its time
            short = batches_short([Path(d) for d in arm_dirs + la_dirs])
            if short:
                # a STOP reached the read's harness: no report on short arms; the relaunch resumes the read
                print(f"[selfplay] arm read paused with games to play "
                      f"({', '.join(f'{n} {d}/{g}' for n, d, g in short)}) — exiting {_stamp()}")
                state["wall_used_s"] = wall_used()
                state_path.write_text(json.dumps(state, indent=2))
                _watch_unregister(args.name)
                return False
            _run(
                [
                    sys.executable,
                    "scripts/arms_report.py",
                    "--arm",
                    f"iter{k:03d}={','.join(arm_dirs)}",
                    *(["--arm", f"iter{k:03d}la={','.join(la_dirs)}"] if la_dirs else []),
                    "--out",
                    str(it_dir / "arms-report.json"),
                ]
            )
            # the read's yielded seconds come out of the wall budget like the
            # generation's; counted once, when the read completes (a resumed
            # read's ledgers are cumulative, and a completed read is reused)
            y_arm = _count_read_yield(state, it_dir, arm_dirs + la_dirs)
            if y_arm:
                print(f"[selfplay] iteration {k}: the arm read yielded {round(y_arm)} s, excluded from the wall; "
                      f"wall used {wall_used() / 3600:.2f} h {_stamp()}")
            pending.unlink(missing_ok=True)
        return True

    # a read the last session did not finish (its mark is in the iteration's dir)
    kp = state["iteration"] - 1
    if kp >= 0 and (out / f"iter-{kp:03d}" / "arms-pending").exists():
        print(f"[selfplay] iteration {kp}: its arm read was interrupted — finishing it first {_stamp()}")
        if not _arm_read(kp, out / f"iter-{kp:03d}"):
            return
        state["wall_used_s"] = wall_used()
        state_path.write_text(json.dumps(state, indent=2))
    gate_open = args.first_iter_gate == "on"  # closes once an iteration of this launch is decided
    while state["iteration"] < args.iterations:
        if (out / "STOP").exists():
            print(f"[selfplay] STOP file present — exiting between iterations {_stamp()}")
            state["wall_used_s"] = wall_used()
            state_path.write_text(json.dumps(state, indent=2))
            _watch_unregister(args.name)
            return
        if wall_reached():
            msg = (f"wall budget reached: {wall_used() / 3600:.2f} h >= {args.wall_hours} h after "
                   f"{state['iteration']} iterations (yielded {float(state.get('yielded_s', 0.0)) / 3600:.2f} h "
                   f"excluded) — closing like a completed loop")
            print(f"[selfplay] {msg} {_stamp()}")
            (out / "WALL-STOP").write_text(msg + "\n")
            break
        k = state["iteration"]
        it_dir = out / f"iter-{k:03d}"
        it_dir.mkdir(exist_ok=True)
        # the rolling-back guard's lr multiplier (1.0 unless a rollback
        # cut it; x1.0 leaves every lr string byte-identical)
        lr_mult = float(state.get("lr_mult", 1.0))
        print(f"\n[selfplay] ===== iteration {k}: ckpt={state['ckpt']} ===== {_stamp()} "
              f"(wall used {wall_used() / 3600:.2f} h)")

        # ---- generate (sampled serve); idempotent — a crash later in the
        # iteration must not cost a ~25-min regeneration on resume.
        # §6d: an iteration is 1-3 batches (mirror + heur s0/s1) with disjoint
        # start-index slices; each batch keeps its own run dir + store ----
        batches = iteration_batches(args.name, k, args.games, args.heur_frac, args.mc_frac)
        run_dirs: list = []
        for bp, _, _, _ in batches:
            found = None
            for cand in sorted(glob.glob(str(RUNS_DIR / f"{bp}-*"))):
                if (TRAJ_DIR / Path(cand).name / "manifest.json").exists():
                    found = Path(cand)
                    print(f"[selfplay] iteration {k}: reusing {cand} (store present)")
                    break
            run_dirs.append(found)
        mu_path = it_dir / "mu.jsonl"
        walls = {"gen": 0.0, "campaign": 0.0}

        # an interrupted generation resumes at the game (the harness's own
        # ledger): finished games are kept, the rest are issued again
        gen_open = it_dir / "gen-open.json"
        resume_dirs = resumable_runs([
            (bp, n, state["start_index"] + off, args.seed_base)
            for (bp, n, off, _), rd in zip(batches, run_dirs) if rd is None
        ]) if any(rd is None for rd in run_dirs) else None
        if resume_dirs:
            lost = lost_segment_s(gen_open, resume_dirs)
            if lost:
                # the killed session's generation time: its games are kept, so it is box time spent
                wall_base += lost
                state["wall_used_s"] = wall_used()
                state_path.write_text(json.dumps(state, indent=2))
                print(f"[selfplay] iteration {k}: charging {lost:.0f} s of the interrupted generation to the wall budget")
        gen_open.unlink(missing_ok=True)

        def _gen_track() -> None:
            t0 = time.monotonic()
            if any(rd is None for rd in run_dirs):
                if resume_dirs:
                    n_drop = purge_partial_attempts([rd for rd in run_dirs if rd is not None] + resume_dirs, mu_path)
                    print(f"[selfplay] iteration {k}: resuming {len(resume_dirs)} run dir(s) at the game; "
                          f"dropped {n_drop['mu']} mu and {n_drop['labels']} label rows of unfinished games")
                elif all(rd is None for rd in run_dirs) and drop_stale_serve_files(mu_path):
                    pass  # fresh iteration: a fresh server APPENDS;
                    # stale records from an interrupted attempt would conflict
                    # at the merge. Partial resume KEEPS the file — completed
                    # batches' records live there, and regenerated batches
                    # re-emit identical rows under seeded sampling.
                server = _start_server(
                    state["ckpt"],
                    args.port,
                    it_dir / "server.log",
                    sample=True,
                    mu_out=mu_path,
                    temperature=args.temperature,
                    sched_flags=sched_flags(args),
                    device=args.device,
                    autocast=not args.no_autocast,
                    servers=fleet_size(args),
                )
                try:
                    fa = search_forge_args(args, state["ckpt"])
                    if fa:
                        print(f"[selfplay] iteration {k}: search forge args {' '.join(fa)}")
                    mc_fa = [*fa, "-mc", "on", "-mcprops", args.mc_props]

                    def _flags(j: int) -> list[str]:
                        bp, n, off, seats = batches[j]
                        mc = is_mc_batch(bp)
                        return games_cmd(
                            bp, n, state["start_index"] + off, args, bridge_seats=seats,
                            forge_args=mc_fa if mc else fa, heap=args.mc_heap if mc else None,
                            labels=bool(fa),
                        )

                    todo = [(j, cap) for j, cap in queue_order(batches, mc_cap(args)) if run_dirs[j] is None]
                    gen_open.write_text(json.dumps({"t0": time.time()}))
                    if resume_dirs:
                        _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(resume_dirs[0])])
                        left = iter(resume_dirs)
                        for j in range(len(run_dirs)):
                            if run_dirs[j] is None:
                                run_dirs[j] = next(left)
                    elif args.gen_queue == "one" and len(todo) > 1:
                        # one queue (M13 Build 2): the batches share the worker
                        # slots and the fleet drains once for the iteration
                        got = launch_queue(
                            f"{args.name}-i{k:03d}-q", args.workers,
                            [(batches[j][0], _flags(j), cap) for j, cap in todo],
                        )
                        for (j, _), rd in zip(todo, got):
                            run_dirs[j] = rd
                    else:
                        for j, _ in sorted(todo):  # cells: plan order, one drain per batch
                            before = set(glob.glob(str(RUNS_DIR / f"{batches[j][0]}-*")))
                            _run([sys.executable, "-m", "anvil.bridge.harness", "launch", *_flags(j)])
                            run_dirs[j] = _new_run_dir(batches[j][0], before)
                finally:
                    _stop_server(server)
                gen_open.unlink(missing_ok=True)  # the segment closed; the session clock holds its time
                short = batches_short([rd for rd in run_dirs if rd is not None])
                if short:
                    raise GenerationPaused(", ".join(f"{n} {d}/{g}" for n, d, g in short))
            # ---- ingest (mu joined on (g, s); disjoint start-index slices
            # make the shared mu file's game ids unambiguous across batches)
            for rd in run_dirs:
                if not (TRAJ_DIR / rd.name / "manifest.json").exists():
                    (rd / "mu.jsonl").write_bytes(mu_path.read_bytes())
                    _run([sys.executable, "-m", "anvil.store", "ingest", str(rd)])
            walls["gen"] = time.monotonic() - t0

        def _campaign_track() -> tuple[list[str], list[str]]:
            # ---- drill phase (M4 D3) + C-seq campaign (ADR-0054), both
            # phase-idempotent. Under --drill-windows-only the fork stores
            # serve ONLY as L_seq window sources (never the mixture) — the
            # drill phase can then run at K=2 ----
            t0 = time.monotonic()
            dstores: list[str] = []
            sruns: list[str] = []
            camp_port = args.campaign_port or (args.port + 8)
            camp_w = args.campaign_workers or args.workers
            if args.drill_selection:
                stores_rec = it_dir / "drill" / "stores.json"
                if stores_rec.exists():
                    dstores = json.loads(stores_rec.read_text())
                    print(f"[selfplay] iteration {k}: reusing drill stores")
                else:
                    dstores = _drill_phase(
                        args, state, k, it_dir / "drill", port=camp_port, workers=camp_w
                    )
                    stores_rec.write_text(json.dumps(dstores))
            if args.seq_n:
                if not args.drill_selection:
                    raise RuntimeError(
                        "--seq-n requires --drill-selection (the campaign rides the drill slice)"
                    )
                seq_rec = it_dir / "seq" / "runs.json"
                if seq_rec.exists():
                    sruns = json.loads(seq_rec.read_text())
                    print(f"[selfplay] iteration {k}: reusing seq campaign")
                else:
                    sruns = _seq_phase(
                        args,
                        state,
                        k,
                        it_dir / "seq",
                        it_dir / "drill",
                        port=camp_port,
                        workers=camp_w,
                    )
                    seq_rec.write_text(json.dumps(sruns))
            walls["campaign"] = time.monotonic() - t0
            return dstores, sruns

        try:
            if args.overlap_campaign and args.drill_selection:
                # gen ‖ (drill → campaign): both tracks serve ckpt_k, so the
                # trained gradient is recipe-identical to sequential — pure
                # wall-clock overlap. Campaign servers live on their own port;
                # fleet interference is a MEASURED question (per-track walls
                # land in the monitor row for the battery to read).
                from concurrent.futures import ThreadPoolExecutor

                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_gen = pool.submit(_gen_track)
                    f_camp = pool.submit(_campaign_track)
                    f_gen.result()
                    drill_stores, seq_runs = f_camp.result()
            else:
                _gen_track()
                drill_stores, seq_runs = _campaign_track()
        except GenerationPaused as e:
            # a STOP reached the harness mid-generation: nothing is ingested and
            # nothing trains; the relaunch resumes this iteration at the game
            print(f"[selfplay] generation paused with games to play ({e}) — exiting; "
                  f"the relaunch resumes iteration {k} {_stamp()}")
            state["wall_used_s"] = wall_used()
            state_path.write_text(json.dumps(state, indent=2))
            _watch_unregister(args.name)
            return
        t_gen = walls["gen"]
        # this iteration's yielded seconds out of the wall budget; the
        # marker keeps a resumed iteration from counting its stores twice
        ymark = it_dir / "yield.json"
        if ymark.exists():
            y_gen = float(json.loads(ymark.read_text()).get("gen_s", 0.0))
        else:
            y_gen = _yielded_s(run_dirs)
            state["yielded_s"] = float(state.get("yielded_s", 0.0)) + y_gen
            ymark.write_text(json.dumps({"gen_s": round(y_gen, 1)}) + "\n")
        from anvil.bridge.harness.orchestrator import read_tail, tail_note
        gen_tail = read_tail(run_dirs)
        print(f"[selfplay] iteration {k}: generation {round(t_gen)} s"
              + (f" (yielded {round(y_gen)} s, excluded from the wall)" if y_gen else "")
              + (f"; {tail_note(gen_tail)}" if gen_tail else "")
              + f"; wall used {wall_used() / 3600:.2f} h {_stamp()}")

        # windows-only (recipe pin): drill fork stores stay OUT
        # of the training mixture — the bundle is the only training-signal
        # delta vs the base recipe; fork frames exist for L_seq windows
        mixture_drill = [] if args.drill_windows_only else drill_stores
        group = [str(TRAJ_DIR / rd.name) for rd in run_dirs] + mixture_drill
        groups = [g if isinstance(g, list) else [g] for g in state["stores"]]
        if not groups or groups[-1] != group:
            groups.append(group)
        state["stores"] = groups

        mix, weights = replay_mixture(groups, args.replay, args.fresh_weight, args.replay_weight)

        # ---- critic phase (§6f): adapt the full-vis critic on the same
        # replay mixture BEFORE the policy consumes its values. Iteration 0
        # adapts the D4 critic to the self-play distribution — the designed
        # warm start. The critic path only advances in loop_state alongside
        # an ACCEPTED policy ckpt (a guard-rejected iteration rejects both).
        critic_ckpt = None
        if args.critic:
            prev_critic = state.get("critic", args.critic)
            critic_dir = it_dir / "critic"
            if (critic_dir / "DONE").exists():
                print(f"[selfplay] iteration {k}: reusing critic in {critic_dir}")
            else:
                _run(
                    [
                        sys.executable,
                        "-m",
                        "anvil.training.finetune_value",
                        "--ckpt",
                        prev_critic,
                        "--store",
                        ",".join(mix),
                        "--full-vis",
                        "--trainable",
                        "all",
                        "--lr",
                        str(args.critic_lr),
                        "--steps",
                        str(args.critic_steps),
                        "--warmup",
                        "100",
                        "--batch",
                        str(args.critic_batch),
                        "--workers",
                        str(args.rl_workers),
                        "--eval-every",
                        str(args.critic_steps),
                        "--eval-batches",
                        "50",
                        "--final-eval-batches",
                        "50",
                        "--out",
                        str(critic_dir),
                    ]
                    # C2a (ADR-0054): drilled-point wr_K aux into the critic
                    # phase — the channel that reaches pass-A values
                    + (
                        ["--seq-labels", ",".join(seq_runs), "--seq-stores", ",".join(drill_stores)]
                        if seq_runs and drill_stores
                        else []
                    )
                )
                if not (critic_dir / "last.pt").exists():
                    raise RuntimeError(f"critic phase produced no checkpoint in {critic_dir}")
                (critic_dir / "DONE").touch()
            critic_ckpt = critic_dir / "last.pt"

        # ---- train (V-trace on the replay mixture) ----
        train_dir = it_dir / "train"
        t0 = time.monotonic()
        if (train_dir / "DONE").exists():
            print(f"[selfplay] iteration {k}: reusing completed training in {train_dir}")
        else:
            if not args.no_gpu_wait:
                waited = _wait_gpu_free(f"iteration {k}: training step")
                if waited:
                    state["yielded_s"] = float(state.get("yielded_s", 0.0)) + waited
                    _note_yield(it_dir / "yield.json", "train_wait_s", waited)
                    t0 = time.monotonic()
            waited = _wait_host_memory(f"iteration {k}: training step", args.train_mem_floor_gb * 1024.0)
            if waited:
                state["yielded_s"] = float(state.get("yielded_s", 0.0)) + waited
                _note_yield(it_dir / "yield.json", "mem_wait_s", waited)
                t0 = time.monotonic()
            _run(
                [
                    sys.executable,
                    "-m",
                    "anvil.training.rl",
                    "--store",
                    ",".join(mix),
                    "--weights",
                    ",".join(map(str, weights)),
                    "--ckpt",
                    state["ckpt"],
                    "--out",
                    str(train_dir),
                    "--device",
                    args.device,
                    *(["--no-autocast"] if args.no_autocast else []),
                    "--lr",
                    str(args.lr * lr_mult),
                    *(["--pay-lr", str(args.pay_lr * lr_mult)] if args.pay_lr is not None else []),
                    # D6 plan latent (m9-d6-plan-latent-spec): carry + joint
                    # aux; w_plan calibrated once at iteration 0 and carried
                    # via loop_state (the --seq-w lesson)
                    *(
                        [
                            "--plan",
                            "--plan-lr",
                            str(args.plan_lr),
                            "--plan-proj-lr",
                            str(args.plan_proj_lr),
                            *(
                                ["--plan-w", str(state["plan_w"])]
                                if state.get("plan_w")
                                else ["--plan-frac", str(args.plan_frac)]
                            ),
                        ]
                        if args.plan
                        else []
                    ),
                    # M10 v2 schedule surface (m10-build-spec): decode/E/R
                    # aux + discrete carry + the PG staged pay mask, from
                    # birth; w_sched carried via loop_state like w_plan
                    *(
                        [
                            "--sched",
                            "--pay-pg-mask",
                            "--sched-lr",
                            str(args.sched_lr),
                            "--sched-proj-lr",
                            str(args.sched_proj_lr),
                            *(
                                ["--sched-w", str(state["sched_w"])]
                                if state.get("sched_w")
                                else ["--sched-frac", str(args.sched_frac)]
                            ),
                        ]
                        if args.sched
                        else sched_carry_flags(args, state["ckpt"])
                    ),
                    # M10 R5: the supervised conditional pay labels (the pay
                    # head's only signal under the PG mask)
                    *(
                        [
                            "--pay-labels",
                            args.pay_labels,
                            "--pay-observe",
                            args.pay_observe,
                            *(
                                ["--paylab-w", str(state["paylab_w"])]
                                if state.get("paylab_w")
                                else ["--paylab-frac", str(args.paylab_frac)]
                            ),
                        ]
                        if args.pay_labels
                        else []
                    ),
                    *(
                        [
                            "--seed-labels",
                            args.seed_labels,
                            "--seed-store",
                            args.seed_store,
                            *(
                                ["--seedlab-w", str(state["seedlab_w"])]
                                if state.get("seedlab_w")
                                else ["--seedlab-frac", str(args.seedlab_frac)]
                            ),
                            # ADR-0092 feed-and-follow (same label files,
                            # certified rows, arm fed); w carried like seedlab
                            *(
                                (
                                    ["--follow-w", str(state["follow_w"])]
                                    if state.get("follow_w")
                                    else ["--follow-frac", str(args.follow_frac)]
                                )
                                if args.follow_frac > 0
                                else []
                            ),
                        ]
                        if args.seed_labels
                        else []
                    ),
                    # ADR-0113: the search-row terms — only
                    # when the generation ran the search directive
                    *(
                        [
                            "--search",
                            "--search-bar", str(search_bar(args)),
                            "--alloc-recall", str(args.alloc_recall),
                            "--alloc-floor", str(args.search_floor),
                            "--distill-calib-steps", str(args.search_calib_steps),
                            "--alloc-calib-steps", str(args.search_calib_steps),
                            *(["--distill-w", str(state["distill_w"])] if state.get("distill_w")
                              else ["--distill-frac", str(args.distill_frac)]),
                            *(["--alloc-w", str(state["alloc_w"])] if state.get("alloc_w")
                              else ["--alloc-frac", str(args.alloc_frac)]),
                            *(
                                [
                                    "--soft-temp", str(args.soft_temp),
                                    "--soft-calib-steps", str(args.search_calib_steps),
                                    *(["--soft-w", str(state["soft_w"])] if state.get("soft_w")
                                      else ["--soft-frac", str(args.soft_frac)]),
                                ]
                                if args.soft_frac else []
                            ),
                            *(
                                [
                                    "--surf-distill-temp", str(args.surf_distill_temp),
                                    "--surf-distill-batch", str(args.surf_distill_batch),
                                    "--surf-distill-every", str(args.surf_distill_every),
                                    "--surf-distill-calib-steps", str(args.search_calib_steps),
                                    *(["--surf-distill-w", str(state["surf_distill_w"])]
                                      if state.get("surf_distill_w")
                                      else ["--surf-distill-frac", str(args.surf_distill_frac)]),
                                ]
                                if args.surf_distill_frac else []
                            ),
                        ]
                        if args.search_recipe
                        else []
                    ),
                    *(["--abilities", abil] if args.train_abilities and (abil := abilities_arg(args)) else []),
                    *(
                        ["--opt-state", state["opt_state"]]
                        if (not args.no_opt_state and state.get("opt_state") and Path(state["opt_state"]).exists())
                        else []
                    ),
                    # ADR-0088 fixed-batch mechanics (subsample + warmup)
                    "--lab-k",
                    str(args.lab_k),
                    "--lab-warmup",
                    str(args.lab_warmup),
                    "--ent-weight",
                    str(args.ent_weight),
                    "--ent-floor",
                    str(args.ent_floor),
                    "--value-weight",
                    str(args.value_weight),
                    *(["--value-anchor", args.value_anchor, "--anchor-weight", str(args.anchor_weight),
                       "--anchor-families", args.anchor_families, "--anchor-leaf-cap", str(args.anchor_leaf_cap),
                       "--anchor-every", str(args.anchor_every)]
                      if args.value_anchor else []),
                    "--grad-norm-every", str(args.grad_norm_every),
                    *(["--value-stopgrad-trunk"] if args.value_stopgrad_trunk else []),
                    *(["--alloc-stopgrad-trunk"] if args.alloc_stopgrad_trunk else []),
                    *(["--abil-lr", str(args.abil_lr * lr_mult)] if args.abil_lr is not None else []),
                    *(["--trunk-lr", str(args.trunk_lr * lr_mult)] if args.trunk_lr is not None else []),
                    *(["--value-head-lr", str(args.value_head_lr * lr_mult)] if args.value_head_lr is not None else []),
                    "--traj-per-step",
                    str(args.traj_per_step),
                    "--seg",
                    str(_auto_seg(args.rl_seg)),
                    "--workers",
                    str(args.rl_workers),
                    "--penalty",
                    str(args.penalty),
                    "--penalty-grouping",
                    args.penalty_grouping,
                    "--epochs",
                    str(args.epochs),
                    "--seed",
                    str(k),
                ]
                + (["--critic-ckpt", str(critic_ckpt)] if critic_ckpt else [])
                # C-seq (ADR-0054): this iteration's fresh labels + the drill
                # fork stores that carry the matching fork windows
                + (
                    [
                        "--seq-labels",
                        ",".join(seq_runs),
                        "--seq-stores",
                        ",".join(drill_stores),
                        "--seq-margin",
                        str(args.seq_margin),
                    ]
                    if seq_runs and drill_stores
                    else []
                )
                + (["--seq-w", str(state["seq_w"])] if seq_runs and state.get("seq_w") else [])
                # in-phase abort at 5x the iteration-mean guard: a runaway
                # crosses 5x well before the phase ends
                + (["--kl-abort", str(5 * args.guard_kl)] if args.guard_kl > 0 else [])
            )
        t_train = time.monotonic() - t0
        new_ckpt = train_dir / "last.pt"
        if not new_ckpt.exists():
            raise RuntimeError(f"training produced no checkpoint at {new_ckpt}")
        print(f"[selfplay] iteration {k}: training {round(t_train)} s {_stamp()}")
        # ADR-0118: the produced ckpt's state-ranking Spearman (CPU, ≈ 25 s)
        state_rank = _ranking_meter(args, new_ckpt, it_dir / "state-ranking.json")
        if state_rank:
            dz = (state.get("state_ranking_dayzero") or {}).get("spearman")
            print(f"[selfplay] iteration {k}: state-ranking spearman {state_rank['spearman']} "
                  f"± {state_rank['se_boot']}" + (f" (day zero {dz})" if dz is not None else "")
                  + (f"; anchor train {state_rank['train_spearman']} gap {state_rank['gap']}"
                     if state_rank.get("gap") is not None else "")
                  + (f"; run bank {state_rank['spearman_run']} ± {state_rank['se_boot_run']}"
                     if state_rank.get("spearman_run") is not None else "")
                  + (f" (contested {state_rank['spearman_run_contested']} ± {state_rank['se_boot_run_contested']},"
                     f" n {state_rank['n_run_contested']})"
                     if state_rank.get("spearman_run_contested") is not None else ""))

        # ---- monitor row + anomaly flags (accept ckpt AFTER writing it) ----
        census = _census_tallies(run_dirs)
        gstats = _game_stats(run_dirs)
        if gstats.get("games"):
            # §6c anti-passivity basis (first attempts: chain-independent)
            census["casts_per_game"] = round(census.get("first_cast", 0) / gstats["games"], 2)
            # the guard's basis: the live game only (casts_per_game also counts the search copies' rows)
            census["live_casts_per_game"] = round(census.get("live_first_cast", 0) / gstats["games"], 2)
        rl = _rl_summary(train_dir)
        flags = []
        if census.get("fallback"):
            flags.append(f"fallbacks={census['fallback']}")
        serve = serve_health(Path(str(mu_path) + ".counts.json"))
        if serve and serve["fallbacks_total"]:
            flags.append(f"server_fallbacks={serve['fallbacks_total']}")
        mean = rl.get("mean", {})
        if mean.get("reward") is not None and mean.get("v0") is not None:
            # §6 anomaly rule, two-sided per ADR-0017: reward >> critic is the
            # original bug-report direction; critic >> reward = value head
            # chasing clipped-rho targets, which a one-sided rule never flags.
            # Basis per critic (§6f): the full-vis critic trains on RAW
            # outcomes (finetune_value BCE vs won), so its v0 compares to raw
            # reward; the masked head chases SHAPED vs targets, so it compares
            # to reward − λ·mean-rejected-per-trajectory (λ=0 ⇒ same basis).
            shaped = mean["reward"] - args.penalty * mean.get("rej", 0.0)
            v0_basis = mean["reward"] if args.critic else shaped
            if abs(v0_basis - mean["v0"]) > 0.1:
                flags.append(
                    f"reward basis {round(v0_basis, 4)} "
                    f"(raw {mean['reward']}, rej {mean.get('rej')}) "
                    f"vs critic {mean['v0']}"
                )
            if (
                args.critic
                and mean.get("v0_masked") is not None
                and abs(shaped - mean["v0_masked"]) > 0.1
            ):
                flags.append(f"shaped reward {round(shaped, 4)} vs masked head {mean['v0_masked']}")
        if rl.get("tripwire_viol"):
            flags.append(f"tripwire={rl['tripwire_viol']}")
        if gstats.get("yield_voided"):
            flags.append(f"yield_voided={gstats['yield_voided']}")
        non_won = {s: n for s, n in gstats["statuses"].items() if s != "won"}
        if sum(non_won.values()) > 0.02 * gstats["games"]:
            flags.append(f"non-decisive {non_won}")

        # ---- ADR-0017 halt guards: reject the ckpt, don't just narrate ----
        # ADR-0088: raw-at-calibration per fixed-batch term — this
        # iteration's calibration json when it recalibrated, else the
        # iteration-0 value carried in loop_state (the carry-w path)
        def _calib_raw(name: str, key: str) -> float | None:
            p = train_dir / f"{name}_calibration.json"
            if p.exists():
                return json.loads(p.read_text()).get(key)
            return state.get(f"{name}_calib_raw")

        guards = guard_flags(
            census,
            rl,
            state.get("baseline"),
            kl_max=args.guard_kl,
            ent_mult=args.guard_ent_mult,
            veto_mult=args.guard_veto_mult,
            casts_floor=args.guard_casts_floor,
            seq_share_max=args.guard_seq_share,
            plan_share_max=args.guard_plan_share if args.plan else None,
            sched_share_max=args.guard_sched_share if args.sched else None,
            paylab_share_max=args.guard_paylab_share if args.pay_labels else None,
            seedlab_share_max=args.guard_seedlab_share if args.seed_labels else None,
            sched_spike_mult=args.guard_sched_spike if args.sched else None,
            seedlab_spike_mult=args.guard_seedlab_spike if args.seed_labels else None,
            lab_memorize_ratio=args.guard_lab_memorize or None,
            seedlab_calib_raw=(
                _calib_raw("seedlab", "seedlab_raw_at_calib") if args.seed_labels else None
            ),
            paylab_calib_raw=(
                _calib_raw("paylab", "paylab_raw_at_calib") if args.pay_labels else None
            ),
            follow_share_max=args.guard_follow_share if args.follow_frac > 0 else None,
            follow_calib_raw=(
                _calib_raw("follow", "follow_raw_at_calib") if args.follow_frac > 0 else None
            ),
            distill_share_max=args.guard_distill_share if args.search_recipe and args.distill_frac else None,
            alloc_share_max=args.guard_alloc_share if args.search_recipe and args.alloc_frac else None,
            soft_share_max=(
                (args.guard_soft_share or 3 * args.soft_frac) if args.search_recipe and args.soft_frac else None
            ),
            surf_distill_share_max=(
                (args.guard_surf_distill_share or 3 * args.surf_distill_frac)
                if args.search_recipe and args.surf_distill_frac else None
            ),
            state_spearman=state_rank["spearman"] if state_rank else None,
            spearman_floor=args.guard_spearman_floor,
            state_spearman_run=(state_rank or {}).get("spearman_run"),
            spearman_run_floor=getattr(args, "guard_spearman_run_floor", 0.0),
        )
        gate = first_iteration_gate(
            serve, rl.get("tripwire_viol"), args.gate_fallbacks, args.gate_tripwire,
        ) if gate_open else []
        gate_open = False
        guards = guards + gate
        guard_kind, lr_mult_after, rollback_entry = guard_decision(
            guards, "halt" if gate else args.guard_action, k, state.get("guard_last_rollback"),
            args.guard_rollback_window, args.lr, lr_mult, args.guard_lr_mult, args.guard_lr_floor,
        )
        # ADR-0124: the memorization pause line (reads only with the anchor on)
        pause_reason = anchor_gap_pause(
            (state_rank or {}).get("gap"), args.guard_anchor_gap if args.value_anchor else 0,
            state.get("anchor_gap_pause"),
        )
        search_row = None
        if args.search_recipe:
            sj = train_dir / "search_join.json"
            search_row = {
                "forge_args": search_forge_args(args, state["ckpt"]),
                "carry": sched_carry_flags(args, state["ckpt"]),
                **(json.loads(sj.read_text()) if sj.exists() else {}),
                "served_tau": alloc_tau_of(str(new_ckpt)),
            }
        row = {
            "iteration": k,
            "ckpt": state["ckpt"],
            "run": [str(rd) for rd in run_dirs],
            "store": group,
            **({"search": search_row} if search_row else {}),
            "gen_s": round(t_gen),
            "gen_tail": gen_tail,
            "yield_s": round(y_gen),
            "wall_used_h": round(wall_used() / 3600, 2),
            "campaign_s": round(walls["campaign"]),
            "train_s": round(t_train),
            **({"state_ranking": state_rank} if state_rank else {}),
            "census": census,
            **({"serve": serve} if serve else {}),
            "games": gstats,
            "rl": rl,
            "flags": flags,
            "guard": guards,
            **({"guard_rollback": rollback_entry} if rollback_entry else {}),
            **({"pause": [pause_reason]} if pause_reason else {}),
        }
        # ---- M9 D4 payment probe readouts (pins 6-7): head movement from its
        # known init, and the drill accuracy of the ckpt this iteration
        # produced. Both diagnostic — the gate is adjudicated at the read
        # session, nothing here auto-promotes or halts ----
        pay_head = _pay_head_stats(new_ckpt)
        if pay_head:
            row["pay_head"] = pay_head
        if args.pay_drill_dir:
            row["pay_drills"] = _pay_drill_score(
                new_ckpt, args.pay_drill_dir, args.pay_drill_embed, it_dir / "pay-drills.jsonl"
            )
            print(f"[selfplay] pay drills iteration {k}: {row['pay_drills']}")
        # ---- M9 D6 reliance readout (spec §6, per iteration, fixed
        # population) — diagnostic in the row; the KILL SIGNAL (spec §7,
        # numerics pinned at the recipe session) is the ONLY reader that
        # acts, and only from accepted-iteration 4 on ----
        if args.plan:
            rel_out = it_dir / "plan-reliance.json"
            subprocess.run(
                [
                    sys.executable, "scripts/plan_reliance.py",
                    "--ckpt", str(new_ckpt),
                    "--store", args.plan_reliance_store,
                    "--out", str(rel_out),
                ],
                check=False,
            )
            if rel_out.exists():
                row["plan_reliance"] = json.loads(rel_out.read_text())
                print(f"[selfplay] plan reliance iteration {k}: "
                      f"flip {row['plan_reliance']['argmax_flip']} "
                      f"bce {row['plan_reliance']['aux_act_bce']} "
                      f"rms {row['plan_reliance']['plan_rms']}")
        # ---- M10 v2 telemetry (m10-build-spec §5): family 1 = the
        # sched_reliance instrument on the pinned population; families 2/3 =
        # the SchedServe counters dumped beside the mu file at server stop.
        # Diagnostic in the row; the kill/FUND numerics session pins the
        # only acting reader. ----
        if args.sched:
            counts_path = Path(str(mu_path) + ".counts.json")
            if counts_path.exists():
                sc = json.loads(counts_path.read_text())
                row["sched_serve"] = {
                    k_: v for k_, v in sc.items() if k_.startswith("sched_")
                }
            srel_out = it_dir / "sched-reliance.json"
            subprocess.run(
                [
                    sys.executable, "scripts/sched_reliance.py",
                    "--ckpt", str(new_ckpt),
                    "--store", args.sched_reliance_store,
                    "--out", str(srel_out),
                ],
                check=False,
            )
            if srel_out.exists():
                row["sched_reliance"] = json.loads(srel_out.read_text())
                print(f"[selfplay] sched reliance iteration {k}: "
                      f"flip {row['sched_reliance']['argmax_flip']} "
                      f"content {row['sched_reliance']['content_flip']} "
                      f"ce {row['sched_reliance']['aux_ce']} "
                      f"rms {row['sched_reliance']['sched_rms']}")
        monitor.write(json.dumps(row) + "\n")
        # ---- standing analysis battery (run-analysis-protocol.md): cheap
        # per-iteration pass — monitor curves + the holding row. Diagnostic
        # only; battery.emit never raises into the loop ----
        from anvil.evals import battery

        battery_an = battery.emit(battery.per_iteration, out, group) or []
        if battery_an:
            print(f"[selfplay] battery anomalies iteration {k}: {battery_an}")
        if flags:
            print(f"[selfplay] !!! ANOMALY FLAGS iteration {k}: {flags}")
        if guards and guard_kind == "rollback":
            # the rolling-back guard — the iteration rejected as under
            # halt (REJECTED; neither ckpt nor critic advances), the loop
            # continues from the accepted ckpt at the cut lr; the rejected
            # iteration's games stay in the replay window (the accepted ckpt
            # played them) and the next iteration draws fresh seeds
            (it_dir / "REJECTED").write_text("\n".join(guards) + "\n")
            msg = (f"ckpt NOT accepted; continuing from {state['ckpt']} with lr x{lr_mult_after:.4g} "
                   f"({rollback_entry['lr_before']:.3g} -> {rollback_entry['lr_after']:.3g}); a second "
                   f"breach within {args.guard_rollback_window} iterations halts")
            print(f"[selfplay] !!! GUARD ROLLBACK iteration {k}: {guards}\n[selfplay] {msg}")
            _notify(f"anvil {args.name}: GUARD ROLLBACK iter {k}", "; ".join(guards) + " — " + msg)
            state.setdefault("guard_rollbacks", []).append(rollback_entry)
            stale_opt = [state.pop("opt_state", None), str(train_dir / "opt_state.pt")]
            state.update(
                iteration=k + 1, start_index=state["start_index"] + args.games,
                wall_used_s=wall_used(), lr_mult=lr_mult_after, guard_last_rollback=k,
            )
            state_path.write_text(json.dumps(state, indent=2))
            _unlink_opt_states(stale_opt, keep=state.get("opt_state"))
            continue
        if guards and args.guard_action == "rollback" and not gate:
            print(f"[selfplay] guard breach within {args.guard_rollback_window} iterations of the "
                  f"rollback at iteration {state.get('guard_last_rollback')} — halting")
        if guards:
            (it_dir / "REJECTED").write_text("\n".join(guards) + "\n")
            print(
                f"[selfplay] !!! GUARD HALT iteration {k}: {guards}\n"
                f"[selfplay] ckpt NOT accepted; loop_state unchanged; "
                f"re-running re-evaluates the same iteration (deterministic "
                f"halt — needs a human)"
            )
            _notify(f"anvil {args.name}: GUARD HALT iter {k}", "; ".join(guards))
            _watch_unregister(args.name)  # deliberate exit — no GONE alert
            sys.exit(3)

        if state.get("baseline") is None:
            # the run's iter-0 operating point: the ent/veto guard baselines
            state["baseline"] = {
                "ent": mean.get("ent"),
                "veto_rate": census.get("veto_rate"),
                "first_veto_rate": census.get("first_veto_rate"),
                "casts_per_game": census.get("casts_per_game"),
                "live_casts_per_game": census.get("live_casts_per_game"),
                # M9 D4: the live-window pay_deviation baseline the plan calls
                # for (no pre-run number exists for it). RECORD-ONLY — the
                # deviation tripwire is an anomaly-set entry, never a guard
                # (rung-3 pin); guard_flags does not read this key.
                "pay_deviation_rate": census.get("pay_deviation_rate"),
            }
        state.update(
            iteration=k + 1, ckpt=str(new_ckpt), start_index=state["start_index"] + args.games,
            wall_used_s=wall_used(),
        )
        # one opt_state.pt per loop: the file is about twice the checkpoint, and only the newest
        # accepted iteration's is ever read. The older one goes once loop_state names the new one.
        opt_state_path = train_dir / "opt_state.pt"
        stale_opt = []
        if args.no_opt_state:
            stale_opt = [str(opt_state_path)]
        elif opt_state_path.exists():
            stale_opt = [state.get("opt_state")]
            state["opt_state"] = str(opt_state_path)
        if critic_ckpt is not None:
            state["critic"] = str(critic_ckpt)
        # w_seq recalibrates PER ITERATION by default (ADR-0057:
        # PG mass declines as training proceeds while the hinged L_seq does
        # not, so a frozen run-start w_seq lets seq_share drift toward the
        # guard with no seq-term misbehavior; per-iteration calibration
        # tracks PG mass by construction — safe because the hinge bounds
        # |L_seq|). --seq-carry-w restores the ADR-0054 run-start-only
        # behavior. Cost of recalibrating: each iteration's first
        # --seq-calib-steps optimizer steps run seq-off (~6% at run scale).
        cal_path = train_dir / "seq_calibration.json"
        if args.seq_carry_w and seq_runs and "seq_w" not in state and cal_path.exists():
            state["seq_w"] = json.loads(cal_path.read_text())["w_seq"]
            print(f"[selfplay] w_seq calibrated at run start: {state['seq_w']:.6g} (carried)")
        for name, carry in (
            ("distill", args.distill_carry_w),
            ("alloc", args.alloc_carry_w),
            ("soft", args.soft_carry_w and bool(args.soft_frac)),
            ("surf_distill", args.surf_distill_carry_w and bool(args.surf_distill_frac)),
        ):
            cal = train_dir / f"{name}_calibration.json"
            if carry and args.search_recipe and f"{name}_w" not in state and cal.exists():
                state[f"{name}_w"] = json.loads(cal.read_text())[f"w_{name}"]
                print(f"[selfplay] w_{name} calibrated at run start: {state[f'{name}_w']:.6g} (carried)")
        pcal_path = train_dir / "plan_calibration.json"
        if args.plan_carry_w and args.plan and "plan_w" not in state and pcal_path.exists():
            state["plan_w"] = json.loads(pcal_path.read_text())["w_plan"]
            print(f"[selfplay] w_plan calibrated at run start: {state['plan_w']:.6g} (carried)")
        scal_path = train_dir / "sched_calibration.json"
        if args.sched_carry_w and args.sched and "sched_w" not in state and scal_path.exists():
            state["sched_w"] = json.loads(scal_path.read_text())["w_sched"]
            print(f"[selfplay] w_sched calibrated at run start: {state['sched_w']:.6g} (carried)")
        plcal_path = train_dir / "paylab_calibration.json"
        if (args.paylab_carry_w and args.pay_labels and "paylab_w" not in state
                and plcal_path.exists()):
            plcal = json.loads(plcal_path.read_text())
            state["paylab_w"] = plcal["w_paylab"]
            # ADR-0088: the honest (iteration-0) raw rides loop_state so the
            # memorization guard keeps its reference once recalibration stops
            state["paylab_calib_raw"] = plcal["paylab_raw_at_calib"]
            print(f"[selfplay] w_paylab calibrated at run start: {state['paylab_w']:.6g} (carried)")
        slcal_path = train_dir / "seedlab_calibration.json"
        if (args.seedlab_carry_w and args.seed_labels and "seedlab_w" not in state
                and slcal_path.exists()):
            slcal = json.loads(slcal_path.read_text())
            state["seedlab_w"] = slcal["w_seedlab"]
            state["seedlab_calib_raw"] = slcal["seedlab_raw_at_calib"]
            print(f"[selfplay] w_seedlab calibrated at run start: "
                  f"{state['seedlab_w']:.6g} (carried)")
        fcal_path = train_dir / "follow_calibration.json"
        if (args.follow_carry_w and args.follow_frac > 0 and "follow_w" not in state
                and fcal_path.exists()):
            fcal = json.loads(fcal_path.read_text())
            state["follow_w"] = fcal["w_follow"]
            state["follow_calib_raw"] = fcal["follow_raw_at_calib"]
            print(f"[selfplay] w_follow calibrated at run start: "
                  f"{state['follow_w']:.6g} (carried)")
        # ---- D6 KILL SIGNAL (spec §7, recipe-session numerics): from the
        # 4th ACCEPTED iteration, if the carry has never flipped ≥0.5% of
        # carried argmax decisions AND the aux act-BCE has plateaued
        # (< 2% relative improvement over the last two accepted
        # iterations), the formulation is dead — halt, record, notify ----
        if args.plan and "plan_reliance" in row:
            series = state.setdefault("plan_reliance_series", [])
            series.append({
                "iteration": k,
                "argmax_flip": row["plan_reliance"]["argmax_flip"],
                "aux_act_bce": row["plan_reliance"]["aux_act_bce"],
            })
            if len(series) >= 4:
                max_flip = max(s["argmax_flip"] for s in series)
                bce_now = series[-1]["aux_act_bce"]
                bce_prev2 = series[-3]["aux_act_bce"]
                if max_flip < 0.005 and bce_now > 0.98 * bce_prev2:
                    msg = (
                        f"PLAN KILL (spec §7): max argmax_flip {max_flip:.4f} < 0.005 "
                        f"over {len(series)} accepted iterations AND aux plateaued "
                        f"(bce {bce_now:.4f} vs {bce_prev2:.4f} two iterations back)"
                    )
                    (it_dir / "PLAN-KILL").write_text(msg + "\n")
                    state_path.write_text(json.dumps(state, indent=2))
                    print(f"[selfplay] !!! {msg}")
                    _notify(f"anvil {args.name}: PLAN KILL iter {k}", msg)
                    _watch_unregister(args.name)
                    sys.exit(4)
        state_path.write_text(json.dumps(state, indent=2))
        _unlink_opt_states(stale_opt, keep=state.get("opt_state"))
        if pause_reason and not guards:
            # ADR-0124: accepted, then STOP before the next iteration — the chain
            # reads STOP as a pause and exits; `anvil.runs relaunch` resumes and the
            # loop clears its own mark on startup (the relaunch is the user's ack)
            state["anchor_gap_pause"] = (state_rank or {}).get("gap")
            state.setdefault("pause_lines", []).append({"iteration": k, "reason": pause_reason, "at": _stamp()})
            state_path.write_text(json.dumps(state, indent=2))
            (out / f"PAUSE-iter-{k:03d}.txt").write_text(pause_reason + "\n")
            (out / "STOP").write_text(f"{SELF_STOP_MARK} iteration {k}: {pause_reason}\n")
            print(f"[selfplay] !!! PAUSE LINE iteration {k}: {pause_reason} — ckpt accepted; STOP written, the loop "
                  f"exits before the next iteration (read, then relaunch to continue)")
            _notify(f"anvil {args.name}: PAUSE LINE iter {k}", pause_reason)

        # ---- arms (argmax serve, paired seeds, both seat assignments) ----
        if not _arm_read(k, it_dir):
            return

        # ---- mid-run drill-evalset decomposition (advisory; own server) ----
        if args.drill_eval_every and (k + 1) % args.drill_eval_every == 0:
            _drill_eval_phase(args, state, k, it_dir)

        # ---- mid-run paired read (informational; the terminal read decides) ----
        if (args.paired_read and args.paired_every and (k + 1) % args.paired_every == 0
                and k + 1 < args.iterations):
            if wall_reached():
                # an interim read here would carry the loop hours over its
                # budget — the closing read follows at once instead
                print(f"[selfplay] iteration {k}: wall budget reached ({wall_used() / 3600:.2f} h) — "
                      f"skipping the interim paired read; the closing read follows {_stamp()}")
            else:
                rec = _paired_read(args, state, state_path, out, state["ckpt"], f"iter{k:03d}")
                _notify(f"anvil {args.name}: paired read iter {k} {rec['verdict']}",
                        f"dwr {rec['mean']} +/- {rec['se']} (n {rec['n']}; context {rec['context_mean']})")

    print(f"[selfplay] loop complete: {state['iteration']} iterations, final ckpt {state['ckpt']}")
    # ---- terminal paired read: the final ckpt under the serve regime vs
    # itself advisory — the PRIMARY read (ADR-0094 Fork 4); the day-zero
    # record beside it is the run's own baseline ----
    paired_txt = ""
    if args.paired_read and state["iteration"] > 0:
        rec = _paired_read(args, state, state_path, out, state["ckpt"], "final")
        dz = state.get("paired_dayzero") or {}
        paired_txt = (f"; paired read {rec['verdict']}: dwr {rec['mean']} +/- {rec['se']} "
                      f"(n {rec['n']}; day zero {dz.get('mean')} +/- {dz.get('se')})")
    # ---- run-end battery: full curves + holding trajectory + behavioral
    # delta (init vs final). The anomaly lines ride the COMPLETE notify so
    # the report gets read by default (run-analysis-protocol rule 2) ----
    from anvil.evals import battery

    end_an = battery.emit(battery.run_end, out) or []
    an_txt = "; ".join(end_an) if end_an else "none"
    _notify(
        f"anvil {args.name}: COMPLETE",
        f"{state['iteration']} iterations, final ckpt {state['ckpt']}{paired_txt}; "
        f"battery anomalies: {an_txt} (report {out / 'analysis' / 'analysis.md'})",
    )
    _watch_unregister(args.name)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise  # guard halts notify at the halt site
    except Exception as e:  # noqa: BLE001
        name = next((sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--name"), "?")
        _notify(f"anvil {name}: DRIVER CRASHED", repr(e))
        raise
