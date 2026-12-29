"""v2's trainer and the run cloned whole (contracts 4.5, 4.6; `O-098`, `O-044`).

The proof the plan owes is here at a small size: a whole state is written from
the first iteration, a clone with the same salt continues identically, a clone
with a new salt differs in sampling and in fitting, and an optimiser restored
on the GPU takes the step the uninterrupted run takes. Generation is the
engine's and is not in these tests.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import statistics

import pytest
import torch

from anvil.v2 import average, encode, train
from tests._v2_runs import corpus, frames, recipe, same_state, small_net, state_record, tables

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


def test_an_imitation_batch_is_the_same_step_however_it_is_cut():
    grads = []
    for chunk in (1, 3, 50):
        r = recipe(chunk=chunk)
        c = corpus(r)
        t = train.Trainer(small_net().double(), r, c)
        idx = train.sample(r.salt, 0, 0, t._decisions, r.batch)
        parts = t.by_length(idx)
        assert sorted(i for p in parts for i in p) == sorted(idx) and max(map(len, parts)) <= chunk
        row = t.step()
        grads.append(torch.cat([p.grad.flatten() for p in t.net.parameters() if p.grad is not None]))
        assert row["picks"] == sum(len(c.examples[i].steps) for i in idx)
    assert torch.allclose(grads[0], grads[2], atol=1e-10) and torch.allclose(grads[1], grads[2], atol=1e-10)


def test_a_step_on_a_gradient_that_is_no_number_is_refused(tmp_path):
    r = recipe()
    t = train.Trainer(small_net(), r, corpus(r))
    t.iterate(tmp_path)
    with torch.no_grad():
        next(t.net.parameters()).view(-1)[0] = float("nan")
    before = {k: v.clone() for k, v in t.net.state_dict().items()}
    with pytest.raises(train.StateError, match="norm is nan"):
        t.iterate(tmp_path)
    assert all(torch.equal(v, before[k]) or v.isnan().any() for k, v in t.net.state_dict().items())
    assert [p.name for p in tmp_path.iterdir()] == ["iter-0001"]


def test_a_batch_of_long_positions_is_cut_by_its_tokens(monkeypatch):
    r = recipe(batch=16, chunk=8)
    c = corpus(r)
    idx = list(range(16))
    size = [c.examples[i].enc.n_tok for i in idx]
    t = train.Trainer(small_net().double(), r, c)
    assert [len(p) for p in t.by_length(idx)] == [8, 8]
    whole = t.step()
    limit = 3 * max(size)
    monkeypatch.setattr(train, "PART_TOKENS", limit)
    parts = t.by_length(idx)
    assert sorted(i for p in parts for i in p) == idx and len(parts) > 2
    assert all(len(p) * max(size[i] for i in p) <= limit for p in parts)
    cut = train.Trainer(small_net().double(), r, c).step()
    assert cut == pytest.approx(whole, rel=1e-9)
    monkeypatch.setattr(train, "PART_TOKENS", 1)
    assert [len(p) for p in t.by_length(idx)] == [1] * 16, "a position over the limit is a part alone"


def test_the_step_is_clipped_and_its_rows_are_not():
    rows, moved = [], []
    for clip in (1e9, 1e-3):
        r = recipe(grad_clip=clip, grad_rows_every=1)
        t = train.Trainer(small_net().double(), r, corpus(r))
        t.step()
        rows.append(t.rows)
        moved.append(sum(float(p.grad.pow(2).sum()) for p in t.net.parameters() if p.grad is not None) ** 0.5)
    assert rows[0] == rows[1] and moved[0] > 1e-2 and moved[1] == pytest.approx(1e-3, rel=1e-3)


def test_the_value_heads_gradient_is_clipped_apart():
    got = {}
    for name, coef, apart in (("one", 50.0, False), ("apart", 50.0, True), ("no value", 0.0, True)):
        r = recipe(grad_clip=1e-3, clip_apart=apart, value_coef=coef)
        t = train.Trainer(small_net().double(), r, corpus(r))
        t.step()
        value = {id(p) for p in t.net.families()["value"]}
        got[name] = [torch.cat([p.grad.flatten() for p in t.net.parameters()
                                if p.grad is not None and (id(p) in value) == own] or [torch.zeros(1)]) for own in (False, True)]
    norms = {k: [float(g.norm()) for g in v] for k, v in got.items()}
    assert norms["one"][0] < 0.9e-3 and norms["apart"] == pytest.approx([1e-3, 1e-3], rel=1e-3)
    assert torch.allclose(got["apart"][0], got["no value"][0], atol=1e-12), "the value loss moves nothing but its head"


def test_the_rate_is_held_and_then_falls_to_zero():
    r = recipe(lr=1.0, warmup=2, cool_from=6, cool_to=10)
    t = train.Trainer(small_net(), r, corpus(r))
    assert [t.lr_at(i) for i in range(12)] == [0.5, 1, 1, 1, 1, 1, 1, 0.75, 0.5, 0.25, 0, 0]
    for bad in ({"cool_from": 5}, {"cool_from": 5, "cool_to": 5}):
        with pytest.raises(ValueError, match="falls"):
            recipe(**bad)


def test_a_set_is_learned_in_any_order():
    placed, drawn = (corpus(recipe(any_order=on)) for on in (False, True))
    moved = 0
    for a, b in zip(placed.examples, drawn.examples):
        one, two = [s.label for s in a.steps], [s.label for s in b.steps]
        moved += one != two
        assert one == two or (a.ask["form"] == "set" and sorted(one) == sorted(two))
        for i, s in enumerate(b.steps):
            later = [x.label for x in b.steps[i + 1:] if x.label != 0]
            assert s.right == (later if a.ask["form"] == "set" and s.label != 0 else [])
    assert moved > 0
    r = recipe(any_order=True)
    t = train.Trainer(small_net(), r, drawn)
    row = t.step()
    assert 0 < row["nll"] < train.Trainer(small_net(), recipe(), drawn).step()["nll"]


def test_a_game_with_no_outcome_teaches_the_value_nothing():
    grads = []
    for score in (0.0, None):
        r = recipe(source="imitation")
        c = corpus(r)
        for track in c.tracks:
            track.score = score
        t = train.Trainer(small_net().double(), r, c)
        grads.append(t.step()["value"])
    assert grads[0] > 0 and grads[1] == 0


def test_a_set_is_learned_in_the_views_order_whatever_order_it_was_picked_in():
    recs = [e for e in corpus(recipe()).examples if e.ask["form"] == "set" and sum(s.label != 0 for s in e.steps) > 1]
    assert recs and all([s.label for s in e.steps if s.label] == sorted(s.label for s in e.steps if s.label) for e in recs)


def test_a_network_is_read_with_the_text_tables_it_was_fitted_on(tmp_path):
    from safetensors.torch import save_file
    stem = tmp_path / "cards"
    save_file({"embeddings": torch.ones(2, 3)}, f"{stem}.safetensors")
    rec = {"net": {"card_stem": str(stem), "abil_stem": ""},
           "stores": [{"encoding": {"card_stem_sha256": train.embeddings_sha256(str(stem)), "abil_stem_sha256": None}}]}
    train.check_texts(rec)
    save_file({"embeddings": torch.zeros(2, 3)}, f"{stem}.safetensors")
    with pytest.raises(train.StateError, match="not the table"):
        train.check_texts(rec)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="half precision is on a GPU")
def test_half_precision_is_imitations_and_the_trunks_alone():
    seen = []
    for kw in ({}, {"half_trunk": False}, {"source": "outcome", "batch": 2}):
        r = recipe(**kw)
        t = train.Trainer(small_net(), r, corpus(r, teacher="source" not in kw), "cuda")
        dict(t.net.named_modules())["trunk.layers.0.linear1"].register_forward_hook(lambda _m, _i, out: seen.append(out.dtype))
        t.net.key[0].register_forward_hook(lambda _m, _i, out: seen.append(out.dtype))
        t.step()
        assert all(p.dtype == torch.float32 for p in t.net.parameters())
        trunk, key = set(seen[::2]), set(seen)
        want = {torch.bfloat16, torch.float32} if not kw else {torch.float32}
        assert key == want and (trunk == {torch.bfloat16} if not kw else True)
        seen.clear()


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
        rr = recipe(source="outcome", batch=2, steps=2, chunk=chunk, value_pull=0.3)
        tt = train.Trainer(small_net().double(), rr, c)
        tt.step()
        grads.append(torch.cat([p.grad.flatten() for p in tt.net.parameters() if p.grad is not None]))
    assert torch.allclose(grads[0], grads[1], atol=1e-10)


def test_an_iteration_of_the_outcome_learns_from_each_game_once(tmp_path):
    r = recipe(source="outcome", batch=3, steps=99)
    c = corpus(r, teacher=False)
    t = train.Trainer(small_net(), r, c)
    want = train.deal(r.salt, 0, t._tracks, 3)
    assert sorted(i for part in want for i in part) == t._tracks and [len(p) for p in want] == [3, 3]
    assert want != train.deal(r.salt, 1, t._tracks, 3) and want != train.deal(r.salt + 1, 0, t._tracks, 3)
    state = t.iterate(tmp_path)
    met = [json.loads(ln) for ln in (state / train.MET).read_text().splitlines()]
    order = [(c.tracks[i].key, c.tracks[i].seat) for part in want for i in part]
    assert [(m["game"], m["seat"]) for m in met] == order and t.counters["step"] == 2
    # the first step's games are read by the network the iteration began with
    fresh = train.Trainer(small_net(), r, c)
    fresh._trace(c.tracks[want[0][0]])
    row = fresh.met[0]
    assert {k: v for k, v in met[0].items() if k != "step"} == pytest.approx({k: v for k, v in row.items() if k != "step"})
    assert row["against"] == "stock" and 0 < row["value"] < 1 and row["ratio_sq"] >= row["kl"] ** 2
    for _ in range(2):
        t.step()
    with pytest.raises(train.StateError, match="each of its games once"):
        t.step()


def test_a_values_error_adds_no_gain():
    """A ratio less one has mean zero over the draws of the policy that made them, whatever the policy is now."""
    r = recipe(source="outcome", batch=2)
    t = train.Trainer(small_net(), r, corpus(r, n=1, teacher=False))
    g = torch.Generator().manual_seed(0)
    old, new = (torch.log_softmax(torch.randn(6, generator=g, dtype=torch.float64), 0) for _ in range(2))
    draws = torch.multinomial(old.exp(), 200000, replacement=True, generator=g)
    ones = torch.ones(len(draws), dtype=torch.bool)
    t._meet(t.corpus.tracks[0], [], torch.zeros(len(draws)), (new - old)[draws], torch.full((len(draws),), -0.2), ones, ones)
    assert abs(t.met[0]["gain"]) / len(draws) < 0.005 and t.met[0]["kl"] > 0.1


def test_the_outcome_learns_from_an_answer_the_engine_undid():
    r = recipe(source="outcome", batch=2)
    c = corpus(r, n=1, teacher=False)
    undone = [e for e in c.examples if not e.stood]
    assert undone and all(e.by == "model" for e in undone) and any(r.learns(e.by, e.weightless, e.drawn) for e in undone)
    t = train.Trainer(small_net(), r, c)
    drew = sum(len(e.steps) for i in t._tracks for e in c.examples[c.tracks[i].first:c.tracks[i].first + c.tracks[i].count]
               if t.learns(e))
    assert t.step()["picks"] == drew


def test_the_value_heads_rate_is_its_own(tmp_path):
    r = recipe(source="outcome", batch=2, lr=1e-3, value_lr=1e-5, warmup=2)
    c = corpus(r, teacher=False)
    start = {k: v.clone() for k, v in small_net().state_dict().items()}
    t = train.Trainer(small_net(), r, c)
    t.step()                                                # Adam's first step moves a weight by about the rate
    value = {id(p) for p in t.net.families()["value"]}
    moved = {own: max(float((p.detach() - start[k]).abs().max()) for k, p in t.net.named_parameters() if (id(p) in value) == own)
             for own in (True, False)}
    assert moved[True] == pytest.approx(5e-6, rel=0.05) and moved[False] == pytest.approx(5e-4, rel=0.05)
    held = [p for g in t.opt.param_groups for p in g["params"]]
    assert len(held) == len({id(p) for p in held}) == len(list(t.net.parameters()))
    state = t.iterate(tmp_path)
    back = train.Trainer.load(state, c, net=small_net(1))
    assert back.heights == [1e-3, 1e-5] and len(back.opt.param_groups) == 2


def test_an_outcome_run_goes_on_to_games_it_has_not_read(tmp_path):
    r = recipe(source="outcome", batch=6)
    def games(name: str, tables_=None) -> train.Corpus:
        return train.Corpus.from_frames(frames(teacher=False), tables_ or tables(), r, ref={"run": name})
    a, b = games("a"), games("b")
    one = train.Trainer(small_net(), r, a).iterate(tmp_path / "run")
    two = train.Trainer.load(one, b, net=small_net()).iterate(tmp_path / "run")
    assert [s["run"] for s in state_record(two)["stores"]] == ["a", "b"]
    three = train.Trainer.load(two, b, net=small_net())          # the stores of its last iteration are still its own
    assert [s["run"] for s in three.state_record()["stores"]] == ["a", "b"]
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(two, a, net=small_net())             # an old store is not learned from again
    with pytest.raises(train.StateError, match="not the stores"):
        train.Trainer.load(one, games("c", encode.Tables({}, {})), net=small_net())       # nor one encoded otherwise
    mean = average.average([one, two], tmp_path / "mean")
    assert [s["run"] for s in state_record(mean)["stores"]] == ["a", "b"]


def test_the_outcome_source_refuses_a_store_without_the_generators_probabilities():
    r = recipe(source="outcome", batch=2)
    c = corpus(r, teacher=False)
    for e in c.examples:
        e.mu_logp = None
    with pytest.raises(train.StateError, match="no probability"):
        train.Trainer(small_net(), r, c).step()


def test_an_outcome_pass_holds_no_more_tokens_than_the_card_does(monkeypatch):
    r = recipe(source="outcome", batch=2, value_pull=0.3)
    c = corpus(r, teacher=False)
    steps, seen, forward = [], [], train.Trainer._forward
    monkeypatch.setattr(train.Trainer, "_forward", lambda self, idx: (
        seen.append(len(idx) * max(self.corpus.examples[i].enc.n_tok for i in idx)), forward(self, idx))[1])
    limit = 2 * max(e.enc.n_tok for e in c.examples)
    for most in (train.PART_TOKENS, limit):
        monkeypatch.setattr(train, "PART_TOKENS", most)
        seen.clear()
        t = train.Trainer(small_net().double(), r, c)
        t.step()
        assert max(seen) <= most
        steps.append(torch.cat([p.grad.flatten() for p in t.net.parameters() if p.grad is not None]))
    assert torch.allclose(steps[0], steps[1], atol=1e-10)


def test_the_pull_moves_the_value_alone_and_only_over_whole_games():
    with pytest.raises(ValueError, match="pulled over whole"):
        recipe(value_pull=0.3)
    moved = {}
    for pull in (0.0, 0.3):
        r = recipe(source="outcome", batch=2, value_pull=pull)
        t = train.Trainer(small_net().double(), r, corpus(r, teacher=False))
        assert ("pull" in t.step()) == bool(pull)
        moved[pull] = {name: [p.grad for p in ps] for name, ps in t.net.families().items()}
    same = {name: all((a is None and b is None) or (a is not None and b is not None and torch.equal(a, b))
                      for a, b in zip(moved[0.0][name], moved[0.3][name])) for name in moved[0.0]}
    assert same == {"leaves": True, "trunk": True, "scorer": True, "value": False, "alloc": True}


def test_imitation_can_leave_the_value_to_a_fit_of_its_own():
    r = recipe(value_coef=0.0, grad_rows_every=1)
    t = train.Trainer(small_net(), r, corpus(r))
    assert "value" not in t.step() and t.fit["value"]["served"] is False
    assert all(p.grad is None for p in t.net.families()["value"])


def test_a_recipe_names_a_source_the_trainer_has():
    with pytest.raises(ValueError, match="no step"):
        train.Recipe(source="engine")


# --- the gradient-norm rows ------------------------------------------------------------------


def test_gradient_norm_rows_hold_every_family_for_every_term_on_the_whole_batch():
    r = recipe(grad_rows_every=1, value_stopgrad=False)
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
    assert same_state(same, taken) and state_record(same) == state_record(taken)
    b = train.Trainer.load(same, c, device, net=small_net(1))
    b_on = b.iterate(tmp_path / "same")
    assert same_state(b_on, went_on), "a clone with the same salt did not continue identically"
    assert state_record(b_on) == state_record(went_on)
    assert (b_on / "steps.jsonl").read_text() == (went_on / "steps.jsonl").read_text()
    assert json.loads((b_on / train.LINEAGE).read_text())[0]["salt"] is None

    new = train.clone(taken, tmp_path / "new", salt=r.salt + 1)
    assert same_state(new, taken) and state_record(new)["recipe"]["salt"] == r.salt + 1
    d = train.Trainer.load(new, c, device, net=small_net(1))
    drawn = [[train.sample(tr.recipe.salt, 2, k, tr._decisions, tr.recipe.batch) for k in range(r.steps)] if source == "imitation"
             else train.deal(tr.recipe.salt, 2, tr._tracks, tr.recipe.batch) for tr in (b, d)]
    assert drawn[0] != drawn[1], "a new salt drew the same positions"
    d_on = d.iterate(tmp_path / "new")
    assert not same_state(d_on, went_on), "a clone with a new salt fitted the same network"
    assert state_record(d_on)["counters"]["step"] == state_record(went_on)["counters"]["step"]
    assert json.loads((d_on / train.LINEAGE).read_text())[0]["salt"] == r.salt + 1


def test_a_clone_may_go_on_with_a_changed_recipe_and_says_so(tmp_path):
    r = recipe()
    taken = train.Trainer(small_net(), r, corpus(r)).iterate(tmp_path / "a")
    new = train.clone(taken, tmp_path / "b", changes={"clip_apart": True})
    changed = dataclasses.replace(r, clip_apart=True)
    assert train.Trainer.load(new, corpus(changed), net=small_net(1)).recipe == changed
    assert json.loads((new / train.LINEAGE).read_text())[-1]["changes"] == {"clip_apart": True}
    with pytest.raises(TypeError):
        train.clone(taken, tmp_path / "c", changes={"no_such_field": 1})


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


# --- a run started from another's network --------------------------------------------------


def test_a_run_starts_from_a_network_with_its_own_optimiser_and_the_tasks_its_read_lets_it_play(tmp_path):
    first = recipe(steps=40)
    taken = train.Trainer(small_net(), first, corpus(first)).iterate(tmp_path / "rung")
    fit = state_record(taken)["fit"]
    kept, *others = sorted(set(fit) - {"value"})
    read = tmp_path / "read.json"

    def says(manifest: str) -> None:
        read.write_text(json.dumps({"manifest_sha256": manifest, "plays": {t: "learned" for t in others} | {kept: "no: not learned"}}))

    r = recipe(source="outcome", batch=2)
    games = corpus(r, teacher=False)
    says("another")
    with pytest.raises(train.StateError, match="another state"):
        train.Trainer.start(taken, read, r, games)
    says(train.sha256(taken / train.MANIFEST))
    t = train.Trainer.start(taken, read, r, games)
    old = torch.load(taken / "model.pt", weights_only=True)
    assert all(torch.equal(v, old[k]) for k, v in t.net.state_dict().items())
    assert t.counters["step"] == 0 and not t.opt.state and t.lr_at(0) == r.lr / r.warmup

    # Whatever the run draws, a task the read withheld stays withheld, over an iteration, a restart and an average.
    t._count(t._tracks)
    assert not t.fit[kept]["served"]
    states = [t.iterate(tmp_path / "main")]
    again = train.Trainer.load(states[0], games)
    assert again.guards == t.guards and again.lineage[0]["started"]
    states.append(again.iterate(tmp_path / "main"))
    mean = average.average(states, tmp_path / "mean")
    for s in (*states, mean):
        got = state_record(s)
        # a task met only in the main run, which no read has spoken for, is withheld as well
        assert {t for t, f in got["fit"].items() if f["served"]} == {*others, "value"} and got["guards"] == t.guards


def test_a_task_no_read_spoke_for_is_not_played_by_a_started_run():
    r = recipe(source="outcome", batch=2)
    t = train.Trainer(small_net(), r, corpus(r, teacher=False))
    t.guards = {"approval": {}}
    t._count(t._tracks)
    assert t.fit and not any(f["served"] for task, f in t.fit.items() if task != "value")
