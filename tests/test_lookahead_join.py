"""The lookahead pilot's reader and join (anvil.training.lookahead_join; docs/design/v2-lookahead-pilot.md,
build item 2).

The fixture `tests/fixtures/lookahead/la405pinarm-s0-cut` is two games of the 12-05 read's seat-0
arm, worker `inv-0000`: game 0 (seed 5025835122951487539: two veto retries, four forced asks) and
game 12 (seed 1315040532033056565: the wrong-window example of GPT's review of 12-13, finding 1).
`cut_fixture` below wrote it from the run's files: the two frames as they are, the two games'
`ev: search` and `ev: alloc` rows with each `sub` list emptied, and of the census the game markers,
the mainline `searchAlloc` events and bridged priority calls, and the first 40 such records of
search copies (which the reader must skip).
"""

import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from anvil.store.trajectories import MAX_FRAME_BYTES, OversizeFrame, obs_of
from anvil.training.lookahead_join import (
    PRIORITY,
    BadFrame,
    Fields,
    JoinedRow,
    WorkerGame,
    WorkerReader,
    _picks,
    forced_asks,
    has_identity,
    identity_map,
    iter_run_games,
    join_game,
    label_fits,
    label_map,
    run_games,
    veto_retries,
)

FIXTURE = Path(__file__).parent / "fixtures" / "lookahead" / "la405pinarm-s0-cut"
REAL = Path("/home/tyrathalis/Everything/Projects/Anvil/data/runs/la405pinarm-s0-20261205-203953/workers/inv-0000")
G0, G12 = 5025835122951487539, 1315040532033056565


def cut_fixture(src: str, dest: str, seeds: list[int], copy_lines: int = 40) -> None:
    """Write the fixture from a worker directory `src` of a run into `dest` (not run by the tests)."""
    src_dir, dest_dir = Path(src), Path(dest)
    wd = dest_dir / "workers" / src_dir.name
    wd.mkdir(parents=True, exist_ok=True)
    idx = {int(json.loads(ln)["seed"]): json.loads(ln) for ln in open(src_dir / "obs.idx.jsonl") if ln.strip()}
    off = 0
    with open(src_dir / "obs.zst", "rb") as fin, open(wd / "obs.zst", "wb") as fout, \
            open(wd / "obs.idx.jsonl", "w") as fidx:
        for s in seeds:
            e = dict(idx[s])
            fin.seek(e["off"])
            data = fin.read(e["clen"])
            e["off"] = off
            off += len(data)
            fout.write(data)
            fidx.write(json.dumps(e, separators=(",", ":")) + "\n")
    with open(src_dir / "labels.jsonl") as fin, open(wd / "labels.jsonl", "w") as fout:
        for line in fin:
            r = json.loads(line)
            if r.get("seed") in seeds and r.get("ev") in ("search", "alloc"):
                if "sub" in r:
                    r["sub"] = []
                fout.write(json.dumps(r, separators=(",", ":")) + "\n")
    with open(src_dir / "census.jsonl") as fin, open(wd / "census.jsonl", "w") as fout:
        on, n_copy = False, 0
        for line in fin:
            if line.startswith('{"ev":"start"'):
                on, n_copy = json.loads(line)["seed"] in seeds, 0
            if not on:
                continue
            keep = line.startswith('{"ev"')
            if '"m":"searchAlloc"' in line or ('"m":"chooseSpellAbilityToPlay"' in line and '"by"' in line):
                if '"copy":true' in line:
                    n_copy += 1
                    keep = n_copy <= copy_lines
                else:
                    keep = True
            if keep:
                fout.write(line)
            if line.startswith('{"ev":"end"'):
                on = False
    for fin_path, fout_path in ((src_dir / "games.jsonl", wd / "games.jsonl"),
                                (src_dir.parent.parent / "games.jsonl", dest_dir / "games.jsonl")):
        with open(fin_path) as fin, open(fout_path, "w") as fout:
            for line in fin:
                if json.loads(line).get("seed") in seeds:
                    fout.write(line)


def _games() -> dict[int, WorkerGame]:
    return {g.seed: g for g in iter_run_games(FIXTURE)}


def _seq(game: WorkerGame, i: int | None) -> int | None:
    return None if i is None else game.decisions[i]["s"]


# ------------------------------------------------------------------ the reader


def test_reader_yields_each_game_with_its_rows_census_and_outcome():
    games = list(iter_run_games(FIXTURE))
    assert [g.seed for g in games] == [G0, G12]
    g0, g12 = games
    assert (g0.index, g12.index) == (0, 12)  # the run's outcome records carry the seed-stream index
    assert g12.decks == ("dc-864163.dck", "dc-863362.dck") and not g12.crashed
    assert g0.winner_seat() == 0 and g12.winner_seat() == 1
    assert {r["seed"] for r in g12.rows} == {G12} and {r["ev"] for r in g12.rows} == {"search", "alloc"}
    assert [r["sw"] for r in g12.rows] == sorted(r["sw"] for r in g12.rows)
    assert sum(r["ev"] == "search" for r in g0.rows) == 28 and sum(r["ev"] == "search" for r in g12.rows) == 16
    # the census keeps the mainline's allocation events and bridged priority calls, and no copy's
    assert g12.census and all(not e.get("copy") for e in g12.census)
    assert {e["m"] for e in g12.census} == {"searchAlloc", PRIORITY}
    assert sum(e["m"] == "searchAlloc" for e in g12.census) == len(g12.rows)  # every window has an event
    assert not g12.census_capped


def test_reader_reads_one_game_by_seed_and_leaves_observations_unparsed():
    with WorkerReader(FIXTURE / "workers" / "inv-0000") as reader:
        assert reader.seeds() == [G0, G12]
        game = reader.game(G12)
    assert game.header["seed"] == G12
    assert all(not isinstance(d.get("obs"), dict) for d in game.decisions)


# ------------------------------------------------------------------ the join


