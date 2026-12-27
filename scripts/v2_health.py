"""Is a fit's trunk alive, and has it learned to use the cards? A check of a minute for every state of a v2 fit (`O-232`).

    uv run python scripts/v2_health.py data/training/<run>/run/iter-NNNN [more states] [--out health.jsonl]

It reads a fixed panel of the pilot's games, which no fit of the rung trains on and no bar is read on, and runs on the CPU
beside a live fit. For each state it prints:

  growth    the largest RMS of the trunk's tokens at any layer, over the RMS they enter with
  entropy   the attention's entropy over the log of the tokens it may read, the mean of all heads (1 is uniform)
  stuck     the share of attention rows with over 99% on one token
  follows   the share of card choices whose first pick changes when the cards the options point at swap their names, and
            the mean distance between the two distributions; a network that cannot follow a pointer reads near 0
  mulligan  the agreement, the share of the teacher's refused hands it refuses, and the chance to keep by lands in hand

The alarm (exit 2) is an entropy under 0.3 with a growth over 10. The first fit of 12-26 read 0.16 and far more at its first
state, and the trials that learned read over 0.7 (docs/ops/gpt-v2-fit-review-2026-12-26.md, the review that proposed it).
"""

from __future__ import annotations

import argparse
import json
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import encode, store, train
from anvil.v2 import sources as S
from anvil.v2.encode import Encoded, Encoder, Limits, Tables
from anvil.v2.net import V2Net

GAMES, CHOICES, HANDS = 240, 200, 600
POINTS_AT_CARDS = ("zone_one", "entity_one", "scry", "target", "attack")
ENTROPY, GROWTH = 0.3, 10.0
_ENCODER: Encoder | None = None
_LANDS: frozenset[str] = frozenset()


def lands(card_stem: str) -> frozenset[str]:
    texts = json.loads(Path(card_stem.removesuffix("-qwen3") + "-texts.json").read_text())
    front = {name: text.split("--- other face ---")[0] for name, text in texts.items()}
    return frozenset(n for n, t in front.items() if any(x.startswith("Type:") and "Land" in x for x in t.splitlines()))


def _begin(card_stem: str, abil_stem: str, limits: Limits) -> None:
    global _ENCODER, _LANDS
    _ENCODER, _LANDS = Encoder(Tables.load(card_stem, abil_stem), limits), lands(card_stem)


def _game(row: store.Row) -> list[tuple[str, Encoded, list[Any], int]]:
    """A game's mulligans and card choices: the task, the position, its steps, and the lands in the seat's hand."""
    assert _ENCODER is not None
    out, frame = [], store.read_row(row)
    for seat in store.read_game(frame, None):
        for d in S.game_record(frame, seat, _ENCODER.limits.span).decisions:
            task = d.pos.task
            if not d.observed or d.weightless or d.by not in S.TEACHERS or task not in (*POINTS_AT_CARDS, "mulligan"):
                continue
            hand = [c.get("n") for c in d.pos.ask["obs"]["ents"] if c["z"] == "hand" and c["c"] == d.pos.seat]
            out.append((str(task), _ENCODER.encode(d.pos), d.steps, sum(n in _LANDS for n in hand)))
    return out


def swapped(e: Encoded, open_: list[int]) -> tuple[Encoded, list[int]] | None:
    """The position with the names of the cards its open options point at moved round by one, and those options' places;
    None where fewer than two names stand there."""
    if not len(e.opt_tok):                  # a number is asked for, and no option stands
        return None
    name, at = (np.asarray(encode._hash2(p), np.int32) for p in ("card.n", "opt.id.e"))
    me = np.asarray(encode._hash2("self"), np.int32)
    points = (e.leaf_kind == encode.PTR) & (e.leaf_path == at).all(1)
    token = dict(zip(e.leaf_row[(e.leaf_path == me).all(1)].tolist(), e.leaf_tok[(e.leaf_path == me).all(1)].tolist()))
    named = np.flatnonzero((e.leaf_kind == encode.CARD) & (e.leaf_path == name).all(1))
    leaf = dict(zip(e.leaf_tok[named].tolist(), named.tolist()))
    places, leaves = [], []
    for k in open_:
        row = e.leaf_row[points & (e.leaf_tok == e.opt_tok[k - 1])] if k > 0 else ()
        if len(row) == 1 and token.get(int(row[0])) in leaf:
            places.append(k)
            leaves.append(leaf[token[int(row[0])]])
    leaves = sorted(set(leaves))
    if len({int(e.leaf_row[i]) for i in leaves}) < 2:
        return None
    rows = e.leaf_row.copy()
    rows[leaves] = np.roll(e.leaf_row[leaves], 1)
    return replace(e, leaf_row=rows), places


