"""The lookahead pilot's reader and join (docs/design/v2-lookahead-pilot.md, build item 2).

A searched run leaves, in each `workers/inv-*` directory, the games' observation frames (`obs.zst`
with `obs.idx.jsonl`), the search directive's rows (`labels.jsonl`: an `ev: search` row for a
searched window and an `ev: alloc` row for a window the allocation skipped), the census
(`census.jsonl`: every controller callback, with a `searchAlloc` event for every allocation
decision) and the outcomes (`games.jsonl`). `run_games` lists a run's games once, and a
`WorkerReader` reads them one game at a time, by byte range and line by line; no file is held
whole. No ingest into `data/trajectories` is needed.

One attempt of a game. A game a worker played again (a chunk issued again after a crash) can have
frames in two directories, and rows and census records of an attempt that left no frame. A run's
game is its first complete frame in directory order (the rule of `trajectories.ingest`); the other
frames are counted and never read. Within the directory that holds it, the census blocks and the
row attempts of the seed (a block opens at a `start` record; an attempt of rows ends where a
(seat, sw) repeats) are paired with the frames by ordinal: the census blocks one for one, or the
blocks closed by an `end` record where an attempt died without a frame; the row attempts one for
one with the frames or with the census blocks. A game whose attempts cannot be paired that way has
every row set aside (`attempts_unpaired`). A frame over the store's size bound, cut short, or that
does not decode raises `OversizeFrame` or `BadFrame`, which the loader counts.

The join gives each searched row the decision record of the window it searched. A window's
identity is its place in the allocation sequence:

- The fork counts candidate windows in `sw` and writes one `searchAlloc` census event for each, the
  skipped ones included, so at a search rate of 1 the row with `sw` = k belongs to the k-th
  `searchAlloc` event of the game's mainline (census records of search copies carry `copy: true`
  and are left out). Every event must have its row, an `ev: alloc` row for a skip and an
  `ev: search` row otherwise, with the event's seat, turn, phase and option count; a game with an
  event that has no row, or with a skip row that differs from its event, is set aside whole.
- The window's natural ask is the seat's next mainline priority call after that event. The census
  writes one `by: bridge` record for every priority ask the seat's observation frame holds (the
  forced single-option ask included, whose frame record is tagged `by: search`), so the n-th such
  census record of a seat is the seat's n-th priority decision of the frame. A game on which the
  two sequences differ in length, or in any pair's turn, phase, option count, pick (the census
  record's `pick` against the frame's return; a vetoed attempt has no return) or retry mark, is
  set aside whole. The census stops at a byte cap a game (16 MiB by default,
  `anvil.census.rawcap`): a capped census pairs as a prefix that passes the same checks, and the
  rows past the cap are set aside as `census_capped`.
- The decision found that way is checked against the row: turn, phase, option count, the search's
  candidate rule on the observation, the option list (by identity when the row's options carry
  `e`, else by display label in order, each label equal to the option's 60-character rendering),
  the natural pick against the frame's return, and a forced play against the forced ask's frame.

`search_join.match_rows` (the matcher the loop uses, which walks forward to the first decision that
fits and does not read the allocation's skips) runs beside it as an independent comparison. A row
without option identity is kept only when both name the same decision; every other such row is set
aside under a counted reason. On a row with identity whose searched options the identity check
placed at their indices of the decision, the allocation join stands: a matcher that names another
decision, or none, is counted (`identity_kept_old_differs`, `identity_kept_old_unmatched`) and the
row is kept. A row with pass alone places no option, so it keeps the cross-check as a gate. (On
the fork's 80-game smoke of 12-13 the matcher named an earlier, skipped window on 11 of 1,636
rows, and the allocation's decision held the row's natural pick on all 11; 3 of them have pass
alone.) Two rows
of a game with one `sw`, and two kept rows on one decision, are set aside too.

Option identity. A search before the fork's option-identity change (registry O-085) names an option
by its display string cut to 60 characters, and a copy forces the first option of the live list
that prints that way. After it a row carries the fields named in `Fields`, and the copy forces the
indexed option. `has_identity` tells the two forms apart by the presence of `scan_mis` on the row
or of the host field on its options; no flag selects them. An identity row is checked on all it carries
(`identity_map`, `_picks`): its options are distinct, each `oi` is in range, is used once and
names an option of the natural ask with the row option's host, key and label; `scan_mis` is zero;
the natural pick is the option `nat_o` names, with `nat_e` and `nat_k`; a forced play's `act_e`
and `act_k` are the forced ask's own option, and `act_e` is there. A modal ability with modes
chained onto it is named by its own text and key: its label (and `nat`, `act`) fits a decision
entry or a return whose rendering is that text, a space and the chain's (`label_fits`), and its
key matches the key as written (`ak`, `nat_k`, `act_k`) or the unchained one beside it (`ak_u`,
`nat_k_u`, `act_k_u`; `Fields.keys`), except that with `scan_mis` 0 an option's `ak` must be the
decision entry's own. Where host, key and label fit several options of the
natural ask and nothing on the row tells them apart, the pick is left unidentified at the option
(`nat_among`, `act_among` list the options it is among) and no first hit is taken. A row the fork
marks so itself (`by: nat_ambiguous`, `nat_amb`) must name no option and fit two or more of the
ask's; the loader then places the pick at a candidate only where all those options share one. A
pass is candidate 0 (`nat` is "pass" and `nat_o` absent).

Veto retries. A priority attempt the engine refuses is asked again with the refused option removed.
The census marks the second ask `reask`; the observation frame does not, so `veto_retries` applies
the rule Neon verified against the census (docs/ops/neon-lookahead-plan2-review-2026-12-13.md,
finding 6): the seat's next `by: bridge` priority decision at the same turn and phase, with one
option fewer, after an attempt whose return is null, on an identical observation.
"""
from __future__ import annotations

import dataclasses
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

import zstandard

from anvil.store.trajectories import MAX_FRAME_BYTES, LazyObs, OversizeFrame, decode_frame, obs_of
from anvil.training.search_join import (
    FORCED_BY,
    PRIORITY,
    SEARCH_PHASES,
    candidate_window,
    match_rows,
)