def test_join_regression_the_wrong_window_of_game_12():
    """GPT's review of 12-13, finding 1: seat 0, inv-0000, game 12, search window 28. The matcher
    takes decision 713, an earlier window of the same phase with the same four options that the
    allocation skipped; the allocation sequence says 723."""
    game = _games()[G12]
    gj = join_game(game)
    row = next(j for j in gj.rows if j.sw == 28)
    assert row.seat == 0 and len(row.row["opts"]) - 1 + row.row["mana_skipped"] == 4
    assert _seq(game, row.old_dec) == 713
    assert _seq(game, row.dec) == 723
    assert row.reason == "old_differs" and row.dec is not None and row.old_dec is not None
    assert len(game.decisions[row.dec]["opts"]) == len(game.decisions[row.old_dec]["opts"]) == 4
    # the skipped window the matcher took has an allocation event of its own
    skipped = [r for r in game.rows if r["ev"] == "alloc" and r["sw"] < 28 and r["t"] == row.row["t"]
               and r["ph"] == row.row["ph"] and r["n_opts"] == 4]
    assert skipped and all(r["alloc"]["by"] == "skip" for r in skipped)


def test_join_counts_and_set_asides_on_the_fixture():
    games = _games()
    g0, g12 = join_game(games[G0]), join_game(games[G12])
    assert g0.counts["rows"] == g0.counts["kept"] == g0.counts["matched_alloc"] == g0.counts["matched_old"] == 28
    assert g12.counts["rows"] == 16 and g12.counts["kept"] == 14 and g12.counts["set_aside:old_differs"] == 2
    assert sorted(j.sw for j in g12.rows if j.reason) == [28, 30]
    assert all(j.dec is not None and j.reason is None for j in g0.rows)
    assert set(g12.kept()) == {j.dec for j in g12.rows if j.reason is None}
    # a kept row's window is the natural ask: not forced, the row's turn, phase and option count
    for game, gj in ((games[G0], g0), (games[G12], g12)):
        for j in gj.rows:
            if j.reason is None:
                assert j.dec is not None
                d = game.decisions[j.dec]
                assert d.get("by") == "bridge" and (d["t"], d["ph"]) == (j.row["t"], j.row["ph"])
                assert len(d["opts"]) == j.row["n_opts"]
                assert j.dec not in gj.retries and j.dec not in gj.forced


def test_join_old_only_keeps_the_matchers_answer():
    game = _games()[G12]
    gj = join_game(game, old_only=True)
    assert gj.counts["kept"] == 16
    assert _seq(game, next(j for j in gj.rows if j.sw == 28).dec) == 713


def test_join_picks_of_a_fired_row():
    game = _games()[G0]
    gj = join_game(game)
    fired = [j for j in gj.rows if j.fired]
    assert len(fired) == 6
    for j in fired:
        assert j.dec is not None
        opts = game.decisions[j.dec]["opts"]
        # the natural pick is one option, or one of several the frame cannot tell apart
        assert (j.nat_opt is None) == bool(j.nat_among) and j.act_opt is not None
        for n in j.nat_among or [j.nat_opt]:
            assert ("pass" if n < 0 else opts[n]["sa"][:60]) == j.row["nat"]
        if j.nat_among:
            assert len({(opts[n]["e"], opts[n]["sa"], opts[n].get("ak")) for n in j.nat_among}) == 1
        if j.row["applied"] == "act":
            assert j.forced is not None and game.decisions[j.forced]["by"] == "search"
            assert opts[j.act_opt]["sa"][:60] == j.row["act"]
        elif j.row["applied"] == "pass":
            assert j.act_opt == -1
    assert {j.row["applied"] for j in fired} >= {"act"}


def test_join_without_a_census_sets_every_row_aside():
    game = _games()[G12]
    game.census = None
    gj = join_game(game)
    assert gj.counts["kept"] == 0 and gj.counts["set_aside:no_census"] == 16


def test_join_capped_census_pairs_as_a_prefix():
    game = _games()[G12]
    n_alloc = 0
    assert game.census is not None
    for k, e in enumerate(game.census):
        n_alloc += e["m"] == "searchAlloc"
        if n_alloc == 21:  # cut just before the 21st allocation event
            game.census = game.census[:k]
            break
    game.census_capped = True
    gj = join_game(game)
    reasons = {j.sw: j.reason for j in gj.rows}
    assert all(r == "census_capped" for sw, r in reasons.items() if sw >= 20)
    assert all(r is None for sw, r in reasons.items() if sw < 20)
    # the same cut without the cap marker is a census that does not fit the frame: the game is set aside
    game.census_capped = False
    gj = join_game(game)
    assert gj.counts["kept"] == 0 and gj.counts["set_aside:census_frame_count"] == 16


def test_join_capped_census_with_asks_removed_attaches_no_row_to_another_decision():
    """GPT's review of the data path, finding 5: two bridged asks removed before window 30's ask
    and the census marked capped. The asks after the gap pair with the wrong decisions; the pick
    each census record names shows it."""
    good = {j.sw: j.dec for j in join_game(_games()[G12]).rows}
    game = _games()[G12]
    names = [p["name"] for p in game.header["players"]]
    n_alloc, at = 0, None
    census = game.census
    assert census is not None
    for k, e in enumerate(census):
        if e["m"] == "searchAlloc":
            if n_alloc == 30:
                at = k
            n_alloc += 1
    assert at is not None
    before = [k for k in range(at) if game.census[k]["m"] == PRIORITY and names.index(game.census[k]["p"]) == 0]
    for k in sorted(before[-2:], reverse=True):
        del game.census[k]
    game.census_capped = True
    gj = join_game(game)
    assert all(j.dec == good[j.sw] for j in gj.rows if j.reason is None)
    assert gj.counts["kept"] == 0 and len(gj.counts) and any(
        k.startswith("games_set_aside:census_frame_") for k in gj.counts)


