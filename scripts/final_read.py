"""2,000-game Ante-corrected winrate read (the run-3/run-5 closeout
protocol, formalized): per seat assignment, 1,000 games (200 pairs x 5)
against the heuristic at argmax serve under -reask, then ingest + Ante
certify (full-vis critic) per run, then arms_report --ante.

Usage:
  uv run python scripts/final_read.py \
      --ckpt data/training/d6-run6/iter-019/train/last.pt \
      --name run6-final --port 50065
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from anvil.training.notify import notify, watch_register, watch_unregister
from anvil.training.selfplay import (
    RUNS_DIR,
    _new_run_dir,
    _run,
    _start_server,
    _stop_server,
    batches_short,
    fleet_bridge,
    fleet_size,
    launch_queue,
    quarantine_unfinished,
    queue_id,
    unfinished_invocations,
    yield_voids,
)

CRITIC = "data/training/d4-critic-fullvis/last.pt"
TRAJ_DIR = Path("data/trajectories")


def _seat_forge_args(a, seat: int) -> str:
    """The forge args for one seat run: --forge-args, the control arm's
    -searchseats, and the --seat-forge-args template for this seat."""
    parts = [a.forge_args or ""]
    if a.heuristic_control:
        parts.append(f"-searchseats {seat}")
    if a.seat_forge_args:
        parts.append(a.seat_forge_args.format(seat=seat, other=1 - seat))
    return " ".join(p for p in parts if p).strip()


def _sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _server_abilities(server_args: str | None) -> str | None:
    """The ability table a server argument string names (`--abilities X` or `--abilities=X`)."""
    words = (server_args or "").split()
    for k, w in enumerate(words):
        if w == "--abilities" and k + 1 < len(words):
            return words[k + 1]
        if w.startswith("--abilities="):
            return w.split("=", 1)[1]
    return None


def read_identity(a, members: list, sched_flags: list[str] | None) -> dict:
    """What a resumable read's games depend on (--resume): the arguments, the content of the checkpoint, the
    jar, the pairs file and the ability table, each seat arm's harness flags as launched, the serving
    arguments and the worker environment. Two launches resume one another only when it is equal."""
    abil = _server_abilities(a.server_args)
    stem = Path(abil) if abil else None
    return {
        # the port is in it: a resumed queue's workers dial the bridge its run.json names
        "args": {k: v for k, v in vars(a).items() if k not in ("quiet", "resume")},
        "ckpt_sha256": _sha256(a.ckpt), "jar_sha256": _sha256(a.jar), "pairs_sha256": _sha256(a.pairs_file),
        "abilities": abil,
        "abilities_sha256": ({f.name: _sha256(f) for f in sorted(stem.parent.glob(stem.name + "*")) if f.is_file()}
                             if stem else {}),
        "members": [[purpose, argv] for purpose, argv, _ in members],
        "serving": {"sched_flags": sched_flags or [], "servers": fleet_size(a), "bridge": fleet_bridge(a),
                    "sample": False},
        "env": {"ANVIL_EXTRA_JVM_OPTS": os.environ.get("ANVIL_EXTRA_JVM_OPTS", "")},
    }


def _write_atomic(path: Path, obj: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1) + "\n")
    os.replace(tmp, path)


def identity_runs(record: dict, ident: dict) -> list[Path] | None:
    """The two seat arms an identity record binds to its identity, or None when the record names another read
    or a queue that was never created. A queue that exists under the same identity must be the one the record
    names, member for member, and its runs must carry the identity's flags and hashes; anything else refuses."""
    if record.get("identity") != ident:
        return None
    gid = record.get("queue")
    rec_path = RUNS_DIR / "queues" / f"{gid}.queue.json"
    if not gid or not rec_path.exists():
        return None  # the launch died before its queue: nothing of it to resume
    names = json.loads(rec_path.read_text())["runs"]
    if not isinstance(names, list):
        raise SystemExit(f"[final_read] queue {gid}'s record names no runs")
    purposes = [m[0] for m in ident["members"]]
    if len(names) != len(purposes):
        raise SystemExit(f"[final_read] queue {gid} holds {names}, not one run per seat arm {purposes}")
    dirs = []
    for name, (purpose, argv) in zip(names, ident["members"], strict=True):
        rd = RUNS_DIR / name
        m = json.loads((rd / "run.json").read_text())

        def flag(k: str) -> str:
            return argv[argv.index(k) + 1]

        want = {"purpose": purpose, "queue_group": gid, "games": int(flag("--games")),
                "games_per_pair": int(flag("--games-per-pair")), "seed_base": int(flag("--seed-base")),
                "start_index": 0, "jar_sha256": ident["jar_sha256"], "pairs_sha256": ident["pairs_sha256"],
                "pairs_copy_sha256": ident["pairs_sha256"], "bridge": flag("--bridge"),
                "format": flag("--format"), "pool_version": flag("--pool-version"),
                "bridge_seats": flag("--bridge-seats"), "labels": "--labels" in argv, "reask": "--reask" in argv,
                "census": "--census" in argv, "obs": "--obs" in argv, "yield_gpu": "--no-yield-gpu" not in argv,
                "forge_args": next((x.split("=", 1)[1].split() for x in argv if x.startswith("--forge-args=")), None)}
        copy = rd / "pairs.txt"  # the harness plays from its own copy of the pairs file
        got = {"purpose": m.get("purpose"), "queue_group": (m.get("queue") or {}).get("group"),
               "games": m.get("games"), "games_per_pair": m.get("games_per_pair"), "seed_base": m.get("seed_base"),
               "start_index": m.get("start_index", 0), "jar_sha256": m.get("jar_sha256"),
               "pairs_sha256": m.get("pairs_sha256"), "pairs_copy_sha256": _sha256(copy) if copy.exists() else None,
               "bridge": m.get("bridge"), "format": m.get("format"), "pool_version": m.get("pool_version"),
               "bridge_seats": None if m.get("bridge_seats") is None else str(m["bridge_seats"]),
               "labels": bool(m.get("labels")), "reask": bool(m.get("reask")), "census": bool(m.get("census")),
               "obs": bool(m.get("obs")), "yield_gpu": bool(m.get("yield_gpu")),
               "forge_args": m.get("forge_args")}
        if want["yield_gpu"] and "grpc:" not in want["bridge"]:
            want["yield_gpu"] = False  # the harness yields on grpc runs only
        if got != want:
            diff = sorted(k for k in want if got[k] != want[k])
            raise SystemExit(f"[final_read] {name} is not the read its identity names ({', '.join(diff)} differ)")
        dirs.append(rd)
    return dirs


