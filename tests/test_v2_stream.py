"""Imitation's games read from disk (`anvil.v2.stream`) and the read by task (`anvil.v2.taskread`), O-217."""

from __future__ import annotations

import copy
import itertools
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import torch

from anvil.v2 import batch as B
from anvil.v2 import contract as C
from anvil.v2 import decode, store, stream, taskread, train
from anvil.v2 import sources as S
from tests._v2_runs import (
    corpus,
    frames,
    recipe,
    same_state,
    small_net,
    state_record,
    tables,
    write_worker,
)


def write_run(at: Path, games: dict[int, list[dict[str, Any]]], workers: int = 2, name: str = "run") -> Path:
    """A run directory whose games are dealt over worker folders, so a folder's order is not the games'."""
    for w in range(workers):
        write_worker(at / name, f"inv-{w:04d}", [(g, records) for g, records in games.items() if g % workers == w])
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
    memory = stream.gather([run], tables(), r)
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
    assert len(s.met) == 7 and s.skipped == memory.skipped


def test_the_trainers_terms_are_the_same_on_a_streams_batch_and_on_the_same_examples_in_memory(run):
    r = recipe(block_games=3, chunk=8)
    memory = stream.gather([run], tables(), r)
    at = {(memory.tracks[e.track].key, memory.tracks[e.track].seat, e.s): i for i, e in enumerate(memory.examples)}
    s = stream.Stream(run, tables(), r, workers=0)
    a, b = (train.Trainer(small_net().double(), r, c) for c in (s, memory))
    idx, (one,) = a.terms(0, 0)
    (cut,) = b.by_length([at[k] for k in ident(s)])
    two = b.imitation_terms(cut)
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


def test_a_tasks_share_is_drawn_and_every_other_task_is_whole(run):
    whole = stream.Stream(run, tables(), recipe(block_games=3), workers=0)
    count = [Counter(e.task for g in whole.whole() for e in g.examples)]
    common = count[0].most_common(1)[0][0]
    r = recipe(block_games=3, shares=f"{common}=0.5")
    s = stream.Stream(run, tables(), r, workers=0)
    seen: list[set] = []
    for p in (0, 1):
        n: Counter = Counter()
        seen.append(set())
        for q, _, rows in s._read_blocks(p, 0):
            if q > p:
                break
            n.update(e.task for e, _ in rows)
            seen[-1] |= {(t.key, t.seat, e.s) for e, t in rows if e.task == common}
        assert {**n, common: 0} == {**count[0], common: 0} and 0.25 < n[common] / count[0][common] < 0.75
    assert seen[0] != seen[1], "another part of them each pass"
    want = drawn(stream.Stream(run, tables(), r, workers=0), 30)
    back = stream.Stream(run, tables(), r, workers=0)
    drawn(back, 11)
    again = stream.Stream(run, tables(), r, workers=0)
    again.seek(dict(back.place))
    assert drawn(again, 19) == want[11:]
    for bad in ("pay=0", "pay=1.5"):
        with pytest.raises(ValueError, match="share"):
            recipe(shares=bad)


def test_the_trunks_layers_start_apart():
    first, second = [dict(x.named_parameters())["linear1.weight"] for x in list(small_net().trunk.layers)[:2]]
    assert not torch.equal(first, second)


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
    assert same_state(b_on, went_on) and state_record(b_on) == state_record(went_on)
    assert (b_on / "steps.jsonl").read_text() == (went_on / "steps.jsonl").read_text()
    assert state_record(went_on)["place"] != state_record(taken)["place"]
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


def test_workers_gather_the_games_one_process_does_and_each_run_keeps_its_place(run):
    r = recipe(source="outcome", batch=2)
    alone, pooled = (stream.gather([run, run], tables(), r, workers=n) for n in (0, 2))
    assert [(t.key, t.seat, t.first, t.count) for t in alone.tracks] == [(t.key, t.seat, t.first, t.count) for t in pooled.tracks]
    assert alone.stores == pooled.stores and alone.skipped == pooled.skipped and alone.refused == pooled.refused
    assert all((x.enc.leaf_tok == y.enc.leaf_tok).all() and x.mu_logp == y.mu_logp and x.track == y.track
               for x, y in zip(alone.examples, pooled.examples, strict=True))
    for i, t in enumerate(alone.tracks):
        assert all(e.track == i for e in alone.examples[t.first:t.first + t.count])