def test_join_sets_aside_duplicate_rows_holes_and_a_negative_window():
    # a search row written twice: neither is kept (GPT's finding 5 counted 29 kept on 28 decisions)
    game = _games()[G0]
    row = next(r for r in game.rows if r["ev"] == "search" and len(r["opts"]) > 2)
    game.rows.append(json.loads(json.dumps(row)))
    gj = join_game(game)
    assert gj.counts["rows"] == 29 and gj.counts["set_aside:row_duplicate"] == 2 and gj.counts["kept"] == 27
    kept = [j.dec for j in gj.rows if j.reason is None]
    assert len(kept) == len(set(kept))
    # an allocation event with no row: the rows of the game do not cover its windows
    game = _games()[G0]
    game.rows.remove(next(r for r in game.rows if r["ev"] == "alloc"))
    gj = join_game(game)
    assert gj.counts["kept"] == 0 and gj.counts["games_set_aside:row_hole"] == 1
    # a skip's row that is not its event's
    game = _games()[G0]
    next(r for r in game.rows if r["ev"] == "alloc")["n_opts"] += 1
    assert join_game(game).counts["games_set_aside:alloc_sequence_differs"] == 1
    # a window number below zero indexes nothing
    game = _games()[G0]
    extra = json.loads(json.dumps(row))
    extra["sw"] = -1
    game.rows.append(extra)
    gj = join_game(game)
    assert next(j for j in gj.rows if j.sw == -1).reason == "sw_negative" and gj.counts["kept"] == 28


def test_join_sets_aside_a_row_the_frame_contradicts():
    # the frame's return at the window is not the row's natural pick
    game = _games()[G0]
    row = next(r for r in game.rows if r["ev"] == "search" and r["nat"] != "pass")
    row["nat"] = "pass"
    gj = join_game(game)
    assert next(j for j in gj.rows if j.sw == row["sw"]).reason == "natural_pick_differs"
    # a forced play whose forced ask shows another ability, and one with no forced ask
    game = _games()[G0]
    row = next(r for r in game.rows if r["ev"] == "search" and r.get("applied") == "act")
    row["act"] = "another ability"
    assert next(j for j in join_game(game).rows if j.sw == row["sw"]).reason == "forced_ask_differs"
    game = _games()[G0]
    gj = join_game(game)
    j = next(j for j in gj.rows if j.row.get("applied") == "act")
    game = _games()[G0]
    assert j.forced is not None
    game.decisions[j.forced]["by"] = "bridge"
    assert next(x for x in join_game(game).rows if x.sw == j.sw).reason == "forced_ask_missing"


def test_two_kept_rows_never_share_a_decision():
    game = _games()[G0]
    gj = join_game(game)
    a, b = [j for j in gj.rows if len(j.row["opts"]) > 2][:2]
    game = _games()[G0]
    # the second row's window is given the first's place in the allocation sequence and its fields
    twin = next(r for r in game.rows if r["ev"] == "search" and r["sw"] == b.sw)
    src = next(r for r in game.rows if r["ev"] == "search" and r["sw"] == a.sw)
    game.rows.remove(twin)
    clone = json.loads(json.dumps(src))
    clone["sw"] = b.sw
    game.rows.append(clone)
    gj = join_game(game)
    kept = [j.dec for j in gj.rows if j.reason is None]
    assert len(kept) == len(set(kept))
    assert next(j for j in gj.rows if j.sw == b.sw).reason is not None


# ------------------------------------------------------------------ veto retries and forced asks


def test_veto_retries_match_the_census_on_the_fixture():
    game = _games()[G0]
    retries = veto_retries(game.decisions)
    seat_decs = [i for i, d in enumerate(game.decisions) if d["m"] == PRIORITY and d["p"] == 0]
    asks = [e for e in game.census if e["m"] == PRIORITY and e.get("by") == "bridge"]
    assert len(asks) == len(seat_decs)
    assert {i for i, e in zip(seat_decs, asks) if e.get("reask")} == retries and len(retries) == 2
    assert len(forced_asks(game.decisions)) == 4
    assert join_game(_games()[G0]).counts["retry_rule_differs_census"] == 0
    # the rule reads the same with one of the two observations parsed and with both
    first = min(retries)
    prev = max(i for i in seat_decs if i < first)
    obs_of(game.decisions[prev])
    assert veto_retries(game.decisions) == retries
    for d in game.decisions:
        obs_of(d)
    assert veto_retries(game.decisions) == retries
    # a census that marks another ask as the retry sets the game aside
    game = _games()[G0]
    next(e for e in game.census if e.get("reask")).pop("reask")
    gj = join_game(game)
    assert gj.counts["kept"] == 0 and gj.counts["games_set_aside:census_frame_retry"] == 1


def _dec(s, t, ph, n_opts, obs, ret=None, by="bridge", seat=0):
    opts = [{"e": 10 + k, "sa": f"Cast {k}", "ak": f"k{k}"} for k in range(n_opts)]
    return {"m": PRIORITY, "s": s, "t": t, "ph": ph, "p": seat, "by": by, "opts": opts, "obs": obs, "ret": ret}


def test_veto_retry_rule_needs_every_condition():
    obs = {"glob": {"turn": 3, "ph": "MAIN1", "ap": 0}, "ents": [{"e": 10}]}
    other = {"glob": {"turn": 3, "ph": "MAIN1", "ap": 0}, "ents": [{"e": 10}, {"e": 11}]}
    played = [{"e": 10, "sa": "Cast 0"}]
    decs = [
        _dec(1, 3, "MAIN1", 3, obs),                # a vetoed attempt: its return is null
        _dec(2, 3, "MAIN1", 2, obs),                # the retry
        _dec(3, 3, "MAIN1", 2, obs, ret=played),    # a play, not a veto
        _dec(4, 3, "MAIN1", 1, obs),                # one option fewer after a play: a new window
        _dec(5, 3, "MAIN1", 0, other),              # fewer options, another observation: a new window
        _dec(6, 3, "MAIN1", 3, obs),                # a vetoed attempt
        _dec(7, 3, "MAIN1", 1, obs),                # two options fewer: not a retry
        _dec(8, 3, "MAIN1", 0, obs, by="search"),   # a forced ask is never a retry
        _dec(9, 3, "MAIN2", 0, obs),                # another phase
    ]
    assert veto_retries(decs) == {1}
    assert forced_asks(decs) == {7}


@pytest.mark.skipif(not REAL.exists(), reason="the 12-05 read's worker directory is not on this machine")
def test_veto_retries_and_join_on_inv_0000():
    """Neon's review of 12-13, finding 6: the rule matches the census's 15 retries of inv-0000."""
    n_retry = n_census = 0
    counts: dict = {}
    with WorkerReader(REAL) as reader:
        for seed in reader.seeds():
            game = reader.game(seed)
            n_census += sum(1 for e in game.census if e.get("reask"))
            gj = join_game(game)
            n_retry += len(gj.retries)
            for k, v in gj.counts.items():
                counts[k] = counts.get(k, 0) + v
    assert n_retry == n_census == 15
    assert counts.get("retry_rule_differs_census", 0) == 0
    assert (counts["rows"], counts["kept"], counts["set_aside:old_differs"]) == (584, 580, 4)