def merged_complete(rd: Path) -> bool:
    """A run's merged games.jsonl holds every index of its range once, the skipped ones aside. A torn file (a
    kill mid-merge: a last line without its newline, or one that does not parse) is not complete."""
    m = json.loads((rd / "run.json").read_text())
    path = rd / "games.jsonl"
    if not path.exists():
        return False
    seen: list[int] = []
    with open(path, "rb") as fh:
        for line in fh:
            if not line.strip():
                continue
            if not line.endswith(b"\n"):
                return False
            try:
                seen.append(int(json.loads(line)["i"]))
            except (json.JSONDecodeError, KeyError, TypeError, ValueError):
                return False
    skips = set(json.loads((rd / "skips.json").read_text())["indices"]) if (rd / "skips.json").exists() else set()
    start = m.get("start_index", 0)
    want = set(range(start, start + m["games"])) - skips
    return len(seen) == len(set(seen)) and set(seen) == want


def _stopped(dirs: list[Path]) -> bool:
    return any((d / "STOP").exists() for d in dirs)


def _ancestors() -> set[int]:
    """This process and every process above it (a wrapper's argv may name the run)."""
    out, pid = set(), os.getpid()
    while pid > 1 and pid not in out:
        out.add(pid)
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return out


def live_writers(dirs: list[Path], gid: str) -> list[str]:
    """The processes still writing a queue: any python or java process whose command line names its queue or
    one of its runs (the harness, its workers, a resume), and any server still listening on a port the runs' bridge names. A
    supervisor that died alone leaves these alive; recovering under them would mix two writers' files."""
    import socket

    needles = [gid.encode()] + [d.name.encode() for d in dirs]
    mine = _ancestors()
    found = []
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit() or int(proc.name) in mine:
            continue
        try:
            cmd = (proc / "cmdline").read_bytes()
        except OSError:
            continue
        exe = os.path.basename(cmd.split(b"\0", 1)[0]).decode(errors="replace")
        # writers are the harness, its java workers and the model servers: a shell, an editor or a tail that
        # names a run reads it and writes nothing
        if (exe.startswith("python") or exe == "java") and any(n in cmd for n in needles):
            text = cmd.replace(b"\0", b" ").decode(errors="replace")
            found.append(f"pid {proc.name}: {text[:160]}")
    ports = set()
    for d in dirs:
        bridge = json.loads((d / "run.json").read_text()).get("bridge") or ""
        ports |= {int(x.rsplit(":", 1)[1]) for x in bridge.split(",") if x.startswith("grpc:") and ":" in x[5:]}
    for port in sorted(ports):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            sk.settimeout(0.5)
            if sk.connect_ex(("127.0.0.1", port)) == 0:
                found.append(f"a server listening on port {port}")
    return found