LABEL_CUT = 60  # Census.str: the display string a search names an option by
_SEAT = re.compile(r"\((\d+)\)")  # "Anvil(2)-dc-864160" -> registered seat 1
_SEED = re.compile(rb'"seed":(-?\d+)')
CRASH_FREE = ("won", "draw")  # an outcome status of a game that ran to its end


class Fields:
    """The names the fork's option-identity change writes on a search row (the fork's
    `SearchDirective.Pending.complete` and `AnvilRun.SearchMonitor`). They are read through this
    class alone, so a renamed field is changed here."""

    HOST = "e"  # an option's host card id, as the decision's option entry writes it
    KEY = "ak"  # an option's ability key as its decision entry writes it; absent for a hostless ability
    # A modal ability with modes chained onto it is named by its own text and key, the chain left
    # out: its label (and `nat`, `act`) is the unchained text, and where the unchained key differs
    # from the key as written, it stands beside it in these fields (the fork's OptionId.ak / .dk).
    KEY_UNCHAINED = "ak_u"
    NAT_KEY_UNCHAINED = "nat_k_u"
    ACT_KEY_UNCHAINED = "act_k_u"
    SCAN_INDEX = "oi"  # an option's index in the window's unfiltered option scan
    HOSTLESS = -1  # the host a row writes for a hostless ability (a decision entry writes none)
    NAT_HOST = "nat_e"  # the natural pick's host; absent on a pass
    NAT_KEY = "nat_k"
    NAT_OPTION = "nat_o"  # the natural pick's index among the row's options; absent when it is none of them
    NAT_AMBIGUOUS = "nat_amb"  # how many options the natural pick was not told apart from
    SCAN_MISMATCH = "scan_mis"  # positions at which the natural ask's list differs from the scan; null = not compared
    ACT_HOST = "act_e"  # the host of the ability the mainline played for the sampled option
    ACT_KEY = "act_k"
    BY = "by"  # the acting rule's verdict (a row field the label form carries too)
    BY_AMBIGUOUS = "nat_ambiguous"  # the verdict where the natural pick fits several options and is placed in none
    VOID_REASON = "vr"  # an option's roll-0 void reason
    VOID_REASONS = "vr_r"  # an option's void reason a roll, written when a later roll voided with one
    IDENTITY_VOIDS = ("id_unresolved", "no_option")  # a copy on which the indexed option was not offered

    @classmethod
    def void_reasons(cls, opt: dict, rolls: int | None = None) -> list[str | None]:
        """An option's void reason for each roll (None where the roll did not void with one).
        `rolls` is the row's roll count; without it, the option's own count of kinds or values."""
        n = int(rolls or len(opt.get("kind") or []) or len(opt.get("v") or []) or 1)
        if cls.VOID_REASONS in opt:
            got = list(opt[cls.VOID_REASONS] or [])
            return (got + [None] * n)[: max(n, len(got))]
        return [opt.get(cls.VOID_REASON)] + [None] * (n - 1)

    @classmethod
    def keys(cls, rec: dict, key: str, unchained: str) -> tuple[str | None, ...]:
        """The keys a row names an ability by: the key as written, and its unchained key where
        the row writes one."""
        k = rec.get(key) or None
        u = rec.get(unchained) or None
        return (k,) if u is None or u == k else (k, u)


class BadFrame(ValueError):
    """A game whose frame is cut short, does not decode, or is another game's."""


@dataclasses.dataclass
class WorkerGame:
    """One game of a run, as its worker wrote it."""

    run: str  # the run directory's name
    worker: str  # the worker directory's name
    seed: int  # the game's seed: its identity within a seed base
    index: int | None  # the game's index in the run's seed stream (the outcome record's `i`)
    header: dict[str, Any]
    decisions: list[dict[str, Any]]  # decode_frame's decisions, observations unparsed (`obs_of`)
    end: dict[str, Any] | None
    entry: dict[str, Any]  # the obs.idx.jsonl entry
    outcome: dict[str, Any] | None  # the games.jsonl record (status, winner, decks)
    rows: list[dict[str, Any]]  # `ev: search` and `ev: alloc` rows in `sw` order; `sub` cut to its length
    census: list[dict[str, Any]] | None  # mainline searchAlloc events and bridged priority calls, in order
    census_capped: bool = False  # the census hit its per-game byte cap and stops before the game does
    attempts: tuple[int, int, int] = (1, 1, 1)  # the seed's frames, row attempts and census blocks in the directory
    unpaired: bool = False  # the rows or the census of the frame's attempt could not be told from another's

    @property
    def header_decks(self) -> tuple[str, str] | None:
        pl = self.header.get("players") or []
        return (str(pl[0].get("deck")), str(pl[1].get("deck"))) if len(pl) == 2 else None

    @property
    def decks(self) -> tuple[str, str] | None:
        d = (self.outcome or {}).get("decks")
        if d and len(d) == 2:
            return str(d[0]), str(d[1])
        return self.header_decks

    @property
    def crashed(self) -> bool:
        """True unless the outcome record says the game ran to its end."""
        return (self.outcome or {}).get("status") not in CRASH_FREE

    def winner_seat(self) -> int | None:
        r = self.outcome
        if not r or r.get("status") != "won" or not r.get("winner"):
            return None
        m = _SEAT.search(r["winner"])
        return int(m.group(1)) - 1 if m else None


def worker_dirs(run_dir: str | Path) -> list[Path]:
    """A run's worker directories that hold an observation index, in name order."""
    return sorted(d for d in (Path(run_dir) / "workers").glob("inv-*") if (d / "obs.idx.jsonl").exists())


def frame_index(worker_dir: str | Path) -> dict[int, list[dict]]:
    """A worker directory's frames by seed, in file order; each entry is marked `complete` when
    its bytes lie inside `obs.zst`."""
    wd = Path(worker_dir)
    obs = wd / "obs.zst"
    size = obs.stat().st_size if obs.exists() else 0
    out: dict[int, list[dict]] = {}
    with open(wd / "obs.idx.jsonl") as fh:
        for line in fh:
            if line.strip():
                e = json.loads(line)
                e["complete"] = int(e["off"]) + int(e["clen"]) <= size
                out.setdefault(int(e["seed"]), []).append(e)
    return out


