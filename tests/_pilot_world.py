"""The lookahead pilot's evidence on disk, as its drivers leave it, for the decision tests: the generation's
completion (both arms through their records under the tranche's manifest, line 1, the recall), the production
fit's contract, selections, evaluations, checkpoints and completion records, the shakedown's arms, reports and
DONE, the strength arms each through a real completion record (`lookahead_reads.done_mark`) under a manifest of
the registered recipe, the doubling's record, the head to head bound to its queue, and the precon extensions.
Every builder writes what the real stage writes, so `lookahead_reads.decide` and `pilot_applicability` run on it
unchanged. The builders take the round's names, tags, bases, doses and grid from `self.rnd` (the pilot's here;
tests/_round2_world.py builds the second round's beside it)."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import h2h_read  # noqa: E402
import lookahead_reads as lr  # noqa: E402
from _pilot_runs import PAIRS_SHA, PAIRS_TXT, pilot_run  # noqa: E402

GAMES = 120  # a seat's games on a base: enough pairs for a difference of a fraction of a point
FLAGS = "-search -searchrate 1"
JAR = "j" * 64


def sha(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def results(wins: int, n: int = GAMES) -> str:
    """A seat's results: the first `wins` games won."""
    return "W" * wins + "L" * (n - wins)


def _table(root: Path, stem: str) -> dict:
    out = {}
    for suf in (".json", ".safetensors", "-texts.json"):
        f = root / f"{stem}{suf}"
        f.write_text(f"{stem}{suf}")
        out[f.name] = sha(f)
    return out


