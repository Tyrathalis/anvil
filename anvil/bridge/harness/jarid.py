"""Which commit a Forge jar is, and whether it is the checkout's (registry item O-101).

A worker runs in the fork checkout's `forge-gui` directory whatever jar it is given, so a jar of another
commit plays on the checkout's card scripts, AI profiles and strings. The jar names its commit in its
manifest (`Anvil-Commit` and `Anvil-Dirty`, written by the fork's build since M14 Build 1). A snapshot
jar built before that has a `.commit` file beside it. A jar with neither is unnamed, and an unnamed jar is
refused like a jar of another commit: nothing says what it is.

    uv run python -m anvil.bridge.harness.jarid <jar> [--forge-dir <checkout>] [--allow-mismatch]

prints the jar's commit, and with `--forge-dir` exits 3 when the jar is not that checkout's.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

_HASH = re.compile(r"[0-9a-f]{7,40}")


def _manifest(jar: Path) -> dict[str, str]:
    try:
        with zipfile.ZipFile(jar) as z:
            text = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return {}
    # a manifest folds a long line onto continuation lines that start with one space
    text = text.replace("\r\n", "\n").replace("\n ", "")
    out = {}
    for line in text.split("\n"):
        name, sep, value = line.partition(":")
        if sep:
            out[name.strip()] = value.strip()
    return out


def jar_identity(jar: str | Path) -> dict:
    """`commit` (a hash, or None), `dirty` (the jar says its checkout was not clean) and `source`:
    `manifest`, `commit-file`, `bad-commit-file` (a file beside the jar that does not hold a hash, which
    is how a build of uncommitted code is marked) or `unnamed`."""
    jar = Path(jar)
    m = _manifest(jar)
    commit = m.get("Anvil-Commit", "")
    if re.fullmatch(r"[0-9a-f]{40}", commit):
        return {"commit": commit, "dirty": m.get("Anvil-Dirty") != "false", "source": "manifest"}
    beside = jar.with_suffix(".commit")
    if beside.exists():
        text = beside.read_text().strip()
        if _HASH.fullmatch(text):
            return {"commit": text, "dirty": False, "source": "commit-file"}
        return {"commit": None, "dirty": False, "source": "bad-commit-file"}
    return {"commit": None, "dirty": False, "source": "unnamed"}


def same_commit(a: str, b: str) -> bool:
    return bool(a) and bool(b) and (a.startswith(b) or b.startswith(a))


def checkout_commit(forge_dir: str | Path) -> tuple[str, bool]:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(forge_dir), *args], capture_output=True, text=True, check=True).stdout

    return git("rev-parse", "HEAD").strip(), bool(git("status", "--porcelain").strip())


def problem(ident: dict, head: str) -> str | None:
    """Why this jar is not known to be the checkout's, or None when it is. A jar that names no commit
    is a problem too: nothing says what it is, and its games would be recorded as the checkout's."""
    if ident["commit"] is None:
        if ident["source"] == "bad-commit-file":
            return "the .commit file beside the jar does not hold a commit hash, so the jar is no commit's jar"
        return "the jar names no commit in its manifest and has no .commit file beside it"
    if ident["dirty"]:
        return f"the jar was built from a dirty checkout at {ident['commit'][:10]}, so it is no commit's jar"
    if not same_commit(ident["commit"], head):
        return (f"the jar is commit {ident['commit'][:10]} and the checkout its workers would run in is at "
                f"{head[:10]}: it would play on that checkout's card scripts and AI profiles")
    return None


def allowed_by_env() -> bool:
    return os.environ.get("ANVIL_ALLOW_JAR_MISMATCH") == "1"


def provenance(jar: str | Path, forge_dir: str | Path, allow_mismatch: bool = False) -> dict:
    """The fields a run's manifest carries about its engine, or a refusal (`SystemExit`).

    `fork_commit` is the commit of the code that plays the games, which is the jar's when the jar is
    named and the checkout's otherwise. `resources_commit` is the checkout the workers run in. The two
    differ only in a run that was allowed to, and `jar_mismatch` then says why it was a mismatch.
    """
    ident = jar_identity(jar)
    head, dirty = checkout_commit(forge_dir)
    why = problem(ident, head)
    if why and not (allow_mismatch or allowed_by_env()):
        raise SystemExit(
            f"[harness] refused: {why}. Point FORGE_DIR at a worktree at the jar's commit, or pass "
            "--allow-jar-mismatch (or ANVIL_ALLOW_JAR_MISMATCH=1) to run anyway with the mismatch on record"
        )
    if why:
        print(f"[harness] WARNING, allowed: {why}", file=sys.stderr)
    if ident["commit"] is None:
        print(f"[harness] WARNING: the checkout's commit {head[:10]} is recorded as the engine's for {jar}",
              file=sys.stderr)
    named = ident["commit"]
    return {
        "fork_commit": head if named is None or same_commit(named, head) else named,
        "fork_dirty": dirty,
        "jar_commit": named,
        "jar_commit_source": ident["source"],
        "resources_commit": head,
        "jar_mismatch": why,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("jar")
    ap.add_argument("--forge-dir", default=None)
    ap.add_argument("--allow-mismatch", action="store_true")
    a = ap.parse_args()
    ident = jar_identity(a.jar)
    print(f"{ident['commit'] or 'unnamed'}{'+dirty' if ident['dirty'] else ''} ({ident['source']})")
    if a.forge_dir:
        head, _ = checkout_commit(a.forge_dir)
        if (why := problem(ident, head)) and not (a.allow_mismatch or allowed_by_env()):
            print(f"REFUSED: {why}", file=sys.stderr)
            sys.exit(3)


if __name__ == "__main__":
    main()
