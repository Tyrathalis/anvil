"""Trajectory store v0 (docs/design/observation-schema-v1.md).

Layout under data/trajectories/<run_id>/:
  manifest.json  provenance (run pins + pool version + obs schema); engine
                 hashes live here and ONLY here — never in records.
  obs-NNNN.zst   worker frame files, renumbered at ingest; one independent
                 zstd frame per game, JSONL records inside.
  index.jsonl    one line per game: file, offset, lengths, seed, record count.
  games.jsonl    per-game outcome records (merged worker progress logs).

Ingest is a copy + index, not a re-encode: frames are read back by (file,
offset, clen) so orphaned bytes from crashed games (frames that never got an
idx line) are skipped naturally. The corpus is regenerable (seeds + heuristic);
there is deliberately no backup story.
"""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Iterator

import zstandard

_SEAT = re.compile(r"\((\d+)\)")  # "Anvil(2)-dc-864160" / "Heur(1)-..." -> seat

# v2 adds the entity choice-state kv ("cho") and the payment-window kv.
# v3 (ADR-0102) adds explicit provenance on the game header ("pool",
# "fork_commit"), "cap" on the end record, and the mask basis = payable by
# the executor's own predicate. The version check IS the era gate: ingest
# accepts only the current version; a reader takes the version from the
# store's manifest (a caller may open sv=2 stores explicitly) and MultiStore
# refuses to join stores of different versions or pools.
OBS_SCHEMA_VERSION = 3
TRAJECTORIES_DIR = Path(__file__).parents[2] / "data/trajectories"


@dataclasses.dataclass
class GameTrajectory:
    """One game's decoded frame: header, decisions (answers joined), end.
    marks: fork-point marker records (M2 D4 rollout labels) with _pos set —
    a label's training window is the first priority dec after its mark."""

    header: dict[str, Any]
    decisions: list[dict[str, Any]]  # "dec" records; ret joined as ["ret"]
    end: dict[str, Any] | None
    index: dict[str, Any]  # the index.jsonl entry (seed, lengths, ...)
    marks: list[dict[str, Any]] = dataclasses.field(default_factory=list)

    @property
    def game_index(self) -> int:
        return self.header["g"]


# The reader's bound on one decoded frame. Frames carry no content size, so
# the decompressor needs a ceiling; the index entry's `rlen` is the true size.
MAX_FRAME_BYTES = 1 << 30


class OversizeFrame(ValueError):
    """A game whose frame decodes past MAX_FRAME_BYTES. Raised from the index
    entry before any read, so a reader can count the game and move on (the RL
    loader's `oversize` skip)."""


class LazyObs:
    """A dec record's observation, still as its JSON bytes. The observation is about four fifths of
    a frame, and a reader that keeps a few windows of a game need not parse the rest
    (`decode_frame(lazy_obs=True)`). `obs_of` parses it in place on first use."""

    __slots__ = ("raw",)

    def __init__(self, raw: bytes):
        self.raw = raw

    def load(self) -> dict:
        return json.loads(self.raw)


def obs_of(dec: dict) -> dict | None:
    """A decision's observation, parsed in place if `decode_frame(lazy_obs=True)` left it unparsed."""
    o = dec.get("obs")
    if isinstance(o, LazyObs):
        o = dec["obs"] = o.load()
    return o


_OBS_KEY = b',"obs":'


def _loads_lazy_obs(line: bytes) -> dict:
    """One record, with a dec's observation left as bytes. The writer puts `obs` last in a dec record,
    and a JSON string cannot hold an unescaped quote, so the first `,"obs":` is that key. A record
    this does not fit (the head does not parse alone, or the tail is not an object) is parsed whole."""
    if line.startswith(b'{"k":"dec"') and line.endswith(b"}"):
        i = line.find(_OBS_KEY)
        if i > 0:
            tail = line[i + len(_OBS_KEY) : -1]
            if tail == b"null" or (tail.startswith(b"{") and tail.endswith(b"}")):
                try:
                    rec = json.loads(line[:i] + b"}")
                except ValueError:
                    return json.loads(line)
                rec["obs"] = None if tail == b"null" else LazyObs(tail)
                return rec
    return json.loads(line)


