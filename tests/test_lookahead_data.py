"""The lookahead pilot's loader (anvil.training.lookahead_data; docs/design/v2-lookahead-pilot.md,
"The batch and the folds" and build item 4), on the two-game fixture of tests/test_lookahead_join.py
and a store written from the same two frames. The embedding table is an empty one: every card
reads as unknown, which the featurizer allows."""

import json
import os
import pickle
import shutil
from collections import Counter
from pathlib import Path

import pytest
import torch

from anvil.training.dataset import PriorityWindows, collate, default_methods
from anvil.training.lookahead_data import (
    BATCH,
    COUNTS_KEY,
    STREAMS,
    AnchorWindows,
    DevPass,
    Folds,
    LookaheadBatches,
    SearchedWindows,
    anchor_held_out,
    attach_tilt,
    batches,
    canonical_matchup,
    check_tilt,
    choice_state,
    collate_lookahead,
    default_anchor_stores,
    derive_seed,
    game_id,
    lookahead_batches,
    make_featurizer,
    matchup_id,
    matchup_key,
    searched_game_windows,
    source_name,
    teacher_seats,
)
from anvil.training.lookahead_join import PRIORITY, iter_run_games, join_game
from anvil.training.lookahead_target import VOID, tilt_batch

FIXTURE = Path(__file__).parent / "fixtures" / "lookahead" / "la405pinarm-s0-cut"
G0, G12 = 5025835122951487539, 1315040532033056565
K0, K12 = ("dc-863946", "dc-864920"), ("dc-863362", "dc-864163")
NAME = "la405pinarm-s0-cut"
CONTRACT = {
    "choice_on": (torch.bool, 1),
    "tilt_on": (torch.bool, 1), "tilt_q": (torch.float32, 2),
    "tilt_s": (torch.bool, 2), "tilt_void": (torch.bool, 2), "tilt_idvoid": (torch.bool, 2), "tilt_fired": (torch.bool, 1),
    "tilt_floor": (torch.bool, 1), "tilt_nat": (torch.int64, 1), "tilt_act": (torch.int64, 1),
    "tilt_tried": (torch.int64, 1), "matchup": (torch.int64, 1), "fold_dev": (torch.bool, 1),
    "stream": (torch.int64, 1), "game": (torch.int64, 1), "seed_base": (torch.int64, 1),
    "seed_index": (torch.int64, 1), "seat": (torch.int64, 1), "dec_seq": (torch.int64, 1),
    "anchor_holdout": (torch.bool, 1),
}


@pytest.fixture(scope="module")
def embed(tmp_path_factory) -> str:
    from safetensors.torch import save_file

    stem = tmp_path_factory.mktemp("embed") / "empty"
    Path(f"{stem}.json").write_text(json.dumps({"names": []}))
    save_file({"embeddings": torch.zeros(1, 8, dtype=torch.float16)}, f"{stem}.safetensors")
    return str(stem)


@pytest.fixture(scope="module")
def store(tmp_path_factory) -> str:
    """A trajectory store of the fixture's two frames, as an ingest would lay it out."""
    root = tmp_path_factory.mktemp("stores") / "v2t405-h0x0-fixture"
    root.mkdir()
    wd = FIXTURE / "workers" / "inv-0000"
    shutil.copy(wd / "obs.zst", root / "obs-0000.zst")
    with open(root / "index.jsonl", "w") as out:
        for line in open(wd / "obs.idx.jsonl"):
            out.write(json.dumps({"file": "obs-0000.zst", **json.loads(line)}) + "\n")
    shutil.copy(FIXTURE / "games.jsonl", root / "games.jsonl")
    (root / "manifest.json").write_text(json.dumps(
        {"run_id": root.name, "obs_schema": 3, "pool_version": "cf2ca6ba", "run": {"seed_base": 20261107}}))
    return str(root)


def _searched(embed, stream, run=FIXTURE, **kw) -> SearchedWindows:
    kw.setdefault("shuffle", False)
    return SearchedWindows([str(run)], embed, None, stream, "", **kw)


def _anchor(embed, stores, *a, **kw) -> AnchorWindows:
    return AnchorWindows(stores, embed, None, "", *a, **kw)


def _edit_outcomes(run: Path, change, worker: bool = True, top: bool = True) -> None:
    """Rewrite a run's outcome records, the run's own and its worker directory's."""
    paths = ([run / "games.jsonl"] if top else []) + ([run / "workers" / "inv-0000" / "games.jsonl"] if worker else [])
    for path in paths:
        recs = [json.loads(ln) for ln in open(path)]
        for r in recs:
            change(r)
        path.write_text("".join(json.dumps(r) + "\n" for r in recs))


def _two_dirs(tmp_path: Path) -> Path:
    """The fixture as a run of two worker directories, one game in each."""
    run = tmp_path / "two-dirs"
    src = FIXTURE / "workers" / "inv-0000"
    data = (src / "obs.zst").read_bytes()
    (run / "workers").mkdir(parents=True)
    shutil.copy(FIXTURE / "games.jsonl", run / "games.jsonl")
    (run / "run.json").write_text(json.dumps({"seed_base": 20261107}))
    for k, e in enumerate(json.loads(ln) for ln in open(src / "obs.idx.jsonl")):
        wd = run / "workers" / f"inv-{k:04d}"
        wd.mkdir()
        (wd / "obs.zst").write_bytes(data[e["off"]:e["off"] + e["clen"]])
        (wd / "obs.idx.jsonl").write_text(json.dumps(dict(e, off=0)) + "\n")
        for name in ("labels.jsonl", "games.jsonl"):
            (wd / name).write_text("".join(ln for ln in open(src / name) if json.loads(ln)["seed"] == e["seed"]))
        block, on = [], False
        for ln in open(src / "census.jsonl"):
            if ln.startswith('{"ev":"start"'):
                on = json.loads(ln)["seed"] == e["seed"]
            if on:
                block.append(ln)
        (wd / "census.jsonl").write_text("".join(block))
    return run


def _joins() -> dict:
    out = {}
    for g in iter_run_games(FIXTURE):
        out[g.seed] = (g, join_game(g))
    return out


# ------------------------------------------------------------------ identities and folds


def test_matchup_is_unordered_and_ids_are_stable():
    assert matchup_key(["dc-864163.dck", "dc-863362.dck"]) == matchup_key(["dc-863362.dck", "dc-864163.dck"]) == K12
    assert matchup_key(None) is None and matchup_key(["a"]) is None
    assert matchup_id(K12) != matchup_id(K0) and 0 <= matchup_id(K12) < 2**63
    assert matchup_id(K12) == matchup_id(("dc-863362", "dc-864163"))
    assert game_id("run-a", 5) != game_id("run-b", 5) and game_id("run-a", 5) == game_id("run-a", 5)


def test_a_games_matchup_is_the_one_its_records_agree_on():
    a, b = ["dc-864163.dck", "dc-863362.dck"], ("dc-863362", "dc-864163")
    assert canonical_matchup(a, b, None) == (K12, None)
    assert canonical_matchup(None, []) == (None, "no_matchup")
    assert canonical_matchup(a, ["dc-864163.dck", "dc-000001.dck"]) == (None, "matchup_disagrees")


def test_a_game_with_no_matchup_is_in_no_split():
    folds = Folds(frozenset({K12}), 2)
    assert not folds.keeps(None, "train") and not folds.keeps(None, "dev") and folds.keeps(None, "all")


