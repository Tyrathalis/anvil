"""The weight average of a run's checkpoints (`scripts/avg_ckpts.py`, `anvil.v2.average`; `O-023`).

The two faults the 12-07 review found are each provoked: the average carried
the last input's allocation fit, and frozen tables of equal shape were
averaged without their values being compared. The same checks are shown on a
v2 run's committed iterations, where an average is also refused as a state to
train from.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import avg_ckpts  # noqa: E402

from anvil.v2 import average as v2avg  # noqa: E402
from anvil.v2 import train  # noqa: E402
from anvil.v2.net import V2Net  # noqa: E402
from tests.test_v2_train import corpus, recipe, small_net  # noqa: E402

# --- the old trainers' checkpoint files -----------------------------------------------------


def _ckpt(path: Path, seed: int, **config) -> str:
    g = torch.Generator().manual_seed(seed)
    table = torch.Generator().manual_seed(7)
    model = {
        "cards.text": torch.randn(5, 4, generator=table),           # frozen: one pool's table
        "cards.feats": torch.randn(5, 3, generator=table),
        "cards.id_emb.weight": torch.randn(6, 2, generator=g),      # trained, though under `cards.`
        "trunk.w": torch.randn(4, 4, generator=g),
        "steps_seen": torch.tensor([3], dtype=torch.int64),
    }
    cfg = {"embed": "data/embeddings/pool-a", "pool_manifest": "pool-a.json", "sa_vocab_size": 9,
           "init_step": seed, "rl": {"store": f"s{seed}"},
           "alloc_fit": {"tau": 0.01 * (seed + 1), "step": seed}, **config}
    torch.save({"step": 100 + seed, "model": model, "config": cfg, "opt": "not a reader's"}, path)
    return str(path)


def test_the_mean_is_over_the_trained_tensors_and_the_allocation_fit_is_dropped(tmp_path):
    paths = [_ckpt(tmp_path / f"c{i}.pt", i) for i in range(3)]
    avg = avg_ckpts.average(paths)
    cks = [torch.load(p, weights_only=False) for p in paths]
    for k in ("trunk.w", "cards.id_emb.weight"):
        want = torch.stack([c["model"][k].double() for c in cks]).mean(0).float()
        assert torch.equal(avg["model"][k], want) and not torch.equal(avg["model"][k], cks[-1]["model"][k])
    for k in ("cards.text", "cards.feats", "steps_seen"):
        assert torch.equal(avg["model"][k], cks[0]["model"][k])
    # the last input's fit is not the average's; what was dropped is on the record
    assert "alloc_fit" not in avg["config"]
    assert [r["tau"] for r in avg["averaged_dropped"]["alloc_fit"]] == [0.01, 0.02, 0.03]
    assert avg["config"]["init_step"] == 2 and avg["step"] == 102 and avg["averaged_from"] == paths
    assert set(avg) == {"step", "model", "config", "averaged_from", "averaged_dropped"}


def test_frozen_tables_of_equal_shape_and_other_values_are_refused(tmp_path):
    """Two pools of one size: every shape agrees, and the mean is neither pool's table."""
    a = _ckpt(tmp_path / "a.pt", 0)
    b = _ckpt(tmp_path / "b.pt", 1)
    ck = torch.load(b, weights_only=False)
    ck["model"]["cards.text"] = ck["model"]["cards.text"] + 1e-3
    torch.save(ck, b)
    with pytest.raises(SystemExit, match="frozen tensor cards.text"):
        avg_ckpts.average([a, b])
    ck["model"]["cards.text"] = torch.load(a, weights_only=False)["model"]["cards.text"]
    ck["model"]["steps_seen"] = torch.tensor([4], dtype=torch.int64)
    torch.save(ck, b)
    with pytest.raises(SystemExit, match="frozen tensor steps_seen"):
        avg_ckpts.average([a, b])


def test_checkpoints_of_two_runs_or_one_checkpoint_twice_are_refused(tmp_path):
    a = _ckpt(tmp_path / "a.pt", 0)
    with pytest.raises(SystemExit, match="pool_manifest"):
        avg_ckpts.average([a, _ckpt(tmp_path / "b.pt", 1, pool_manifest="pool-b.json")])
    with pytest.raises(SystemExit, match="surface_fit"):
        avg_ckpts.average([a, _ckpt(tmp_path / "c.pt", 1, surface_fit={"step": 5})])
    with pytest.raises(SystemExit, match="twice"):
        avg_ckpts.average([a, str(tmp_path / "." / "a.pt")])
    # a hard link and a copy are the same checkpoint under another path (the Opus review of 12-17)
    os.link(a, tmp_path / "hard.pt")
    shutil.copy(a, tmp_path / "copy.pt")
    for again in ("hard.pt", "copy.pt"):
        with pytest.raises(SystemExit, match="by link or by copy"):
            avg_ckpts.average([a, str(tmp_path / again), _ckpt(tmp_path / f"z-{again}", 2)])
    with pytest.raises(SystemExit, match="at least two"):
        avg_ckpts.average([a])


