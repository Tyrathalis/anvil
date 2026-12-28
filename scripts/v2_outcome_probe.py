"""What the outcome would teach v2's network, read on sampled games before any update (`O-235`, `O-237`, `O-238`).

    uv run python scripts/v2_outcome_probe.py encode --runs <run>... --out DIR
    uv run python scripts/v2_outcome_probe.py push   --state <state> --out DIR
    uv run python scripts/v2_outcome_probe.py noise  --state <state> --out DIR
    uv run python scripts/v2_outcome_probe.py pull   --state <state> --out DIR

`encode` keeps every choice of the model's seats in scored games, the answers that did not stand among them, with a
mark. `push` scores them once with the network and reads two directions of the policy, play against pass and a
sharper policy for each task. A direction's score has mean zero over the answers drawn, whatever constant it is
multiplied by, so a mean away from zero over the answers that stood is a push the filter alone makes. Beside it
stands the push of the real advantages. `noise` takes the policy's whole gradient game by game, apart by task and by
how sure the network was, and splits its variance. `pull` fits the value alone on the games' trace targets with and
without the pull on neighbouring choices, each half of the games read by the fit of the other.

Every error is over games: the two seats of a self-play game are one draw. No strength is read from these games.
"""

from __future__ import annotations

import argparse
import copy
import json
import pickle
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import sources as S
from anvil.v2 import store, train
from anvil.v2.encode import Encoded, Encoder, Limits, OverLimit, Tables

LAM, SURE, BLOCKS = 0.97, 0.95, 20
TASKS = ("priority", "pay", "target", "attack", "block")
_ENC: Encoder


@dataclass
class Choice:
    enc: Encoded
    steps: list[B.Step]
    task: str
    mine: bool              # the model drew it and it is learned from
    stood: bool
    played: int             # at a priority ask: 1 a play, 0 a pass; elsewhere -1
    pass_at: int            # the pass's candidate, or -1
    mu: float               # the server's log probability of the whole answer


@dataclass
class Seat:
    game: int
    seat: int
    mirror: bool            # both seats are the model's
    score: float
    choices: list[Choice]


# --- the games ---------------------------------------------------------------------


def _begin(card: str, abil: str, span: int) -> None:
    global _ENC
    _ENC = Encoder(Tables.load(card, abil), Limits(span=span))


def _game(row: store.Row, game: int) -> tuple[list[Seat], Counter]:
    left: Counter = Counter()
    frame = store.read_row(row)
    answerers = [p.get("ans") for p in frame.game["players"]]
    out = []
    for seat, who in enumerate(answerers):
        if who != S.MODEL:
            continue
        read = store.read_seat(frame, seat)
        why = S.game_record(frame, read, _ENC.limits.span).outcome_void(0.05, 0.05)
        if read.score is None or why:
            left[f"seat void: {why}"] += 1
            continue
        unstood = [p.unstood for p in read.positions]
        for p in read.positions:                    # the record leaves out what did not stand: here it is kept
            if p.answered_by == S.MODEL:
                p.unstood = None
        rec = S.game_record(frame, read, _ENC.limits.span)
        rows = []
        try:
            for d in rec.decisions:
                if not d.observed or not d.pos.decision:
                    continue
                mine = d.by == S.MODEL and not d.weightless and d.on_policy_draw
                at = -1
                if d.pos.task == "priority":
                    at = next((1 + i for i, o in enumerate(d.pos.ask["opts"]) if o["id"].get("lit") == "pass"), -1)
                    if at < 0:
                        left["priority without a pass"] += 1
                rows.append(Choice(_ENC.encode(d.pos), d.steps, d.pos.task or "", mine, unstood[d.index] is None,
                                   -1 if at < 0 else int(d.steps[0].label != at), at,
                                   float(sum(d.mu_logp)) if mine and d.mu_logp else float("nan")))
        except OverLimit:
            left["seat over a limit"] += 1
            continue
        out.append(Seat(game, seat, answerers.count(S.MODEL) == 2, float(read.score), rows))
    return out, left