def run_games(run_dir: str | Path, workers: list[str] | None = None) -> tuple[list[tuple[str, int]], Counter]:
    """A run's games, each once: (worker directory, seed) for the first directory, in name order,
    that holds a complete frame of the seed (the rule of `trajectories.ingest`). The counts:
    `games`, `frames_reissued` (later frames of a seed, in the same directory or another) and
    `frames_incomplete` (index entries whose bytes run past the end of the file)."""
    counts: Counter = Counter()
    seen: set[int] = set()
    out: list[tuple[str, int]] = []
    for wd in worker_dirs(run_dir):
        if workers is not None and wd.name not in workers:
            continue
        for seed, entries in frame_index(wd).items():
            n = sum(1 for e in entries if e["complete"])
            counts["frames_incomplete"] += len(entries) - n
            if n == 0:
                continue
            if seed in seen:
                counts["frames_reissued"] += n
                continue
            seen.add(seed)
            counts["frames_reissued"] += n - 1
            out.append((str(wd), seed))
    counts["games"] = len(out)
    return out, counts


def _label_spans(path: Path) -> dict[int, list[tuple[int, int]]]:
    """Byte ranges of a labels file's `search` and `alloc` rows by seed, in file order, read as a
    stream."""
    spans: dict[int, list[tuple[int, int]]] = {}
    off = 0
    with open(path, "rb") as fh:
        for line in fh:
            n = len(line)
            if line.startswith(b'{"ev":"search"') or line.startswith(b'{"ev":"alloc"'):
                m = _SEED.search(line, 0, 200)
                if m:
                    s = spans.setdefault(int(m.group(1)), [])
                    if s and s[-1][1] == off:
                        s[-1] = (s[-1][0], off + n)
                    else:
                        s.append((off, off + n))
            off += n
    return spans


def _census_blocks(path: Path) -> dict[int, list[tuple[int, int, bool]]]:
    """Byte ranges of a census file's game blocks by seed, in file order: (start, end, closed). A
    block opens at a `start` record and takes every line to the game's `end` record (closed) or to
    the next `start` (an attempt that died)."""
    blocks: dict[int, list[list[Any]]] = {}  # [start, end, closed], closed in place
    cur: list[Any] | None = None
    off = 0
    with open(path, "rb") as fh:
        for line in fh:
            n = len(line)
            if line.startswith(b'{"ev":"start"'):
                m = _SEED.search(line)
                cur = [off, off + n, False] if m else None
                if m and cur is not None:
                    blocks.setdefault(int(m.group(1)), []).append(cur)
            elif cur is not None:
                cur[1] = off + n
                if line.startswith(b'{"ev":"end"'):
                    cur[2] = True
                    cur = None
            off += n
    return {seed: [(a, b, closed) for a, b, closed in bs] for seed, bs in blocks.items()}


def _lines(fh, a: int, b: int) -> Iterator[bytes]:
    """The lines of a byte range, one at a time."""
    fh.seek(a)
    pos = a
    while pos < b:
        line = fh.readline()
        if not line:
            return
        pos += len(line)
        yield line


def _read_attempts(fh, spans: list[tuple[int, int]]) -> list[list[dict]]:
    """A seed's `search` and `alloc` rows as the attempts that wrote them, in file order: an
    attempt ends where a (seat, sw) it already holds comes again. Each attempt is in `sw` order."""
    attempts: list[list[dict]] = []
    seen: set[tuple[int, int]] = set()
    for a, b in spans:
        for line in _lines(fh, a, b):
            r = json.loads(line)
            if r.get("ev") not in ("search", "alloc"):
                continue
            if "sub" in r:
                # the second stage's rows hold whole decision frames; the pilot reads none of them
                r["sub"] = len(r["sub"])
            key = (int(r.get("seat", 0)), int(r.get("sw", 0)), )
            if not attempts or key in seen:
                attempts.append([])
                seen = set()
            seen.add(key)
            attempts[-1].append(r)
    for rows in attempts:
        rows.sort(key=lambda r: (int(r.get("sw", 0)), int(r.get("seat", 0))))
    return attempts


def _read_census(fh, a: int, b: int) -> tuple[list[dict], bool]:
    """A game's mainline searchAlloc events and bridged priority calls, in census order, and
    whether the census was cut at its byte cap (the fork's `census_cap` marker: every later record
    of the game is dropped). The block is read line by line."""
    out: list[dict] = []
    capped = False
    for line in _lines(fh, a, b):
        if line.startswith(b'{"ev":"census_cap"'):
            capped = True
            continue
        if b'"copy":true' in line:
            continue
        if b'"m":"searchAlloc"' not in line and b'"m":"chooseSpellAbilityToPlay"' not in line:
            continue
        r = json.loads(line)
        if r.get("copy"):
            continue
        if r.get("m") == "searchAlloc" or (r.get("m") == PRIORITY and r.get("by") is not None):
            out.append(r)
    return out, capped


def _outcomes(path: Path) -> dict[int, dict]:
    """Outcome records by seed, read line by line; the last record of a seed stands."""
    out: dict[int, dict] = {}
    if not path.exists():
        return out
    with open(path) as fh:
        for line in fh:
            try:
                r = json.loads(line)
                out[int(r["seed"])] = r
            except (ValueError, KeyError):
                continue
    return out