def test_the_script_writes_once_and_never_over_a_file(tmp_path, monkeypatch, capsys):
    paths = [_ckpt(tmp_path / f"c{i}.pt", i) for i in range(2)]
    out = tmp_path / "avg" / "last.pt"
    monkeypatch.setattr(sys, "argv", ["avg_ckpts.py", "--out", str(out), *paths])
    avg_ckpts.main()
    assert "dropped alloc_fit (tau [0.01, 0.02])" in capsys.readouterr().out
    assert "alloc_fit" not in torch.load(out, weights_only=False)["config"]
    with pytest.raises(SystemExit, match="exists"):
        avg_ckpts.main()


# --- a v2 run's committed iterations ---------------------------------------------------------


def _run(tmp_path: Path, n: int = 3, name: str = "run", **kw) -> list[Path]:
    # Enough steps that the first iteration draws an answer of every task the fixture holds: iterations
    # that serve other tasks have no average.
    r = recipe(**{"steps": 40, **kw})
    t = train.Trainer(small_net(), r, corpus(r))
    return [t.iterate(tmp_path / name) for _ in range(n)]


def _rewrite(state: Path, edit) -> None:
    """Change a committed iteration and write its manifest again, as a second
    run would have written it: the manifest holds and the content is another's."""
    edit(state)
    (state / train.MANIFEST).unlink()
    train.write_manifest(state)


def test_a_v2_average_is_the_mean_of_what_the_trainer_moves(tmp_path):
    states = _run(tmp_path)
    out = v2avg.average(states, tmp_path / "run" / "avg-0001-0003")
    ws = [torch.load(s / "model.pt", weights_only=True) for s in states]
    avg = torch.load(out / "model.pt", weights_only=True)
    moved, frozen = v2avg.frozen_keys(json.loads((states[0] / "state.json").read_text())["net"])
    assert frozen == {"ptr_code"} and set(avg) == moved | frozen
    changed = 0
    for k in moved:
        assert torch.equal(avg[k], torch.stack([w[k].double() for w in ws]).mean(0).to(ws[0][k].dtype))
        changed += not torch.equal(avg[k], ws[-1][k])
    assert changed > len(moved) // 2            # the iterations differ, so the mean is not the last
    assert torch.equal(avg["ptr_code"], ws[0]["ptr_code"])
    rec = json.loads((out / "state.json").read_text())
    assert rec["kind"] == "average" and [a["iteration"] for a in rec["averaged_from"]] == [1, 2, 3]
    assert rec["averaged_from"][0]["manifest"] == train.sha256(states[0] / train.MANIFEST)
    assert rec["fit"]["value"]["served"] and rec["served_differs"] == []
    # a reader builds the network from the record and loads the average whole
    net = V2Net.from_config(rec["net"])
    net.load_state_dict(avg)
    read, _ = train.load_net(out)
    assert all(torch.equal(v, net.state_dict()[k]) for k, v in read.state_dict().items())
    assert v2avg.last_states(tmp_path / "run", 2) == states[1:]


def test_an_average_is_not_a_state_to_train_from_and_is_never_rewritten(tmp_path):
    states = _run(tmp_path)
    out = v2avg.average(states, tmp_path / "avg")
    r = recipe()
    with pytest.raises(train.StateError, match="opt.pt"):
        train.Trainer.load(out, corpus(r))
    with pytest.raises(v2avg.AverageError, match="exists"):
        v2avg.average(states, tmp_path / "avg")
    with pytest.raises(v2avg.AverageError, match="manifest"):
        v2avg.average([states[0], out], tmp_path / "avg2")       # an average is not an iteration
    with pytest.raises(v2avg.AverageError, match="fewer than 5"):
        v2avg.last_states(tmp_path / "run", 5)
    # the refusal is the trainer's own and not the missing optimiser file's: with one copied in it still refuses
    shutil.copy(states[-1] / "opt.pt", out / "opt.pt")
    (out / train.MANIFEST).unlink()
    train.write_manifest(out)
    with pytest.raises(train.StateError, match="weight average"):
        train.Trainer.load(out, corpus(r))
    # a dangling link is a place something is, and nothing is written through it
    (tmp_path / "dangling").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(v2avg.AverageError, match="exists"):
        v2avg.average(states, tmp_path / "dangling")
    assert not (tmp_path / "elsewhere").exists()


