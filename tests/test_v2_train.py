"""v2's trainer and the run cloned whole (contracts 4.5, 4.6; `O-098`, `O-044`).

The proof the plan owes is here at a small size: a whole state is written from
the first iteration, a clone with the same salt continues identically, a clone
with a new salt differs in sampling and in fitting, and an optimiser restored
on the GPU takes the step the uninterrupted run takes. Generation is the
engine's and is not in these tests.
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
import statistics

import pytest
import torch

from anvil.v2 import contract as C
from anvil.v2 import encode, store, train
from anvil.v2.net import NetConfig, V2Net

FIXTURE = C.HERE / "fixtures" / "frame.jsonl"


def tables() -> encode.Tables:
    return encode.Tables({"Change the Equation": 0, "Thundering Falls": 1, "Counterspell": 2},
                         {"6263bd32bff0e2ec": 0, "71137e6fc3d17b5a": 1})


def small_net(seed: int = 0) -> V2Net:
    """A small network. The text tables are not a checkpoint's, so they are
    the same for every seed; the seed makes the weights."""
    g = torch.Generator().manual_seed(99)
    card, abil = torch.randn(3, 12, generator=g), torch.randn(2, 12, generator=g)
    torch.manual_seed(seed)
    cfg = NetConfig(d_model=32, n_heads=4, n_layers=2, d_id=8, d_ptr=16, n_cards=3, d_card_text=12,
                    n_abil=2, d_abil=12)
    return V2Net(cfg, card, abil)


def frames(n: int = 6, teacher: bool = True) -> list[store.Frame]:
    """The fixture's game n times over. With `teacher`, the model's answers
    are given as the stock controller's, so an imitation source has picks."""
    recs = [json.loads(ln) for ln in FIXTURE.read_text().splitlines() if ln.strip()]
    out = []
    for g in range(n):
        mine = copy.deepcopy(recs)
        if teacher:
            for r in mine:
                if r["k"] == "ret" and r["by"] == "model":
                    r["by"] = "stock"
                    del r["mdl"]
        if g % 2:
            mine[-1]["winner"] = 1
        out.append(store.Frame("fixture", "w", g, mine))
    return out


def corpus(recipe: train.Recipe, **kw) -> train.Corpus:
    return train.Corpus.from_frames(frames(**kw), tables(), recipe, ref={"run": "fixture"})


def recipe(**kw) -> train.Recipe:
    base = dict(batch=8, steps=3, constant=8.0, value_constant=8.0, lr=1e-2, warmup=4,
                span=8, grad_rows_every=2, chunk=5, max_fallback_share=1.0)
    return train.Recipe(**{**base, **kw})


def same_state(a, b) -> bool:
    return all(train.sha256(a / name) == train.sha256(b / name) for name in ("model.pt", "opt.pt"))


def record(state) -> dict:
    rec = json.loads((state / "state.json").read_text())
    rec["counters"].pop("wall")
    return rec


# --- the corpus and the sampling -----------------------------------------------------------


def test_the_corpus_holds_each_seat_game_in_order_with_its_score():
    r = recipe()
    c = corpus(r)
    assert len(c.tracks) == 12 and sum(t.count for t in c.tracks) == len(c.examples)
    assert [t.score for t in c.tracks[:4]] == [1.0, 0.0, 0.0, 1.0]
    for i, t in enumerate(c.tracks):
        assert all(e.track == i for e in c.examples[t.first:t.first + t.count])
    by = {e.by: e.weightless for e in c.examples}
    assert by["stock"] is False and by["forced"] is True and by["fault"] is True
    assert c.reference()[0]["games"] == 6


def test_a_steps_sample_is_a_function_of_the_salt_and_the_counters():
    pool = list(range(100))
    a = train.sample(3, 2, 5, pool, 16)
    assert a == train.sample(3, 2, 5, pool, 16) and len(set(a)) == 16
    assert a != train.sample(4, 2, 5, pool, 16)
    assert a != train.sample(3, 3, 5, pool, 16) and a != train.sample(3, 2, 6, pool, 16)


# --- fitting -------------------------------------------------------------------------------


def test_imitation_fits_the_teachers_answers():
    # One step's loss is one batch of eight asks and moves with which asks they are: the fit is read on the
    # median of the first steps and of the last.
    # At the other tests' rate of 1e-2 the fit is unstable late; at this one three seeds in three reach zero.
    r = recipe(steps=200, lr=3e-3)
    c = corpus(r)
    t = train.Trainer(small_net(), r, c)
    nll = [t.step()["nll_per_pick"] for _ in range(r.steps)]
    assert statistics.median(nll[-40:]) < statistics.median(nll[:10]) * 0.5
    assert t.fit["value"]["served"] and all(rec["decisions"] > 0 for rec in t.fit.values())
    assert set(t.fit) - {"value"} == {e.task for e in c.examples if t.learns(e) and e.task}