def test_a_games_id_does_not_depend_on_how_its_run_was_named(embed, tmp_path, monkeypatch):
    assert source_name(FIXTURE) == source_name(str(FIXTURE) + "/") == NAME
    monkeypatch.chdir(FIXTURE.parent)
    assert source_name(NAME) == source_name(f"./{NAME}") == source_name(f"../lookahead/{NAME}") == NAME
    link = tmp_path / "another-name"
    os.symlink(FIXTURE, link)
    assert source_name(link) == NAME  # a link to the run is the run
    absolute = {ex["id_game"] for ex in _searched(embed, "tilt")}
    relative = {ex["id_game"] for ex in _searched(embed, "tilt", run=Path(f"./{NAME}"))}
    assert absolute == relative == {game_id(NAME, G0), game_id(NAME, G12)}


def test_seeds_derived_for_streams_and_passes_differ():
    seeds = {derive_seed(0, s, e, w) for s in ("tilt", "other", "anchor") for e in range(3) for w in range(4)}
    assert len(seeds) == 36 and derive_seed(0, "tilt", 1, 0) != derive_seed(1, "tilt", 0, 0)
    assert derive_seed(5, "tilt") == derive_seed(5, "tilt")


def test_dev_fold_is_a_tenth_of_the_matchups_and_a_function_of_the_set():
    keys = [(f"d{i:03d}", f"d{j:03d}") for i in range(20) for j in range(i + 1, 20)]  # 190 matchups
    folds = Folds.of_matchups(keys)
    assert folds.n_matchups == 190 and len(folds.dev) == 19
    assert Folds.of_matchups(list(reversed(keys)) + keys[:7]).dev == folds.dev
    assert Folds.of_matchups(keys, salt="another").dev != folds.dev
    k = next(iter(folds.dev))
    assert folds.is_dev(k) and folds.keeps(k, "dev") and not folds.keeps(k, "train") and folds.keeps(k, "all")
    other = next(x for x in keys if x not in folds.dev)
    assert folds.keeps(other, "train") and not folds.keeps(other, "dev")
    with pytest.raises(ValueError):
        folds.keeps(k, "val")


def test_folds_of_runs_reads_the_outcome_records():
    folds = Folds.of_runs([FIXTURE])
    assert folds.n_matchups == 2 and len(folds.dev) == 1 and folds.dev <= {K0, K12}


def test_teacher_seats_leave_the_heuristic_out():
    assert teacher_seats({"players": [{"name": "Anvil(1)-a"}, {"name": "Heur(2)-b"}]}) == {0}
    assert teacher_seats({"players": [{"name": "Heur(1)-a"}, {"name": "Anvil(2)-b"}]}) == {1}
    assert teacher_seats({"players": [{"name": "Anvil(1)-a"}, {"name": "Anvil(2)-b"}]}) == {0, 1}


def test_default_anchor_stores_name_the_teachers_seat(tmp_path):
    for n in ("onp405-0-x", "v2t405-self3-x", "v2t405-h0x1-x", "v2t405-h1x2-x", "v2s405-self0-x", "other"):
        (tmp_path / n).mkdir()
    got = {Path(p).name: seat for p, seat in default_anchor_stores(tmp_path)}
    assert got == {"onp405-0-x": None, "v2t405-self3-x": None, "v2t405-h0x1-x": 0, "v2t405-h1x2-x": 1}


# ------------------------------------------------------------------ the searched games' streams


def test_tilt_stream_is_the_kept_rows_with_two_valued_candidates(embed):
    ds = _searched(embed, "tilt")
    exs = list(ds)
    joins = _joins()
    by_game = {game_id(NAME, seed): (g, gj) for seed, (g, gj) in joins.items()}
    assert exs and all(ex["tilt_on"] and int(ex["tilt_s"].sum()) >= 2 for ex in exs)
    assert len(exs) == ds.counts["windows_s2"] == ds.counts["windows:tilt"]
    assert ds.counts["rows"] == 44 and ds.counts["kept"] == 42 and ds.counts["windows_built"] == 42
    for ex in exs:
        game, gj = by_game[ex["id_game"]]
        i = next(k for k, d in enumerate(game.decisions) if d["s"] == ex["meta_s"])
        j = gj.kept()[i]  # the window is a kept row's natural ask
        assert i not in gj.retries and i not in gj.forced and game.decisions[i]["m"] == PRIORITY
        c = ex["cand_rows"].shape[0]
        assert ex["tilt_v"].shape == (c, 2) and ex["tilt_v"].dtype == torch.float64 and ex["tilt_s"].shape == (c,)
        assert torch.isnan(ex["tilt_v"][~ex["tilt_s"]]).all() and torch.isfinite(ex["tilt_v"][ex["tilt_s"]]).all()
        assert ex["tilt_fired"] == j.fired and ex["tilt_floor"] == j.floor
        assert ex["id_stream"] == STREAMS["tilt"] and ex["meta_p"] == 0 and ex["choice_on"] is True
        key = matchup_key(game.decks)
        assert key is not None and ex["id_seed_index"] == game.index and ex["id_matchup"] == matchup_id(key)
        assert ex["id_seed_base"] == -1  # the fixture run has no run.json
        assert torch.equal(ex["tilt_why"] == 0, ex["tilt_s"])
    # game 12's two rows the join set aside are not tilted: 723 and 730 by the allocation, 713 and 725 by the matcher
    seqs12 = {ex["meta_s"] for ex in exs if ex["id_seed"] == G12}
    assert not seqs12 & {713, 723, 725, 730}


def test_other_stream_has_every_other_window_with_forced_asks_and_retries_unscored(embed):
    tilt = list(_searched(embed, "tilt"))
    ds = _searched(embed, "other", other_keep=1.0)
    other = list(ds)
    joins = _joins()
    tilted = {(ex["id_seed"], ex["meta_s"]) for ex in tilt}
    got = {(ex["id_seed"], ex["meta_s"]) for ex in other}
    assert len(got) == len(other) and not got & tilted
    assert all(ex["id_stream"] == STREAMS["other"] and "tilt_on" not in ex and ex["meta_p"] == 0 for ex in other)
    # the full set of the teacher's seat, from the featurizer's own walk
    pw = make_featurizer(embed, None, "")
    n_all = 0
    off = set()
    for seed, (game, gj) in joins.items():
        off |= {(seed, game.decisions[i]["s"]) for i in gj.retries | gj.forced}
        for i, d in enumerate(game.decisions):
            n_all += pw._task_of(d) is not None and d["p"] == 0
    # game 0: two veto retries and four forced asks, each answered: examples with the choice loss off
    assert off == {(G0, s) for s in (245, 381, 566, 586, 598, 682)}
    assert {(ex["id_seed"], ex["meta_s"]) for ex in other if not ex["choice_on"]} == off
    assert ds.counts["windows_choice_off:other"] == 6 and ds.counts["retry_or_forced_no_return"] == 0
    assert len(tilted) + len(got) == n_all
    assert {int(ex["task"]) for ex in other} > {0}  # combat and the other served tasks are there too
    # the windows of the rows the join set aside are anchored, at both candidate decisions
    assert {(G12, s) for s in (713, 723, 725, 730)} <= got