def encode(a: argparse.Namespace) -> None:
    rec = json.loads((Path(a.state) / "state.json").read_text())
    rows = [r for run in a.runs for r in store.rows(run, by_worker=True)]
    seats: list[Seat] = []
    left: Counter = Counter()
    with ProcessPoolExecutor(a.workers, initializer=_begin, initargs=(
            rec["net"]["card_stem"], rec["net"]["abil_stem"], rec["recipe"]["span"])) as ex:
        for got, why in ex.map(_game, rows, range(len(rows)), chunksize=2):
            seats += got
            left += why
    Path(a.out).mkdir(parents=True, exist_ok=True)
    with open(Path(a.out) / "seats.pkl", "wb") as f:
        pickle.dump(seats, f, 5)
    n = Counter((c.task, c.stood) for s in seats for c in s.choices if c.mine)
    print(f"{len(rows)} games, {len(seats)} seats ({sum(s.mirror for s in seats)} of self-play), "
          f"{sum(len(s.choices) for s in seats)} choices, left out {dict(left)}")
    print("answers that did not stand:", {t: f"{n[t, False]}/{n[t, False] + n[t, True]}" for t in sorted({k[0] for k in n})
                                         if n[t, False]})


def seats_of(a: argparse.Namespace) -> list[Seat]:
    with open(Path(a.out) / "seats.pkl", "rb") as f:
        return pickle.load(f)


def parts(choices: list[Choice], at: list[int] | np.ndarray, chunk: int = 256) -> list[list[int]]:
    return [[int(at[i]) for i in p] for p in train.cut([choices[int(i)].enc.n_tok for i in at], chunk)]


def network(state: str, half: bool) -> Any:
    net = train.load_net(state)[0].cuda()
    net.value_stopgrad = net.alloc_stopgrad = True
    net.half_trunk = half
    return net


# --- the push of the filter --------------------------------------------------------


def mean(x: np.ndarray, game: np.ndarray) -> tuple[float, float]:
    """The mean a game of a sum, and its error over games."""
    per = np.bincount(game, x, minlength=game.max() + 1)[np.unique(game)]
    return float(per.mean()), float(per.std(ddof=1) / len(per) ** 0.5)


def advantage(v: np.ndarray, first: np.ndarray, score: np.ndarray, lam: float) -> np.ndarray:
    """The lambda-return less the value, at each choice of seat-games that lie end to end."""
    out = np.empty(len(v))
    for a, b, y in zip(first, first[1:], score):
        ret = y
        for t in range(b - 1, a - 1, -1):
            out[t] = ret - v[t]
            ret = (1 - lam) * v[t] + lam * ret
    return out


def push(a: argparse.Namespace) -> None:
    seats, net = seats_of(a), network(a.state, False)
    flat = [c for s in seats for c in s.choices]
    n = len(flat)
    v, logp, sharp, play, sure = (np.zeros(n) for _ in range(5))
    start = time.monotonic()
    with torch.no_grad():
        for p in parts(flat, np.argsort([c.enc.n_tok for c in flat], kind="stable")):
            b = B.collate([flat[i].enc for i in p], [flat[i].steps for i in p]).to("cuda")
            out = net(b)
            lp = S.log_policy(out["scores"], b.step_open)
            pr = lp.exp()
            took = lp.gather(1, b.step_label.unsqueeze(1)).squeeze(1)
            ent = -(pr * lp.masked_fill(pr == 0, 0.0)).sum(1)
            zero = torch.zeros(len(p), dtype=torch.float64, device="cuda")
            logp[p] = zero.index_add(0, b.step_pos, took).cpu()
            sharp[p] = zero.index_add(0, b.step_pos, took + ent).cpu()
            low = torch.ones_like(zero).scatter_reduce(0, b.step_pos, pr.max(1).values, "amin")
            sure[p] = low.cpu()
            v[p] = torch.sigmoid(out["value"].double()).cpu()
            one = [(j, int(b.step_pos.eq(j).nonzero()[0])) for j, i in enumerate(p) if flat[i].pass_at >= 0]
            if one:
                js, st = map(list, zip(*one))
                pp = pr[st, [flat[p[j]].pass_at for j in js]].cpu().numpy()
                at = np.array(p)[js]
                play[at] = np.array([flat[i].played for i in at]) - (1 - pp)
    first = np.r_[0, np.cumsum([len(s.choices) for s in seats])]
    np.savez(Path(a.out) / "push.npz", v=v, logp=logp, sharp=sharp, play=play, sure=sure, first=first,
             mu=[c.mu for c in flat], task=[c.task for c in flat], mine=[c.mine for c in flat], stood=[c.stood for c in flat],
             played=[c.played for c in flat], game=np.repeat([s.game for s in seats], np.diff(first)),
             mirror=[s.mirror for s in seats], score=[s.score for s in seats])
    print(f"{n} choices scored in {time.monotonic() - start:.0f} s")
    push_read(a)


