"""Write every generated documentation view from its one source (a utility; docs/data/README.md).

  docs/data/state.yaml       -> docs/generated/state-of-record.md  (CLAUDE.md imports it)
  docs/data/open-items.yaml  -> docs/generated/open-items.md       (and the waits in the file above)
  scripts/m13_arms.sh        -> docs/generated/recipe-of-record.md (scripts/recipe_dump.py)
  all of the above, CLAUDE.md's Now block, the arm and read records and the ADR files
                             -> docs/generated/project-map.html    (scripts/project_map.py)
  docs/design/*.md headers   -> docs/README.md                     (scripts/docs_index.py)

A generated file is never edited: change its source and run this script. `--check` writes nothing and exits 1
when a view on disk differs from what its source gives, so a stale view cannot be committed by silence.

Usage:
  uv run python scripts/docs_build.py            # write the views
  uv run python scripts/docs_build.py --check    # verify only
  uv run python scripts/docs_build.py --items m14-build1   # print the open items of one destination
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
STATE = "docs/data/state.yaml"
ITEMS = "docs/data/open-items.yaml"
STATE_KEYS = {"id", "thing", "value", "reads", "note"}
ITEM_KEYS = {"id", "item", "source", "destination", "state", "note"}
ITEM_STATES = ("open", "waiting-user", "deferred", "done", "dropped")
LIVE = ("waiting-user", "open", "deferred")


def check_keys(what: str, row: dict, allowed: set[str], required: set[str]) -> None:
    extra, missing = set(row) - allowed, required - set(row)
    if extra or missing:
        raise SystemExit(f"{what}: unknown keys {sorted(extra)}, missing keys {sorted(missing)}")


def load_state(repo: Path = REPO) -> dict:
    state = yaml.safe_load((repo / STATE).read_text())
    check_keys(STATE, state, {"as_of", "rows"}, {"as_of", "rows"})
    seen = set()
    for row in state["rows"]:
        check_keys(f"state row {row.get('id')}", row, STATE_KEYS, {"id", "thing", "value"})
        if row["id"] in seen:
            raise SystemExit(f"state row {row['id']}: the id is used twice")
        seen.add(row["id"])
        for ref in row.get("reads") or []:
            check_keys(f"state row {row['id']}, a read", ref, {"label", "id"}, {"label", "id"})
            if not (repo / "docs/data/reads" / f"{ref['id']}.json").exists():
                raise SystemExit(f"state row {row['id']}: no read record {ref['id']}")
    return state


def load_items(repo: Path = REPO) -> dict:
    reg = yaml.safe_load((repo / ITEMS).read_text())
    check_keys(ITEMS, reg, {"destinations", "items"}, {"destinations", "items"})
    seen = set()
    for it in reg["items"]:
        check_keys(f"open item {it.get('id')}", it, ITEM_KEYS, ITEM_KEYS - {"note"})
        if not re.fullmatch(r"O-\d{3}", it["id"]) or it["id"] in seen:
            raise SystemExit(f"open item {it['id']}: an id is O- and three digits, used once")
        seen.add(it["id"])
        if it["state"] not in ITEM_STATES:
            raise SystemExit(f"open item {it['id']}: state is one of {', '.join(ITEM_STATES)}")
        if it["destination"] not in reg["destinations"]:
            raise SystemExit(f"open item {it['id']}: no destination {it['destination']}")
        if it["state"] in ("done", "dropped") and not it.get("note"):
            raise SystemExit(f"open item {it['id']}: a {it['state']} item says in its note what closed it")
    return reg


def relink(text: str, prefix: str) -> str:
    """Sources write links from the repository root (`docs/...`); a view under docs/ takes its own prefix."""
    return re.sub(r"\]\(docs/", f"]({prefix}", text)


def read_phrase(ref: dict, repo: Path = REPO) -> str:
    """One read as a clause: its score, uncertainty and basis, and its pairing when it has one."""
    r = json.loads((repo / "docs/data/reads" / f"{ref['id']}.json").read_text())
    s = f"**{r['score']:.4f} ± {r['se']:.4f}** {ref['label']} on {r['n_scored']:,} games"
    if r.get("paired_delta") is not None:
        delta = f"{100 * r['paired_delta']:+.2f}".replace("-", "−")
        s += f", paired {delta} ± {100 * r['paired_se']:.2f}pp over `{r['ref']}`"
    return s


def state_cell(row: dict, repo: Path = REPO) -> str:
    """A state row's value cell: the value, its reads printed from their records, and the note."""
    parts = [f"**{row['value']}**."]
    refs = row.get("reads") or []
    if refs:
        pins = {json.loads((repo / "docs/data/reads" / f"{x['id']}.json").read_text()).get("fork_commit") for x in refs}
        where = f" on the fork commit `{pins.pop()}`" if len(pins) == 1 and None not in pins else ""
        parts.append(f"It reads{where}: " + "; ".join(read_phrase(x, repo) for x in refs) + ".")
    if row.get("note"):
        parts.append(" ".join(str(row["note"]).split()))
    return " ".join(parts)