class WorkerReader:
    """One worker directory, read a game at a time. Opening it indexes the byte ranges of each
    game's rows and census records (one streamed pass over each file); `game` then reads those
    ranges and the game's frame."""

    def __init__(self, worker_dir: str | Path, outcomes: dict[int, dict] | None = None):
        self.dir = Path(worker_dir)
        self.run = self.dir.parent.parent.name
        self.outcomes = outcomes or {}
        self.own_outcomes = _outcomes(self.dir / "games.jsonl")
        self.entries = frame_index(self.dir)
        labels = self.dir / "labels.jsonl"
        census = self.dir / "census.jsonl"
        self._label_spans = _label_spans(labels) if labels.exists() else {}
        self._census_blocks = _census_blocks(census) if census.exists() else None
        self._obs = open(self.dir / "obs.zst", "rb")
        self._labels = open(labels, "rb") if self._label_spans else None
        self._census = open(census, "rb") if self._census_blocks is not None else None

    def seeds(self) -> list[int]:
        """The seeds that have a complete frame here, in frame order."""
        return [s for s, es in self.entries.items() if any(e["complete"] for e in es)]

    def outcome(self, seed: int) -> dict | None:
        """The outcome of the seed's attempt read here: this directory's own record first (a seed
        issued again after a crash has a record in each directory it ran in, and the run's file
        keeps the last), then the run's."""
        return self.own_outcomes.get(seed) or self.outcomes.get(seed)

    def game(self, seed: int, lazy_obs: bool = True) -> WorkerGame:
        """The seed's game: its first complete frame, with the rows and the census of that
        attempt (the module docstring's pairing). Raises `OversizeFrame` or `BadFrame`."""
        entries = self.entries.get(seed) or []
        at = next((k for k, e in enumerate(entries) if e["complete"]), None)
        if at is None:
            raise BadFrame(f"{self.dir.name} seed {seed}: no frame lies inside obs.zst")
        entry = entries[at]
        if int(entry.get("rlen", 0)) > MAX_FRAME_BYTES:
            raise OversizeFrame(f"{self.dir.name} seed {seed}: the frame is {entry['rlen']} bytes decoded, "
                                f"over the reader's {MAX_FRAME_BYTES}-byte bound")
        self._obs.seek(entry["off"])
        data = self._obs.read(entry["clen"])
        if len(data) != int(entry["clen"]):
            raise BadFrame(f"{self.dir.name} seed {seed}: the frame is cut short")
        try:
            header, decisions, end, _marks = decode_frame(data, lazy_obs=lazy_obs)
        except OversizeFrame:
            raise
        except (zstandard.ZstdError, ValueError, KeyError) as e:
            raise BadFrame(f"{self.dir.name} seed {seed}: the frame does not decode ({e})") from e
        if header.get("seed") is not None and int(header["seed"]) != int(seed):
            raise BadFrame(f"{self.dir.name}: the index says seed {seed}, the frame says {header['seed']}")
        outcome = self.outcome(seed)

        # the census block and the row attempt of the frame's attempt
        unpaired = False
        blocks = self._census_blocks.get(seed, []) if self._census_blocks is not None else []
        block_at: int | None = None
        if blocks:
            closed = [k for k, b in enumerate(blocks) if b[2]]
            if len(blocks) == len(entries):
                block_at = at
            elif len(closed) == len(entries):
                block_at = closed[at]
            else:
                unpaired = True
        attempts = _read_attempts(self._labels, self._label_spans.get(seed, [])) if self._labels else []
        rows: list[dict] = []
        if attempts:
            if len(attempts) == len(entries):
                rows = attempts[at]
            elif block_at is not None and len(attempts) == len(blocks):
                rows = attempts[block_at]
            else:
                unpaired, rows = True, attempts[-1]
        census, capped = None, False
        if self._census is not None and block_at is not None:
            census, capped = _read_census(self._census, blocks[block_at][0], blocks[block_at][1])
        return WorkerGame(self.run, self.dir.name, seed, (outcome or {}).get("i"), header, decisions, end,
                          entry, outcome, rows, census, capped, (len(entries), len(attempts), len(blocks)),
                          unpaired)

    def close(self) -> None:
        for f in (self._obs, self._labels, self._census):
            if f is not None:
                f.close()

    def __enter__(self) -> "WorkerReader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def run_outcomes(run_dir: str | Path) -> dict[int, dict]:
    """A run's outcome records by seed, read line by line from its games.jsonl."""
    return _outcomes(Path(run_dir) / "games.jsonl")


def iter_run_games(run_dir: str | Path, workers: list[str] | None = None, lazy_obs: bool = True,
                   seeds: set[int] | None = None, skipped: Counter | None = None) -> Iterator[WorkerGame]:
    """Every game of a run (`run_games`), one at a time, a worker directory after another.
    `seeds` keeps those games only; the others are not decoded. A frame that cannot be read is
    counted in `skipped` when one is given, and raises otherwise."""
    outcomes = run_outcomes(run_dir)
    by_dir: dict[str, list[int]] = {}
    for wd, seed in run_games(run_dir, workers)[0]:
        if seeds is None or seed in seeds:
            by_dir.setdefault(wd, []).append(seed)
    for wd, wanted in by_dir.items():
        with WorkerReader(wd, outcomes) as reader:
            for seed in wanted:
                try:
                    yield reader.game(seed, lazy_obs)
                except (BadFrame, OversizeFrame) as e:
                    if skipped is None:
                        raise
                    skipped["frames_set_aside:" + frame_error(e)] += 1


def frame_error(e: Exception) -> str:
    """The counted name of a frame that could not be read."""
    if isinstance(e, OversizeFrame):
        return "oversize"
    return "cut_short" if "cut short" in str(e) or "no frame lies" in str(e) else "corrupt"


# ------------------------------------------------------------------ the decisions of a game


def _same_obs(a: dict, b: dict) -> bool:
    """Two decisions carry one observation. Two unparsed observations are compared on the frame's
    own bytes; when either has been parsed, both are compared as parsed."""
    oa, ob = a.get("obs"), b.get("obs")
    if isinstance(oa, LazyObs) and isinstance(ob, LazyObs):
        return oa.raw == ob.raw
    if oa is None or ob is None:
        return oa is None and ob is None
    pa = json.loads(oa.raw) if isinstance(oa, LazyObs) else oa
    pb = json.loads(ob.raw) if isinstance(ob, LazyObs) else ob
    return pa == pb


def veto_retries(decs: list[dict]) -> set[int]:
    """The indices of the decisions that ask a vetoed priority attempt again (the module
    docstring's rule)."""
    out: set[int] = set()
    prev: dict[int, int] = {}
    for i, d in enumerate(decs):
        if d.get("m") != PRIORITY:
            continue
        p = d.get("p")
        seat = -1 if p is None else int(p)
        j = prev.get(seat)
        prev[seat] = i
        if j is None or d.get("by") != "bridge":
            continue
        q = decs[j]
        if (
            q.get("by") == "bridge"
            and q.get("ret") is None
            and q.get("t") == d.get("t")
            and q.get("ph") == d.get("ph")
            and len(d.get("opts") or []) == len(q.get("opts") or []) - 1
            and _same_obs(q, d)
        ):
            out.add(i)
    return out