def test_a_corpus_takes_no_outcome_from_a_game_over_the_recipes_shares():
    """`O-193`: the shares are the recipe's. The fixture's seat 0 has faults among its choices."""
    loose, tight = (corpus(recipe(max_fallback_share=x), n=1, teacher=False) for x in (1.0, 0.0))
    assert [t.score for t in loose.tracks] == [1.0, 0.0] and tight.tracks[0].score is None
    assert tight.skipped["outcome_void:fallback"] >= 1 and not loose.skipped["outcome_void:fallback"]
    assert len(tight.examples) == len(loose.examples)
    assert 0 not in train.Trainer(small_net(), recipe(source="outcome", max_fallback_share=0.0), tight)._tracks
    with pytest.raises(ValueError):
        recipe(max_handover_share=1.5)
    # an answer that was not drawn at temperature 1 has no ratio the outcome could use
    hot = frames(1, teacher=False)
    for x in hot[0].records:
        if "mdl" in x:
            x["mdl"]["temp"] = 0.5
    warm = train.Corpus.from_frames(hot, tables(), recipe(), ref={"run": "fixture"})
    assert warm.skipped["not_drawn_at_temperature_one"] > 0
    assert train.Trainer(small_net(), recipe(source="outcome"), warm)._tracks == []
    assert any(not e.chosen for e in loose.examples) and all(e.weightless for e in loose.examples if not e.chosen)


def test_the_outcome_source_steps_on_whole_games_in_order():
    r = recipe(source="outcome", batch=2, steps=2, entropy_coef=0.01, entropy_floor=0.5)
    c = corpus(r, teacher=False)
    t = train.Trainer(small_net(), r, c)
    before = {k: v.clone() for k, v in t.net.state_dict().items()}
    row = t.step()
    assert row["picks"] > 0 and "policy" in row and "value" in row and "entropy" in row
    assert any(not torch.equal(v, before[k]) for k, v in t.net.state_dict().items())
    # a game cut for memory is the same step however it is cut
    grads = []
    for chunk in (3, 50):
        rr = recipe(source="outcome", batch=2, steps=2, chunk=chunk)
        tt = train.Trainer(small_net().double(), rr, c)
        tt.step()
        grads.append(torch.cat([p.grad.flatten() for p in tt.net.parameters() if p.grad is not None]))
    assert torch.allclose(grads[0], grads[1], atol=1e-10)


def test_the_outcome_source_refuses_a_store_without_the_generators_probabilities():
    r = recipe(source="outcome", batch=2)
    c = corpus(r, teacher=False)
    for e in c.examples:
        e.mu_logp = None
    with pytest.raises(train.StateError, match="no probability"):
        train.Trainer(small_net(), r, c).step()


def test_a_recipe_names_a_source_the_trainer_has():
    with pytest.raises(ValueError, match="no step"):
        train.Recipe(source="engine")


# --- the gradient-norm rows ------------------------------------------------------------------


def test_gradient_norm_rows_hold_every_family_for_every_term_on_the_whole_batch():
    r = recipe(grad_rows_every=1)
    t = train.Trainer(small_net().double(), r, corpus(r))
    idx = train.sample(r.salt, 0, 0, t._decisions, r.batch)
    t.step()
    rows = {row["term"]: row for row in t.rows}
    assert set(rows) == {"policy", "value"}
    families = t.net.families()
    for row in rows.values():
        assert set(families) <= set(row)
    assert rows["policy"]["value"] == 0.0 and rows["policy"]["alloc"] == 0.0
    assert rows["policy"]["scorer"] > 0 and rows["policy"]["trunk"] > 0 and rows["policy"]["leaves"] > 0
    assert rows["value"]["value"] > 0 and rows["value"]["scorer"] == 0.0 and rows["value"]["trunk"] > 0
    # each term's norm is the term's own gradient on the same whole batch
    fresh = train.Trainer(small_net().double(), r, corpus(r))
    terms = fresh.imitation_terms(idx)
    for term in ("policy", "value"):
        grads = torch.autograd.grad(terms[term], fresh.net.families()["trunk"],
                                    retain_graph=True, allow_unused=True)
        norm = sum(float(g.pow(2).sum()) for g in grads if g is not None) ** 0.5
        assert rows[term]["trunk"] == pytest.approx(norm, rel=1e-9)


