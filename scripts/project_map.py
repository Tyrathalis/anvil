"""The project map, generated: one self-contained page for a narrow screen (a utility; docs/data/README.md).

Every panel is printed from a source that already exists, and nothing on the page is written by hand:

  Now                CLAUDE.md, the "### Now" block
  State of record    docs/data/state.yaml and the read records it names
  Open items         docs/data/open-items.yaml
  Run ledger         docs/data/arms/*.yaml and docs/data/reads/*.json
  Milestones         README.md, the "### Milestones" table
  Decision record    docs/decisions/ADR-*.md: each file's title, date, status, addenda and `Amends:` line
  Design invariants  CLAUDE.md, the "## Design invariants" list

The page carries no build time, so it changes only when a source does. scripts/docs_build.py writes it to
docs/generated/project-map.html.

Usage:
  uv run python scripts/project_map.py > /tmp/map.html     # print the page
  uv run python scripts/docs_build.py                      # write every generated view, this one included
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import docs_build  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = "docs/generated"
ARCHIVE = "docs/project-map-archive-2026-12-10.html"

CSS = """
:root { --bg:#faf8f4; --fg:#1c1a17; --muted:#6b665e; --line:#e2ddd3; --card:#fff; --accent:#a4501e;
        --code:#f0ece4; --done:#2e7d4f; --wait:#b3403a; --off:#8a8378; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#16140f; --fg:#e8e4da; --muted:#9a9384; --line:#33302a; --card:#1f1c16; --accent:#e08b4e;
          --code:#26231d; --done:#6fbf8f; --wait:#e0766f; --off:#7a7469; } }
* { box-sizing: border-box; }
body { margin:0; padding:1rem .8rem 3rem; font:16px/1.5 Georgia,"Times New Roman",serif; background:var(--bg);
       color:var(--fg); overflow-wrap:anywhere; }
main { max-width:46rem; margin:0 auto; }
h1,h2,h3,summary,.k,nav { font-family:Futura,"Century Gothic","Avenir Next",sans-serif; line-height:1.25; }
h1 { font-size:1.7rem; margin:0; }
h2 { font-size:1.2rem; margin:2rem 0 .6rem; border-bottom:2px solid var(--line); padding-bottom:.25rem; }
h3 { font-size:1rem; margin:1rem 0 .3rem; }
p { margin:.45rem 0; }
.sub { color:var(--muted); font-size:.9rem; }
a { color:var(--accent); }
code { font:.84em/1.4 ui-monospace,Menlo,Consolas,monospace; background:var(--code); padding:.06em .3em;
       border-radius:4px; }
nav { display:flex; flex-wrap:wrap; gap:.4rem; margin:.8rem 0; font-size:.85rem; }
nav a { border:1px solid var(--line); border-radius:999px; padding:.25em .7em; text-decoration:none;
        background:var(--card); }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:.7rem .9rem;
        margin:.6rem 0; }
.now { border-left:4px solid var(--accent); }
.k { font-size:.75rem; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }
.pill { display:inline-block; font:.72rem/1 Futura,"Century Gothic",sans-serif; letter-spacing:.04em;
        padding:.25em .55em; border-radius:999px; border:1px solid currentColor; white-space:nowrap; }
.pill.open { color:var(--accent); } .pill.waiting-user { color:var(--wait); }
.pill.done, .pill.accepted { color:var(--done); } .pill.deferred, .pill.dropped, .pill.other { color:var(--off); }
details { border:1px solid var(--line); border-radius:10px; background:var(--card); margin:.6rem 0;
          padding:.1rem .9rem; }