def forced_asks(decs: list[dict]) -> set[int]:
    """The indices of the search's forced single-option asks."""
    return {i for i, d in enumerate(decs) if d.get("m") == PRIORITY and d.get("by") == FORCED_BY}


def option_label(opt: dict) -> str:
    """The display string a search names a decision's option by."""
    return str(opt.get("sa") or "")[:LABEL_CUT]


def _host(e: Any) -> int | None:
    """A host id as either record writes it: None for a hostless ability."""
    return None if e is None or int(e) == Fields.HOSTLESS else int(e)


def label_fits(opt: dict, label: Any) -> bool:
    """A decision's option entry (or a return's) prints as an identity row's label: its
    60-character rendering is the label, or, for a modal ability with modes chained onto it (whose
    label is its own text without the chain), its whole rendering begins with the label and a
    space, before the cut."""
    lab = str(label or "")[:LABEL_CUT]
    sa = str(opt.get("sa") or "")
    return sa[:LABEL_CUT] == lab or (len(lab) < LABEL_CUT and sa.startswith(lab + " "))


def same_option(opt: dict, host: Any, key: Any, label: Any) -> bool:
    """A decision's option entry (or a return's) has this host, ability key and label, the three
    an identity row names an ability by. `key` is one key or a tuple of keys any of which may
    match (the key as written and the unchained key, `Fields.keys`); the label fits by
    `label_fits`."""
    keys = key if isinstance(key, tuple) else (key,)
    return (_host(opt.get("e")) == _host(host) and (opt.get("ak") or None) in {k or None for k in keys}
            and label_fits(opt, label))


def has_identity(row: dict) -> bool:
    """True when the row carries the option identity of the fork's O-085 change: its scan
    comparison (`scan_mis`, written on every identity row, a row with pass alone included), or a
    host on an option above pass."""
    return Fields.SCAN_MISMATCH in row or any(
        Fields.HOST in o for o in row.get("opts") or [] if int(o.get("o", 0)) != 0)


def identity_map(row: dict, dec: dict) -> tuple[dict[int, int] | None, str | None]:
    """Row option index -> the decision's option index for an identity row, with every check the
    row allows; (None, reason) when one fails:

    identity_incomplete      the row has no `scan_mis`, or an option lacks its host or its `oi`
    identity_scan_mismatch   `scan_mis` is not zero: `oi` indexes a scan the natural ask did not list
    identity_option_repeated two of the row's options carry one `o`
    identity_oi_out_of_range an `oi` is not an index of the decision's options
    identity_oi_repeated     two of the row's options name one option of the decision
    identity_oi_differs      the option at `oi` has another host, ability key or label

    With `scan_mis` 0 an option's key must be the decision entry's (`ak`, strictly). A `scan_mis`
    of null (the two scans were not compared) passes, and an option's unchained key (`ak_u`) may
    then match too: the checks above compare the row with the natural ask's own list. The label
    fits by `label_fits`."""
    opts = dec.get("opts") or []
    if Fields.SCAN_MISMATCH not in row:
        return None, "identity_incomplete"
    mis = row[Fields.SCAN_MISMATCH]
    if mis is not None and int(mis) != 0:
        return None, "identity_scan_mismatch"
    out: dict[int, int] = {}
    seen: set[int] = set()
    used: set[int] = set()
    for o in row.get("opts") or []:
        oi = int(o.get("o", 0))
        if oi in seen:
            return None, "identity_option_repeated"
        seen.add(oi)
        if oi == 0:
            continue
        if Fields.HOST not in o or o.get(Fields.SCAN_INDEX) is None:
            return None, "identity_incomplete"
        di = int(o[Fields.SCAN_INDEX])
        if not 0 <= di < len(opts):
            return None, "identity_oi_out_of_range"
        if di in used:
            return None, "identity_oi_repeated"
        # with the scans compared (`scan_mis` 0) the key is the decision entry's own; a row
        # whose scans were not compared may name the option by its unchained key
        key = o.get(Fields.KEY) if mis is not None else Fields.keys(o, Fields.KEY, Fields.KEY_UNCHAINED)
        if not same_option(opts[di], o.get(Fields.HOST), key, o.get("label")):
            return None, "identity_oi_differs"
        used.add(di)
        out[oi] = di
    return out, None


def label_map(row: dict, dec: dict) -> dict[int, int] | None:
    """Row option index -> the decision's option index by display label: the row's options in
    order, each taking the next option of the decision whose 60-character rendering equals its
    label (the options passed over are the mana abilities the search left out). None when a label
    finds no later option."""
    opts = dec.get("opts") or []
    out: dict[int, int] = {}
    k = 0
    for o in row.get("opts") or []:
        if int(o.get("o", 0)) == 0:
            continue
        lab = o.get("label")
        while k < len(opts) and (lab is None or option_label(opts[k]) != str(lab)[:LABEL_CUT]):
            k += 1
        if k >= len(opts):
            return None
        out[int(o["o"])] = k
        k += 1
    return out


# ------------------------------------------------------------------ the join


@dataclasses.dataclass
class JoinedRow:
    """One `ev: search` row and what the join found for it."""

    row: dict
    seat: int
    sw: int
    dec: int | None = None  # the natural ask's index in the game's decisions, by the allocation sequence
    old_dec: int | None = None  # the same by search_join.match_rows
    o_to_dec: dict[int, int] = dataclasses.field(default_factory=dict)  # row option -> the decision's option
    old_o_to_dec: dict[int, int] = dataclasses.field(default_factory=dict)
    chain: list[int] = dataclasses.field(default_factory=list)  # the natural ask's veto retries
    forced: int | None = None  # the forced ask's index, when the frame holds one
    nat_opt: int | None = None  # the natural pick's option index in the natural ask; -1 pass; None not identified
    act_opt: int | None = None  # the applied choice's option index, the same way
    try_opt: int | None = None  # the option the search sampled (`act_o`), the same way
    # the options a pick is among when host, key and label fit several and nothing tells them apart
    nat_among: list[int] = dataclasses.field(default_factory=list)
    act_among: list[int] = dataclasses.field(default_factory=list)
    identity: bool = False  # the row's options carry the host field
    identity_label_differs: bool = False  # the identity map and the label map name different options
    old_disagrees: str | None = None  # on a kept identity row, how search_join.match_rows disagreed
    reason: str | None = None  # None: kept; else why the row is set aside

    @property
    def fired(self) -> bool:
        """The acting rule fired: the search's margin reached the bar and it sampled."""
        return bool(self.row.get("p"))

    @property
    def floor(self) -> bool:
        return (self.row.get("alloc") or {}).get("by") == "floor"