class World:
    """The evidence under `root` (the test's working directory; `lr.RUNS` is root/data/runs)."""

    def __init__(self, root: Path, monkeypatch):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        monkeypatch.chdir(root)
        self.runs = root / "data/runs"
        self.runs.mkdir(parents=True)
        monkeypatch.setattr(lr, "RUNS", Path("data/runs"))
        monkeypatch.setattr(h2h_read, "RUNS_DIR", self.runs)
        lr._SHA_MEMO.clear()
        self.teacher = root / "teacher.pt"
        self.teacher.write_text("the teacher")
        (root / "pairs.txt").write_text(PAIRS_TXT)
        (root / "pc").mkdir()
        (root / "pc/pairs.txt").write_text(PAIRS_TXT)
        (root / "pc/precon-names.txt").write_text("x\n")
        st = {"pairs": "schedule", "games_per_pair": 1, "games_per_seat": GAMES}
        self.seeds = {
            "teacher": {"path": str(self.teacher), "sha256": sha(self.teacher)},
            "jar": {"path": "f.jar", "sha256": JAR, "fork_commit": "a56adb3c27"},
            "schedule": {"pairs": "pairs.txt", "sha256": PAIRS_SHA},
            "abilities": {"path": "abil", "sha256": _table(root, "abil")},
            "precon_abilities": {"path": "pabil", "sha256": _table(root, "pabil")},
            "generation": {"seed_base": lr.GEN_BASE, "pairs": "pairs.txt", "sha256": PAIRS_SHA, "games_per_pair": 1,
                           "games_per_seat": GAMES, "workers": 1, "servers": 0},
            "tranche2": {"seed_base": lr.T2_BASE, "pairs": "pairs.txt", "sha256": PAIRS_SHA, "games_per_pair": 1,
                         "games_per_seat": GAMES, "workers": 1, "servers": 0},
            "shakedown": {"seed_base": lr.SHAKE_BASE, **st},
            "strength": {"seed_bases": list(lr.STRENGTH_BASES), **st},
            "doubling": {"seed_bases": list(lr.DOUBLING_BASES), **st},
            "head_to_head": {"seed_base": lr.H2H_BASE, "pairs": "schedule", "games_per_pair": 1, "games_per_seating": GAMES},
            "precon": {"seed_base": 20270516, "pool_version": "precon-v", "pairs": "pc/pairs.txt", "sha256": PAIRS_SHA,
                       "games_per_pair": 1, "games_per_seat": GAMES},
            "search_flags": FLAGS, "census_rawcap": 1,
        }
        monkeypatch.setattr(lr, "pilot_seeds", lambda *a, **k: self.seeds)
        self.rnd = lr.round_for(lr.PILOT_ARM)
        # the plan's anchor population: two stores under data/trajectories
        anchors = root / "data/trajectories"
        for n in ("onp405-a", "v2t405-h0x-b"):
            (anchors / n).mkdir(parents=True)
        self.anchors = [{"spec": os.path.realpath(anchors / "onp405-a"), "seat": None},
                        {"spec": os.path.realpath(anchors / "v2t405-h0x-b"), "seat": 0}]
        pilot = root / self.rnd.dir  # the drivers' own layout, data/runs/lookahead-pilot
        self.gen, self.t2 = pilot / "gen", pilot / "t2"
        self.fit, self.shake, self.reads = pilot / "fit", pilot / "shakedown", pilot / "reads"
        for d in (self.gen, self.shake, self.reads):
            d.mkdir(parents=True)
        self.n = 0
        self.strength_arms: dict[str, list[str]] = {}

    # ---- a stage's manifest, as `lookahead_reads.py manifest` writes it for the registered recipe ----
    def manifest(self, path: Path, stage: str, role: str, base: int, ckpt: Path) -> Path:
        want = lr.expected_recipe(self.seeds, stage, role)
        lr.write_json(path, {**want, "tranche": stage, "role": role, "seed_base": base, "ckpt": str(ckpt),
                             "ckpt_sha256": sha(ckpt), "jar": "f.jar", "workers": want.get("workers", 1),
                             "servers": want.get("servers", 0), "seeds": {"seed_base": base}})
        return path

    # ---- one read's two arms and its completion record, as run_read leaves them ----
    def arm(self, key: Path, ckpt: Path, name: str, role: str, stage: str, m_role: str, base: int,
            wins: tuple[int, int], manifest: Path | None = None, **extra) -> list[str]:
        self.n += 1
        q = f"{name}-q-{self.n}"
        search = role == "searched"
        man = manifest or self.manifest(key.with_name(key.name + ".manifest.json"), stage, m_role, base, ckpt)
        m = json.loads(man.read_text())
        runs = [str(pilot_run(self.root, f"data/runs/{name}arm-s{s}-2027010{s}-00000{self.n}", base, s,
                              results(wins[s]), queue={"group": q}, purpose=f"{name}arm-s{s}", census=True, obs=True,
                              yield_gpu=False, labels=search, forge_args=m["search_flags"] if search else None,
                              games_per_pair=m["games_per_pair"], **extra)
                    .relative_to(self.root)) for s in (0, 1)]
        (self.runs / f"{name}-read.identity.json").write_text(json.dumps({"queue": q}))
        ver = key.with_name(key.name + ".verify.json")
        lr.write_json(ver, {"ok": True, "problems": [], "arm": role, "runs": {Path(r).name: {} for r in runs}})
        lr.done_mark(key, man, ckpt, name, role, runs, ver)
        return runs

    def done(self, d: Path, files: list[str]) -> None:
        (d / "DONE").write_text("".join(f"{f} {sha(d / f)}\n" for f in files))

    # ---- line 1 ----
    def tranche(self, d: Path, name: str, stage: str, base: int, wins_s=(60, 60), wins_p=(50, 50)):
        d.mkdir(parents=True, exist_ok=True)
        man = self.manifest(d / "manifest.json", stage, "teacher", base, self.teacher)
        s = self.arm(d / "search", self.teacher, f"{name}s", "searched", stage, "teacher", base, wins_s, man)
        p = self.arm(d / "plain", self.teacher, f"{name}p", "plain", stage, "teacher", base, wins_p, man)
        return s, p

    def lift(self, path: Path, a, b, bases, pooled: bool, line: str | None = None) -> None:
        t = lr.paired_table([Path(r) for r in a], [Path(r) for r in b], bases)
        got = lr.lift_line(t["pooled"]["t"], pooled, self.rnd.t2_base is not None)[0]
        lr.write_json(path, {**t, "line": line or got})

    def generation(self, wins_s=(60, 60), line: str | None = None) -> None:
        base = self.rnd.gen_base
        s, p = self.tranche(self.gen, self.rnd.names["generation"], "gen", base, wins_s)
        self.searched, self.gen_plain = s, p
        self.lift(self.gen / "lift.json", s, p, [base], False, line)
        lr.write_json(self.gen / "recall.json", {"stats": {"weighted_recall": 0.9},
                                                 "identity": {"runs": s, "seed_bases": [base]}})
        self.done(self.gen, list(lr.GEN_FILES))

    def second_tranche(self, wins_s=(60, 60), line: str | None = None) -> None:
        s, p = self.tranche(self.t2, lr.T2_NAME, "t2", lr.T2_BASE, wins_s)
        lr.write_json(self.t2 / "lift.json", lr.paired_table([Path(r) for r in s], [Path(r) for r in p], [lr.T2_BASE]))
        self.lift(self.t2 / "lift-pooled.json", self.searched + s, self.gen_plain + p, [lr.GEN_BASE, lr.T2_BASE], True,
                  line)
        lr.write_json(self.t2 / "recall.json", {"stats": {"weighted_recall": 0.9},
                                                "identity": {"runs": s, "seed_bases": [lr.T2_BASE]}})
        self.done(self.t2, list(lr.T2_FILES))
        self.searched = self.searched + s

    # ---- the production fit ----
    def fit_grid(self, served: dict[str, int | None], lr_: float = 1e-5, runs: list[str] | None = None) -> None:
        """`served`: each dose's chosen step, or None for a dose the selection drops."""
        fit = self.fit
        fit.mkdir(exist_ok=True)
        abil = os.path.realpath("abil")
        grid, checkpoints = self.rnd.fit_grid, self.rnd.fit_checkpoints
        contract = {"version": lr.FIT_CONTRACT_VERSION,
                    "grid": {**grid, "checkpoints": checkpoints},
                    "rule": {"name": "plan"}, "paths": {"out": str(fit)},
                    "inputs": {"teacher": {"path": str(self.teacher), "sha256": sha(self.teacher)},
                               "runs": [{"path": os.path.realpath(r)} for r in (runs or self.searched)],
                               "anchor_stores": [{**a, "members": []} for a in self.anchors],
                               "abilities": {"stem": abil, ".json": sha(Path("abil.json")),
                                             ".safetensors": sha(Path("abil.safetensors"))}}}
        lr.write_json(fit / "contract.json", contract)
        cd = lr.canonical_digest(json.loads((fit / "contract.json").read_text()))
        published = {}
        self.ckpt = {}
        for tag, t in self.rnd.doses.items():
            step = served.get(tag)
            expect = {"temperature": t, "fit_type": "dose", "lrs": grid["lrs"], "steps": checkpoints,
                      "contract_digest": cd}
            sel = {"label": f"T{t:g}", "contract_digest": cd, "rule": "plan", "mode": "grid: the expected schedule",
                   "expect": expect}
            if step is None:
                sel.update(dropped=True, dropped_why="step zero, the teacher, has the best G", chosen=None)
                pch = None
                dig = {"chosen_eval_sha256": None, "chosen_ckpt_sha256": None}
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
                lr.write_json(fdir / "done.json", {"contract_digest": cd, "step": grid["steps"],
                                                   "grid_position": {"dose": t, "fit_type": "dose", "lr": lr_, "step": None},
                                                   "checkpoints": {str(step): sha(ck)}})
                sel.update(dropped=False, dropped_why=None,
                           chosen={"path": str(ev), "step": step, "lr": lr_, "placebo_seed": None, "temperature": t,
                                   "G": 0.01, "inside_limits": True})
                dig = {"chosen_eval_sha256": sha(ev), "chosen_ckpt_sha256": sha(ck)}
                sel.update(dig)
                pch = {"step": step, "lr": lr_, "G": 0.01, **dig}
            sp = fit / f"selection-T{t:g}.json"
            lr.write_json(sp, sel)
            published[f"{t:g}"] = {"path": str(sp), "sha256": sha(sp), "dropped": sel["dropped"], "chosen": pch, **dig}
        lr.write_json(fit / "manifest.json", {"state": "finished", "contract_digest": cd, "selections": published})

    # ---- the shakedown ----
    def shakedown(self, verdicts: dict[str, str], reasons: dict[str, list[str]] | None = None) -> None:
        name, ttag, base = self.rnd.names["shakedown"], self.rnd.teacher_tag, self.rnd.shake_base
        doses = lr.fit_doses(self.fit, sha(self.teacher), self.searched, self.rnd)
        lr.write_json(self.shake / "doses.json", doses)
        files = ["doses.json"]
        played = [t for t in doses["order"] if "dropped" not in doses["doses"][t]]
        t_runs = self.arm(self.shake / ttag, self.teacher, f"{name}{ttag}", "plain", "shakedown", "teacher",
                          base, (60, 60)) if played else []
        for tag in played:
            runs = self.arm(self.shake / tag, self.ckpt[tag], f"{name}{tag}", "plain", "shakedown", "dose",
                            base, (60, 60))
            v = verdicts[tag]
            lr.write_json(self.shake / f"{tag}.json", {
                "identity": {"tag": tag, "ckpt_sha256": sha(self.ckpt[tag]), "teacher_sha256": sha(self.teacher),
                             "dose": runs, "teacher": t_runs, "seed_bases": [base]},
                "stats": {"capped": 1 if v == "stopped" else 0, "crashes": 0, "first_veto_pct": 0.0, "pass_gap_pp": 0.0},
                "verdict": v, "reasons": (reasons or {}).get(tag, ["capped"] if v == "stopped" else [])})
            (self.shake / f"{tag}.verdict").write_text(v + "\n")
            files.append(f"{tag}.json")
        self.done(self.shake, files)

    # ---- the strength reads ----
    def strength(self, tag: str, wins: tuple[int, int], bases=None) -> None:
        rnd = self.rnd
        ref = rnd.reference or {}
        role = "teacher" if tag == rnd.teacher_tag else "reference" if tag == ref.get("tag") else "dose"
        ck = self.teacher if role == "teacher" else Path(ref["path"]) if role == "reference" else self.ckpt[tag]
        for b in bases or rnd.strength_bases:
            stage = "doubling" if b in lr.DOUBLING_BASES else "strength"
            self.strength_arms.setdefault(tag, []).extend(
                self.arm(self.reads / f"{tag}-{b}", ck, f"{rnd.names['strength']}{tag}-{str(b)[-2:]}", "plain", stage,
                         role, b, wins))

    def double_mark(self, tag: str) -> None:
        from types import SimpleNamespace

        lr._cmd_double_mark(SimpleNamespace(reads=self.reads, shake=self.shake, fit=self.fit, teacher_ckpt=self.teacher,
                                            gen=self.gen, t2=self.t2, tag=tag))

    # ---- the head to head, bound to its queue as h2h_read.py --resume leaves it ----
    def h2h(self, tag: str, a_wins: tuple[int, int] = (70, 70), counts: dict | None = None,
            segment_games: list | None = None, **ident) -> Path:
        from h2h_read import score

        name, q = "la-h2h-x", "la-h2h-x-q-1"
        bridge = "grpc:localhost:1"
        arm_dirs, arms, members = {}, {}, []
        for s in (0, 1):
            # A sits at seat s: a win of seat s+1 is A's
            res = "".join("W" if (k < a_wins[s]) == (s == 0) else "L" for k in range(GAMES))
            rd = pilot_run(self.root, f"data/runs/{name}arm-s{s}-20270101-00000{s}", lr.H2H_BASE, None, res,
                           queue={"group": q}, purpose=f"{name}arm-s{s}", census=True, obs=True, bridge=bridge,
                           yield_gpu=True)
            arm_dirs[str(s)] = str(rd)
            arms[s] = [json.loads(x) for x in (rd / "games.jsonl").read_text().splitlines()]
            members.append([f"{name}arm-s{s}", ["--pairs-file", "pairs.txt", "--format", "Commander", "--games",
                                                str(GAMES), "--games-per-pair", "1", "--bridge", bridge, "--census",
                                                "--obs", "--seed-base", str(lr.H2H_BASE), "--pool-version", "cf2ca6ba",
                                                "--reask", "--jar", "f.jar"]])
        (self.runs / "queues").mkdir(exist_ok=True)
        (self.runs / "queues" / f"{q}.queue.json").write_text(
            json.dumps({"runs": [Path(arm_dirs[str(s)]).name for s in (0, 1)]}))
        launch = {"a_sha256": sha(self.ckpt[tag]), "b_sha256": sha(self.teacher), "jar_sha256": JAR,
                  "pairs_sha256": PAIRS_SHA, "abilities": "abil", "abilities_sha256": self.seeds["abilities"]["sha256"],
                  "members": members}
        record = {"identity": launch, "queue": q, "segments": 1,
                  "segment_games": segment_games if segment_games is not None
                  else [{"before": {"0": 0, "1": 0}, "after": {"0": GAMES, "1": GAMES}}]}
        rec_path = self.runs / f"{name}-h2h.identity.json"
        rec_path.write_text(json.dumps(record))
        for s in (0, 1):
            c = (counts or {}).get(s, {"seat_requests": {"0": 5, "1": 5}, "seat_unrouted": 0, f"seat{1 - s}_asks": 5})
            (self.runs / f"{name}-s{s}-server.counts.json").write_text(json.dumps(c))
        files = h2h_read.counts_files(name)
        sc = score(arms)
        identity = {"a": str(self.ckpt[tag]), "b": str(self.teacher), "a_sha256": sha(self.ckpt[tag]),
                    "b_sha256": sha(self.teacher), "seed_base": lr.H2H_BASE, "games_per_seat": GAMES,
                    "games_per_pair": 1, "pairs_sha256": PAIRS_SHA, "jar_sha256": JAR,
                    "server_args": "--abilities abil --no-carry", "abilities_sha256": self.seeds["abilities"]["sha256"],
                    "arm_dirs": arm_dirs, "complete": True, "name": name, "queue": q, "segments": 1,
                    "identity_sha256": sha(rec_path),
                    "counts_sha256": {s: {f.name: sha(f) for f in fs} for s, fs in files.items()},
                    "routing": {s: [json.loads(f.read_text()) for f in fs] for s, fs in files.items()}, **ident}
        rep = {"a": str(self.ckpt[tag]), "b": str(self.teacher), "seed_base": lr.H2H_BASE, "games_per_seat": GAMES,
               "arm_dirs": arm_dirs, "identity": identity, **sc}
        lr.write_json(self.reads / "h2h-report.json", rep)
        return self.reads / "h2h-report.json"

    # ---- the precon extensions and reads ----
    def precon(self, tag: str, wins=(65, 65)) -> None:
        from types import SimpleNamespace

        import torch

        pc = self.seeds["precon"]
        for t, src, w in ((tag, self.ckpt[tag], wins), ("405", self.teacher, (60, 60))):
            out = self.reads / f"precon-{t}"
            out.mkdir(exist_ok=True)
            pool = out / f"pool-{pc['pool_version']}.json"
            pool.write_text("{}")
            stem = self.root / "data/embeddings" / f"{pc['pool_version']}-qwen3"
            stem.parent.mkdir(parents=True, exist_ok=True)
            for suf in (".json", ".safetensors"):
                Path(str(stem) + suf).write_text(suf)
            ext = out / f"ckpt-{pc['pool_version']}-idnull.pt"
            torch.save({"config": {"pool_manifest": str(pool), "embed": str(stem), "src": str(src)}}, ext)
            lr._cmd_extension_mark(SimpleNamespace(out_dir=out, source=src, version=pc["pool_version"],
                                                   names=Path("pc/precon-names.txt")))
            b = pc["seed_base"]
            self.arm(self.reads / f"pc{t}-{b}", ext, f"lardpc{t}-{str(b)[-2:]}", "plain", "precon", "dose", b, w)

    def decide(self):
        return lr.decide(self.reads, self.shake, self.fit, self.teacher, self.gen, self.t2, self.seeds)
