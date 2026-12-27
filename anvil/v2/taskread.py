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
step, as the network's greedy decoder does, and any of those that are equally likely. A set agrees in whatever order
its picks are taken, and the menu of each step is what the prior's own picks have left (`set_agreement`).

**A set has two surprises.** `surprise` is at the picks in the view's place order, which is how a set is learned. An
order is no part of the answer and the network is not shown the places, so `surprise_any` counts any of the teacher's
picks not yet taken as right at each step, for the network and for the prior, and it is the one the bar reads. For
every other form the two are one.

**The bound** on the network's agreement and on its lead over the prior's is 1.96 standard errors under the mean,
with a game as one draw: its two seats share the board, and its asks are alike. The bar reads the lead, which holds
the two to the same answers.

**Two fits are level** (`level`) where the 95% interval of their difference in whole-answer agreement, game against
game on one store, lies inside `LEVEL` and the bar lets the same tasks through.

**`uncommon`** is the network's agreement where the prior would more likely than not be wrong, with the count of such
answers. A high agreement on a task that is mostly passes, or mostly one answer, says nothing of these.

**The value head** is read on the same positions: its cross-entropy against the game's score and its Brier score. A
head that says a half to everything has 0.693 and 0.25, and one above that has learned its training games' winners.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Iterator, NamedTuple, Sequence

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import decode
from anvil.v2 import sources as S
from anvil.v2.net import STOP, V2Net
from anvil.v2.train import Corpus, Example, cut

SMALL_MENU = 8
ROUNDS = 200            # of the weights' fit; it stops sooner when nothing moves

# one step as the prior reads it: how many candidates of each kind are open, the kind of the teacher's, and how many
# candidates of each kind would agree. An answer is its steps so read.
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
            if key[1] == "set":
                continue
            best = max(w[k] / m for k, m in open_)          # the likeliest candidate
            top = [k for k, m in open_ if w[k] / m >= best * (1 - 1e-9)]
            agrees *= sum(m for k, m in agree if k in top) / sum(n[k] for k in top)
        return surprise, set_agreement(w, answer) if key[1] == "set" else agrees

    def surprise_any(self, key: tuple[str, str], answer: tuple[Seen, ...]) -> float:
        """The surprise where any of the teacher's picks not yet taken is right."""
        w = self.weights[key]
        return -sum(float(np.log(sum(m * w[k] / dict(open_)[k] for k, m in agree) / sum(w[k] for k, _ in open_)))
                    for open_, _, agree in answer)


def set_agreement(w: dict[str, float], answer: tuple[Seen, ...]) -> float:
    """The chance that the prior's greedy picks are the teacher's set. After right picks the menu is the first one
    less those picks, which need not be the ones the teacher's own order has taken by then."""
    first = {k: m for k, m in answer[0][0] if k != "stop"}
    # an answer that is the stop alone has none of the set's picks in it
    wanted = {k: m for k, m in answer[0][2] if k != "stop"}
    paths: dict[tuple[tuple[str, int], ...], float] = {(): 1.0}         # how many of each kind are taken, and its chance
    for open_, kind, _ in answer:
        after: defaultdict[tuple[tuple[str, int], ...], float] = defaultdict(float)
        for path, chance in paths.items():
            taken = dict(path)
            n = {k: m - taken.get(k, 0) for k, m in first.items() if m > taken.get(k, 0)}
            if any(k == "stop" for k, _ in open_):
                n["stop"] = 1
            best = max(w[k] / m for k, m in n.items())
            top = [k for k, m in n.items() if w[k] / m >= best * (1 - 1e-9)]
            among = sum(n[k] for k in top)
            for k in top:
                if (k == "stop") != (kind == "stop"):
                    continue
                right = 1 if k == "stop" else wanted.get(k, 0) - taken.get(k, 0)
                if right > 0:
                    after[tuple(sorted({**taken, k: taken.get(k, 0) + 1}.items()))] += chance * right / among
        paths = after
    return float(sum(paths.values()))


# --- the network ---------------------------------------------------------------------------