def decode_frame(
    data: bytes, schema_version: int = OBS_SCHEMA_VERSION, lazy_obs: bool = False
) -> tuple[dict, list[dict], dict | None, list[dict]]:
    """Decode one game frame -> (header, decisions-with-ret-joined, end, marks).
    schema_version: the era the caller expects (a store's manifest value);
    the default is the current writer version (ingest).
    lazy_obs: leave each decision's observation unparsed (`LazyObs`); the caller reads
    observations through `obs_of`."""
    loads = _loads_lazy_obs if lazy_obs else json.loads
    records = [
        loads(line)
        for line in zstandard.ZstdDecompressor()
        .decompress(data, max_output_size=MAX_FRAME_BYTES)
        .splitlines()
    ]
    if not records or records[0].get("k") != "game":
        raise ValueError("frame does not start with a game header record")
    header = records[0]
    if header["sv"] != schema_version:
        raise ValueError(f"schema version {header['sv']} != reader version {schema_version}")
    decisions: list[dict] = []
    marks: list[dict] = []
    by_seq: dict[int, dict] = {}
    end = None
    for pos, r in enumerate(records[1:]):
        kind = r.get("k")
        if kind == "mark":
            r["_pos"] = pos
            marks.append(r)
        elif kind == "dec":
            # _pos/_retpos: record-stream positions (in-memory only, never
            # serialized). Decisions NEST — a parent's ret can land after its
            # children's decs — and the serve-time history ring back-fills
            # hosts only at ret time, so training history must know WHEN each
            # answer arrived, not just that it eventually did (M2 D2 fix for
            # the nested-window skew documented in Obs.java).
            r["_pos"] = pos
            decisions.append(r)
            by_seq[r["s"]] = r
        elif kind == "ret":
            if r["s"] in by_seq:  # ret without dec = stale-thread record; drop
                by_seq[r["s"]]["ret"] = r["v"]
                by_seq[r["s"]]["_retpos"] = pos
                if "oi" in r:  # exact SA-level option index (absent from the oldest stores)
                    by_seq[r["s"]]["oi"] = r["oi"]
        elif kind == "end":
            end = r
    return header, decisions, end, marks