def test_a_forced_ask_is_an_example_with_its_target_and_no_choice_loss(embed):
    """Game 0, window 11: the teacher's own ask is decision 243 (it names Contamination, with no
    target yet); the search then forces that play at decision 245, a single-option ask whose return
    carries the two targets chosen. Decision 245 supervises the targets and never the choice."""
    by_seq = {ex["meta_s"]: ex for stream in ("tilt", "other")
              for ex in _searched(embed, stream, other_keep=1.0) if ex["id_seed"] == G0}
    natural, forced = by_seq[243], by_seq[245]
    assert natural["choice_on"] is True and int(natural["label"]) == 1
    assert forced["choice_on"] is False and forced["id_stream"] == STREAMS["other"] and "tilt_on" not in forced
    assert int(forced["task"]) == 0 and int(forced["label"]) == 1 and forced["cand_rows"].shape[0] == 2
    assert forced["tgt_kind"].tolist() == [1, 2, -1, -1, -1] and forced["tgt_idx"].tolist() == [1, 0, -1, -1, -1]
    # the natural ask stays in the forced ask's history
    game, _ = _joins()[G0]
    i243 = next(i for i, d in enumerate(game.decisions) if d["s"] == 243)
    i245 = next(i for i, d in enumerate(game.decisions) if d["s"] == 245)
    assert game.decisions[i245]["by"] == "search" and i243 < i245
    pw = make_featurizer(embed, None, "")
    from anvil.store.trajectories import GameTrajectory

    traj = GameTrajectory(game.header, game.decisions, game.end, game.entry)
    ref = pw._window(traj, i245, "priority", game.decisions[:i245], 0, 1, 0, 1)
    assert ref is not None
    for k in ("history", "hist_mask", "entities", "cand_rows", "label", "tgt_idx", "tgt_kind"):
        if k in ref:
            assert torch.equal(forced[k], ref[k]), k
    b = collate_lookahead([natural, forced])
    assert b["choice_on"].tolist() == [True, False]


def test_a_forced_ask_or_retry_with_no_return_is_left_out(embed):
    asked = {"m": PRIORITY, "by": "bridge", "ret": None}
    assert choice_state(asked, False) == "on"  # a vetoed first attempt is the teacher's own ask
    assert choice_state(asked, True) == "out" and choice_state({**asked, "by": "search"}, False) == "out"
    assert choice_state({**asked, "ret": [{"e": 3}]}, True) == "off"
    assert choice_state({"m": PRIORITY, "by": "search", "ret": [{"e": 3}]}, False) == "off"
    game, gj = _joins()[G0]
    i = next(k for k, d in enumerate(game.decisions) if d["s"] == 245)
    game.decisions[i]["ret"] = None  # the forced play was refused
    counts: Counter = Counter()
    pw = make_featurizer(embed, None, "")
    seqs = {ex["meta_s"]: ex["choice_on"] for ex in searched_game_windows(pw, game, gj, "other", counts=counts)}
    assert 245 not in seqs and counts["retry_or_forced_no_return"] == 1
    assert [s for s, on in seqs.items() if not on] == [381, 566, 586, 598, 682]


def test_other_stream_keeps_a_share_of_the_windows(embed):
    full = list(_searched(embed, "other", other_keep=1.0))
    part = list(_searched(embed, "other", other_keep=0.25, seed=3))
    assert 0.12 * len(full) < len(part) < 0.4 * len(full)
    assert [e["meta_s"] for e in part] == [e["meta_s"] for e in _searched(embed, "other", other_keep=0.25, seed=3)]


def test_searched_streams_respect_the_fold_and_leave_crashed_games_out(embed, tmp_path):
    folds = Folds(frozenset({K12}), 2)
    train = list(_searched(embed, "tilt", folds=folds, split="train"))
    dev = list(_searched(embed, "tilt", folds=folds, split="dev"))
    assert {ex["id_seed"] for ex in train} == {G0} and {ex["id_seed"] for ex in dev} == {G12}
    assert not any(ex["id_fold_dev"] for ex in train) and all(ex["id_fold_dev"] for ex in dev)
    assert len(train) + len(dev) == len(list(_searched(embed, "tilt", folds=folds)))
    with pytest.raises(ValueError):
        _searched(embed, "tilt", split="train")
    run = tmp_path / NAME
    shutil.copytree(FIXTURE, run)
    _edit_outcomes(run, lambda r: r.update(status="crash_or_hang:StackOverflowError") if r["seed"] == G0 else None)
    ds = _searched(embed, "tilt", run=run)
    assert {ex["id_seed"] for ex in ds} == {G12} and ds.counts["games_crashed_or_no_outcome"] == 1
    assert {ex["id_seed"] for ex in _searched(embed, "tilt", run=run, keep_crashed=True)} == {G0, G12}
    # a game issued again after a crash: the run's file keeps the later attempt's "won", the worker
    # directory read holds the attempt that crashed, and that attempt's status is the one read
    again = tmp_path / "again" / NAME
    shutil.copytree(FIXTURE, again)
    _edit_outcomes(again, lambda r: r.update(status="crash_or_hang:StackOverflowError") if r["seed"] == G0 else None,
                   top=False)
    ds = _searched(embed, "tilt", run=again)
    assert {ex["id_seed"] for ex in ds} == {G12} and ds.counts["games_crashed_or_no_outcome"] == 1


def test_a_game_without_one_matchup_is_rejected_under_a_split(embed, tmp_path):
    """GPT's review of the data path, finding 6: with `decks` gone from the outcome records every
    game was admitted to the training split."""
    folds = Folds(frozenset({K12}), 2)
    run = tmp_path / NAME
    shutil.copytree(FIXTURE, run)
    _edit_outcomes(run, lambda r: r.pop("decks"))
    for stream in ("tilt", "other"):
        for split in ("train", "dev"):
            ds = _searched(embed, stream, run=run, folds=folds, split=split)
            assert ds.games == [] and ds.counts["games_no_matchup"] == 2 and list(ds) == []
    ds = _searched(embed, "tilt", run=run, folds=folds)  # no split in force: read, with no matchup
    assert len(ds.games) == 2 and {ex["id_matchup"] for ex in ds} == {-1}
    # the run's record and the worker's name different decks
    shutil.rmtree(run)
    shutil.copytree(FIXTURE, run)
    _edit_outcomes(run, lambda r: r.update(decks=["dc-864163.dck", "dc-000001.dck"]) if r["seed"] == G12 else None,
                   worker=False)
    ds = _searched(embed, "tilt", run=run, folds=folds, split="dev")
    assert ds.games == [] and ds.counts["games_matchup_disagrees"] == 1 and ds.counts["games_other_fold"] == 1
    # the records agree with each other and not with the frame's header
    _edit_outcomes(run, lambda r: r.update(decks=["dc-864163.dck", "dc-000001.dck"]) if r["seed"] == G12 else None)
    ds = _searched(embed, "tilt", run=run, folds=Folds(frozenset(), 2), split="train")
    assert len(ds.games) == 2 and {ex["id_seed"] for ex in ds} == {G0} and ds.counts["games_matchup_disagrees"] == 1