# ------------------------------------------------------------------ option identity


def _row(opts, **kw):
    """A search row of the label form, unless `kw` gives identity fields."""
    return {"ev": "search", "seat": 0, "sw": 0, "t": 3, "ph": "MAIN1",
            "opts": [{"o": 0, "label": "pass"}] + opts, **kw}


def _idrow(opts, **kw):
    """A search row with option identity: the scans compared (`scan_mis` 0) unless `kw` says."""
    kw.setdefault(Fields.SCAN_MISMATCH, 0)
    return _row(opts, **kw)


LANDS = {"opts": [{"e": 9, "sa": "{T}: Add {G}.", "ak": "m"}, {"e": 70, "sa": "Play land", "ak": "a"},
                  {"e": 18, "sa": "Play land", "ak": "b"}]}


def test_identity_is_read_from_the_rows_options():
    assert not has_identity(_row([{"o": 1, "label": "Play land"}]))
    assert has_identity(_row([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 0}]))
    # a row with pass alone (every other option a mana ability) still carries the scan comparison
    assert has_identity(_row([], **{Fields.SCAN_MISMATCH: 2})) and has_identity(_idrow([]))
    assert identity_map(_row([], **{Fields.SCAN_MISMATCH: 2}), LANDS) == (None, "identity_scan_mismatch")


def test_identity_map_uses_the_index_and_checks_host_key_and_label():
    row = _idrow([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 1},
                {"o": 2, "label": "Play land", "e": 18, "ak": "b", "oi": 2}])
    assert identity_map(row, LANDS) == ({1: 1, 2: 2}, None)
    assert label_map(row, LANDS) == {1: 1, 2: 2}
    # the labels would pair the options in order; the identity says they are the other way round
    swapped = _idrow([{"o": 1, "label": "Play land", "e": 18, "ak": "b", "oi": 2},
                    {"o": 2, "label": "Play land", "e": 70, "ak": "a", "oi": 1}])
    o2d, why = identity_map(swapped, LANDS)
    assert why is None and o2d == {1: 2, 2: 1} and o2d != label_map(swapped, LANDS)
    # a hostless ability: the row writes host -1 and no key, the decision's entry neither
    hostless = {"opts": [{"sa": "Pay {2}", "kind": "ability"}]}
    assert identity_map(_idrow([{"o": 1, "label": "Pay {2}", "e": -1, "oi": 0}]), hostless) == ({1: 0}, None)


@pytest.mark.parametrize("opts, kw, reason", [
    # the index names an option with another host
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 2}], {}, "identity_oi_differs"),
    # ... with another key, and with another label
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "z", "oi": 1}], {}, "identity_oi_differs"),
    ([{"o": 1, "label": "Play a land", "e": 70, "ak": "a", "oi": 1}], {}, "identity_oi_differs"),
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 3}], {}, "identity_oi_out_of_range"),
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": -1}], {}, "identity_oi_out_of_range"),
    # two of the row's options on one option of the decision
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 1},
      {"o": 2, "label": "Play land", "e": 70, "ak": "a", "oi": 1}], {}, "identity_oi_repeated"),
    # one `o` twice
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 1},
      {"o": 1, "label": "Play land", "e": 18, "ak": "b", "oi": 2}], {}, "identity_option_repeated"),
    # an option without its index; a row without the scan comparison
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a"}], {}, "identity_incomplete"),
    # the natural ask did not list what the scan did
    ([{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 1}], {Fields.SCAN_MISMATCH: 2},
     "identity_scan_mismatch"),
])
def test_identity_map_reasons(opts, kw, reason):
    assert identity_map(_idrow(opts, **kw), LANDS) == (None, reason)


def test_identity_map_needs_the_scan_comparison_and_passes_one_not_made():
    opts = [{"o": 1, "label": "Play land", "e": 70, "ak": "a", "oi": 1}]
    row = _idrow(opts)
    del row[Fields.SCAN_MISMATCH]
    assert identity_map(row, LANDS) == (None, "identity_incomplete")
    assert identity_map(_idrow(opts, **{Fields.SCAN_MISMATCH: None}), LANDS) == ({1: 1}, None)


def test_label_map_needs_the_whole_sixty_character_label():
    long = "Destroy target creature. Its controller loses 2 life. Then that player discards a card."
    dec = {"opts": [{"e": 9, "sa": "{T}: Add {G}."}, {"e": 5, "sa": long}, {"e": 6, "sa": "Opt"}]}
    row = {"opts": [{"o": 0, "label": "pass"}, {"o": 1, "label": long[:60]}, {"o": 2, "label": "Opt"}]}
    assert label_map(row, dec) == {1: 1, 2: 2}
    # a prefix of the rendering is not the rendering
    row["opts"][1]["label"] = long[:30]
    assert label_map(row, dec) is None
    row["opts"][1]["label"] = long[:60]
    row["opts"][2]["label"] = "Op"
    assert label_map(row, dec) is None


def with_identity(seed: int) -> WorkerGame:
    """A fixture game whose rows carry what the fork writes after its option-identity change
    (registry O-085; the names of `Fields`), read from the decisions the join finds: host, key and
    scan index on every option above pass, `scan_mis` 0, the natural pick's host, key and row
    option, and the host and key of a forced play. Where the frame cannot tell the natural pick
    from a like option (the fork places it by reference), the first such option is written."""
    done = _games()[seed]
    gj = join_game(done)
    found = {j.sw: (j, done.decisions[j.dec], done) for j in gj.rows if j.dec is not None}
    for j, _, _ in found.values():
        if j.reason in ("old_differs", "old_unmatched"):
            _picks(j, done, None, gj.retries)  # the picks the allocation's decision gives
    game = _games()[seed]
    for r in game.rows:
        if r["ev"] != "search" or r["sw"] not in found:
            continue
        j, d, src = found[r["sw"]]
        opts = d["opts"]
        r[Fields.SCAN_MISMATCH] = 0
        for o in r["opts"]:
            if o["o"] != 0:
                oi = j.o_to_dec[o["o"]]
                o.update({Fields.HOST: opts[oi]["e"], Fields.KEY: opts[oi]["ak"], Fields.SCAN_INDEX: oi})
        nat = j.nat_opt if j.nat_opt is not None else (j.nat_among[0] if j.nat_among else None)
        if nat is not None and nat >= 0:
            r[Fields.NAT_HOST], r[Fields.NAT_KEY] = opts[nat]["e"], opts[nat]["ak"]
            back = {di: o for o, di in j.o_to_dec.items()}
            if nat in back:
                r[Fields.NAT_OPTION] = back[nat]
        if r.get("applied") == "act" and j.forced is not None:
            fo = src.decisions[j.forced]["opts"][0]
            r[Fields.ACT_HOST], r[Fields.ACT_KEY] = fo["e"], fo["ak"]
    return game