class TrajectoryStore:
    def __init__(self, root: Path | str):
        self.root = Path(root)
        self.manifest = json.loads((self.root / "manifest.json").read_text())
        # The store's era: every frame in it was written at this version.
        self.schema_version: int = int(self.manifest.get("obs_schema") or OBS_SCHEMA_VERSION)
        self.index: list[dict] = [
            json.loads(line) for line in (self.root / "index.jsonl").read_text().splitlines()
        ]
        self._by_game = {e["g"]: e for e in self.index}
        # Per-game outcome records (harness progress logs, merged at ingest).
        # These carry the TRUE winner: the frame end-record's "winner" field
        # is broken pre-fork-fix (derived from the post-elimination live
        # player list -> ~always 0). Never read
        # end["winner"] for outcomes — use winner_seat().
        self.outcomes: dict[int, dict] = {}
        games_path = self.root / "games.jsonl"
        if games_path.exists():
            for line in games_path.read_text().splitlines():
                try:
                    r = json.loads(line)
                    self.outcomes[r["i"]] = r
                except (json.JSONDecodeError, KeyError):
                    continue

    def winner_seat(self, g: int) -> int | None:
        """True winning seat from the outcome record; None for non-decisive
        games, missing records, or unparseable winner names. Verified against
        final life totals/lost flags on 492/492 games."""
        r = self.outcomes.get(g)
        if not r or r.get("status") != "won" or not r.get("winner"):
            return None
        m = _SEAT.search(r["winner"])
        return int(m.group(1)) - 1 if m else None

    def mu_for_game(self, g: int) -> dict[int, dict] | None:
        """Behavior-policy records for game g, keyed by dec seq (M2 D6
        sampled-actor stores); None when the store carries no mu.jsonl.

        The file is read once and held as RAW LINES of this store's own
        games; a game's rows are parsed when it is asked for. The loop copies
        an iteration's whole mu file into each of its batch stores, so a
        store's file holds every batch's rows; parsed whole it cost 430 MB
        a store, in every learner worker (M13 Build 2: the learner's
        memory was the window's mu files times the workers)."""
        if not hasattr(self, "_mu"):
            self._mu: dict[int, list[str]] | None = None
            self.mu_meta: dict | None = None
            path = self.root / "mu.jsonl"
            if path.exists():
                self._mu = {}
                with open(path) as fh:
                    for line in fh:
                        if not line.strip():
                            continue
                        r = json.loads(line)
                        if r.get("k") == "meta":
                            self.mu_meta = r
                            continue
                        if r["g"] in self._by_game:
                            self._mu.setdefault(r["g"], []).append(line)
        if self._mu is None:
            return None
        out: dict[int, dict] = {}
        for line in self._mu.get(g, ()):
            r = json.loads(line)
            out[r["s"]] = r
        return out

    def search_rows_for_game(self, g: int) -> list[dict]:
        """The search directive's rows for game g (the loop wiring,
        ADR-0113): `ev: search` rows in `sw` order plus the `ev: alloc` skip
        rows, keyed by the game's seed (the harness's game index `i` is
        chunk-relative on re-issue; the seed is the game). Empty when the
        store carries no search.jsonl (a run without the search directive
        or one ingested before the loop wiring — `anvil.store search-rows`
        backfills). Read once and held as raw lines, like mu."""
        if not hasattr(self, "_search"):
            self._search: dict[int, list[str]] | None = None
            path = self.root / "search.jsonl"
            if path.exists():
                self._search = {}
                with open(path) as fh:
                    for line in fh:
                        if not line.strip():
                            continue
                        self._search.setdefault(int(json.loads(line)["seed"]), []).append(line)
        if not self._search:
            return []
        seed = self._by_game.get(g, {}).get("seed")
        if seed is None:
            return []
        rows = [json.loads(line) for line in self._search.get(int(seed), ())]
        rows.sort(key=lambda r: (int(r.get("sw", 0)), int(r.get("seat", 0))))
        return rows

    def __len__(self) -> int:
        return len(self.index)

    def game_indices(self) -> list[int]:
        return sorted(self._by_game)

    def game(self, g: int, lazy_obs: bool = False) -> GameTrajectory:
        entry = self._by_game[g]
        if entry.get("rlen", 0) > MAX_FRAME_BYTES:
            raise OversizeFrame(
                f"{self.root.name} game {g}: the frame is {entry['rlen']} bytes decoded "
                f"({entry.get('recs')} records), over the reader's {MAX_FRAME_BYTES}-byte bound"
            )
        with open(self.root / entry["file"], "rb") as f:
            f.seek(entry["off"])
            data = f.read(entry["clen"])
        header, decisions, end, marks = decode_frame(data, self.schema_version, lazy_obs)
        if header["g"] != g:
            raise ValueError(f"index says game {g}, frame header says {header['g']}")
        return GameTrajectory(header, decisions, end, entry, marks)

    def games(self, skip_undecodable: bool = False) -> Iterator[GameTrajectory]:
        """skip_undecodable: quarantine truncated/corrupt frames (a hard-capped
        game killed mid-write) instead of raising — training readers want the
        49,999 good games, not an exception on the one bad frame."""
        for g in self.game_indices():
            try:
                yield self.game(g)
            except Exception:
                if not skip_undecodable:
                    raise

    def iter_decisions(
        self, method: str | None = None, by: str | None = None
    ) -> Iterator[tuple[dict, dict]]:
        """Yield (game_header, dec_record) across the store, streaming."""
        for traj in self.games(skip_undecodable=True):
            for dec in traj.decisions:
                if method is not None and dec["m"] != method:
                    continue
                if by is not None and dec.get("by") != by:
                    continue
                yield traj.header, dec