@torch.no_grad()
def answers(net: V2Net, examples: list[Example], span: int) -> "Answers":
    """The network's two surprises at each example's answer, whether its greedy answer is that answer whole, and its
    value logit.

    An answer whose every pick is the likeliest is the greedy decoder's own. One that is not can still agree only as
    a set reached in another order, so the decoder runs on those alone."""
    dev = next(net.parameters()).device
    b = B.collate([e.enc for e in examples], [e.steps for e in examples]).to(dev)
    out = net(b)
    lp = S.log_policy(out["scores"], b.step_open)
    n = torch.zeros(len(examples), dtype=torch.float64, device=dev)
    surprise = n.index_add(0, b.step_pos, -lp.gather(1, b.step_label.unsqueeze(1)).squeeze(1))
    right = torch.zeros_like(lp, dtype=torch.bool)
    at = 0
    for e in examples:
        for t, s in enumerate(e.steps):
            ok = [x.label for x in e.steps[t:] if x.label != STOP] if e.ask["form"] == "set" and s.label != STOP else [s.label]
            right[at, ok] = True
            at += 1
    any_ = n.index_add(0, b.step_pos, -lp.masked_fill(~(right & b.step_open), -torch.inf).logsumexp(1))
    missed = n.index_add(0, b.step_pos, (lp.argmax(1) != b.step_label).double())
    agrees = (missed == 0).cpu().numpy()
    again = [i for i, e in enumerate(examples)
             if not agrees[i] and e.ask["form"] == "set" and sum(s.label != STOP for s in e.steps) > 1]
    if again:
        part = [examples[i] for i in again]
        for i, e, r in zip(again, part, decode.act(net, [e.enc for e in part], [e.ask for e in part], span=span)):
            agrees[i] = decode.same_answer("set", r.ans, {"picks": [s.label - 1 for s in e.steps if s.label != STOP]})
    return Answers(surprise.cpu().numpy(), any_.cpu().numpy(), agrees, out["value"].double().cpu().numpy())


class Answers(NamedTuple):
    surprise: np.ndarray
    surprise_any: np.ndarray
    agrees: np.ndarray
    value: np.ndarray


# --- the read --------------------------------------------------------------------------------

# the whole-answer agreement from which a task is one the teacher always answers the same way (v2-first-rung.md, 4)
COPIED = 0.99


@dataclass
class TaskRead:
    """One task on the held-out store. Agreements are shares, surprises are nats an answer."""

    task: str
    examples: int
    games: int
    agreement: float
    agreement_low: float        # its lower bound
    surprise: float
    prior_agreement: float
    prior_surprise: float
    lead_low: float             # the lower bound of the network's agreement less the prior's
    surprise_any: float        # a set's in any order
    prior_surprise_any: float
    uncommon: int = 0                           # the answers the prior would more likely than not get wrong
    uncommon_agreement: float = float("nan")    # and the network's agreement on them

    @property
    def learned(self) -> bool:
        """The bar's second condition: at most half the prior's surprise, a set's in any order, and an agreement
        above the prior's on the same answers."""
        return self.surprise_any <= 0.5 * self.prior_surprise_any and self.lead_low > 0

    @property
    def verdict(self) -> str:
        """`copied` or `not copied` for a task whose prior is right 99% of the time or more, where there is nothing
        for the network to beat and it must agree as often; `learned` or `not learned` for every other."""
        if self.prior_agreement >= COPIED:
            return "copied" if self.agreement >= COPIED else "not copied"
        return "learned" if self.learned else "not learned"


@dataclass
class ValueRead:
    """The value head on the held-out positions of the games that give an outcome."""

    examples: int
    games: int
    cross_entropy: float
    brier: float


# A task's data (v2-first-rung.md, 4): what the fit drew of it, each once, and what the read holds.
MIN_TRAINED, MIN_HELD = 1000, 100
# The asks inside one cast, which are the network's together or not at all.
CAST = frozenset(("mode", "target", "cost", "pay"))
# Tasks whose examples are not the decision they would be played for. The heuristic names a card from hidden cards, so
# no naming is a label, and what is left of `name` is the choice between a card's faces (`O-227`).
UNTAUGHT = {"name": "its labels are choices of a card's face and none is a card named"}


