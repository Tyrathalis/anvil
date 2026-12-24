"""How well a network answers as the teacher does, task by task, on a held-out store (the bar of a task:
docs/design/v2-first-rung.md, section 4).

For each task the read gives the examples and three figures of the network's: its **surprise**, the mean over
answers of minus the log probability it gives the teacher's whole answer; its **whole-answer agreement**, the share
of answers its greedy decoder gives whole (`decode.same_answer`: a set as a set, an order as a sequence); and the
same two of the prior.

**The prior** knows the kind of ask and how often each kind of answer is given, and nothing of the position. It
answers as the network does, one pick at a time among the candidates the ask leaves open, so it has a probability
for every form of answer. The kind of ask is the task and the form. A candidate's kind (`kinds`) is:

- the stop, where the answer may end;
- in a number, the lowest candidate, the highest or one between, at each level of the range;
- in an order, the first option still open in the menu's order or a later one;
- else what the option's id says: its literal (pass, yes, no, none), its player (the seat itself or another), its
  symbol, the kind the fork gives a play (land, spell, ability), an ability, or a card. A symbol is a kind of its own
  in a menu of at most `SMALL_MENU` options (a colour, a pile); in a longer one, a menu of names or types, the
  symbol's space is the kind.

Each kind of a kind of ask has one weight. A step's probability is shared among the kinds open at it by their
weights, and a kind's share evenly among its open candidates. The weights are the ones that make the store's own
answers most likely (Luce's choice rule, fitted by minorisation), so on this store no prior of this shape is less
surprised, and a bar set by it errs against the network. It is fitted on the held-out store itself: that needs no
second pass over the training games, and every budget is held to one prior.

The prior's agreement is the chance that it gives the whole answer when it takes the likeliest candidate at every
step, as the network's greedy decoder does, and any of those that are equally likely. In a set any of the teacher's
picks not yet taken agrees.

**The bound** on the network's agreement and on its lead over the prior's is 1.96 standard errors under the mean,
with a seat's game as one draw, since the asks of one game are alike.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import decode
from anvil.v2 import sources as S
from anvil.v2.net import STOP, V2Net
from anvil.v2.train import Corpus, Example

SMALL_MENU = 8
ROUNDS = 200            # of the weights' fit; it stops sooner when nothing moves

# one step as the prior reads it: how many candidates of each kind are open, the kind of the teacher's, and how many
# candidates of each kind would agree
Seen = tuple[tuple[tuple[str, int], ...], str, tuple[tuple[str, int], ...]]


def option_kind(ask: dict[str, Any], i: int) -> str:
    opts = ask["opts"]
    o = opts[i]
    ident = o["id"]
    if "lit" in ident:
        return f"literal {ident['lit']}"
    if "sy" in ident:
        return f"{ident['sp']} {ident['sy']}" if len(opts) <= SMALL_MENU else str(ident["sp"])
    if "pi" in ident:
        return "the seat itself" if ident["pi"] == ask.get("p") else "another player"
    if "kind" in (o.get("f") or {}):
        return str(o["f"]["kind"])
    return "ability" if "ak" in ident else "card"


def kinds(ask: dict[str, Any], steps: list[B.Step]) -> tuple[Seen, ...]:
    """The steps of an answer as the prior reads them."""
    out = []
    for t, s in enumerate(steps):
        if s.numbers is not None:
            last = len(s.numbers) - 1
            of = {c: "lowest" if c == 0 else "highest" if c == last else "between" for c in s.open}
        elif ask["form"] == "order":
            first = min((c for c in s.open if c != STOP), default=STOP)
            of = {c: "stop" if c == STOP else "the next" if c == first else "a later one" for c in s.open}
        else:
            of = {c: "stop" if c == STOP else option_kind(ask, c - 1) for c in s.open}
        agree = {s.label}
        if ask["form"] == "set" and s.label != STOP:
            agree = {x.label for x in steps[t:] if x.label != STOP and x.label in of}
        out.append((tuple(sorted(Counter(of.values()).items())), of[s.label],
                    tuple(sorted(Counter(of[c] for c in agree).items()))))
    return tuple(out)


def fit_weights(seen: Counter[tuple[tuple[str, ...], str]]) -> dict[str, float]:
    """The weights of the kinds of one kind of ask, from how often each kind was taken where which were open."""
    taken: Counter[str] = Counter()
    menus: Counter[tuple[str, ...]] = Counter()
    for (open_, kind), n in seen.items():
        taken[kind] += n
        menus[open_] += n
    names = sorted({k for open_ in menus for k in open_})
    at = {k: i for i, k in enumerate(names)}
    won = np.array([taken[k] for k in names], float)
    held = np.zeros((len(menus), len(names)))
    for row, open_ in enumerate(menus):
        held[row, [at[k] for k in open_]] = 1.0
    n = np.array(list(menus.values()), float)
    w = np.where(won > 0, 1.0 / len(names), 0.0)
    for _ in range(ROUNDS):
        new = won / np.maximum(held.T @ (n / (held @ w)), 1e-300)
        new /= new.sum()
        still = np.abs(new - w).max() < 1e-9
        w = new
        if still:
            break
    return dict(zip(names, w.tolist()))


class Prior:
    """The prior of one store: `count` every answer, then `fit`, then `read` any of them."""

    def __init__(self) -> None:
        self.seen: defaultdict[tuple[str, str], Counter[Any]] = defaultdict(Counter)
        self.weights: dict[tuple[str, str], dict[str, float]] = {}

    def count(self, key: tuple[str, str], answer: tuple[Seen, ...]) -> None:
        for open_, kind, _ in answer:
            self.seen[key][tuple(k for k, _ in open_), kind] += 1

    def fit(self) -> None:
        self.weights = {key: fit_weights(seen) for key, seen in self.seen.items()}

    def read(self, key: tuple[str, str], answer: tuple[Seen, ...]) -> tuple[float, float]:
        """The prior's surprise at an answer, and the chance that it gives it whole."""
        w = self.weights[key]
        surprise, agrees = 0.0, 1.0
        for open_, kind, agree in answer:
            n = dict(open_)
            surprise -= float(np.log(w[kind] / sum(w[k] for k in n) / n[kind]))
            best = max(w[k] / m for k, m in open_)          # the likeliest candidate
            top = [k for k, m in open_ if w[k] / m >= best * (1 - 1e-9)]
            agrees *= sum(m for k, m in agree if k in top) / sum(n[k] for k in top)
        return surprise, agrees


