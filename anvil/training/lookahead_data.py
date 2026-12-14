"""The lookahead pilot's loader (docs/design/v2-lookahead-pilot.md, "The batch and the folds";
build item 4).

A batch is three streams at fixed counts (64, 64 and 128 by default), each window at equal weight:

- `tilt`: the searched windows of the searched games that have two or more candidates with a
  value (`lookahead_target.window_values`), read from the run's worker directories through
  `lookahead_join` (the allocation-sequence join, with the rows it sets aside left out);
- `other`: every other window of the teacher's seat in the same games, of every served task. A
  searched window with fewer than two valued candidates, or whose row the join set aside, is here;
- `anchor`: the windows of the anchor stores (`path` or `path:seat`, as `scorer_distill` names
  them).

The windows of the last two streams, and the tensors of the first, are built by
`PriorityWindows._window` with the scorer trainer's callback map (`confirmTrigger` included).

The choice loss. The search's forced single-option asks (`by: search`) and the asks that repeat a
vetoed attempt (`lookahead_join.veto_retries`) are not priority choices the teacher made on its
own option list, so they never carry a priority-choice loss. One that was answered (its return
names a play) is still an example, in the `other` stream and in the anchor stream where a store
has one, with its own observation, option list, history and masks and with `choice_on` false: the
trainer applies no priority-choice loss to it and anchors every other factor, so the target and X
of the play the game took are supervised. Its history holds the natural ask just before it, which
a served game never shows at a forced play; it is kept as the frame has it. One with no return (the play was refused again, or the
seat then passed) is left out and counted. `choice_on` is true for every other example. A vetoed
first attempt stays with `choice_on` true: it is the window the teacher was asked at.

Left out of every stream: a game whose outcome record is not `won` or `draw` (a crash), and a game
whose frame is over the size bound, cut short or does not decode (counted), in a worker directory
(`lookahead_join.WorkerReader.game`) or a store (`store_game`). A store whose games
have a heuristic seat must name the teacher's seat (`path:seat`); the loader refuses it otherwise,
and refuses a named seat the heuristic played.

A run's games are listed once, before any sharding (`lookahead_join.run_games`: one attempt of a
seed across the worker directories), filtered, and cut to `max_games` over the whole list.

Folds are by unordered matchup, the pair (min(d0, d1), max(d0, d1)) of deck names, across every
stream. A game's matchup is the one its outcome records give (the run's and the worker's must
agree), resolved when the games are listed and used for every example of the game; the frame
header's decks are checked against it when the game is read. With a split in force, a game with
no matchup, or whose sources disagree, is rejected and counted, in every stream; `collate_lookahead`
checks the split again on every batch. The development fold is one tenth of the searched games'
matchups: those with the smallest SHA-1 of a salt and the pair (`Folds.of_runs`), so it is a
function of the set of matchups alone. Games of those matchups in the anchor stores are in the
development fold too, and so is a fixed slice of the anchor stores' other games, held out by game
so that the anchor distribution is read out of sample (few anchor games fall in the development
matchups): 1 in 20 by the SHA-1 of a salt, the store's name and the game's seed
(`anchor_held_out`, `ANCHOR_HOLDOUT_EVERY`, `ANCHOR_HOLDOUT_SALT`). `split` is "train" (every
other game), "dev" or "all".

The collated batch (`collate_lookahead`) has every key of `dataset.collate`, and:

    filled by the loader
      choice_on   bool    [B]     the priority-choice loss applies; false on an answered forced ask or retry
      tilt_on     bool    [B]     the window is tilted: two or more members of S
      tilt_s      bool    [B, C]  the members of S, on the collated candidate axis
      tilt_q      float32 [B, C]  the mean of a member's two values; NaN outside S
      tilt_v      float64 [B, C, 2]  the two rolls' values; NaN outside S (the evaluator's; the raw
                                  material `attach_tilt` reads)
      tilt_void   bool    [B, C]  the candidate's option was searched and could not be played: every
                                  roll void, one at least for a reason other than its identity
      tilt_idvoid bool    [B, C]  the candidate's option was searched and every roll voided by its
                                  identity alone (the copy did not offer the indexed option)
      tilt_fired  bool    [B]     the search's acting rule fired at the window
      tilt_floor  bool    [B]     the allocation searched the window by its floor draw
      tilt_nat    int64   [B]     the candidate of the natural pick; -1 when not identified or not tilted
      tilt_act    int64   [B]     the candidate applied; -1 the same way
      tilt_tried  int64   [B]     the candidate of the option the search sampled; -1 when none
      matchup     int64   [B]     the unordered matchup's id (63 bits of a SHA-1 of the pair); -1 unknown
      fold_dev    bool    [B]     the game is in the development fold (its matchup, or the anchor slice)
      anchor_holdout bool [B]     the game is in the anchor stores' held-out slice
      stream      int64   [B]     0 tilt, 1 other, 2 anchor
      game        int64   [B]     the game's id (63 bits of a SHA-1 of its run's or store's name and its seed)
      seed_base   int64   [B]     the seed base of the game's run; -1 when not recorded
      seed_index  int64   [B]     the game's index in its seed stream; -1 when not recorded
      seat        int64   [B]     the window's seat
      dec_seq     int64   [B]     the decision's sequence number in its game's frame

    filled by `attach_tilt(batch, teacher_choice_logprobs, T)`, and absent until then
      tilt_y      float32 [B, C]  the target over the candidate axis where `tilt_on`; zeros elsewhere

The target needs the teacher's own distribution on the collated example, so the trainer runs the
frozen no-carry teacher on the batch and then calls `attach_tilt`. A tilted window on which the
teacher gives probability to fewer than two members of S gets its y equal to p. Paired seat arms
share a seed base and a seed index: cluster on the pair (`seed_base`, `seed_index`), never on the
index alone, which two tranches would share.

`LookaheadBatches` draws the three streams without end. A stream's workers hand over what they
have, part batches included; the parts are combined in one place and what is left over is carried
into the stream's next pass, so every window of a pass is drawn and every batch has exactly its
counts. Each dataset builds its window constructor in the process that reads games, with the
lookup maps alone (the embedding tensors are not held and never sent to a worker).

`DevPass` is the evaluator's population: one finite, unshuffled pass over every window of the
development fold, each once, in a fixed order. `batches` is the factory the trainer names
(`lookahead_distill --loader anvil.training.lookahead_data:batches`): `LookaheadBatches` for
"train" and `DevPass` for "dev".
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import random
from collections import Counter, deque
from pathlib import Path
from typing import Any, Iterator

import numpy as np
import torch
import zstandard
from torch.utils.data import DataLoader, IterableDataset, get_worker_info

from anvil.store.trajectories import (
    GameTrajectory,
    MultiStore,
    OversizeFrame,
    TrajectoryStore,
    open_store,
)
from anvil.training.dataset import TASKS, PriorityWindows, collate, default_methods
from anvil.training.lookahead_join import (
    CRASH_FREE,
    BadFrame,
    GameJoin,
    WorkerGame,
    WorkerReader,
    _first,
    _outcomes,
    finite2,
    frame_error,
    join_game,
    run_games,
    run_outcomes,
    veto_retries,
)
from anvil.training.lookahead_target import WHY, tilt_batch, window_values
from anvil.training.search_join import FORCED_BY

STREAMS = {"tilt": 0, "other": 1, "anchor": 2}
TILT_KEYS = ("tilt_v", "tilt_s", "tilt_why", "tilt_on", "tilt_fired", "tilt_floor", "tilt_nat", "tilt_act",
             "tilt_tried")
BATCH = (64, 64, 128)  # tilted windows, other windows of the searched games, anchor windows
DEV_FRACTION = 0.1
FOLD_SALT = "v2-lookahead-pilot"
# a fixed slice of the anchor stores' games held out by game (`anchor_held_out`), beside the
# matchup fold: the anchor stores span far more matchups than the searched games, so few of their
# games fall in the development matchups (36 of 15,360 for the 12-05 runs)
ANCHOR_HOLDOUT_EVERY = 20
ANCHOR_HOLDOUT_SALT = "v2-lookahead-anchor-holdout"
# the share of a searched game's other windows the `other` stream keeps, so a pass over the games
# gives about as many of them as tilted windows (12-05: 18 tilted and 264 other a game)
OTHER_KEEP = 0.07
COUNTS_KEY = "__counts__"  # a record a dataset yields at the end of a pass when `emit_counts` is set
# the tasks the teacher serves (scorer_distill.PILOT_TASKS) and the callbacks that give a window
# (scorer_distill.SCORER_METHODS); both are read from there when a dataset is built


# ------------------------------------------------------------------ identities and folds


def _h63(text: str) -> int:
    return int.from_bytes(hashlib.sha1(text.encode()).digest()[:8], "big") >> 1


def derive_seed(*parts) -> int:
    """A 64-bit seed from named parts (a base seed, a stream, a pass, a worker), so that no two
    uses of one base seed draw the same numbers."""
    return int.from_bytes(hashlib.sha1("|".join(str(p) for p in parts).encode()).digest()[:8], "big")


def matchup_key(decks) -> tuple[str, str] | None:
    """The unordered matchup of a game: its two deck names, the lower first."""
    if not decks or len(decks) != 2 or any(d is None for d in decks):
        return None
    a, b = (str(d)[:-4] if str(d).endswith(".dck") else str(d) for d in decks)
    return (a, b) if a <= b else (b, a)


def canonical_matchup(*deck_sources) -> tuple[tuple[str, str] | None, str | None]:
    """(a game's matchup, None) from the deck pairs its records give, or (None, reason):
    `no_matchup` when none gives one, `matchup_disagrees` when two give different ones."""
    keys = {k for k in (matchup_key(d) for d in deck_sources) if k is not None}
    if not keys:
        return None, "no_matchup"
    if len(keys) > 1:
        return None, "matchup_disagrees"
    return next(iter(keys)), None


def matchup_id(key: tuple[str, str]) -> int:
    return _h63(f"{key[0]}|{key[1]}")


def source_name(path: str | Path) -> str:
    """A run's or a store's name: its directory's own name, however the path was typed."""
    return Path(path).resolve().name


def game_id(source: str, seed: int) -> int:
    """A game's id from its source's name (`source_name`) and its seed."""
    return _h63(f"{source}|{int(seed)}")


def run_seed_base(run_dir: str | Path) -> int:
    """The seed base a run's `run.json` records; -1 when it records none."""
    try:
        return int(json.loads((Path(run_dir) / "run.json").read_text()).get("seed_base"))
    except (OSError, ValueError, TypeError):
        return -1


def store_seed_base(store_dir: str | Path) -> int:
    """The seed base a store's manifest carries from its run; -1 when it carries none."""
    try:
        base = (json.loads((Path(store_dir) / "manifest.json").read_text()).get("run") or {}).get("seed_base")
    except (OSError, ValueError):
        return -1
    try:
        return -1 if base is None else int(base)
    except (ValueError, TypeError):
        return -1


@dataclasses.dataclass(frozen=True)
class Folds:
    """The development fold: a set of unordered matchups."""

    dev: frozenset
    n_matchups: int  # the searched games' matchups the fold was drawn from

    def is_dev(self, key: tuple[str, str] | None) -> bool:
        return key in self.dev

    def keeps(self, key: tuple[str, str] | None, split: str) -> bool:
        """The game is in the split. A game with no matchup is in no split but "all"."""
        if split == "all":
            return True
        if split not in ("train", "dev"):
            raise ValueError(f"split {split!r} is not train, dev or all")
        if key is None:
            return False
        return self.is_dev(key) == (split == "dev")

    @classmethod
    def of_matchups(cls, keys, fraction: float = DEV_FRACTION, salt: str = FOLD_SALT) -> "Folds":
        keys = sorted(set(keys))
        ranked = sorted(keys, key=lambda k: hashlib.sha1(f"{salt}|{k[0]}|{k[1]}".encode()).hexdigest())
        n = max(1, round(len(keys) * fraction)) if keys else 0
        return cls(frozenset(ranked[:n]), len(keys))

    @classmethod
    def of_runs(cls, run_dirs, fraction: float = DEV_FRACTION, salt: str = FOLD_SALT) -> "Folds":
        """The fold of a set of searched runs, from the matchups of their outcome records."""
        keys = set()
        for rd in run_dirs:
            for r in run_outcomes(rd).values():
                k = matchup_key(r.get("decks"))
                if k is not None:
                    keys.add(k)
        return cls.of_matchups(keys, fraction, salt)


def teacher_seats(header: dict) -> set[int]:
    """The seats of a game the network played: those whose player is not named as the heuristic."""
    return {i for i, p in enumerate(header.get("players") or []) if not str(p.get("name", "")).startswith("Heur")}


def default_anchor_stores(root: str | Path) -> list[tuple[str, int | None]]:
    """The scorer pilot's 32 `iter-405` stores under a trajectories directory: `onp405-*` and
    `v2t405-self*` with both seats, `v2t405-h0x*` with seat 0 and `v2t405-h1x*` with seat 1."""
    out: list[tuple[str, int | None]] = []
    for d in sorted(Path(root).iterdir()):
        n = d.name
        if n.startswith("onp405-") or n.startswith("v2t405-self"):
            out.append((str(d), None))
        elif n.startswith("v2t405-h0x"):
            out.append((str(d), 0))
        elif n.startswith("v2t405-h1x"):
            out.append((str(d), 1))
    return out


# ------------------------------------------------------------------ windows of one game


def make_featurizer(embed_stem: str, abil_stem: str | None, surface_tasks: str,
                    lookup_only: bool = False) -> PriorityWindows:
    """The window builder every stream uses: the served tasks, the scorer trainer's callback map,
    and each window's identity and candidate-to-option map beside its tensors. `surface_tasks` is
    the checkpoint's own comma list (its config's `surface_tasks`; "" for a checkpoint that serves
    none) and has no default: without it the six surface tasks would give no window. `lookup_only`
    drops the embedding and ability tensors once their name and key maps are read; a window holds
    rows of those tables, never their vectors."""
    from anvil.training.scorer_distill import PILOT_TASKS, SCORER_METHODS

    if surface_tasks is None:
        raise ValueError("name the checkpoint's surface_tasks (its config's value; '' when it serves none)")
    tasks = set(PILOT_TASKS) | {t for t in str(surface_tasks).split(",") if t in TASKS}
    pw = PriorityWindows("", embed_stem, default_methods(), tasks=tasks, abilities_stem=abil_stem)
    pw.task_of_method = dict(SCORER_METHODS)
    pw.emit_meta = True
    if lookup_only:
        pw.embed.vectors = pw.embed.vectors[:0].clone()
        if pw.abil is not None:
            pw.abil.vectors = pw.abil.vectors[:0].clone()
    return pw


def _outcome_fields(status: str | None, winner: int | None) -> tuple[int, int, int]:
    return (1, winner, 1) if winner is not None else (0, -1, 0)


def _identity(ex: dict, stream: str, source: str, seed: int, index: int | None, key, folds: Folds | None,
              seed_base: int = -1, holdout: bool = False) -> dict:
    ex["id_stream"] = STREAMS[stream]
    ex["id_game"] = game_id(source, seed)
    ex["id_seed"] = int(seed)
    ex["id_seed_base"] = int(seed_base)
    ex["id_seed_index"] = -1 if index is None else int(index)
    ex["id_matchup"] = matchup_id(key) if key is not None else -1
    ex["id_fold_dev"] = bool(holdout or (folds is not None and folds.is_dev(key)))
    ex["id_anchor_holdout"] = bool(holdout)
    return ex


def anchor_held_out(store: str, seed: int, every: int = ANCHOR_HOLDOUT_EVERY, salt: str = ANCHOR_HOLDOUT_SALT) -> bool:
    """A game of an anchor store is in the held-out slice: 1 in `every` games by the SHA-1 of the
    salt, the store's name (`source_name`) and the game's seed, so the slice is fixed by the games
    themselves, whatever order they are read in."""
    return _h63(f"{salt}|{store}|{int(seed)}") % int(every) == 0


# the stored answers `PriorityWindows._window` refuses as outside the window's candidates: a game
# read from a worker directory is not validated as an ingested one is
_STORED_ANSWER_ERRORS = (
    ("chosen_host", "not among candidate rows"),
    ("attacker", "label attacker"),
    ("blocker", "label blocker"),
    ("blocked_target", "blocked target"),
)


def _window(pw: PriorityWindows, traj: GameTrajectory, i: int, task: str, prior: list[dict], g: int,
            outcome: tuple[int, int, int], counts: Counter) -> dict | None:
    """One window, or None with a count when its stored answer is not among its candidates. Any
    other error of the builder is raised."""
    try:
        return pw._window(traj, i, task, prior, g, *outcome)
    except ValueError as e:
        kind = next((name for name, text in _STORED_ANSWER_ERRORS if text in str(e)), None)
        if kind is None:
            raise
        counts["window_error:" + kind] += 1
        return None


def choice_state(dec: dict, retry: bool) -> str:
    """How a priority decision takes part: "on" (an ask of the teacher's own), "off" (an answered
    forced ask or veto retry: an example without the priority-choice loss) or "out" (a forced ask
    or retry with no return)."""
    if not retry and dec.get("by") != FORCED_BY:
        return "on"
    return "off" if _first(dec.get("ret")) is not None else "out"


def tilt_fields(j, ex: dict, dec_opts: list[dict], rule: str):
    """The search row's raw material on a window's candidate axis, written into the example;
    returns the `WindowValues`."""
    cand_opts = ex["meta_cand_opts"]
    opt_to_cand = {oi: c for c, ois in enumerate(cand_opts) for oi in ois}
    cand_first = {c: ois[0] for c, ois in enumerate(cand_opts) if ois}
    vals = window_values(j.row, len(cand_opts), j.o_to_dec, opt_to_cand, dec_opts, rule,
                         j.nat_opt, j.act_opt, j.try_opt, cand_first, j.nat_among, j.act_among)
    ex["tilt_v"] = torch.from_numpy(vals.v)
    ex["tilt_s"] = torch.from_numpy(vals.s)
    ex["tilt_why"] = torch.from_numpy(vals.why)
    ex["tilt_on"] = vals.n >= 2
    ex["tilt_fired"] = j.fired
    ex["tilt_floor"] = j.floor
    ex["tilt_nat"] = vals.nat
    ex["tilt_act"] = vals.act
    ex["tilt_tried"] = vals.tried
    return vals


def searched_game_windows(
    pw: PriorityWindows,
    game: WorkerGame,
    gj: GameJoin,
    stream: str,
    rule: str = "cross",
    keep: float = 1.0,
    rng: random.Random | None = None,
    counts: Counter | None = None,
) -> Iterator[dict]:
    """The windows of one searched game for a stream: "tilt" (the tilted windows), "other" (the
    rest of the teacher's seat's windows, each kept with probability `keep`) or "searched" (the
    window of every kept row, tilted or not, for the reconciliation). `counts`, when given, takes
    the windows built and, for "tilt" and "searched", each kept row's counts."""
    counts = counts if counts is not None else Counter()
    decs = game.decisions
    traj = GameTrajectory(game.header, decs, game.end, game.entry)
    outcome = _outcome_fields((game.outcome or {}).get("status"), game.winner_seat())
    seats = teacher_seats(game.header)
    kept = gj.kept()
    g = int(game.header.get("g", -1))
    prior: list[dict] = []
    for i, dec in enumerate(decs):
        j = kept.get(i)
        task = pw._task_of(dec)
        state = "on"
        if stream in ("tilt", "searched"):
            want = j is not None and task == "priority"
            if j is not None and not want:
                counts["kept_row_without_window"] += 1
        else:
            want = task is not None and dec.get("p") in seats
            if want and task == "priority":
                state = choice_state(dec, i in gj.retries)
                if state == "out":
                    counts["retry_or_forced_no_return"] += 1
                    want = False
            want = want and (keep >= 1.0 or rng is None or rng.random() < keep)
        if want and task is not None:
            ex = _window(pw, traj, i, task, prior, g, outcome, counts)
            if ex is not None:
                vals = tilt_fields(j, ex, dec.get("opts") or [], rule) if j is not None and task == "priority" else None
                tilted = vals is not None and vals.n >= 2
                if vals is not None and stream != "other":
                    _count_row(counts, j, vals)
                if stream == "searched" or tilted == (stream == "tilt"):
                    if stream == "other" and vals is not None:
                        for k in TILT_KEYS:  # a searched window with fewer than two valued candidates
                            ex.pop(k, None)
                    ex["choice_on"] = state == "on"
                    counts["windows:" + stream] += 1
                    counts["windows_choice_off:" + stream] += state != "on"
                    yield ex
        prior.append(dec)


def _count_row(counts: Counter, j, vals) -> None:
    """One kept row's entries of the reconciliation table."""
    counts["windows_built"] += 1
    for k, n in vals.info.items():
        if n:
            counts[k] += n
            counts["windows_with:" + k] += 1
    for code, n in zip(*np.unique(vals.why, return_counts=True)):
        counts["cand_why:" + WHY[int(code)]] += int(n)
    counts["candidates"] += int(vals.why.size)
    n2 = sum(1 for o in j.row.get("opts") or [] if finite2(o.get("v")))
    counts["windows_two_valued_options"] += n2 >= 2
    counts["candidates_in_s"] += vals.n
    counts["windows_s2"] += vals.n >= 2
    counts["nat_option_ambiguous"] += bool(j.nat_among)
    counts["act_option_ambiguous"] += bool(j.act_among)
    if j.fired:
        counts["fired"] += 1
        counts["fired_applied:" + str(j.row.get("applied"))] += 1
        counts["fired_s2"] += vals.n >= 2
        nat_in = vals.nat >= 0 and bool(vals.s[vals.nat])
        act_in = vals.act >= 0 and bool(vals.s[vals.act])
        counts["fired_nat_identified"] += vals.nat >= 0
        counts["fired_act_identified"] += vals.act >= 0
        counts["fired_tried_identified"] += vals.tried >= 0
        counts["fired_nat_in_s"] += nat_in
        counts["fired_act_in_s"] += act_in
        counts["fired_tried_in_s"] += vals.tried >= 0 and bool(vals.s[vals.tried])
        counts["fired_nat_and_act_in_s"] += nat_in and act_in
    if j.row.get("applied") == "act":
        counts["applied_act"] += 1
        counts["applied_act_tried_is_applied"] += vals.tried >= 0 and vals.tried == vals.act
        counts["applied_act_tried_option_is_applied"] += j.try_opt is not None and j.try_opt == j.act_opt
    if j.identity:
        counts["identity_rows"] += 1
        counts["identity_label_differs"] += j.identity_label_differs


def store_game_windows(pw: PriorityWindows, traj: GameTrajectory, g: int, outcome: tuple[int, int, int],
                       seats: set[int] | None, counts: Counter | None = None) -> Iterator[dict]:
    """The windows of one stored game as `PriorityWindows._examples` gives them, each with
    `choice_on` (the module docstring): an answered forced ask or veto retry has it false, and one
    with no return is left out. `seats` keeps those seats' windows."""
    counts = counts if counts is not None else Counter()
    decs = traj.decisions
    retries = veto_retries(decs)
    has_outcome, winner, decisive = outcome
    prior: list[dict] = []
    for i, dec in enumerate(decs):
        task = pw._task_of(dec)
        if task is not None and (seats is None or dec.get("p") in seats):
            state = choice_state(dec, i in retries) if task == "priority" else "on"
            if state == "out":
                counts["retry_or_forced_no_return"] += 1
            else:
                ex = pw._window(traj, i, task, prior, g, has_outcome, winner, decisive)
                if ex is not None:
                    ex["choice_on"] = state == "on"
                    counts["windows_choice_off:anchor"] += state != "on"
                    yield ex
        prior.append(dec)


# ------------------------------------------------------------------ the datasets


class _Windows(IterableDataset):
    """What the two datasets share: the window constructor, built where games are read and never
    sent to a worker, and the counts of what a pass leaves out."""

    def _setup(self, embed_stem: str, abil_stem: str | None, surface_tasks: str, seed: int, shuffle: bool) -> None:
        if surface_tasks is None:
            raise ValueError("name the checkpoint's surface_tasks (its config's value; '' when it serves none)")
        self._pw_args = (str(embed_stem), abil_stem, str(surface_tasks))
        self._pw: PriorityWindows | None = None
        self.seed, self.shuffle = seed, shuffle
        self.counts: Counter = Counter()
        # with emit_counts a pass ends with one record {COUNTS_KEY: the counts the pass added}, by
        # which a reader in another process learns what a worker left out
        self.emit_counts = False
        self._epoch = 0

    @property
    def pw(self) -> PriorityWindows:
        if self._pw is None:
            self._pw = make_featurizer(*self._pw_args, lookup_only=True)
        return self._pw

    def __getstate__(self) -> dict:
        state = dict(self.__dict__)
        state["_pw"] = None
        return state

    def _rng(self, what: str, epoch: int) -> random.Random:
        wi = get_worker_info()
        return random.Random(derive_seed(self.seed, type(self).__name__, what, epoch, wi.id if wi else 0))

    def _counted(self, examples: Iterator[dict]) -> Iterator[dict]:
        before = Counter(self.counts)
        yield from examples
        if self.emit_counts:
            yield {COUNTS_KEY: {k: n - before.get(k, 0) for k, n in self.counts.items() if n != before.get(k, 0)}}


class SearchedWindows(_Windows):
    """One stream of a set of searched runs' windows: "tilt" or "other" ("searched" is the
    reconciliation's: the window of every kept row). The games are listed when the dataset is
    made: one attempt of a seed in a run, crashed games and games of the other fold left out, the
    list cut to `max_games`. A pass draws the worker directories in a shuffled order and a
    directory's games in a shuffled order; with loader workers each directory is read by one of
    them. `join` is "alloc" (the allocation-sequence join) or "old" (`search_join.match_rows`
    alone, for the acceptance check); `rule` is the label rule (`lookahead_target`).
    `keep_crashed` keeps the games whose outcome is a crash, which the pilot's streams never do."""

    def __init__(self, runs: list[str], embed_stem: str, abil_stem: str | None, stream: str, surface_tasks: str,
                 folds: Folds | None = None, split: str = "all", seed: int = 0,
                 shuffle: bool = True, other_keep: float = OTHER_KEEP, join: str = "alloc",
                 rule: str = "cross", keep_crashed: bool = False, max_games: int | None = None,
                 workers: list[str] | None = None):
        if stream not in ("tilt", "other", "searched"):
            raise ValueError(f"stream {stream!r} is not tilt, other or searched")
        if join not in ("alloc", "old"):
            raise ValueError(f"join {join!r} is not alloc or old")
        if split not in ("train", "dev", "all"):
            raise ValueError(f"split {split!r} is not train, dev or all")
        if split != "all" and folds is None:
            raise ValueError("a split other than all needs the folds")
        self._setup(embed_stem, abil_stem, surface_tasks, seed, shuffle)
        self.runs = [str(r) for r in runs]
        self.names = [source_name(r) for r in self.runs]
        self.seed_bases = [run_seed_base(r) for r in self.runs]
        self.stream, self.folds, self.split = stream, folds, split
        self.other_keep = other_keep
        self.join, self.rule, self.keep_crashed, self.max_games = join, rule, keep_crashed, max_games
        self.outcomes = [run_outcomes(r) for r in self.runs]
        # (run, worker directory, seed, matchup, index in the seed stream)
        games: list[tuple[int, str, int, tuple | None, int | None]] = []
        for ri, run in enumerate(self.runs):
            refs, c = run_games(run, workers)
            self.counts.update(c)
            own: dict[str, dict[int, dict]] = {}
            for wd, seed in refs:
                if wd not in own:
                    own[wd] = _outcomes(Path(wd) / "games.jsonl")
                rec, wrec = self.outcomes[ri].get(seed), own[wd].get(seed)
                # the status of the attempt read: the worker directory's own record first
                if not keep_crashed and (wrec or rec or {}).get("status") not in CRASH_FREE:
                    self.counts["games_crashed_or_no_outcome"] += 1
                    continue
                key, why = canonical_matchup((rec or {}).get("decks"), (wrec or {}).get("decks"))
                if why is not None:
                    self.counts["games_" + why] += 1
                    if split != "all":
                        continue
                if folds is not None and not folds.keeps(key, split):
                    self.counts["games_other_fold"] += 1
                    continue
                games.append((ri, wd, seed, key, (wrec or rec or {}).get("i")))
        if max_games is not None and len(games) > max_games:
            pick = list(range(len(games)))
            random.Random(derive_seed(seed, "max_games")).shuffle(pick)
            games = [games[k] for k in sorted(pick[:max_games])]
        self.games = games

    def game_examples(self, ri: int, game: WorkerGame, key: tuple | None, rng: random.Random | None) -> Iterator[dict]:
        """One game's examples for the stream; `key` is the game's matchup from its outcome records."""
        hk = canonical_matchup(game.header_decks)[0]
        if hk is not None and key is not None and hk != key:
            self.counts["games_matchup_disagrees"] += 1
            if self.split != "all":
                return
        gj = join_game(game, old_only=self.join == "old")
        if self.stream != "other":
            self.counts.update(gj.counts)
        for ex in searched_game_windows(self.pw, game, gj, self.stream, self.rule, self.other_keep, rng,
                                        self.counts):
            yield _identity(ex, "tilt" if ex.get("tilt_on") else "other", self.names[ri], game.seed,
                            game.index, key, self.folds, self.seed_bases[ri])

    def _examples(self, epoch: int) -> Iterator[dict]:
        wi = get_worker_info()
        by_dir: dict[tuple[int, str], list] = {}
        for item in self.games:
            by_dir.setdefault(item[:2], []).append(item)
        dirs = sorted(by_dir)
        if wi is not None:
            dirs = dirs[wi.id :: wi.num_workers]
        rng = self._rng(self.stream, epoch)
        if self.shuffle:
            rng.shuffle(dirs)
        for ri, wd in dirs:
            games = list(by_dir[(ri, wd)])
            if self.shuffle:
                rng.shuffle(games)
            with WorkerReader(wd, self.outcomes[ri]) as reader:
                for _, _, seed, key, _ in games:
                    try:
                        game = reader.game(seed)
                    except (BadFrame, OversizeFrame) as e:
                        self.counts["frames_set_aside:" + frame_error(e)] += 1
                        continue
                    yield from self.game_examples(ri, game, key, rng)

    def __iter__(self) -> Iterator[dict]:
        epoch, self._epoch = self._epoch, self._epoch + 1
        return self._counted(self._examples(epoch))


def store_of(store: TrajectoryStore | MultiStore, g: int) -> TrajectoryStore:
    """The one store that holds game `g`: the store itself, or the member of a `MultiStore`."""
    return store._store_of[g] if isinstance(store, MultiStore) else store


def store_game(store: TrajectoryStore, g: int) -> GameTrajectory:
    """A stored game, its observations unparsed, with the checks `lookahead_join.WorkerReader.game`
    makes on a worker's frame: `OversizeFrame` past the size bound, `BadFrame` for a frame whose
    bytes run past the end of its file, that does not decode, or that is another game's. A frame
    of another schema raises as it is: the store, not the game, is wrong."""
    entry = store._by_game[g]
    path = store.root / entry["file"]
    if int(entry["off"]) + int(entry["clen"]) > path.stat().st_size:
        raise BadFrame(f"{store.root.name} game {g}: the frame is cut short")
    try:
        return store.game(g, lazy_obs=True)
    except OversizeFrame:
        raise
    except zstandard.ZstdError as e:
        raise BadFrame(f"{store.root.name} game {g}: the frame does not decode ({e})") from e
    except (ValueError, KeyError) as e:
        if "schema version" in str(e):
            raise
        raise BadFrame(f"{store.root.name} game {g}: the frame does not decode ({e})") from e


class AnchorWindows(_Windows):
    """The windows of the anchor stores, one shuffled game order across all of them. A store is
    (path, seat); the seat keeps one seat's windows; a path may name several stores of one seed
    stream (`open_store`'s comma form). A game of the held-out slice (`anchor_held_out`, by the
    store's name and the game's seed) is a development game whatever its matchup: it is left out of
    the train split, is in the dev split, and its examples carry `id_anchor_holdout`."""

    def __init__(self, stores: list[tuple[str, int | None]], embed_stem: str, abil_stem: str | None,
                 surface_tasks: str, folds: Folds | None = None, split: str = "all", seed: int = 0,
                 shuffle: bool = True, max_games: int | None = None, holdout: bool = True):
        if split not in ("train", "dev", "all"):
            raise ValueError(f"split {split!r} is not train, dev or all")
        if split != "all" and folds is None:
            raise ValueError("a split other than all needs the folds")
        self._setup(embed_stem, abil_stem, surface_tasks, seed, shuffle)
        self.stores, self.folds, self.split = [(str(p), s) for p, s in stores], folds, split
        self.names = [source_name(p) for p, _ in self.stores]
        self.seed_bases = [store_seed_base(p) for p, _ in self.stores]
        self.holdout = holdout
        # (store, game, matchup, seed, held out)
        games: list[tuple[int, int, tuple | None, int, bool]] = []
        for si, (path, _) in enumerate(self.stores):
            multi = open_store(path)
            for g in multi.game_indices():
                store = store_of(multi, g)
                r = store.outcomes.get(g) or {}
                if r.get("status") not in CRASH_FREE:
                    self.counts["games_crashed_or_no_outcome"] += 1
                    continue
                key, why = canonical_matchup(r.get("decks"))
                if why is not None:
                    self.counts["games_" + why] += 1
                    if split != "all":
                        continue
                gseed = int(store._by_game[g].get("seed", g))
                held = holdout and anchor_held_out(self.names[si], gseed)
                if held:
                    self.counts["games_anchor_holdout"] += 1
                if split == "train" and held:
                    continue
                if folds is not None and not held and not folds.keeps(key, split):
                    self.counts["games_other_fold"] += 1
                    continue
                games.append((si, g, key, gseed, held))
        if max_games is not None and len(games) > max_games:
            pick = list(range(len(games)))
            random.Random(derive_seed(seed, "max_games")).shuffle(pick)
            games = [games[k] for k in sorted(pick[:max_games])]
        self.games = games

    def _examples(self, epoch: int) -> Iterator[dict]:
        wi = get_worker_info()
        games = list(self.games if wi is None else self.games[wi.id :: wi.num_workers])
        if self.shuffle:
            self._rng("anchor", epoch).shuffle(games)
        handles: dict = {}
        for si, g, key, seed, held in games:
            path, seat = self.stores[si]
            if si not in handles:
                handles[si] = open_store(path)
            store = store_of(handles[si], g)
            try:
                traj = store_game(store, g)
            except (BadFrame, OversizeFrame) as e:
                self.counts["frames_set_aside:" + frame_error(e)] += 1
                continue
            hk = canonical_matchup([p.get("deck") for p in traj.header.get("players") or []])[0]
            if hk is not None and key is not None and hk != key:
                self.counts["games_matchup_disagrees"] += 1
                if self.split != "all":
                    continue
            played = teacher_seats(traj.header)
            if seat is None and len(played) < len(traj.header.get("players") or []):
                raise ValueError(f"{path} game {g} has a heuristic seat: name the teacher's seat (path:seat)")
            if seat is not None and seat not in played:
                raise ValueError(f"{path} game {g}: seat {seat} is the heuristic's, not the teacher's")
            for ex in store_game_windows(self.pw, traj, g, self.pw._outcome(store, g),
                                         None if seat is None else {seat}, self.counts):
                yield _identity(ex, "anchor", self.names[si], seed, g, key, self.folds, self.seed_bases[si], held)

    def __iter__(self) -> Iterator[dict]:
        epoch, self._epoch = self._epoch, self._epoch + 1
        return self._counted(self._examples(epoch))


# ------------------------------------------------------------------ batches


def collate_lookahead(batch: list[dict], split: str | None = None) -> dict[str, Any]:
    """`dataset.collate`, with the keys of the module docstring. `split`, when "train" or "dev",
    is checked against every example's fold. A tilted example whose S is not two or more real
    candidates with two finite values each raises."""
    out = collate(batch)
    b, c = out["cand_mask"].shape
    out["choice_on"] = torch.tensor([bool(x.get("choice_on", True)) for x in batch], dtype=torch.bool)
    out["tilt_on"] = torch.zeros(b, dtype=torch.bool)
    out["tilt_s"] = torch.zeros(b, c, dtype=torch.bool)
    out["tilt_v"] = torch.full((b, c, 2), float("nan"), dtype=torch.float64)
    out["tilt_void"] = torch.zeros(b, c, dtype=torch.bool)
    out["tilt_idvoid"] = torch.zeros(b, c, dtype=torch.bool)
    out["tilt_fired"] = torch.zeros(b, dtype=torch.bool)
    out["tilt_floor"] = torch.zeros(b, dtype=torch.bool)
    out["tilt_nat"] = torch.full((b,), -1, dtype=torch.int64)
    out["tilt_act"] = torch.full((b,), -1, dtype=torch.int64)
    out["tilt_tried"] = torch.full((b,), -1, dtype=torch.int64)
    out["matchup"] = torch.tensor([int(x.get("id_matchup", -1)) for x in batch], dtype=torch.int64)
    out["fold_dev"] = torch.tensor([bool(x.get("id_fold_dev", False)) for x in batch], dtype=torch.bool)
    out["stream"] = torch.tensor([int(x.get("id_stream", STREAMS["anchor"])) for x in batch], dtype=torch.int64)
    out["game"] = torch.tensor([int(x.get("id_game", -1)) for x in batch], dtype=torch.int64)
    out["seed_base"] = torch.tensor([int(x.get("id_seed_base", -1)) for x in batch], dtype=torch.int64)
    out["seed_index"] = torch.tensor([int(x.get("id_seed_index", -1)) for x in batch], dtype=torch.int64)
    out["seat"] = torch.tensor([int(x.get("meta_p", -1)) for x in batch], dtype=torch.int64)
    out["dec_seq"] = torch.tensor([int(x.get("meta_s", -1)) for x in batch], dtype=torch.int64)
    if split in ("train", "dev") and bool((out["fold_dev"] != (split == "dev")).any()):
        raise ValueError(f"a batch of the {split} split holds an example of the other fold")
    for i, x in enumerate(batch):
        if not x.get("tilt_on"):
            continue
        ci = x["tilt_s"].shape[0]
        out["tilt_on"][i] = True
        out["tilt_s"][i, :ci] = torch.as_tensor(x["tilt_s"])
        out["tilt_v"][i, :ci] = torch.as_tensor(x["tilt_v"])
        out["tilt_void"][i, :ci] = torch.as_tensor(x["tilt_why"]) == WHY.index("void")
        out["tilt_idvoid"][i, :ci] = torch.as_tensor(x["tilt_why"]) == WHY.index("identity_void")
        out["tilt_fired"][i] = bool(x["tilt_fired"])
        out["tilt_floor"][i] = bool(x["tilt_floor"])
        out["tilt_nat"][i] = int(x["tilt_nat"])
        out["tilt_act"][i] = int(x["tilt_act"])
        out["tilt_tried"][i] = int(x.get("tilt_tried", -1))
    out["anchor_holdout"] = torch.tensor([bool(x.get("id_anchor_holdout", False)) for x in batch], dtype=torch.bool)
    check_tilt(out)
    out["tilt_q"] = out["tilt_v"].mean(dim=-1).to(torch.float32)
    return out


def check_tilt(batch: dict) -> None:
    """The loader's invariant on a collated batch: S lies on real candidates, every member of S
    has two finite values and no other candidate has one, a tilted window has two or more members,
    an untilted one has none, and a void candidate is outside S. Raises ValueError otherwise."""
    s, v, on = batch["tilt_s"], batch["tilt_v"], batch["tilt_on"]
    finite = torch.isfinite(v).all(dim=-1)
    if bool((s & ~batch["cand_mask"].to(s.device)).any()):
        raise ValueError("a member of S is not a candidate of its window")
    if bool((s != finite).any()) or bool((torch.isfinite(v).any(dim=-1) != finite).any()):
        raise ValueError("the members of S and the candidates with two finite values differ")
    n = s.sum(dim=-1)
    if bool((on & (n < 2)).any()) or bool((~on & (n > 0)).any()):
        raise ValueError("tilt_on and the size of S disagree")
    for k in ("tilt_void", "tilt_idvoid"):
        if k in batch and bool((batch[k] & s).any()):
            raise ValueError(f"a candidate marked {k} is a member of S")


def attach_tilt(batch: dict, teacher_choice_logprobs: torch.Tensor, T: float) -> dict:
    """Fill `tilt_y` from the frozen teacher's scores over the batch's candidate axis ([B, C]) at
    temperature T, and return the batch.

    The scores are the teacher's log-probabilities, or its logits: a closed candidate (padding, or
    one the collated `cand_mask` leaves out) is first set to minus infinity, whatever it held (the
    pointer fills masked slots with -1e9, which is finite), and the rest are normalized in
    float64. So each tilted row of `tilt_y` sums to one, is exactly zero on closed candidates, and
    equals the teacher's probability outside S. The values are read from `tilt_v` and `tilt_s`,
    which the loader filled and `check_tilt` verifies here; a value that is not finite never
    enters. A window with `tilt_on` false keeps zeros. T must be positive. The arithmetic is
    float64 on the scores' device and the result is float32 there."""
    if not float(T) > 0.0:
        raise ValueError(f"the temperature must be positive, not {T!r}")
    check_tilt(batch)
    lp = teacher_choice_logprobs.detach().double()
    dev = lp.device
    open_ = batch["cand_mask"].to(dev)
    if lp.shape != open_.shape:
        raise ValueError(f"the teacher's scores are {tuple(lp.shape)}, the batch's candidates {tuple(open_.shape)}")
    lp = torch.log_softmax(lp.masked_fill(~open_, float("-inf")), dim=-1)
    s = batch["tilt_s"].to(dev)
    q = batch["tilt_v"].to(dev).mean(dim=-1)  # NaN outside S, where it is not read
    y = tilt_batch(lp, q, s, T)
    on = batch["tilt_on"].to(dev).unsqueeze(-1)
    batch["tilt_y"] = torch.where(on & open_, y, torch.zeros_like(y)).to(torch.float32)
    return batch


def _pack(batch: list[dict]) -> list[dict]:
    """A list of examples with tensors as arrays: a worker sends them by value, where tensors
    would each take a shared-memory handle."""
    return [{k: (v.numpy() if isinstance(v, torch.Tensor) else v) for k, v in ex.items()} for ex in batch]


def _unpack(batch: list[dict]) -> list[dict]:
    return [{k: (torch.from_numpy(v) if isinstance(v, np.ndarray) else v) for k, v in ex.items()} for ex in batch]


def split_counts(packed: list[dict]) -> tuple[list[dict], Counter]:
    """A loader's part batch as (its examples, the counts of the `COUNTS_KEY` records among them)."""
    counts: Counter = Counter()
    examples = []
    for ex in packed:
        if COUNTS_KEY in ex:
            counts.update(ex[COUNTS_KEY])
        else:
            examples.append(ex)
    return examples, counts


class LookaheadBatches:
    """The pilot's batches: exactly `counts` windows of each stream, collated together, without
    end. Each stream has its own loader, workers and shuffle buffers. A loader hands over every
    part batch its workers have; the parts are combined here, and what a pass leaves over is
    carried into the stream's next pass, so no window of a pass is dropped. A stream whose pass
    gives no window raises.

    `draws` counts the windows drawn a stream, `restarts` the passes begun again, `unique` the
    distinct windows drawn (for the streams named in `track_unique`; the tilted stream by
    default), and `stream_counts` what the datasets counted, the workers' passes included.
    `split`, when given, is checked on every batch (`collate_lookahead`)."""

    NAMES = ("tilt", "other", "anchor")

    def __init__(self, tilt: IterableDataset, other: IterableDataset, anchor: IterableDataset,
                 counts: tuple[int, int, int] = BATCH, workers: tuple[int, int, int] = (4, 4, 8),
                 buffer: tuple[int, int, int] = (8192, 8192, 16384), seed: int = 0, split: str | None = None,
                 track_unique: tuple[bool, bool, bool] = (True, False, False)):
        from anvil.training.scorer_distill import Shuffled

        self.counts, self.split = counts, split
        self.draws = [0, 0, 0]
        self.restarts = [0, 0, 0]
        self.unique: list[set | None] = [set() if t else None for t in track_unique]
        self.stream_counts = [Counter(), Counter(), Counter()]
        self.loaders: list[DataLoader | None] = []
        self._left: list[deque] = [deque(), deque(), deque()]
        self._seen = [0, 0, 0]  # the windows the stream's current pass has given
        for k, ds in enumerate((tilt, other, anchor)):
            if counts[k] <= 0:
                self.loaders.append(None)
                continue
            self.stream_counts[k].update(getattr(ds, "counts", {}))
            if hasattr(ds, "emit_counts"):
                setattr(ds, "emit_counts", True)
            # each stream's buffers draw from a seed of their own
            src = Shuffled(ds, buffer[k], derive_seed(seed, "buffer", self.NAMES[k])) if buffer[k] > 1 else ds
            self.loaders.append(DataLoader(src, batch_size=counts[k], collate_fn=_pack, drop_last=False,
                                           num_workers=workers[k], persistent_workers=workers[k] > 0))
        self._its: list = [None, None, None]

    @property
    def passes(self) -> list[int]:
        """The passes each stream has begun again (`restarts`)."""
        return self.restarts

    def stats(self) -> dict[str, Any]:
        return {
            "draws": list(self.draws), "restarts": list(self.restarts),
            "unique": [None if u is None else len(u) for u in self.unique],
            "left_over": [len(d) for d in self._left],
            "counts": [dict(c) for c in self.stream_counts],
        }

    def _take(self, k: int) -> list[dict]:
        left, need = self._left[k], self.counts[k]
        while len(left) < need:
            if self._its[k] is None:
                loader = self.loaders[k]
                assert loader is not None  # a stream of count zero is never taken from
                self._its[k] = iter(loader)
            try:
                part = next(self._its[k])
            except StopIteration:
                if self._seen[k] == 0:
                    raise RuntimeError(
                        f"the {self.NAMES[k]} stream gave no window in a whole pass: its games, its fold "
                        f"or its filters leave it empty (counts: {dict(self.stream_counts[k])})") from None
                self.restarts[k] += 1
                self._seen[k] = 0
                self._its[k] = None
                continue
            examples, counted = split_counts(part)
            self.stream_counts[k].update(counted)
            self._seen[k] += len(examples)
            left.extend(examples)
        out = [left.popleft() for _ in range(need)]
        self.draws[k] += need
        if self.unique[k] is not None:
            self.unique[k].update((int(ex["id_game"]), int(ex["meta_s"]), int(ex["meta_p"])) for ex in out)
        return _unpack(out)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        while True:
            parts: list[dict] = []
            for k, ld in enumerate(self.loaders):
                if ld is not None:
                    parts.extend(self._take(k))
            yield collate_lookahead(parts, self.split)


def lookahead_batches(runs: list[str], stores: list[tuple[str, int | None]], embed_stem: str,
                      abil_stem: str | None, surface_tasks: str, split: str = "train",
                      folds: Folds | None = None, seed: int = 0, counts: tuple[int, int, int] = BATCH,
                      workers: tuple[int, int, int] = (4, 4, 8), other_keep: float = OTHER_KEEP,
                      rule: str = "cross", join: str = "alloc", **kw) -> LookaheadBatches:
    """The three streams of a set of searched runs and anchor stores on one split, with the folds
    drawn from the runs when none are given. `surface_tasks` is the checkpoint's own (its
    config's value)."""
    folds = folds or Folds.of_runs(runs)
    tilt = SearchedWindows(runs, embed_stem, abil_stem, "tilt", surface_tasks, folds, split,
                           derive_seed(seed, "tilt"), rule=rule, join=join)
    other = SearchedWindows(runs, embed_stem, abil_stem, "other", surface_tasks, folds, split,
                            derive_seed(seed, "other"), other_keep=other_keep, rule=rule, join=join)
    anchor = AnchorWindows(stores, embed_stem, abil_stem, surface_tasks, folds, split, derive_seed(seed, "anchor"))
    return LookaheadBatches(tilt, other, anchor, counts, workers, seed=seed,
                            split=split if split in ("train", "dev") else None, **kw)


class DevPass:
    """The development fold's windows, each once, in a fixed order: the evaluator's population.

    Iterating gives one finite pass of collated batches (the module docstring's keys, `tilt_y`
    absent until `attach_tilt`): every window of the "dev" split of the tilted stream, then of the
    other stream, then of the anchor stream (the development matchups' games and the held-out
    slice's, `anchor_holdout`). Nothing is shuffled and the other stream is not
    thinned (`other_keep` 1). Within a stream the games are in their listing order (a run's worker
    directories by name and each directory's seeds in frame order; a store's games by index), a
    game's windows in decision order, and a batch holds `batch` windows of one stream (the last of
    a stream may hold fewer). Each batch is checked to be of the development fold. A window met
    twice in a pass raises. With `workers` 0 the order is the listing order; with workers each
    reads its share of the directories or games and the loader takes their batches in turn, so
    the same arguments give the same batches on every pass, and every window once whatever the
    count. After a pass, `windows` holds each stream's count of windows and `counts` what each
    stream's dataset counted (the games and windows it left out)."""

    NAMES = ("tilt", "other", "anchor")

    def __init__(self, runs: list[str], stores: list[tuple[str, int | None]], embed_stem: str,
                 abil_stem: str | None, surface_tasks: str, folds: Folds | None = None, batch: int = 256,
                 workers: tuple[int, int, int] = (4, 4, 4), rule: str = "cross", join: str = "alloc"):
        if batch <= 0:
            raise ValueError(f"a batch of {batch} windows")
        self.folds = folds or Folds.of_runs(runs)
        self.batch, self.workers = int(batch), tuple(workers)
        self.datasets = (
            SearchedWindows(runs, embed_stem, abil_stem, "tilt", surface_tasks, self.folds, "dev", shuffle=False,
                            rule=rule, join=join),
            SearchedWindows(runs, embed_stem, abil_stem, "other", surface_tasks, self.folds, "dev", shuffle=False,
                            other_keep=1.0, rule=rule, join=join),
            AnchorWindows(stores, embed_stem, abil_stem, surface_tasks, self.folds, "dev", shuffle=False),
        )
        for ds in self.datasets:
            ds.emit_counts = True
        self.windows = [0, 0, 0]
        self.counts = [Counter(ds.counts) for ds in self.datasets]

    def membership(self) -> dict[str, Any]:
        """The development fold's membership, each part with the sha256 of its JSON: the matchups of
        the fold (`sha256`, the fold's own hash), the searched games of the fold (run name, seed),
        the anchor stores' games of the fold's matchups and the held-out slice's games (store name,
        seed). It is read from the games the datasets listed, before any pass."""

        def h(x: Any) -> str:
            return hashlib.sha256(json.dumps(x, separators=(",", ":")).encode()).hexdigest()

        dev = sorted([a, b] for a, b in self.folds.dev)
        tilt = self.datasets[0]
        assert isinstance(tilt, SearchedWindows)
        anchor = self.datasets[2]
        assert isinstance(anchor, AnchorWindows)
        searched = sorted([tilt.names[ri], int(seed)] for ri, _, seed, _, _ in tilt.games)
        held = sorted([anchor.names[si], int(seed)] for si, _, _, seed, h_ in anchor.games if h_)
        by_matchup = sorted([anchor.names[si], int(seed)] for si, _, _, seed, h_ in anchor.games if not h_)
        return {"fraction": DEV_FRACTION, "salt": FOLD_SALT, "n_matchups": self.folds.n_matchups,
                "dev_matchups": dev, "sha256": h(dev),
                "searched_games": len(searched), "searched_games_sha256": h(searched),
                "anchor_stores": [[p, s] for p, s in anchor.stores],
                "anchor_dev_games": len(by_matchup), "anchor_dev_games_sha256": h(by_matchup),
                "anchor_holdout": {"every": ANCHOR_HOLDOUT_EVERY, "salt": ANCHOR_HOLDOUT_SALT, "games": len(held),
                                   "sha256": h(held)}}

    def __iter__(self) -> Iterator[dict[str, Any]]:
        self.windows = [0, 0, 0]
        self.counts = [Counter(ds.counts) for ds in self.datasets]
        seen: set = set()
        for k, ds in enumerate(self.datasets):
            loader = DataLoader(ds, batch_size=self.batch, collate_fn=_pack, num_workers=self.workers[k])
            left: list[dict] = []
            for part in loader:
                examples, counted = split_counts(part)
                self.counts[k].update(counted)
                left.extend(examples)
                while len(left) >= self.batch:
                    yield self._batch(k, left[: self.batch], seen)
                    del left[: self.batch]
            if left:
                yield self._batch(k, left, seen)

    def _batch(self, k: int, packed: list[dict], seen: set) -> dict[str, Any]:
        for ex in packed:
            key = (k, int(ex["id_game"]), int(ex["meta_s"]), int(ex["meta_p"]))
            if key in seen:
                raise RuntimeError(f"the development pass met a window of the {self.NAMES[k]} stream twice "
                                   f"(game {key[1]}, decision {key[2]})")
            seen.add(key)
        self.windows[k] += len(packed)
        return collate_lookahead(_unpack(packed), "dev")


def _store_list(stores) -> list[tuple[str, int | None]]:
    """Anchor stores as (path, seat) from a list of pairs, of "path" or "path:seat" strings, or a
    comma list of them."""
    if isinstance(stores, str):
        stores = [s for s in stores.split(",") if s]
    out: list[tuple[str, int | None]] = []
    for s in stores:
        if isinstance(s, (list, tuple)):
            out.append((str(s[0]), None if s[1] is None else int(s[1])))
        else:
            path, sep, seat = str(s).rpartition(":")
            out.append((path, int(seat)) if sep and seat.isdigit() else (str(s), None))
    return out


def anchor_store_list(stores=None, anchor_root: str | None = None) -> list[tuple[str, int | None]]:
    """The anchor stores the factory reads: `stores` (a list or comma list of "path" or
    "path:seat") or the scorer pilot's 32 under `anchor_root` (`default_anchor_stores`)."""
    if stores is not None:
        return _store_list(stores)
    if anchor_root is not None:
        return default_anchor_stores(anchor_root)
    raise ValueError("name the anchor stores (stores) or their directory (anchor_root)")


def batches(split: str, cfg: dict, abilities: str | None, batch: int = sum(BATCH), seed: int = 0, *,
            runs, stores=None, anchor_root: str | None = None, counts: tuple[int, int, int] | None = None,
            workers: tuple[int, int, int] | None = None, rule: str = "cross", join: str = "alloc",
            other_keep: float = OTHER_KEEP, **kw):
    """The trainer's loader factory (`lookahead_distill --loader anvil.training.lookahead_data:batches`).

    split "train": `LookaheadBatches` without end over the training fold, `counts` windows of each
    stream a batch (64, 64 and 128 by default; their sum must be `batch`). split "dev": `DevPass`,
    one finite pass over every window of the development fold, in batches of `batch`. cfg is the
    teacher checkpoint's config: its `embed` and its `surface_tasks` (which must be there) build
    the windows. runs: the searched run directories (a list, or a comma list). The anchor stores
    are `stores` (a list or comma list of "path" or "path:seat") or the scorer pilot's 32 under
    `anchor_root` (`default_anchor_stores`). The folds are drawn from the runs' matchups."""
    if "surface_tasks" not in cfg or "embed" not in cfg:
        raise ValueError("the checkpoint's config must carry `embed` and `surface_tasks`")
    run_list = [r for r in runs.split(",") if r] if isinstance(runs, str) else [str(r) for r in runs]
    if not run_list:
        raise ValueError("name the searched runs")
    store_list = anchor_store_list(stores, anchor_root)
    embed, surface = cfg["embed"], cfg["surface_tasks"] or ""
    folds = Folds.of_runs(run_list)
    if split == "dev":
        return DevPass(run_list, store_list, embed, abilities, surface, folds, batch,
                       _three(workers, (4, 4, 4), "workers"), rule, join)
    if split != "train":
        raise ValueError(f"split {split!r} is not train or dev")
    n = _three(counts, BATCH, "counts")
    if sum(n) != batch:
        raise ValueError(f"the three streams' counts {n} do not make a batch of {batch}")
    return lookahead_batches(run_list, store_list, embed, abilities, surface, "train", folds, seed, n,
                             _three(workers, (4, 4, 8), "workers"), other_keep, rule, join, **kw)


def _three(x, default: tuple[int, int, int], what: str) -> tuple[int, int, int]:
    """Three integers, one a stream, from a sequence of three (a list from a CLI's JSON included)."""
    if not x:
        return default
    v = [int(a) for a in x]
    if len(v) != 3:
        raise ValueError(f"{what} {x!r} is not one number for each of the three streams")
    return v[0], v[1], v[2]