def test_join_reads_option_identity_when_the_rows_carry_it():
    plain = join_game(_games()[G0])
    game = with_identity(G0)
    gj = join_game(game)
    assert all(j.identity for j in gj.rows if len(j.row["opts"]) > 1)
    assert gj.counts["kept"] == plain.counts["kept"] == 28
    for a, b in zip(plain.rows, gj.rows):
        assert (a.dec, a.o_to_dec, a.try_opt, a.forced) == (b.dec, b.o_to_dec, b.try_opt, b.forced)
        assert not b.identity_label_differs
        # where the frame alone left the natural pick among like options, the row's `nat_o` names it
        assert b.nat_opt == (a.nat_opt if a.nat_opt is not None else a.nat_among[0]) and not b.nat_among
        assert b.act_opt == (a.act_opt if a.act_opt is not None else a.act_among[0]) and not b.act_among
    # each reason sets one row aside and leaves the others
    row_at = next(r["sw"] for r in game.rows if r["ev"] == "search" and len(r["opts"]) > 2)
    fired = next(j.sw for j in gj.rows if j.row.get("applied") == "act" and j.row["nat"] != "pass")
    cases = [
        # window 8 has two like options (Grist): the second given the first's index
        (8, lambda r: r["opts"][3].update({Fields.SCAN_INDEX: r["opts"][2][Fields.SCAN_INDEX]}), "identity_oi_repeated"),
        (row_at, lambda r: r["opts"][1].update({Fields.HOST: -5}), "identity_oi_differs"),
        (row_at, lambda r: r.update({Fields.SCAN_MISMATCH: 1}), "identity_scan_mismatch"),
        (row_at, lambda r: r.pop(Fields.SCAN_MISMATCH), "identity_incomplete"),
        (fired, lambda r: r.update({Fields.ACT_HOST: -5}), "forced_ask_differs"),
        (fired, lambda r: r.update({Fields.ACT_KEY: "another"}), "forced_ask_differs"),
        (fired, lambda r: r.update({Fields.NAT_KEY: "another"}), "natural_pick_differs"),
    ]
    for sw, change, reason in cases:
        game = with_identity(G0)
        change(next(r for r in game.rows if r["ev"] == "search" and r["sw"] == sw))
        gj = join_game(game)
        assert next(j for j in gj.rows if j.sw == sw).reason == reason, reason
        assert gj.counts["kept"] == 27 and gj.counts["set_aside:" + reason] == 1


def test_identity_rows_keep_the_allocation_join_where_the_old_matcher_differs():
    """Game 12 has two rows on which `search_join.match_rows` names another decision. With the
    identity validated the allocation join stands, and the disagreement is counted; without it
    the rows are set aside."""
    plain = join_game(_games()[G12])
    assert plain.counts["set_aside:old_differs"] == 2 and plain.counts["kept"] == 14
    gj = join_game(with_identity(G12))
    assert gj.counts["kept"] == 16 and gj.counts["identity_kept_old_differs"] == 2
    assert "set_aside:old_differs" not in gj.counts
    differ = {j.sw for j in plain.rows if j.reason == "old_differs"}
    for j in gj.rows:
        if j.sw in differ:
            assert j.reason is None and j.old_disagrees == "old_differs" and j.dec != j.old_dec
            assert j.dec == next(a.dec for a in plain.rows if a.sw == j.sw)


def test_join_with_identity_holds_the_label_to_the_indexed_option():
    game = with_identity(G0)
    for r in game.rows:
        for o in r.get("opts") or []:
            if o["o"] != 0:
                o["label"] = "a label that matches nothing"
    gj = join_game(game)
    # the label is part of the identity the fork resolves, so an option that prints otherwise is not it
    assert {j.reason for j in gj.rows if len(j.row["opts"]) > 1} == {"identity_oi_differs"}
    # a row without labels is not offered to the old matcher, and nothing raises
    game = with_identity(G0)
    for r in game.rows:
        for o in r.get("opts") or []:
            o.pop("label", None)
    gj = join_game(game)
    assert gj.counts["kept"] == 5 and gj.counts["matched_old"] == 5  # the five rows with pass alone


def test_identity_like_options_stay_ambiguous():
    """GPT's review of the data path, finding 3: game 0, window 8. Two Grist options have host
    100, one ability key and one label, at indices 1 and 2 of the natural ask."""
    game = with_identity(G0)
    gj = join_game(game)
    j = next(j for j in gj.rows if j.sw == 8)
    assert j.dec is not None
    opts = game.decisions[j.dec]["opts"]
    assert [(o["e"], o["ak"], o["sa"]) for o in opts[1:3]] == [(100, opts[1]["ak"], "Grist, the Hunger Tide")] * 2
    assert j.nat_opt == 1 and not j.nat_among  # `nat_o` places the pick
    # a pick the fork could not place carries no `nat_o`: it is one of the two, and neither is taken
    game = with_identity(G0)
    row = next(r for r in game.rows if r["ev"] == "search" and r["sw"] == 8)
    del row[Fields.NAT_OPTION]
    row[Fields.NAT_AMBIGUOUS] = 2
    j = next(j for j in join_game(game).rows if j.sw == 8)
    assert j.reason is None and j.nat_opt is None and j.nat_among == [1, 2]
    assert j.act_opt is None and j.act_among == [1, 2]  # the natural line played
    # the fork's own verdict on such a row reads the same way
    row[Fields.BY] = Fields.BY_AMBIGUOUS
    assert next(j for j in join_game(game).rows if j.sw == 8).nat_among == [1, 2]


