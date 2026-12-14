"""The lookahead pilot's evidence on disk, as its drivers leave it, for the decision tests: the generation's
completion (line 1 and the searched arm's record), the production fit's contract, selections, evaluations,
checkpoints and completion records, the shakedown's arms, reports and DONE, the strength arms each through a real
completion record (`lookahead_reads.done_mark`), the doubling and the head to head. Every builder writes what the
real stage writes, so `lookahead_reads.decide` runs on it unchanged."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lookahead_reads as lr  # noqa: E402
from _pilot_runs import pilot_run  # noqa: E402

GAMES = 120  # a seat's games on a base: enough pairs for a difference of a fraction of a point


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def results(wins: int, n: int = GAMES) -> str:
    """A seat's results: the first `wins` games won."""
    return "W" * wins + "L" * (n - wins)


class World:
    """The evidence under `root` (the test's working directory; `lr.RUNS` is root/data/runs)."""

    def __init__(self, root: Path, monkeypatch):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        monkeypatch.chdir(root)
        self.runs = root / "data/runs"
        self.runs.mkdir(parents=True)
        monkeypatch.setattr(lr, "RUNS", Path("data/runs"))
        lr._SHA_MEMO.clear()
        self.teacher = root / "teacher.pt"
        self.teacher.write_text("the teacher")
        self.seeds = {
            "teacher": {"path": str(self.teacher), "sha256": sha(self.teacher)},
            "jar": {"sha256": "j" * 64},
            "schedule": {"sha256": None},
            "abilities": {"path": "abil", "sha256": {"abil.json": "a" * 64}},
            "head_to_head": {"seed_base": lr.H2H_BASE, "games_per_seating": GAMES, "games_per_pair": 1},
            "precon": {"seed_base": 20270516, "pool_version": "precon-v", "pairs": str(root / "pc/pairs.txt")},
        }
        pilot = root / lr.PILOT  # the drivers' own layout, data/runs/lookahead-pilot
        self.gen, self.t2 = pilot / "gen", pilot / "t2"
        self.fit, self.shake, self.reads = pilot / "fit", pilot / "shakedown", pilot / "reads"
        for d in (self.gen, self.shake, self.reads):
            d.mkdir(parents=True)
        self.n = 0

    # ---- one read's two arms and its completion record, as run_read leaves them ----
    def arm(self, key: Path, ckpt: Path, name: str, role: str, stage: str, m_role: str, base: int,
            wins: tuple[int, int], **manifest) -> list[str]:
        self.n += 1
        q = f"{name}-q-{self.n}"
        runs = [str(pilot_run(self.root, f"data/runs/{name}arm-s{s}-2027010{s}-00000{self.n}", base, s,
                              results(wins[s]), queue={"group": q}, purpose=f"{name}arm-s{s}", **manifest)
                    .relative_to(self.root)) for s in (0, 1)]
        (self.runs / f"{name}-read.identity.json").write_text(json.dumps({"queue": q}))
        man = key.with_name(key.name + ".manifest.json")
        lr.write_json(man, {"tranche": stage, "role": m_role, "seed_base": base, "ckpt": str(ckpt)})
        ver = key.with_name(key.name + ".verify.json")
        lr.write_json(ver, {"ok": True, "problems": [], "arm": role, "runs": {Path(r).name: {} for r in runs}})
        lr.done_mark(key, man, ckpt, name, role, runs, ver)
        return runs

    def done(self, d: Path, files: list[str]) -> None:
        (d / "DONE").write_text("".join(f"{f} {sha(d / f)}\n" for f in files))

    # ---- line 1 ----
    def generation(self, line: str = "confirmed") -> None:
        s = self.arm(self.gen / "search", self.teacher, "lagens", "searched", "gen", "teacher", 20270501, (60, 60))
        self.arm(self.gen / "plain", self.teacher, "lagenp", "plain", "gen", "teacher", 20270501, (50, 50))
        self.searched = s
        lr.write_json(self.gen / "lift.json", {"line": line})
        lr.write_json(self.gen / "recall.json", {"stats": {}, "identity": {"runs": s, "seed_bases": [20270501]}})
        (self.gen / "manifest.json").write_text("{}")
        self.done(self.gen, ["manifest.json", "search.done.json", "plain.done.json", "lift.json", "recall.json"])

    # ---- the production fit ----
    def fit_grid(self, served: dict[str, int | None], lr_: float = 1e-5, runs: list[str] | None = None) -> None:
        """`served`: each dose's chosen step, or None for a dose the selection drops."""
        fit = self.fit
        fit.mkdir(exist_ok=True)
        contract = {"version": lr.FIT_CONTRACT_VERSION,
                    "grid": {**lr.FIT_GRID, "checkpoints": lr.FIT_CHECKPOINTS},
                    "rule": {"name": "plan"}, "paths": {"out": str(fit)},
                    "inputs": {"teacher": {"path": str(self.teacher), "sha256": sha(self.teacher)},
                               "runs": [{"path": os.path.realpath(r)} for r in (runs or self.searched)]}}
        lr.write_json(fit / "contract.json", contract)
        cd = lr.canonical_digest(json.loads((fit / "contract.json").read_text()))
        published = {}
        self.ckpt = {}
        for tag, t in lr.PILOT_DOSES.items():
            step = served.get(tag)
            expect = {"temperature": t, "fit_type": "dose", "lrs": lr.FIT_GRID["lrs"], "steps": lr.FIT_CHECKPOINTS,
                      "contract_digest": cd}
            sel = {"label": f"T{t:g}", "contract_digest": cd, "rule": "plan", "mode": "grid: the expected schedule",
                   "expect": expect}
            if step is None:
                sel.update(dropped=True, dropped_why="step zero, the teacher, has the best G", chosen=None)
                pch = None
            else:
                fdir = fit / f"fit-T{t:g}-lr{lr_:g}"
                fdir.mkdir(exist_ok=True)
                ck = fdir / f"step-{step}.pt"
                ck.write_text(f"{tag} step {step}")
                self.ckpt[tag] = ck
                ev = fdir / f"eval-{step}.json"
                lr.write_json(ev, {"ckpt": str(ck), "ckpt_sha256": sha(ck), "step": step, "contract_digest": cd,
                                   "grid_position": {"dose": t, "fit_type": "dose", "lr": lr_, "step": step},
                                   "fit": {"temperature": t, "lr": lr_, "placebo_seed": None}, "inside_limits": True,
                                   "tilted": {"G": {"mean": 0.01, "se": 0.001}}})
                lr.write_json(fdir / "done.json", {"contract_digest": cd, "step": lr.FIT_GRID["steps"],
                                                   "grid_position": {"dose": t, "fit_type": "dose", "lr": lr_, "step": None},
                                                   "checkpoints": {str(step): sha(ck)}})
                sel.update(dropped=False, dropped_why=None,
                           chosen={"path": str(ev), "step": step, "lr": lr_, "placebo_seed": None, "temperature": t,
                                   "G": 0.01, "inside_limits": True})
                pch = {"step": step, "lr": lr_, "G": 0.01}
            sp = fit / f"selection-T{t:g}.json"
            lr.write_json(sp, sel)
            published[f"{t:g}"] = {"path": str(sp), "sha256": sha(sp), "dropped": sel["dropped"], "chosen": pch}
        lr.write_json(fit / "manifest.json", {"state": "finished", "contract_digest": cd, "selections": published})

    # ---- the shakedown ----
    def shakedown(self, verdicts: dict[str, str], reasons: dict[str, list[str]] | None = None) -> None:
        doses = lr.fit_doses(self.fit, sha(self.teacher), self.searched)
        lr.write_json(self.shake / "doses.json", doses)
        files = ["doses.json"]
        played = [t for t in doses["order"] if "dropped" not in doses["doses"][t]]
        t_runs = self.arm(self.shake / "405", self.teacher, "lash405", "plain", "shakedown", "teacher",
                          lr.SHAKE_BASE, (60, 60)) if played else []
        for tag in played:
            runs = self.arm(self.shake / tag, self.ckpt[tag], f"lash{tag}", "plain", "shakedown", "dose",
                            lr.SHAKE_BASE, (60, 60))
            v = verdicts[tag]
            lr.write_json(self.shake / f"{tag}.json", {
                "identity": {"tag": tag, "ckpt_sha256": sha(self.ckpt[tag]), "teacher_sha256": sha(self.teacher),
                             "dose": runs, "teacher": t_runs, "seed_bases": [lr.SHAKE_BASE]},
                "stats": {"capped": 1 if v == "stopped" else 0, "crashes": 0, "first_veto_pct": 0.0, "pass_gap_pp": 0.0},
                "verdict": v, "reasons": (reasons or {}).get(tag, ["capped"] if v == "stopped" else [])})
            (self.shake / f"{tag}.verdict").write_text(v + "\n")
            files.append(f"{tag}.json")
        self.done(self.shake, files)

    # ---- the strength reads ----
    def strength(self, tag: str, wins: tuple[int, int], bases=lr.STRENGTH_BASES) -> None:
        ck = self.teacher if tag == "405" else self.ckpt[tag]
        for b in bases:
            stage = "doubling" if b in lr.DOUBLING_BASES else "strength"
            self.arm(self.reads / f"{tag}-{b}", ck, f"lard{tag}-{str(b)[-2:]}", "plain", stage,
                     "teacher" if tag == "405" else "dose", b, wins)

    # ---- the head to head ----
    def h2h(self, tag: str, a_wins: tuple[int, int] = (70, 70), **ident) -> Path:
        from h2h_read import score

        name = "la-h2h-x"
        q = "la-h2h-x-q-1"
        arm_dirs = {}
        arms = {}
        for s in (0, 1):
            # A sits at seat s: a win of seat s+1 is A's
            res = "".join("W" if (k < a_wins[s]) == (s == 0) else "L" for k in range(GAMES))
            rd = pilot_run(self.root, f"data/runs/{name}arm-s{s}-20270101-00000{s}", lr.H2H_BASE, None, res,
                           queue={"group": q}, purpose=f"{name}arm-s{s}")
            arm_dirs[str(s)] = str(rd)
            arms[s] = [json.loads(x) for x in (rd / "games.jsonl").read_text().splitlines()]
        sc = score(arms)
        self.seeds["schedule"]["sha256"] = json.loads((Path(arm_dirs["0"]) / "run.json").read_text())["pairs_sha256"]
        routing = {str(s): [{"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0}] for s in (0, 1)}
        identity = {"a": str(self.ckpt[tag]), "b": str(self.teacher), "a_sha256": sha(self.ckpt[tag]),
                    "b_sha256": sha(self.teacher), "seed_base": lr.H2H_BASE, "games_per_seat": GAMES,
                    "games_per_pair": 1, "pairs_sha256": self.seeds["schedule"]["sha256"], "jar_sha256": "j" * 64,
                    "server_args": "--abilities abil --no-carry", "abilities_sha256": {"abil.json": "a" * 64},
                    "arm_dirs": arm_dirs, "complete": True, "name": name, "queue": q, "segments": 1,
                    "routing": routing, **ident}
        rep = {"a": str(self.ckpt[tag]), "b": str(self.teacher), "seed_base": lr.H2H_BASE, "games_per_seat": GAMES,
               "arm_dirs": arm_dirs, "identity": identity, **sc}
        lr.write_json(self.reads / "h2h-report.json", rep)
        return self.reads / "h2h-report.json"

    def decide(self):
        return lr.decide(self.reads, self.shake, self.fit, self.teacher, self.gen, self.t2, self.seeds)