def test_the_games_are_listed_once_and_cut_over_the_whole_list(embed, tmp_path):
    run = _two_dirs(tmp_path)
    full = _searched(embed, "tilt", run=run)
    assert [(Path(wd).name, seed) for _, wd, seed, _, _ in full.games] == [("inv-0000", G0), ("inv-0001", G12)]
    assert {ex["id_seed_base"] for ex in full} == {20261107}
    # one game of the two, whatever the directory, and the same one in both streams of a seed
    one = _searched(embed, "tilt", run=run, max_games=1, seed=3)
    assert len(one.games) == 1 and len({ex["id_seed"] for ex in one}) == 1
    assert _searched(embed, "tilt", run=run, max_games=1, seed=3).games == one.games
    # a seed reissued in a second directory is one game, and its rows are read once
    shutil.copytree(run / "workers" / "inv-0000", run / "workers" / "inv-0002")
    again = _searched(embed, "tilt", run=run)
    assert again.games == full.games and again.counts["frames_reissued"] == 1
    assert len(list(again)) == len(list(_searched(embed, "tilt")))
    assert again.counts["rows"] == 44


def test_a_damaged_frame_is_set_aside_with_a_count(embed, tmp_path):
    run = _two_dirs(tmp_path)
    ds = _searched(embed, "tilt", run=run)  # the games are listed while the frames are whole
    wd = run / "workers" / "inv-0001"
    data = bytearray((wd / "obs.zst").read_bytes())
    data[40:400] = bytes(360)
    (wd / "obs.zst").write_bytes(bytes(data))
    assert {ex["id_seed"] for ex in ds} == {G0} and ds.counts["frames_set_aside:corrupt"] == 1
    (wd / "obs.zst").write_bytes(bytes(data[:-50]))
    late = _searched(embed, "tilt", run=run)  # a frame cut short is not listed
    assert len(late.games) == 1 and late.counts["frames_incomplete"] == 1
    ds = _searched(embed, "tilt", run=run.parent / "two-dirs")
    e = json.loads((wd / "obs.idx.jsonl").read_text())
    (wd / "obs.zst").write_bytes(bytes(data))
    (wd / "obs.idx.jsonl").write_text(json.dumps(dict(e, rlen=(1 << 30) + 1)) + "\n")
    ds = _searched(embed, "tilt", run=run)
    assert {ex["id_seed"] for ex in ds} == {G0} and ds.counts["frames_set_aside:oversize"] == 1


def test_an_unexpected_error_of_the_window_builder_is_raised(embed, monkeypatch):
    ds = _searched(embed, "other", other_keep=1.0)
    real = PriorityWindows._window
    calls = {"n": 0}

    def stored_answer(self, *a, **kw):
        calls["n"] += 1
        if calls["n"] == 3:
            raise ValueError("chosen host 5 not among candidate rows")
        return real(self, *a, **kw)

    monkeypatch.setattr(PriorityWindows, "_window", stored_answer)
    n = len(list(ds))
    assert n == 439 and ds.counts["window_error:chosen_host"] == 1

    def other_error(self, *a, **kw):
        raise ValueError("an error nobody listed")

    monkeypatch.setattr(PriorityWindows, "_window", other_error)
    with pytest.raises(ValueError, match="nobody listed"):
        list(_searched(embed, "other", other_keep=1.0))


def test_the_checkpoints_surface_tasks_must_be_named(embed, store):
    with pytest.raises(TypeError):
        make_featurizer(embed, None)  # pyright: ignore[reportCallIssue]
    with pytest.raises(TypeError):
        SearchedWindows([str(FIXTURE)], embed, None, "tilt")  # pyright: ignore[reportCallIssue]
    with pytest.raises(ValueError, match="surface_tasks"):
        make_featurizer(embed, None, None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError, match="surface_tasks"):
        SearchedWindows([str(FIXTURE)], embed, None, "tilt", None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValueError, match="surface_tasks"):
        AnchorWindows([(store, 0)], embed, None, None)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError):
        lookahead_batches([str(FIXTURE)], [(store, 0)], embed, None)  # pyright: ignore[reportCallIssue]
    assert "surf_one" in make_featurizer(embed, None, "surf_one,surf_scry").tasks
    assert "surf_one" not in make_featurizer(embed, None, "").tasks


def test_a_dataset_is_sent_to_a_worker_without_its_tables(embed, store, tmp_path):
    """Neon's review of the data path, finding 6: each worker was sent the embedding and ability
    tensors (about 105 MB)."""
    from safetensors.torch import save_file

    big = tmp_path / "big"
    Path(f"{big}.json").write_text(json.dumps({"names": [f"card {i}" for i in range(4000)]}))
    save_file({"embeddings": torch.zeros(4000, 256, dtype=torch.float16)}, f"{big}.safetensors")  # 2 MB
    ds = SearchedWindows([str(FIXTURE)], str(big), None, "tilt", "", shuffle=False)
    assert ds._pw is None and len(pickle.dumps(ds)) < 20_000
    first = next(iter(ds))
    assert ds._pw is not None and ds.pw.embed.vectors.shape == (0, 256)  # the name map is read, the vectors dropped
    assert len(pickle.dumps(ds)) < 20_000 and pickle.loads(pickle.dumps(ds))._pw is None
    anchor = _anchor(str(big), [(store, 0)], shuffle=False)
    next(iter(anchor))
    assert len(pickle.dumps(anchor)) < 20_000
    # the windows are the same with the lookup maps alone as with the whole tables
    full = make_featurizer(str(big), None, "")
    game, gj = _joins()[G0]
    a = next(iter(searched_game_windows(full, game, gj, "tilt")))
    for k, v in a.items():
        if isinstance(v, torch.Tensor):
            assert v.shape == first[k].shape and v.dtype == first[k].dtype, k
            assert torch.equal(torch.nan_to_num(v, nan=-7.0), torch.nan_to_num(first[k], nan=-7.0)), k  # NaN off S


def test_old_join_and_older_rule_are_options(embed):
    pilot = list(_searched(embed, "tilt"))
    old = list(_searched(embed, "tilt", join="old", rule="all"))
    assert any(ex["id_seed"] == G12 and ex["meta_s"] == 713 for ex in old)  # the matcher's window
    assert not any(ex["id_seed"] == G12 and ex["meta_s"] in (713, 723) for ex in pilot)
    older = list(_searched(embed, "tilt", rule="all"))
    # dropping every repeated label never adds a member
    members = lambda exs: {(e["id_seed"], e["meta_s"]): int(e["tilt_s"].sum()) for e in exs}  # noqa: E731
    mp, mo = members(pilot), members(older)
    assert set(mo) <= set(mp) and all(mo[k] <= mp[k] for k in mo) and mo != mp