def test_identity_an_ambiguity_the_frame_does_not_bear_out_sets_the_row_aside():
    """A row that calls its natural pick ambiguous must name no option of its own and fit two or
    more of the natural ask's."""
    def changed(change):
        game = with_identity(G0)
        change(next(r for r in game.rows if r["ev"] == "search" and r["sw"] == 8))
        gj = join_game(game)
        return next(j for j in gj.rows if j.sw == 8).reason, gj.counts

    # ambiguous and placed all the same
    reason, counts = changed(lambda r: r.update({Fields.NAT_AMBIGUOUS: 2}))
    assert reason == "natural_ambiguity_differs" and counts["set_aside:natural_ambiguity_differs"] == 1
    reason, _ = changed(lambda r: r.update({Fields.BY: Fields.BY_AMBIGUOUS}))
    assert reason == "natural_ambiguity_differs"
    # ambiguous where the ask holds one option the pick fits: a window with one Grist
    game = with_identity(G0)
    row = next(r for r in game.rows if r["ev"] == "search" and r.get(Fields.NAT_OPTION) is not None
               and r["sw"] != 8 and r["nat"] != "pass")
    del row[Fields.NAT_OPTION]
    row[Fields.NAT_AMBIGUOUS] = 2
    j = next(j for j in join_game(game).rows if j.sw == row["sw"])
    assert j.reason == "natural_ambiguity_differs"


def test_identity_forced_play_among_like_options_is_not_placed():
    # the search sampled the second of two like options; the row names the played ability by host
    # and key, which fit both
    like = {"e": 100, "sa": "Grist, the Hunger Tide", "ak": "k"}
    nat = {"m": PRIORITY, "s": 10, "t": 6, "ph": "MAIN1", "p": 0, "by": "bridge", "ret": None,
           "opts": [{"e": 17, "sa": "Contamination", "ak": "c"}, dict(like), dict(like)]}
    forced = {"m": PRIORITY, "s": 12, "t": 6, "ph": "MAIN1", "p": 0, "by": "search", "opts": [dict(like)],
              "ret": [dict(like)]}
    game = WorkerGame("run", "inv-0000", 1, 0, {"players": [{"name": "Anvil(1)-a"}, {"name": "Heur(2)-b"}]},
                      [nat, forced], None, {}, None, [], None)
    row = _idrow([{"o": 1, "label": "Contamination", "e": 17, "ak": "c", "oi": 0},
                {"o": 2, "label": like["sa"], "e": 100, "ak": "k", "oi": 1},
                {"o": 3, "label": like["sa"], "e": 100, "ak": "k", "oi": 2}],
               nat="pass", applied="act", act=like["sa"], act_o=3, p=0.4,
               **{Fields.ACT_HOST: 100, Fields.ACT_KEY: "k"})
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 0, 2: 1, 3: 2}, identity=True)
    assert _picks(j, game, None, set()) is None
    assert j.forced == 1 and j.nat_opt == -1
    assert j.try_opt == 2  # the option the search sampled, by its index
    assert j.act_opt is None and j.act_among == [1, 2]  # which of the two the forced ask resolved to is not claimed
    # with one such option the play is placed
    nat["opts"].pop(1)
    row["opts"].pop(2)
    row["opts"][2].update(o=2, oi=1)
    row["act_o"] = 2
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 0, 2: 1}, identity=True)
    assert _picks(j, game, None, set()) is None and j.act_opt == 1 and not j.act_among


# The fork's contract at a56adb3c27 for a modal ability with modes chained onto it (OptionId.label,
# .key, .dk): the row names it by its own text and its unchained key, and writes the key as the
# decision entry has it (`ak`, `nat_k`, `act_k`) with the unchained one beside it where they
# differ (`ak_u`, `nat_k_u`, `act_k_u`). A decision entry or a return prints the ability as it
# stands: its own text, a space, and the chain's.
CHARM = "Cayth, Famed Mechanist: {2}, {T}: Choose one"  # under 60 characters, unchained
CHAINED = CHARM + " - Create a 1/1 Servo artifact creature token."


def _charm_game(nat_opts, ret, forced=None):
    nat = {"m": PRIORITY, "s": 10, "t": 6, "ph": "MAIN1", "p": 0, "by": "bridge", "ret": ret, "opts": nat_opts}
    decs = [nat] + ([] if forced is None else [
        {"m": PRIORITY, "s": 12, "t": 6, "ph": "MAIN1", "p": 0, "by": "search", "opts": [forced], "ret": [forced]}])
    return WorkerGame("run", "inv-0000", 1, 0, {"players": [{"name": "Anvil(1)-a"}, {"name": "Heur(2)-b"}]},
                      decs, None, {}, None, [], None)


def test_label_fits_a_chained_rendering_by_its_prefix_before_the_cut():
    assert label_fits({"sa": CHAINED}, CHARM) and label_fits({"sa": CHARM}, CHARM)
    assert not label_fits({"sa": CHARM + "s and more"}, CHARM)  # a prefix without the space is another text
    assert not label_fits({"sa": "Opt"}, CHARM)
    long = "x" * 70
    assert label_fits({"sa": long}, long[:60]) and not label_fits({"sa": long[:55] + " y"}, long[:55] + "zzzzz")


def test_identity_short_chained_modal_ability_is_matched():
    """An `AB$ Charm` left chained in the scan: the decision entry prints the chain after the
    ability's own text, the row's label is the text alone, and both carry the chained key."""
    dec = {"opts": [{"e": 9, "sa": "{T}: Add {G}.", "ak": "m"}, {"e": 41, "sa": CHAINED, "ak": "kc"}]}
    opt = {"o": 1, "label": CHARM, "e": 41, "ak": "kc", Fields.KEY_UNCHAINED: "ku", "oi": 1}
    assert identity_map(_idrow([opt]), dec) == ({1: 1}, None)
    # with the scans compared, the key is the decision entry's own: the unchained one does not stand in
    assert identity_map(_idrow([{**opt, "ak": "ku"}]), dec) == (None, "identity_oi_differs")
    # where the scans were not compared, the unchained key matches too
    assert identity_map(_idrow([{**opt, "ak": "other", Fields.KEY_UNCHAINED: "kc"}],
                               **{Fields.SCAN_MISMATCH: None}), dec) == ({1: 1}, None)
    # the natural pick returns the chained ability
    game = _charm_game(dec["opts"], [dict(dec["opts"][1])])
    row = _idrow([opt], nat=CHARM, applied="natural",
                 **{Fields.NAT_HOST: 41, Fields.NAT_KEY: "kc", Fields.NAT_KEY_UNCHAINED: "ku", Fields.NAT_OPTION: 1})
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 1}, identity=True)
    assert _picks(j, game, None, set()) is None and j.nat_opt == 1 and j.act_opt == 1