def test_the_outcome_source_is_not_streamed_and_draws_as_it_did(run):
    with pytest.raises(ValueError, match="in memory"):
        stream.Stream(run, tables(), recipe(source="outcome"), workers=0)
    # the reader in memory, pinned: what the outcome source steps on is these games and these figures
    r = recipe(source="outcome", batch=2, steps=3, value_stopgrad=False)
    c = corpus(r, teacher=False)
    assert (len(c.examples), len(c.tracks), dict(c.skipped)) == PINNED["corpus"]
    t = train.Trainer(small_net(value_layers=0).double(), r, c)        # the figures are the old value head's
    assert train.deal(r.salt, 0, t._tracks, 2)[:3] == PINNED["tracks"]
    rows = [t.step() for _ in range(3)]
    assert [row["picks"] for row in rows] == PINNED["picks"]
    assert [row["nll"] for row in rows] == pytest.approx(PINNED["nll"], rel=1e-6)
    assert [row["value"] for row in rows] == pytest.approx(PINNED["value"], rel=1e-6)


# computed 12-28, when the model's undone answers came into the record, its forced asks left it and an iteration became one pass
PINNED: dict[str, Any] = {
    "corpus": (192, 6, {"unstood:undo": 36, "unstood:redo": 30, "unstood:drop:activation_refused": 6,
                         "unlearned:trunc:closed_whole": 6, "unstood:rollback": 6, "unlearned:replay_failed:illegal": 6,
                         "unlearned:reads_hidden": 6, "seat_not_the_models": 6}),
    "tracks": [[3, 2], [5, 4], [0, 1]], "picks": [72.0, 72.0, 72.0],
    "nll": [65.47847902157048, 66.16713734267977, 64.94019919731895],
    "value": [5.4840867716786255, 5.490587985446024, 5.534898738721349]}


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


def test_the_read_by_task_agrees_with_the_decoder_and_with_the_loss(run, monkeypatch):
    r = recipe()
    held = stream.Stream(run, tables(), r, workers=0, asks=True)
    net = small_net().double().eval()
    examples = [e for g in held.whole() for e in g.examples]
    surprise, any_, agrees, value = taskread.answers(net, examples, r.span)
    assert value.tolist() == pytest.approx([v for _, v in losses(net, examples)], rel=1e-9)
    ordered = [e.ask["form"] == "set" and sum(s.label != 0 for s in e.steps) > 1 for e in examples]
    assert any(ordered) and all(a < s if o else a == pytest.approx(s) for a, s, o in zip(any_, surprise, ordered))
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
    reads, head, games = taskread.read(net, held.whole(), r.span, batch=16)
    assert sum(n for n, *_ in games) == len(examples) and sum(a for _, a, *_ in games) == agrees.sum() and len(games) == 7
    scored = [(v, g.tracks[e.track].score) for v, (g, e) in
              zip(value.tolist(), [(g, e) for g in held.whole() for e in g.examples]) if g.tracks[e.track].score is not None]
    assert head.examples == len(scored) and head.cross_entropy == pytest.approx(
        np.mean([np.log1p(np.exp(-v if y else v)) for v, y in scored]))
    by = Counter(e.task for e in examples)
    assert {x.task: x.examples for x in reads} == by and [x.examples for x in reads] == sorted(by.values(), reverse=True)
    for x in reads:
        at = [i for i, e in enumerate(examples) if e.task == x.task]
        assert x.surprise == pytest.approx(np.mean([surprise[i] for i in at])) and x.agreement == np.mean([agrees[i] for i in at])
        assert x.games == 7, "a game's two seats are one draw"
        prior = taskread.Prior()
        mine = [(str(e.task), e.ask["form"], taskread.kinds(e.ask, e.steps)) for e in examples if e.task == x.task]
        for task, form, seen in mine:
            prior.count((task, form), seen)
        prior.fit()
        assert x.prior_surprise == pytest.approx(np.mean([prior.read((t, f), s)[0] for t, f, s in mine])), "its own task's"
        lead = np.array([agrees[i] for i in at], float) - [prior.read((t, f), s)[1] for t, f, s in mine]
        game = [k for k, g in enumerate(held.whole()) for e in g.examples if e.task == x.task]
        assert x.lead_low == pytest.approx(taskread.low(lead, np.array(game)))
        assert x.agreement_low <= x.agreement and 0 <= x.prior_agreement <= 1 and x.prior_surprise >= 0
    monkeypatch.setattr(train, "PART_TOKENS", 2 * max(e.enc.n_tok for e in examples))
    small = taskread.read(net, held.whole(), r.span, batch=16)
    assert [(n, k) for n, k, *_ in small.games] == [(n, k) for n, k, *_ in games], "however its passes are cut"
    assert [x.surprise for x in small.tasks] == pytest.approx([x.surprise for x in reads])