def test_the_value_stop_gradient_switch_reaches_the_trainers_rows():
    r = recipe(grad_rows_every=1, value_stopgrad=True)
    t = train.Trainer(small_net().double(), r, corpus(r))
    t.step()
    rows = {row["term"]: row for row in t.rows}
    assert rows["value"]["value"] > 0
    assert rows["value"]["trunk"] == 0.0 and rows["value"]["leaves"] == 0.0


# --- the whole state and the clone -----------------------------------------------------------


def test_a_whole_state_is_written_from_the_first_iteration(tmp_path):
    r = recipe()
    t = train.Trainer(small_net(), r, corpus(r))
    state = t.iterate(tmp_path / "run")
    assert state.name == "iter-0001" and train.latest(tmp_path / "run") == state
    manifest = train.check_manifest(state)
    assert set(manifest["reads"]) == {"model.pt", "opt.pt", "state.json"}
    rec = json.loads((state / "state.json").read_text())
    for key in ("recipe", "net", "counters", "schedule", "fit", "guards", "stores"):
        assert key in rec
    assert rec["counters"]["iteration"] == 1 and rec["counters"]["step"] == r.steps
    assert rec["counters"]["wall"] > 0 and rec["stores"][0]["games"] == 6
    assert (state / "grad_norms.jsonl").read_text().count("\n") == 4     # two steps, two terms
    with pytest.raises(train.StateError, match="never rewritten"):
        t.counters["iteration"] -= 1
        t.iterate(tmp_path / "run")


def test_a_state_that_is_not_whole_is_refused(tmp_path):
    r = recipe()
    c = corpus(r)
    state = train.Trainer(small_net(), r, c).iterate(tmp_path / "run")
    other = train.Corpus.from_frames(frames(4), tables(), r, ref={"run": "fixture"})
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(state, other, net=small_net())
    with open(state / "opt.pt", "ab") as f:
        f.write(b"x")
    with pytest.raises(train.StateError, match="not the file"):
        train.Trainer.load(state, c, net=small_net())
    (state / train.MANIFEST).unlink()
    with pytest.raises(train.StateError, match="no manifest"):
        train.Trainer.load(state, c, net=small_net())
    assert train.latest(tmp_path / "run") is None


def _clone_proof(tmp_path, device: str, source: str = "imitation"):
    r = recipe(source=source, batch=4 if source == "imitation" else 2)
    c = corpus(r, teacher=source == "imitation")
    a = train.Trainer(small_net(), r, c, device)
    a.iterate(tmp_path / "a")
    taken = a.iterate(tmp_path / "a")                       # the clone is taken at iteration 2
    went_on = a.iterate(tmp_path / "a")                     # the run itself goes on to 3

    same = train.clone(taken, tmp_path / "same")
    assert same_state(same, taken) and record(same) == record(taken)
    b = train.Trainer.load(same, c, device, net=small_net(1))
    b_on = b.iterate(tmp_path / "same")
    assert same_state(b_on, went_on), "a clone with the same salt did not continue identically"
    assert record(b_on) == record(went_on)
    assert (b_on / "steps.jsonl").read_text() == (went_on / "steps.jsonl").read_text()
    assert json.loads((b_on / train.LINEAGE).read_text())[0]["salt"] is None

    new = train.clone(taken, tmp_path / "new", salt=r.salt + 1)
    assert same_state(new, taken) and record(new)["recipe"]["salt"] == r.salt + 1
    d = train.Trainer.load(new, c, device, net=small_net(1))
    pool = d._decisions if source == "imitation" else d._tracks
    drawn = [train.sample(tr.recipe.salt, 2, k, pool, tr.recipe.batch) for tr in (b, d) for k in range(r.steps)]
    assert drawn[:r.steps] != drawn[r.steps:], "a new salt drew the same positions"
    d_on = d.iterate(tmp_path / "new")
    assert not same_state(d_on, went_on), "a clone with a new salt fitted the same network"
    assert record(d_on)["counters"]["step"] == record(went_on)["counters"]["step"]
    assert json.loads((d_on / train.LINEAGE).read_text())[0]["salt"] == r.salt + 1


def test_a_clone_with_the_same_salt_continues_identically_and_a_new_salt_differs(tmp_path):
    _clone_proof(tmp_path, "cpu")


def test_the_clone_proof_holds_for_the_outcome_recipe(tmp_path):
    _clone_proof(tmp_path, "cpu", source="outcome")


