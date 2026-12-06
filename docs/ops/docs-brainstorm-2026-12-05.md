# Documentation strategy: a brainstorm (2026-12-05)

**Doc status:** record · input to the deeper documentation pass; nothing here is decided except what the running record of 12-05 night says (the devlog closed, in-loop reads generated). The launching session's synthesis is first; Gemini 4 Neon's brainstorm (through `agy`, plan mode, read only) follows verbatim.

## Synthesis

**The shape both arrive at.** Three layers with one home for each kind of thing: facts written by machines from run artifacts, judgment written by hand, and views generated from the two. The store is plain text in the repository (`docs/data/`, YAML and JSON with a schema check), not a database and not a docs site.

| Kind of thing | One home | Written by |
|---|---|---|
| A number with its basis | `docs/data/reads/<id>.json`, one per read | The close script, from `games.jsonl` |
| An arm's pre-registered reads, bars and rules | `docs/data/arms/<arm>.yaml` | By hand at launch; the close script evaluates each rule and prints triggered, not triggered or waived |
| The state of record | `docs/data/state.yaml`, pointing at read ids | By hand, on a state change |
| An open item or deferral | `docs/data/open-items.yaml` | By hand; replaces the plan's routing table, the Now block's waits and review follow-ups |
| A decision | An ADR; a protocol change is a new short ADR that amends, not an addendum | By hand |
| A recipe's flags | The arm script, dumped | Generated |
| What happened and why | The running record, inflections only | By hand |

**Where this session differs from Neon.**

- **Transclusion, in one place only.** CLAUDE.md can import a file with `@path`, so the state table and the blocking items can be a generated file that every session loads, with no generated text inside CLAUDE.md to edit by mistake. Neon proposes generated blocks inside the file; the import is cleaner. Inline fact markers in prose are not worth it, as Neon says.
- **Pre-registration is the missing record type.** Neon's list has no home for an arm's rules. The skipped extension rule of 12-05 is the case: a rule a script could have evaluated.
- **Numbers in prose.** State documents take numbers only from generated views. Records may state them, since a record is dated history.
- **Order.** Build what would have caught this week's misses first (the close script with the arm registry, then open items), and leave the project map and the ADR backfill for last.

**Open for the user before the pass.** How the documents are read on the phone (it decides the shape of the generated dashboard). Whether `status-archive.md` is frozen, since git history holds every Now revision. How far back reads and ADR frontmatter are backfilled (the lean here: M13 forward).

---

## Neon's brainstorm (verbatim)