summary { cursor:pointer; padding:.55rem 0; }
ul.plain { list-style:none; padding:0; margin:.3rem 0; }
ul.plain li { padding:.5rem 0; border-top:1px solid var(--line); }
ul.plain li:first-child { border-top:0; }
.num { font-variant-numeric:tabular-nums; white-space:nowrap; }
"""


def href(url: str, base: str) -> str:
    """A link written in a file under `base` (a directory from the repository root), as this page needs it."""
    if re.match(r"[a-z]+:|#", url):
        return url
    path, _, frag = url.partition("#")
    rel = os.path.relpath(os.path.normpath(os.path.join(base, path)), OUT_DIR)
    return rel + (f"#{frag}" if frag else "")


def md(text: str, base: str = "") -> str:
    """Inline markdown to HTML: code spans, bold, emphasis and links. `base` is the directory of the source file."""
    codes: list[str] = []

    def stash(m: re.Match) -> str:
        codes.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00{len(codes) - 1}\x00"

    s = html.escape(re.sub(r"`([^`]*)`", stash, text), quote=False)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: f'<a href="{html.escape(href(m.group(2), base))}">{m.group(1)}</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*?)\*(?![\w*])", r"<i>\1</i>", s)
    return re.sub(r"\x00(\d+)\x00", lambda m: codes[int(m.group(1))], s)


def section(text: str, start: str, stop: str) -> list[str]:
    """The lines of `text` after the first line that starts with `start`, up to the next line that starts with `stop`."""
    lines = text.splitlines()
    i = next(n for n, line in enumerate(lines) if line.startswith(start))
    j = next((n for n in range(i + 1, len(lines)) if lines[n].startswith(stop)), len(lines))
    return lines[i:j]


def now_panel(claude: str) -> str:
    block = section(claude, "### Now", "### ")
    as_of = re.search(r"\(as of ([^)]+)\)", block[0])
    out = [f'<h2 id="now">Now <span class="sub">as of {html.escape(as_of.group(1)) if as_of else "?"}</span></h2>',
           '<p class="sub">Printed from the Now block of <a href="../../CLAUDE.md">CLAUDE.md</a>, which is the state of record.</p>']
    out += [f'<div class="card now">{md(line[2:])}</div>' for line in block[1:] if line.startswith("- ")]
    return "\n".join(out)


def state_panel(state: dict, repo: Path) -> str:
    out = [f'<h2 id="state">State of record <span class="sub">as of {state["as_of"]}</span></h2>']
    for row in state["rows"]:
        out.append(f'<div class="card"><div class="k">{html.escape(row["thing"])}</div>{md(docs_build.state_cell(row, repo))}</div>')
    return "\n".join(out)


def item_li(it: dict) -> str:
    note = f" {md(str(it['note']))}" if it.get("note") else ""
    return (f'<li><span class="pill {it["state"]}">{it["id"]} · {it["state"]}</span> {md(it["item"])}{note} '
            f'<span class="sub">Source: {md(it["source"])}.</span></li>')


def items_panel(reg: dict) -> str:
    items, live = reg["items"], docs_build.LIVE
    n = {s: sum(it["state"] == s for it in items) for s in docs_build.ITEM_STATES}
    out = ['<h2 id="open">Open items</h2>',
           f'<p class="sub">{n["waiting-user"]} wait on the user, {n["open"]} are open and {n["deferred"]} are deferred. '
           'The registry is <a href="../data/open-items.yaml">open-items.yaml</a>; the same list as a table is '
           '<a href="open-items.md">open-items.md</a>.</p>']
    w = docs_build.waits(reg)
    if w:
        out.append('<div class="card now"><div class="k">Waits on the user</div><ul class="plain">'
                   + "".join(item_li(it) for it in w) + "</ul></div>")
    for key, label in reg["destinations"].items():
        rows = [it for it in items if it["destination"] == key and it["state"] in live and it["state"] != "waiting-user"]
        if rows:
            out.append(f"<details><summary>{html.escape(label)} <span class=\"sub\">({len(rows)})</span></summary>"
                       '<ul class="plain">' + "".join(item_li(it) for it in rows) + "</ul></details>")
    closed = [it for it in items if it["state"] not in live]
    if closed:
        out.append(f'<details><summary>Done or dropped since the last milestone close <span class="sub">({len(closed)})</span></summary>'
                   '<ul class="plain">' + "".join(item_li(it) for it in closed) + "</ul></details>")
    return "\n".join(out)


def _stat(v) -> str:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return html.escape(str(v))
    return f"{v:.4g}".replace("-", "−")


def read_li(spec: dict, repo: Path) -> str:
    path = repo / "docs/data/reads" / f"{spec['id']}.json"
    if spec.get("kind") == "report":
        # a read script's report: named statistics against its reference, no score
        against = f"a report against {spec['ref']}"
    else:
        against = spec.get("opponent") or f"head to head against {spec['ref']}"
    head = f"<code>{html.escape(spec['ckpt'])}</code> <span class=\"sub\">{html.escape(against)}</span><br>"
    if spec.get("omitted"):
        return f"<li>{head}omitted: {html.escape(str(spec['omitted']))}</li>"
    if not path.exists():
        return f"<li>{head}not read</li>"
    r = json.loads(path.read_text())
    if spec.get("kind") == "report" or "stats" in r:
        stats = "; ".join(f"{html.escape(k)} <b class=\"num\">{_stat(v)}</b>" for k, v in (r.get("stats") or {}).items())
        verdict = f"; verdict {html.escape(r['verdict'])}" if r.get("verdict") else ""
        return f"<li>{head}{stats or 'no statistics'}{verdict}.</li>"
    s = f"<b class=\"num\">{r['score']:.4f} ± {r['se']:.4f}</b> on {r['n_scored']:,} games"
    if r.get("paired_delta") is not None:
        delta = f"{100 * r['paired_delta']:+.2f}".replace("-", "−")
        s += f"; paired {delta} ± {100 * r['paired_se']:.2f}pp over <code>{html.escape(r['ref'])}</code>"
    if r.get("t") is not None:
        s += "; t " + f"{r['t']:+.2f}".replace("-", "−")
    return f"<li>{head}{s}.</li>"


def ledger_panel(repo: Path) -> str:
    out = ['<h2 id="ledger">Run ledger</h2>',
           '<p class="sub">One block per arm that has a record under <a href="../data/arms/">docs/data/arms</a>. '
           'Records begin with M13; earlier runs are in the <a href="' + href(ARCHIVE, "") + '">archived map</a>. '
           "A head to head's t is its distance from a half; a paired read's t is the paired difference over its standard error.</p>"]
    for path in sorted((repo / "docs/data/arms").glob("*.yaml")):
        arm = yaml.safe_load(path.read_text())
        adr = arm.get("adr", "")
        out.append(f'<details open><summary><code>{html.escape(arm["arm"])}</code> <span class="sub">{html.escape(adr)}; '
                   f'the full packet is <a href="arms/{arm["arm"]}.md">here</a></span></summary>')
        out.append('<ul class="plain">' + "".join(read_li(spec, repo) for spec in arm["reads"]) + "</ul>")
        res = arm.get("resolutions") or []
        if res:
            out.append('<ul class="plain">' + "".join(
                f'<li><span class="pill other">{html.escape(w["rule"])} · {html.escape(w["action"])}</span> '
                f'{md(str(w["note"]))} <span class="sub">{html.escape(str(w["by"]))}, {w["date"]}.</span></li>' for w in res) + "</ul>")
        out.append("</details>")
    return "\n".join(out)


def milestones_panel(readme: str) -> str:
    rows = [line for line in section(readme, "### Milestones", "## ") if re.match(r"\| M\d+ \|", line)]
    out = ['<h2 id="milestones">Milestones</h2>',
           '<p class="sub">Printed from the table in <a href="../../README.md#milestones">README.md</a>; each closeout ADR is the record.</p>',
           '<ul class="plain">']
    for line in reversed(rows):
        m, closed, adr, verdict, _carried = (c.strip() for c in line.strip().strip("|").split(" | ", 4))
        out.append(f'<li><b>{m}</b> <span class="sub">closed {html.escape(closed)}, ADR {md(adr)}</span><br>{md(verdict)}</li>')
    out.append("</ul>")
    return "\n".join(out)


def adr_rows(repo: Path) -> list[dict]:
    """One row per ADR file: its number, title, date, status, addenda count and the ADRs it amends."""
    rows = []
    for path in sorted((repo / "docs/decisions").glob("ADR-[0-9][0-9][0-9][0-9]-*.md")):
        text = path.read_text()
        head = text.splitlines()[:12]
        title = re.sub(r"^#\s*ADR-\d{4}:?\s*", "", head[0]).strip()
        joined = "\n".join(head)
        date = re.search(r"\d{4}-\d{2}-\d{2}", joined)
        status = re.search(r"Status:\**\s*([^\n(.;,]+)", joined)
        amends = re.search(r"^- \*\*Amends:\*\*(.*)$", joined, re.M)
        rows.append({
            "n": path.name[4:8], "file": path.name, "title": title,
            "date": date.group(0) if date else "", "status": re.split(r"\s+[—–-]\s+", status.group(1).strip())[0] if status else "unknown",
            "addenda": len(re.findall(r"^## Addendum", text, re.M)),
            "amends": re.findall(r"ADR-(\d{4})", amends.group(1)) if amends else [],
        })
    return rows


def adr_panel(repo: Path) -> str:
    rows = adr_rows(repo)
    amended_by: dict[str, list[str]] = {}
    for r in rows:
        for n in r["amends"]:
            amended_by.setdefault(n, []).append(r["n"])
    files = {r["n"]: r["file"] for r in rows}

    def li(r: dict) -> str:
        kind = "accepted" if r["status"].lower().startswith("accepted") else "other"
        extra = []
        if r["addenda"]:
            extra.append(f"{r['addenda']} addend{'um' if r['addenda'] == 1 else 'a'}")
        if r["amends"]:
            extra.append("amends " + ", ".join(f'<a href="../decisions/{files[n]}">{n}</a>' for n in r["amends"] if n in files))
        if r["n"] in amended_by:
            extra.append("amended by " + ", ".join(f'<a href="../decisions/{files[n]}">{n}</a>' for n in amended_by[r["n"]]))
        tail = f' <span class="sub">{"; ".join(extra)}.</span>' if extra else ""
        return (f'<li><a href="../decisions/{r["file"]}"><b>{r["n"]}</b></a> <span class="sub num">{r["date"]}</span> '
                f'<span class="pill {kind}">{html.escape(r["status"])}</span><br>{md(r["title"])}{tail}</li>')

    out = [f'<h2 id="adrs">Decision record <span class="sub">{len(rows)} ADRs</span></h2>',
           '<p class="sub">Printed from each file under <a href="../decisions/">docs/decisions</a>, newest first.</p>']
    newest = list(reversed(rows))
    out.append('<ul class="plain">' + "".join(li(r) for r in newest[:15]) + "</ul>")
    out.append(f'<details><summary>The {len(newest) - 15} earlier ADRs</summary><ul class="plain">'
               + "".join(li(r) for r in newest[15:]) + "</ul></details>")
    return "\n".join(out)


def invariants_panel(claude: str) -> str:
    lines = [line[2:] for line in section(claude, "## Design invariants", "## ")[1:] if line.startswith("- ")]
    return ('<h2 id="invariants">Design invariants</h2><ul>' + "".join(f"<li>{md(line)}</li>" for line in lines)
            + '</ul><p class="sub">The operational rules under them are in <a href="../standing-rules.md">standing-rules.md</a>.</p>')


def render(repo: Path = REPO) -> str:
    claude, readme = (repo / "CLAUDE.md").read_text(), (repo / "README.md").read_text()
    state, reg = docs_build.load_state(repo), docs_build.load_items(repo)
    nav = [("now", "Now"), ("state", "State"), ("open", "Open items"), ("ledger", "Ledger"),
           ("milestones", "Milestones"), ("adrs", "ADRs"), ("invariants", "Invariants")]
    body = [
        "<h1>Anvil</h1>",
        '<p class="sub">A neural agent for Magic: The Gathering on the Forge rules engine. This page is generated; '
        'every panel names its source. The map as it was written by hand to 2026-12-10 (the watch list, the module map, '
        f'the M0 to M12 blocks, the earlier run ledger) is <a href="{href(ARCHIVE, "")}">archived</a>.</p>',
        "<nav>" + "".join(f'<a href="#{i}">{t}</a>' for i, t in nav) + "</nav>",
        now_panel(claude),
        state_panel(state, repo),
        items_panel(reg),
        ledger_panel(repo),
        milestones_panel(readme),
        adr_panel(repo),
        invariants_panel(claude),
        '<h2>Elsewhere</h2><p><a href="recipe-of-record.md">The recipe of record\'s flags</a> · '
        '<a href="../README.md">the documentation index</a> · <a href="../design/anvil-design-v2.md">the design doc</a> · '
        '<a href="../design/quickstart-custom-pool.md">the quickstart</a> · <a href="../forge-ai-field-guide.md">the field guide</a></p>',
    ]
    return ("<!DOCTYPE html>\n<!-- GENERATED by scripts/project_map.py (run scripts/docs_build.py). Do not edit. -->\n"
            '<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<title>Anvil: project map</title><style>{CSS}</style></head>\n<body><main>\n"
            + "\n".join(body) + "\n</main></body></html>\n")


if __name__ == "__main__":
    print(render(), end="")
