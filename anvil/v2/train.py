"""v2's trainer and the run state that can be cloned whole (contracts 4.4 to 4.6; `O-098`, `O-044`).

One trainer and one loss expression serve every source (`anvil.v2.sources`).
A recipe is registered whole: its source, its constants, its sampling unit and
its batch's shape are one record in the run's state, and changing the source
is changing the recipe.

**Nothing here draws from a random stream that is not a function of the
recipe's salt and the run's counters.** The positions of step `k` of iteration
`i` are `sample(salt, i, k)`, or, where imitation reads its games from disk
(`anvil.v2.stream`), the next ones from the place the state holds, or, under
the outcome, the `k`th part of `deal(salt, i)`: an iteration is one pass over
its games. A run's state is therefore its files and its
counters, and a clone with the same salt continues identically because it has
nothing else to carry.

**A whole state is written at every iteration, the first included.** It is one
directory `iter-NNNN` holding the checkpoint, the optimiser's state and a
state record (the recipe, the network's sizes, the counters, the schedule's
place, the fit records, the guards' baselines, the wall used and the stores by
reference, in order), with a manifest of every file's hash written last. The
wall used is in the counters and is the one thing two identical runs differ in. A
directory without its manifest is not a committed iteration and is never read.
The manifest guards against a state that is damaged or mixed by accident; it
is not signed, and a hand that rewrites it with new hashes is not caught.

The engine source's direction is tested (`tests/test_v2_sources.py`) and is not
wired into a step here: its search rows are Build 5's.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterable, Sequence

import numpy as np
import torch

from anvil.v2 import batch as B
from anvil.v2 import sources as S
from anvil.v2 import store
from anvil.v2.encode import Encoded, Encoder, Limits, OverLimit, Tables
from anvil.v2.net import V2Net

if TYPE_CHECKING:
    from anvil.v2.stream import Stream

SOURCES = ("imitation", "outcome")
MANIFEST = "manifest.json"
LINEAGE = "lineage.json"
MET = "met.jsonl"             # the outcome's games as the network read them before it learned from them


class StateError(ValueError):
    """A run state that is not whole: a missing manifest, a hash that does not
    match, or a store other than the one the state was written on."""


# --- the recipe --------------------------------------------------------------------------


# The padded tokens of one forward pass of a fit or of its read. A pass takes 0.32 GB for a thousand of them and 0.017 GB for a
# thousand leaves (measured 12-26), so this is about 8 GB; 64 positions of the median length are 9,920. Without it one
# long game's positions met in a pass that asked for more than the card's 24 GB.
PART_TOKENS = 16384


def cut(tokens: Sequence[int], most: int) -> list[list[int]]:
    """The places of positions of these sizes in parts of at most `most`, those of like length together, and of at most
    `PART_TOKENS` with the padding."""
    parts: list[list[int]] = []
    for i in sorted(range(len(tokens)), key=tokens.__getitem__):        # the last of a part is its longest
        if not parts or len(parts[-1]) == most or (len(parts[-1]) + 1) * tokens[i] > PART_TOKENS:
            parts.append([])
        parts[-1].append(i)
    return parts


@dataclass
class Recipe:
    """A recipe, registered whole (contracts 4.4.9)."""

    source: str = "imitation"
    salt: int = 0
    # The sampling unit and the batch's shape. Imitation samples decisions;
    # the outcome samples whole seat-games and reads each in order.
    batch: int = 64
    # Imitation's steps an iteration. An iteration of the outcome is one pass over its games, each learned from once.
    steps: int = 100
    chunk: int = 64                  # positions a forward pass
    # Imitation runs the trunk in half precision on a GPU: the scorer and the loss are in full precision, and so is
    # every pass of the outcome source, which compares its probabilities with the served ones.
    half_trunk: bool = True
    # The constants are the recipe's and never a game's own length (4.4.10).
    constant: float = 64.0           # the policy loss's divisor
    value_constant: float = 64.0     # the value loss's divisor
    value_coef: float = 1.0          # with 0 the value is not computed: its fit is then `scripts/v2_value_branch.py`'s
    # The weight of the squared difference of the value's logits at neighbouring choices of a seat-game (`sources.
    # value_pull`). Imitation draws single decisions, which have no neighbour in a batch.
    value_pull: float = 0.0
    entropy_floor: float = 0.0       # the outcome recipe's hinge: entropy under it is pushed up
    entropy_coef: float = 0.0
    lam: float = 0.97                # the charter, 12-16
    rho_clip: float = 1.0
    c_clip: float = 1.0
    # A seat-game gives an outcome only where the heuristic answered no more than these shares of the seat's
    # choices, after faults and by handovers (`O-193`). A registered recipe names both.
    max_fallback_share: float = 0.05
    max_handover_share: float = 0.05
    lr: float = 3e-4
    value_lr: float = 0.0            # the value head's own rate, on the same schedule; with 0 it is `lr`
    warmup: int = 100                # steps of linear warm-up
    # The rate falls in a line from its height at step `cool_from` to zero at step `cool_to`; with both 0 it is held.
    cool_from: int = 0
    cool_to: int = 0
    weight_decay: float = 0.0
    grad_clip: float = 1.0
    # The value head's gradient is clipped apart from all others. In one clip, a large one shrinks the policy's step
    # though the head is cut from the trunk.
    clip_apart: bool = False
    value_stopgrad: bool = True
    alloc_stopgrad: bool = True      # the allocation head's fit is Build 5's
    block_games: int = 256           # the games whose examples are shuffled together (`stream.Stream`)
    # Imitation draws a task named here at this share of its examples, another part of them each pass: "priority=0.15,
    # pay=0.3". The answers within a task keep their proportions. At one share for all, a task of one example in 200
    # is not learned (`O-232`).
    shares: str = ""
    # A set is learned in any order: a step is right at any pick of the teacher's that is left, and the picks before it
    # stand in an order drawn for the answer. Without it a set is learned in the order of the view's places, which the
    # network is not shown.
    any_order: bool = False
    span: int = 64
    max_history: int | None = None
    grad_rows_every: int = 50        # steps between gradient-norm rows; 0 is never
    fit_min: int = 1                 # decisions of a task before its fit record says it is served

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise ValueError(f"the trainer has no step for the source {self.source!r}")
        for name in ("max_fallback_share", "max_handover_share"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"{name} is a share from 0 to 1")
        if not all(0.0 < x <= 1.0 for x in self.share_of().values()):
            raise ValueError("a task's share is over 0 and at most 1")
        if (self.cool_from or self.cool_to) and not 0 <= self.cool_from < self.cool_to:
            raise ValueError("the rate falls from a step to a later one")
        if self.any_order and self.source != "imitation":
            raise ValueError("only a teacher's set is learned in any order")
        if self.value_pull and (self.source == "imitation" or not self.value_coef):
            raise ValueError("the value is pulled over whole seat-games, and imitation draws single decisions")
        if self.block_games < 1:
            raise ValueError("a block holds at least one game")

    def share_of(self) -> dict[str, float]:
        return {task.strip(): float(x) for task, x in (part.split("=") for part in self.shares.split(",") if part)}

    def learns(self, by: str, weightless: bool, drawn: bool = True) -> bool:
        """Whether the source learns from an answer: imitation from a teacher's, the outcome from the model's own
        drawn at temperature 1. A fault, a forced ask, a handover and a coverage answer are in neither (4.4.12)."""
        if weightless:
            return False
        return by in S.TEACHERS if self.source == "imitation" else by == S.MODEL and drawn


# --- the corpus --------------------------------------------------------------------------


@dataclass
class Example:
    """One encoded position of a seat with its answer's steps."""

    enc: Encoded
    steps: list[B.Step]
    ask: dict[str, Any]              # the view's ask without its observation, for a decoder
    task: str | None
    track: int                       # the seat-game it belongs to
    by: str
    weightless: bool                 # no source learns from this answer (4.4.12)
    mu_logp: list[float] | None
    drawn: bool = True               # a model's answer was sampled at temperature 1, so its ratio is one
    chosen: bool = True              # the ask had more than one answer: the trace advances on it
    stood: bool = True               # the engine kept the answer
    s: int = -1                      # the frame's count of the ask, which with the game and the seat names it