def _first(ret: Any) -> dict | None:
    """The played ability of a priority decision's return; None for a pass or a vetoed attempt."""
    first = ret[0] if isinstance(ret, list) and ret else ret
    return first if isinstance(first, dict) else None


def _find_options(opts: list[dict], ref: dict | None) -> list[int]:
    """The indices of the options that are `ref` (a return's or a forced ask's entry): the same
    host and ability string, narrowed by the ability key when `ref` carries one."""
    if not isinstance(ref, dict):
        return []
    hits = [j for j, o in enumerate(opts) if o.get("e") == ref.get("e") and o.get("sa") == ref.get("sa")]
    if len(hits) > 1 and ref.get("ak") is not None:
        hits = [j for j in hits if opts[j].get("ak") == ref.get("ak")] or hits
    return hits


def _old_matches(game: WorkerGame) -> dict[tuple[int, int], tuple[int, dict[int, int]]]:
    """search_join.match_rows over the game: (seat, sw) -> (decision index, option map). A row
    with an option that has no label is not offered to it."""
    decs = game.decisions
    for d in decs:
        # match_rows reads the observation of a seat's main-phase priority decisions only
        if d.get("m") == PRIORITY and d.get("ph") in SEARCH_PHASES:
            obs_of(d)
    rows = [r for r in game.rows if r.get("ev") == "search"
            and all("label" in o for o in r.get("opts") or [] if int(o.get("o", 0)) != 0)]
    matched, _ = match_rows(decs, rows)
    return {(int(r["seat"]), int(r["sw"])): (i, o2d) for i, r, o2d in matched}


@dataclasses.dataclass
class GameJoin:
    """A game's joined rows and what the loader needs beside them."""

    rows: list[JoinedRow]
    counts: Counter  # rows, kept, matched_alloc, matched_old, both_same_dec, set_aside:<reason>, ...
    retries: set[int]  # the indices of the veto retries (`veto_retries`)
    forced: set[int]  # the indices of the forced single-option asks

    def kept(self) -> dict[int, JoinedRow]:
        """The kept rows by the index of their natural ask."""
        return {j.dec: j for j in self.rows if j.reason is None and j.dec is not None}


def _sequence(game: WorkerGame, retries: set[int], counts: Counter):
    """The game's allocation sequence against its frame and its rows: (reason, allocs, asks,
    seat_decs). `allocs[k]` is (seat, event, the ordinal of the natural ask among the seat's
    asks or None); `asks[seat]` the seat's bridged priority records; `seat_decs[seat]` the indices
    of the seat's priority decisions. The reason, when not None, sets every row of the game aside."""
    decs = game.decisions
    names = [p.get("name") for p in game.header.get("players") or []]
    asks: dict[int, list[dict]] = {}
    seat_decs: dict[int, list[int]] = {}
    allocs: list[tuple[int, dict, int | None]] = []
    pending: dict[int, int] = {}
    for ev in game.census or []:
        if ev.get("p") not in names:
            return "census_player_unknown", allocs, asks, seat_decs
        seat = names.index(ev["p"])
        if ev.get("m") == "searchAlloc":
            # an event still pending here had no ask of its seat after it, and stays without one
            allocs.append((seat, ev, None))
            pending[seat] = len(allocs) - 1
            counts["alloc_events:" + str(ev.get("by"))] += 1
        elif ev.get("by") == "bridge":
            a = asks.setdefault(seat, [])
            if seat in pending:
                k = pending.pop(seat)
                allocs[k] = (seat, allocs[k][1], len(a))
            a.append(ev)
    for i, d in enumerate(decs):
        if d.get("m") == PRIORITY and d.get("p") in asks:
            seat_decs.setdefault(d["p"], []).append(i)
    for seat, a in asks.items():
        ds = seat_decs.get(seat, [])
        if len(a) != len(ds) and not (game.census_capped and len(a) < len(ds)):
            # a capped census is a prefix of the game: its asks pair with the frame's first
            # decisions, and a row past the cap has no event to be found by
            return "census_frame_count", allocs, asks, seat_decs
        for ev, i in zip(a, ds):
            d = decs[i]
            if ev.get("t") != d.get("t") or ev.get("ph") != d.get("ph") or (
                    ev.get("options") is not None and int(ev["options"]) != len(d.get("opts") or [])):
                return "census_frame_fields", allocs, asks, seat_decs
            if "pick" in ev:
                played = _first(d.get("ret"))
                if ev.get("veto"):
                    same = played is None
                else:
                    same = str(ev["pick"]) == ("pass" if played is None else option_label(played))
                if not same:
                    return "census_frame_pick", allocs, asks, seat_decs
            if bool(ev.get("reask")) != (i in retries):
                counts["retry_rule_differs_census"] += 1
                return "census_frame_retry", allocs, asks, seat_decs
    # every allocation event has its row, and a skip's row is the event's
    by_sw: dict[int, list[dict]] = {}
    for r in game.rows:
        by_sw.setdefault(int(r.get("sw", -1)), []).append(r)
    for k, (seat, ev, _) in enumerate(allocs):
        rows = by_sw.get(k)
        if not rows:
            counts["row_holes"] += 1
            return "row_hole", allocs, asks, seat_decs
        for r in rows:
            skip = ev.get("by") == "skip"
            if (r.get("ev") == "alloc") != skip:
                return "alloc_sequence_differs", allocs, asks, seat_decs
            if skip and (int(r.get("seat", -1)) != seat or r.get("t") != ev.get("t") or r.get("ph") != ev.get("ph")
                         or int(r.get("n_opts", -1)) != int(ev.get("n_opts", -2))):
                return "alloc_sequence_differs", allocs, asks, seat_decs
    if not game.census_capped and any(k >= len(allocs) for k in by_sw):
        return "alloc_sequence_differs", allocs, asks, seat_decs
    return None, allocs, asks, seat_decs