Anvil’s documentation fails in one specific way: **LLM sessions are asked to act as manual replication daemons across five prose files**, burning ~74% of M13 commits while still missing `analysis.md`, leaving stale dates/claims in [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md) and [quickstart-custom-pool.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/quickstart-custom-pool.md), and letting [project-map.html](file:///home/tyrathalis/Everything/Projects/Anvil/docs/project-map.html) rot. The ideal system separates **hand-written judgment** from **structured records and deterministic generated views**.

---

### 1. Hand-written vs. generated vs. should not exist

- **Write by hand (judgment, causality, intent):**
  - [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md) constitution + a ≤150-word `Now` focus note (only *why* the active work matters and what blocks on you — no copied numbers).
  - [m13-plan.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-plan.md): charter, pins, done-when, kill conditions (no inline execution diary).
  - [m13-running-record.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/m13-running-record.md): **inflections only** (diagnoses, closeout verdicts, corrections, user calls).
  - ADRs, canonical design doc, quickstart prose, field guide, and a trimmed [standing-rules.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md) (~20 principles).
  - Two small hand-edited YAML registries: `docs/data/state.yaml` and `docs/data/open-items.yaml`.
- **Generate from run artifacts, code, and registries (`scripts/build_docs.py --check`):**
  - Committed read summaries (`docs/data/reads/<id>.json`, ~1 KB each) extracted directly from `games.jsonl`/`h2h.json`/`analysis.json` by `scripts/arm_close_report.py` — so published numbers survive `data/` deletion without hand transcription.
  - Auto-rendered blocks inside [CLAUDE.md](file:///home/tyrathalis/Everything/Projects/Anvil/CLAUDE.md) (`<!-- GEN:STATE -->`, `<!-- GEN:BLOCKERS -->`) so every fresh session sees ground truth on turn 0.
  - `docs/generated/m13-dashboard.md` (in-loop read table, closed arm ledger, active recipe flags), `docs/decisions/INDEX.md`, [docs/README.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/README.md), and a generated mobile-friendly [project-map.html](file:///home/tyrathalis/Everything/Projects/Anvil/docs/project-map.html).
- **Should not exist:**
  - `docs/devlog/` (decided).
  - Appending to [status-archive.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/status-archive.md) (freeze it; git history already archives every `CLAUDE.md` revision verbatim).
  - Hand-edited HTML in [project-map.html](file:///home/tyrathalis/Everything/Projects/Anvil/docs/project-map.html) and duplicate status headers (`m13-plan.md` line 3 vs. line 5).
  - Ops chatter (Arch package updates, routine glances, GPU yields) in git prose — log to `data/runs/<name>/ops.log`.
  - Micro-typography rules (4–8 in [style-guide.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/style-guide.md)) and prose rules enforceable as code assertions.

---

### 2. Is advanced knowledge tooling worth it?

| Tooling | Verdict | Buys / Costs | LLM Agent Failure Modes |
|---|---|---|---|
| **Plain-text YAML/JSON registries + Python generator** (`docs/data/` + `scripts/build_docs.py`) | **Yes (build this)** | Single source of truth, git-diffable, CLI-queryable (`kb.py open --gate before:m13-soft`), ~400 LOC, zero external stack. | Agents edit generated `.md` directly or invent new YAML keys. **Fix:** strict dataclass/schema validation + `--check` in pre-commit/CI + `GENERATED` banners. |
| **Inline transclusion** (`{{fact:iter405_plain}}`) | **No** | Avoids repeating a number in prose, but ruins raw GitHub/phone readability or requires comment-fenced rewriting that breaks `edit_file` matches. | Agents drop markers or edit rendered text. Better rule: **do not repeat numbers in prose**; link to generated tables. |
| **Structured DB** (SQLite/DuckDB as source) | **No** | Fast ad-hoc queries, but binary files break git diffs, phone viewing, and parallel-session merges. | Agents run raw `UPDATE`s leaving unreviewable diffs. (Only ever build SQLite as an untracked cache from `docs/data/`.) |
| **Static docs site** (MkDocs/Docusaurus/Quartz) | **No** | Nice search/mobile CSS, but adds Node/theme churn and link-rewriting friction. | Agents write broken site-specific syntax or forget rebuilds. One generated responsive `project-map.html` (or GitHub Pages publishing it) gives 90% of the mobile UX for 5% of the cost. |
| **Link graph / Obsidian `[[wikilinks]]`** | **Wikilinks: No. Reverse-index: Yes.** | Standard markdown links work everywhere; `build_docs.py` can validate links and render an `Amended by` / `Referenced by` column in `decisions/INDEX.md` for ~40 LOC. | Agents mix `[[wikilinks]]` with relative paths, breaking GitHub links. |

---

### 3. Single source of truth & concrete shapes

1. **A number with its basis → `docs/data/reads/<id>.json`** (machine-generated, never hand-typed):
   ```json
   {
     "id": "m13-ctl2-i064-plain", "date": "2026-12-05", "kind": "plain",
     "ckpt": "m13-control2/iter-064", "ref_id": "m13-i405-pin-plain",
     "jar_pin": "24598437de", "abilities": "abil-cf2ca6ba-m13-qwen3",
     "seed_base": 20261107, "n_scored": 4998, "caps": 50, "voids": 2,
     "score": 0.5852, "se": 0.0070, "paired_delta": -0.0132, "paired_se": 0.0071,
     "t_stat": -1.85, "scoring_rule": "caps_0_draws_half", "era": 3,
     "source": "data/runs/m13-promo/ctl2/promo.md"
   }
   ```
2. **State of record → `docs/data/state.yaml`** (pointers to IDs, not pasted numbers):
   ```yaml
   rl_ckpt_of_record:
     ckpt: big-run/iter-405
     headline_reads: [m13-i405-pin-plain, m13-i405-pin-mc, m13-i405-pin-precon]
   fork_pin: {commit: "24598437de", jar: "data/runs/m13-pin-a/forge-audit-a2.jar", adr: ADR-0138}
   recipe_of_record: {arm: control2, script: scripts/m13_arms.sh}
   package_pins: {held: [linux, nvidia, jdk, python], until: "last M13 arm close"}
   ```
3. **Open items & deferrals → `docs/data/open-items.yaml`** (unifies `Now` waits, `m13-plan.md` routing table, and review follow-ups):
   ```yaml
   - id: O-041
     title: "Fix --seed coupling replay subsampling with batch shuffle"
     kind: bug # deferral | bug | wait_user | diagnostic | audit_debt
     status: open # open | blocked | done | wontfix
     owner: agent
     gate: "before:next-arm"
     raised_in: docs/ops/neon-review-2026-12-05.md#1.2
   ```
4. **A decision → `docs/decisions/ADR-NNNN-slug.md`** with 6-line YAML frontmatter (`id`, `date`, `status`, `milestone`, `amends`, `summary`).
5. **A rule →** code assertion/gate if mechanical (`first_iteration_gate`, `arm_close_report.py`, `battery.py`); otherwise one line in [standing-rules.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md) tagged with its ADR.
6. **A recipe’s flags → [scripts/m13_arms.sh](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh)** via a `--dump-recipe <arm>` dry-run flag emitting the exact resolved CLI array as JSON, rendered into `docs/generated/recipe-of-record.md` (referenced by [quickstart-custom-pool.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/design/quickstart-custom-pool.md) §7a instead of hand-copied flags).

**Example generated view (`docs/generated/m13-dashboard.md` — phone-narrow bullet cards + compact table):**
```markdown
<!-- GENERATED by scripts/build_docs.py (2026-12-05). Do not edit. -->
## State of record (Era 3 · pin `24598437de`)
- **RL ckpt:** `big-run/iter-405` — plain `0.5982 ± 0.0069` (5k), MC `0.4985 ± 0.0071`, precon `0.4095 ± 0.0070`
- **Blocking next arm (2):** `O-041` decouple `--seed` (agent) · `O-044` Pin 6 precon rules (user)

## M13 Build 3 Arms (84h equal box time)
| Arm | Ckpt | H2H vs ctl (20k) | Plain Δ vs i405 | Cast→Pass | Verdict |
|---|---|---|---|---|---|
| `control2` | `iter-064` (pre-reg) | — | `-1.32 ± 0.71pp` | 61.7% (flag) | no promo |
| `control2` | `iter-063` (post-hoc) | `0.5040 ± 0.0027` (`t=+1.51`) | `+0.74 ± 0.69pp` | — | level (ext. rule open) |
```

---

### 4. Amending decisions over time

[ADR-0135](file:///home/tyrathalis/Everything/Projects/Anvil/docs/decisions/ADR-0135-m13-build3-arms.md) grew ten addenda because it mixed **standing protocol**, **per-arm launch/close events**, and **errata** in one file. Fix with three rules:
1. **Arm launches and closes never become ADR addenda.** They produce a generated closeout packet (`docs/data/reads/*.json` + `docs/generated/arms/<arm>.md`) and one verdict entry in the running record.
2. **Protocol changes get a short new ADR** (`ADR-0139`, frontmatter `amends: ADR-0135`, `supersedes_sections: [§4]`). `scripts/build_docs.py` auto-injects a top-of-file `<!-- GEN:AMENDMENTS -->` callout into `ADR-0135` listing every amending ADR, so a fresh session immediately sees what still holds.
3. **Allow at most 1–2 brief addenda for errata/withdrawals**, plus an inline `> [!WARNING] Withdrawn YYYY-MM-DD (see Erratum)` callout directly above the retracted claim so no agent quotes it blindly.

---

### 5. What to deliberately not build & where I am unsure

- **Deliberately do not build:** inline prose transclusion, a binary DB as source of truth, a Node static site generator, vector/RAG doc search (`rg` + YAML registries beat it here), or LLM-auto-generated prose summaries on commit.
- **Where I am unsure:**
  1. **How much generated state belongs inside `CLAUDE.md`:** embedding `<!-- GEN:STATE -->` + urgent `open-items` (~30 lines) ensures turn-0 visibility, at the cost of generated diffs touching `CLAUDE.md`.
  2. **Your phone reading setup:** GitHub mobile renders Markdown natively (favoring narrow bullet-cards over wide tables) but shows raw HTML for `project-map.html` unless hosted via GitHub Pages or a local server.
  3. **Recipe source format:** `--dump-recipe` on `m13_arms.sh` preserves `anvil.runs relaunch` compatibility cheaply; moving flags into `recipes/control2.toml` is cleaner long-term but touches driver plumbing.
  4. **Historical backfill:** I lean toward M13-forward for `docs/data/reads/` plus automated minimal frontmatter for ADRs 0001–0138, rather than hand-backfilling M0–M12.

---

### Ranked next steps

1. **Build `scripts/arm_close_report.py` + `docs/data/reads/*.json`** — emit one unskippable closeout packet (reads, `analysis.md` anomalies, `LA−NA`, guard/extension-rule checks) so numbers are never hand-copied or forgotten.
2. **Create `docs/data/state.yaml`, `docs/data/open-items.yaml`, and `scripts/build_docs.py --check`** — generate `CLAUDE.md`’s State/Blockers blocks, `docs/generated/m13-dashboard.md`, and `docs/README.md`, enforced in pre-commit/CI.
3. **Add `--dump-recipe` to [scripts/m13_arms.sh](file:///home/tyrathalis/Everything/Projects/Anvil/scripts/m13_arms.sh)** — generate `docs/generated/recipe-of-record.md` and replace hand-copied flags in `CLAUDE.md` and `quickstart-custom-pool.md`.
4. **Add ADR frontmatter + `<!-- GEN:AMENDMENTS -->` injection + `decisions/INDEX.md`** — stop ADR-0135-style addendum sprawl and freeze [status-archive.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/status-archive.md).
5. **Generate a mobile-responsive [project-map.html](file:///home/tyrathalis/Everything/Projects/Anvil/docs/project-map.html) from `docs/data/`** (or publish a phone-narrow Markdown dashboard if you read via GitHub mobile) and retire manual HTML edits.
6. **Prune [standing-rules.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/standing-rules.md) (~55 → ~20) and [style-guide.md](file:///home/tyrathalis/Everything/Projects/Anvil/docs/style-guide.md)** — move mechanical rules into code assertions and shorten the wrap-up checklist to three lines: record inflection, update YAML if state/open-items changed, run `build_docs.py`.