def test_a_fitted_network_passes_the_bar_that_a_new_one_does_not(run):
    r = recipe(steps=250, lr=3e-3, block_games=7, batch=16, constant=16.0, value_constant=16.0)
    t = train.Trainer(small_net(), r, stream.Stream(run, tables(), r, workers=0))
    held = stream.Stream(run, tables(), r, workers=0, asks=True)
    before = {x.task: x for x in taskread.read(t.net, held.whole(), r.span)[0]}
    for _ in range(r.steps):
        t.step()
    after = {x.task: x for x in taskread.read(t.net, held.whole(), r.span)[0]}
    # the fixture's games are one game, so a task the prior cannot guess is learned whole
    hard = [k for k, x in after.items() if x.prior_surprise > 0.1 and x.prior_agreement < 0.9]
    assert hard and all(after[k].learned and not before[k].learned for k in hard)


def test_the_priors_set_follows_its_own_picks():
    """The teacher takes a and b, of kinds the prior likes least and best; the prior takes b, then c."""
    first = (("a", 1), ("b", 1), ("c", 1))
    answer = ((first, "a", (("a", 1), ("b", 1))), ((("b", 1), ("c", 1)), "b", (("b", 1),)))
    assert taskread.set_agreement({"a": 0.1, "b": 0.6, "c": 0.3}, answer) == 0
    assert taskread.set_agreement({"a": 0.3, "b": 0.6, "c": 0.1}, answer) == 1
    assert taskread.set_agreement({"a": 0.3, "b": 0.6, "c": 0.3}, answer) == pytest.approx(0.5)
    prior = taskread.Prior()
    prior.weights["t", "set"] = {"a": 0.1, "b": 0.6, "c": 0.3}
    assert np.exp(-prior.surprise_any(("t", "set"), answer)) == pytest.approx(0.7 * 0.6 / 0.9)


def test_a_set_that_may_end_early_agrees_only_where_the_prior_stops():
    step = ((("card", 2), ("stop", 1)), "card", (("card", 1),))
    end = ((("card", 1), ("stop", 1)), "stop", (("stop", 1),))
    assert taskread.set_agreement({"card": 0.9, "stop": 0.3}, (step, end)) == 0          # it takes both
    assert taskread.set_agreement({"card": 0.5, "stop": 0.5}, (step, end)) == 0          # it stops at once
    assert taskread.set_agreement({"card": 0.6, "stop": 0.7}, (end,)) == 1


def read_of(task: str, held: int = 100, surprise: float = 0.2) -> taskread.TaskRead:
    return taskread.TaskRead(task, held, 50, 0.9, 0.8, 9.0, 0.5, 1.0, 0.1, surprise, 1.0)


def test_a_set_reached_in_another_order_agrees(run, monkeypatch):
    held = stream.Stream(run, tables(), recipe(), workers=0, asks=True)
    sets = [e for e in next(iter(held.whole())).examples if e.ask["form"] == "set" and sum(s.label != 0 for s in e.steps) > 1]
    net = small_net().double().eval()
    assert sets and not taskread.answers(net, sets, 8).agrees.all()

    def teachers(net, encs, asks, span):
        by = {id(e.ask): [s.label - 1 for s in e.steps if s.label][::-1] for e in sets}
        return [type("R", (), {"ans": {"picks": by[id(a)]}}) for a in asks]

    monkeypatch.setattr(taskread.decode, "act", teachers)
    assert taskread.answers(net, sets, 8).agrees.all()


def test_a_card_named_is_not_certified_by_the_choice_of_a_face():
    assert taskread.approve([read_of("name")], {"name": 5000}, allowed=["name"])["name"].startswith("no")