def join_game(game: WorkerGame, old_only: bool = False) -> GameJoin:
    """Every `ev: search` row of a game with its window (the module docstring's join) and the
    counts: `rows`, `kept`, `matched_alloc`, `matched_old`, `both_same_dec`, one count for each
    reason a row is set aside, and `alloc_events:<by>` for the census's allocation events.
    `old_only` keeps search_join.match_rows' answer alone (the two reviews' data path, for the
    acceptance check) and reads no census."""
    counts: Counter = Counter()
    decs = game.decisions
    retries = veto_retries(decs)
    old = _old_matches(game)
    out: list[JoinedRow] = []
    search_rows = [r for r in game.rows if r.get("ev") == "search" and r.get("opts")]
    counts["rows"] = len(search_rows)
    counts["alloc_rows"] = sum(1 for r in game.rows if r.get("ev") == "alloc")
    n_sw = Counter(int(r.get("sw", -1)) for r in game.rows)

    game_reason: str | None = None
    allocs: list = []
    asks: dict = {}
    seat_decs: dict = {}
    if old_only:
        game_reason = "old_only"
    elif game.unpaired:
        game_reason = "attempts_unpaired"
    elif game.census is None:
        game_reason = "no_census"
    elif float((game.header.get("search") or {}).get("rate", 1.0)) < 1.0:
        game_reason = "rate_below_one"  # `sw` counts windows the sampler dropped before the allocation
    else:
        game_reason, allocs, asks, seat_decs = _sequence(game, retries, counts)
    if game_reason not in (None, "old_only"):
        counts["games_set_aside:" + game_reason] += 1

    for r in search_rows:
        seat, sw = int(r["seat"]), int(r["sw"])
        j = JoinedRow(r, seat, sw, identity=has_identity(r))
        out.append(j)
        if (seat, sw) in old:
            j.old_dec, j.old_o_to_dec = old[(seat, sw)]
            counts["matched_old"] += 1
        if old_only:
            if j.old_dec is None:
                j.reason = "old_unmatched"
            else:
                j.dec, j.o_to_dec = j.old_dec, j.old_o_to_dec
                _picks(j, game, None, retries)  # the picks where the frame gives them; no reason is read
        elif game_reason is not None:
            j.reason = game_reason
        elif n_sw[sw] > 1:
            j.reason = "row_duplicate"
        else:
            j.reason = _resolve(j, game, allocs, asks, seat_decs)
            if j.dec is not None:
                counts["matched_alloc"] += 1
            if j.dec is not None and j.dec == j.old_dec:
                counts["both_same_dec"] += 1
            if j.old_disagrees is not None:
                counts["identity_kept_" + j.old_disagrees] += 1
            if j.reason is None:
                j.reason = _picks(j, game, seat_decs.get(seat), retries)
    # no two kept rows on one decision
    on_dec = Counter(j.dec for j in out if j.reason is None)
    for j in out:
        if j.reason is None and on_dec[j.dec] > 1:
            j.reason = "decision_shared"
        counts["kept" if j.reason is None else "set_aside:" + j.reason] += 1
    return GameJoin(out, counts, retries, forced_asks(decs))


def _resolve(j: JoinedRow, game: WorkerGame, allocs: list, asks: dict, seat_decs: dict) -> str | None:
    """Find the row's window by the allocation sequence and check it; the reason it fails, or None."""
    r, decs = j.row, game.decisions
    if j.sw < 0:
        return "sw_negative"
    if j.sw >= len(allocs):
        return "census_capped" if game.census_capped else "alloc_event_missing"
    seat, ev, ask_n = allocs[j.sw]
    if (seat != j.seat or ev.get("t") != r.get("t") or ev.get("ph") != r.get("ph")
            or (r.get("n_opts") is not None and int(ev.get("n_opts", -1)) != int(r["n_opts"]))
            or ((r.get("alloc") or {}).get("by") not in (None, ev.get("by")))):
        return "alloc_event_differs"
    if ask_n is None:
        return "census_capped" if game.census_capped else "no_ask_after_alloc"
    if asks[seat][ask_n].get("reask"):
        return "ask_is_retry"
    i = seat_decs[seat][ask_n]
    d = decs[i]
    if d.get("by") == FORCED_BY:
        return "ask_is_forced"
    if d.get("t") != r.get("t") or d.get("ph") != r.get("ph") or (
            r.get("n_opts") is not None and len(d.get("opts") or []) != int(r["n_opts"])):
        return "dec_fields_differ"
    obs_of(d)
    if not candidate_window(d, seat):
        return "not_candidate_window"
    lab = label_map(r, d)
    if j.identity:
        o2d, why = identity_map(r, d)
        if o2d is None:
            return why
        j.identity_label_differs = lab != o2d
    else:
        if lab is None:
            return "labels_misaligned"
        o2d = lab
    if r.get("mana_skipped") is not None and not int((game.header.get("search") or {}).get("opts") or 0):
        n_searched = sum(1 for o in r["opts"] if int(o.get("o", 0)) != 0)
        if len(d.get("opts") or []) - n_searched != int(r["mana_skipped"]):
            return "option_count_differs"
    j.dec, j.o_to_dec = i, o2d
    disagrees = "old_unmatched" if j.old_dec is None else "old_differs" if j.old_dec != i else None
    if disagrees is not None and j.identity and o2d:
        # the identity named every searched option of this decision, at its index: the allocation
        # join stands, and the matcher's other answer is counted
        j.old_disagrees = disagrees
        return None
    return disagrees


