# Documentation style guide

**Status:** adopted 2026-11-09; streamlined 2026-11-28, with the sentence rules kept; generated views and the ADR amendment rule added 2026-12-10. Applies to all new edits; historical records are never rewritten to match.

## Three kinds of document, and the views generated from them

Every hand-written document is one of three kinds, updated in one way. Most doc rot comes from treating one kind like another (appending to a state doc like a log, or turning a reference doc into a changelog).

| Kind | Answers | Updated by | Examples |
|---|---|---|---|
| **State** | What is true now? | Rewriting in place. Never append. | `CLAUDE.md` Now, `docs/data/state.yaml`, `docs/data/open-items.yaml`, `README.md` Status, plan status lines |
| **Record** | What happened and why? | Appending, newest last. Never rewrite. | ADRs, running records, devlogs, `status-archive.md`, `fork-lineage.md` |
| **Reference** | How does it work / how do I use it? | Editing to describe the present. | Quickstart, design doc, field guide, standing rules, `docs/ops/`, code comments, `--help` |

When a fact changes: rewrite the State doc, append to the Record, and edit the Reference only if current behaviour changed.

**A generated view is none of the three and is never edited.** One fact has one home, and every other place that shows it is printed from that home by `uv run python scripts/docs_build.py`: the state table that `CLAUDE.md` imports, the open-items view, the recipe of record's flags, the arms' packets and the project map ([docs/data/README.md](data/README.md) lists each home and its view). A generated file opens with a "GENERATED … Do not edit" line and lives under `docs/generated/`. To change what a view says, change its source and run the script; the test suite fails on a view that is stale.

## Per-kind rules

**State documents**
1. **Rewrite, do not append.** Never keep two sentences about the same thing from different days.
2. **Say each fact once.** If the state table holds a number, `Now` links to it rather than repeating it.
3. **Closed work leaves, in the session that closes it.** `Now` covers what is running, what is next, what waits on the user, and active pins. A bullet about closed work is deleted in that session, not at the next documentation pass. Git history is the archive: `git log -p -- CLAUDE.md` shows every revision, and `git log -S'<phrase>' -- CLAUDE.md` finds the commit a phrase left in. [status-archive.md](status-archive.md) is frozen at 2026-12-05. A row of `docs/data/state.yaml` holds the current value and a link; its history is in git the same way. An open item that is done or dropped keeps its row, with a note on what closed it, until the next milestone close.
4. **Shorten by removing closed text, never by dropping words.** A state document near its cap has stale text in it. Delete that text (git history keeps it); do not compress the sentences that stay.
5. **Stay inside the caps:** `Now` ≤ 800 words (bullet ≤ 120), `README.md` Status ≤ 80 words.
6. **Date the document, not the sentences.** The one hand-kept copy (`README.md` Status) carries its own "as of" date and points back to `CLAUDE.md`. The project map is generated and takes its dates from its sources.
7. **An open item or deferral is written once, in the registry** ([open-items.yaml](data/open-items.yaml)). A plan, an ADR or `Now` names an item by its id and does not carry its own routing table.

**Records**
1. **Append, newest last**, dated (and timed when the hour matters).
2. **Correct with a new entry** naming the old one; the only in-place edit allowed is a one-line supersession notice at the top of a superseded section.
3. **ADR status** is one of `proposed`, `accepted`, `superseded by ADR-NNNN`, or `partly superseded by ADR-NNNN (§x–y)`.
4. **An accepted decision changes by a new ADR, not by an addendum** (the user, 2026-12-10). The new ADR is short. It carries `- **Amends:** ADR-NNNN (§x)` under its status line and says what replaces what. The generated ADR index prints "amended by" beside the older ADR, so the older file is not edited. An ADR takes at most two addenda, and only for an erratum or to record the user's acceptance. An arm's launch, close or corrected reading is never an addendum: it is the arm's record and packet ([docs/data/README.md](data/README.md)) and an entry in the running record. ADRs written before 2026-12-10 keep their addenda and are not rewritten; a further change to one of them is a new ADR.
5. **One chronological log.** A session writes in the milestone's running record and nowhere else by date. Its last entry closes with a **Surprised** sub-bullet for what broke or surprised. What the next session picks up is the `Now` block's job. The devlog closed 2026-12-05.
6. **Generated views replace routine entries.** What a script can print from a run's own artifacts is not written as prose: a loop's in-loop reads are `scripts/inloop_reads.py`. The record gets an entry when a read trips a rule or surprises.

