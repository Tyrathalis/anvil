"""Offline tests for the precon pool pipeline (anvil.pool.precon): the deck
file reader, the build's outputs, and the rule that a build writes into its
own slot and never moves the Duel Commander pool's pin. No fork checkout."""

import json

import pytest

from anvil.pool import forge_db
from anvil.pool.precon import STORE_SUBDIR
from anvil.pool.precon.build import build
from anvil.pool.precon.decklist import ShapeError, card_name, parse_dck

DCK = "\r\n".join(
    [
        "[metadata]",
        "Name=Test Deck [TST] [2011]",
        "Set=TST",
        "[Commander]",
        "1 Ghave, Guru of Spores|COM",
        "[Main]",
        "1 Fire // Ice|TST",
        "1 Sol Ring+|TST|2",
        "40 Forest|TST|1",
        "57 Forest|TST|2",
        "[Sideboard][metadata]",
        "",
    ]
)

UNIVERSE = {
    forge_db.normalize(n): n
    for n in ("Ghave, Guru of Spores", "Fire", "Ice", "Sol Ring", "Forest", "Zedruu the Greathearted")
}
HINTS = {
    forge_db.normalize("Ghave, Guru of Spores"): ["RemoveDeck:All"],
    forge_db.normalize("Fire"): ["RemoveDeck:Random"],
}


def test_card_name_drops_printing_and_foil_mark():
    assert card_name("Sol Ring|C21|2") == "Sol Ring"
    assert card_name("Sol Ring+|C21") == "Sol Ring"
    assert card_name("Fire // Ice") == "Fire // Ice"


def test_parse_dck_reads_forge_files():
    deck = parse_dck(DCK)
    assert deck.commanders == ["Ghave, Guru of Spores"]
    assert deck.size == 100
    assert deck.metadata["name"] == "Test Deck [TST] [2011]"
    assert deck.names == ["Ghave, Guru of Spores", "Fire // Ice", "Sol Ring", "Forest"]


@pytest.mark.parametrize(
    "mutation, match",
    [
        (DCK.replace("57 Forest", "56 Forest"), "99 cards"),
        (DCK.replace("[Commander]\r\n1 Ghave, Guru of Spores|COM\r\n", ""), "command zone"),
        (DCK.replace("[Sideboard][metadata]", "[Sideboard]\r\n1 Sol Ring"), "does not deal"),
        (DCK.replace("1 Sol Ring+|TST|2", "Sol Ring"), "unparseable"),
    ],
)
def test_parse_dck_shape_violations(mutation, match):
    with pytest.raises(ShapeError, match=match):
        parse_dck(mutation)


def test_parse_ai_hints():
    script = "Name:Ghave, Guru of Spores\nAI:RemoveDeck:All\nAI:RemoveDeck:Random\nOracle:AI:not a hint\n"
    assert forge_db.parse_ai_hints(script) == ["RemoveDeck:All", "RemoveDeck:Random"]
    assert forge_db.parse_ai_hints("Name:Sol Ring\n") == []


@pytest.fixture
def source(tmp_path, monkeypatch):
    monkeypatch.setattr(forge_db, "load_names", lambda: UNIVERSE)
    monkeypatch.setattr(forge_db, "load_ai_hints", lambda: HINTS)
    monkeypatch.setattr(forge_db, "fork_commit", lambda: "f" * 40)
    src = tmp_path / "bench"
    (src / "decks").mkdir(parents=True)
    (src / "decks" / "pc-000.dck").write_bytes(DCK.encode())
    (src / "decks" / "pc-001.dck").write_bytes(
        DCK.replace("Ghave, Guru of Spores", "Zedruu the Greathearted")
        .replace("1 Sol Ring+|TST|2", "1 Card Forge Never Scripted|TST")
        .encode()
    )
    (src / "deck-map.json").write_text(
        json.dumps(
            {
                "pc-000.dck": {"name": "Test Deck [TST] [2011]", "year": 2011},
                "pc-001.dck": {"name": "Other Deck [TST] [2013]", "year": 2013},
            }
        )
    )
    return src