# --- the network ---------------------------------------------------------------------------


@torch.no_grad()
def answers(net: V2Net, examples: list[Example], span: int) -> tuple[np.ndarray, np.ndarray]:
    """The network's surprise at each example's answer, and whether its greedy answer is that answer whole.

    An answer whose every pick is the likeliest is the greedy decoder's own. One that is not can still agree only as
    a set reached in another order, so the decoder runs on those alone."""
    dev = next(net.parameters()).device
    b = B.collate([e.enc for e in examples], [e.steps for e in examples]).to(dev)
    lp = S.log_policy(net(b)["scores"], b.step_open)
    n = torch.zeros(len(examples), dtype=torch.float64, device=dev)
    surprise = n.index_add(0, b.step_pos, -lp.gather(1, b.step_label.unsqueeze(1)).squeeze(1))
    missed = n.index_add(0, b.step_pos, (lp.argmax(1) != b.step_label).double())
    agrees = (missed == 0).cpu().numpy()
    again = [i for i, e in enumerate(examples)
             if not agrees[i] and e.ask["form"] == "set" and sum(s.label != STOP for s in e.steps) > 1]
    if again:
        part = [examples[i] for i in again]
        for i, e, r in zip(again, part, decode.act(net, [e.enc for e in part], [e.ask for e in part], span=span)):
            agrees[i] = decode.same_answer("set", r.ans, {"picks": [s.label - 1 for s in e.steps if s.label != STOP]})
    return surprise.cpu().numpy(), agrees


# --- the read --------------------------------------------------------------------------------

# the whole-answer agreement from which a task is one the teacher always answers the same way (v2-first-rung.md, 4)
COPIED = 0.99