def met(decisions: int, passes: float, share: float = 1.0) -> int:
    """How many of a task's examples a fit has met at least once, from the count it drew over so many passes, each pass
    drawing the task at `share`, another part each time."""
    if passes <= 1:
        return decisions
    return min(decisions, round(decisions / passes / share * (1 - (1 - share) ** passes)))


def approve(reads: Sequence[TaskRead], trained: dict[str, int], allowed: Sequence[str] = ()) -> dict[str, str]:
    """The bar: for each task why it is played (`learned`, `copied`, `allowed`) or why it is not. `trained` counts a
    task's examples in the fit, each once. `allowed` names tasks a paired read has let through on its second
    condition; it lifts no other. A task that was not read is in no answer, and is not played."""
    out = {}
    for r in reads:
        if r.task in UNTAUGHT:
            out[r.task] = f"no: {UNTAUGHT[r.task]}"
        elif trained.get(r.task, 0) < MIN_TRAINED or r.examples < MIN_HELD:
            out[r.task] = f"no: too little data ({trained.get(r.task, 0)} trained on, {r.examples} held out)"
        elif r.verdict in ("learned", "copied"):
            out[r.task] = r.verdict
        else:
            out[r.task] = "allowed" if r.task in allowed else f"no: {r.verdict}"
    failed = sorted(t for t in CAST if out.get(t, "no").startswith("no"))       # one that was not read is not played
    for t in CAST & set(out) if failed else ():
        if not out[t].startswith("no"):
            out[t] = f"no: {failed[0]} is of the same cast and is not played"
    return out


@dataclass
class Rows:
    """One row an example, as the read keeps them: small enough for a held-out store of millions."""

    key: list[tuple[str, str]] = field(default_factory=list)
    game: list[int] = field(default_factory=list)
    answer: list[tuple[Seen, ...]] = field(default_factory=list)
    surprise: list[float] = field(default_factory=list)
    surprise_any: list[float] = field(default_factory=list)
    agrees: list[bool] = field(default_factory=list)
    value: list[float] = field(default_factory=list)
    score: list[float] = field(default_factory=list)            # not a number where the game gives no outcome


def low(x: np.ndarray, group: np.ndarray) -> float:
    """1.96 standard errors under the mean of x, with each group's rows as one draw."""
    _, at = np.unique(group, return_inverse=True)
    off = np.bincount(at, x - x.mean())
    g = len(off)
    if g < 2:
        return float("-inf")
    return float(x.mean() - 1.96 * np.sqrt((off ** 2).sum() * g / (g - 1)) / len(x))


def _batches(games: Iterable[Corpus], size: int) -> Iterator[tuple[list[Example], list[tuple[int, float]]]]:
    """Examples by the batch, each with its game's number and its seat's score."""
    rows: list[Example] = []
    of: list[tuple[int, float]] = []
    for i, game in enumerate(games):
        rows += game.examples
        scores = [float("nan") if t.score is None else t.score for t in game.tracks]
        of += [(i, scores[e.track]) for e in game.examples]
        while len(rows) >= size:
            yield rows[:size], of[:size]
            rows, of = rows[size:], of[size:]
    if rows:
        yield rows, of


# Two fits are level where the interval of their difference in agreement is inside this on both sides.
LEVEL = 0.005


class Level(NamedTuple):
    diff: float             # the first's whole-answer agreement less the second's
    half: float             # half the width of its 95% interval
    only: tuple[list[str], list[str]]       # the tasks the bar lets through in one read and not in the other

    @property
    def level(self) -> bool:
        return abs(self.diff) + self.half < LEVEL and not any(self.only)


