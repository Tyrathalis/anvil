"""Imitation's games read from disk (`anvil.v2.stream`) and the read by task (`anvil.v2.taskread`), O-217."""

from __future__ import annotations

import copy
import itertools
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import torch
import zstandard

from anvil.v2 import batch as B
from anvil.v2 import contract as C
from anvil.v2 import decode, store, stream, taskread, train
from anvil.v2 import sources as S
from tests.test_v2_train import corpus, frames, recipe, record, same_state, small_net, tables


def write_run(at: Path, games: dict[int, list[dict[str, Any]]], workers: int = 2, name: str = "run") -> Path:
    """A run directory whose games are dealt over worker folders, so a folder's order is not the games'."""
    for w in range(workers):
        d = at / name / "workers" / f"inv-{w:04d}"
        d.mkdir(parents=True)
        raw, rows = b"", []
        for g, records in games.items():
            if g % workers == w:
                text = "".join(json.dumps(r) + "\n" for r in records).encode()
                z = zstandard.ZstdCompressor().compress(text)
                rows.append({"g": g, "off": len(raw), "clen": len(z), "rlen": len(text)})
                raw += z
        (d / "v2.zst").write_bytes(raw)
        (d / "v2.idx.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return at / name


@pytest.fixture(scope="module")
def run(tmp_path_factory) -> Path:
    return write_run(tmp_path_factory.mktemp("store"), {f.g: f.records for f in frames(7)})


def ident(s: stream.Stream) -> list[tuple[str, int, int]]:
    return [(s.tracks[i].key, s.tracks[i].seat, e.s) for i, e in s.examples.items()]


def drawn(s: stream.Stream, steps: int, k: int = 8) -> list[Any]:
    return [ident(s) for _ in range(steps) if s.draw(k)]


def losses(net, examples: list[train.Example]) -> list[float]:
    """Each example's surprise and value, read in batches of its reader's own order."""
    out = []
    with torch.no_grad():
        for at in range(0, len(examples), 8):
            part = examples[at:at + 8]
            b = B.collate([e.enc for e in part], [e.steps for e in part])
            got = net(b)
            lp = S.log_policy(got["scores"], b.step_open).gather(1, b.step_label.unsqueeze(1)).squeeze(1)
            out += zip(torch.zeros(len(part), dtype=torch.float64).index_add(0, b.step_pos, -lp).tolist(),
                       got["value"].double().tolist())
    return out


# --- the stream against the reader in memory ---------------------------------------------------


def test_a_pass_meets_every_example_once_with_the_loss_the_reader_in_memory_gives(run):
    r = recipe(block_games=3)
    memory = train.Corpus.from_run(run, tables(), r)
    learned = [e for e in memory.examples if r.learns(e.by, e.weightless, e.drawn)]
    net = small_net().double().eval()
    want = {(memory.tracks[e.track].key, memory.tracks[e.track].seat, e.s): (x, memory.tracks[e.track].score, e.task)
            for e, x in zip(learned, losses(net, learned))}
    assert len(want) == len(learned) > 100
    s = stream.Stream(run, tables(), r, workers=0)
    for pass_ in range(2):
        s.draw(len(learned))
        assert s.place["pass"] == pass_ and Counter(ident(s)) == Counter(list(want))
        examples = list(s.examples.values())
        for key, e, got in zip(ident(s), examples, losses(net, examples)):
            (loss, score, task) = want[key]
            assert got == pytest.approx(loss, rel=1e-9) and s.tracks[e.track].score == score and e.task == task
    assert len(s.met) == 7 and s.skipped == memory.skipped - Counter(no_observation=memory.skipped["no_observation"])


def test_the_trainers_terms_are_the_same_on_a_streams_batch_and_on_the_same_examples_in_memory(run):
    r = recipe(block_games=3)
    memory = train.Corpus.from_run(run, tables(), r)
    at = {(memory.tracks[e.track].key, memory.tracks[e.track].seat, e.s): i for i, e in enumerate(memory.examples)}
    s = stream.Stream(run, tables(), r, workers=0)
    a, b = (train.Trainer(small_net().double(), r, c) for c in (s, memory))
    idx, (one,) = a.terms(0, 0)
    two = b.imitation_terms([at[k] for k in ident(s)])
    assert len(idx) == 8 and all(float(one[k]) == float(two[k]) for k in one)


# --- the order --------------------------------------------------------------------------------


def test_the_draw_is_the_salts_and_no_workers(run):
    r = recipe(block_games=3)
    want = drawn(stream.Stream(run, tables(), r, workers=0), 40)
    for workers in (1, 3):
        s = stream.Stream(run, tables(), r, workers=workers)
        assert drawn(s, 40) == want
        s.close()
    assert drawn(stream.Stream(run, tables(), recipe(block_games=3, salt=1), workers=0), 40) != want
    # taken up at any place, it goes on with the same examples
    s = stream.Stream(run, tables(), r, workers=0)
    drawn(s, 17)
    place = dict(s.place)
    back = stream.Stream(run, tables(), r, workers=0)
    back.seek(place)
    assert drawn(back, 23) == want[17:] and place["at"] > 0


def test_a_stream_reads_no_more_than_one_block_ahead(run, monkeypatch):
    read: list[int] = []
    real = stream.read
    monkeypatch.setattr(stream, "read", lambda row, *a: read.append(row.g) or real(row, *a))
    s = stream.Stream(run, tables(), recipe(block_games=2), workers=0)
    s.draw(1)
    assert len(read) == len(s.blocks(0)[0]) == 2
    assert sorted(g for block in s.blocks(0) for g in block) == list(range(7))


def test_budgets_are_nested_and_follow_the_games_numbers(run, tmp_path):
    small, large = (stream.Stream(run, tables(), recipe(), games=n, workers=0) for n in (3, 5))
    assert [r.g for r in large.rows] == [0, 1, 2, 3, 4] and large.rows[:3] == small.rows
    other = write_run(tmp_path, {f.g: f.records for f in frames(2)}, name="second")
    both = stream.Stream([run, other], tables(), recipe(), games=8, workers=0)
    assert [(r.run, r.g) for r in both.rows][-2:] == [("run", 6), ("second", 0)]
    # a worker's index is still read in its own order by the reader in memory
    assert [f.g for f in store.frames(run)] == [0, 2, 4, 6, 1, 3, 5]


# --- the state ---------------------------------------------------------------------------------


def test_a_streams_clone_continues_identically_whatever_its_workers(run, tmp_path):
    r = recipe(block_games=3, steps=5)
    a = train.Trainer(small_net(), r, stream.Stream(run, tables(), r, workers=0))
    a.iterate(tmp_path / "a")
    taken = a.iterate(tmp_path / "a")
    went_on = a.iterate(tmp_path / "a")
    same = train.clone(taken, tmp_path / "same")
    s = stream.Stream(run, tables(), r, workers=2)
    b_on = train.Trainer.load(same, s, net=small_net(1)).iterate(tmp_path / "same")
    s.close()
    assert same_state(b_on, went_on) and record(b_on) == record(went_on)
    assert (b_on / "steps.jsonl").read_text() == (went_on / "steps.jsonl").read_text()
    assert record(went_on)["place"] != record(taken)["place"]
    new = train.clone(taken, tmp_path / "new", salt=1)
    salted = recipe(block_games=3, steps=5, salt=1)
    d_on = train.Trainer.load(new, stream.Stream(run, tables(), salted, workers=0), net=small_net(1)).iterate(tmp_path / "new")
    assert not same_state(d_on, went_on)
    for other in (stream.Stream(run, tables(), r, games=6, workers=0), corpus(r)):
        with pytest.raises(train.StateError, match="not the stores"):
            train.Trainer.load(taken, other, net=small_net())
    with pytest.raises(train.StateError, match="another recipe"):
        train.Trainer(small_net(), salted, stream.Stream(run, tables(), r, workers=0))


def test_a_bad_game_is_counted_once_and_passed_over(tmp_path):
    games = {f.g: f.records for f in frames(4)}
    bad = copy.deepcopy(games[1])
    next(x for x in bad if x["k"] == "dec" and x.get("obs") and len(x.get("opts", [])) > 1)["opts"][1]["id"] = {"e": 7777}
    run = write_run(tmp_path, {**games, 1: bad, 2: [{"k": "ev"}]})
    s = stream.Stream(run, tables(), recipe(block_games=2), workers=0)
    n = sum(len(g.examples) for g in s.whole())
    drawn(s, 3 * n // 8)
    assert s.place["pass"] >= 2
    assert sorted(k for k, _ in s.refused) == ["run/inv-0000/2", "run/inv-0001/1"]
    assert {k for ids in drawn(s, n // 8) for k, _, _ in ids} == {"run/inv-0000/0", "run/inv-0001/3"}
    empty = write_run(tmp_path, {0: [{"k": "ev"}]}, name="empty")
    with pytest.raises(train.StateError, match="nothing imitation learns"):
        stream.Stream(empty, tables(), recipe(), workers=0).draw(1)


def test_the_outcome_source_is_not_streamed_and_draws_as_it_did(run):
    with pytest.raises(ValueError, match="in memory"):
        stream.Stream(run, tables(), recipe(source="outcome"), workers=0)
    # the reader in memory, pinned: what the outcome source steps on is these games and these figures
    r = recipe(source="outcome", batch=2, steps=3)
    c = corpus(r, teacher=False)
    assert (len(c.examples), len(c.tracks), dict(c.skipped)) == PINNED["corpus"]
    t = train.Trainer(small_net().double(), r, c)
    assert [train.sample(r.salt, 0, k, t._tracks, 2) for k in range(3)] == PINNED["tracks"]
    rows = [t.step() for _ in range(3)]
    assert [row["picks"] for row in rows] == PINNED["picks"]
    assert [row["nll"] for row in rows] == pytest.approx(PINNED["nll"], rel=1e-6)
    assert [row["value"] for row in rows] == pytest.approx(PINNED["value"], rel=1e-6)


# computed by the code before the stream (main at 3865f98)
PINNED: dict[str, Any] = {
    "corpus": (186, 12, {"unstood:undo": 36, "unstood:redo": 30, "unstood:drop:activation_refused": 6,
                         "unlearned:trunc:closed_whole": 6, "no_observation": 24, "unstood:rollback": 6,
                         "unlearned:replay_failed:illegal": 6, "unlearned:reads_hidden": 6}),
    "tracks": [[8, 6], [4, 8], [6, 2]], "picks": [46.0, 46.0, 46.0],
    "nll": [39.5584185879402, 40.133421672303825, 39.65849715104849],
    "value": [4.028708336587994, 4.161228655663278, 4.1307478753650155]}


def test_company_counts_an_examples_own_game_beside_it():
    assert stream.company(["a", "b", "c"]) == 0 and stream.company(["a", "a", "b", "b"]) == 1
    assert stream.company(["a", "a", "a", "b"]) == 1.5


# --- the read by task ----------------------------------------------------------------------------


def test_the_priors_weights_make_the_answers_most_likely():
    """With one menu a kind's weight is its share. With two, the fit is the maximum of the likelihood."""
    w = taskread.fit_weights(Counter({(("pass", "spell"), "pass"): 30, (("pass", "spell"), "spell"): 10}))
    assert w["pass"] == pytest.approx(0.75, abs=1e-6)
    seen = Counter({(("a", "b"), "a"): 30, (("a", "b"), "b"): 10, (("b", "c"), "b"): 5, (("b", "c"), "c"): 20,
                    (("a", "b", "c"), "a"): 6, (("a", "b", "c"), "c"): 9})

    def loss(w: dict[str, float]) -> float:
        return -sum(n * np.log(w[k] / sum(w[o] for o in open_)) for (open_, k), n in seen.items())

    best = taskread.fit_weights(seen)
    for k, f in itertools.product("abc", (0.98, 1.02)):
        assert loss({**best, k: best[k] * f}) > loss(best)


def test_the_prior_has_a_probability_for_every_form():
    cards = [{"id": {"e": i}} for i in range(4)]
    yn = [{"id": {"lit": "no"}}, {"id": {"lit": "yes"}}]
    names = [{"id": {"sy": f"n{i}", "sp": "card"}} for i in range(50)]
    colours = [{"id": {"sy": c, "sp": "color"}} for c in "WUBRG"]
    asks = {
        "one": ({"form": "one", "min": 1, "max": 1, "opts": cards}, {"picks": [2]}, 1 / 4, 1 / 4),
        "set": ({"form": "set", "min": 2, "max": 2, "opts": cards}, {"picks": [1, 3]}, 1 / 12, 1 / 6),
        "order": ({"form": "order", "min": 4, "max": 4, "opts": cards}, {"picks": [0, 1, 2, 3]}, 1.0, 1.0),
        "number": ({"form": "number", "lo": 0, "hi": 9}, {"num": 9}, 1.0, 1.0),
        "yes_no": ({"form": "yes_no", "min": 1, "max": 1, "opts": yn}, {"picks": [1]}, 1.0, 1.0),
        "names": ({"form": "one", "min": 1, "max": 1, "opts": names}, {"picks": [7]}, 1 / 50, 1 / 50),
        "colour": ({"form": "one", "min": 1, "max": 1, "opts": colours}, {"picks": [4]}, 1.0, 1.0)}
    for name, (ask, ans, chance, agrees) in asks.items():
        prior, key = taskread.Prior(), (name, ask["form"])
        seen = taskread.kinds(ask, B.answer_steps(ask, ans, 64))
        prior.count(key, seen)
        prior.fit()
        surprise, got = prior.read(key, seen)
        assert np.exp(-surprise) == pytest.approx(chance), name
        assert got == pytest.approx(agrees), name


def test_the_read_by_task_agrees_with_the_decoder_and_with_the_loss(run):
    r = recipe()
    held = stream.Stream(run, tables(), r, workers=0, asks=True)
    net = small_net().double().eval()
    examples = [e for g in held.whole() for e in g.examples]
    surprise, agrees = taskread.answers(net, examples, r.span)
    assert surprise.tolist() == pytest.approx([x for x, _ in losses(net, examples)], rel=1e-9)

    def teacher(e: train.Example) -> dict[str, Any]:
        if e.ask["form"] != "number":
            return {"picks": [s.label - 1 for s in e.steps if s.label]}
        a, b = e.ask["lo"], e.ask["hi"]
        for s in e.steps:
            a, b = B.number_runs(a, b, r.span)[s.label]
        return {"num": a}

    assert agrees.tolist() == decode.whole_answer_agreement(net, [e.enc for e in examples], [e.ask for e in examples],
                                                            [teacher(e) for e in examples], span=r.span)
    reads = taskread.read(net, held.whole(), r.span, batch=16)
    by = Counter(e.task for e in examples)
    assert {x.task: x.examples for x in reads} == by and [x.examples for x in reads] == sorted(by.values(), reverse=True)
    for x in reads:
        at = [i for i, e in enumerate(examples) if e.task == x.task]
        assert x.surprise == pytest.approx(np.mean([surprise[i] for i in at])) and x.agreement == np.mean([agrees[i] for i in at])
        assert x.agreement_low <= x.agreement and 0 <= x.prior_agreement <= 1 and x.prior_surprise >= 0


def test_a_fitted_network_passes_the_bar_that_a_new_one_does_not(run):
    r = recipe(steps=250, lr=3e-3, block_games=7, batch=16, constant=16.0, value_constant=16.0)
    t = train.Trainer(small_net(), r, stream.Stream(run, tables(), r, workers=0))
    held = stream.Stream(run, tables(), r, workers=0, asks=True)
    before = {x.task: x for x in taskread.read(t.net, held.whole(), r.span)}
    for _ in range(r.steps):
        t.step()
    after = {x.task: x for x in taskread.read(t.net, held.whole(), r.span)}
    # the fixture's games are one game, so a task the prior cannot guess is learned whole
    hard = [k for k, x in after.items() if x.prior_surprise > 0.1 and x.prior_agreement < 0.9]
    assert hard and all(after[k].learned and not before[k].learned for k in hard)


def test_the_bound_takes_a_seats_game_as_one_draw():
    x, group = np.repeat([1.0, 0.0, 1.0, 1.0], 25), np.repeat([0, 1, 2, 3], 25)
    assert taskread.low(x, group) == pytest.approx(0.75 - 1.96 * x.reshape(4, 25)[:, 0].std(ddof=1) / 2)
    assert taskread.low(x, np.arange(100)) > taskread.low(x, group)
    assert C.STORE_SCHEMA == 7


@pytest.mark.parametrize("agreement,prior,surprise,verdict", [
    (0.995, 0.993, 0.03, "copied"), (0.985, 0.993, 0.001, "not copied"), (0.9, 0.5, 0.2, "learned"),
    (0.9, 0.5, 0.6, "not learned"), (0.999, 0.98, 0.6, "not learned")])
def test_a_task_the_teacher_always_answers_the_same_way_has_a_bar_of_its_own(agreement, prior, surprise, verdict):
    r = taskread.TaskRead("a task", 100, 50, agreement, agreement - 0.01, surprise, prior, 1.0, 0.0)
    assert r.verdict == verdict