def waits(reg: dict) -> list[dict]:
    return [it for it in reg["items"] if it["state"] == "waiting-user"]


def render_state(state: dict, reg: dict, repo: Path = REPO) -> str:
    lines = [
        f"<!-- GENERATED by scripts/docs_build.py from {STATE} and {ITEMS}. Do not edit. -->",
        f"# State of record and waits on the user (generated; as of {state['as_of']})",
        "",
        "Change a row in [state.yaml](../data/state.yaml) or an item in [open-items.yaml](../data/open-items.yaml), "
        "then run `uv run python scripts/docs_build.py`. A figure printed with its game count comes from a read "
        "record under `docs/data/reads/`.",
        "",
        "| Thing | Value |",
        "|---|---|",
    ]
    lines += [f"| {row['thing']} | {relink(state_cell(row, repo), '../')} |" for row in state["rows"]]
    lines += ["", "## Waits on the user", ""]
    w = waits(reg)
    for it in w:
        note = f" {it['note']}" if it.get("note") else ""
        lines.append(f"- `{it['id']}` {relink(it['item'], '../')}{note} Source: {relink(it['source'], '../')}.")
    if not w:
        lines.append("Nothing waits on the user.")
    counts = {s: sum(it["state"] == s for it in reg["items"]) for s in ITEM_STATES}
    lines += [
        "",
        f"The registry holds {counts['open']} open and {counts['deferred']} deferred items beside these; "
        "they are in [open-items.md](open-items.md) by destination.",
        "",
    ]
    return "\n".join(lines)


def item_row(it: dict) -> str:
    cells = [f"`{it['id']}`", it["item"], it["source"], it["state"], it.get("note") or ""]
    return "| " + " | ".join(relink(str(c).replace("|", "\\|"), "../") for c in cells) + " |"


def render_items(reg: dict) -> str:
    items = reg["items"]
    lines = [
        f"<!-- GENERATED by scripts/docs_build.py from {ITEMS}. Do not edit. -->",
        "# Open items, by destination (generated)",
        "",
        "Every open, waiting or deferred item of the project, from [open-items.yaml](../data/open-items.yaml). "
        "To raise, route or close an item, edit that file and run `uv run python scripts/docs_build.py`.",
        "",
        "| Destination | Waiting on the user | Open | Deferred |",
        "|---|---|---|---|",
    ]
    for key, label in reg["destinations"].items():
        n = [sum(it["destination"] == key and it["state"] == s for it in items) for s in LIVE]
        if any(n):
            lines.append(f"| {label} | {n[0]} | {n[1]} | {n[2]} |")
    for key, label in reg["destinations"].items():
        rows = sorted((it for it in items if it["destination"] == key and it["state"] in LIVE),
                      key=lambda it: (LIVE.index(it["state"]), it["id"]))
        if rows:
            lines += ["", f"## {label}", "", "| Id | Item | Source | State | Note |", "|---|---|---|---|---|"]
            lines += [item_row(it) for it in rows]
    closed = [it for it in items if it["state"] not in LIVE]
    if closed:
        lines += ["", "## Done or dropped since the last milestone close", "",
                  "| Id | Item | Source | State | Note |", "|---|---|---|---|---|"]
        lines += [item_row(it) for it in closed]
    return "\n".join(lines) + "\n"


def outputs(repo: Path = REPO) -> dict[str, str]:
    """Every generated view this script owns, as {path from the repository root: text}."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import project_map  # noqa: PLC0415
    import recipe_dump  # noqa: PLC0415

    state, reg = load_state(repo), load_items(repo)
    return {
        "docs/generated/state-of-record.md": render_state(state, reg, repo),
        "docs/generated/open-items.md": render_items(reg),
        "docs/generated/recipe-of-record.md": recipe_dump.render(),
        "docs/generated/project-map.html": project_map.render(repo),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 when a view is stale")
    ap.add_argument("--items", metavar="DESTINATION", help="print the live items of one destination and exit")
    args = ap.parse_args()
    if args.items:
        reg = load_items()
        if args.items not in reg["destinations"]:
            raise SystemExit(f"destinations: {', '.join(reg['destinations'])}")
        for it in reg["items"]:
            if it["destination"] == args.items and it["state"] in LIVE:
                print(f"{it['id']}  [{it['state']}]  {it['item']}")
        return
    stale = []
    for path, text in outputs().items():
        out = REPO / path
        if out.exists() and out.read_text() == text:
            continue
        stale.append(path)
        if not args.check:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text)
            print(f"wrote {path}")
    # The index carries its run date, so it is rewritten only when its content is stale.
    index_cmd = [sys.executable, str(REPO / "scripts/docs_index.py")]
    index = subprocess.run([*index_cmd, "--check"], capture_output=True, text=True)
    if args.check:
        if stale or index.returncode:
            raise SystemExit(f"stale views: {', '.join(stale) or 'docs/README.md'}; run scripts/docs_build.py")
        print("every generated view matches its source")
    elif index.returncode and subprocess.run(index_cmd).returncode:
        raise SystemExit("scripts/docs_index.py failed")


if __name__ == "__main__":
    main()
