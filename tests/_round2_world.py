"""The second round's evidence on disk beside the pilot's (tests/_pilot_world.py), for its decision tests. The
pilot's world is built first, under the pilot's arm; its teacher is this round's reference, and this round's
teacher is a file of its own that holds the weights of the pilot's served T 0.05 dose (the copy
`lr.restore_alloc` writes; here two text files whose state-dict digests `Round2World.weights` and serving
configs `Round2World.configs` give, since a world's checkpoints are not torch files). `Round2World` then selects the round's arm (LOOKAHEAD_ARM) and serves
both arm files from memory (`lr.arm_doc`), so every builder of the pilot's world writes the round's evidence
under the round's own directory, names, bases, one dose and one rate."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lookahead_reads as lr  # noqa: E402
from _pilot_world import FLAGS, GAMES, World, sha  # noqa: E402

ARM = "v2-lookahead-round2"
BASES = {"generation": 20270502, "shakedown": 20270519, "strength": [20270517, 20270518]}


def pilot_world(root: Path, monkeypatch, t05=(64, 64), ref=(60, 60)) -> World:
    """The closed pilot as the second round finds it: a confirmed lift, both doses served, both shakedowns a go,
    and the strength arms of the teacher and of T05 (the read la-T05-plain)."""
    w = World(root, monkeypatch)
    w.generation()
    w.fit_grid({"T05": 2000, "T025": 2000})
    w.shakedown({"T05": "go", "T025": "go"})
    w.strength("405", ref)
    w.strength("T05", t05)
    return w


def round2_teacher(pilot: World) -> Path:
    """The round's teacher: a second file with the first step's weights (another sha256 than the pilot's dose)."""
    teacher = pilot.root / "la-round2-teacher.pt"
    if not teacher.exists():
        teacher.write_text("the weights of T05, with the teacher's allocation fit")
    return teacher


def round2_seeds(pilot: World) -> dict:
    teacher, reference, first = round2_teacher(pilot), pilot.teacher, pilot.ckpt["T05"]
    st = {"pairs": "schedule", "games_per_pair": 1, "games_per_seat": GAMES}
    return {
        "dir": "data/runs/lookahead-round2",
        "names": {"generation": "l2gen", "shakedown": "l2sh", "strength": "l2rd"},
        "jar": pilot.seeds["jar"], "schedule": pilot.seeds["schedule"], "abilities": pilot.seeds["abilities"],
        "teacher": {"tag": "T05", "path": str(teacher), "sha256": sha(teacher)},
        "reference": {"tag": "405", "path": str(reference), "sha256": sha(reference)},
        "first_step": {"arm": lr.PILOT_ARM, "read": "la-T05-plain", "dose": "T05", "sha256": sha(first)},
        "generation": {**pilot.seeds["generation"], "seed_base": BASES["generation"]},
        "fit": {"doses": {"R2": 0.05}, "lrs": [1e-5], "steps": 4000, "save_every": 500, "warmup": 150, "batch": 256},
        "shakedown": {"seed_base": BASES["shakedown"], **st},
        "strength": {"seed_bases": list(BASES["strength"]), **st},
        "search_flags": FLAGS, "census_rawcap": 1,
    }


class Round2World(World):
    """The second round under `pilot.root`, selected for the rest of the test."""

    def __init__(self, pilot: World, monkeypatch):  # the pilot's world is shared, not built again
        self.pilot = pilot
        self.root, self.runs, self.anchors = pilot.root, pilot.runs, pilot.anchors
        self.teacher, self.reference, self.first = round2_teacher(pilot), pilot.teacher, pilot.ckpt["T05"]
        self.seeds = round2_seeds(pilot)
        # the state-dict digest of each file by its sha256: the teacher's copy holds the first step's weights
        self.weights = {sha(self.teacher): "w" * 64, sha(self.first): "w" * 64}
        monkeypatch.setattr(lr, "state_digest", lambda path: self.weights[sha(Path(path))])
        # each file's config without its allocation fit, likewise: the copy's is the first step's
        self.configs = {sha(self.teacher): {"embed": "abil", "arch": 1}, sha(self.first): {"embed": "abil", "arch": 1}}
        monkeypatch.setattr(lr, "serving_config", lambda path: self.configs[sha(Path(path))])
        self.docs = {
            ARM: {"arm": ARM, "seeds": self.seeds, "reads": []},
            lr.PILOT_ARM: {"arm": lr.PILOT_ARM, "seeds": pilot.seeds, "reads": [{
                "id": "la-T05-plain", "kind": "paired", "a": list(pilot.strength_arms["T05"]),
                "b": list(pilot.strength_arms["405"]), "seed_bases": list(lr.STRENGTH_BASES),
                "expect": {"a_ckpt_sha256": sha(self.first), "b_ckpt_sha256": sha(self.reference)}}]},
        }

        def arm_doc(arm: str) -> dict:
            if arm not in self.docs:
                raise SystemExit(f"round: no arm file for {arm}")
            return self.docs[arm]

        monkeypatch.setattr(lr, "arm_doc", arm_doc)
        monkeypatch.setenv(lr.ARM_ENV, ARM)
        self.rnd = lr.the_round()
        d = self.root / self.rnd.dir
        self.gen, self.t2 = d / "gen", d / "t2"
        self.fit, self.shake, self.reads = d / "fit", d / "shakedown", d / "reads"
        for sub in (self.gen, self.shake, self.reads):
            sub.mkdir(parents=True)
        self.n = 500
        self.strength_arms = {}

    def played(self, r2=(70, 70), t05=(64, 64), ref=(60, 60), verdict: str = "go", step: int | None = 2000) -> None:
        """Every stage as the chain leaves it: the generation, the fit's one dose, its shakedown, the three
        strength arms (the strength arms only when the dose went on)."""
        self.generation()
        self.fit_grid({"R2": step})
        self.shakedown({"R2": verdict})
        if step is not None and verdict == "go":
            self.strength("405", ref)
            self.strength("T05", t05)
            self.strength("R2", r2)

    def lines(self) -> dict:
        return lr.round2_lines(self.reads, self.shake, self.fit, self.gen)
