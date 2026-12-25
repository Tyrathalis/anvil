"""Online surface distillation (audit 11-27): the served surface heads train beside the policy from the search's sub-rows."""

from __future__ import annotations

import json
import types

import torch

from anvil.training.rl import (
    path_grad_norms,
)
from anvil.training.selfplay import abilities_arg, guard_flags
from tests._tiny import tiny_net


def test_selfplay_abilities_arg_and_surf_distill_guard():
    a = types.SimpleNamespace(server_args="--abilities data/embeddings/abil-test --foo 1")
    assert abilities_arg(a) == "data/embeddings/abil-test"
    b = types.SimpleNamespace(server_args="--abilities=data/embeddings/abil-eq")
    assert abilities_arg(b) == "data/embeddings/abil-eq"
    c = types.SimpleNamespace(server_args="")
    assert abilities_arg(c) is None

    rl = {"mean": {"kl_mu": 0.01}, "med": {"surf_distill_share": 0.25}}
    assert guard_flags({}, rl, None, surf_distill_share_max=0.15) == [
        "guard: surf_distill_share 0.25 > 0.15"
    ]
    assert guard_flags({}, rl, None, surf_distill_share_max=0.30) == []


def test_online_surface_distill_reads_ingested_store_and_updates_surf_head(tmp_path):
    """End-to-end check that OnlineSurfaceDistill reads search.jsonl + TrajectoryStore
    headers, builds a group batch, computes distill_loss, and sends gradients to surf_*."""
    import zstandard as zstd
    from safetensors.torch import save_file

    from anvil.training.surface_distill import OnlineSurfaceDistill

    # 1. Tiny fake embedding stem
    embed_stem = tmp_path / "emb"
    save_file({"embeddings": torch.randn(4, 16)}, f"{embed_stem}.safetensors")
    (tmp_path / "emb.json").write_text(
        json.dumps({"names": ["<unk>", "Plains", "Island", "Grizzly Bears"]})
    )

    # 2. Tiny fake ingested TrajectoryStore (manifest.json + index.jsonl + games.zst + search.jsonl)
    store_dir = tmp_path / "store"
    store_dir.mkdir()
    header = {
        "k": "game",
        "sv": 3,
        "g": 0,
        "seed": 12345,
        "fmt": "Commander",
        "players": [{"name": "Anvil(1)", "cmd": []}, {"name": "Anvil(2)", "cmd": []}],
    }
    raw = (json.dumps(header) + "\n").encode()
    comp = zstd.ZstdCompressor().compress(raw)
    (store_dir / "obs-0000.zst").write_bytes(comp)
    (store_dir / "index.jsonl").write_text(
        json.dumps(
            {
                "g": 0,
                "seed": 12345,
                "file": "obs-0000.zst",
                "off": 0,
                "clen": len(comp),
                "rlen": len(raw),
                "decisions": 0,
            }
        )
        + "\n"
    )
    (store_dir / "manifest.json").write_text(
        json.dumps(
            {"run_id": "test", "games": 1, "decisions": 0, "obs_schema": 3, "pool_version": "test"}
        )
        + "\n"
    )
    frame = {
        "p": 0,
        "t": 2,
        "s": 5,
        "m": "chooseSingleEntityForEffect",
        "opts": [{"e": 10}, {"e": 11}],
        "args": {"surf": "entity_one", "min": 1, "max": 1},
        "obs": {
            "glob": {"turn": 2, "ph": "MAIN1", "ap": 0},
            "players": [
                {"life": 40, "hand": 1, "lib": 80, "cmdcast": []},
                {"life": 40, "hand": 1, "lib": 80, "cmdcast": []},
            ],
            "ents": [
                {"e": 10, "n": "Plains", "z": "battlefield", "c": 0},
                {"e": 11, "n": "Island", "z": "battlefield", "c": 0},
            ],
        },
        "hist": [],
    }
    srow = {
        "ev": "search",
        "seed": 12345,
        "seat": 0,
        "sw": 0,
        "t": 2,
        "ph": "MAIN1",
        "sub": [
            {
                "kind": "entity_one",
                "n": 2,
                "min": 1,
                "max": 1,
                "frame": frame,
                "ans": [{"a": [0], "v": [0.70]}, {"a": [1], "v": [0.40]}],
            }
        ],
    }
    (store_dir / "search.jsonl").write_text(json.dumps(srow) + "\n")

    osd = OnlineSurfaceDistill(
        [store_dir], embed_stem, None, kinds={"entity_one"}, temp=0.025, batch_groups=4, seed=0
    )
    assert len(osd) == 1
    batch = osd.next_batch("cpu")
    assert batch is not None
    assert int(batch["distill_group"].max()) == 0
    assert batch["opt_row"].shape[0] == 2

    # Run forward + distill_loss on a tiny matching net
    from anvil.encoder.transform import ENTITY_FEATURES, GLOBAL_FEATURES, HISTORY_K
    from anvil.training.dataset import default_methods

    net = tiny_net(
        n_entity_features=len(ENTITY_FEATURES),
        n_global=len(GLOBAL_FEATURES),
        n_methods=len(default_methods()),
        history_k=HISTORY_K,
        n_sa=0,
    )
    net.train()
    import contextlib

    loss, stats = osd.loss(net, batch, contextlib.nullcontext(), grad=True)
    assert float(loss.detach()) >= 0.0
    assert stats["groups"] == 1
    loss.backward()
    gns = path_grad_norms(net)
    assert gns["gn_path_surf"] > 0.0
