"""v2's loop: play a batch of games, learn from them once, look at the new state, and again (contracts 4.3; `O-098`).

A **batch** is one turn of the loop. The current state plays it with its answers drawn: half of its games are self-play
and half are against the heuristic, a quarter from each seat, all three parts through one queue of workers. The trainer
then takes one pass over it, which writes the next state. A batch that a guard refuses leaves the state as it was: the
state it wrote goes to `rejected/`, and the next batch plays new games. Two refused in a row end the loop, since what
is wrong is then not one batch.

**What is done is read from the disk and from nothing else.** `ledger.jsonl` has a line for each closed batch, the
runs of a batch are named by its number, and a state is whole or not there. The same command therefore starts a loop
and goes on with one that died, at its game or at its fit. The settings are registered in `loop.json` at the first
start, and a later one that differs is refused. How long the loop goes on (`games`, `hours`) is no setting.

**Every game has a place in one stream of seeds:** batch `b` plays the games `(b - 1) * batch_games` and on, so no two
batches share a deal and a refused batch's deals are not played again.

**The ledger's line** says, for the state that played the batch: its score against the heuristic, how its value read
the games before it learned from them, against the heuristic and in self-play apart (`O-239`), and the share of its
answers the engine undid. For the state the batch made: how far its policy moved by the last quarter of the pass
(`kl`), and `gain`, what that move adds to a game's score to first order, on the games it had not yet learned from.
A look at the held-out slice (`watch`) says task by task where it agrees less with the teacher than the first state
did. The outcome is to move it away from the teacher, so the look is printed and stops nothing.

**The guards** (`refusals`) are on the policy's move in one batch and on its entropy against the first batches'. A
state's score against the heuristic that falls four of its errors under the mean of the batches before it ends the
loop, since the fault is then in a state already accepted. The share of answers undone is printed and stops nothing:
a play the engine refuses costs the seat nothing, and most are plays its listing should not have offered (`O-243`).
"""

from __future__ import annotations

import json
import math
import os
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from anvil.v2 import train

REPO = Path(__file__).resolve().parents[2]
# The harness's arguments that draw a batch's decks, as scripts/v2_pool.sh gives them to the other scripts.
POOLS = {"dc": ["--pool", "--pool-format", "dc"],
         "precon": ["--pool", "--pool-format", "precon", "--pool-decks", "train"]}
FIRST = 3                   # the accepted batches a guard's baseline is the median of


class Stop(Exception):
    """The loop ends here; the code is the process's own."""

    def __init__(self, code: int, why: str):
        super().__init__(why)
        self.code = code


@dataclass
class Settings:
    """What a loop is registered with."""

    name: str
    start: str                          # the network the run starts from
    read: str                           # its held-out read, which says what tasks the run may play
    seed_base: int
    recipe: list[str]                   # the trainer's recipe flags
    jar: str
    fork: str                           # the fork checkout the workers run in
    batch_games: int = 480
    workers: int = 16
    port: int = 50181
    salt: int = 1
    max_kl: float = 0.06
    watch_store: str = ""
    watch_games: int = 512
    watch_every: int = 1
    pool: str = "dc"                    # of `POOLS`

    def __post_init__(self) -> None:
        if self.batch_games % 4:
            raise ValueError("a batch is split in quarters")
        if self.pool not in POOLS:
            raise ValueError(f"no pool named {self.pool}: one of {list(POOLS)}")


@dataclass
class Paths:
    root: Path                          # data/training/<name>
    runs: Path                          # data/runs
    ledger: Path = field(init=False)
    states: Path = field(init=False)

    def __post_init__(self) -> None:
        self.ledger, self.states = self.root / "ledger.jsonl", self.root / "run"

    def batch(self, b: int) -> Path:
        out = self.root / "batches" / f"{b:04d}"
        out.mkdir(parents=True, exist_ok=True)
        return out


# --- what a batch says ---------------------------------------------------------------------


def _mean(x: Sequence[float]) -> list[float | None]:
    """A mean and its error over games."""
    if not x:
        return [None, None]
    return [statistics.fmean(x), statistics.stdev(x) / len(x) ** 0.5 if len(x) > 1 else None]


def by_game(met: Sequence[dict[str, Any]], key: Callable[[dict[str, Any]], float]) -> list[float]:
    """One figure a game: the two seats of a self-play game are one draw."""
    games: dict[str, list[float]] = {}
    for m in met:
        games.setdefault(m["game"], []).append(key(m))
    return [statistics.fmean(v) for v in games.values()]


