"""The names and keys of v2's games, their texts, and the tables extended by them (O-142)."""

import json
import sys
import types
from pathlib import Path

import pytest
import torch
from safetensors.torch import load_file, save_file

from anvil.encoder import extend as X
from anvil.v2 import contract as C
from anvil.v2 import encode, store, vocab

FIXTURE = Path(C.__file__).parent / "fixtures"

GIANT = "Name:Bonecrusher Giant\nTypes:Creature Giant\nPT:4/3\nALTERNATE\nName:Stomp\nTypes:Instant Adventure\n"
SUN = "Name:Second Sun\nTypes:Sorcery\nSVar:Y:DB$ Effect | Name$ Suns | Duration$ Permanent\n"


def _raw(*records) -> bytes:
    return b"".join(json.dumps(r, separators=(",", ":")).encode() + b"\n" for r in records)


def _game(**more):
    return {"k": "game", "players": [{"cmd": ["Atraxa"]}, {}], **more}


def test_every_place_the_encoder_reads_a_name_or_a_key_is_swept():
    key = "0123456789abcdef"
    raw = _raw(_game(),
               {"k": "dec", "obs": {"ents": [{"n": "A \"B\" // C", "cho": {"nam": ["Chosen"]}}],
                                    "rest": [{"n": ["X, the Y", "Z"]}]},
                "opts": [{"id": {"sp": "card", "sy": "Named"}}, {"id": {"sp": "color", "sy": "white"}}],
                "abil": [{"h": "f" * 16, "host": "h", "kind": "spell", "txt": "t"}], "ak": key},
               {"k": "ev", "f": {"card": {"n": "After the last ask"}, "ak": "e" * 16}})
    got = vocab.sweep(raw)
    assert set(got.names) == {"Atraxa", 'A "B" // C', "Chosen", "X, the Y", "Z", "Named"}
    assert set(got.keys) == {key}, "a row of the texts' list is no mention, and nothing after the last ask is one"
    assert got.abilities == {"f" * 16: ("h", "spell", "t")}


def test_the_last_ask_is_swept_where_the_frame_ends_with_it():
    assert "Last" in vocab.sweep(_raw(_game(), {"k": "dec", "n": "Last"})).names


class _Met(encode.Encoder):
    def __post_init__(self):
        super().__post_init__()
        self.names, self.keys = set(), set()

    def _name(self, tok, path, name):
        self.names.add(name)
        super()._name(tok, path, name)

    def _abil(self, tok, path, key):
        self.keys.add(key)
        super()._abil(tok, path, key)


def test_the_encoder_meets_no_name_the_sweep_lacks():
    [path] = FIXTURE.glob("*.jsonl")
    records = store.parse_records(path.read_bytes())
    met = _Met(encode.Tables({}, {}))
    for seat in store.read_game(store.Frame("r", "w", 0, records)):
        for pos in seat.positions:
            try:
                met.encode(pos)
            except encode.Unread:
                pass
    got = vocab.sweep(_raw(*records))
    assert met.names and met.names <= set(got.names)


def _texts(tmp_path, abilities=None):
    for i, (pt, kind) in enumerate((("1/1", "Creature Spirit"), ("2/2", "Artifact Creature Spirit"))):
        (tmp_path / f"{i}.txt").write_text(f"Name:Spirit Token\nManaCost:no cost\nTypes:{kind}\nPT:{pt}\nOracle:Flying\n")
    scripts = {"Bonecrusher Giant": GIANT, "Stomp": GIANT}
    return vocab.Texts(scripts.get, tmp_path, abilities or {}, lambda n: SUN if n == "Suns" else None)


def test_a_token_says_only_what_all_its_scripts_agree_on(tmp_path):
    kind, text = _texts(tmp_path).of("Spirit Token")
    assert kind == "token" and "Type: Creature Spirit" in text and "Flying" in text
    assert "Power" not in text and "Artifact" not in text


@pytest.mark.parametrize("name", ["Stomp's Effect", "Airbend Bonecrusher Giant", "Warped Bonecrusher Giant",
                                  "Stomp's Adventure", "Stomp's Heist Effect", "Stomp's Effect's Effect",
                                  "Stomp's Effect — No Spells", "Emblem — Bonecrusher Giant"])
def test_what_is_made_from_a_card_holds_the_cards_text(tmp_path, name):
    kind, text = _texts(tmp_path).of(name)
    assert kind == "made from a card" and text.startswith(f"Name: {name}\n") and "Name: Stomp\n" in text
    assert encode.OTHER_FACE not in text, "a made object's text must not claim the card's other face"


def test_a_name_a_script_gives_and_one_nothing_knows(tmp_path):
    texts = _texts(tmp_path, {"k": ("The Monarch", "trigger", "T:Mode$Phase | TriggerDescription$Draw a card. | X$1\nD:")})
    assert "Second Sun" in texts.of("Suns")[1]
    assert texts.of("The Monarch") == ("engine", "Name: The Monarch\nText: Draw a card.")
    assert texts.of("Amass Effect") == ("engine", "Name: Amass Effect")
    assert texts.of("") == ("nameless", vocab.NAMELESS), "a token that copies a face-down creature"
    assert texts.of("'s Effect") == ("made from a card", f"Name: 's Effect{vocab.MADE_FROM_TITLE}{vocab.NAMELESS}")
    assert texts.of("Nobody's Effect") is None and texts.of("Nothing") is None


