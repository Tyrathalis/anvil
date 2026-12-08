"""ADR-0125 layer 2: windows from a set of stores whose game indices overlap."""

import json

import pytest

from anvil.training import critic_data as cd


class _PW:
    def __init__(self, *a, **k):
        self.full_vis = k.get("full_vis")

    def _examples(self, store, g):
        for w in range(4):
            yield {"store": store.name, "g": g, "w": w}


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