def panel(path: Path, runs: list[Path], card_stem: str, abil_stem: str) -> dict[str, Any]:
    holds = [[f.name for f in fields(c)] for c in (Encoded, B.Step)]        # a panel of other fields is made again
    if path.exists():
        got = pickle.loads(path.read_bytes())
        if got["tables"] == (card_stem, abil_stem) and got.get("holds") == holds:
            return got
    rows = [r for run in runs for r in store.rows(run)][:GAMES]
    with ProcessPoolExecutor(10, initializer=_begin, initargs=(card_stem, abil_stem, Limits(span=64))) as pool:
        all_ = [x for game in pool.map(_game, rows, chunksize=4) for x in game]
    hands = [x for x in all_ if x[0] == "mulligan"][:HANDS]
    choices: list[Any] = []
    for task in POINTS_AT_CARDS:
        mine = [(task, e, steps[:1], s) for t, e, steps, _ in all_ if t == task and (s := swapped(e, steps[0].open)) is not None]
        choices += mine[:CHOICES // len(POINTS_AT_CARDS)]
    got = {"tables": (card_stem, abil_stem), "holds": holds, "hands": hands, "choices": choices}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pickle.dumps(got))
    return got


def first_pick(net: V2Net, encs: list[Encoded], steps: list[list[Any]]) -> list[np.ndarray]:
    out = []
    for at in range(0, len(encs), 32):
        b = B.collate(encs[at:at + 32], steps[at:at + 32])
        out += list(S.log_policy(net(b)["scores"], b.step_open).exp().cpu().numpy())
    return out


def trunk(net: V2Net, encs: list[Encoded], steps: list[list[Any]]) -> tuple[float, float, float]:
    b = B.collate(encs, steps)
    x, _ = net.tokens(b)
    seen = ~b.pad
    top = first = float(x[seen].pow(2).mean().sqrt())
    entropy, stuck = [], []
    for layer in net.trunk.layers:
        h = layer.norm1(x)                                                                     # type: ignore[operator]
        _, w = layer.self_attn(h, h, h, key_padding_mask=b.pad, average_attn_weights=False)     # type: ignore[operator]
        rows = w.transpose(1, 2)[seen]                                                          # (tokens, heads, keys)
        among = seen.sum(1, keepdim=True).expand_as(seen)[seen].double().log().unsqueeze(1)
        entropy.append(float((-(rows.double() * rows.double().clamp_min(1e-30).log()).sum(-1) / among).mean()))
        stuck.append(float((rows.amax(-1) > 0.99).double().mean()))
        x = layer(x, src_key_padding_mask=b.pad)                                               # type: ignore[operator]
        top = max(top, float(x[seen].pow(2).mean().sqrt()))
    return top / first, float(np.mean(entropy)), float(np.mean(stuck))


@torch.no_grad()
def health(net: V2Net, p: dict[str, Any]) -> dict[str, Any]:
    net = net.float().eval()
    hands, choices = p["hands"], p["choices"]
    some = [x[1:3] for x in hands[:24]] + [x[1:3] for x in choices[::8]]
    growth, entropy, stuck = trunk(net, [e for e, _ in some], [s for _, s in some])
    steps = [x[2] for x in choices]
    before = first_pick(net, [x[1] for x in choices], steps)
    after = first_pick(net, [x[3][0] for x in choices], steps)
    moved, far = [], []
    for x, a, b in zip(choices, before, after):
        a, b = a[x[3][1]], b[x[3][1]]
        moved.append(a.argmax() != b.argmax())
        far.append(0.5 * np.abs(a / max(a.sum(), 1e-12) - b / max(b.sum(), 1e-12)).sum())
    keep = np.array([q[2] for q in first_pick(net, [x[1] for x in hands], [x[2] for x in hands])])      # the option `yes`
    said = np.array([x[2][0].label == 2 for x in hands])
    n = np.array([x[3] for x in hands])
    return {"growth": growth, "entropy": entropy, "stuck": stuck, "follows": float(np.mean(moved)), "distance": float(np.mean(far)),
            "mulligan": float(((keep > 0.5) == said).mean()), "refused": float((keep[~said] <= 0.5).mean()),
            "keep_by_lands": {int(k): [round(float(keep[n == k].mean()), 3), round(float(said[n == k].mean()), 3), int((n == k).sum())]
                              for k in np.unique(n)},
            "alarm": entropy < ENTROPY and growth > GROWTH}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("states", nargs="+", type=Path)
    ap.add_argument("--runs", nargs="+", type=Path, default=sorted(Path("data/runs").glob("v2-pilot-gen-2*")))
    ap.add_argument("--panel", type=Path, default=Path("data/runs/v2-health/panel.pkl"))
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    torch.set_num_threads(a.threads)
    alarm = False
    for state in a.states:
        net, _ = train.load_net(state)
        r = health(net, panel(a.panel, a.runs, net.cfg.card_stem, net.cfg.abil_stem))
        alarm |= r["alarm"]
        print(f"{state}: growth {r['growth']:.1f} entropy {r['entropy']:.2f} stuck {r['stuck']:.1%} | follows {r['follows']:.1%}"
              f" ({r['distance']:.3f}) | mulligan {r['mulligan']:.1%}, refuses {r['refused']:.1%} of the refused"
              + (" | ALARM: the trunk has collapsed" if r["alarm"] else ""))
        print("  keep by lands, the network's and the teacher's: "
              + "  ".join(f"{k}: {x:.2f}/{y:.2f}" for k, (x, y, _) in r["keep_by_lands"].items()), flush=True)
        if a.out:
            with open(a.out, "a") as f:
                f.write(json.dumps({"state": str(state), **r}) + "\n")
    return 2 if alarm else 0


if __name__ == "__main__":
    sys.exit(main())
