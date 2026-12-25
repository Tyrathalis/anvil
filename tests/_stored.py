"""The local trajectory store and checkpoints that the tests of version 1's featurizer and network read.
A bare checkout has none of them, and those tests skip."""

from __future__ import annotations

from pathlib import Path

import pytest

STORE = Path("data/trajectories/pilotv2-20260821-155339")
EMBED = Path("data/embeddings/cf2ca6ba-qwen3.safetensors")
CKPT = Path("data/training/d5-combat/last.pt")
STEM = str(EMBED).removesuffix(".safetensors")

have_local = STORE.exists() and EMBED.exists() and CKPT.exists()
needs_local = pytest.mark.skipif(not have_local, reason="local pilot data not present")


def era_store(path):
    """Open a trajectory store, skipping the calling test when the store
    predates the current obs schema. Fixture stores are era-scoped assets
    (never read across a dataset boundary): a skip here means the pinned
    fixture store must be regenerated on the current jar and the STORE
    path repointed — the skip reason is the reminder, not the resolution.
    """
    from anvil.store.trajectories import open_store

    store = open_store(str(path))
    idx = store.game_indices()
    if idx:
        try:
            store.game(idx[0])
        except ValueError as e:
            if "schema version" in str(e):
                pytest.skip(f"era-scoped fixture store {path}: {e}")
            raise
    return store


def load_net(ckpt_path: Path = CKPT):
    """The checkpoint's network for serving. Parameters newer than the checkpoint load at their fresh init."""
    import torch

    from anvil.training.dataset import default_methods
    from anvil.training.train import build_net

    ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
    net = build_net(STEM, ckpt["config"]["pool_manifest"], len(default_methods()),
                    n_sa=ckpt["config"].get("sa_vocab_size", 0))
    net.load_compat(ckpt["model"])
    net.eval()
    return net


def featurizer():
    from anvil.bridge.featurize import Featurizer
    from anvil.training.dataset import default_methods

    return Featurizer(STEM, default_methods())


def walk(keep, n: int, games: int) -> list[tuple[dict, dict, list, list]]:
    """The first `n` decisions of the store's first `games` games that `keep` takes and that hold an
    observation: (decision, header, the decisions before it, all the game's decisions)."""
    store = era_store(STORE)
    got = []
    for g in store.game_indices()[:games]:
        traj = store.game(g)
        for i, dec in enumerate(traj.decisions):
            if dec.get("obs") is not None and keep(dec):
                got.append((dict(dec), traj.header, list(traj.decisions[:i]), list(traj.decisions)))
                if len(got) >= n:
                    return got
    return got


def windows(methods, n: int = 25, games: int = 60) -> list[tuple[dict, dict, list]]:
    """`walk` by the decision's method: (decision, header, the decisions before it)."""
    return [w[:3] for w in walk(lambda dec: dec.get("m") in methods, n, games)]


def wire(dec: dict, prior: list) -> dict:
    """A stored decision as the bridge sends it, with its history joined."""
    from anvil.bridge.featurize import store_wire_hist

    return {**dec, "hist": store_wire_hist(prior, dec["_pos"], 8)}


def net_and_windows(n: int):
    """(the network, `n` priority windows collated, the same windows one by one)."""
    from anvil.training.dataset import collate

    net, feat = load_net(), featurizer()
    exs = [feat.example(wire(dec, prior), header, "priority")[0]
           for dec, header, prior in windows({"chooseSpellAbilityToPlay"}, n=n)]
    return net, collate(exs), [dict(e) for e in exs]