def test_an_edition_names_the_cards_it_prints_under_another_name():
    lines = ("[cards]", "1 R Plain Card @An Artist", '365 R Night Card @A B ${"variant": "x"}',
             '284 U Containment Construct @John Tyler ${"flavorName": "Awesome Android"}',
             'F12 Fire // Ice @A B ${"flavorName": "Hot // Cold"}', '7 M Say "Hi" ${"flavorName": "The \\"One\\""}')
    assert vocab.printed_names("\n".join(lines)) == {
        "Awesome Android": "Containment Construct", "Hot // Cold": "Fire // Ice", "Hot": "Fire", "Cold": "Ice",
        'The "One"': 'Say "Hi"'}


def test_a_players_name_is_in_no_ability_text():
    one, two = (f"R:ValidSource$Card.ControlledBy Player.PlayerUID_{i},Emblem.ControlledBy Player.PlayerUID_{i} | V$x\n"
                f"D:Protection:Player.PlayerUID_{i}:Heur-dc-{n}" for i, n in ((0, 864556), (1, 12)))
    assert vocab.ability_text(one) == vocab.ability_text(two)
    assert "| V$x\nD:Protection:the chosen player" in vocab.ability_text(one)


def test_outside_is_what_the_encoder_has_no_row_for():
    tables = encode.Tables({"Fire": 0}, {"a" * 16: 0}, face_row={"Back": 0})
    found = vocab.Found()
    found.names.update(["Fire", "Fire // Ice", "Back", "New"])
    found.keys.update(["a" * 16, "b" * 16, C.FACE_DOWN_KEY])
    assert [set(x) for x in vocab.outside(found, tables)] == [{"New"}, {"b" * 16}]


class _Model:
    """A stand-in for the embedding model: a text's row is a function of the text and `shift`."""

    shift = 0.0

    def __init__(self, *a, **k):
        self.config = types.SimpleNamespace(_commit_hash="rev")
        self.auto_model = self

    def __getitem__(self, i):
        return self

    def encode(self, corpus, **k):
        rows = torch.tensor([[len(t) % 7 + 1.0, sum(map(ord, t)) % 11 + self.shift, 3.0] for t in corpus])
        return torch.nn.functional.normalize(rows, dim=1)


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr("anvil.pool.forge_db.fork_commit", lambda: "0" * 40)      # there need be no fork here
    from anvil.encoder.__main__ import MODELS

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(SentenceTransformer=_Model))
    monkeypatch.setattr(_Model, "shift", 0.0)
    texts = {"b": "Name: b", "a": "Name: a, longer"}
    save_file({"embeddings": _Model().encode(list(texts.values())).to(torch.float16)}, tmp_path / "p-qwen3.safetensors")
    (tmp_path / "p-qwen3.json").write_text(json.dumps(
        {"model": MODELS["qwen3"], "model_revision": "rev", "names": list(texts)}))
    (tmp_path / "p-texts.json").write_text(json.dumps(texts))
    return tmp_path


def test_an_extended_table_keeps_its_bases_rows(base):
    X.extend(base / "p-qwen3", base / "p-v2-qwen3", "names", {"d": "Name: d", "c": "Name: c"}, ["run"])
    old, new = (load_file(base / f"{s}-qwen3.safetensors")["embeddings"] for s in ("p", "p-v2"))
    assert torch.equal(new[:2], old) and new.shape[0] == 4
    meta = json.loads((base / "p-v2-qwen3.json").read_text())
    assert meta["names"] == ["b", "a", "c", "d"] and meta["count"] == 4 and meta["base_count"] == 2
    assert set(json.loads((base / "p-v2-texts.json").read_text())) == {"a", "b", "c", "d"}
    assert torch.equal(new[2:], _Model().encode(["Name: c", "Name: d"]).to(torch.float16))


def test_a_base_that_cannot_be_made_again_is_not_extended(base, monkeypatch):
    monkeypatch.setattr(_Model, "shift", 40.0)
    with pytest.raises(SystemExit, match="cannot be made again"):
        X.extend(base / "p-qwen3", base / "p-v2-qwen3", "names", {"c": "Name: c"}, [])
    assert not (base / "p-v2-qwen3.safetensors").exists()


def test_a_table_is_never_written_over(base):
    with pytest.raises(SystemExit, match="exists"):
        X.extend(base / "p-qwen3", base / "p-qwen3", "names", {"c": "Name: c"}, [])


def test_the_forks_own_files_give_every_kind_of_made_name_its_card():
    from anvil.pool import CARDSFOLDER
    if not CARDSFOLDER.exists():
        pytest.skip("no Forge checkout")
    texts = vocab.Texts.of_fork({})
    for name, card in (("Arvinox, the Mind Flail's Effect", "Mind Flayer, the Shadow"), ("Prisoner Zero", "The Eleventh Hour"),
                       ("Awesome Android's Effect", "Containment Construct"),
                       ("Yuna, Grand Summoner's Effect's Effect", "Yuna, Grand Summoner")):
        got = texts.of(name)
        assert got and got[0] == "made from a card" and f"\nName: {card}\n" in got[1], name


def test_a_collection_needs_the_texts_beside_its_tables(tmp_path):
    import argparse
    import importlib.util

    spec = importlib.util.spec_from_file_location("extend_v2_tables", Path(__file__).parents[1] / "scripts/extend_v2_tables.py")
    assert spec and spec.loader
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    with pytest.raises(SystemExit, match="p-texts.json"):
        tool.collect(argparse.Namespace(cards=str(tmp_path / "p-qwen3"), abilities="", runs=[]))