def test_identity_forced_ask_whose_chain_state_differs_from_the_scans():
    """The scan saw the modal ability unchained and the forced ask saw it chained: `act_k` is the
    forced ask's key and `act_k_u` the scan's."""
    opts = [{"e": 9, "sa": "{T}: Add {G}.", "ak": "m"}, {"e": 41, "sa": CHARM, "ak": "ku"}]
    forced = {"e": 41, "sa": CHAINED, "ak": "kc"}
    row = _idrow([{"o": 1, "label": CHARM, "e": 41, "ak": "ku", "oi": 1}], nat="pass", applied="act", act=CHARM,
                 act_o=1, **{Fields.ACT_HOST: 41, Fields.ACT_KEY: "kc", Fields.ACT_KEY_UNCHAINED: "ku"})
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 1}, identity=True)
    assert _picks(j, _charm_game(opts, None, forced), None, set()) is None and j.forced == 1 and j.act_opt == 1
    # without the unchained key the scan's option is not the forced one
    row.pop(Fields.ACT_KEY_UNCHAINED)
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 1}, identity=True)
    assert _picks(j, _charm_game(opts, None, forced), None, set()) == "forced_ask_differs"
    # an identity row's forced play must name its host: a hostless forced ask with no `act_e` is refused
    row[Fields.ACT_KEY_UNCHAINED] = "ku"
    row.pop(Fields.ACT_HOST)
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 1}, identity=True)
    assert _picks(j, _charm_game(opts, None, forced), None, set()) == "forced_ask_unnamed"


def test_identity_heuristic_seats_chained_natural_pick():
    """A heuristic seat logs its ask before choosing and its pick after: the return and `nat_k`
    carry the modes the heuristic chained, the decision entry and `nat_k_u` do not."""
    opts = [{"e": 9, "sa": "{T}: Add {G}.", "ak": "m"}, {"e": 41, "sa": CHARM, "ak": "ku"},
            {"e": 41, "sa": "Cayth, Famed Mechanist: {T}: Untap", "ak": "z"}]
    ret = [{"e": 41, "sa": CHAINED, "ak": "kc"}]
    kw = {Fields.SCAN_MISMATCH: None, Fields.NAT_HOST: 41, Fields.NAT_KEY: "kc", Fields.NAT_KEY_UNCHAINED: "ku"}
    row = _idrow([{"o": 1, "label": CHARM, "e": 41, "ak": "ku", "oi": 1}], nat=CHARM, applied="natural",
                 **{**kw, Fields.NAT_OPTION: 1, Fields.ACT_HOST: 41, Fields.ACT_KEY: "kc", Fields.ACT_KEY_UNCHAINED: "ku"})
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={1: 1}, identity=True)
    assert _picks(j, _charm_game(opts, ret), None, set()) is None and j.nat_opt == 1 and j.act_opt == 1
    # a pick not among the row's options (no `nat_o`) is found in the ask by the unchained key
    row = _idrow([], nat=CHARM, applied="natural", **kw)
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={}, identity=True)
    assert _picks(j, _charm_game(opts, ret), None, set()) is None and j.nat_opt == 1
    # without it the pick fits no option
    row.pop(Fields.NAT_KEY_UNCHAINED)
    j = JoinedRow(row, 0, 0, dec=0, o_to_dec={}, identity=True)
    assert _picks(j, _charm_game(opts, ret), None, set()) == "natural_pick_differs"


def test_a_smoke_row_with_identity_and_a_forced_play_joins():
    """One row of the fork's 80-game smoke of 12-13 (pin a56adb3c27), copied with the decisions the
    join found for it: the identity names every searched option at its index, the natural pick
    by `nat_o`, and the forced play by `act_e`/`act_k`, which the forced ask returned."""
    fix = json.loads((FIXTURE.parent / "smoke-identity-act.json").read_text())
    row, decs, want = fix["row"], fix["decisions"], fix["expect"]
    assert has_identity(row) and row[Fields.SCAN_MISMATCH] == 0 and row["applied"] == "act"
    o2d, why = identity_map(row, decs[0])
    assert why is None and o2d is not None and o2d == {int(k): v for k, v in want["o_to_dec"].items()}
    assert label_map(row, decs[0]) == o2d
    game = WorkerGame("optidsmokearm-s0", "inv-0000", 1, 0, fix["header"], decs, None, {}, None, [row], None)
    j = JoinedRow(row, int(row["seat"]), int(row["sw"]), dec=0, o_to_dec=o2d, identity=True)
    assert _picks(j, game, None, set()) is None
    assert (j.forced, j.chain) == (want["forced"], want["chain"])
    assert (j.nat_opt, j.act_opt, j.try_opt) == (want["nat_opt"], want["act_opt"], want["try_opt"])
    played = decs[0]["opts"][j.act_opt]
    assert (played["e"], played["ak"]) == (row[Fields.ACT_HOST], row[Fields.ACT_KEY]) == \
        (decs[-1]["ret"][0]["e"], decs[-1]["ret"][0]["ak"])
    # the forced play's host taken away, the row is refused
    del row[Fields.ACT_HOST]
    j = JoinedRow(row, int(row["seat"]), int(row["sw"]), dec=0, o_to_dec=o2d, identity=True)
    assert _picks(j, game, None, set()) == "forced_ask_unnamed"


# ------------------------------------------------------------------ reissued and damaged input


def _copy_run(tmp_path: Path) -> Path:
    run = tmp_path / "la405pinarm-s0-cut"
    shutil.copytree(FIXTURE, run)
    return run