class MultiStore:
    """Several stores read as one corpus. Game indices must be disjoint —
    the intended shape is runs that extend one seed stream (harness
    --start-index: the D3 pilot holds games [0, 50K), the D6 extension
    [50K, ...)), so a global game index keeps meaning "one deterministic
    game" and split functions of it stay consistent across stores."""

    def __init__(self, roots):
        self.stores = [TrajectoryStore(r) for r in roots]
        # ADR-0102: never join across eras or pools — a MultiStore is one
        # corpus, and game index g means "one deterministic game" only within
        # one (schema, pool) pair.
        eras = {(s.schema_version, s.manifest.get("pool_version")) for s in self.stores}
        if len(eras) > 1:
            raise ValueError(
                "MultiStore refuses to join stores of different (obs_schema, pool_version): "
                + ", ".join(f"{s.root.name}=sv{s.schema_version}/{s.manifest.get('pool_version')}"
                            for s in self.stores)
            )
        self._store_of: dict[int, TrajectoryStore] = {}
        for s in self.stores:
            for g in s.game_indices():
                if g in self._store_of:
                    raise ValueError(
                        f"game {g} present in both {self._store_of[g].root} and "
                        f"{s.root} — extension runs must use disjoint index ranges"
                    )
                self._store_of[g] = s

    def __len__(self) -> int:
        return len(self._store_of)

    def game_indices(self) -> list[int]:
        return sorted(self._store_of)

    def game(self, g: int) -> GameTrajectory:
        return self._store_of[g].game(g)

    def winner_seat(self, g: int) -> int | None:
        return self._store_of[g].winner_seat(g)

    def mu_for_game(self, g: int) -> dict[int, dict] | None:
        return self._store_of[g].mu_for_game(g)

    def search_rows_for_game(self, g: int) -> list[dict]:
        return self._store_of[g].search_rows_for_game(g)

    def games(self, skip_undecodable: bool = False) -> Iterator[GameTrajectory]:
        for g in self.game_indices():
            try:
                yield self.game(g)
            except Exception:
                if not skip_undecodable:
                    raise


def open_store(spec) -> TrajectoryStore | MultiStore:
    """One store dir, a comma-separated string of dirs, or a list of dirs."""
    if isinstance(spec, str) and "," in spec:
        spec = spec.split(",")
    if isinstance(spec, (list, tuple)):
        return MultiStore(spec) if len(spec) > 1 else TrajectoryStore(spec[0])
    return TrajectoryStore(spec)