def _picks(j: JoinedRow, game: WorkerGame, seat_decs: list[int] | None, retries: set[int]) -> str | None:
    """The natural pick, the sampled option and the applied choice of a row whose window is found,
    as option indices of the natural ask (-1 = pass, None = not identified at the option). Returns
    the reason the row is set aside when the frame contradicts it:

    natural_pick_differs       the frame's realized return at the window is not the row's natural pick
    natural_ambiguity_differs  the row calls the natural pick ambiguous (`by: nat_ambiguous`,
                               `nat_amb`) and the natural ask holds one option it fits, or the row
                               places it (`nat_o`) all the same
    forced_ask_missing         the row was applied as a forced play and no forced ask follows the window
    forced_ask_differs         the forced ask's option is not the row's applied ability
    forced_ask_unnamed         an identity row applied as a forced play names no host (`act_e`)

    On an identity row a label fits by `label_fits` and a key matches as written or unchained
    (`Fields.keys`)."""
    decs, r = game.decisions, j.row
    assert j.dec is not None, "the picks of a row whose window is found"
    d = decs[j.dec]
    opts = d.get("opts") or []
    # the natural ask's retries and the forced ask follow it among the seat's priority decisions
    seq = seat_decs if seat_decs is not None else [
        i for i, x in enumerate(decs) if x.get("m") == PRIORITY and x.get("p") == j.seat]
    at = seq.index(j.dec)
    k = at + 1
    while k < len(seq) and seq[k] in retries:
        j.chain.append(seq[k])
        k += 1
    if k < len(seq) and decs[seq[k]].get("by") == FORCED_BY and decs[seq[k]].get("t") == d.get("t") \
            and decs[seq[k]].get("ph") == d.get("ph"):
        j.forced = seq[k]
    realized = _first((decs[j.chain[-1]] if j.chain else d).get("ret"))
    nat = r.get("nat")
    # an identity row names the pick by its key as written and, for a modal ability whose chain
    # differs, its unchained key too: either may be the one a decision entry or a return carries
    nat_host, nat_key = r.get(Fields.NAT_HOST), Fields.keys(r, Fields.NAT_KEY, Fields.NAT_KEY_UNCHAINED)

    # ---- the natural pick
    if nat in (None, "pass"):
        if realized is not None or (j.identity and r.get(Fields.NAT_OPTION) is not None):
            return "natural_pick_differs"
        j.nat_opt = -1
    elif realized is None or not (label_fits(realized, nat) if j.identity
                                  else option_label(realized) == str(nat)[:LABEL_CUT]):
        return "natural_pick_differs"
    elif j.identity:
        if not same_option(realized, nat_host, nat_key, nat):
            return "natural_pick_differs"
        ambiguous = r.get(Fields.NAT_AMBIGUOUS) is not None or r.get(Fields.BY) == Fields.BY_AMBIGUOUS
        if ambiguous:
            # the fork could not place the pick: it names no option, and the ask holds several it fits
            hits = [n for n, o in enumerate(opts) if same_option(o, nat_host, nat_key, nat)]
            if r.get(Fields.NAT_OPTION) is not None or len(hits) < 2 or (
                    r.get(Fields.NAT_AMBIGUOUS) is not None and int(r[Fields.NAT_AMBIGUOUS]) < 2):
                return "natural_ambiguity_differs"
            j.nat_among = hits
        elif r.get(Fields.NAT_OPTION) is not None:
            # the fork placed the pick among the row's options, by reference where two are alike
            di = j.o_to_dec.get(int(r[Fields.NAT_OPTION]))
            if di is None or not same_option(opts[di], nat_host, nat_key, nat):
                return "natural_pick_differs"
            j.nat_opt = di
        else:
            # not one of the row's options (a mana ability, past the cap) or ambiguous (`nat_amb`)
            hits = [n for n, o in enumerate(opts) if same_option(o, nat_host, nat_key, nat)]
            if not hits:
                return "natural_pick_differs"
            if len(hits) == 1:
                j.nat_opt = hits[0]
            else:
                j.nat_among = hits
    else:
        hits = _find_options(opts, realized)
        if not hits:
            return "natural_pick_differs"
        if len(hits) == 1:
            j.nat_opt = hits[0]
        else:
            j.nat_among = hits

    # ---- the sampled option and the applied choice
    act_o = r.get("act_o")
    if act_o is not None:
        j.try_opt = -1 if int(act_o) == 0 else j.o_to_dec.get(int(act_o))
    applied = r.get("applied")
    if applied == "pass":
        j.act_opt = -1
    elif applied == "act":
        if j.forced is None:
            return "forced_ask_missing"
        fo = decs[j.forced].get("opts") or []
        if len(fo) != 1 or not (label_fits(fo[0], r.get("act")) if j.identity
                                else option_label(fo[0]) == str(r.get("act") or "")[:LABEL_CUT]):
            return "forced_ask_differs"
        if j.identity:
            if Fields.ACT_HOST not in r:
                return "forced_ask_unnamed"  # an identity row's forced play always names its host
            # the forced ask's chain state can differ from the scan's: its key, or the unchained one
            host, key = r.get(Fields.ACT_HOST), Fields.keys(r, Fields.ACT_KEY, Fields.ACT_KEY_UNCHAINED)
            di = j.try_opt
            if (not same_option(fo[0], host, key, r.get("act")) or di is None or di < 0
                    or not same_option(opts[di], host, key, r.get("act"))):
                return "forced_ask_differs"
            # the row names the played ability by host and key: where several options of the
            # natural ask have them with this label, which of them the forced ask resolved to is
            # not on the row
            alike = [n for n, o in enumerate(opts) if same_option(o, host, key, r.get("act"))]
            if len(alike) == 1:
                j.act_opt = di
            else:
                j.act_among = alike
        else:
            # the fork forced the first option of the live list that prints as the label, which is
            # the first of the natural ask's options with the forced option's host and string
            hits = _find_options(opts, fo[0])
            if not hits:
                return "forced_ask_differs"
            j.act_opt = hits[0]
    else:  # natural, act_void: the natural line played
        j.act_opt, j.act_among = j.nat_opt, list(j.nat_among)
        if j.identity and r.get(Fields.ACT_HOST) is not None and (
                _host(r[Fields.ACT_HOST]) != _host(nat_host)
                or not set(Fields.keys(r, Fields.ACT_KEY, Fields.ACT_KEY_UNCHAINED)) & set(nat_key)):
            return "natural_pick_differs"
    return None


def finite2(v: Any) -> bool:
    """True for an option's value list with two finite rolls."""
    return (isinstance(v, (list, tuple)) and len(v) == 2
            and all(x is not None and isinstance(x, (int, float)) and math.isfinite(x) for x in v))
