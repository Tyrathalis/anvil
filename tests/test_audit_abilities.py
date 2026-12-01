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


def test_the_trainer_does_not_take_its_table_from_the_checkpoint_config():
    """big-run/iter-405's config names the pre-merge table; an arm without the switch must load none."""
    from anvil.training.rl import trainer_abilities

    cfg = {"abilities": "data/embeddings/abil-old"}
    assert trainer_abilities(None, cfg) is None
    assert trainer_abilities("data/embeddings/abil-new", cfg) == "data/embeddings/abil-new"
    assert trainer_abilities(None, {}) is None
