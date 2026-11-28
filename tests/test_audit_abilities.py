"""The trainer's ability table (audit 11-27): the loop hands the trainer the table its servers serve."""

import types

from anvil.training.selfplay import abilities_arg


def test_the_loop_reads_the_table_from_the_server_args():
    assert abilities_arg(
        types.SimpleNamespace(server_args="--abilities data/embeddings/abil-test --foo 1")
    ) == ("data/embeddings/abil-test")
    assert abilities_arg(
        types.SimpleNamespace(server_args="--abilities=data/embeddings/abil-eq")
    ) == ("data/embeddings/abil-eq")
    assert abilities_arg(types.SimpleNamespace(server_args="")) is None
    assert abilities_arg(types.SimpleNamespace(abilities="x", server_args="--abilities y")) == "x"