@dataclass
class Track:
    """One seat's game: its examples are `examples[first:first + count]`, in order.
    `score` is None where the game gives no outcome (`GameRecord.outcome_void`)."""

    key: str
    seat: int
    score: float | None
    end: str
    first: int
    count: int
    against: str = ""                # who answered for the other seat


@dataclass
class Corpus:
    """Encoded seat-games, with the stores they came from by reference and in order."""

    examples: list[Example] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    stores: list[dict[str, Any]] = field(default_factory=list)
    skipped: Counter = field(default_factory=Counter)
    refused: list[tuple[str, str]] = field(default_factory=list)      # the games that did not read, and why

    def add(self, frame: store.Frame, encoder: Encoder, recipe: Recipe, learned_only: bool = False) -> None:
        """Add both seats of a game. A position with no observation is a forced
        row the engine did not show and is left out; a position over a
        registered limit is counted and its seat-game is left out whole, since
        a trace with a hole is not the game's. With `learned_only` the asks
        the recipe's source learns from are encoded and no other, and a
        position over a limit is left out alone: imitation reads no trace. The
        outcome takes only the model's seats and only their asks with more than
        one answer: the trace runs over those alone, and a forced ask's value
        is nobody's baseline."""
        for game in store.read_game(frame, recipe.max_history):
            rec = S.game_record(frame, game, recipe.span, recipe.salt if recipe.any_order else None)
            for k, n in rec.counts.items():
                if k.startswith(("unstood:", "unlearned:")):
                    self.skipped[k] += n        # it gives no label; the outcome learns from a model's that did not stand
            void = rec.outcome_void(recipe.max_fallback_share, recipe.max_handover_share)
            if void is not None:
                self.skipped[f"outcome_void:{void}"] += 1
            if recipe.source == "outcome" and not any(recipe.learns(d.by, d.weightless, d.on_policy_draw) for d in rec.decisions):
                self.skipped["seat_not_the_models"] += 1
                continue
            rows: list[Example] = []
            try:
                for d in rec.decisions:
                    if learned_only and not recipe.learns(d.by, d.weightless, d.on_policy_draw):
                        continue
                    if recipe.source == "outcome" and not d.pos.decision:
                        continue
                    if not d.observed:
                        self.skipped["no_observation"] += 1
                        continue
                    ask = {k: v for k, v in d.pos.ask.items() if k != "obs"}     # the arrays hold it
                    try:
                        enc = encoder.encode(d.pos)
                    except OverLimit:
                        if not learned_only:
                            raise
                        self.skipped["position_over_limit"] += 1
                        continue
                    rows.append(Example(enc, d.steps, ask, d.pos.task,
                                        len(self.tracks), d.by, d.weightless, d.mu_logp,
                                        d.on_policy_draw, d.pos.decision, d.stood, d.pos.s))
                    if d.by == S.MODEL and not d.weightless and not d.on_policy_draw:
                        self.skipped["not_drawn_at_temperature_one"] += 1
            except OverLimit:
                self.skipped["seat_game_over_limit"] += 1
                continue
            self.tracks.append(Track(rec.key, rec.seat, rec.score if void is None else None, rec.end_kind,
                                     len(self.examples), len(rows), str(rec.provenance["answerers"][1 - rec.seat])))
            self.examples.extend(rows)

    def take(self, frame: store.Frame, encoder: Encoder, recipe: Recipe, learned_only: bool = False) -> None:
        """Add a game, or count it as refused and add nothing of it."""
        before = len(self.examples), len(self.tracks), Counter(self.skipped)
        try:
            self.add(frame, encoder, recipe, learned_only)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            # The game is void whole (`contract.Refusal`): no seat of it is learned from, and the rest is read.
            del self.examples[before[0]:], self.tracks[before[1]:]
            self.skipped = before[2]
            self.refused.append((frame.key, f"{type(e).__name__}: {e}"))

    @classmethod
    def from_frames(cls, frames: Iterable[store.Frame], tables: Tables, recipe: Recipe,
                    limits: Limits | None = None, ref: dict[str, Any] | None = None) -> "Corpus":
        corpus = cls()
        limits = limits or Limits(span=recipe.span)
        encoder = Encoder(tables, limits)
        n = 0
        for frame in frames:
            n += 1
            corpus.take(frame, encoder, recipe)
        corpus.stores.append({**(ref or {}), "games": n, "examples": len(corpus.examples),
                              "encoding": encoding_reference(tables, limits, recipe)})
        return corpus

    @classmethod
    def of_row(cls, row: store.Row, encoder: Encoder, recipe: Recipe, learned_only: bool = False) -> "Corpus":
        """One game of a store as a corpus of its own. One that does not read is in `refused`."""
        game = cls()
        try:
            frame = store.read_row(row)
        except store.UNREADABLE as e:
            game.refused.append((row.key, f"{type(e).__name__}: {e}"))
            return game
        game.take(frame, encoder, recipe, learned_only)
        return game

    def join(self, game: "Corpus") -> None:
        """Add another corpus's examples after this one's, and what it left out."""
        at, first = len(self.tracks), len(self.examples)
        self.tracks += [replace(t, first=t.first + first) for t in game.tracks]
        for e in game.examples:
            e.track += at
        self.examples += game.examples
        self.skipped += game.skipped
        self.refused += game.refused

    def reference(self) -> list[dict[str, Any]]:
        return self.stores