def test_the_bar_needs_the_data_the_learning_and_the_whole_cast():
    trained = dict.fromkeys(("block", "attack", "vote", "mode", "target", "pay"), 1000) | {"vote": 999}
    reads = [read_of("block"), read_of("attack", surprise=0.6), read_of("vote"), read_of("pile"), read_of("binary", held=99)]
    got = taskread.approve(reads, trained)
    assert got["block"] == "learned" and all(got[t].startswith("no") for t in ("attack", "vote", "pile", "binary"))
    got = taskread.approve(reads, trained, allowed=["attack", "vote"])
    assert got["attack"] == "allowed" and got["vote"].startswith("no"), "a paired read lifts the second condition alone"
    cast = [read_of("mode"), read_of("target"), read_of("pay", surprise=0.6), read_of("block")]
    got = taskread.approve(cast, trained)
    assert [got[t].startswith("no") for t in ("mode", "target", "pay", "block")] == [True, True, True, False]


# --- the shuffle ---------------------------------------------------------------------------------


def test_a_cast_with_a_member_unread_is_not_played():
    good = [taskread.TaskRead(t, 500, 50, 0.9, 0.89, 0.1, 0.5, 1.0, 0.3, 0.1, 1.0) for t in ("mode", "target", "pay")]
    counts = {str(t): 5000 for t in ("mode", "target", "pay", "cost")}
    assert all(v.startswith("no: cost") for v in taskread.approve(good, counts).values())
    cost = taskread.TaskRead("cost", 500, 50, 0.9, 0.89, 0.1, 0.5, 1.0, 0.3, 0.1, 1.0)
    assert set(taskread.approve([*good, cost], counts).values()) == {"learned"}


def test_the_examples_met_are_counted_once():
    assert taskread.met(47_618, 4 + 6 / 45) == 11_520, "the first fit's play_or_draw: one a game"
    assert taskread.met(700, 0.7) == 700
    rng = np.random.default_rng(0)
    drawn_ = rng.random((14, 20_000)) < 0.15
    assert taskread.met(int(drawn_.sum()), 14, 0.15) == pytest.approx(int(drawn_.any(0).sum()), rel=0.01)


def test_the_games_and_a_blocks_examples_are_shuffled(run):
    s = stream.Stream(run, tables(), recipe(block_games=4), workers=0)
    whole = [e.s for g in itertools.islice(s.whole(), 1) for e in g.examples]
    passes = [[g for block in s.blocks(p) for g in block] for p in range(3)]
    assert len({tuple(p) for p in passes}) == 3 and sorted(range(7)) not in passes[:1]
    got = [ident(s)[0] for _ in range(60) if s.draw(1)]
    assert len({key for key, _, _ in got[:20]}) >= 3, "a batch mixes the block's games"
    mine = [n for key, _, n in got if key == got[0][0]]
    assert mine != sorted(mine) and len(whole) > 10


def test_two_blocks_of_one_size_are_shuffled_apart(run):
    """Every game of the fixture holds the same asks, so an order of places is an order of asks."""
    s = stream.Stream(run, tables(), recipe(block_games=1), workers=0)
    n = len(next(iter(s.whole())).examples)
    orders = [[(seat, at) for _, seat, at in ident(s)] for _ in range(4) if s.draw(n)]
    assert len({tuple(o) for o in orders}) == 4 and len({tuple(sorted(o)) for o in orders}) == 1


# --- the budget ----------------------------------------------------------------------------------


def test_a_run_with_a_game_missing_is_no_budget(tmp_path):
    games = {f.g: f.records for f in frames(4)}
    gap = write_run(tmp_path, {g: r for g, r in games.items() if g != 1}, name="gap")
    with pytest.raises(ValueError, match="game 1 is missing"):
        stream.Stream(gap, tables(), recipe(), games=3, workers=0)
    whole = write_run(tmp_path, games, name="whole")
    with pytest.raises(ValueError, match="hold 4 games and the budget is 5"):
        stream.Stream(whole, tables(), recipe(), games=5, workers=0)


