"""Acting with V2Net: every answer decoded one pick at a time.

The charter's decision 3. `act` runs the trunk once for a batch of positions
and then takes decoder steps until every answer is whole: a pick among the
options `contract.open_picks` leaves open, the stop where the answer may end,
or a pick among the numbers of a level of the legal range. It writes one log
probability for each step (contracts 4.4.1; a number's levels are summed into
the one the frame's check asks for).

A sampled pick is drawn by a generator seeded for its position alone, and the
draw is as wide as the position's own candidates, so the same position gets the
same draw whatever else is in its batch.

`whole_answer_agreement` is the second of the two tests the charter owes: an
answer agrees when the whole of it does. A set is compared as a set and an
order as a sequence.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import contract as C
from anvil.v2.encode import Encoded
from anvil.v2.net import STOP, V2Net


@dataclass
class Reply:
    """What the network answers at one position."""

    ans: dict[str, Any]              # {"picks": [...]} in the view's places, or {"num": n}
    logp: list[float]                # one for each decoder step; one for a number
    value: float                     # the seat's expected score (ADR-0141)
    alloc: float                     # the probability that a search here changes the answer
    steps: int = 0


@torch.no_grad()
def act(net: V2Net, encoded: Sequence[Encoded], asks: Sequence[dict[str, Any]], *, span: int,
        greedy: bool = True, temperature: float = 1.0,
        seeds: Sequence[int] | None = None) -> list[Reply]:
    """Answer a batch of positions. `asks` are the view's asks the positions
    were encoded from. With `greedy` off, position i is sampled at
    `temperature` from a generator seeded `seeds[i]`."""
    if not greedy and seeds is None:
        raise ValueError("a sampled answer needs a seed for each position")
    dev = next(net.parameters()).device
    b = B.collate(encoded).to(dev)
    feats, vectors = net.encode(b)
    state, ask_out = feats[:, 0], net._ask(feats, b)
    keys = net.key(vectors)
    first = b.opt_first.tolist()
    value = torch.sigmoid(net.value(feats, b.pad).double()).tolist()
    alloc = torch.sigmoid(net.allocation(feats, b).double()).tolist()
    n = len(encoded)
    gens = [torch.Generator().manual_seed(int(s) & (2**63 - 1)) for s in seeds] if seeds else []
    picks: list[list[int]] = [[] for _ in range(n)]
    logp: list[list[float]] = [[] for _ in range(n)]
    rng: list[tuple[int, int] | None] = [
        (a["lo"], a["hi"]) if a["form"] == "number" else None for a in asks]
    done = [False] * n
    mem = torch.zeros(n, net.d, dtype=feats.dtype, device=dev)
    place = torch.zeros(n, dtype=torch.int64, device=dev)
    answers: list[dict[str, Any]] = [{} for _ in range(n)]

    while True:
        todo: list[tuple[int, list[int], Any]] = []       # position, open candidates, number runs
        for i, a in enumerate(asks):
            if done[i]:
                continue
            if rng[i] is not None:
                lo, hi = rng[i]                            # type: ignore[misc]
                runs = B.number_runs(lo, hi, span)
                # a run whose every value a failed prefix excluded is closed (point 1)
                todo.append((i, [j for j, (u, v) in enumerate(runs) if C.number_run_open(a, u, v)], runs))
                continue
            opened = B.open_candidates(a, picks[i])
            if not opened:
                done[i] = True
                answers[i] = {"picks": picks[i]}
            else:
                todo.append((i, opened, None))
        if not todo:
            break
        idx = torch.tensor([i for i, _, _ in todo], device=dev)
        n_c = max(len(r) if r is not None else max(o) + 1 for _, o, r in todo)
        numbers = [B.number_features(runs, asks[i]["lo"], asks[i]["hi"]) for i, _, runs in todo if runs is not None]
        step_vecs, step_keys = vectors, keys
        if numbers:
            made = net.number_candidates(torch.from_numpy(np.concatenate(numbers)).to(dev)).to(vectors.dtype)
            step_vecs, step_keys = torch.cat([vectors, made]), torch.cat([keys, net.key(made)])
        vec: list[np.ndarray] = []                          # each step's open candidates, by their vectors
        at = len(vectors)
        for i, opened, runs in todo:
            if runs is None:
                vec.append(B.option_vectors(np.asarray(opened), first[i]))
            else:
                vec.append(at + np.asarray(opened))
                at += len(runs)
        q = net.queries(state[idx], ask_out[idx], mem[idx], place[idx])
        scores = net.scores(
            q, step_keys, torch.tensor([k for k, (_, o, _) in enumerate(todo) for _ in o], device=dev),
            torch.tensor([c for _, o, _ in todo for c in o], device=dev),
            torch.from_numpy(np.concatenate(vec)).to(dev), n_c)
        lp = torch.log_softmax(scores.double() / (1.0 if greedy else temperature), -1).cpu()
        for k, (i, opened, runs) in enumerate(todo):
            row = lp[k]
            if greedy:
                c = int(row.argmax())
            else:
                u = torch.rand(len(opened), generator=gens[i], dtype=torch.float64)
                gumbel = -torch.log(-torch.log(u.clamp(1e-300, 1.0 - 1e-16)))
                c = opened[int((row[opened] + gumbel).argmax())]
            logp[i].append(float(row[c]))
            if runs is not None:
                rng[i] = runs[c]
                if runs[c][0] == runs[c][1]:
                    done[i] = True
                    answers[i] = {"num": runs[c][0]}
                    logp[i] = [sum(logp[i])]
            elif c == STOP:
                done[i] = True
                answers[i] = {"picks": picks[i]}
            else:
                picks[i].append(c - 1)
            if not done[i]:
                taken = int(vec[k][opened.index(c)])
                left = net.memory(step_vecs[taken].unsqueeze(0), place[i].unsqueeze(0))[0]
                mem[i] = mem[i] + left
                place[i] += 1
    return [Reply(answers[i], logp[i], value[i], alloc[i],
                  len(logp[i])) for i in range(n)]


def same_answer(form: str, a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two answers are the same whole answer: a set as a set (with a
    repeated pick counted), every other form as given."""
    if "num" in a or "num" in b:
        return a.get("num") == b.get("num")
    if form == "set":
        return sorted(a["picks"]) == sorted(b["picks"])
    return list(a["picks"]) == list(b["picks"])


def whole_answer_agreement(net: V2Net, encoded: Sequence[Encoded], asks: Sequence[dict[str, Any]],
                           answers: Sequence[dict[str, Any]], *, span: int,
                           batch_size: int = 64) -> list[bool]:
    """For each position, whether the network's greedy answer is the given
    answer, whole. A pick that agrees inside an answer that does not is no
    agreement."""
    out: list[bool] = []
    for i in range(0, len(encoded), batch_size):
        replies = act(net, encoded[i:i + batch_size], asks[i:i + batch_size], span=span)
        out += [same_answer(a["form"], r.ans, t) for a, r, t in
                zip(asks[i:i + batch_size], replies, answers[i:i + batch_size])]
    return out