def store_reference(run: str | Path, games: int | None = None) -> dict[str, Any]:
    """A store by reference: its name, its index files' hashes in order, and
    how many of its games were read."""
    run = Path(run)
    return {"run": run.name, "limit": games,
            "index": {str(p.relative_to(run)): sha256(p) for p in store.index_files(run)}}


def encoding_reference(tables: Tables, limits: Limits, recipe: Recipe) -> dict[str, Any]:
    """What a store's positions were encoded with. A corpus of the same games
    made with other tables, other limits or another history window is another
    corpus: its rows point elsewhere and its positions differ."""
    def digest(rows: dict[str, int]) -> str:
        return hashlib.sha256(json.dumps(sorted(rows.items())).encode()).hexdigest()

    return {"card_stem": str(tables.card_stem or ""), "abil_stem": str(tables.abil_stem or ""),
            "card_stem_sha256": embeddings_sha256(tables.card_stem), "abil_stem_sha256": embeddings_sha256(tables.abil_stem),
            "cards": digest(tables.card_row), "abilities": digest(tables.abil_row),
            "faces": digest(tables.face_row),
            "n_cards": len(tables.card_row), "n_abilities": len(tables.abil_row),
            "limits": asdict(limits), "span": recipe.span, "max_history": recipe.max_history}


def embeddings_sha256(stem: str) -> str | None:
    """The digest of a table's rows, or None for a table that is no file."""
    path = Path(f"{stem}.safetensors")
    return sha256(path) if stem and path.exists() else None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# --- the trainer -------------------------------------------------------------------------


def sample(salt: int, iteration: int, step: int, pool: Sequence[int], k: int) -> list[int]:
    """The members of `pool` a step reads: a function of the salt and the
    counters and of nothing else."""
    rng = np.random.default_rng([int(salt), int(iteration), int(step)])
    k = min(k, len(pool))
    return [pool[i] for i in rng.choice(len(pool), size=k, replace=False)]


def deal(salt: int, iteration: int, pool: Sequence[int], k: int) -> list[list[int]]:
    """The members of `pool`, each once, in an order the salt and the iteration give, in parts of about `k` that differ
    in size by one at most."""
    order = np.random.default_rng([int(salt), int(iteration)]).permutation(np.asarray(pool, int))
    return [part.tolist() for part in np.array_split(order, max(1, round(len(order) / k)))]