def ingest(
    run_dir: Path | str,
    dest: Path | str | None = None,
    pool_version: str | None = None,
    verify: bool = False,
    forks: bool = False,
) -> Path:
    """Consolidate a harness run's worker observation files into the store.

    forks=True (M4 D3): ingest the FORK-SESSION frames (obs-forks.zst,
    -forkobs runs) instead of the mainline frames. Drill-run mainlines
    NEVER enter training ingest — under -drillstop they record a
    Forge-computed pseudo-winner (D2.2 pinned hazard). Fork frames carry
    their own true outcomes in the end record (driver-computed winner,
    registered-players index), from which games.jsonl is synthesized;
    per-fork-point aggregates are cross-checked against labels.jsonl.
    """
    run_dir = Path(run_dir)
    run_manifest = json.loads((run_dir / "run.json").read_text())
    run_id = run_manifest["run_id"] + ("-forks" if forks else "")
    dest = Path(dest) if dest else TRAJECTORIES_DIR / run_id
    if (dest / "manifest.json").exists():
        sys.exit(f"store already exists at {dest}; ingest is one-shot (delete it to re-ingest)")
    dest.mkdir(parents=True, exist_ok=True)

    src_name = "obs-forks.zst" if forks else "obs.zst"
    index_entries: list[dict] = []
    n_files = 0
    total_clen = 0
    total_rlen = 0
    seen_games: set[int] = set()
    worker_files = sorted(run_dir.glob(f"workers/inv-*/{src_name}"))
    for src in worker_files:
        idx_path = src.with_name(src_name[:-4] + ".idx.jsonl")
        if not idx_path.exists():
            print(f"[ingest] WARNING: {src} has no index sidecar, skipping", file=sys.stderr)
            continue
        fname = f"obs-{n_files:04d}.zst"
        size = src.stat().st_size
        kept = 0
        for line in idx_path.read_text().splitlines():
            e = json.loads(line)
            if e["off"] + e["clen"] > size:
                print(
                    f"[ingest] WARNING: game {e['g']} frame extends past EOF in {src}, dropped",
                    file=sys.stderr,
                )
                continue
            if e["g"] in seen_games:
                # a re-issued game (worker crash path); first complete frame wins
                continue
            seen_games.add(e["g"])
            index_entries.append({"file": fname, **e})
            total_clen += e["clen"]
            total_rlen += e["rlen"]
            kept += 1
        if kept:
            shutil.copy2(src, dest / fname)
            n_files += 1

    if not index_entries:
        sys.exit(
            f"no {'fork ' if forks else ''}observation frames found under "
            f"{run_dir}/workers/ — was the run launched with "
            f"{'--fork-obs' if forks else '--obs'}?"
        )

    index_entries.sort(key=lambda e: e["g"])
    with open(dest / "index.jsonl", "w") as f:
        for e in index_entries:
            f.write(json.dumps(e) + "\n")

    fork_agg: dict[tuple[int, int], dict] = {}
    if forks:
        # Synthesize games.jsonl from the fork frames' own end records —
        # the harness progress logs carry MAINLINE outcomes, which under
        # -drillstop are pseudo-winners and must never be joined. The end
        # record's winner is the driver-computed registered-players index
        # (the same tally that feeds labels.jsonl w[]); winner_seat() needs
        # the player NAME, taken from the frame header.
        by_file: dict[str, list[dict]] = {}
        for e in index_entries:
            by_file.setdefault(e["file"], []).append(e)
        rows: dict[int, dict] = {}
        quarantined: list[int] = []
        for fname, entries in sorted(by_file.items()):
            data = (dest / fname).read_bytes()
            for e in entries:
                try:
                    if e["clen"] == 0 or e["rlen"] > (1 << 30):
                        # phantom rows (zero bytes reached the file: the
                        # writer's fd died) and RAW_CAP runaways
                        # (undecodable under the reader's 1 GiB output cap)
                        raise ValueError("phantom or runaway frame")
                    header, _, end, _ = decode_frame(data[e["off"] : e["off"] + e["clen"]])
                except Exception as ex:  # noqa: BLE001
                    # One bad completion frame must cost one frame, not the
                    # ingest, and not the driver that called it.
                    # Quarantine loudly: no outcome row -> the game
                    # never trains; dropped from the index below.
                    quarantined.append(e["g"])
                    print(
                        f"[ingest] QUARANTINE fork frame g={e['g']} ({type(ex).__name__}: {ex})",
                        file=sys.stderr,
                    )
                    continue
                fk = header.get("fork") or {}
                agg = fork_agg.setdefault(
                    (fk.get("pg", -1), fk.get("fp", -1)),
                    {"w": [0] * len(header["players"]), "draw": 0, "crash": 0},
                )
                if end is None:
                    print(
                        f"[ingest] WARNING: fork game {e['g']} has no end "
                        f"record (killed worker?); no outcome row",
                        file=sys.stderr,
                    )
                    continue
                winner = None
                if end["status"] == "won" and 0 <= end["winner"] < len(header["players"]):
                    winner = header["players"][end["winner"]]["name"]
                    agg["w"][end["winner"]] += 1
                elif end["status"] == "crash":
                    agg["crash"] += 1
                else:
                    agg["draw"] += 1
                rows[e["g"]] = {
                    "i": e["g"],
                    "status": end["status"],
                    "winner": winner,
                    "turns": end["turns"],
                    "fork": fk,
                }
        with open(dest / "games.jsonl", "w") as f:
            for i in sorted(rows):
                f.write(json.dumps(rows[i]) + "\n")
        print(f"[ingest] {len(rows)} fork-completion outcome rows synthesized from end records")
        if quarantined:
            bad = set(quarantined)
            index_entries = [e for e in index_entries if e["g"] not in bad]
            with open(dest / "index.jsonl", "w") as f:
                for e in index_entries:
                    f.write(json.dumps(e) + "\n")
            print(
                f"[ingest] WARNING: {len(bad)} fork frame(s) quarantined "
                f"and dropped from the index",
                file=sys.stderr,
            )
    else:
        # merge per-game outcome records (the harness progress logs)
        outcomes: dict[int, dict] = {}
        for f_ in sorted(run_dir.glob("workers/inv-*/games.jsonl")):
            for line in f_.read_text().splitlines():
                try:
                    r = json.loads(line)
                    outcomes[r["i"]] = r
                except (json.JSONDecodeError, KeyError):
                    continue
        # the yield guard: a game the clock drew during a GPU yield is voided
        from anvil.bridge.harness.orchestrator import void_yield_draws, yield_draws

        voided = yield_draws(run_dir)
        outcomes = {i: void_yield_draws(r, voided) for i, r in outcomes.items()}
        with open(dest / "games.jsonl", "w") as f:
            for i in sorted(outcomes):
                f.write(json.dumps(outcomes[i]) + "\n")

    # merge rollout-label records (M2 D4 labeler runs); keyed (i, fp),
    # first record wins on chunk re-issue like the frame rule above
    label_rows: dict[tuple[int, int], dict] = {}
    for f_ in sorted(run_dir.glob("workers/inv-*/labels.jsonl")):
        for line in f_.read_text().splitlines():
            try:
                r = json.loads(line)
                label_rows.setdefault((r["i"], r["fp"]), r)
            except (json.JSONDecodeError, KeyError):
                continue
    if label_rows:
        with open(dest / "labels.jsonl", "w") as f:
            for key in sorted(label_rows):
                f.write(json.dumps(label_rows[key]) + "\n")
        print(f"[ingest] {len(label_rows)} rollout-label records -> labels.jsonl")
    ingest_search_rows(run_dir, dest)

    labels_check = None
    if forks and label_rows:
        # Consistency diagnostic: the per-fork-point frame aggregates must
        # reproduce the labels row (same tally, two paths). Copy crashes
        # never open a frame, so frame crashes <= labels crash; wins and
        # draws must match exactly. A mismatch usually means a mid-block
        # worker re-issue mixed two attempts — frames stay individually
        # valid (each is a completed game with its own outcome), so this
        # warns and records rather than dropping.
        mismatched = []
        for (pg, fp), agg in sorted(fork_agg.items()):
            lab = label_rows.get((pg, fp))
            if lab is None:
                mismatched.append({"pg": pg, "fp": fp, "why": "no labels row"})
                continue
            if agg["w"] != lab["w"] or agg["draw"] != lab["draw"] or agg["crash"] > lab["crash"]:
                mismatched.append(
                    {
                        "pg": pg,
                        "fp": fp,
                        "frames": agg,
                        "labels": {"w": lab["w"], "draw": lab["draw"], "crash": lab["crash"]},
                    }
                )
        labels_check = {"fork_points": len(fork_agg), "mismatched": len(mismatched)}
        if mismatched:
            print(
                f"[ingest] WARNING: {len(mismatched)}/{len(fork_agg)} fork "
                f"points disagree with labels.jsonl: {mismatched[:5]}",
                file=sys.stderr,
            )
        else:
            print(
                f"[ingest] labels cross-check: {len(fork_agg)} fork points "
                f"all agree with labels.jsonl"
            )

    # merge behavior-policy records (M2 D6 sampled actors; server-side file,
    # run-level), keyed (g, s). A re-issued game (first attempt crashed
    # mid-game, e.g. worker OOM) answers AGAIN from s=0 — identical records
    # are fine (same seeded noise), but any CONFLICTING duplicate means the
    # attempts diverged and a (g, s) join against the kept frame would build
    # a chimeric action stream (it shows as an out-of-bounds candidate
    # label). Conflicted games lose ALL their mu records — the RL
    # loader then skips them as no_mu.
    mu_src = run_dir / "mu.jsonl"
    if mu_src.exists():
        meta = None
        mu_rows: dict[tuple[int, int], dict] = {}
        conflicted: set[int] = set()
        for line in mu_src.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("k") == "meta":
                meta = r
                continue
            if "g" in r and "s" in r:
                prev = mu_rows.get((r["g"], r["s"]))
                if prev is not None and prev != r:
                    conflicted.add(r["g"])
                mu_rows[(r["g"], r["s"])] = r
        if conflicted:
            n_drop = sum(1 for (g, _) in mu_rows if g in conflicted)
            print(
                f"[ingest] WARNING: {len(conflicted)} game(s) with "
                f"conflicting mu attempts (diverged re-issue) — dropping "
                f"their {n_drop} records: {sorted(conflicted)}",
                file=sys.stderr,
            )
            mu_rows = {k: v for k, v in mu_rows.items() if k[0] not in conflicted}
        with open(dest / "mu.jsonl", "w") as f:
            if meta is not None:
                f.write(json.dumps(meta) + "\n")
            for key in sorted(mu_rows):
                f.write(json.dumps(mu_rows[key]) + "\n")
        print(f"[ingest] {len(mu_rows)} behavior-policy records -> mu.jsonl")

    if pool_version is None:
        pool_version = run_manifest.get("pool_version")
    if pool_version is None:
        print(
            "[ingest] WARNING: no pool version in run.json or --pool-version; "
            "provenance is incomplete",
            file=sys.stderr,
        )
    manifest = {
        "run_id": run_id,
        "source": "drill-forks" if forks else "selfplay-heuristic",
        "obs_schema": OBS_SCHEMA_VERSION,
        "pool_version": pool_version,
        "games": len(index_entries),
        "decisions": sum(e["recs"] - 2 for e in index_entries),  # minus game+end records
        "bytes_compressed": total_clen,
        "bytes_raw": total_rlen,
        # run pins, verbatim (fork/jar/anvil hashes, seeds, decks, flags)
        "run": {
            k: run_manifest[k]
            for k in (
                "purpose",
                "created",
                "fork_commit",
                "fork_dirty",
                "anvil_commit",
                "jar_sha256",
                "protocol_version",
                "decks",
                "pairs_sha256",
                "n_pairs",
                "games_per_pair",
                "format",
                "seed_base",
                "games",
                "bridge",
                "tags",
            )
            if k in run_manifest
        },
    }
    if forks:
        # The drill provenance tag: loaders and mixing logic key off this —
        # fork-frame games are position-initialized and must stay
        # distinguishable from full-game trajectories.
        manifest["drill"] = {
            "parent_run": run_manifest["run_id"],
            "drill_file": run_manifest.get("drill_file"),
            "drill_source": run_manifest.get("drill_source"),
            "labels_check": labels_check,
            "quarantined": quarantined,
        }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    if verify:
        store = TrajectoryStore(dest)
        n_dec = 0
        for traj in store.games():
            if traj.end is None:
                print(
                    f"[ingest] WARNING: game {traj.game_index} has no end record", file=sys.stderr
                )
            n_dec += len(traj.decisions)
        print(f"[ingest] verified: {len(store)} games, {n_dec} decisions decode cleanly")

    ratio = total_rlen / total_clen if total_clen else 0
    print(
        f"[ingest] {run_id}: {len(index_entries)} games -> {dest}\n"
        f"[ingest] {total_rlen / 1e6:.1f} MB raw -> {total_clen / 1e6:.1f} MB "
        f"({ratio:.1f}x, {total_clen / max(len(index_entries), 1) / 1e3:.0f} KB/game)"
    )
    return dest


