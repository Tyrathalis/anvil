"""ADR-0125 layer 2: windows from a set of stores whose game indices overlap."""

import json

import pytest

from anvil.training import critic_data as cd


class _PW:
    def __init__(self, *a, **k):
        self.full_vis = k.get("full_vis")
        self.only_seats, self.window_keep, self.keep_rng = None, 1.0, None

    def _examples(self, store, g):
        if g == 666:
            raise ValueError("a game the featurizer refuses")
        for w in range(4):
            seat = w % 2
            if self.only_seats is not None and seat not in self.only_seats:
                continue
            if self.window_keep < 1.0 and self.keep_rng is not None and self.keep_rng.random() >= self.window_keep:
                continue
            yield {"store": store.name, "g": g, "w": w, "seat": seat}


class _TS:
    def __init__(self, root):
        self.name = str(root).rsplit("/", 1)[-1]


def _store(tmp, name, games, schema=3, pool="p"):
    d = tmp / name
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"obs_schema": schema, "pool_version": pool}))
    (d / "index.jsonl").write_text("".join(json.dumps({"g": g}) + "\n" for g in games))
    return str(d)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(cd, "PriorityWindows", _PW)
    monkeypatch.setattr(cd, "TrajectoryStore", _TS)


def test_overlapping_game_indices_are_read_once_each_and_split_by_store_and_game(tmp_path, fake):
    stores = [_store(tmp_path, "a-i000", range(200)), _store(tmp_path, "a-i001", range(200))]
    assert cd.select_stores([str(tmp_path / "a-i*"), str(tmp_path / "nothing*")]) == stores
    tr = cd.StoreSetWindows(stores, "stem", split="train")
    va = cd.StoreSetWindows(stores, "stem", split="val", shuffle=False)
    got_tr = {(x["store"], x["g"]) for x in tr}
    got_va = {(x["store"], x["g"]) for x in va}
    assert not got_tr & got_va and len(got_tr | got_va) == 400  # both stores' game 7 are different games
    assert 5 <= len(got_va) <= 40  # one in twenty, by hash
    assert all(cd.split_of(s, g) == "val" for s, g in got_va)
    # a game's split does not depend on which other stores are named
    alone = {(x["store"], x["g"]) for x in cd.StoreSetWindows(stores[:1], "stem", split="val")}
    assert alone == {k for k in got_va if k[0] == "a-i000"}


def test_keep_thins_windows_and_the_buffer_permutes_them(tmp_path, fake):
    stores = [_store(tmp_path, "b-i000", range(100))]
    full = list(cd.StoreSetWindows(stores, "stem", split=None, shuffle=False))
    assert len(full) == 400
    thin = list(cd.StoreSetWindows(stores, "stem", split=None, keep=0.25))
    assert 50 < len(thin) < 150
    key = lambda x: (x["g"], x["w"])  # noqa: E731
    buf = list(cd.StoreSetWindows(stores, "stem", split=None, shuffle=False, buffer=64))
    assert sorted(map(key, buf)) == sorted(map(key, full)) and list(map(key, buf)) != list(map(key, full))
    # a second epoch walks the games in another order
    ds = cd.StoreSetWindows(stores, "stem", split=None)
    assert [x["g"] for x in ds] != [x["g"] for x in ds]
    sub = cd.StoreSetWindows(stores, "stem", split=None, max_games=10)
    assert len(sub) == 10 and len(list(sub)) == 40


def test_stores_of_two_eras_are_refused(tmp_path, fake):
    stores = [_store(tmp_path, "c-i000", range(5)), _store(tmp_path, "c-i001", range(5), schema=2)]
    with pytest.raises(ValueError, match="different"):
        cd.StoreSetWindows(stores, "stem")
    with pytest.raises(ValueError, match="no stores"):
        cd.StoreSetWindows([], "stem")


def test_the_paired_read_bootstraps_over_games():
    import importlib.util
    from pathlib import Path

    import numpy as np

    spec = importlib.util.spec_from_file_location("critic_read", Path(__file__).parent.parent / "scripts" / "critic_read.py")
    assert spec is not None and spec.loader is not None
    cr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cr)
    rng = np.random.default_rng(0)
    y = rng.random(300)
    good, bad = y + 0.1 * rng.standard_normal(300), y + 1.0 * rng.standard_normal(300)
    games = [f"s:{i // 3}" for i in range(300)]
    r = cr.paired_read(good, bad, y, games, boot=200)
    assert r["games"] == 100 and r["n"] == 300
    assert r["critic"] > r["ref"] and abs(r["margin"] - (r["critic"] - r["ref"])) < 2e-4
    assert r["margin"] > 3 * r["margin_se"] > 0
    same = cr.paired_read(good, good, y, games, boot=50)
    assert same["margin"] == 0 and same["margin_se"] == 0