def _block(path: Path, seed: int) -> list[str]:
    """A census file's block of one seed, its lines."""
    out, on = [], False
    for line in open(path):
        if line.startswith('{"ev":"start"'):
            on = json.loads(line)["seed"] == seed
        if on:
            out.append(line)
        if line.startswith('{"ev":"end"'):
            on = False
    return out


def test_a_seed_in_two_directories_is_one_game(tmp_path):
    run = _copy_run(tmp_path)
    shutil.copytree(run / "workers" / "inv-0000", run / "workers" / "inv-0001")
    refs, counts = run_games(run)
    assert [(Path(wd).name, seed) for wd, seed in refs] == [("inv-0000", G0), ("inv-0000", G12)]
    assert counts["games"] == 2 and counts["frames_reissued"] == 2
    assert [(g.worker, g.seed) for g in iter_run_games(run)] == [("inv-0000", G0), ("inv-0000", G12)]


def test_a_seed_played_twice_in_one_directory_reads_its_first_attempt(tmp_path):
    run = _copy_run(tmp_path)
    wd = run / "workers" / "inv-0000"
    idx = [json.loads(ln) for ln in open(wd / "obs.idx.jsonl")]
    e12 = next(e for e in idx if e["seed"] == G12)
    data = (wd / "obs.zst").read_bytes()
    again = dict(e12, off=len(data))
    (wd / "obs.zst").write_bytes(data + data[e12["off"]:e12["off"] + e12["clen"]])
    with open(wd / "obs.idx.jsonl", "a") as fh:
        fh.write(json.dumps(again) + "\n")
    rows12 = [ln for ln in open(wd / "labels.jsonl") if json.loads(ln)["seed"] == G12]
    marked = []
    for ln in rows12:  # the second attempt's rows, told from the first's by a mark
        r = json.loads(ln)
        marked.append(json.dumps(dict(r, second=True), separators=(",", ":")).replace('{"ev"', '{"ev"', 1) + "\n")
    with open(wd / "labels.jsonl", "a") as fh:
        fh.writelines(marked)
    with open(wd / "census.jsonl", "a") as fh:
        fh.writelines(_block(wd / "census.jsonl", G12))
    refs, counts = run_games(run)
    assert counts["games"] == 2 and counts["frames_reissued"] == 1
    game = next(g for g in iter_run_games(run) if g.seed == G12)
    assert game.attempts == (2, 2, 2) and not game.unpaired
    assert len(game.rows) == len(rows12) and not any(r.get("second") for r in game.rows)
    assert game.entry["off"] == e12["off"]
    gj = join_game(game)
    assert gj.counts["rows"] == 16 and gj.counts["kept"] == 14


def test_an_attempt_that_died_without_a_frame_is_not_read(tmp_path):
    run = _copy_run(tmp_path)
    wd = run / "workers" / "inv-0000"
    labels = open(wd / "labels.jsonl").readlines()
    census = open(wd / "census.jsonl").readlines()
    rows12 = [ln for ln in labels if json.loads(ln)["seed"] == G12]
    died_rows = [json.dumps(dict(json.loads(ln), died=True), separators=(",", ":")) + "\n" for ln in rows12[:5]]
    block = _block(wd / "census.jsonl", G12)
    died_block = block[: len(block) // 3]  # a start record and no end
    (wd / "labels.jsonl").write_text("".join(died_rows + labels))
    (wd / "census.jsonl").write_text("".join(died_block + census))
    game = next(g for g in iter_run_games(run) if g.seed == G12)
    assert game.attempts == (1, 2, 2) and not game.unpaired
    assert len(game.rows) == len(rows12) and not any(r.get("died") for r in game.rows)
    assert join_game(game).counts["kept"] == 14
    # rows of two attempts with one census block and one frame: which rows are the frame's is not known
    (wd / "census.jsonl").write_text("".join(census))
    game = next(g for g in iter_run_games(run) if g.seed == G12)
    assert game.attempts == (1, 2, 1) and game.unpaired
    gj = join_game(game)
    assert gj.counts["kept"] == 0 and gj.counts["games_set_aside:attempts_unpaired"] == 1


def test_damaged_frames_are_refused_and_counted(tmp_path):
    run = _copy_run(tmp_path)
    wd = run / "workers" / "inv-0000"
    idx = [json.loads(ln) for ln in open(wd / "obs.idx.jsonl")]
    data = (wd / "obs.zst").read_bytes()
    # the second frame runs past the end of the file: the run's list leaves it out
    (wd / "obs.zst").write_bytes(data[:-100])
    refs, counts = run_games(run)
    assert [seed for _, seed in refs] == [G0] and counts["frames_incomplete"] == 1
    with WorkerReader(wd) as reader:
        assert reader.seeds() == [G0]
        with pytest.raises(BadFrame, match="no frame lies"):
            reader.game(G12)
    # bytes that do not decompress
    e12 = next(e for e in idx if e["seed"] == G12)
    bad = bytearray(data)
    bad[e12["off"] + 40:e12["off"] + 400] = bytes(360)
    (wd / "obs.zst").write_bytes(bytes(bad))
    with WorkerReader(wd) as reader, pytest.raises(BadFrame, match="does not decode"):
        reader.game(G12)
    skipped: Counter = Counter()
    assert [g.seed for g in iter_run_games(run, skipped=skipped)] == [G0]
    assert skipped["frames_set_aside:corrupt"] == 1
    with pytest.raises(BadFrame):
        list(iter_run_games(run))
    # a frame over the reader's bound is not decoded
    (wd / "obs.zst").write_bytes(data)
    (wd / "obs.idx.jsonl").write_text("".join(
        json.dumps(dict(e, rlen=MAX_FRAME_BYTES + 1) if e["seed"] == G12 else e) + "\n" for e in idx))
    with WorkerReader(wd) as reader, pytest.raises(OversizeFrame):
        reader.game(G12)
    # a frame of another game at the index entry
    e0 = next(e for e in idx if e["seed"] == G0)
    (wd / "obs.idx.jsonl").write_text(json.dumps(dict(e0, seed=G12)) + "\n")
    with WorkerReader(wd) as reader, pytest.raises(BadFrame, match="the frame says"):
        reader.game(G12)


if __name__ == "__main__":
    import sys

    cut_fixture(sys.argv[1], sys.argv[2], [int(x) for x in sys.argv[3:]] or [G0, G12])