def test_build_writes_its_own_slot_and_leaves_the_live_pin(source, tmp_path):
    """The Duel Commander pool lives in the pool root with its `CURRENT`; the
    precon slot is a folder under it. A precon build changes no file of the
    root."""
    root = tmp_path / "pool"
    root.mkdir()
    (root / "CURRENT").write_text("cf2ca6ba\n")
    (root / "pool-cf2ca6ba.json").write_text(json.dumps({"format": "duel-commander"}))
    before = {p.name: p.read_bytes() for p in root.iterdir()}

    out = build(source, out_dir=root / "precon")

    assert {p.name: p.read_bytes() for p in root.iterdir() if p.is_file()} == before
    slot = root / "precon"
    version = out["pool_version"]
    assert (slot / "CURRENT").read_text() == version + "\n"
    manifest = json.loads((slot / f"pool-{version}.json").read_text())
    assert manifest["format"] == "commander-precon" and manifest["banlist"] == {"fetched": "none"}
    # a split card is pooled by its first face, a foil mark and a printing are dropped
    assert sorted(manifest["pool"]) == ["Fire", "Forest", "Ghave, Guru of Spores", "Sol Ring"]
    assert manifest["pool"]["Fire"] == {"sources": ["pc-000"], "first_seen": "2011"}
    # the deck keeps its bytes and is named with the store folder the harness passes to the worker
    (deck,) = manifest["decks"]
    assert deck["file"] == f"{STORE_SUBDIR}/pc-000.dck" and deck["year"] == 2011
    assert (slot / "decks" / STORE_SUBDIR / "pc-000.dck").read_bytes() == DCK.encode()
    # the deck with a card Forge has no script for is excluded by name, never dropped silently
    (gone,) = manifest["excluded"]
    assert gone["deck_id"] == "pc-001" and "Card Forge Never Scripted" in gone["reason"]
    assert not (slot / "decks" / STORE_SUBDIR / "pc-001.dck").exists()
    check = json.loads((slot / f"card-check-{version}.json").read_text())
    assert check["no_script"] == {"Card Forge Never Scripted": ["pc-001"]}
    assert check["ai_hints"]["RemoveDeck:All"] == {"Ghave, Guru of Spores": ["pc-000"]}
    assert check["ai_hints"]["RemoveDeck:Random"] == {"Fire": ["pc-000"]}
    assert "pc-000 (Test Deck [TST] [2011]): Ghave, Guru of Spores" in (
        slot / f"report-{version}.md"
    ).read_text()


def test_build_is_deterministic_and_no_pin_keeps_the_pin(source, tmp_path):
    slot = tmp_path / "pool" / "precon"
    first = build(source, out_dir=slot)
    (slot / "CURRENT").write_text("held0000\n")
    again = build(source, out_dir=slot, pin=False)
    assert again["pool_version"] == first["pool_version"]
    assert (slot / "CURRENT").read_text() == "held0000\n"


def test_build_refuses_another_formats_folder(source, tmp_path):
    """Pointed at the Duel Commander pool's folder, a precon build would move
    the pin every run resolves. It refuses before it writes."""
    root = tmp_path / "pool"
    root.mkdir()
    (root / "CURRENT").write_text("cf2ca6ba\n")
    (root / "pool-cf2ca6ba.json").write_text(json.dumps({"format": "duel-commander"}))
    with pytest.raises(SystemExit, match="another format"):
        build(source, out_dir=root)
    assert (root / "CURRENT").read_text() == "cf2ca6ba\n"
    assert sorted(p.name for p in root.iterdir()) == ["CURRENT", "pool-cf2ca6ba.json"]


def test_installed_decks_verify_through_the_store_folder(source, tmp_path):
    from anvil.pool import verify_installed_decks

    slot = tmp_path / "pool" / "precon"
    out = build(source, out_dir=slot)
    manifest = json.loads((slot / f"pool-{out['pool_version']}.json").read_text())
    store = tmp_path / "store"
    (store / STORE_SUBDIR).mkdir(parents=True)
    files = [d["file"] for d in manifest["decks"]]
    assert verify_installed_decks(files, decks_out_dir=slot / "decks", installed_dir=store)
    (store / STORE_SUBDIR / "pc-000.dck").write_bytes(DCK.encode())
    assert verify_installed_decks(files, decks_out_dir=slot / "decks", installed_dir=store) == []
