"""The generated documentation views: the state of record, the open-items registry, the recipe dump and the
project map (scripts/docs_build.py, scripts/recipe_dump.py, scripts/project_map.py)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import docs_build  # noqa: E402
import docs_index  # noqa: E402
import project_map  # noqa: E402
import recipe_dump  # noqa: E402

READ = {"id": "r-plain", "score": 0.6126, "se": 0.0069, "n_scored": 4998, "paired_delta": -0.0033,
        "paired_se": 0.0072, "t": -0.46, "ref": "big/iter-1", "fork_commit": "abc123"}
STATE = {"as_of": "2026-12-10", "rows": [
    {"id": "ckpt", "thing": "Checkpoint", "value": "`arm/avg`", "reads": [{"label": "plain", "id": "r-plain"}],
     "note": "See [the ADR](docs/decisions/ADR-0002-b.md)."},
    {"id": "pool", "thing": "Card pool", "value": "`cf2c`"}]}
ITEMS = {"destinations": {"soon": "Soon", "user": "The user's call"}, "items": [
    {"id": "O-001", "item": "Count the callbacks.", "source": "ADR-0002", "destination": "soon", "state": "open"},
    {"id": "O-002", "item": "Delete the weights?", "source": "[pass](docs/ops/p.md)", "destination": "user",
     "state": "waiting-user", "note": "About 95 GiB."},
    {"id": "O-003", "item": "Merge the branch.", "source": "ADR-0002", "destination": "soon", "state": "done",
     "note": "Merged."}]}
CLAUDE = """# Anvil

### Now (as of 2026-12-10)

Intro.

- **Research is closed.** See the [plan](docs/design/plan.md) and `iter-405`.
- **Nothing runs.**

### State of record

## Design invariants

- The engine adjudicates every claim.

## Hard conventions
"""
README = """# Anvil

### Milestones

| M | Closed | ADR | Verdict | Carried assets / hazards |
|---|---|---|---|---|
| M0 | 07-04 | [0001](docs/decisions/ADR-0001-a.md) | harness built | the bridge |
| M1 | 07-10 | [0002](docs/decisions/ADR-0002-b.md) | BC agent at 46.8% | the corpus |

## License
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for d in ("docs/data/reads", "docs/data/arms", "docs/decisions"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "docs/data/state.yaml").write_text(yaml.safe_dump(STATE))
    (tmp_path / "docs/data/open-items.yaml").write_text(yaml.safe_dump(ITEMS, sort_keys=False))
    (tmp_path / "docs/data/reads/r-plain.json").write_text(json.dumps(READ))
    (tmp_path / "docs/data/arms/arm.yaml").write_text(yaml.safe_dump({
        "arm": "arm", "adr": "ADR-0002", "rules": [],
        "reads": [{"id": "r-plain", "kind": "paired", "ckpt": "arm/avg", "ref": "big/iter-1", "opponent": "plain heuristic"},
                  {"id": "r-gone", "kind": "h2h", "ckpt": "arm/iter-9", "ref": "ctl/iter-9"}]}))
    (tmp_path / "docs/decisions/ADR-0001-a.md").write_text(
        "# ADR-0001: The first decision\n\n- **Date:** 2026-07-02\n- **Status:** accepted (the user)\n\n## Context\n\n"
        "## Addendum (2026-07-03): an erratum\n")
    (tmp_path / "docs/decisions/ADR-0002-b.md").write_text(
        "# ADR-0002: The second decision\n\n- **Date:** 2026-07-09\n- **Status:** proposed\n"
        "- **Amends:** ADR-0001 (section 2)\n")
    (tmp_path / "CLAUDE.md").write_text(CLAUDE)
    (tmp_path / "README.md").write_text(README)
    return tmp_path