@pytest.mark.skipif(not torch.cuda.is_available(), reason="no GPU")
def test_an_optimiser_restored_on_the_gpu_takes_the_uninterrupted_runs_step(tmp_path):
    """`O-044`: the restored optimiser's state is on the device and its first
    step is the step the run that was never stopped takes."""
    was = torch.are_deterministic_algorithms_enabled()
    torch.use_deterministic_algorithms(True)
    try:
        _clone_proof(tmp_path, "cuda")
        r = recipe()
        c = corpus(r)
        t = train.Trainer(small_net(), r, c, "cuda")
        state = t.iterate(tmp_path / "g")
        back = train.Trainer.load(state, c, "cuda", net=small_net(1))
        fresh = train.Trainer(small_net(), r, c, "cuda")
        fresh.step()
        for p_back, p_fresh in zip(back.net.parameters(), fresh.net.parameters()):
            for key, v in fresh.opt.state[p_fresh].items():        # each part where a fresh one keeps it
                assert back.opt.state[p_back][key].device == v.device, key
        moments = [v for s in back.opt.state.values() for v in s.values() if v.dim()]
        assert moments and all(m.device.type == "cuda" for m in moments)
    finally:
        torch.use_deterministic_algorithms(was)


# --- a state that is not whole, after the outside review of 12-17 (finding 2) ------------------


def test_a_manifest_does_not_say_for_itself_what_a_state_must_hold(tmp_path):
    r = recipe()
    c = corpus(r)
    t = train.Trainer(small_net(), r, c)
    first = t.iterate(tmp_path / "run")
    second = t.iterate(tmp_path / "run")

    def broken(name: str, change) -> None:
        state = tmp_path / name / second.name
        state.parent.mkdir()
        shutil.copytree(second, state)
        change(state)
        with pytest.raises(train.StateError):
            train.Trainer.load(state, c, net=small_net())

    def manifest(state, edit) -> None:
        m = json.loads((state / train.MANIFEST).read_text())
        edit(m)
        (state / train.MANIFEST).write_text(json.dumps(m))

    # another iteration's checkpoint under a manifest that names nothing
    def swap_and_empty(state):
        (state / "model.pt").write_bytes((first / "model.pt").read_bytes())
        manifest(state, lambda m: m.update(files={}, reads=[]))

    def drop_opt(state):
        (state / "opt.pt").write_bytes((first / "opt.pt").read_bytes())
        manifest(state, lambda m: (m["files"].pop("opt.pt"), m["reads"].remove("opt.pt")))

    def truncate(state):
        (state / "opt.pt").write_bytes((state / "opt.pt").read_bytes()[:100])
        manifest(state, lambda m: m["files"].update({"opt.pt": train.sha256(state / "opt.pt")}))

    broken("empty", swap_and_empty)
    broken("dropped", drop_opt)
    broken("truncated", truncate)                 # the hash is the file's, and the file does not read
    broken("garbled", lambda state: (state / train.MANIFEST).write_text("[]"))
    train.Trainer.load(second, c, net=small_net())          # the untouched state still loads


def test_a_corpus_encoded_with_other_tables_or_another_window_is_not_the_states_corpus(tmp_path):
    r = recipe()
    c = corpus(r)
    state = train.Trainer(small_net(), r, c).iterate(tmp_path / "run")
    other_tables = encode.Tables({"Counterspell": 0, "Thundering Falls": 1, "Change the Equation": 2},
                                 {"71137e6fc3d17b5a": 0, "6263bd32bff0e2ec": 1})
    permuted = train.Corpus.from_frames(frames(), other_tables, r, ref={"run": "fixture"})
    assert len(permuted.examples) == len(c.examples)
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(state, permuted, net=small_net())
    windowed = train.Corpus.from_frames(frames(), tables(), recipe(max_history=3), ref={"run": "fixture"})
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(state, windowed, net=small_net())
    narrow = train.Corpus.from_frames(frames(), tables(), r, limits=encode.Limits(span=8, tokens=4096),
                                      ref={"run": "fixture"})
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(state, narrow, net=small_net())


def test_a_network_and_a_corpus_of_different_tables_do_not_start_a_run():
    r = recipe()
    big = encode.Tables({f"card {i}": i for i in range(9)}, {"6263bd32bff0e2ec": 0})
    c = train.Corpus.from_frames(frames(), big, r, ref={"run": "fixture"})
    with pytest.raises(train.StateError, match="larger than the network"):
        train.Trainer(small_net(), r, c)
    named = encode.Tables(tables().card_row, tables().abil_row, card_stem="tables/a", abil_stem="tables/x")
    c = train.Corpus.from_frames(frames(), named, r, ref={"run": "fixture"})
    net = small_net()
    net.cfg = dataclasses.replace(net.cfg, card_stem="tables/b", abil_stem="tables/x")
    with pytest.raises(train.StateError, match="encoded against tables/a"):
        train.Trainer(net, r, c)