def level(a: dict[str, Any], b: dict[str, Any]) -> Level:
    """Two files of `scripts/v2_fit_read.py` compared, which must be reads of the same games."""
    x, y = np.array(a["games"], float), np.array(b["games"], float)
    if a["store"] != b["store"] or x.shape != y.shape or (x[:, 0] != y[:, 0]).any():
        raise ValueError("the two reads are not of the same games")
    n, d = x[:, 0], x[:, 1] - y[:, 1]
    if len(n) < 2:
        raise ValueError("a difference between two fits needs two games")
    diff = float(d.sum() / n.sum())
    half = 1.96 * float(np.sqrt(((d - diff * n) ** 2).sum() * len(n) / (len(n) - 1)) / n.sum())
    p, q = ({t for t, why in r["plays"].items() if not why.startswith("no")} for r in (a, b))
    return Level(diff, half, (sorted(p - q), sorted(q - p)))


class Read(NamedTuple):
    tasks: list[TaskRead]
    value: ValueRead
    games: list[tuple[int, int, float, float]]      # each game's answers, those agreed, and the two surprises summed


def read(net: V2Net, games: Iterable[Corpus], span: int, batch: int = 256) -> Read:
    """Every task of a store of games (`stream.Stream.whole`, opened with `asks`), the commonest first, the value
    head, and each game's totals, by which two fits read on one store are compared game against game."""
    net.eval()
    rows, prior = Rows(), Prior()
    same: dict[Any, Any] = {}               # an answer's reading is kept once, however often it is met
    for (examples, of), part in ((b, p) for b in _batches(games, batch) for p in cut([e.enc.n_tok for e in b[0]], batch)):
        examples, of = [examples[i] for i in part], [of[i] for i in part]
        got = answers(net, examples, span)
        rows.surprise += got.surprise.tolist()
        rows.surprise_any += got.surprise_any.tolist()
        rows.agrees += got.agrees.tolist()
        rows.value += got.value.tolist()
        rows.game += [g for g, _ in of]
        rows.score += [s for _, s in of]
        for e in examples:
            seen = kinds(e.ask, e.steps)
            seen = same.setdefault(seen, seen)
            key = (str(e.task), e.ask["form"])
            prior.count(key, seen)
            rows.key.append(key)
            rows.answer.append(seen)
    prior.fit()
    known: dict[Any, tuple[float, float, float]] = {}
    for key, seen in zip(rows.key, rows.answer):
        if (key, seen) not in known:
            known[key, seen] = (*prior.read(key, seen), prior.surprise_any(key, seen))
    p = np.array([known[k] for k in zip(rows.key, rows.answer)]).reshape(-1, 3)
    task = np.array([k[0] for k in rows.key])
    group, surprise_, agrees_ = np.array(rows.game), np.array(rows.surprise), np.array(rows.agrees, float)
    any_ = np.array(rows.surprise_any)
    out = []
    for name in np.unique(task).tolist():
        at = task == name
        a, g = agrees_[at], group[at]
        rare = p[at, 1] < 0.5
        out.append(TaskRead(name, int(at.sum()), len(np.unique(g)), float(a.mean()), low(a, g),
                            float(surprise_[at].mean()), float(p[at, 1].mean()), float(p[at, 0].mean()),
                            low(a - p[at, 1], g), float(any_[at].mean()), float(p[at, 2].mean()),
                            int(rare.sum()), float(a[rare].mean()) if rare.any() else float("nan")))
    sums = [np.bincount(group, x) for x in (np.ones(len(group)), agrees_, surprise_, any_)]
    each = [(int(n), int(a), float(s), float(o)) for n, a, s, o in zip(*sums)]
    return Read(sorted(out, key=lambda r: -r.examples), _value(np.array(rows.value), np.array(rows.score), group), each)


def _value(logit: np.ndarray, score: np.ndarray, game: np.ndarray) -> ValueRead:
    at = np.isfinite(score)
    x, y = logit[at], score[at]
    if not len(x):
        return ValueRead(0, 0, float("nan"), float("nan"))
    loss = np.logaddexp(0.0, x) - y * x
    return ValueRead(len(x), len(np.unique(game[at])), float(loss.mean()), float(((1 / (1 + np.exp(-x)) - y) ** 2).mean()))


__all__ = ["Prior", "TaskRead", "Read", "ValueRead", "answers", "approve", "fit_weights", "kinds", "level", "read", "set_agreement"]