def test_rows_with_option_identity_value_both_of_two_lands(embed):
    """After the fork's option-identity change a copy forces the indexed option, so two options
    that print alike on different hosts are both in S, each with its own values. A candidate's
    value is its first served option's."""
    from tests.test_lookahead_join import with_identity

    ds = _searched(embed, "searched")
    plain = {ex["meta_s"]: ex for ex in ds.game_examples(0, next(iter_run_games(FIXTURE)), K0, None)}
    label_counts = dict(ds.counts)
    ds = _searched(embed, "searched")
    game = with_identity(G0)
    ident = {ex["meta_s"]: ex for ex in ds.game_examples(0, game, K0, None)}
    assert set(ident) == set(plain)
    assert label_counts["labels_repeated_cross"] > 0 and ds.counts["labels_repeated_cross"] == 0
    # every row is an identity row, the five with pass alone too: they carry `scan_mis`
    assert ds.counts["identity_rows"] == 28 and ds.counts["identity_label_differs"] == 0
    grew = 0
    rows = {game.decisions[j.dec]["s"]: (j, game.decisions[j.dec]) for j in join_game(with_identity(G0)).rows
            if j.dec is not None}
    several = 0
    for seq, ex in ident.items():
        s_id, s_lab = ex["tilt_s"], plain[seq]["tilt_s"]
        grew += int(s_id.sum() > s_lab.sum())
        j, dec = rows[seq]
        by_oi = {o["oi"]: o for o in j.row["opts"] if o["o"] != 0}
        for c, ois in enumerate(ex["meta_cand_opts"]):
            if not ois:
                continue
            first = by_oi.get(ois[0])  # the option serving executes for the candidate
            several += sum(oi in by_oi for oi in ois) > 1
            valued = first is not None and None not in first["v"]
            assert bool(s_id[c]) == valued
            if valued:
                assert ex["tilt_v"][c].tolist() == first["v"]
            elif first is not None and first["kind"] == ["void", "skip"]:
                assert int(ex["tilt_why"][c]) == VOID
    assert grew > 0
    assert several == ds.counts["candidates_several_searched"] > 0  # the two Grist options of window 8, for one
    assert ds.counts["candidates_several_keys"] == 0
    # the first window of the game: pass and two lands on different hosts, with their own values
    first = min(ident)
    j, dec = rows[first]
    assert [o["label"] for o in j.row["opts"]] == ["pass", "Play land", "Play land"]
    assert dec["opts"][0]["e"] != dec["opts"][1]["e"]
    assert ident[first]["tilt_s"].tolist() == [True, True, True] and plain[first]["tilt_s"].tolist() == [True, False, False]
    assert ident[first]["tilt_v"][1:].tolist() == [j.row["opts"][1]["v"], j.row["opts"][2]["v"]]


# ------------------------------------------------------------------ the anchor stream


def test_anchor_store_must_name_the_teachers_seat(embed, store):
    with pytest.raises(ValueError, match="heuristic seat"):
        list(_anchor(embed, [(store, None)], shuffle=False))
    with pytest.raises(ValueError, match="heuristic's"):
        list(_anchor(embed, [(store, 1)], shuffle=False))


def test_anchor_windows_are_the_seats_windows_with_forced_asks_and_retries_unscored(embed, store):
    ds = _anchor(embed, [(store, 0)], shuffle=False)
    exs = list(ds)
    assert {ex["meta_p"] for ex in exs} == {0} and {ex["id_stream"] for ex in exs} == {STREAMS["anchor"]}
    joins = _joins()
    off = {(seed, g.decisions[i]["s"]) for seed, (g, gj) in joins.items() for i in gj.retries | gj.forced}
    assert len(off) == 6 and {(ex["id_seed"], ex["meta_s"]) for ex in exs if not ex["choice_on"]} == off
    assert ds.counts["windows_choice_off:anchor"] == 6 and ds.counts["retry_or_forced_no_return"] == 0
    # every window of the seat is there, and the tensors are PriorityWindows' own
    pw = PriorityWindows(store, embed, default_methods(), tasks=ds.pw.tasks)
    pw.task_of_method, pw.only_seats, pw.emit_meta = dict(ds.pw.task_of_method), {0}, True
    from anvil.store.trajectories import open_store

    st = open_store(store)
    ref = {(g, ex["meta_s"]): ex for g in st.game_indices() for ex in pw._examples(st, g)}
    mine = {(ex["id_seed_index"], ex["meta_s"]): ex for ex in exs}
    assert set(ref) == set(mine) and len(mine) == len(exs)
    for k, ex in mine.items():
        for name in ("entities", "cand_rows", "history", "label", "task", "tgt_idx"):
            assert torch.equal(ex[name], ref[k][name]), (k, name)
    assert {ex["id_seed_index"] for ex in exs} == {0, 12} and {ex["id_seed_base"] for ex in exs} == {20261107}
    assert {ex["id_matchup"] for ex in exs} == {matchup_id(K0), matchup_id(K12)}
    assert {ex["id_game"] for ex in exs} == {game_id("v2t405-h0x0-fixture", G0), game_id("v2t405-h0x0-fixture", G12)}


