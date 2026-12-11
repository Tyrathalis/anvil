"""The census reader finds a run's files in either form (registry O-058)."""

import zstandard

from anvil.store.census import census_files, census_lines


def test_census_files_and_lines_read_both_forms(tmp_path):
    plain = tmp_path / "workers" / "inv-0000"
    packed = tmp_path / "workers" / "inv-0001"
    plain.mkdir(parents=True)
    packed.mkdir(parents=True)
    (plain / "census.jsonl").write_text('{"m":"a"}\n{"m":"b"}\n')
    (packed / "census.jsonl.zst").write_bytes(zstandard.ZstdCompressor().compress(b'{"m":"c"}\n'))
    files = census_files(tmp_path)
    assert [f.name for f in files] == ["census.jsonl", "census.jsonl.zst"]
    assert [ln for f in files for ln in census_lines(f)] == ['{"m":"a"}\n', '{"m":"b"}\n', '{"m":"c"}\n']


def test_an_uncompressed_file_wins_beside_its_compressed_copy(tmp_path):
    w = tmp_path / "workers" / "inv-0000"
    w.mkdir(parents=True)
    (w / "census.jsonl").write_text("{}\n")
    (w / "census.jsonl.zst").write_bytes(zstandard.ZstdCompressor().compress(b"{}\n"))
    assert [f.name for f in census_files(tmp_path)] == ["census.jsonl"]