def test_state_view_prints_reads_from_their_records(repo: Path) -> None:
    text = docs_build.render_state(docs_build.load_state(repo), docs_build.load_items(repo), repo)
    assert text.startswith("<!-- GENERATED")
    row = next(line for line in text.splitlines() if line.startswith("| Checkpoint |"))
    assert "**0.6126 ± 0.0069** plain on 4,998 games, paired −0.33 ± 0.72pp over `big/iter-1`" in row
    assert "on the fork commit `abc123`" in row
    assert "[the ADR](../decisions/ADR-0002-b.md)" in row  # root links are rewritten for docs/generated
    assert "- `O-002` Delete the weights? About 95 GiB. Source: [pass](../ops/p.md)." in text
    assert "O-001" not in text  # only what waits on the user rides into CLAUDE.md
    assert "1 open and 0 deferred" in text


def test_state_refuses_an_unknown_key_and_a_missing_read(repo: Path) -> None:
    bad = {**STATE, "rows": [{**STATE["rows"][1], "valeu": "x"}]}
    (repo / "docs/data/state.yaml").write_text(yaml.safe_dump(bad))
    with pytest.raises(SystemExit, match="unknown keys"):
        docs_build.load_state(repo)
    bad = {**STATE, "rows": [{**STATE["rows"][0], "reads": [{"label": "plain", "id": "nope"}]}]}
    (repo / "docs/data/state.yaml").write_text(yaml.safe_dump(bad))
    with pytest.raises(SystemExit, match="no read record nope"):
        docs_build.load_state(repo)


@pytest.mark.parametrize(("patch", "message"), [
    ({"state": "pending"}, "state is one of"),
    ({"destination": "later"}, "no destination later"),
    ({"id": "O-1"}, "three digits"),
    ({"state": "done"}, "what closed it"),
])
def test_items_refuse_a_bad_row(repo: Path, patch: dict, message: str) -> None:
    reg = {**ITEMS, "items": [{**ITEMS["items"][0], **patch}]}
    (repo / "docs/data/open-items.yaml").write_text(yaml.safe_dump(reg, sort_keys=False))
    with pytest.raises(SystemExit, match=message):
        docs_build.load_items(repo)


def test_items_view_groups_by_destination_and_sets_closed_items_apart(repo: Path) -> None:
    text = docs_build.render_items(docs_build.load_items(repo))
    assert "| Soon | 0 | 1 | 0 |" in text and "| The user's call | 1 | 0 | 0 |" in text
    soon, closed = text.index("## Soon"), text.index("## Done or dropped")
    assert soon < text.index("`O-001`") < text.index("## The user's call") < text.index("`O-002`") < closed
    assert text.index("`O-003`") > closed


def test_recipe_rows_keep_flag_strings_as_values() -> None:
    argv = ["--games", "480", "--reask", "--server-args", "--abilities data/abil", "--search-recipe",
            "-search -searchrolls 2 -searchtemp 0.025", "--lr", "1e-5"]
    rows = recipe_dump.flag_rows(argv)
    assert rows == [("--games", "480"), ("--reask", ""), ("--server-args", "--abilities data/abil"),
                    ("--search-recipe", "-search -searchrolls 2 -searchtemp 0.025"), ("--lr", "1e-5")]
    assert recipe_dump.search_rows(rows[3][1]) == [("-search", ""), ("-searchrolls", "2"), ("-searchtemp", "0.025")]
    text = recipe_dump.render({"env": {"X": "1"}, "argv": ["uv", "run", "python", "-m", "mod", "--name", "a", *argv]})
    assert "| `--name` | `a` |" in text and "| `--reask` | set |" in text and "| `-searchrolls` | `2` |" in text
    assert "- `X=1`" in text


def test_recipe_dump_reads_the_arm_script_and_runs_nothing() -> None:
    d = recipe_dump.dump()
    assert d["argv"][:5] == ["uv", "run", "python", "-m", "anvil.training.selfplay"]
    rows = dict(recipe_dump.flag_rows(d["argv"][5:]))
    assert rows["--name"] == "m13-control2" and rows["--search-recipe"].startswith("-search ")
    assert "ANVIL_EXTRA_JVM_OPTS" in d["env"]


