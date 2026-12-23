"""The harness gives v2's seat the pool's names list (interface version 6, point 8; `--v2-names`)."""

from __future__ import annotations

import types

import pytest

import anvil.pool
from anvil.bridge.harness import orchestrator as O


def args(forge_args=None, v2_names=None):
    return types.SimpleNamespace(forge_args=forge_args, v2_names=v2_names)


def test_a_v2_run_on_a_known_pool_gets_the_pools_list_copied_and_hashed(tmp_path, monkeypatch):
    monkeypatch.setattr(anvil.pool, "POOL_DIR", tmp_path)
    (tmp_path / "pool-abcd1234-names.txt").write_text("Fire\nSol Ring\n")
    run = tmp_path / "run"
    run.mkdir()
    fields, opts = O._v2_names(args("-v2frame beside-results -v2seat random"), {"pool_version": "abcd1234"}, run)
    assert opts == [f"-Danvil.v2.names={(run / 'v2-names.txt').resolve()}"]
    assert (run / "v2-names.txt").read_text() == "Fire\nSol Ring\n"
    assert fields["v2_names"] == "v2-names.txt" and len(fields["v2_names_sha256"]) == 64


def test_a_run_without_v2_gets_no_list_and_an_explicit_list_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(anvil.pool, "POOL_DIR", tmp_path)
    (tmp_path / "pool-abcd1234-names.txt").write_text("Fire\n")
    (tmp_path / "mine.txt").write_text("Ice\n")
    assert O._v2_names(args("-search"), {"pool_version": "abcd1234"}, tmp_path) == ({}, [])
    fields, _ = O._v2_names(args("-v2seat random", str(tmp_path / "mine.txt")), {}, tmp_path)
    assert fields["v2_names_source"].endswith("mine.txt")
    with pytest.raises(SystemExit):
        O._v2_names(args("-v2seat random", str(tmp_path / "missing.txt")), {}, tmp_path)


def test_a_precon_pools_list_is_found_by_its_version_alone(tmp_path, monkeypatch):
    # a run on a pairs file sets no pool format
    monkeypatch.setattr(anvil.pool, "POOL_DIR", tmp_path)
    (tmp_path / "precon").mkdir()
    (tmp_path / "precon" / "pool-869c95f1-names.txt").write_text("Fire\n")
    fields, _ = O._v2_names(args("-v2seat random"), {"pool_version": "869c95f1"}, tmp_path)
    assert fields["v2_names_source"].endswith("precon/pool-869c95f1-names.txt")


def test_a_known_pool_without_its_list_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(anvil.pool, "POOL_DIR", tmp_path)
    with pytest.raises(SystemExit):
        O._v2_names(args("-v2seat random"), {"pool_version": "abcd1234"}, tmp_path)