@dataclass
class TaskRead:
    """One task on the held-out store. Agreements are shares, surprises are nats an answer."""

    task: str
    examples: int
    seat_games: int
    agreement: float
    agreement_low: float        # its lower bound
    surprise: float
    prior_agreement: float
    prior_surprise: float
    lead_low: float             # the lower bound of the network's agreement less the prior's

    @property
    def learned(self) -> bool:
        """The bar's second condition: at most half the prior's surprise, and an agreement above the prior's."""
        return self.surprise <= 0.5 * self.prior_surprise and self.agreement_low > self.prior_agreement

    @property
    def verdict(self) -> str:
        """`copied` or `not copied` for a task whose prior is right 99% of the time or more, where there is nothing
        for the network to beat and it must agree as often; `learned` or `not learned` for every other."""
        if self.prior_agreement >= COPIED:
            return "copied" if self.agreement >= COPIED else "not copied"
        return "learned" if self.learned else "not learned"


@dataclass
class Rows:
    """One row an example, as the read keeps them: small enough for a held-out store of millions."""

    key: list[tuple[str, str]] = field(default_factory=list)
    seat_game: list[int] = field(default_factory=list)
    answer: list[tuple[Seen, ...]] = field(default_factory=list)
    surprise: list[float] = field(default_factory=list)
    agrees: list[bool] = field(default_factory=list)


def low(x: np.ndarray, group: np.ndarray) -> float:
    """1.96 standard errors under the mean of x, with each group's rows as one draw."""
    _, at = np.unique(group, return_inverse=True)
    off = np.bincount(at, x - x.mean())
    g = len(off)
    if g < 2:
        return float("-inf")
    return float(x.mean() - 1.96 * np.sqrt((off ** 2).sum() * g / (g - 1)) / len(x))


def _batches(games: Iterable[Corpus], size: int) -> Iterator[tuple[list[Example], list[int]]]:
    rows: list[Example] = []
    of: list[int] = []
    base = 0
    for game in games:
        rows += game.examples
        of += [base + e.track for e in game.examples]
        base += len(game.tracks)
        while len(rows) >= size:
            yield rows[:size], of[:size]
            rows, of = rows[size:], of[size:]
    if rows:
        yield rows, of


def read(net: V2Net, games: Iterable[Corpus], span: int, batch: int = 256) -> list[TaskRead]:
    """Every task of a store of games (`stream.Stream.whole`, opened with `asks`), the commonest first."""
    net.eval()
    rows, prior = Rows(), Prior()
    same: dict[Any, Any] = {}               # an answer's reading is kept once, however often it is met
    for examples, of in _batches(games, batch):
        surprise, agrees = answers(net, examples, span)
        for e, g, s, a in zip(examples, of, surprise.tolist(), agrees.tolist()):
            seen = kinds(e.ask, e.steps)
            seen = same.setdefault(seen, seen)
            key = (str(e.task), e.ask["form"])
            prior.count(key, seen)
            rows.key.append(key)
            rows.seat_game.append(g)
            rows.answer.append(seen)
            rows.surprise.append(s)
            rows.agrees.append(a)
    prior.fit()
    known: dict[Any, tuple[float, float]] = {}
    for key, seen in zip(rows.key, rows.answer):
        if (key, seen) not in known:
            known[key, seen] = prior.read(key, seen)
    p = np.array([known[k] for k in zip(rows.key, rows.answer)]).reshape(-1, 2)
    task = np.array([k[0] for k in rows.key])
    group, surprise_, agrees_ = np.array(rows.seat_game), np.array(rows.surprise), np.array(rows.agrees, float)
    out = []
    for name in np.unique(task).tolist():
        at = task == name
        a, g = agrees_[at], group[at]
        out.append(TaskRead(name, int(at.sum()), len(np.unique(g)), float(a.mean()), low(a, g),
                            float(surprise_[at].mean()), float(p[at, 1].mean()), float(p[at, 0].mean()),
                            low(a - p[at, 1], g)))
    return sorted(out, key=lambda r: -r.examples)


__all__ = ["Prior", "TaskRead", "answers", "fit_weights", "kinds", "read"]
