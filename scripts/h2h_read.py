"""The head-to-head read: checkpoint A against checkpoint B, network-alone.

Both seats are bridged and one argmax server answers them, routed by seat
(`anvil.bridge.server --seat-ckpt`). Each seat assignment runs the same
seeded games as the standard read (`final_read.py`): in arm s0 A sits at
seat 0 and B at seat 1, in arm s1 they swap. The report is A's score over
both arms, with the standard error taken over game indices so that the two
seatings of one seeded game count as one sample.

A draw scores one half for each side. A crashed game scores for neither and
is reported. The driver refuses a result whose server did not see asks from
both seats, or could not read the seat of any ask.

A stop (a STOP in a run dir, `anvil.runs pause`) ends the script without a
report, with exit `--pause-exit` (0 by default; the lookahead pilot passes 3,
so a pause is never read as a finished read).

Without `--resume`, a launch with the same arguments resumes the newest run
directories of its purposes (the read's older form). With `--resume` (the
lookahead pilot's) the read is bound to one queue, as `final_read.py --resume`
binds its own: its identity (every argument, the port included; both
checkpoints, the jar, the schedule and the ability table by content; each seat
arm's harness flags; each arm's serving flags and fleet; the JVM options) is
written with the queue's id in `data/runs/<name>-h2h.identity.json` before the
queue exists, and a later launch resumes that queue only under an equal
identity, every run of it checked against the identity's flags and hashes (the
search flags, labels and GPU yield among them). A different identity under the
same name is refused, and nothing of the earlier read is removed or replaced;
a launch that died before its queue is relaunched only when no run of its
queue exists and no writer of it lives. No recovery runs while an earlier
writer of the queue is alive, none across a GPU-yield void; an unfinished
invocation is moved out of its run whole and its games play again, and an arm
whose games finished before its merge is merged. Each server segment (one each
launch that starts the servers) is counted in the record before its servers
start, with each arm's finished games at its start and, once its servers
stopped (however the segment ended), at its end. The report is refused unless
the launch's identity still holds, its arms are the record's queue, and every
segment left its routing counts, each with every fleet child's
(`fleet_parts`) and none unrouted: a segment that routed asks routed both
seats, whether or not a game finished, and one that routed none is idle only
on its recorded end with no game finished. Each arm must hold every game of its range
once, with the seed its base gives and the decks its schedule names. The
report is written atomically, with an `identity` block: both checkpoints by
content, the schedule, the jar, the serving and its ability table, the seed
base and counts, the queue, its arms, each segment's routing and
`complete: true`.

Why it exists: every other read measures strength against the heuristic
alone; this one puts two checkpoints at the same table.

Usage:
  uv run python scripts/h2h_read.py \
      --a data/training/big-run/iter-405/train/last.pt \
      --b data/training/shakedown-alloc/iter-019/train/last.pt \
      --name h2h-405-start --games 1000 --seed-base 20261115 --jar <snapshot jar>
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import sys
from pathlib import Path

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
    resumable_runs,
)


def game_score(g: dict, a_seat: int) -> float | None:
    """A's score in one game record: 1 win, 0 loss, 0.5 draw; None = the
    game crashed or was voided by GPU yield (`yield_clock`) and scores for
    neither. With every seat bridged the winner string names the seat as
    `(n)`, one-based."""
    status = g.get("status", "")
    if status.startswith("crash") or status == "yield_clock":
        return None
    if status != "won":
        return 0.5
    winner = g.get("winner") or ""
    if f"({a_seat + 1})" in winner:
        return 1.0
    if f"({2 - a_seat})" in winner:
        return 0.0
    raise ValueError(f"game {g.get('i')}: winner {winner!r} names neither seat")


def score(arms: dict[int, list[dict]]) -> dict:
    """The report from {A's seat: game records}."""
    by_index: dict[int, list[float]] = {}
    per_seat: dict[int, dict] = {}
    tally = {"a_wins": 0, "b_wins": 0, "draws": 0, "crashes": 0, "yield_voided": 0}
    seat0_wins = decisive = 0
    for a_seat, games in sorted(arms.items()):
        got: list[float] = []
        for g in games:
            sc = game_score(g, a_seat)
            if sc is None:
                if g.get("status") == "yield_clock":
                    tally["yield_voided"] += 1
                else:
                    tally["crashes"] += 1
                continue
            tally["a_wins" if sc == 1.0 else "b_wins" if sc == 0.0 else "draws"] += 1
            if sc != 0.5:
                decisive += 1
                seat0_wins += int((sc == 1.0) == (a_seat == 0))
            got.append(sc)
            by_index.setdefault(g["i"], []).append(sc)
        per_seat[a_seat] = {"games": len(got), "a_score": sum(got) / max(len(got), 1)}
    means = [sum(v) / len(v) for v in by_index.values()]
    n = len(means)
    mean = sum(means) / max(n, 1)
    var = sum((m - mean) ** 2 for m in means) / max(n - 1, 1)
    se = math.sqrt(var / max(n, 1))
    return {
        **tally,
        "games_scored": sum(len(v) for v in by_index.values()),
        "indices": n,
        "a_score": mean,
        "se": se,
        "t_vs_half": (mean - 0.5) / se if se > 0 else 0.0,
        "a_score_by_a_seat": per_seat,
        "seat0_winrate_decisive": seat0_wins / max(decisive, 1),
    }


def check_routing(counts: dict, seat_b: int) -> None:
    """Refuse an arm whose server did not route both seats."""
    seen = {int(k): v for k, v in (counts.get("seat_requests") or {}).items()}
    if counts.get("seat_unrouted", 0):
        raise RuntimeError(f"{counts['seat_unrouted']} asks had no readable seat; the arm is not a head-to-head")
    if not seen.get(0) or not seen.get(1):
        raise RuntimeError(f"the server saw asks from seats {sorted(seen)} only; both seats must be bridged")
    if set(seen) - {0, 1}:
        raise RuntimeError(f"asks from unexpected seats {sorted(seen)}")
    if not any(k.startswith(f"seat{seat_b}_") for k in counts):
        raise RuntimeError(f"no counters from the seat-{seat_b} checkpoint: it answered nothing")


def merge_counts(parts: list[dict]) -> dict:
    """One server-counts record from a read's segments (a resumed read starts
    its servers again): numbers add, and so do the per-seat tallies."""
    out: dict = {}
    for part in parts:
        for k, v in part.items():
            if isinstance(v, dict):
                slot = out.setdefault(k, {})
                for kk, vv in v.items():
                    slot[kk] = slot.get(kk, 0) + vv if isinstance(vv, (int, float)) else vv
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = out.get(k, 0) + v
            else:
                out[k] = v
    return out


def segment_counts(counts: Path) -> list[Path]:
    """The counts files of an arm: its earlier segments, then the last one."""
    earlier = sorted(counts.parent.glob(counts.name.replace(".counts.json", ".counts.seg*.json")))
    return [*earlier, counts] if counts.exists() else earlier


def shelve_counts(counts: Path) -> None:
    """Before a resume starts the arm's servers again: keep the stopped
    segment's counts beside the file the new servers will write."""
    if counts.exists():
        n = len(segment_counts(counts)) - 1
        counts.replace(counts.parent / counts.name.replace(".counts.json", f".counts.seg{n:02d}.json"))


def _sha256(path: str | None) -> str | None:
    import hashlib

    if not path or not Path(path).is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def finished_games(dirs: "list[Path] | None") -> dict[str, int]:
    """Each seat arm's finished games, by A's seat: the games its worker invocations finished."""
    from anvil.training.selfplay import _games_done

    if not dirs:
        return {"0": 0, "1": 0}
    return {str(s): len(set().union(*_games_done(d).values())) for s, d in enumerate(dirs)}


def counts_files(name: str) -> dict[str, list[Path]]:
    """Each seat arm's routing counts, one file a server segment, in segment order."""
    return {str(s): segment_counts(RUNS_DIR / f"{name}-s{s}-server.counts.json") for s in (0, 1)}


def segment_problems(record: dict, parts: dict[str, list[dict]]) -> list[str]:
    """A queue-bound read's routing evidence against its identity record: one counts file a server segment for
    each seat arm. Every segment's counts must hold every fleet child's (a dead child's asks are unknown) and
    none unrouted. A segment that routed asks must have routed them from both seats, with counters from the B
    checkpoint, whether or not a game finished (a skipped game, or a worker lost before its game finished,
    routes asks and finishes none); a segment that routed none is idle only on explicit evidence, its end
    recorded with no game finished."""
    out = []
    n = int(record.get("segments") or 0)
    games = record.get("segment_games") or []
    if len(games) != n:
        out.append(f"the record names {n} server segments and the games of {len(games)}")
    for seat in ("0", "1"):
        b_seat = 1 - int(seat)
        got = parts.get(seat) or []
        if len(got) != n:
            out.append(f"arm s{seat}: {len(got)} routing counts for {n} server segments (a server killed without its "
                       "shutdown leaves none): the routing is unproven; reconcile by hand")
            continue
        for k, c in enumerate(got):
            seg = games[k] if k < len(games) else {}
            idle = "after" in seg and seg["after"].get(seat) == seg.get("before", {}).get(seat)
            req = c.get("seat_requests")
            if not isinstance(req, dict) or not isinstance(c.get("seat_unrouted"), int):
                out.append(f"arm s{seat} segment {k}: no routing counters")
                continue
            seen = {int(x): v for x, v in req.items()}
            if "servers" in c and c.get("fleet_parts") != c["servers"]:
                out.append(f"arm s{seat} segment {k}: counts of {c.get('fleet_parts')} of its {c['servers']} servers")
            elif c["seat_unrouted"] or set(seen) - {0, 1}:
                out.append(f"arm s{seat} segment {k}: asks unrouted or from seats {sorted(seen)}")
            elif not sum(seen.values()):
                if not idle:
                    out.append(f"arm s{seat} segment {k} routed no asks and is not recorded idle (its end "
                               + ("finished games)" if "after" in seg else "was never recorded)"))
            elif not (seen.get(0) and seen.get(1)):
                out.append(f"arm s{seat} segment {k} routed asks from seats {sorted(seen)} only")
            elif not any(x.startswith(f"seat{b_seat}_") for x in c):
                out.append(f"arm s{seat} segment {k}: no counters from the seat-{b_seat} checkpoint")
    return out


def h2h_identity(a, plan: list, n_srv: int) -> dict:
    """What a queue-bound head to head's games depend on (`--resume`): every argument but the pause's exit code,
    both checkpoints, the jar, the schedule and the ability table by content, each seat arm's purpose and
    harness flags, each arm's serving flags and fleet, and the workers' JVM options."""
    import os

    from final_read import _server_abilities

    abil = _server_abilities(a.server_args)
    stem = Path(abil) if abil else None
    return {
        "args": {k: v for k, v in vars(a).items() if k not in ("resume", "pause_exit")},
        "a_sha256": _sha256(a.a), "b_sha256": _sha256(a.b), "jar_sha256": _sha256(a.jar),
        "pairs_sha256": _sha256(a.pairs_file), "abilities": abil,
        "abilities_sha256": ({f.name: _sha256(str(f)) for f in sorted(stem.parent.glob(stem.name + "*")) if f.is_file()}
                             if stem else {}),
        "members": [[purpose, argv] for purpose, _, _, argv in plan],
        "serving": {"servers": n_srv, "sched_flags": [[f"--seat-ckpt {1 - s}={a.b}", f"--counts-out {c}"]
                                                     for s, (_, c, _, _) in enumerate(plan)]},
        "env": {"ANVIL_EXTRA_JVM_OPTS": os.environ.get("ANVIL_EXTRA_JVM_OPTS", "")},
    }


def h2h_identity_runs(record: dict, ident: dict) -> "list[Path] | None":
    """The two seat arms the record's queue holds under this identity, or None for another read or a queue that
    was never created. A queue that exists must hold one run a seat arm, each carrying the identity's flags and
    hashes; anything else refuses."""
    if record.get("identity") != ident:
        return None
    gid = record.get("queue")
    rec_path = RUNS_DIR / "queues" / f"{gid}.queue.json"
    if not gid or not rec_path.exists():
        return None
    names = json.loads(rec_path.read_text()).get("runs")
    purposes = [m[0] for m in ident["members"]]
    if not isinstance(names, list) or len(names) != len(purposes):
        raise SystemExit(f"[h2h] queue {gid} holds {names}, not one run per seat arm {purposes}")
    dirs = []
    for name, (purpose, argv) in zip(names, ident["members"], strict=True):
        rd = RUNS_DIR / name
        m = json.loads((rd / "run.json").read_text())

        def flag(k: str) -> str:
            return argv[argv.index(k) + 1]

        copy = rd / "pairs.txt"
        want = {"purpose": purpose, "queue": gid, "games": int(flag("--games")),
                "games_per_pair": int(flag("--games-per-pair")), "seed_base": int(flag("--seed-base")),
                "start_index": 0, "jar_sha256": ident["jar_sha256"], "pairs_sha256": ident["pairs_sha256"],
                "copy": ident["pairs_sha256"], "bridge": flag("--bridge"), "format": flag("--format"),
                "pool_version": flag("--pool-version"), "bridge_seats": None, "census": True, "obs": True, "reask": True,
                "labels": "--labels" in argv, "yield_gpu": "--no-yield-gpu" not in argv and "grpc:" in flag("--bridge"),
                "forge_args": next((x.split("=", 1)[1].split() for x in argv if x.startswith("--forge-args=")), None)}
        got = {"purpose": m.get("purpose"), "queue": (m.get("queue") or {}).get("group"), "games": m.get("games"),
               "games_per_pair": m.get("games_per_pair"), "seed_base": m.get("seed_base"),
               "start_index": m.get("start_index", 0), "jar_sha256": m.get("jar_sha256"),
               "pairs_sha256": m.get("pairs_sha256"), "copy": _sha256(str(copy)) if copy.exists() else None,
               "bridge": m.get("bridge"), "format": m.get("format"), "pool_version": m.get("pool_version"),
               "bridge_seats": m.get("bridge_seats"), "census": bool(m.get("census")), "obs": bool(m.get("obs")),
               "reask": bool(m.get("reask")), "labels": bool(m.get("labels")), "yield_gpu": bool(m.get("yield_gpu")),
               "forge_args": m.get("forge_args") or None}
        if got != want:
            raise SystemExit(f"[h2h] {name} is not the read its identity names "
                             f"({', '.join(sorted(k for k in want if got[k] != want[k]))} differ)")
        dirs.append(rd)
    return dirs


def _resume_queue(a, plan: list, n_srv: int) -> "tuple[dict[int, Path], dict[int, Path], int]":
    """`--resume`: the queue this read's identity launched, and no other (the module docstring). Returns the
    arms by A's seat, their counts files and the number of server segments; exits `--pause-exit` on a stop
    with games to play, and 1 under a live earlier writer or a GPU-yield void."""
    from final_read import _stopped, _write_atomic, live_writers, merged_complete

    from anvil.training.selfplay import (
        quarantine_unfinished,
        queue_id,
        unfinished_invocations,
        yield_voids,
    )

    ident = h2h_identity(a, plan, n_srv)
    ident_path = RUNS_DIR / f"{a.name}-h2h.identity.json"
    record: "dict | None" = json.loads(ident_path.read_text()) if ident_path.exists() else None
    counts = {s: c for s, (_, c, _, _) in enumerate(plan)}
    leftover = [f for c in counts.values() for f in segment_counts(c)]
    if record is not None and record.get("identity") != ident:
        diff = sorted(k for k in ident if (record.get("identity") or {}).get(k) != ident[k])
        raise SystemExit(f"[h2h] {ident_path.name} holds another read under the name {a.name} ({', '.join(diff)} "
                         "differ): give this read another --name, or move that read's record, queue and counts aside")
    earlier = h2h_identity_runs(record, ident) if record is not None else None
    if earlier is None:
        if record is None:
            if leftover:
                raise SystemExit(f"[h2h] counts of an earlier read under the name {a.name} stand with no identity "
                                 f"record ({', '.join(f.name for f in leftover)}): move them aside")
        else:
            # the launch died before its queue: no run of it may exist and no writer of it may live
            gid = record.get("queue") or ""
            runs = [d for d in RUNS_DIR.glob(f"{a.name}arm-s*") if (d / "run.json").exists()
                    and (json.loads((d / "run.json").read_text()).get("queue") or {}).get("group") == gid]
            if runs:
                raise SystemExit(f"[h2h] queue {gid} has runs ({', '.join(d.name for d in runs)}) and no queue "
                                 "record: reconcile by hand")
            if alive := live_writers([], gid):
                raise SystemExit(f"[h2h] a writer of queue {gid} is alive: " + "; ".join(alive))
            for f in leftover:  # counts of servers that served no queue of this read
                f.unlink()
        record = {"identity": ident, "queue": queue_id(f"{a.name}-q"), "segments": 0, "segment_games": []}
        _write_atomic(ident_path, record)
    else:
        assert record is not None
        print(f"[h2h] the read's queue {record['queue']}: {', '.join(d.name for d in earlier)}")
        if alive := live_writers(earlier, record["queue"]):
            raise SystemExit(f"[h2h] an earlier writer of queue {record['queue']} is alive: " + "; ".join(alive))
        if voided := {d.name: v for d in earlier if (v := yield_voids(d))}:
            raise SystemExit(f"[h2h] GPU-yield voids in {voided}: the arms need reconciling by hand")
        if not _stopped(earlier):
            moved = quarantine_unfinished(earlier)
            if moved["invocations"]:
                print(f"[h2h] moved {moved['invocations']} unfinished invocations out of the arms; their games play again")
        for rd in earlier:
            if not batches_short([rd]) and not unfinished_invocations(rd) and not merged_complete(rd):
                print(f"[h2h] merging {rd.name}")
                _run([sys.executable, "-m", "anvil.bridge.harness", "summarize", str(rd)])

    rec: dict = record

    def settled(dirs: list[Path]) -> bool:
        return not batches_short(dirs) and not any(unfinished_invocations(d) for d in dirs) \
            and all(merged_complete(d) for d in dirs)

    dirs = earlier
    if dirs is None or not settled(dirs):
        if dirs is not None and _stopped(dirs):
            print("[h2h] paused with games to play: a STOP stands in the arms; remove it (or `anvil.runs relaunch`)")
            raise SystemExit(a.pause_exit)
        if dirs is not None:
            for c in counts.values():
                shelve_counts(c)
        # the segment is counted before its servers start: one that leaves no counts is found at the report; its
        # finished games are recorded at its start and, once its servers stopped, at its end (an idle segment's
        # evidence)
        rec["segments"] = int(rec.get("segments") or 0) + 1
        rec.setdefault("segment_games", []).append({"before": finished_games(dirs)})
        _write_atomic(ident_path, rec)
        servers = []
        try:
            for _, _, start, _ in plan:
                servers.append(start())
            if dirs is not None:
                _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(dirs[0])])
            else:
                dirs = launch_queue(f"{a.name}-q", a.workers, [(p, argv, None) for p, _, _, argv in plan],
                                    gid=rec["queue"])
            for _ in range(3):
                if _stopped(dirs) or batches_short(dirs):
                    break
                moved = quarantine_unfinished(dirs)
                if not moved["invocations"]:
                    break
                print(f"[h2h] moved {moved['invocations']} unfinished invocations out of the arms; playing their games again")
                _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(dirs[0])])
        finally:
            for srv in servers:
                _stop_server(srv)
            # the segment's end is recorded however it ended (a harness error or an interrupt too), so an arm it
            # never touched stands idle on evidence; a first launch that failed after its queue was written finds
            # its arms through the queue. A failure here leaves the end unrecorded (unproven), never masks the
            # segment's own error
            try:
                cur = dirs if dirs is not None else h2h_identity_runs(rec, ident)
                rec["segment_games"][-1]["after"] = finished_games(cur)
                _write_atomic(ident_path, rec)
            except (Exception, SystemExit) as e:
                print(f"[h2h] the segment's end is not recorded ({e}); its routing will read unproven")
    assert dirs is not None  # a segment that raised has left; one that returned has its arms
    if voided := {d.name: v for d in dirs if (v := yield_voids(d))}:
        raise SystemExit(f"[h2h] GPU-yield voids in {voided}: the arms need reconciling by hand")
    if not settled(dirs):
        print("[h2h] paused with games to play, an unfinished invocation or an unmerged arm; launch the same command "
              "again to resume")
        raise SystemExit(a.pause_exit)
    return {0: dirs[0], 1: dirs[1]}, counts, int(rec["segments"])


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser(description="head-to-head read of two checkpoints, network-alone")
    ap.add_argument("--a", required=True, help="checkpoint A (the score is A's)")
    ap.add_argument("--b", required=True, help="checkpoint B")
    ap.add_argument("--name", required=True, help="report prefix, e.g. h2h-405-start")
    ap.add_argument("--games", type=int, default=1000, help="games per seat assignment")
    ap.add_argument("--games-per-pair", type=int, default=5)
    ap.add_argument("--workers", type=int, default=24)
    ap.add_argument("--chunk", type=int, default=None, help="default ceil(games / (4 * workers))")
    ap.add_argument("--port", type=int, default=50086)
    ap.add_argument("--servers", type=int, default=0, help="0 = ceil(workers / 12)")
    ap.add_argument("--pairs-file", default="data/runs/d5arm-d0-s0-20260714-143546/pairs.txt")
    ap.add_argument("--seed-base", type=int, required=True)
    ap.add_argument("--pool-version", default=None)
    ap.add_argument("--format", default="Commander")
    ap.add_argument("--jar", default=None, help="run this jar (a snapshot copy) instead of target/'s newest")
    ap.add_argument("--server-args", default=None, help="extra model-server flags for both checkpoints")
    ap.add_argument("--pause-exit", type=int, default=0, help="the exit code of a stop with games to play")
    ap.add_argument("--resume", action="store_true",
                    help="bind the read to its queue by identity and resume that queue alone (the module docstring)")
    ap.add_argument(
        "--cells", action="store_true",
        help="one seat arm at a time, each under its own server fleet on --port (the pre-Build-2 read). "
        "Default: both arms through one queue, each arm's fleet on its own ports (--port and the block "
        "after it), so twice the servers are up at once",
    )
    a = ap.parse_args()
    if a.resume and (a.cells or not a.jar):
        ap.error("--resume plays one queue (not --cells) on a named --jar, whose content is in the identity")
    if a.chunk is None:
        a.chunk = max(1, -(-a.games // (4 * a.workers)))
    if a.pool_version is None:
        from anvil.bridge.harness.pairs import latest_pool_manifest

        a.pool_version = latest_pool_manifest("dc")["pool_version"]

    arms: dict[int, list[dict]] = {}
    arm_dirs: dict[int, str] = {}
    n_srv = fleet_size(a)

    def _arm(a_seat: int, port: int):
        """(purpose, counts file, server start thunk, launch flags) for the arm with A at `a_seat`."""
        b_seat = 1 - a_seat
        counts = RUNS_DIR / f"{a.name}-s{a_seat}-server.counts.json"
        purpose = f"{a.name}arm-s{a_seat}"

        def start():
            return _start_server(
                a.a, port, RUNS_DIR / f"{a.name}-s{a_seat}-server.log", sample=False,
                sched_flags=["--seat-ckpt", f"{b_seat}={a.b}", "--counts-out", str(counts)]
                + (a.server_args.split() if a.server_args else []),
                servers=n_srv,
            )

        argv = [
            "--pairs-file", a.pairs_file, "--format", a.format,
            "--games", str(a.games), "--games-per-pair", str(a.games_per_pair),
            "--workers", str(a.workers), "--chunk", str(a.chunk),
            "--bridge", fleet_bridge(a, port=port), "--census", "--obs",
            "--purpose", purpose, "--seed-base", str(a.seed_base),
            "--pool-version", a.pool_version, "--reask",
            *(["--jar", a.jar] if a.jar else []),
        ]
        return purpose, counts, start, argv

    # What the earlier launch of this name played. A relaunch resumes its run
    # dirs only when it asks for the same read; anything else starts afresh.
    ident = {
        "a": a.a, "b": a.b, "games": a.games, "games_per_pair": a.games_per_pair, "seed_base": a.seed_base,
        "pairs_file": a.pairs_file, "format": a.format, "pool_version": a.pool_version, "jar": a.jar,
        "server_args": a.server_args, "cells": a.cells,
    }
    ident_path = RUNS_DIR / f"{a.name}-h2h.args.json"
    same_read = ident_path.exists() and json.loads(ident_path.read_text()) == ident

    def _earlier(purposes: list[str]) -> "list[Path] | None":
        return resumable_runs([(p, a.games, 0, a.seed_base) for p in purposes], stores=False) if same_read else None

    def _fresh(counts_files: list[Path]) -> None:
        for c in counts_files:
            for f in segment_counts(c):
                f.unlink()
        ident_path.write_text(json.dumps(ident, indent=1) + "\n")

    got: dict[int, Path] = {}
    all_counts: dict[int, Path] = {}
    segments = None
    resume_plan: list = []
    if a.resume:
        resume_plan = [_arm(a_seat, a.port + a_seat * n_srv) for a_seat in (0, 1)]
        got, all_counts, segments = _resume_queue(a, resume_plan, n_srv)
    elif a.cells:
        arms_plan = [_arm(a_seat, a.port) for a_seat in (0, 1)]
        # each arm is its own run here, so each resumes (or not) alone
        earlier = [_earlier([p]) for p, _, _, _ in arms_plan]
        if not any(earlier):
            _fresh([c for _, c, _, _ in arms_plan])
        for a_seat, (purpose, counts, start, argv) in zip((0, 1), arms_plan):
            all_counts[a_seat] = counts
            rd = earlier[a_seat][0] if earlier[a_seat] else None
            if rd is not None and not batches_short([rd]):
                got[a_seat] = rd
                continue
            before = set(glob.glob(str(RUNS_DIR / f"{purpose}-*")))
            if rd is not None:
                shelve_counts(counts)
                print(f"[h2h] arm s{a_seat}: resuming {rd.name} at the game")
            server = start()
            try:
                if rd is not None:
                    _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(rd)])
                else:
                    _run([sys.executable, "-m", "anvil.bridge.harness", "launch", *argv])
            finally:
                _stop_server(server)
            got[a_seat] = rd if rd is not None else _new_run_dir(purpose, before)
            if batches_short([got[a_seat]]):
                break  # stopped: the second arm waits for the relaunch
    else:
        # one queue across the seat arms (M13 Build 2). The seat routing is the
        # server's, so each arm keeps its own fleet, on its own block of ports.
        plan = [_arm(a_seat, a.port + a_seat * n_srv) for a_seat in (0, 1)]
        dirs = _earlier([p for p, _, _, _ in plan])
        if dirs is None:
            _fresh([c for _, c, _, _ in plan])
        if dirs is None or batches_short(dirs):
            if dirs is not None:
                for _, counts, _, _ in plan:
                    shelve_counts(counts)
                print(f"[h2h] resuming {', '.join(d.name for d in dirs)} at the game")
            servers = []
            try:
                for _, _, start, _ in plan:
                    servers.append(start())
                if dirs is not None:
                    _run([sys.executable, "-m", "anvil.bridge.harness", "resume", str(dirs[0])])
                else:
                    dirs = launch_queue(f"{a.name}-q", a.workers, [(p, argv, None) for p, _, _, argv in plan])
            finally:
                for srv in servers:
                    _stop_server(srv)
        for a_seat, rd in zip((0, 1), dirs):
            got[a_seat] = rd
            all_counts[a_seat] = plan[a_seat][1]

    from final_read import merged_complete

    short = batches_short(list(got.values())) if not a.resume else []
    if not short and len(got) == 2:
        for rd in got.values():
            if not merged_complete(rd):
                # the games finished and the launch stopped before the harness merged them
                print(f"[h2h] merging {rd.name}")
                _run([sys.executable, "-m", "anvil.bridge.harness", "summarize", str(rd)])
    if short or len(got) < 2 or not all(merged_complete(rd) for rd in got.values()):
        # a STOP reached the harness: no report on short arms; the same command resumes the read
        print("[h2h] paused with games to play"
              + (f" ({', '.join(f'{n} {d}/{g}' for n, d, g in short)})" if short else "")
              + "; launch the same command again to resume")
        if a.pause_exit:
            raise SystemExit(a.pause_exit)
        return

    for a_seat in (0, 1):
        b_seat = 1 - a_seat
        rd = got[a_seat]
        manifest = json.loads((rd / "run.json").read_text())
        if manifest.get("bridge_seats") is not None:
            raise RuntimeError(f"{rd.name}: bridge_seats={manifest['bridge_seats']}; every seat must be bridged")
        parts = [json.loads(f.read_text()) for f in segment_counts(all_counts[a_seat])]
        if segments is None:
            check_routing(merge_counts(parts), b_seat)
        # which checkpoint sat where: the run manifest cannot say
        (rd / "h2h-seats.json").write_text(json.dumps({str(a_seat): a.a, str(b_seat): a.b}, indent=1) + "\n")
        arms[a_seat] = [json.loads(line) for line in (rd / "games.jsonl").read_text().splitlines()]
        arm_dirs[a_seat] = str(rd)
        print(f"[h2h] arm s{a_seat} done: {rd.name}")

    jars = {json.loads((rd / "run.json").read_text()).get("jar_sha256") for rd in got.values()}
    identity = {"a": a.a, "b": a.b, "a_sha256": _sha256(a.a), "b_sha256": _sha256(a.b), "seed_base": a.seed_base,
                "games_per_seat": a.games, "games_per_pair": a.games_per_pair, "pairs_file": a.pairs_file,
                "pairs_sha256": _sha256(a.pairs_file), "jar_sha256": jars.pop() if len(jars) == 1 else None,
                "server_args": a.server_args, "arm_dirs": arm_dirs, "complete": True}
    if a.resume:
        # what the queue-bound read establishes, and only it: the record's identity and queue, every segment's
        # routing, the ability table by content, each arm on its scheduled games
        from final_read import _server_abilities
        from paired_arms import run_games

        record = json.loads((RUNS_DIR / f"{a.name}-h2h.identity.json").read_text())
        # the launch's identity as it is now (both checkpoints, the jar, the schedule, the ability table), its
        # queue's arms, and every segment's routing against the record
        if record.get("identity") != h2h_identity(a, resume_plan, n_srv):
            raise RuntimeError("the read's checkpoints, jar, schedule or ability table changed since its launch")
        if h2h_identity_runs(record, record["identity"]) != [got[0], got[1]]:
            raise RuntimeError("the arms are not the record's queue")
        files = counts_files(a.name)
        if bad := segment_problems(record, {s: [json.loads(f.read_text()) for f in fs] for s, fs in files.items()}):
            raise RuntimeError("the routing is unproven: " + "; ".join(bad))
        for rd in got.values():
            run_games(rd, json.loads((rd / "run.json").read_text()), schedule=True, strict=True)
        abil = _server_abilities(a.server_args)
        stem = Path(abil) if abil else None
        identity.update(
            name=a.name, queue=record["queue"], segments=segments, identity_sha256=_sha256(
                str(RUNS_DIR / f"{a.name}-h2h.identity.json")),
            abilities_sha256=({f.name: _sha256(str(f)) for f in sorted(stem.parent.glob(stem.name + "*")) if f.is_file()}
                              if stem else {}),
            counts_sha256={s: {f.name: _sha256(str(f)) for f in fs} for s, fs in files.items()},
            routing={s: [{k: c.get(k) for k in ("seat_requests", "seat_unrouted", "servers", "fleet_parts")}
                         for c in (json.loads(f.read_text()) for f in fs)] for s, fs in files.items()})
    else:
        identity["complete"] = False  # the older resume establishes no queue: it is not a bound read
    rep = {"a": a.a, "b": a.b, "seed_base": a.seed_base, "games_per_seat": a.games, "arm_dirs": arm_dirs,
           "identity": identity, **score(arms)}
    out = RUNS_DIR / f"{a.name}-h2h.json"
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(rep, indent=1) + "\n")
    tmp.replace(out)
    print(
        f"[h2h] A score {rep['a_score']:.4f} ± {rep['se']:.4f} (t {rep['t_vs_half']:+.2f} vs 0.5; "
        f"{rep['a_wins']} A wins / {rep['b_wins']} B wins / {rep['draws']} draws / {rep['crashes']} crashes; "
        f"seat-0 winrate {rep['seat0_winrate_decisive']:.3f})"
    )
    print(f"[h2h] report: {out}")


if __name__ == "__main__":
    main()