def test_map_inline_markdown_and_links() -> None:
    out = project_map.md("**`a<b`** see [the plan](docs/design/p.md#x) and [web](https://e.org) & *more*")
    assert out == ('<b><code>a&lt;b</code></b> see <a href="../design/p.md#x">the plan</a> and '
                   '<a href="https://e.org">web</a> &amp; <i>more</i>')
    assert project_map.href("README.md#milestones", "") == "../../README.md#milestones"


def test_map_adr_rows_read_status_addenda_and_amends(repo: Path) -> None:
    first, second = project_map.adr_rows(repo)
    assert (first["n"], first["title"], first["date"], first["status"], first["addenda"]) == (
        "0001", "The first decision", "2026-07-02", "accepted", 1)
    assert second["status"] == "proposed" and second["amends"] == ["0001"]
    panel = project_map.adr_panel(repo)
    assert 'amended by <a href="../decisions/ADR-0002-b.md">0002</a>' in panel
    assert 'amends <a href="../decisions/ADR-0001-a.md">0001</a>' in panel


def test_map_renders_every_panel_from_its_source(repo: Path) -> None:
    page = project_map.render(repo)
    assert page.startswith("<!DOCTYPE html>\n<!-- GENERATED")
    assert "as of 2026-12-10" in page and "<b>Research is closed.</b>" in page  # Now, from CLAUDE.md
    assert '<div class="k">Card pool</div>' in page  # the state rows
    assert "O-002 · waiting-user" in page and "1 wait on the user, 1 are open and 0 are deferred" in page  # the registry
    assert "O-001" not in page and "O-003" not in page  # printed in full in open-items.md alone
    assert "0.6126 ± 0.0069" in page and "not read" in page  # the ledger: one read on file, one not
    assert "<b>M1</b>" in page and "BC agent at 46.8%" in page  # the milestones, from README.md
    assert "The engine adjudicates every claim." in page  # the invariants
    assert page.index("<b>M1</b>") < page.index("<b>M0</b>")  # newest first


def test_index_hooks_keep_their_links_one_directory_up() -> None:
    hook = "see [ADR](../decisions/ADR-0001-a.md#x), [the plan](m1-plan.md) and [web](https://e.org)"
    assert docs_index.relink(hook) == (
        "see [ADR](decisions/ADR-0001-a.md#x), [the plan](design/m1-plan.md) and [web](https://e.org)")


def test_index_links_resolve() -> None:
    import re  # noqa: PLC0415
    text = (REPO / "docs/README.md").read_text()
    urls = [u.split("#")[0] for u in re.findall(r"\]\(([^)\s]+)\)", text) if not re.match(r"[a-z]+:|#", u)]
    assert urls and not [u for u in urls if not (REPO / "docs" / u).exists()]


def test_committed_views_match_their_sources() -> None:
    """A source was edited and scripts/docs_build.py was not run: the view on disk is stale."""
    for path, text in docs_build.outputs().items():
        assert (REPO / path).read_text() == text, f"{path} is stale; run `uv run python scripts/docs_build.py`"


def test_map_renders_a_report_read_by_its_statistics(repo: Path) -> None:
    (repo / "docs/data/arms/pilot.yaml").write_text(yaml.safe_dump({
        "arm": "pilot", "adr": "ADR-0002", "rules": [],
        "reads": [{"id": "r-recall", "kind": "report", "ckpt": "big/iter-1", "ref": "the plan's 80% bar",
                   "report": "data/runs/recall.json"},
                  {"id": "r-skip", "kind": "report", "ckpt": "big/iter-1", "ref": "r", "report": "data/runs/x.json",
                   "omitted": "the lift was confirmed"}]}))
    (repo / "docs/data/reads/r-recall.json").write_text(json.dumps(
        {"stats": {"weighted_recall": 0.9312, "unserved": 0}, "verdict": "go", "source": ["data/runs/recall.json"]}))
    panel = project_map.ledger_panel(repo)
    li = next(x for x in panel.split("<li>") if "a report against the plan" in x)
    assert 'weighted_recall <b class="num">0.9312</b>; unserved <b class="num">0</b>; verdict go.' in li
    assert "head to head" not in li and "± " not in li
    assert "omitted: the lift was confirmed" in panel