def _bail(name: str, code: int, msg: str) -> None:
    print(msg, file=sys.stderr if code != 3 else sys.stdout)
    watch_unregister(f"{name}-read")
    raise SystemExit(code)


def main() -> None:
    # Detached stdout to a redirected log is BLOCK-buffered, so a log-tail
    # watcher sees nothing until exit; line buffering, as in the loop driver.
    sys.stdout.reconfigure(line_buffering=True)

    ap = argparse.ArgumentParser(description="2,000-game corrected read")
    ap.add_argument("--ckpt", required=True)
    ap.add_argument("--name", required=True, help="report prefix, e.g. run6-final")
    ap.add_argument("--games", type=int, default=1000, help="games per seat arm")
    ap.add_argument("--games-per-pair", type=int, default=5)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument(
        "--chunk",
        type=int,
        default=None,
        help="games per worker chunk; default = ceil(games / (4 * workers)) — four rounds of refill per worker so the "
        "straggler tail is a game, not a chunk (at one round an arm waits ~20 min on its last chunk)",
    )
    ap.add_argument("--port", type=int, default=50065)
    ap.add_argument(
        "--servers", type=int, default=0,
        help="model servers on consecutive ports from --port (0 = ceil(workers / 12))",
    )
    ap.add_argument("--pairs-file", default="data/runs/d5arm-d0-s0-20260714-143546/pairs.txt")
    ap.add_argument("--seed-base", type=int, default=20260710)
    ap.add_argument("--critic", default=CRITIC)
    ap.add_argument(
        "--pool-version",
        default=None,
        help="pool manifest version to stamp on the runs. Default "
        "resolves the same manifest the harness would use "
        "(the data/pool/CURRENT pin, never the newest "
        "mtime) — ingest "
        "warns 'provenance is incomplete' without it.",
    )
    ap.add_argument(
        "--forge-args",
        default=None,
        help="extra AnvilRun flags for every worker (the search "
        "directive as the behavior policy, e.g. '-search -searchrate 1 "
        "-searchact 0.05 -searchtemp 0.025'); recorded in each arm's run.json",
    )
    ap.add_argument(
        "--labels", action="store_true", help="per-worker labels.jsonl (the ev:search rows)"
    )
    ap.add_argument("--jar", default=None, help="run this jar (a snapshot copy) instead of target/'s newest")
    ap.add_argument(
        "--heap",
        default=None,
        help="worker JVM heap, e.g. 4g (the harness's --heap, default 2g): a read whose copies roll out deep "
        "(a rollout leaf, a Monte Carlo seat) can exhaust 2g; size workers x heap against the box's memory",
    )
    ap.add_argument(
        "--server-tags",
        default=None,
        help="ADR-0105: the server's announced tag list (csv) — an arm that withholds "
        "the surface tags reads the same ckpt with the heuristic answering the surfaces",
    )
    ap.add_argument(
        "--server-args",
        default=None,
        help="ADR-0105: extra model-server flags for the arm server "
        "(e.g. '--pay-bar 0.2'); recorded in the arm server's log line",
    )
    ap.add_argument(
        "--heuristic-control",
        action="store_true",
        help="control arms (ADR-0104 item 5): NO seat bridged (the "
        "heuristic mirror; --bridge-seats 2) and '-searchseats <seat>' appended "
        "to the forge args per seat run, so the searched heuristic seat sits "
        "where the bridged seat sits in the network arms; the server still "
        "serves the leaf values",
    )
    ap.add_argument(
        "--seat-forge-args",
        default=None,
        help="extra forge args per seat run (the baseline reads), '{seat}' = the run's test "
        "seat and '{other}' = the opposing seat (e.g. '-randomseats {other}' for the model vs "
        "random, '-aisim full -aisimseats {seat}' under --heuristic-control)",
    )
    ap.add_argument(
        "--format",
        default="Commander",
        help="Forge GameType for the arms (the harness's --format; Constructed for a 60-card pool)",
    )
    ap.add_argument(
        "--pool-format",
        choices=["dc", "pauper"],
        default="dc",
        help="pool slot whose CURRENT pin supplies --pool-version when it is omitted "
        "(dc = the Commander pool, pauper = the Constructed slot)",
    )
    ap.add_argument(
        "--skip-ante",
        action="store_true",
        help="generation + arms report only (no ingest / Ante certify) — the "
        "day-zero paired diffs need the raw arms, not the corrected number",
    )
    ap.add_argument(
        "--cells",
        action="store_true",
        help="one harness launch per seat arm, a drain each (the pre-Build-2 read; the paired cell's "
        "reference). Default: both seat arms through one queue (the harness's launch-group); the games "
        "are the same either way",
    )
    ap.add_argument(
        "--quiet",
        action="store_true",
        help="no completion notification (a smoke); a FAILED read still notifies",
    )
    ap.add_argument(
        "--no-yield-gpu",
        dest="yield_gpu",
        action="store_false",
        help="the harness does not yield to a foreign GPU job (its yield guard voids games a yield slowed into "
        "the game clock; a generation whose games are training data plays through instead)",
    )
    ap.add_argument(
        "--resume",
        action="store_true",
        help="resume at the game. The read's identity (read_identity: its arguments, the content hashes of the "
        "checkpoint, jar, pairs file and ability table, the harness flags, the serving arguments and "
        "ANVIL_EXTRA_JVM_OPTS) is bound to the queue it launched, in data/runs/<name>-read.identity.json, "
        "written atomically before the queue. A launch with the same identity resumes that queue and no "
        "other: every invocation that started a game it did not finish is moved out of the run whole "
        "(selfplay.quarantine_unfinished) and the harness plays its games again; complete arms are reused. "
        "Any other identity starts afresh. A read stopped with games to play (a STOP) exits 3 with no "
        "report. Needs --jar and --skip-ante; not with --cells",
    )
    a = ap.parse_args()
    if a.chunk is None:
        a.chunk = max(1, -(-a.games // (4 * a.workers)))
    if a.resume and (a.cells or not a.skip_ante or not a.jar):
        # a resumed ingest or certify is not idempotent, and an unnamed jar has no content to bind
        ap.error("--resume resumes one queue of a generation-only read: it needs --skip-ante and --jar, "
                 "and not --cells")
    # Self-registration with the standing watcher: the read reports its OWN
    # pid (a pgrep'd pid can be the caller's own wrapper shell, and a waiter
    # on it waits on itself forever). Crash without unregister
    # -> the watcher fires GONE.
    watch_register(f"{a.name}-read", RUNS_DIR, stall_min=45)

    if a.pool_version is None:
        from anvil.bridge.harness.pairs import latest_pool_manifest

        a.pool_version = latest_pool_manifest(a.pool_format)["pool_version"]
    print(f"[final_read] pool version {a.pool_version}")

    # ---- generation: both seat assignments under one argmax server ----
    arm_dirs: list[Path] = []
    members = []
    for seat in (0, 1):
        purpose = f"{a.name}arm-s{seat}"
        members.append((purpose, [
            "--pairs-file",
            a.pairs_file,
            "--format",
            a.format,
            "--games",
            str(a.games),
            "--games-per-pair",
            str(a.games_per_pair),
            "--workers",
            str(a.workers),
            "--chunk",
            str(a.chunk),
            "--bridge",
            fleet_bridge(a),
            "--census",
            "--obs",
            "--purpose",
            purpose,
            "--seed-base",
            str(a.seed_base),
            "--pool-version",
            a.pool_version,
            "--bridge-seats",
            "2" if a.heuristic_control else str(seat),
            "--reask",
            *(
                # the = form: a value starting with '-' (e.g. -payrescue) is
                # otherwise read by the harness's parser as a flag
                [f"--forge-args={fargs}"]
                if (fargs := _seat_forge_args(a, seat))
                else []
            ),
            *(["--labels"] if a.labels else []),
            *([] if a.yield_gpu else ["--no-yield-gpu"]),
            *(["--jar", a.jar] if a.jar else []),
            *(["--heap", a.heap] if a.heap else []),
        ], None))
    sched_flags = ((["--tags", a.server_tags] if a.server_tags else [])
                   + (a.server_args.split() if a.server_args else [])) or None

    # ---- resume (--resume): the queue this read's identity launched, and no other ----
    earlier: list[Path] | None = None
    gid = queue_id(f"{a.name}-q")
    if a.resume:
        ident = read_identity(a, members, sched_flags)
        ident_path = RUNS_DIR / f"{a.name}-read.identity.json"
        record = json.loads(ident_path.read_text()) if ident_path.exists() else {}
        earlier = identity_runs(record, ident)
        if earlier is None:
            # a fresh read: its identity names its queue before the queue exists
            _write_atomic(ident_path, {"identity": ident, "queue": gid})
        else:
            print(f"[final_read] the read's queue {record['queue']}: {', '.join(d.name for d in earlier)}")
            # no recovery under a live writer of the queue (a supervisor that died alone leaves its harness,
            # workers and servers running), and none across a GPU-yield void (its ledger names a game by index
            # alone, so an attempt's void could land on its replay)
            if alive := live_writers(earlier, record["queue"]):
                _bail(a.name, 1, f"[final_read] an earlier writer of queue {record['queue']} is alive: "
                      + "; ".join(alive) + ". Stop it (`anvil.runs stop`, or kill it), then launch again")
            if voided := {d.name: v for d in earlier if (v := yield_voids(d))}:
                _bail(a.name, 1, f"[final_read] GPU-yield voids in {voided}: the arms need reconciling by hand "
                      "before they are resumed or read")
            if not _stopped(earlier):
                moved = quarantine_unfinished(earlier)
                if moved["invocations"]:
                    print(f"[final_read] moved {moved['invocations']} unfinished invocations out of the arms "
                          f"({moved['games_unfinished']} games they left unfinished); their games play again")
            for rd in earlier:
                if not batches_short([rd]) and not unfinished_invocations(rd) and not merged_complete(rd):
                    # the last launch stopped after the games and before the harness merged them
                    _run([sys.executable, "-m", "anvil.bridge.harness", "summarize", str(rd)])

    def _settled(dirs: list[Path]) -> bool:
        return not batches_short(dirs) and not any(unfinished_invocations(d) for d in dirs) \
            and all(merged_complete(d) for d in dirs)

    if earlier is not None and _settled(earlier):
        print(f"[final_read] the arms are complete: {', '.join(d.name for d in earlier)}")
        arm_dirs = earlier
    elif earlier is not None and _stopped(earlier):
        print(f"[final_read] a STOP stands in {', '.join(d.name for d in earlier if (d / 'STOP').exists())}: "
              "remove it (or `anvil.runs relaunch`) to resume")
        watch_unregister(f"{a.name}-read")
        raise SystemExit(3)
    else:
        log = RUNS_DIR / f"{a.name}-arm-server.log"
        segs = sorted(RUNS_DIR.glob(f"{a.name}-arm-server.seg*.log"))
        if earlier is None and (segs or log.exists()):
            # a fresh read: the server logs of an earlier read under this name are not its own
            stale = RUNS_DIR / f"{a.name}-arm-server.stale-{time.strftime('%Y%m%d-%H%M%S')}"
            stale.mkdir()
            for f in [*segs, *([log] if log.exists() else [])]:
                f.replace(stale / f.name)
            print(f"[final_read] moved an earlier read's server logs to {stale.name}")
        elif earlier is not None and log.exists() and \
                log.read_text(errors="replace").count("[server] model ") >= fleet_size(a):
            # the stopped segment's server log is kept beside the new one; a log whose server never served
            # (a failed start) is not a segment, and the new server overwrites it
            log.replace(log.with_name(f"{a.name}-arm-server.seg{len(segs):02d}.log"))
        server = _start_server(a.ckpt, a.port, log, sample=False, sched_flags=sched_flags, servers=fleet_size(a))
        print(f"[final_read] {fleet_size(a)} server(s) for {a.workers} workers: {fleet_bridge(a)}")
        try:
            if earlier is not None:
                _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(earlier[0])])
                arm_dirs = earlier
            elif a.cells:
                for purpose, argv, _ in members:
                    before = set(glob.glob(str(RUNS_DIR / f"{purpose}-*")))
                    _run([sys.executable, "-m", "anvil.bridge.harness", "launch", *argv])
                    arm_dirs.append(_new_run_dir(purpose, before))
            else:
                # one queue across the seat arms (M13 Build 2): one drain for the read
                arm_dirs = launch_queue(f"{a.name}-q", a.workers, members, gid=gid)
            # a worker that died mid-game left an invocation with an unfinished game (the harness played the
            # game again elsewhere): move it out whole and play its games again, so that each game is read
            # from one invocation that finished it. Not under a STOP: a resume would clear the STOP.
            for _ in range(3 if a.resume else 0):
                if _stopped(arm_dirs) or batches_short(arm_dirs):
                    break
                moved = quarantine_unfinished(arm_dirs)
                if not moved["invocations"]:
                    break
                print(f"[final_read] moved {moved['invocations']} unfinished invocations out of the arms; "
                      "playing their games again")
                _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(arm_dirs[0])])
        finally:
            _stop_server(server)
    if a.resume and (voided := {d.name: v for d in arm_dirs if (v := yield_voids(d))}):
        _bail(a.name, 1, f"[final_read] GPU-yield voids in {voided}: the arms need reconciling by hand before they "
              "are read (a generation runs with --no-yield-gpu)")
    if a.resume and not _settled(arm_dirs):
        # a STOP reached the harness: no report on short arms; the same command resumes the read
        short = batches_short(arm_dirs)
        print("[final_read] stopped with games to play (" + ", ".join(f"{n} {d}/{g}" for n, d, g in short)
              + "); launch the same command again to resume" if short else
              "[final_read] stopped with an unfinished invocation or an unmerged arm; launch the same command "
              "again to settle it")
        watch_unregister(f"{a.name}-read")
        raise SystemExit(3)

    # ---- ingest + certify per run (certify needs a trajectory store) ----
    ante_reports: list[str] = []
    for rd in ([] if a.skip_ante else arm_dirs):
        _run([sys.executable, "-m", "anvil.store", "ingest", str(rd)])
        store = TRAJ_DIR / rd.name
        if not store.exists():
            raise RuntimeError(f"ingest did not produce {store}")
        rep = RUNS_DIR / f"ante-{rd.name}.json"
        _run(
            [
                sys.executable,
                "-m",
                "anvil.ante.certify",
                "--store",
                str(store),
                "--ckpt",
                a.critic,
                "--out",
                str(rep),
                "--ledger-out",
                f"{rep}.ledger.jsonl",
            ]
        )
        ante_reports.append(str(rep))

    # ---- pooled report ----
    out = RUNS_DIR / f"{a.name}-arms-report.json"
    _run(
        [
            sys.executable,
            "scripts/arms_report.py",
            "--arm",
            f"{a.name}={','.join(map(str, arm_dirs))}",
            *(["--ante", f"{a.name}={','.join(ante_reports)}"] if ante_reports else []),
            "--out",
            str(out),
        ]
    )
    print(f"[final_read] report: {out}")
    # ---- standing analysis battery (run-analysis-protocol.md): eval read —
    # seed-half consistency, distributions, deck spread. Diagnostic only;
    # anomaly lines ride the notify so the report gets read by default ----
    from anvil.evals import battery

    an = (
        battery.emit(
            battery.eval_read,
            a.name,
            [str(d) for d in arm_dirs],
            str(out),
            RUNS_DIR / f"{a.name}-analysis",
        )
        or []
    )
    an_txt = "; ".join(an) if an else "none"
    if a.quiet:
        print(f"[final_read] read complete (quiet); battery anomalies: {an_txt}")
    else:
        notify(
            f"anvil {a.name}: read complete",
            f"{out}; battery anomalies: {an_txt}",
            tag="final_read",
        )
    watch_unregister(f"{a.name}-read")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        # argparse --help and clean sys.exit(0) raise SystemExit too; only a
        # NONZERO code is a failure. The first version caught BaseException
        # flat and pushed "read FAILED SystemExit: 0" from a --help call.
        # 3 is a --resume read stopped with games to play (a STOP), which notifies nothing: anvil.runs records
        # it as paused when `anvil.runs pause` asked for the stop, and as failed otherwise
        if e.code not in (0, None, 3):
            notify("anvil read FAILED", f"exit {e.code}", tag="final_read")
        raise
    except BaseException as e:  # noqa: BLE001 — a job that dies must SAY so
        notify("anvil read FAILED", f"{type(e).__name__}: {e}", tag="final_read")
        raise