def test_anchor_stream_holds_out_the_dev_matchups_and_crashed_games(embed, store, tmp_path):
    folds = Folds(frozenset({K12}), 2)
    train = _anchor(embed, [(store, 0)], folds, "train", shuffle=False)
    dev = _anchor(embed, [(store, 0)], folds, "dev", shuffle=False)
    assert [g[1] for g in train.games] == [0] and [g[1] for g in dev.games] == [12]
    assert all(ex["id_fold_dev"] for ex in dev) and not any(ex["id_fold_dev"] for ex in train)
    crashed = tmp_path / "v2t405-h0x0-crash"
    shutil.copytree(store, crashed)
    lines = [json.loads(ln) for ln in open(crashed / "games.jsonl")]
    lines[0]["status"] = "crash_or_hang:NullPointerException"
    (crashed / "games.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lines))
    ds = _anchor(embed, [(str(crashed), 0)], shuffle=False)
    assert [g[1] for g in ds.games] == [12] and ds.counts["games_crashed_or_no_outcome"] == 1
    # a store whose outcome records name no decks gives no game to a split
    nodecks = tmp_path / "v2t405-h0x0-nodecks"
    shutil.copytree(store, nodecks)
    for r in lines:
        r["status"] = "won"
        r.pop("decks")
    (nodecks / "games.jsonl").write_text("".join(json.dumps(r) + "\n" for r in lines))
    for split in ("train", "dev"):
        ds = _anchor(embed, [(str(nodecks), 0)], folds, split, shuffle=False)
        assert ds.games == [] and ds.counts["games_no_matchup"] == 2
    assert len(_anchor(embed, [(str(nodecks), 0)], folds, shuffle=False).games) == 2
    # a damaged frame of a store is set aside with a count
    bad = tmp_path / "v2t405-h0x0-bad"
    shutil.copytree(store, bad)
    idx = [json.loads(ln) for ln in open(bad / "index.jsonl")]
    data = bytearray((bad / "obs-0000.zst").read_bytes())
    data[idx[1]["off"] + 40:idx[1]["off"] + 400] = bytes(360)
    (bad / "obs-0000.zst").write_bytes(bytes(data))
    ds = _anchor(embed, [(str(bad), 0)], shuffle=False)
    assert {ex["id_seed_index"] for ex in ds} == {0} and ds.counts["frames_set_aside:corrupt"] == 1
    # ... and one cut short, and one over the size bound
    cut = tmp_path / "v2t405-h0x0-cut"
    shutil.copytree(store, cut)
    (cut / "obs-0000.zst").write_bytes((Path(store) / "obs-0000.zst").read_bytes()[:-50])
    ds = _anchor(embed, [(str(cut), 0)], shuffle=False)
    assert {ex["id_seed_index"] for ex in ds} == {0} and ds.counts["frames_set_aside:cut_short"] == 1
    big = tmp_path / "v2t405-h0x0-big"
    shutil.copytree(store, big)
    idx[1]["rlen"] = (1 << 30) + 1
    (big / "index.jsonl").write_text("".join(json.dumps(e) + "\n" for e in idx))
    ds = _anchor(embed, [(str(big), 0)], shuffle=False)
    assert {ex["id_seed_index"] for ex in ds} == {0} and ds.counts["frames_set_aside:oversize"] == 1


# ------------------------------------------------------------------ the batch


def test_collated_batch_keeps_collates_keys_and_adds_the_contract(embed, store):
    tilt = list(_searched(embed, "tilt"))[:5]
    other = list(_searched(embed, "other", other_keep=1.0))[:4]
    anchor = list(_anchor(embed, [(store, 0)], shuffle=False))[:3]
    exs = tilt + other + anchor
    b = collate_lookahead(exs)
    plain = collate(exs)
    assert set(plain) <= set(b)
    assert all(torch.equal(b[k], plain[k]) for k in plain)
    assert set(b) - set(plain) == set(CONTRACT) | {"tilt_v"}
    n, c = b["cand_mask"].shape
    for k, (dtype, dims) in CONTRACT.items():
        assert b[k].dtype == dtype and tuple(b[k].shape) == ((n,) if dims == 1 else (n, c)), k
    assert b["tilt_v"].shape == (n, c, 2) and b["tilt_v"].dtype == torch.float64
    assert b["tilt_on"].tolist() == [True] * 5 + [False] * 7 and b["choice_on"].all()
    assert b["stream"].tolist() == [0] * 5 + [1] * 4 + [2] * 3
    assert not b["tilt_s"][5:].any() and torch.isnan(b["tilt_q"][5:]).all()
    assert "tilt_y" not in b and not b["anchor_holdout"].any()  # only attach_tilt makes the target
    assert (b["tilt_s"] <= b["cand_mask"]).all()  # S is on real candidates only
    assert torch.equal(torch.isfinite(b["tilt_q"]), b["tilt_s"])
    assert torch.allclose(b["tilt_q"][b["tilt_s"]].double(), b["tilt_v"][b["tilt_s"]].mean(-1), atol=1e-7)
    assert (b["tilt_nat"][5:] == -1).all() and (b["tilt_act"][5:] == -1).all() and (b["tilt_tried"][5:] == -1).all()
    assert b["dec_seq"].tolist() == [ex["meta_s"] for ex in exs] and (b["seat"] == 0).all()
    assert b["seed_index"].tolist() == [ex["id_seed_index"] for ex in exs]
    assert b["seed_base"].tolist() == [-1] * 9 + [20261107] * 3
    assert b["game"].tolist() == [ex["id_game"] for ex in exs]


def test_anchor_stream_holds_out_a_fixed_slice_by_game(embed, store, tmp_path):
    """A game of the held-out slice is a development game whatever its matchup: out of the train
    split, in the dev split and the development pass, and marked `anchor_holdout`."""
    # the slice is a function of the store's name and the seed: under this name G0 is in it
    held = tmp_path / "v2t405-h0x0-fixture3"
    shutil.copytree(store, held)
    assert anchor_held_out(held.name, G0) and not anchor_held_out(held.name, G12)
    assert not anchor_held_out("v2t405-h0x0-fixture", G0) and not anchor_held_out("v2t405-h0x0-fixture", G12)
    folds = Folds(frozenset({K12}), 2)
    train = _anchor(embed, [(str(held), 0)], folds, "train", shuffle=False)
    dev = _anchor(embed, [(str(held), 0)], folds, "dev", shuffle=False)
    assert train.games == [] and train.counts["games_anchor_holdout"] == 1
    assert [g[1] for g in dev.games] == [0, 12]
    exs = list(dev)
    assert all(ex["id_fold_dev"] for ex in exs)
    assert {ex["id_seed"] for ex in exs if ex["id_anchor_holdout"]} == {G0}
    b = collate_lookahead(exs, "dev")
    assert b["anchor_holdout"].tolist() == [ex["id_seed"] == G0 for ex in exs] and b["fold_dev"].all()
    # without the slice the game is a train game again
    assert [g[1] for g in _anchor(embed, [(str(held), 0)], folds, "train", shuffle=False, holdout=False).games] == [0]
    # the slice's examples are refused in a train batch
    with pytest.raises(ValueError, match="other fold"):
        collate_lookahead(exs, "train")


def test_anchor_stream_reads_a_store_of_several_parts(embed, store, tmp_path):
    """A path naming several stores of one seed stream (`open_store`'s comma form) is read game by
    game from the part that holds it."""
    parts = []
    for k, g in enumerate((0, 12)):
        part = tmp_path / f"v2t405-h0x0-part{k}"
        shutil.copytree(store, part)
        idx = [json.loads(ln) for ln in open(part / "index.jsonl")]
        (part / "index.jsonl").write_text("".join(json.dumps(e) + "\n" for e in idx if e["g"] == g))
        parts.append(str(part))
    ds = _anchor(embed, [(",".join(parts), 0)], shuffle=False)
    whole = list(_anchor(embed, [(store, 0)], shuffle=False))
    exs = list(ds)
    assert [g[1] for g in ds.games] == [0, 12] and len(exs) == len(whole)
    assert [(ex["id_seed"], ex["meta_s"]) for ex in exs] == [(ex["id_seed"], ex["meta_s"]) for ex in whole]


def test_void_candidates_are_marked_for_the_evaluators_limit(embed):
    """`tilt_void` is true for a candidate whose option was searched and came back void on both
    rolls; the evaluator sums the student's mass on them."""
    exs = list(_searched(embed, "tilt"))
    joins = _joins()
    b = collate_lookahead(exs)
    assert b["tilt_void"].any() and not (b["tilt_void"] & b["tilt_s"]).any() and (b["tilt_void"] <= b["cand_mask"]).all()
    n = 0
    for k, ex in enumerate(exs):
        game, gj = joins[ex["id_seed"]]
        j = next(j for j in gj.rows if j.reason is None and game.decisions[j.dec]["s"] == ex["meta_s"])
        cand = {oi: c for c, ois in enumerate(ex["meta_cand_opts"]) for oi in ois}
        void = {cand[j.o_to_dec[o["o"]]] for o in j.row["opts"] if o["o"] != 0 and o.get("kind") == ["void", "skip"]}
        marked = set(torch.nonzero(b["tilt_void"][k]).flatten().tolist())
        assert marked <= void  # a candidate with a valued option of the same label is in S, not void
        assert marked == {c for c in void if not bool(ex["tilt_s"][c]) and int(ex["tilt_why"][c]) == VOID}
        n += len(marked)
    assert n == int(b["tilt_void"].sum()) > 0


def test_the_split_is_checked_again_at_collation(embed):
    folds = Folds(frozenset({K12}), 2)
    train = list(_searched(embed, "tilt", folds=folds, split="train"))[:3]
    dev = list(_searched(embed, "tilt", folds=folds, split="dev"))[:3]
    assert collate_lookahead(train, "train")["fold_dev"].tolist() == [False] * 3
    assert collate_lookahead(dev, "dev")["fold_dev"].tolist() == [True] * 3
    assert len(collate_lookahead(train + dev)["fold_dev"]) == 6  # no split named: nothing to check
    with pytest.raises(ValueError, match="other fold"):
        collate_lookahead(train + dev[:1], "train")
    with pytest.raises(ValueError, match="other fold"):
        collate_lookahead(train[:1] + dev, "dev")


def test_the_loaders_values_are_finite_on_s_or_the_batch_is_refused(embed):
    exs = list(_searched(embed, "tilt"))[:4]
    check_tilt(collate_lookahead(exs))
    for bad in (float("nan"), float("inf")):
        broken = [dict(ex) for ex in exs]
        v = broken[1]["tilt_v"].clone()
        v[int(torch.nonzero(broken[1]["tilt_s"])[0]), 0] = bad
        broken[1]["tilt_v"] = v
        with pytest.raises(ValueError, match="two finite values"):
            collate_lookahead(broken)
    one = [dict(ex) for ex in exs]
    s = torch.zeros_like(one[0]["tilt_s"])
    s[0] = True
    one[0]["tilt_s"], one[0]["tilt_v"] = s, torch.where(s[:, None], one[0]["tilt_v"], torch.full_like(one[0]["tilt_v"], float("nan")))
    with pytest.raises(ValueError, match="size of S"):
        collate_lookahead(one)
    b = collate_lookahead(exs)
    b["tilt_s"][0, -1] = True  # a member on a closed candidate, in a batch handed to attach_tilt
    b["cand_mask"][0, -1] = False
    with pytest.raises(ValueError):
        attach_tilt(b, torch.zeros(b["cand_mask"].shape), 0.05)


def test_attach_tilt_fills_the_target_from_the_teachers_log_probabilities(embed):
    exs = list(_searched(embed, "tilt"))[:6] + list(_searched(embed, "other", other_keep=1.0))[:2]
    b = collate_lookahead(exs)
    g = torch.Generator().manual_seed(1)
    logits = torch.randn(b["cand_mask"].shape, generator=g).masked_fill(~b["cand_mask"], float("-inf"))
    logp = torch.log_softmax(logits, -1)
    out = attach_tilt(b, logp, 0.025)
    assert out is b
    y, p = b["tilt_y"], torch.exp(logp.double())
    assert y.dtype == torch.float32 and (y[6:] == 0).all()
    assert torch.allclose(y[:6].sum(-1), torch.ones(6), atol=1e-6)
    # attach_tilt normalizes the scores again in float64: log-probabilities in, the same law out
    lp64 = torch.log_softmax(logp.double(), -1)
    ref = tilt_batch(lp64, b["tilt_v"].mean(-1), b["tilt_s"], 0.025)  # the values as they are: NaN outside S
    assert torch.equal(y[:6], ref[:6].float()) and torch.isfinite(y).all()
    assert torch.allclose(lp64.exp(), p, atol=1e-6)
    outside = ~b["tilt_s"][:6]
    assert torch.equal(y[:6][outside], lp64.exp()[:6][outside].float())  # the teacher's own probability outside S
    assert (y[:6][~b["cand_mask"][:6]] == 0).all()
    moved = (y[:6].double() - p[:6]).abs().sum(-1)
    assert (moved > 1e-4).any()
    # a higher temperature moves less; the batch's raw material is not consumed by a call
    attach_tilt(b, logp, 0.1)
    assert ((b["tilt_y"][:6].double() - p[:6]).abs().sum(-1) <= moved + 1e-6).all()
    # the teacher's own distribution at equal values: with S's values equal, y is p
    b["tilt_v"] = torch.where(b["tilt_s"].unsqueeze(-1), torch.full_like(b["tilt_v"], 0.5), b["tilt_v"])
    attach_tilt(b, logp, 0.01)
    assert torch.allclose(b["tilt_y"][:6].double(), p[:6], atol=1e-7)


def test_attach_tilt_closes_masked_candidates_whatever_their_score(embed):
    """Both reviews of the data path: the pointer fills a masked slot with -1e9, which is finite,
    and a closed candidate that scored high took the target's mass."""
    exs = list(_searched(embed, "tilt"))
    b = collate_lookahead(exs)
    mask = b["cand_mask"]
    assert not mask.all()  # the batch has padding
    g = torch.Generator().manual_seed(2)
    logits = torch.randn(mask.shape, generator=g)
    clean = torch.log_softmax(logits.masked_fill(~mask, float("-inf")), -1)
    want = attach_tilt(b, logits.masked_fill(~mask, float("-inf")), 0.05)["tilt_y"].clone()
    # log-probabilities or logits give one target, up to float32 rounding of the former
    assert torch.allclose(attach_tilt(b, clean, 0.05)["tilt_y"], want, atol=1e-6)
    for fill in (-1e9, 0.0, 50.0, float("nan")):  # the pointer's fill, and scores a closed slot must not have
        got = attach_tilt(b, torch.where(mask, logits, torch.full_like(logits, fill)), 0.05)["tilt_y"]
        assert torch.equal(got, want), fill
        assert (got[~mask] == 0).all() and torch.allclose(got.sum(-1), torch.ones(len(exs)), atol=1e-6)
    # a candidate the batch's mask closes inside a window's own length is closed too
    b2 = collate_lookahead(exs)
    row = next(k for k in range(len(exs)) if int(mask[k].sum()) > int(b2["tilt_s"][k].sum()) + 1)
    col = int(torch.nonzero(mask[row] & ~b2["tilt_s"][row])[0])
    b2["cand_mask"][row, col] = False
    y = attach_tilt(b2, logits, 0.05)["tilt_y"]
    assert y[row, col] == 0 and abs(float(y[row].sum()) - 1) < 1e-6
    for t in (0.0, -0.1, float("nan")):
        with pytest.raises(ValueError, match="temperature"):
            attach_tilt(b, clean, t)
    with pytest.raises(ValueError, match="scores"):
        attach_tilt(b, clean[:, :-1], 0.05)


# ------------------------------------------------------------------ the three streams' passes


def _keys(b, lo, hi):
    return list(zip(b["game"][lo:hi].tolist(), b["dec_seq"][lo:hi].tolist()))


def test_batches_draw_fixed_counts_and_drop_no_window(embed, store):
    folds = Folds(frozenset(), 2)
    tilt = _searched(embed, "tilt", folds=folds, split="train", shuffle=True)
    other = _searched(embed, "other", folds=folds, split="train", shuffle=True, other_keep=1.0)
    anchor = _anchor(embed, [(store, 0)], folds, "train")
    batches = LookaheadBatches(tilt, other, anchor, counts=(4, 4, 8), workers=(0, 0, 0), buffer=(16, 16, 16),
                               split="train", track_unique=(True, True, True))
    it = iter(batches)
    drawn: list[Counter] = [Counter(), Counter(), Counter()]
    for _ in range(13):  # 52 tilted windows: two passes of the 25 and two windows of a third
        b = next(it)
        assert b["stream"].tolist() == [0] * 4 + [1] * 4 + [2] * 8
        assert b["tilt_on"].tolist() == [True] * 4 + [False] * 12
        assert set(CONTRACT) <= set(b)
        for k, (lo, hi) in enumerate(((0, 4), (4, 8), (8, 16))):
            drawn[k].update(_keys(b, lo, hi))
    # 25 is not a multiple of 4: the last window of a pass is carried into the next, none dropped
    assert batches.draws == [52, 52, 104] and batches.restarts[0] == 2 and batches.passes is batches.restarts
    assert len(drawn[0]) == 25 and sorted(drawn[0].values()) == [2] * 23 + [3] * 2
    assert [len(u or ()) for u in batches.unique] == [25, 52, 104] and max(drawn[1].values()) == 1
    st = batches.stats()
    assert st["unique"] == [25, 52, 104] and st["draws"] == [52, 52, 104]
    # the datasets' counts arrive with the windows, at the end of each pass: what the two passes
    # ended so far set aside is on the batches (the third is under way)
    assert batches.stream_counts[0]["set_aside:old_differs"] == 2 * 2
    assert batches.stream_counts[0]["games"] == 2
    assert BATCH == (64, 64, 128)


def test_default_batch_is_exactly_its_three_counts(embed, store):
    batches = lookahead_batches([str(FIXTURE)], [(store, 0)], embed, None, "", split="all", workers=(0, 0, 0),
                                other_keep=1.0)
    b = next(iter(batches))
    assert b["stream"].tolist() == [0] * 64 + [1] * 64 + [2] * 128
    assert b["tilt_on"].tolist() == [True] * 64 + [False] * 192
    assert batches.draws == [64, 64, 128] and batches.restarts[0] == 2  # 25 tilted windows a pass
    assert len(batches.unique[0] or ()) == 25


def test_workers_with_uneven_shards_cover_every_window(embed, store, tmp_path):
    """A run of two directories read by three workers: one worker has nothing, the others end on
    part batches. Every tilted window of a pass is drawn once before any is drawn twice."""
    run = _two_dirs(tmp_path)
    tilt = _searched(embed, "tilt", run=run, shuffle=True)
    other = _searched(embed, "other", run=run, shuffle=True, other_keep=1.0)
    anchor = _anchor(embed, [(store, 0)])
    per_game = Counter(ex["id_seed"] for ex in _searched(embed, "tilt", run=run))
    # 21 and 4 tilted windows: neither shard, nor the pass of 25, is a whole number of batches of 6
    assert sorted(per_game.values()) == [4, 21] and all(n % 6 for n in [*per_game.values(), 25])
    batches = LookaheadBatches(tilt, other, anchor, counts=(6, 4, 8), workers=(3, 0, 0), buffer=(8, 8, 8))
    it = iter(batches)
    drawn: Counter = Counter()
    for k in range(9):
        b = next(it)
        assert b["stream"].tolist() == [0] * 6 + [1] * 4 + [2] * 8
        drawn.update(_keys(b, 0, 6))
        if k == 3:
            assert max(drawn.values()) == 1  # 24 windows, all of the first pass
    # 54 draws: two whole passes of 25 and four windows of a third
    assert len(drawn) == 25 and sorted(drawn.values()) == [2] * 21 + [3] * 4
    assert batches.draws[0] == 54 and batches.restarts[0] == 2 and len(batches.unique[0] or ()) == 25
    # a worker's counts arrive when its share of a pass ends: two passes, and perhaps a game of the third
    assert batches.stream_counts[0]["kept"] in {42 * 2, 42 * 2 + 14, 42 * 2 + 28, 42 * 3}
    del it, batches


def test_an_empty_stream_raises_a_clear_error(embed, store):
    folds = Folds(frozenset(), 2)  # no matchup is in the development fold
    tilt = _searched(embed, "tilt", folds=folds, split="dev")
    other = _searched(embed, "other", folds=folds, split="train", other_keep=1.0)
    anchor = _anchor(embed, [(store, 0)], folds, "train")
    assert tilt.games == []
    batches = LookaheadBatches(tilt, other, anchor, counts=(4, 4, 8), workers=(0, 0, 0))
    with pytest.raises(RuntimeError, match="the tilt stream gave no window"):
        next(iter(batches))
    # a stream asked for nothing is not read
    batches = LookaheadBatches(tilt, other, anchor, counts=(0, 4, 8), workers=(0, 0, 0))
    assert next(iter(batches))["stream"].tolist() == [1] * 4 + [2] * 8


def test_a_pass_ends_with_its_counts_when_asked(embed):
    ds = _searched(embed, "tilt")
    assert all(COUNTS_KEY not in ex for ex in ds)
    ds = _searched(embed, "tilt")
    ds.emit_counts = True
    exs = list(ds)
    assert sum(COUNTS_KEY in ex for ex in exs) == 1 and exs[-1][COUNTS_KEY]["kept"] == 42
    assert "games" not in exs[-1][COUNTS_KEY]  # counted when the games were listed, not in the pass
    assert list(ds)[-1][COUNTS_KEY]["kept"] == 42  # the second pass's own, not the running total


# ------------------------------------------------------------------ the development pass and the factory


def _dev_keys(dp) -> list[tuple[int, int, int, int]]:
    out = []
    for b in dp:
        assert b["fold_dev"].all() and len(set(b["stream"].tolist())) == 1
        out += list(zip(b["stream"].tolist(), b["game"].tolist(), b["dec_seq"].tolist(), b["seat"].tolist()))
    return out


def test_the_development_pass_visits_every_dev_window_once_in_a_fixed_order(embed, store):
    folds = Folds(frozenset({K12}), 2)
    dp = DevPass([str(FIXTURE)], [(store, 0)], embed, None, "", folds, batch=7, workers=(0, 0, 0))
    first = _dev_keys(dp)
    assert len(first) == len(set(first)) == sum(dp.windows)
    # every window of the fold: the tilted stream, the other stream unthinned, the anchor stream
    want = []
    for k, ds in enumerate((_searched(embed, "tilt", folds=folds, split="dev"),
                            _searched(embed, "other", folds=folds, split="dev", other_keep=1.0),
                            _anchor(embed, [(store, 0)], folds, "dev", shuffle=False))):
        exs = list(ds)
        assert exs and all(ex["id_fold_dev"] for ex in exs)
        want += [(k, ex["id_game"], ex["meta_s"], ex["meta_p"]) for ex in exs]
    assert first == want  # in the listing order, the streams one after another
    assert dp.windows == [sum(1 for k in want if k[0] == s) for s in range(3)]
    assert {g for _, g, _, _ in first} == {game_id(NAME, G12), game_id("v2t405-h0x0-fixture", G12)}
    assert dp.counts[0]["kept"] == 14 and dp.counts[1]["games_other_fold"] == 1
    # a second pass is the same; workers change the order at most, never the set
    assert _dev_keys(dp) == first
    with_workers = _dev_keys(DevPass([str(FIXTURE)], [(store, 0)], embed, None, "", folds, batch=7, workers=(2, 2, 2)))
    assert sorted(with_workers) == sorted(first) and len(with_workers) == len(first)


def test_the_trainers_factory_gives_the_train_stream_and_the_dev_pass(embed, store):
    cfg = {"embed": embed, "surface_tasks": ""}
    b = next(iter(batches("train", cfg, None, 16, 0, runs=str(FIXTURE), stores=f"{store}:0",
                          counts=(4, 4, 8), workers=(0, 0, 0))))
    assert b["stream"].tolist() == [0] * 4 + [1] * 4 + [2] * 8 and not b["fold_dev"].any()
    assert set(CONTRACT) <= set(b)
    dev = batches("dev", cfg, None, 16, 0, runs=[str(FIXTURE)], stores=[(store, 0)], workers=(0, 0, 0))
    assert isinstance(dev, DevPass) and all(bb["fold_dev"].all() for bb in dev)
    with pytest.raises(ValueError, match="surface_tasks"):
        batches("train", {"embed": embed}, None, 16, runs=str(FIXTURE), stores=f"{store}:0")
    with pytest.raises(ValueError, match="do not make a batch"):
        batches("train", cfg, None, 256, runs=str(FIXTURE), stores=f"{store}:0", counts=(4, 4, 8))
    with pytest.raises(ValueError, match="anchor stores"):
        batches("train", cfg, None, 256, runs=str(FIXTURE))
    with pytest.raises(ValueError, match="split"):
        batches("val", cfg, None, 256, runs=str(FIXTURE), stores=f"{store}:0")