def push_read(a: argparse.Namespace) -> None:
    r = dict(np.load(Path(a.out) / "push.npz"))
    first, score, mine, stood, game, v = r["first"], r["score"], r["mine"], r["stood"], r["game"], r["v"]
    off = (r["logp"] - r["mu"])[mine]
    print(f"served against scored here, log probability of an answer: mean {off.mean():+.5f}, RMS {off.std():.5f}, "
          f"over 0.05 at {np.mean(np.abs(off) > .05):.4%}")
    y = np.repeat(score, np.diff(first))
    for name, m in (("self-play", np.repeat(r["mirror"], np.diff(first))), ("the heuristic", ~np.repeat(r["mirror"], np.diff(first)))):
        d, e = mean((v - y)[m] / 1.0, game[m])
        ce = -(y * np.log(v) + (1 - y) * np.log1p(-v))[m].mean()
        per_game = np.bincount(game[m], (v - y)[m]) / np.maximum(1, np.bincount(game[m]))
        per_game = per_game[np.unique(game[m])]
        print(f"the value against {name}: {len(per_game)} games, high by {per_game.mean():+.4f} "
              f"({per_game.std(ddof=1) / len(per_game) ** .5:.4f}) a game, cross-entropy {ce:.4f}")
    seat = np.repeat(np.arange(len(score)), np.diff(first))
    kept = np.r_[0, np.cumsum(np.bincount(seat[stood], minlength=len(score)))]
    adv: dict[str, np.ndarray] = {}
    for lam in (LAM, 1.0):
        adv[f"{lam} all"] = advantage(v, first, score, lam)
        x = np.zeros(len(v))
        x[stood] = advantage(v[stood], kept, score, lam)
        adv[f"{lam} stood"] = x
    print(f"mean advantage of a learned answer: all {adv[f'{LAM} all'][mine].mean():+.4f}, "
          f"those that stood {adv[f'{LAM} stood'][mine & stood].mean():+.4f}, "
          f"those that did not {adv[f'{LAM} all'][mine & ~stood].mean():+.4f}")
    print("\nthe push a game (its error), summed over the answers of a direction")
    print(f"{'direction':26}{'answers':>9}{'undone':>8}  {'1, all drawn':>17}  {'1, stood':>17}  "
          f"{'trace, all':>18}  {'trace, stood':>18}  {'result, all':>18}  {'result, stood':>18}")
    rows = [("play against pass", r["play"], r["played"] >= 0)] + [
        (f"sharper: {t}", r["sharp"], r["task"] == t) for t in (*TASKS, "cost", "mode", "announce", "confirm", "zone_one", "entity_set")]
    for name, s, on in rows:
        on = on & mine
        if on.sum() < 50:
            continue
        k = on & stood
        cells = [mean(np.where(on, s, 0), game), mean(np.where(k, s, 0), game)]
        for lam in (LAM, 1.0):
            cells += [mean(np.where(on, s * adv[f"{lam} all"], 0), game), mean(np.where(k, s * adv[f"{lam} stood"], 0), game)]
        print(f"{name:26}{on.sum():9}{(on & ~stood).sum():8}  " + "  ".join(
            f"{m:+9.3f} ({e:.3f})" if i < 2 else f"{m:+9.4f} ({e:.4f})" for i, (m, e) in enumerate(cells)))
        d = np.where(k, s * adv[f"{LAM} stood"], 0) - np.where(on, s * adv[f"{LAM} all"], 0)
        m, e = mean(d, game)
        print(f"{'':26}the filter's own part of the trace's push: {m:+.4f} ({e:.4f})")


# --- the gradient's noise ----------------------------------------------------------