def ingest_search_rows(run_dir: Path | str, dest: Path | str) -> int:
    """The loop wiring (ADR-0113): the search directive's per-window rows
    (`ev: search`, and the allocation head's `ev: alloc` skip rows) from the
    run's workers/*/labels.jsonl into the store's search.jsonl, keyed
    (seed, seat, sw, ev), first record wins on chunk re-issue (the frame
    rule). The rows carry no fork point, so the rollout-label merge above
    skips them; the RL loader joins them to the priority decs by seed +
    (t, ph, seat) + option labels. Returns the row count (0 = no file)."""
    run_dir, dest = Path(run_dir), Path(dest)
    rows: dict[tuple, dict] = {}
    for f_ in sorted(run_dir.glob("workers/inv-*/labels.jsonl")):
        with open(f_) as fh:
            for line in fh:
                if '"ev":"search"' not in line and '"ev":"alloc"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("ev") not in ("search", "alloc") or "seed" not in r:
                    continue
                rows.setdefault((int(r["seed"]), int(r.get("seat", 0)), int(r.get("sw", 0)), r["ev"]), r)
    if not rows:
        return 0
    dest.mkdir(parents=True, exist_ok=True)
    with open(dest / "search.jsonl", "w") as f:
        for key in sorted(rows):
            f.write(json.dumps(rows[key]) + "\n")
    n_s = sum(1 for k in rows if k[3] == "search")
    print(f"[ingest] {n_s} search rows + {len(rows) - n_s} alloc rows -> search.jsonl")
    return len(rows)


def status(root: Path | str) -> None:
    store = TrajectoryStore(root)
    m = store.manifest
    print(
        f"{m['run_id']}: {m['games']} games, {m['decisions']} decisions, "
        f"schema v{m['obs_schema']}, pool {m['pool_version']}"
    )
    print(
        f"  {m['bytes_raw'] / 1e6:.1f} MB raw / {m['bytes_compressed'] / 1e6:.1f} MB compressed "
        f"({m['bytes_raw'] / max(m['bytes_compressed'], 1):.1f}x), "
        f"{m['bytes_compressed'] / max(m['games'], 1) / 1e3:.0f} KB/game"
    )
