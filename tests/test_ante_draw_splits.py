"""The draw-node diagnostic (`scripts/ante_draw_splits.py`; `O-023`), on hand-built games."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import ante_draw_splits as ads  # noqa: E402

from anvil.ante import ledger  # noqa: E402
from anvil.store.trajectories import GameTrajectory  # noqa: E402
from tests.test_ante_shuffle import DECK, LIB0, dec, ent, hand, mark  # noqa: E402

SPLIT_DECK = Counter({"Forest": 29, "Bear": 10, "Fire": 1})


def game(seed: int, draws: list[str], deck_name: str = "A", marks=()) -> GameTrajectory:
    """Seat 0 draws `draws` one a turn, each priced at a draw-step record after an upkeep record."""
    h1 = hand(1, range(101, 108))
    mine = hand(0, range(1, 8))
    decisions, pos = [], 0
    for t, name in enumerate(draws, start=2):
        for ph in ("UPKEEP", "DRAW"):
            if ph == "DRAW":
                mine = mine + [ent(10 + t, name, "hand", 0)]
            d = dec(pos, "chooseSpellAbilityToPlay", 0, t, mine + h1, [LIB0 - (len(mine) - 7), LIB0])
            d["obs"]["glob"]["ph"] = ph
            decisions.append(d)
            pos += 1
    first = dec(-1, "chooseSpellAbilityToPlay", 0, 1, hand(0, range(1, 8)) + h1, [LIB0, LIB0])
    first["obs"]["glob"]["ph"] = "MAIN1"
    header = {"players": [{"deck": deck_name}, {"deck": "B"}], "seed": seed, "g": seed}
    return GameTrajectory(header, [first] + decisions, None, {}, list(marks))


def test_a_row_a_draw_node_with_its_record_its_shuffles_and_the_ledger_on_file():
    t = game(5, ["Forest", "Bear", "Forest"], marks=[mark(1.5, 0)])
    decks = {0: DECK, 1: DECK}
    nodes, _, _ = ledger.extract(t, decks)
    on_file = {"x": {"nodes": [{"cls": n.cls, "p": n.p, "k": n.k, "m": n.dec["m"], "corr": 0.01 * (i + 1)}
                               for i, n in enumerate(nodes)]}}
    rows = ads.node_rows(t, decks, on_file)
    assert [(r["drawn"], r["phase"], r["prev_phase"], r["shuffles"]) for r in rows] == [
        (["Forest"], "DRAW", "UPKEEP", 0), (["Bear"], "DRAW", "UPKEEP", 1), (["Forest"], "DRAW", "UPKEEP", 1)]
    assert [r["corr"]["x"] for r in rows] == [0.01, 0.02, 0.03] and rows[0]["seed"] == 5
    assert sum(rows[0]["pool"].values()) == LIB0 and rows[1]["pool"]["Bear"] == 10
    other = [{**r, "seed": 6, "corr": {"x": 0.04}} for r in rows]
    m, se = ads.mean_line(rows + other, "x")
    assert m == pytest.approx(0.03) and se == pytest.approx(0.01)   # two seeds at 0.02 and 0.04
    on_file["x"]["nodes"][1]["k"] = 2
    with pytest.raises(ValueError, match="its nodes are not this game's"):
        ads.node_rows(t, decks, on_file)


def test_a_split_card_is_in_the_pools_and_is_never_the_card_drawn():
    """The fault the diagnostic found: a decklist names a split card by its first half and a game
    names it in full, so its draw is no node, no later draw of its owner is one, and every pool
    before it holds a card that cannot be the card drawn."""
    decks = {0: SPLIT_DECK, 1: DECK}
    rows = []
    for seed in range(40):
        draws = ["Forest", "Bear", "Fire // Ice", "Forest", "Bear"] if seed % 2 else ["Bear", "Forest", "Forest", "Bear"]
        rows += ads.node_rows(game(seed, draws, "S"), decks)
    assert Counter(len([r for r in rows if r["seed"] == s]) for s in range(40)) == Counter({2: 20, 4: 20})
    table = ads.name_table(rows)
    fire = next(r for r in table if r["name"] == "Fire")
    assert fire["drawn"] == 0 and fire["expected"] == pytest.approx(sum(1 / sum(r["pool"].values()) for r in rows))
    assert "Fire // Ice" not in {r["name"] for r in table}
    has = {"Forest": False, "Bear": False, "Fire": True}
    got = ads.attribute_excess(rows, has)
    assert got["n"] == len(rows) and got["excess"] == pytest.approx(-fire["expected"])
    text = "\n".join(ads.report(rows, [], {"Forest": True, "Bear": False, "Fire": False}, {"Fire": "Fire // Ice"},
                                {"S": SPLIT_DECK, "B": DECK}, min_n=1))
    assert "<- a split card, in games as 'Fire // Ice'" in text and "1 of 2 decklists name a split card" in text


def test_the_land_test_is_the_hypergeometric_one():
    decks = {0: DECK, 1: DECK}
    rows = []
    for seed in range(30):
        rows += ads.node_rows(game(seed, ["Forest", "Forest", "Bear"]), decks)
    got = ads.attribute_excess(rows, {"Forest": True, "Bear": False})
    want = sum((1 if r["drawn"] == ["Forest"] else 0) - r["pool"].get("Forest", 0) / sum(r["pool"].values()) for r in rows)
    var = sum((f := r["pool"].get("Forest", 0) / sum(r["pool"].values())) * (1 - f) for r in rows)
    assert got["excess"] == pytest.approx(want) and got["z_exact"] == pytest.approx(want / var**0.5)
    assert ads.attribute_excess(rows, {"Forest": True}) is None          # a name with no fact leaves its nodes out


def test_card_facts_reads_lands_and_split_cards_from_the_engines_scripts(tmp_path):
    (tmp_path / "f").mkdir()
    (tmp_path / "f/fire_ice.txt").write_text("Name:Fire\nTypes:Instant\nAlternateMode: Split\n\nALTERNATE\n\nName:Ice\nTypes:Instant\n")
    (tmp_path / "f/forest.txt").write_text("Name:Forest\nTypes:Basic Land Forest\n")
    (tmp_path / "f/delver.txt").write_text("Name:Delver of Secrets\nTypes:Creature Human\nAlternateMode:DoubleFaced\n\nALTERNATE\n\nName:Insectile Aberration\nTypes:Creature\n")
    land, split = ads.card_facts(tmp_path)
    assert land == {"Fire": False, "Forest": True, "Delver of Secrets": False} and split == {"Fire": "Fire // Ice"}