def noise(a: argparse.Namespace) -> None:
    seats, r = seats_of(a), np.load(Path(a.out) / "push.npz")
    net = network(a.state, True)
    fam = net.families()
    params = [p for k in ("leaves", "trunk", "scorer") for p in fam[k]]
    size = sum(p.numel() for p in params)
    names = [f"{t}, {w}" for t in (*TASKS, "the rest") for w in ("sure", "unsure")]
    first = r["first"]
    games: dict[int, list[int]] = {}
    for i, s in enumerate(seats):
        games.setdefault(s.game, []).append(i)
    order = list(np.random.default_rng(0).permutation(sorted(games)))[:a.games]
    grams, counts, mirror = [], [], []
    total = torch.zeros(len(names), size, device="cuda")
    # The sums of BLOCKS equal parts of the games, whole and for the unsure priority asks: what the parts share is signal.
    blocks = torch.zeros(BLOCKS, 2, size)
    block = torch.zeros(2, size, device="cuda")
    start = time.monotonic()
    order = order[:len(order) // BLOCKS * BLOCKS]
    for done, g in enumerate(order, 1):
        mine = torch.zeros(len(names), size, device="cuda")
        count = np.zeros(len(names), int)
        for i in games[g]:
            s = seats[i]
            stood = np.array([c.stood for c in s.choices], bool)
            at = np.flatnonzero(stood)
            adv = np.zeros(len(stood))
            v = r["v"][first[i]:first[i + 1]]
            adv[at] = advantage(v[at], np.array([0, len(at)]), np.array([s.score]), LAM)
            groups: dict[int, list[int]] = {}
            for j in at:
                c = s.choices[j]
                if c.mine:
                    t = TASKS.index(c.task) if c.task in TASKS else len(TASKS)
                    groups.setdefault(2 * t + int(r["sure"][first[i] + j] < SURE), []).append(int(j))
            for k, js in groups.items():
                count[k] += len(js)
                for p in parts(s.choices, js, 128):
                    b = B.collate([s.choices[j].enc for j in p], [s.choices[j].steps for j in p]).to("cuda")
                    out = net(b, value=False)
                    A = torch.tensor(adv[p], device="cuda")[b.step_pos]
                    d, w = S.outcome(out["scores"], b.step_open, b.step_label, A, torch.ones_like(A))
                    grads = torch.autograd.grad(S.policy_loss(out["scores"], d, w, 1.0), params, allow_unused=True)
                    mine[k] -= torch.cat([torch.zeros(q.numel(), device="cuda") if x is None else x.flatten().float()
                                          for q, x in zip(params, grads)])
        total += mine
        block += torch.stack([mine.sum(0), mine[1]])
        if done % (len(order) // BLOCKS) == 0:
            blocks[done // (len(order) // BLOCKS) - 1] = block.cpu()
            block.zero_()
        grams.append((mine.double() @ mine.double().T).cpu().numpy() if size < 1e6 else (mine @ mine.T).double().cpu().numpy())
        counts.append(count)
        mirror.append(seats[games[g][0]].mirror)
    gram, whole = np.array(grams), (total @ total.T).double().cpu().numpy()
    np.savez(Path(a.out) / "noise.npz", gram=gram, whole=whole, count=np.array(counts), mirror=mirror, names=names,
             blocks=np.array([[[float(blocks[i, k] @ blocks[j, k]) for j in range(BLOCKS)] for i in range(BLOCKS)] for k in (0, 1)]))
    print(f"{len(order)} games, {size:,} weights, {time.monotonic() - start:.0f} s")
    noise_read(a)


def noise_read(a: argparse.Namespace) -> None:
    r = np.load(Path(a.out) / "noise.npz")
    gram, count, names, mirror = r["gram"], r["count"], [str(x) for x in r["names"]], r["mirror"]
    n = len(gram)
    var = gram.sum((1, 2))
    # the squared mean without its noise: every pair of two games, and no game with itself
    signal = (r["whole"] - gram.sum(0)) / (n * (n - 1))
    print(f"a game's gradient: mean square {var.mean():.4g}; the squared mean {signal.sum():+.4g}, "
          f"so {signal.sum() / var.mean():+.5f} of it is signal; {var.mean() / signal.sum():.0f} games to equal the noise")
    each = n // BLOCKS
    for name, b, own in (("all", r["blocks"][0], var), (names[1], r["blocks"][1], gram[:, 1, 1])):
        # between two parts there is no shared game; the error leaves out one part at a time
        got = lambda keep: (b[np.ix_(keep, keep)].sum() - np.trace(b[np.ix_(keep, keep)])) / (len(keep) * (len(keep) - 1)) / each ** 2  # noqa: E731, B023
        full = got(np.arange(BLOCKS))
        out = np.array([got(np.delete(np.arange(BLOCKS), i)) for i in range(BLOCKS)])
        err = ((BLOCKS - 1) / BLOCKS * ((out - out.mean()) ** 2).sum()) ** 0.5
        print(f"signal between the parts, {name}: {full:.4g} (error {err:.2g}) against a game's {own.mean():.4g}: "
              f"{own.mean() / full:.0f} games, from {own.mean() / (full + 2 * err):.0f} to "
              f"{own.mean() / (full - 2 * err) if full > 2 * err else np.inf:.0f}")
    top = np.sort(var)[::-1]
    print(f"the noisiest 1% of games hold {top[:max(1, n // 100)].sum() / var.sum():.1%}, 10% hold {top[:n // 10].sum() / var.sum():.1%}")
    for w, m in (("self-play", mirror), ("against the heuristic", ~mirror)):
        print(f"  {w}: {m.sum()} games, mean square {var[m].mean():.4g} a game")
    print(f"{'group':22}{'answers a game':>15}{'own square':>12}{'with the rest':>15}{'share':>8}{'signal, own':>13}{'signal/noise':>14}")
    for k, name in enumerate(names):
        own, cross = gram[:, k, k].mean(), gram[:, k].sum(1).mean()
        if own:
            print(f"{name:22}{count[:, k].mean():15.1f}{own:12.4g}{cross - own:+15.3g}{cross / var.mean():8.1%}"
                  f"{signal[k, k]:+13.3g}{signal[k, k] / own:+14.5f}")


# --- the pull ----------------------------------------------------------------------


def pull(a: argparse.Namespace) -> None:
    seats, net = [s for s in seats_of(a)], network(a.state, True)
    for s in seats:
        s.choices = [c for c in s.choices if c.stood]
    seats = [s for s in seats if s.choices]
    arms = [tuple(float(x) for x in arm.split(",")) for arm in a.arms]
    heads = {(f, k): copy.deepcopy(net.value_head).train() for f in (0, 1) for k in range(len(arms))}
    opts = {k: torch.optim.AdamW(h.parameters(), lr=arms[k[1]][2]) for k, h in heads.items()}
    read: list[dict[str, Any]] = []
    scale = 1.0 / (a.batch * np.mean([len(s.choices) for s in seats]))

    @torch.no_grad()
    def feats(p: list[int], s: Seat) -> tuple[torch.Tensor, torch.Tensor]:
        b = B.collate([s.choices[i].enc for i in p], [s.choices[i].steps for i in p]).to("cuda")
        return net.encode(b)[0], b.pad

    def look(epoch: int) -> None:
        z = [np.zeros((len(arms), len(s.choices))) for s in seats]
        with torch.no_grad():
            for s, into in zip(seats, z):
                for p in parts(s.choices, np.arange(len(s.choices))):
                    f, pad = feats(p, s)
                    for k in range(len(arms)):
                        into[k][p] = heads[1 - s.game % 2, k](f, pad, True).double().cpu()     # the other half's fit
        read.append({"epoch": epoch, "z": z})
        pull_read(seats, arms, read, a)

    rng = np.random.default_rng(0)
    start = time.monotonic()
    look(0)
    for epoch in range(1, a.epochs + 1):
        norms: dict[int, list[tuple[float, float]]] = {k: [] for k in range(len(arms))}
        for f in (0, 1):
            order = rng.permutation([i for i, s in enumerate(seats) if s.game % 2 == f])
            for at in range(0, len(order) - a.batch + 1, a.batch):
                grads: dict[tuple[int, str], list[torch.Tensor]] = {}
                for i in order[at:at + a.batch]:
                    s = seats[i]
                    cuts = parts(s.choices, np.arange(len(s.choices)))
                    held = [feats(p, s) for p in cuts]
                    for k, (lam, w, _) in enumerate(arms):
                        h = heads[f, k]
                        z = torch.empty(len(s.choices), dtype=torch.float64, device="cuda")
                        with torch.no_grad():
                            for p, (x, pad) in zip(cuts, held):
                                z[p] = h(x, pad, True).double()
                        ones = torch.ones_like(z, dtype=torch.bool)
                        target = S.vtrace(torch.sigmoid(z), torch.zeros_like(z), ones, s.score, lam).target
                        near = S.neighbours(z, ones)
                        for p, (x, pad) in zip(cuts, held):
                            out = h(x, pad, True)
                            terms = {"fit": S.value_loss(out, target[p], torch.ones(len(p), dtype=torch.float64, device="cuda"),
                                                         1 / scale)}
                            if w:
                                terms["pull"] = w * S.value_pull(out, near[p], 1 / scale)
                            for j, (name, t) in enumerate(terms.items()):
                                got = torch.autograd.grad(t, list(h.parameters()), retain_graph=j + 1 < len(terms))
                                have = grads.get((k, name))
                                grads[k, name] = [u + q for u, q in zip(have, got)] if have else list(got)
                for k in range(len(arms)):
                    by = [grads[k, name] for name in ("fit", "pull") if (k, name) in grads]
                    norms[k].append(tuple(float(torch.sqrt(sum(g.double().pow(2).sum() for g in gs))) for gs in by) + (0.0,) * (2 - len(by)))  # type: ignore[arg-type]
                    for q, *gs in zip(heads[f, k].parameters(), *by):
                        q.grad = torch.stack(gs).sum(0)
                    torch.nn.utils.clip_grad_norm_(heads[f, k].parameters(), 1.0)
                    opts[f, k].step()
        for k, (lam, w, lr) in enumerate(arms):
            m = np.median(np.array(norms[k]), 0)
            print(f"epoch {epoch}, trace {lam}, pull {w}, rate {lr:g}: median gradient of the fit {m[0]:.3f}, of the pull {m[1]:.3f}")
        look(epoch)
        print(f"{time.monotonic() - start:.0f} s", flush=True)
    with open(Path(a.out) / f"{a.name}.pkl", "wb") as fh:
        pickle.dump({"arms": arms, "read": read, "game": [s.game for s in seats], "score": [s.score for s in seats],
                     "mirror": [s.mirror for s in seats]}, fh)


def pull_read(seats: list[Seat], arms: list[tuple[float, ...]], read: list[dict[str, Any]], a: argparse.Namespace) -> None:
    """Each arm's surprise at the result on the games it was not fitted on, against the weights it began from."""
    now, begin = read[-1], read[0]
    n = np.array([len(s.choices) for s in seats])
    game = np.repeat([s.game for s in seats], n)
    y = np.repeat([s.score for s in seats], n)
    first = np.r_[0, np.cumsum(n)]
    ce = lambda z: np.logaddexp(0, z) - y * z                              # noqa: E731
    base = ce(np.concatenate([z[0] for z in begin["z"]]))
    print(f"epoch {now['epoch']}: {len(seats)} seats, {len(y)} choices")

    def paired(d: np.ndarray) -> float:
        per = np.bincount(game, d, minlength=game.max() + 1)[np.unique(game)]
        return float(per.std(ddof=1) * len(per) ** 0.5 / len(d))

    for k, (lam, w, lr) in enumerate(arms if now["epoch"] else arms[:1]):
        z = np.concatenate([q[k] for q in now["z"]])
        v = 1 / (1 + np.exp(-z))
        step = np.diff(v)[np.diff(np.repeat(np.arange(len(seats)), n)) == 0]
        d = ce(z) - base
        e = paired(d)
        adv = advantage(v, first, np.array([s.score for s in seats]), LAM)
        print(f"  trace {lam}, pull {w}, rate {lr:g}: cross-entropy {ce(z).mean():.4f} ({d.mean():+.4f}, error {e:.4f}), high by "
              f"{(v - y).mean():+.4f}, step {np.sqrt((step ** 2).mean()):.4f}, advantage {np.sqrt((adv ** 2).mean()):.4f}")
    if now["epoch"]:
        for i, j in ((i, j) for i, x in enumerate(arms) for j, y in enumerate(arms) if x[0] == y[0] and x[2] == y[2] and x[1] < y[1]):
            got = [ce(np.concatenate([q[k] for q in now["z"]])) for k in (i, j)]
            print(f"  trace {arms[i][0]}, rate {arms[i][2]:g}: the pull less no pull {(got[1] - got[0]).mean():+.4f}, error {paired(got[1] - got[0]):.4f}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("encode", "push", "push-read", "noise", "noise-read", "pull"))
    ap.add_argument("--state", default="data/training/v2-value-branch/net")
    ap.add_argument("--runs", nargs="+", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--games", type=int, default=600, help="noise: the games whose gradient is taken")
    ap.add_argument("--batch", type=int, default=8, help="pull: seat-games a step")
    ap.add_argument("--name", default="pull", help="pull: the name its values are kept under")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--arms", nargs="+", default=["0.97,0,1e-4", "0.97,0.3,1e-4", "1,0,1e-4", "1,0.3,1e-4"],
                    help="pull: a trace, a pull and a learning rate for each fit")
    a = ap.parse_args()
    {"encode": encode, "push": push, "push-read": push_read, "noise": noise, "noise-read": noise_read, "pull": pull}[a.do](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