class Trainer:
    def __init__(self, net: V2Net, recipe: Recipe, corpus: "Corpus | Stream", device: str | torch.device = "cpu"):
        self.net = net.to(device)
        self.recipe = recipe
        self.corpus = corpus
        self.device = torch.device(device)
        for st in corpus.stores:
            enc, cfg = st.get("encoding") or {}, self.net.cfg
            if enc and (enc["n_cards"] > cfg.n_cards or enc["n_abilities"] > cfg.n_abil):
                raise StateError("the corpus was encoded against tables larger than the network's")
            for mine, theirs in ((enc.get("card_stem"), cfg.card_stem), (enc.get("abil_stem"), cfg.abil_stem)):
                if mine and theirs and str(mine) != str(theirs):
                    raise StateError(f"the corpus was encoded against {mine} and the network reads {theirs}")
        self.net.value_stopgrad = recipe.value_stopgrad
        self.net.alloc_stopgrad = recipe.alloc_stopgrad
        self.net.half_trunk = recipe.half_trunk and recipe.source == "imitation"
        # one group for the network, or one for all but the value head and one for it, each with its height
        params = list(self.net.parameters())
        own = {id(p) for p in self.net.families()["value"]} if recipe.value_lr else set()
        groups = [([p for p in params if id(p) not in own], recipe.lr)]
        if own:
            groups.append(([p for p in params if id(p) in own], recipe.value_lr))
        self.heights = [height for _, height in groups]
        self.opt = torch.optim.AdamW([{"params": ps} for ps, _ in groups], lr=recipe.lr, weight_decay=recipe.weight_decay)
        self.counters: dict[str, Any] = {"iteration": 0, "step": 0, "examples": 0, "picks": 0, "wall": 0.0}
        self.fit: dict[str, dict[str, Any]] = {}
        # What holds the run: `approval` is the held-out read that says what tasks it may play (`start`).
        self.guards: dict[str, Any] = {}
        self.lineage: list[dict[str, Any]] = []     # the clones behind this run, oldest first
        self.rows: list[dict[str, Any]] = []       # gradient-norm rows since the last save
        self.log: list[dict[str, Any]] = []
        self.met: list[dict[str, Any]] = []        # the outcome's games as the network met them, since the last save
        self.past: list[dict[str, Any]] = []       # the stores of the iterations before this corpus's
        self._dealt: list[list[int]] | None = None      # the outcome's seat-games of this iteration still to be read
        self._decisions: list[int] = []
        self._tracks: list[int] = []
        if not isinstance(corpus, Corpus):         # a stream encodes what imitation learns from and nothing else
            if corpus.recipe != recipe:
                raise StateError("the stream was opened with another recipe")
            return
        self._decisions = [i for i, e in enumerate(corpus.examples) if self.learns(e)]
        # The outcome reads the scored games of the seats the model played.
        self._tracks = [i for i, t in enumerate(corpus.tracks) if t.score is not None and any(
            self.learns(e) for e in corpus.examples[t.first:t.first + t.count])]

    def learns(self, e: Example) -> bool:
        return self.recipe.learns(e.by, e.weightless, e.drawn)

    # --- the schedule ------------------------------------------------------------------

    def lr_at(self, step: int) -> float:
        return self.recipe.lr * self.height_at(step)

    def height_at(self, step: int) -> float:
        """The schedule: the share of its height a rate has at a step."""
        r = self.recipe
        height = min(1.0, (step + 1) / max(1, r.warmup))
        if r.cool_to:
            height *= min(1.0, max(0.0, (r.cool_to - step) / (r.cool_to - r.cool_from)))
        return height

    def steps(self) -> int:
        """The steps of an iteration that begins now."""
        return self.recipe.steps if self.recipe.source == "imitation" else len(self._deal())

    def _deal(self) -> list[list[int]]:
        r = self.recipe
        if self._dealt is None:
            self._dealt = deal(r.salt, self.counters["iteration"], self._tracks, r.batch)
        return self._dealt

    # --- one step's terms ----------------------------------------------------------------

    def _forward(self, idx: Sequence[int]) -> tuple[B.Batch, dict[str, torch.Tensor]]:
        ex = [self.corpus.examples[i] for i in idx]
        b = B.collate([e.enc for e in ex], [e.steps for e in ex]).to(self.device)
        return b, self.net(b, value=bool(self.recipe.value_coef))

    def _value_target(self, idx: Sequence[int]) -> tuple[torch.Tensor, torch.Tensor]:
        """The value head's own target under imitation: the seat's score, with
        no weight in a game that has none."""
        scores = [self.corpus.tracks[self.corpus.examples[i].track].score for i in idx]
        target = torch.tensor([0.5 if s is None else s for s in scores], dtype=torch.float64)
        weight = torch.tensor([0.0 if s is None else 1.0 for s in scores], dtype=torch.float64)
        return target.to(self.device), weight.to(self.device)

    def by_length(self, idx: Sequence[int]) -> list[list[int]]:
        """The examples of a batch in parts of at most `chunk`. The terms are sums over the recipe's constants, so the
        parts' gradients add up to the batch's however it is cut."""
        return [[idx[i] for i in part] for part in cut([self.corpus.examples[i].enc.n_tok for i in idx], self.recipe.chunk)]

    def imitation_terms(self, idx: Sequence[int]) -> dict[str, torch.Tensor]:
        r = self.recipe
        b, out = self._forward(idx)
        direction, weight = S.imitation(out["scores"], b.step_open, b.step_label,
                                        right=b.step_right if r.any_order else None)
        target, vweight = self._value_target(idx)
        value = {"value": r.value_coef * S.value_loss(out["value"], target, vweight, r.value_constant)} if r.value_coef else {}
        return {"policy": S.policy_loss(out["scores"], direction, weight, r.constant), **value,
                "_picks": torch.tensor(float(b.step_label.shape[0])),
                "_nll": self._nll(out["scores"], b, weight, r.any_order)}

    @staticmethod
    def _nll(scores: torch.Tensor, b: B.Batch, weight: torch.Tensor, any_order: bool = False) -> torch.Tensor:
        """The summed surprise at the picks taken, or at any pick that is right. It is a figure for the log:
        the policy term is a surrogate whose value means nothing."""
        lp = S.log_policy(scores.detach(), b.step_open)
        at = (lp.masked_fill(~b.step_right, -torch.inf).logsumexp(1) if any_order
              else lp.gather(1, b.step_label.unsqueeze(1)).squeeze(1))
        return -(at * weight.gt(0)).sum()

    def _trace(self, track: Track) -> tuple[S.Trace, list[int], torch.Tensor]:
        """V-trace over one seat-game from the current network, with no gradient, and the value's logits beside each
        choice's (`sources.neighbours`)."""
        r = self.recipe
        idx = list(range(track.first, track.first + track.count))
        logits, ratios = (torch.empty(len(idx), dtype=torch.float64, device=self.device) for _ in range(2))
        with torch.no_grad():
            for part in self.by_length(idx):
                where = torch.tensor(part, device=self.device) - track.first
                b, out = self._forward(part)
                logits[where] = out["value"].double()
                mu = torch.tensor([m for i in part for m in self._mu(i)], dtype=torch.float64,
                                  device=self.device)
                ratios[where] = S.decision_log_ratio(out["scores"], b.step_open, b.step_label,
                                                     b.step_pos, len(part), mu)
        acted = torch.tensor([self.learns(self.corpus.examples[i]) for i in idx], device=self.device)
        chosen = torch.tensor([self.corpus.examples[i].chosen for i in idx], device=self.device)
        assert track.score is not None
        trace = S.vtrace(torch.sigmoid(logits), ratios, acted, track.score, r.lam, r.rho_clip, r.c_clip, chosen)
        self._meet(track, idx, logits, ratios, trace.advantage, acted & chosen, chosen)
        return trace, idx, S.neighbours(logits, chosen)

    def _meet(self, track: Track, idx: list[int], logits: torch.Tensor, ratios: torch.Tensor, advantage: torch.Tensor,
              drew: torch.Tensor, chosen: torch.Tensor) -> None:
        """Note how the network reads a seat-game it has not yet learned from: the value over its choices against the
        result, how far the policy has moved from the one that played it, by the draws themselves, and `gain`, the
        advantages times the ratios less one, summed. To first order its mean is what the move adds to a game's score,
        and a ratio less one has mean zero over the draws, so a value that reads high or low adds nothing to it."""
        v, moved = logits[chosen], ratios[drew]
        self.met.append({
            "iteration": self.counters["iteration"], "step": self.counters["step"], "game": track.key, "seat": track.seat,
            "against": track.against, "score": track.score, "choices": int(chosen.sum()), "drawn": int(drew.sum()),
            "value": float(torch.sigmoid(v).mean()),
            "value_ce": float((torch.nn.functional.softplus(v) - track.score * v).mean()),
            "undone": sum(not self.corpus.examples[i].stood for i in idx), "gain": float((advantage[drew] * moved.expm1()).sum()),
            "kl": float(-moved.mean()), "ratio_sq": float(moved.square().mean())})

    def _mu(self, i: int) -> list[float]:
        e = self.corpus.examples[i]
        if not self.learns(e):
            return [0.0] * len(e.steps)
        if e.mu_logp is not None and len(e.mu_logp) == 1 and e.enc.form == "number":
            # A number is one step of the record's decoder, however many
            # levels reach it: its one probability is the whole answer's.
            return e.mu_logp + [0.0] * (len(e.steps) - 1)
        if e.mu_logp is None or len(e.mu_logp) != len(e.steps):
            raise StateError(f"a model's answer with no probability for each step (example {i}); "
                             "the outcome source cannot read this store")
        return e.mu_logp

    def outcome_terms(self, track_idx: Sequence[int]) -> Iterable[dict[str, torch.Tensor]]:
        """The outcome's terms, a part of a seat-game at a time. The trainer
        sums their gradients before it steps, so a step reads whole games
        however they are cut for memory: the trace is taken in order first,
        and a part's rows are looked up in it."""
        r = self.recipe
        for t in track_idx:
            track = self.corpus.tracks[t]
            trace, idx, near = self._trace(track)
            for part in self.by_length(idx):
                where = torch.tensor(part, device=self.device) - track.first
                b, out = self._forward(part)
                acted = torch.tensor([self.learns(self.corpus.examples[i]) for i in part],
                                     device=self.device)
                step_dec = where[b.step_pos]
                direction, weight = S.outcome(out["scores"], b.step_open, b.step_label,
                                              trace.advantage[step_dec], trace.ratio[step_dec])
                weight = weight * acted[b.step_pos].double()
                terms = {"policy": S.policy_loss(out["scores"], direction, weight, r.constant),
                         "value": r.value_coef * S.value_loss(
                             out["value"], trace.target[where],
                             torch.ones(len(part), dtype=torch.float64, device=self.device),
                             r.value_constant),
                         "_picks": acted[b.step_pos].sum().float(),
                         "_nll": self._nll(out["scores"], b, acted[b.step_pos].double())}
                if r.value_pull:
                    terms["pull"] = r.value_pull * S.value_pull(out["value"], near[where], r.value_constant)
                if r.entropy_coef:
                    h = S.entropy(out["scores"], b.step_open)
                    short = (r.entropy_floor - h).clamp(min=0.0) * acted[b.step_pos].double()
                    terms["entropy"] = r.entropy_coef * short.sum() / r.constant
                yield terms

    def terms(self, iteration: int, step: int) -> tuple[list[int], Iterable[dict[str, torch.Tensor]]]:
        r = self.recipe
        if r.source == "imitation":
            idx = (sample(r.salt, iteration, step, self._decisions, r.batch) if isinstance(self.corpus, Corpus)
                   else self.corpus.draw(r.batch))
            return idx, (self.imitation_terms(part) for part in self.by_length(idx))
        dealt = self._deal()
        if not dealt:
            raise StateError("the iteration has read each of its games once")
        idx = dealt.pop(0)
        return idx, self.outcome_terms(idx)

    # --- a step --------------------------------------------------------------------------

    def step(self) -> dict[str, float]:
        r, c = self.recipe, self.counters
        self.net.train()
        for g, height in zip(self.opt.param_groups, self.heights):
            g["lr"] = height * self.height_at(c["step"])
        self.opt.zero_grad(set_to_none=True)
        idx, parts = self.terms(c["iteration"], c["step"])
        want_rows = bool(r.grad_rows_every) and c["step"] % r.grad_rows_every == 0
        sums: defaultdict[str, float] = defaultdict(float)
        params = [p for p in self.net.parameters() if p.requires_grad]
        total: list[torch.Tensor | None] = [None] * len(params)
        by_term: dict[str, list[torch.Tensor | None]] = {}

        def add(into: list[torch.Tensor | None], grads: Sequence[torch.Tensor | None]) -> None:
            for k, g in enumerate(grads):
                if g is not None:
                    into[k] = g if into[k] is None else into[k] + g

        for terms in parts:
            sums["picks"] += float(terms.pop("_picks"))
            sums["nll"] += float(terms.pop("_nll"))
            for name, term in terms.items():
                sums[name] += float(term.detach())
            if want_rows:        # a gradient for each term, so each has its own norms
                for name, term in terms.items():
                    grads = torch.autograd.grad(term, params, retain_graph=True, allow_unused=True)
                    add(by_term.setdefault(name, [None] * len(params)), grads)
                    add(total, grads)
            else:
                loss = torch.stack([t for t in terms.values()]).sum()
                add(total, torch.autograd.grad(loss, params, allow_unused=True))
        for p, g in zip(params, total):
            p.grad = g
        if want_rows:            # before the clip, which writes into the tensors the rows are read from
            self.rows.extend(self._grad_rows(params, by_term, c))
        apart = {id(p) for p in self.net.families()["value"]} if r.clip_apart else set()
        groups = [[p for p in params if (id(p) in apart) == own] for own in ((False, True) if apart else (False,))]
        norms = [float(torch.nn.utils.clip_grad_norm_(ps, r.grad_clip)) for ps in groups]
        norm = math.hypot(*norms)
        if not math.isfinite(norm):
            # A step on it would make every weight a NaN, and the state would be committed as a sound one.
            raise StateError(f"step {c['step']} of iteration {c['iteration']}: the gradient's norm is {norm}")
        self.opt.step()
        self._count(idx)
        c["step"] += 1
        row = {"iteration": c["iteration"], "step": c["step"], "grad_norm": norm,
               "lr": self.opt.param_groups[0]["lr"], **dict(sums),
               "nll_per_pick": sums["nll"] / max(1.0, sums["picks"])}
        self.log.append(row)
        return row

    def _grad_rows(self, params: list[torch.nn.Parameter],
                   term_grads: dict[str, list[torch.Tensor | None]],
                   c: dict[str, Any]) -> list[dict[str, Any]]:
        """The gradient-norm rows (contracts 4.6): each term's gradient on the
        whole batch at the loss's own normalisation, by parameter family,
        before clipping."""
        family_of = {id(p): name for name, ps in self.net.families().items() for p in ps}
        rows = []
        for term, grads in term_grads.items():
            sq: defaultdict[str, float] = defaultdict(float)
            for p, g in zip(params, grads):
                if g is not None:
                    sq[family_of[id(p)]] += float(g.double().pow(2).sum())
            rows.append({"iteration": c["iteration"], "step": c["step"], "term": term,
                         **{name: sq[name] ** 0.5 for name in self.net.families()}})
        return rows

    def _count(self, idx: Sequence[int]) -> None:
        c = self.counters
        if self.recipe.source == "imitation":
            examples = [self.corpus.examples[i] for i in idx]
        else:
            assert isinstance(self.corpus, Corpus)
            examples = [e for t in idx for e in self.corpus.examples[
                self.corpus.tracks[t].first:self.corpus.tracks[t].first + self.corpus.tracks[t].count]
                if self.learns(e)]
        c["examples"] += len(examples)
        for e in examples:
            c["picks"] += len(e.steps)
            if e.task is None:
                continue
            rec = self.fit.setdefault(e.task, {"source": self.recipe.source, "decisions": 0, "picks": 0, "served": False})
            rec["decisions"] += 1
            rec["picks"] += len(e.steps)
            rec["iteration"] = c["iteration"] + 1
            if "approval" not in self.guards:
                rec["served"] = rec["decisions"] >= self.recipe.fit_min
        if examples:
            rec = self.fit.setdefault("value", {"source": self.recipe.source, "decisions": 0})
            rec["decisions"] += len(examples) if self.recipe.value_coef else 0
            rec["served"] = rec["decisions"] > 0

    # --- an iteration and its state --------------------------------------------------------

    def iterate(self, run: str | Path, wait: Callable[["Trainer"], float] | None = None) -> Path:
        """Run one iteration's steps and write its whole state. `wait` is called before each step and gives the
        seconds it held the fit up, which are no part of the wall time (`parking.Gate.wait`)."""
        start = time.monotonic()
        waited = 0.0
        for _ in range(self.steps()):
            if wait is not None:
                waited += wait(self)
            self.step()
        self.counters["iteration"] += 1
        self._dealt = None
        self.counters["wall"] += time.monotonic() - start - waited
        return self.save(run)

    def park(self) -> None:
        """Take the network and the optimiser off the GPU between two steps, and give its memory back."""
        self.opt.zero_grad(set_to_none=True)
        self._move(torch.device("cpu"))
        if self.device.type == "cuda":
            torch.cuda.empty_cache()

    def unpark(self) -> None:
        self._move(self.device)

    def _move(self, to: torch.device) -> None:
        """The parameters stay the objects the optimiser holds. Its step counts live on the host and stay there."""
        self.net.to(to)
        for state in self.opt.state.values():
            for k, v in state.items():
                if torch.is_tensor(v) and k != "step":
                    state[k] = v.to(to)

    def state_record(self) -> dict[str, Any]:
        place = {} if isinstance(self.corpus, Corpus) else {"place": dict(self.corpus.place)}
        return {**place, "recipe": asdict(self.recipe), "net": self.net.cfg.to_json(),
                "counters": self.counters,
                "schedule": {"kind": "linear_warmup", "step": self.counters["step"],
                             "lr_next": self.lr_at(self.counters["step"])},
                "fit": self.fit, "guards": self.guards, "stores": self.past + self.corpus.reference()}

    def save(self, run: str | Path) -> Path:
        """Write iteration `counters.iteration`'s whole state; the manifest goes last."""
        run = Path(run)
        final = run / f"iter-{self.counters['iteration']:04d}"
        tmp = run / f".{final.name}.tmp"
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        torch.save(self.net.state_dict(), tmp / "model.pt")
        torch.save(self.opt.state_dict(), tmp / "opt.pt")
        (tmp / "state.json").write_text(json.dumps(self.state_record(), indent=1, sort_keys=True))
        with open(tmp / "grad_norms.jsonl", "w") as f:
            for row in self.rows:
                f.write(json.dumps(row) + "\n")
        with open(tmp / "steps.jsonl", "w") as f:
            for row in self.log:
                f.write(json.dumps(row) + "\n")
        if self.recipe.source != "imitation":
            (tmp / MET).write_text("".join(json.dumps(row) + "\n" for row in self.met))
        (tmp / LINEAGE).write_text(json.dumps(self.lineage, indent=1))
        write_manifest(tmp)
        if final.exists():
            raise StateError(f"{final} is already written; a committed iteration is never rewritten")
        os.replace(tmp, final)
        self.rows, self.log, self.met = [], [], []
        return final

    @classmethod
    def start(cls, state: str | Path, read: str | Path, recipe: Recipe, corpus: "Corpus | Stream",
              device: str | torch.device = "cpu") -> "Trainer":
        """A new run from another's network, a graft or an average among them: its weights, and the tasks its held-out
        read lets it play. The optimiser, the warm-up and the counters are new, since the recipe is another. The
        approval holds for the whole run: no count of examples gives back a task the read withheld."""
        state = Path(state)
        net, rec = load_net(state)
        manifest = sha256(state / MANIFEST)
        self = cls(net, recipe, corpus, device)
        read_of = read_of_policy(state, rec)
        self.fit = approved(rec["fit"], read, read_of)
        self.guards = {"approval": {"read": str(Path(read).resolve()), "sha256": sha256(Path(read)), "of": read_of}}
        self.lineage = [{"state": str(state.resolve()), "manifest": manifest, "salt": None, "started": True}]
        return self

    @classmethod
    def load(cls, state: str | Path, corpus: "Corpus | Stream", device: str | torch.device = "cpu",
             net: V2Net | None = None) -> "Trainer":
        """Restore a trainer from a committed iteration. The corpus must be the
        stores the state names, in their order. The outcome may also go on to
        stores the run has not read, encoded alike: the state then names the
        old ones and the new."""
        state = Path(state)
        check_manifest(state)
        rec = json.loads((state / "state.json").read_text())
        if rec.get("kind"):
            raise StateError(f"{state} is {KINDS.get(rec['kind'], rec['kind'])}: a checkpoint to read, not a state to train from")
        past = stores_before(rec, json.loads(json.dumps(corpus.reference())))
        if net is None:
            net = V2Net.from_config(rec["net"])
        try:
            weights = torch.load(state / "model.pt", map_location="cpu", weights_only=True)
            opt_state = torch.load(state / "opt.pt", map_location="cpu", weights_only=True)
        except Exception as e:
            raise StateError(f"{state}: a state file does not read ({type(e).__name__})") from e
        net.load_state_dict(weights)
        self = cls(net, Recipe(**rec["recipe"]), corpus, device)
        # The optimiser's state is read on the CPU and the optimiser puts each
        # part where a fresh one keeps it: the moments beside their parameters
        # and the step count on the CPU. Read straight onto the GPU, the step
        # count lands there, and the next state's file differs from the
        # uninterrupted run's though every number in it is equal (`O-044`).
        self.opt.load_state_dict(opt_state)
        self.past = past
        self.counters = rec["counters"]
        self.fit = rec["fit"]
        self.guards = rec["guards"]
        if not isinstance(corpus, Corpus):
            corpus.seek(rec["place"])
        if (state / LINEAGE).exists():
            self.lineage = json.loads((state / LINEAGE).read_text())
        return self