def summary(met: Sequence[dict[str, Any]], steps: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The ledger's figures, from a state's `met.jsonl` and `steps.jsonl`."""
    out: dict[str, Any] = {}
    for name, mine in (("heuristic", [m for m in met if m["against"] != "model"]),
                       ("self", [m for m in met if m["against"] == "model"])):
        n = sum(m["choices"] for m in mine)
        out[name] = {
            "games": len({m["game"] for m in mine}),
            "score": _mean(by_game(mine, lambda m: m["score"])),
            "value_high": _mean(by_game(mine, lambda m: m["value"] - m["score"])),
            "value_ce": sum(m["value_ce"] * m["choices"] for m in mine) / n if n else None}
    last = max((m["step"] for m in met), default=0)
    first = min((m["step"] for m in met), default=0)
    late = [m for m in met if m["step"] > last - (last - first + 1) / 4]
    drawn = sum(m["drawn"] for m in met)
    out |= {"kl": sum(m["kl"] * m["drawn"] for m in late) / max(1, sum(m["drawn"] for m in late)),
            "gain": _mean(by_game([m for m in met if m["step"] >= (first + last + 1) / 2], lambda m: m["gain"])),
            "undone": sum(m["undone"] for m in met) / max(1, drawn),
            "entropy": sum(s["nll"] for s in steps) / max(1.0, sum(s["picks"] for s in steps)),
            "seat_games": len(met), "steps": len(steps)}
    return out


def refusals(row: dict[str, Any], accepted: Sequence[dict[str, Any]], max_kl: float) -> list[str]:
    """Why the state a batch made is not taken, or nothing."""
    why = [] if row["kl"] <= max_kl else [f"the policy moved {row['kl']:.4f} in one batch, over {max_kl}"]
    if len(accepted) >= FIRST:
        base = statistics.median(r["entropy"] for r in accepted[:FIRST])
        if not 0.5 * base <= row["entropy"] <= 2 * base:
            why.append(f"entropy is {row['entropy']:.4f}, where the first batches had {base:.4f}")
    return why


def collapsed(row: dict[str, Any], accepted: Sequence[dict[str, Any]]) -> str | None:
    """Whether the state that played this batch scores far under the ones before it."""
    score, se = row["heuristic"]["score"]
    before = [r["heuristic"]["score"][0] for r in accepted if r["heuristic"]["score"][0] is not None]
    if score is None or se is None or len(before) < FIRST:
        return None
    base = statistics.fmean(before)
    off = 4 * math.hypot(se, se / len(before) ** 0.5)
    return f"the score against the heuristic is {score:.3f}, where it was {base:.3f}" if score < base - off else None


def slipped(now: dict[str, Any], start: dict[str, Any], fall: float = 0.05) -> dict[str, list[float]]:
    """The tasks a state agrees on with the teacher less than the first state did, by over `fall` and by over twice
    the error of a share on that many answers: both agreements and the answers. The two reads are of the same games."""
    was = {t["task"]: t for t in start["tasks"]}
    out = {}
    for t in now["tasks"]:
        a, b, n = was[t["task"]]["agreement"], t["agreement"], t["examples"]
        if a - b > max(fall, 2 * (2 * max(a * (1 - a), b * (1 - b)) / n) ** 0.5):
            out[t["task"]] = [round(a, 3), round(b, 3), n]
    return out


# --- the loop --------------------------------------------------------------------------------


class Loop:
    def __init__(self, settings: Settings, paths: Paths, say: Callable[[str], None] = lambda s: print(s, flush=True)):
        self.s, self.paths, self.say = settings, paths, say
        paths.root.mkdir(parents=True, exist_ok=True)
        said = paths.root / "loop.json"
        mine = json.loads(json.dumps(asdict(settings)))
        if said.exists():
            was = {"pool": "dc", **json.loads(said.read_text())}      # a loop registered before it named its pool
            if was != mine:
                raise Stop(2, f"{said} is registered with other settings: "
                              f"{ {k: (was.get(k), mine.get(k)) for k in {*was, *mine} if was.get(k) != mine.get(k)} }")
        else:
            said.write_text(json.dumps(mine, indent=1) + "\n")

    @property
    def stop_file(self) -> Path:
        return self.paths.root / "STOP"

    def rows(self) -> list[dict[str, Any]]:
        return [json.loads(ln) for ln in self.paths.ledger.read_text().splitlines()] if self.paths.ledger.exists() else []

    def state(self) -> Path | None:
        return train.latest(self.paths.states)

    def turn(self) -> dict[str, Any]:
        """One batch, from where the disk says it stands."""
        rows = self.rows()
        b = len(rows) + 1
        accepted = [r for r in rows if r["accepted"]]
        at = self.state()
        n = int(at.name.split("-")[1]) if at else 0
        if n not in (len(accepted), len(accepted) + 1):
            raise Stop(1, f"the ledger holds {len(accepted)} accepted batches and the last state is {n}")
        log = self.paths.batch(b)
        clock = time.monotonic()
        if n == len(accepted):                              # else the fit was written and its line was not
            runs = self.play(b, at, log)
            self.held(self.stop_file)
            played, clock = time.monotonic() - clock, time.monotonic()
            self.fit(runs, log)
            at = self.state()
            if at is None or int(at.name.split("-")[1]) != n + 1:
                raise Stop(1, f"the fit of batch {b} wrote no state")
        else:
            played = 0.0
        assert at is not None
        met, steps = ([json.loads(ln) for ln in (at / name).read_text().splitlines()] for name in (train.MET, "steps.jsonl"))
        row = {"batch": b, "from": len(accepted), "state": at.name, "games": self.s.batch_games, **summary(met, steps)}
        fitted, clock = time.monotonic() - clock, time.monotonic()
        why = refusals(row, accepted, self.s.max_kl)
        if self.s.watch_store and not why and (len(accepted) + 1) % self.s.watch_every == 0:
            row["slipped"] = slipped(self.watch(at), self.watch(None))
        row |= {"accepted": not why, "why": why, "hours": {"play": round(played / 3600, 3), "fit": round(fitted / 3600, 3),
                                                           "look": round((time.monotonic() - clock) / 3600, 3)}}
        if why:
            aside = self.paths.root / "rejected" / f"{b:04d}-{at.name}"
            aside.parent.mkdir(exist_ok=True)
            os.replace(at, aside)
        with open(self.paths.ledger, "a") as f:
            f.write(json.dumps(row) + "\n")
        self.say(line(row))
        if why and rows and not rows[-1]["accepted"]:
            raise Stop(1, f"two batches in a row are refused: {why}")
        fell = collapsed(row, accepted)
        if fell:
            raise Stop(1, fell)
        return row

    def run(self, games: int, hours: float | None = None) -> None:
        """Turns until `games` games are played, or `hours` of the loop's own time are spent."""
        while True:
            rows = self.rows()
            played, spent = sum(r["games"] for r in rows), sum(sum(r["hours"].values()) for r in rows)
            if played >= games:
                return self.say(f"whole: {played} games in {len(rows)} batches, {spent:.1f} hours")
            if hours is not None and spent >= hours:
                return self.say(f"the hours are spent: {played} of {games} games in {spent:.1f} hours")
            self.held(self.stop_file)
            self.turn()

    @staticmethod
    def held(stop: Path) -> None:
        if stop.exists():
            raise Stop(3, f"stopped by {stop}")

    # --- the parts that start other programs ---------------------------------------------

    def play(self, b: int, state: Path | None, log: Path) -> list[Path]:
        """The batch's games, whole on disk: played, or gone on with where they stopped."""
        s, record = self.s, self.paths.runs / "queues" / f"{self.s.name}-{b:04d}.queue.json"
        runs = [self.paths.runs / r for r in json.loads(record.read_text())["runs"]] if record.exists() else []
        if runs and all((r / "summary.json").exists() for r in runs):
            return runs
        env = {**os.environ, "FORGE_DIR": s.fork, "ANVIL_EXTRA_JVM_OPTS": "-XX:+UseParallelGC"}
        if runs:
            cmd = ["resume", str(runs[0])]
        else:
            quarter, first = s.batch_games // 4, (b - 1) * s.batch_games
            ckpt = f"{s.name}/{state.name}" if state else Path(s.start).name
            members = []
            for part, games, at, seat in (("self", 2 * quarter, 0, None), ("s0", quarter, 2 * quarter, "0"),
                                          ("s1", quarter, 3 * quarter, "1")):
                members.append({"max_active": None, "argv": [
                    *POOLS[s.pool], "--games-per-pair", "1", "--games", str(games), "--start-index", str(first + at), "--chunk", "5",
                    "--workers", str(s.workers), "--bridge", "local-random", *(["--bridge-seats", seat] if seat else []),
                    "--no-tape", "--yield-gpu", "--purpose", f"{s.name}-{b:04d}-{part}", "--seed-base", str(s.seed_base),
                    "--jar", s.jar, "--forge-args", f"-v2frame beside-results -v2seat wire:127.0.0.1:{s.port} -v2ckpt {ckpt}"]})
            spec = log / "group.json"
            spec.write_text(json.dumps({"group": f"{s.name}-{b:04d}", "slots": s.workers, "members": members}, indent=1))
            cmd = ["launch-group", str(spec)]
        with self.server(state, log):
            self.call([sys.executable, "-m", "anvil.bridge.harness", *cmd], log / "play.log", env)
        runs = [self.paths.runs / r for r in json.loads(record.read_text())["runs"]]
        if not all((r / "summary.json").exists() for r in runs):
            raise Stop(3 if self.stop_file.exists() else 1, f"batch {b} is not played whole; see {log / 'play.log'}")
        return runs

    def server(self, state: Path | None, log: Path) -> "Server":
        s = self.s
        which = ["--state", str(state), "--own-approval"] if state else ["--state", s.start, "--approved", s.read]
        return Server([sys.executable, "scripts/v2_serve.py", "--port", str(s.port), "--sample", "--salt", str(s.salt),
                       "--counters", str(log / f"server.{int(time.time())}.json"), *which], log / "server.log", s.port)

    def tables(self) -> list[str]:
        """The text tables the starting network reads, as the trainer takes them: a pool's own, and not the default."""
        net = json.loads((REPO / self.s.start / "state.json").read_text())["net"]
        return ["--cards", net["card_stem"], "--abilities", net["abil_stem"]]

    def fit(self, runs: Sequence[Path], log: Path) -> None:
        self.call([sys.executable, "scripts/v2_train.py", "--store", *map(str, runs), "--run", str(self.paths.states),
                   "--iterations", "1", "--source", "outcome", "--start-from", self.s.start, "--read", self.s.read, *self.tables(),
                   "--yield-gpu", "--stop-file", str(self.stop_file), *self.s.recipe], log / "fit.log", dict(os.environ),
                  refused=(1,))                 # it exits 1 where a game did not read, with its state written

    def watch(self, state: Path | None) -> dict[str, Any]:
        """The held-out slice as a state reads it; the first state's look is made once."""
        out = self.paths.root / "watch" / f"{state.name if state else 'start'}.json"
        if not out.exists():
            out.parent.mkdir(exist_ok=True)
            self.call([sys.executable, "scripts/v2_fit_read.py", "--state", str(state or self.s.start), "--store",
                       self.s.watch_store, "--games", str(self.s.watch_games), "--out", str(out)],
                      out.with_suffix(".log"), dict(os.environ))
        return json.loads(out.read_text())

    def call(self, cmd: Sequence[str], log: Path, env: dict[str, str], refused: Sequence[int] = ()) -> None:
        with open(log, "a") as f:
            rc = subprocess.run(cmd, cwd=REPO, env=env, stdout=f, stderr=subprocess.STDOUT, check=False).returncode
        if rc == 3 or (rc and self.stop_file.exists()):
            raise Stop(3, f"stopped in {log}")
        if rc and rc not in refused:
            raise Stop(1, f"rc {rc}; see {log}")


class Server:
    """The model's server for one batch: up when the block is entered, gone when it is left."""

    def __init__(self, cmd: Sequence[str], log: Path, port: int, wait_s: float = 180.0):
        self.cmd, self.log, self.port, self.wait_s = cmd, log, port, wait_s

    def __enter__(self) -> "Server":
        import socket

        with socket.socket() as probe:              # two servers share a port in silence, so a held one is refused
            if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                raise Stop(1, f"port {self.port} is held by another program")
        begin = self.log.stat().st_size if self.log.exists() else 0
        with open(self.log, "a") as f:
            self.proc = subprocess.Popen(self.cmd, cwd=REPO, stdout=f, stderr=subprocess.STDOUT)
        end = time.monotonic() + self.wait_s
        while time.monotonic() < end and self.proc.poll() is None:
            if "v2 server on" in self.log.read_text()[begin:]:
                return self
            time.sleep(0.5)
        self.__exit__()
        raise Stop(1, f"the server did not come up; see {self.log}")

    def __exit__(self, *_: Any) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()


def line(r: dict[str, Any]) -> str:
    """A batch in one line of the log."""
    def pm(x: Sequence[float | None], n: int = 3) -> str:
        return "none" if x[0] is None else f"{x[0]:+.{n}f} ({x[1]:.{n}f})" if x[1] is not None else f"{x[0]:+.{n}f}"

    h, m = r["heuristic"], r["self"]
    ce = " and ".join("none" if x["value_ce"] is None else f"{x['value_ce']:.3f}" for x in (h, m))
    return (f"batch {r['batch']} {'-> ' + r['state'] if r['accepted'] else 'REFUSED: ' + '; '.join(r['why'])}: "
            f"score against the heuristic {pm(h['score'])} over {h['games']}, value high by {pm(h['value_high'])} and "
            f"{pm(m['value_high'])}, its cross-entropy {ce}, moved {r['kl']:.4f}, gain {pm(r['gain'], 4)}, entropy "
            f"{r['entropy']:.3f}, undone {r['undone']:.3f}"
            + (f", agrees less on {r['slipped']}" if r.get("slipped") else "")
            + f"; hours {r['hours']['play']} play, {r['hours']['fit']} fit, {r['hours']['look']} look")


__all__ = ["Loop", "Paths", "Settings", "Stop", "refusals", "slipped", "summary"]