**Reference documents**
1. **Describe the present** ("no 'was X until'"). Link a record for history.
2. **Write for the named reader** (quickstart: external user without our data; field guide: another Forge AI project) and organize by what the reader does, not implementation chronology.
3. **Commands run as written** and are checked against argparse defaults on every user-facing change; call out defaults sized for our box. Dated measurements ("62.1% as of 2026-11-07") are fine.

**Code comments and docstrings**
1. **Say what the code does now and why** (incidents live in ADRs; link at most `(ADR-NNNN)`). Rewrite docstrings when behaviour changes; do not append dated amendments.
2. **No dates, run names, or iteration numbers** in new comments or `--help` text (the ones that predate this guide leave in one sweep, routed in the open plan).
3. A module's first line says what it is (not which milestone built it); script headers name their ADR or state they are a utility. Free-prose docstrings stating contract, units/shapes, and traps are preferred over boilerplate.

## Writing clarity

1. **Lead with the verdict.** State what changed and why it matters before the evidence.
2. **One claim per sentence.** Keep commit hashes and run IDs where they serve as the pin or the proof.
3. **Write full sentences, in every kind of document.** A state document is read cold as often as a record is. Fragments joined by "+", "vs" or a dash save words and cost the reader the sentence.
4. **At most one parenthetical per sentence, and none nested.** A second aside is a second sentence.
5. **A semicolon joins two clauses at most.** A list of three or more things is a list.
6. **No chains of arrows.** An arrow is for a literal before-and-after value, such as `0.374 → 0.256`.
7. **Bold marks the verdict of a bullet or entry, once.** A bold span opens and closes within one sentence.
8. **Status words (closed, cleared, passed, promoted) are lowercase in prose.** Capitals are allowed only as the first word of a verdict line.
9. **Every number carries its uncertainty and basis:** e.g. `0.6210 ± 0.0108` with game count, and "paired" or "unpaired" for comparisons.
10. **Use clickable links** rather than bare file paths in human-read docs.

## Vocabulary

Project labels are fine in records; in reference docs and comments, use plain descriptions or the glossary below. Never use session ordinals ("session 3", "evening 4") outside records.

| Label | Meaning | Note |
|---|---|---|
| M*n* / D*n* / Build *n* | Milestone / deliverable / M12 build stage | Write deliverable with milestone outside records ("M9 D4") |
| arm / cell | Equal-box-time comparison run / settings-pass run | |
| read | Winrate measurement on fixed seeded games | Paired = two checkpoints on the same seeds |
| network-alone / with-lookahead | Checkpoint playing without / with search | |
| day-zero | Starting checkpoint before iteration 0 | |
| segment | One `--wall-hours` slice of a long run | |
| boundary / era | Incomparable engine or data change / span between boundaries | Never compare winrates across eras |
| promote | Make a checkpoint the checkpoint of record | |
| raw / corrected | Winrate before / after Ante luck correction | |
| forkcheck | Fidelity test proving a fork change is behaviour-identical | |
| pin | (1) Fork commit pin, or (2) scoping decision in a plan | Always disambiguate: "fork pin" vs "scoping pin" |
| fork | (1) The Forge fork, or (2) a design alternative ("design fork J") | Always disambiguate |
| rung | (1) M1 rung-1 heads, (2) M9 payment rungs, or (3) ADR-0119 value-recipe ladder | Always specify which |
| the box | The training machine | |