def stores_before(rec: dict[str, Any], given: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stores of a state's record that come before the ones a trainer is given to go on with."""
    have = rec["stores"]
    if have == given:
        return []
    if rec["recipe"]["source"] != "imitation":
        if have[-len(given):] == given:
            return have[:-len(given)]
        if not {s["run"] for s in have} & {s["run"] for s in given} \
                and all(s["encoding"] == have[-1]["encoding"] for s in given):
            return have
    raise StateError("the corpus is not the stores this state was written on")


# --- the manifest and the clone ------------------------------------------------------------

KINDS = {"average": "a weight average", "graft": "a graft"}     # a record with a kind has no optimiser's state
STATE_FILES = ("model.pt", "opt.pt", "state.json")     # what the next iteration reads


NET_FILES = ("model.pt", "state.json")                 # what a reader of the network reads, all a weight average holds


def write_manifest(state: Path) -> None:
    files = {p.name: sha256(p) for p in sorted(state.iterdir()) if p.name != MANIFEST}
    (state / MANIFEST).write_text(json.dumps({"files": files, "reads": list(STATE_FILES)}, indent=1))


def check_manifest(state: Path, holds: Sequence[str] = STATE_FILES) -> dict[str, Any]:
    path = state / MANIFEST
    if not path.exists():
        raise StateError(f"{state} has no manifest; it is not a committed iteration")
    try:
        manifest = json.loads(path.read_text())
        files, reads = dict(manifest["files"]), list(manifest["reads"])
    except Exception as e:
        raise StateError(f"{state}: the manifest does not read ({type(e).__name__})") from e
    # The manifest does not say for itself what a state must hold: the files
    # its reader needs are named in the code, and each must be in it.
    for name in set(holds) | set(reads):
        if name not in files:
            raise StateError(f"{state}: the manifest does not hold {name}")
    for name, want in manifest["files"].items():
        if not (state / name).exists() or sha256(state / name) != want:
            raise StateError(f"{state}/{name} is not the file the manifest names")
    return manifest


def check_texts(rec: dict[str, Any]) -> None:
    """A checkpoint does not hold its text tables, so another file of the same shape under the same name would make
    it another network. The files are held to the digests its last store was encoded with."""
    encoding = (rec["stores"][-1].get("encoding") or {}) if rec.get("stores") else {}
    for stem in ("card_stem", "abil_stem"):
        want = encoding.get(f"{stem}_sha256")
        if want and embeddings_sha256(rec["net"][stem]) != want:
            raise StateError(f"{rec['net'][stem]}.safetensors is not the table the network was fitted on")


def load_net(state: str | Path) -> tuple[V2Net, dict[str, Any]]:
    """The network of a committed iteration, a weight average or a graft (`scripts/v2_value_branch.py`), on the CPU, and its state record. The
    files are checked against the manifest first."""
    state = Path(state)
    check_manifest(state, NET_FILES)
    rec = json.loads((state / "state.json").read_text())
    if not rec.get("kind"):
        check_manifest(state)
    check_texts(rec)
    net = V2Net.from_config(rec["net"])
    net.load_state_dict(torch.load(state / "model.pt", map_location="cpu", weights_only=True))
    return net, rec


def read_of_policy(state: Path, rec: dict[str, Any]) -> str:
    """The manifest of the state whose held-out read speaks for this one's policy: its own, or, for a graft, which
    changes the value alone, that of the state it was made from."""
    return rec["grafted_from"]["manifest"] if rec.get("kind") == "graft" else sha256(state / MANIFEST)


def approved(fit: dict[str, Any], read: str | Path, manifest_sha256: str) -> dict[str, Any]:
    """A fit record that serves the tasks a held-out read let through and no other (`taskread.approve`). The trainer
    marks a task as soon as it has drawn it, which says what the fit has met and not what it has learned."""
    rec = json.loads(Path(read).read_text())
    if rec["manifest_sha256"] != manifest_sha256:
        raise StateError(f"{read} is the read of another state")
    return {t: {**f, "served": not rec["plays"].get(t, "no").startswith("no")} for t, f in fit.items() if t != "value"} \
        | {t: f for t, f in fit.items() if t == "value"}


def clone(state: str | Path, run: str | Path, salt: int | None = None, changes: dict[str, Any] | None = None) -> Path:
    """Clone a run whole at a committed iteration into the run directory `run`.

    Every file the manifest names is copied and checked. With no `salt`
    every file the next iteration reads is the source's to the byte, and the
    clone continues identically. With a new salt the state record's salt
    alone changes, and the clone differs wherever the salt is read. `changes`
    are other fields of the recipe the clone goes on with, for a trial of them
    against the source's own continuation. The lineage file says where a clone
    came from and what it changed; no iteration reads it."""
    state, run = Path(state), Path(run)
    manifest = check_manifest(state)
    dst = run / state.name
    if dst.exists():
        raise StateError(f"{dst} exists")
    tmp = run / f".{state.name}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for name in manifest["files"]:
        shutil.copyfile(state / name, tmp / name)
    changes = {**(changes or {}), **({} if salt is None else {"salt": int(salt)})}
    if changes:
        rec = json.loads((tmp / "state.json").read_text())
        rec["recipe"] = asdict(Recipe(**{**rec["recipe"], **changes}))
        (tmp / "state.json").write_text(json.dumps(rec, indent=1, sort_keys=True))
    lineage = json.loads((tmp / LINEAGE).read_text()) if (tmp / LINEAGE).exists() else []
    lineage.append({"state": str(state.resolve()), "manifest": sha256(state / MANIFEST), "salt": salt,
                    **({"changes": changes} if set(changes) - {"salt"} else {})})
    (tmp / LINEAGE).write_text(json.dumps(lineage, indent=1))
    write_manifest(tmp)
    os.replace(tmp, dst)
    check_manifest(dst)
    return dst


def latest(run: str | Path) -> Path | None:
    """The last committed iteration of a run directory."""
    done = [p for p in sorted(Path(run).glob("iter-*")) if (p / MANIFEST).exists()]
    return done[-1] if done else None


__all__ = ["Corpus", "Example", "Recipe", "StateError", "Track", "Trainer", "clone", "latest",
           "check_manifest", "load_net", "sample", "store_reference"]