def test_only_the_models_seats_give_windows_and_validation_repeats(tmp_path, fake):
    assert cd.model_seats("m13-nosearch-i177h0-20261129-070854") == {0}
    assert cd.model_seats("m13-nosearch-i177m1-20261129-070854") == {1}
    assert cd.model_seats("m13-nosearch-i177-20261129-070854") is None
    assert cd.model_seats("m13-control2-i060-20261204-120832") is None
    stores = [_store(tmp_path, "x-i000h1-20261129-070854", range(50)), _store(tmp_path, "x-i000-20261129-070854", range(50))]
    got = list(cd.StoreSetWindows(stores, "stem", split=None))
    assert {x["seat"] for x in got if "h1" in x["store"]} == {1}
    assert {x["seat"] for x in got if "h1" not in x["store"]} == {0, 1}
    val = cd.StoreSetWindows(stores, "stem", split=None, shuffle=False, keep=0.5)
    first = [(x["store"], x["g"], x["w"]) for x in val]
    assert first == [(x["store"], x["g"], x["w"]) for x in val] and 100 < len(first) < 200
    assert len({x[0] for x in first[:20]}) == 2  # an early stop has read both stores
    tr = cd.StoreSetWindows(stores, "stem", split=None, keep=0.5)
    assert sorted((x["store"], x["g"], x["w"]) for x in tr) != sorted((x["store"], x["g"], x["w"]) for x in tr)


def test_a_refused_game_is_skipped_and_many_stop_the_stream(tmp_path, fake):
    ok = cd.StoreSetWindows([_store(tmp_path, "y-i000", list(range(600)) + [666])], "stem", split=None)
    assert len(list(ok)) == 4 * 600 and ok.skipped == 1
    bad = cd.StoreSetWindows([_store(tmp_path, "y-i002", list(range(10)))], "stem", split=None)
    setattr(bad.pw, "_examples", lambda st, g: (_ for _ in ()).throw(ValueError("all bad")))  # noqa: B010
    with pytest.raises(RuntimeError, match="failed to featurize"):
        list(bad)


def test_midrank_spearman_averages_ties():
    import numpy as np

    from anvil.training.finetune_value import midrank_spearman

    y = np.array([0, 0, 0, 1, 1, 1], dtype=float)
    a = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    assert midrank_spearman(a, y) == midrank_spearman(a[::-1], y[::-1])  # row order does not matter
    assert 0.87 < midrank_spearman(a, y) < 0.89


def test_lazy_obs_frame_matches_the_eager_parse():
    """`decode_frame(lazy_obs=True)` leaves a dec's observation as bytes and `obs_of` parses it in
    place to the same value; a record the split does not fit is parsed whole."""
    import zstandard

    from anvil.store.trajectories import OBS_SCHEMA_VERSION, LazyObs, decode_frame, obs_of

    obs = {"glob": {"turn": 3}, "players": [{"life": 40}], "ents": [{"e": 1, "n": 'say ,"obs": twice'}]}
    recs = [
        {"k": "game", "sv": OBS_SCHEMA_VERSION, "g": 7},
        {"k": "dec", "s": 1, "p": 0, "m": "chooseSpellAbilityToPlay", "args": {"t": 'a "quoted" ,"obs": text'}, "obs": obs},
        {"k": "ret", "s": 1, "v": 2},
        {"k": "dec", "s": 2, "p": 1, "m": "declareAttackers", "obs": None},
        # obs is not the last key: the split's tail is not an object, so the record is parsed whole
        {"k": "dec", "s": 3, "p": 0, "m": "x", "obs": obs, "late": 1},
        {"k": "end"},
    ]
    data = zstandard.ZstdCompressor().compress("\n".join(json.dumps(r, separators=(",", ":")) for r in recs).encode())
    _, eager, _, _ = decode_frame(data)
    _, lazy, _, _ = decode_frame(data, lazy_obs=True)
    assert isinstance(lazy[0]["obs"], LazyObs) and lazy[1]["obs"] is None and lazy[2]["obs"] == obs
    assert obs_of(lazy[0]) == obs and lazy[0]["obs"] == obs
    assert lazy == eager


def test_cycle_runs_pass_after_pass_with_the_buffer_kept(tmp_path, fake):
    """With `cycle` the stream does not end: every game comes round again in each pass, a pass draws
    its own windows, and the buffer is never flushed between passes."""
    import itertools

    stores = [_store(tmp_path, "z-i000", list(range(50)))]
    one = list(cd.StoreSetWindows(stores, "stem", split=None, keep=0.5, buffer=16))
    ds = cd.StoreSetWindows(stores, "stem", split=None, keep=0.5, buffer=16, cycle=True)
    got = list(itertools.islice(iter(ds), 3 * len(one)))
    assert len(got) == 3 * len(one)  # it did not stop at one pass
    per_game = {}
    for x in got:
        per_game.setdefault(x["g"], []).append(x["w"])
    assert len(per_game) >= 45  # at half the windows a game can draw none in a pass, rarely in three
    assert len({tuple(sorted(v)) for v in per_game.values()}) > 1
    with pytest.raises(RuntimeError, match="no windows"):
        list(itertools.islice(iter(cd.StoreSetWindows(stores, "stem", split=None, keep=0.0, cycle=True)), 5))