def test_a_game_the_run_gave_up_on_counts_and_has_no_row(tmp_path):
    games = {f.g: f.records for f in frames(5)}
    run = write_run(tmp_path, {g: r for g, r in games.items() if g not in (1, 4)})
    (run / "skips.json").write_text('{"indices": [1]}')
    s = stream.Stream(run, tables(), recipe(), games=4, workers=0)
    assert [r.g for r in s.rows] == [0, 2, 3]
    with pytest.raises(ValueError, match="hold 4 games and the budget is 5"):
        stream.Stream(run, tables(), recipe(), games=5, workers=0)
    (run / "skips.json").write_text('{"indices": [2]}')
    with pytest.raises(ValueError, match="game 1 is missing or there twice"):
        stream.Stream(run, tables(), recipe(), games=4, workers=0)


def test_a_run_that_grows_past_its_budget_is_still_the_store(tmp_path):
    games = {f.g: f.records for f in frames(4)}
    one = write_run(tmp_path / "one", games, workers=1)
    a = stream.Stream(one, tables(), recipe(), games=4, workers=0).reference()
    write_worker(one, "inv-0009", [(4, games[0])])
    assert stream.Stream(one, tables(), recipe(), games=4, workers=0).reference() == a
    assert stream.Stream(one, tables(), recipe(), games=3, workers=0).reference() != a


def test_the_bound_takes_a_game_as_one_draw():
    x, group = np.repeat([1.0, 0.0, 1.0, 1.0], 25), np.repeat([0, 1, 2, 3], 25)
    assert taskread.low(x, group) == pytest.approx(0.75 - 1.96 * x.reshape(4, 25)[:, 0].std(ddof=1) / 2)
    assert taskread.low(x, np.arange(100)) > taskread.low(x, group)
    assert C.STORE_SCHEMA == 7


@pytest.mark.parametrize("agreement,prior,surprise,verdict", [
    (0.995, 0.993, 0.03, "copied"), (0.985, 0.993, 0.001, "not copied"), (0.9, 0.5, 0.2, "learned"),
    (0.9, 0.5, 0.6, "not learned"), (0.999, 0.98, 0.6, "not learned")])
def test_a_task_the_teacher_always_answers_the_same_way_has_a_bar_of_its_own(agreement, prior, surprise, verdict):
    r = taskread.TaskRead("a task", 100, 50, agreement, agreement - 0.01, surprise, prior, 1.0, agreement - prior - 0.01,
                          surprise, 1.0)
    assert r.verdict == verdict


def test_the_bar_reads_a_set_in_any_order_and_the_lead_on_the_same_answers():
    def learned(surprise=0.2, low=0.8, lead=0.1, any_=0.2):
        return taskread.TaskRead("attack", 100, 50, 0.9, low, surprise, 0.5, 1.0, lead, any_, 1.0).learned

    assert learned() and learned(surprise=0.9) and not learned(any_=0.6)
    assert learned(low=0.4) and not learned(lead=0.0)


def fit_read(agreed: list[int], plays: dict[str, str] | None = None, store: str = "held") -> dict:
    return {"store": [{"run": store}], "games": [(100, a, 1.0, 1.0) for a in agreed],
            "plays": plays or {"block": "learned", "vote": "no: not learned"}}


def test_two_fits_are_level_inside_the_margin_and_on_the_same_tasks():
    a = fit_read([80, 90, 70, 60] * 100)
    got = taskread.level(a, fit_read([80, 90, 70, 60] * 100))
    assert got.diff == 0 and got.half == 0 and got.level
    got = taskread.level(a, fit_read([81, 89, 71, 60] * 100))
    d = np.array([-1, 1, -1, 0] * 100) / 100
    assert got.level and got.diff == pytest.approx(d.mean()) and got.half == pytest.approx(1.96 * d.std(ddof=1) / 20)
    assert not taskread.level(a, fit_read([79, 89, 69, 59] * 100)).level, "a point apart"
    assert not taskread.level(fit_read([80, 90] * 2), fit_read([90, 80] * 2)).level, "too few games to say"
    other = taskread.level(a, fit_read([80, 90, 70, 60] * 100, {"block": "no: not learned", "vote": "copied"}))
    assert other.only == (["block"], ["vote"]) and not other.level
    with pytest.raises(ValueError, match="same games"):
        taskread.level(a, fit_read([80, 90, 70, 60] * 100, store="another"))