def test_the_last_iterations_are_at_least_two_and_consecutive(tmp_path):
    """`done[-0:]` is every iteration, and a window over a missing iteration
    is not the run's last n (the Opus review of 12-17)."""
    states = _run(tmp_path, n=4)
    for n in (0, 1, -1):
        with pytest.raises(v2avg.AverageError, match="at least two"):
            v2avg.last_states(tmp_path / "run", n)
    assert v2avg.last_states(tmp_path / "run", 3) == states[1:]
    (states[2] / train.MANIFEST).unlink()
    with pytest.raises(v2avg.AverageError, match="not consecutive"):
        v2avg.last_states(tmp_path / "run", 3)
    with pytest.raises(v2avg.AverageError, match="iter-0002, iter-0004"):
        v2avg.last_states(tmp_path / "run", 2)


def test_a_frozen_tensor_of_another_value_is_refused(tmp_path):
    states = _run(tmp_path)

    def shift(state: Path) -> None:
        w = torch.load(state / "model.pt", weights_only=True)
        w["ptr_code"] = w["ptr_code"] + 1e-3
        torch.save(w, state / "model.pt")

    _rewrite(states[1], shift)
    with pytest.raises(v2avg.AverageError, match="frozen tensor ptr_code"):
        v2avg.average(states, tmp_path / "avg")


def test_iterations_of_two_runs_are_refused(tmp_path):
    states = _run(tmp_path)
    other = _run(tmp_path, name="salted", salt=5)
    with pytest.raises(v2avg.AverageError, match="the recipe"):
        v2avg.average([states[0], other[1]], tmp_path / "avg")
    # a clone that kept the salt has the source's recipe and another lineage
    clone = train.clone(states[1], tmp_path / "clone")
    with pytest.raises(v2avg.AverageError, match="the lineage"):
        v2avg.average([states[0], clone], tmp_path / "avg")
    with pytest.raises(v2avg.AverageError, match="twice"):
        v2avg.average([states[0], states[0]], tmp_path / "avg")
    with pytest.raises(v2avg.AverageError, match="at least two"):
        v2avg.average([states[0]], tmp_path / "avg")
    # two fresh runs of one recipe have one recipe and one empty lineage: the directory tells them apart
    twin = _run(tmp_path, name="twin")
    with pytest.raises(v2avg.AverageError, match="run directories"):
        v2avg.average([states[0], twin[1]], tmp_path / "avg")

    def other_store(state: Path) -> None:
        rec = json.loads((state / "state.json").read_text())
        rec["stores"][0]["games"] = rec["stores"][0]["games"] + 1
        (state / "state.json").write_text(json.dumps(rec, indent=1, sort_keys=True))

    again = _run(tmp_path, name="again")
    _rewrite(again[1], other_store)
    with pytest.raises(v2avg.AverageError, match="the stores it was fitted on"):
        v2avg.average(again, tmp_path / "avg")

    def other_tables(state: Path) -> None:
        rec = json.loads((state / "state.json").read_text())
        rec["stores"][0]["encoding"]["cards"] = "0" * 64
        (state / "state.json").write_text(json.dumps(rec, indent=1, sort_keys=True))

    _rewrite(states[2], other_tables)
    with pytest.raises(v2avg.AverageError, match="encoding"):
        v2avg.average(states, tmp_path / "avg")


def test_inputs_that_serve_other_tasks_are_refused_unless_allowed_by_name(tmp_path):
    states = _run(tmp_path)
    task = next(t for t in json.loads((states[0] / "state.json").read_text())["fit"] if t != "value")

    def unserve(state: Path) -> None:
        rec = json.loads((state / "state.json").read_text())
        rec["fit"][task]["served"] = False
        (state / "state.json").write_text(json.dumps(rec, indent=1, sort_keys=True))

    _rewrite(states[0], unserve)
    with pytest.raises(v2avg.AverageError, match="do not serve the same tasks"):
        v2avg.average(states, tmp_path / "avg")
    out = v2avg.average(states, tmp_path / "avg", allow_served_diff=True)
    rec = json.loads((out / "state.json").read_text())
    assert rec["served_differs"] == [task] and rec["fit"][task]["served"] is False
    assert rec["fit"]["value"]["served"] is True


def test_the_script_averages_a_v2_runs_last_iterations(tmp_path, monkeypatch, capsys):
    states = _run(tmp_path, n=4)
    out = tmp_path / "run" / "avg-last3"
    monkeypatch.setattr(sys, "argv", ["avg_ckpts.py", "--out", str(out), "--last", "3", str(tmp_path / "run")])
    avg_ckpts.main()
    assert "iter-0002, iter-0003, iter-0004" in capsys.readouterr().out
    rec = json.loads((out / "state.json").read_text())
    assert [a["iteration"] for a in rec["averaged_from"]] == [2, 3, 4] and states[0].name == "iter-0001"
    monkeypatch.setattr(sys, "argv", ["avg_ckpts.py", "--out", str(tmp_path / "mix.pt"),
                                      str(states[0]), str(tmp_path / "x.pt")])
    with pytest.raises(SystemExit, match="not averaged together"):
        avg_ckpts.main()
