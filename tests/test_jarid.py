"""The jar's identity and the check that it is the checkout's (O-101)."""

import zipfile

import pytest

from anvil.bridge.harness import jarid
from anvil.bridge.harness.jarid import jar_identity, problem, provenance, same_commit

A = "29461f068dd54320f76358aed600f80e27eca72c"
B = "08a27b571b7435ea98503fc2ba0a36357ea65c66"


def _jar(path, manifest: str | None):
    with zipfile.ZipFile(path, "w") as z:
        if manifest is not None:
            z.writestr("META-INF/MANIFEST.MF", manifest)
        z.writestr("forge/x.class", b"")
    return path


def test_a_manifest_names_the_commit_and_whether_the_checkout_was_clean(tmp_path):
    clean = _jar(tmp_path / "a.jar", f"Manifest-Version: 1.0\r\nAnvil-Commit: {A}\r\nAnvil-Dirty: false\r\n")
    assert jar_identity(clean) == {"commit": A, "dirty": False, "source": "manifest"}
    dirty = _jar(tmp_path / "b.jar", f"Manifest-Version: 1.0\r\nAnvil-Commit: {A}\r\nAnvil-Dirty: true\r\n")
    assert jar_identity(dirty)["dirty"] is True
    # a build that could not ask git says so, and the jar is treated as not clean
    unknown = _jar(tmp_path / "c.jar", f"Anvil-Commit: {A}\r\nAnvil-Dirty: unknown\r\n")
    assert jar_identity(unknown)["dirty"] is True


def test_a_folded_manifest_line_is_read_whole(tmp_path):
    folded = f"Add-Opens: java.base/java.util\r\n  java.base/java.lang\r\nAnvil-Commit: {A[:30]}\r\n {A[30:]}\r\nAnvil-Dirty: false\r\n"
    assert jar_identity(_jar(tmp_path / "a.jar", folded))["commit"] == A


def test_a_snapshot_jar_is_named_by_the_file_beside_it(tmp_path):
    jar = _jar(tmp_path / "old.jar", "Manifest-Version: 1.0\r\n")
    assert jar_identity(jar) == {"commit": None, "dirty": False, "source": "unnamed"}
    (tmp_path / "old.commit").write_text(B + "\n")
    assert jar_identity(jar) == {"commit": B, "dirty": False, "source": "commit-file"}
    # a note that is not a hash marks a build of no commit, and is told apart from no file at all
    (tmp_path / "old.commit").write_text("08a27b571b+sort(uncommitted)\n")
    assert jar_identity(jar) == {"commit": None, "dirty": False, "source": "bad-commit-file"}
    assert "does not hold a commit hash" in (problem(jar_identity(jar), B) or "")
    # the manifest wins over the file
    named = _jar(tmp_path / "new.jar", f"Anvil-Commit: {A}\r\nAnvil-Dirty: false\r\n")
    (tmp_path / "new.commit").write_text(B)
    assert jar_identity(named)["commit"] == A


def test_a_jar_of_another_commit_or_of_a_dirty_checkout_is_a_problem():
    ok = {"commit": A, "dirty": False, "source": "manifest"}
    assert problem(ok, A) is None
    assert "would play on that checkout's card scripts" in (problem(ok, B) or "")
    assert "dirty" in (problem({"commit": A, "dirty": True, "source": "manifest"}, A) or "")
    # an unnamed jar is refused too: its games would be recorded as the checkout's
    assert "names no commit" in (problem({"commit": None, "dirty": False, "source": "unnamed"}, A) or "")
    # a short hash in a .commit file is compared as a prefix
    assert problem({"commit": B[:10], "dirty": False, "source": "commit-file"}, B) is None
    assert same_commit(B[:10], B) and not same_commit("", B) and not same_commit(A[:10], B)


def test_a_run_records_the_jars_commit_and_the_checkouts_and_refuses_a_mismatch(tmp_path, monkeypatch):
    monkeypatch.delenv("ANVIL_ALLOW_JAR_MISMATCH", raising=False)
    monkeypatch.setattr(jarid, "checkout_commit", lambda _dir: (B, False))
    mine = _jar(tmp_path / "mine.jar", f"Anvil-Commit: {B}\r\nAnvil-Dirty: false\r\n")
    assert provenance(mine, tmp_path) == {
        "fork_commit": B, "fork_dirty": False, "jar_commit": B, "jar_commit_source": "manifest",
        "resources_commit": B, "jar_mismatch": None,
    }
    other = _jar(tmp_path / "other.jar", f"Anvil-Commit: {A}\r\nAnvil-Dirty: false\r\n")
    with pytest.raises(SystemExit, match="refused"):
        provenance(other, tmp_path)
    # allowed, the games are the jar's commit's and the mismatch is on the record
    got = provenance(other, tmp_path, allow_mismatch=True)
    assert got["fork_commit"] == A and got["resources_commit"] == B and "card scripts" in got["jar_mismatch"]
    monkeypatch.setenv("ANVIL_ALLOW_JAR_MISMATCH", "1")
    assert provenance(other, tmp_path)["jar_mismatch"]
    monkeypatch.delenv("ANVIL_ALLOW_JAR_MISMATCH")
    # an unnamed jar is refused; allowed, it runs as the checkout's with the reason on the record
    old = _jar(tmp_path / "old.jar", "Manifest-Version: 1.0\r\n")
    with pytest.raises(SystemExit, match="names no commit"):
        provenance(old, tmp_path)
    got = provenance(old, tmp_path, allow_mismatch=True)
    assert got["fork_commit"] == B and got["jar_commit"] is None and got["jar_commit_source"] == "unnamed"
    assert "names no commit" in got["jar_mismatch"]
    # a short hash beside a snapshot jar is the checkout's full hash on the record
    (tmp_path / "old.commit").write_text(B[:10])
    assert provenance(old, tmp_path)["fork_commit"] == B
