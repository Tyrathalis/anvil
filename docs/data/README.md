# docs/data: the project's records as data

**Doc status:** reference · what lives here, who writes it, and what is generated from it.

One fact has one home. A view of it is generated and never edited.

| Home | What it holds | Written by | Its view |
|---|---|---|---|
| `state.yaml` | The state of record: one row per thing (the checkpoint of record, the recipe, the served surface build, the Ante evaluator, the BC certification checkpoint, the card pool, the fork pin and checkout, the playable release). A row names its reads by id and does not type their figures | By hand, on a state-of-record change | [state-of-record.md](../generated/state-of-record.md), which `CLAUDE.md` imports, and the map's state panel |
| `open-items.yaml` | The open-items registry: every open, waiting or deferred item, with its id, source, destination and state | By hand, when an item is raised, routed, done or dropped | [open-items.md](../generated/open-items.md); the items that wait on the user also print in the file `CLAUDE.md` imports |
| `arms/<arm>.yaml` | An arm's pre-registered reads, bars and rules, and how each triggered rule was resolved | By hand: at launch, and when a rule is acted on or waived | The arm's closeout packet, [arms/\<arm\>.md](../generated/arms/), and the map's run ledger |
| `reads/<id>.json` | One read: its score, uncertainty, pairing and basis | `scripts/arm_close_report.py`, from `games.jsonl`. Never by hand | The packets, the state table and the ledger print from it |
| `scripts/m13_arms.sh`, arm `control2`, with `scripts/recipe.sh` | The recipe of record's flags | By hand, as a recipe change | [recipe-of-record.md](../generated/recipe-of-record.md) (`scripts/recipe_dump.py`) |
| `CLAUDE.md`, the Now block | What is running, what is next | By hand, every session that changes state | The map's Now panel |
| `README.md`, the milestone table; each ADR's title, date, status and `Amends:` line | The milestones and the decision record | By hand | The map's milestone list and ADR index |

**The views are written by one command:** `uv run python scripts/docs_build.py`. It writes the four files under `docs/generated/` (the state of record, the open items, the recipe and [project-map.html](../generated/project-map.html)) and refreshes [docs/README.md](../README.md) when a design doc's status line changed. `--check` writes nothing and exits 1 on a stale view, and `tests/test_docs_build.py` fails the suite on one. The arms' packets are written by the close script below. Each file refuses a key it does not know, so a mistyped field stops the build.

**On a state-of-record change:** edit the row in `state.yaml`, then run the build. A figure that has a read record is named by the read's id under `reads:`; a figure from before the records began stays in the row's `note` with its ADR.

**On an open item:** add it to `open-items.yaml` with the next unused id, or change its `state` (`open`, `waiting-user`, `deferred`, `done`, `dropped`) and `destination`. A `done` or `dropped` item keeps its row with a note on what closed it, and the row is deleted at the next milestone close. `uv run python scripts/docs_build.py --items <destination>` prints one destination's live items. A plan or an ADR names an item by its id and does not carry a routing table of its own.

**At a launch:** write the arm's file with its reads (the run directories can be filled in as the reads finish) and every rule the ADR pre-registers.

**At a close:** `uv run python scripts/arm_close_report.py --arm <arm>`. A rule that reads `TRIGGERED` gets an entry under `resolutions:` in the arm's file (`action: acted` or `waived`, with who, when and a note) before the close is written; until then the script exits 3. The record quotes the packet; it does not retype it.

`--dry-run` prints the packet and writes nothing. A paired read prints its scored games, which the score is taken on, and its pairs, which the difference is taken on. A game the harness skipped is read from the run's `skips.json`, named under the table, and kept in the read's record under `skipped`, by side for a paired read (`a`, `b`) and by the checkpoint's seat for a head to head (`s0`, `s1`). A record's date is the day a figure in it last changed. The battery's anomalies are read from the loop's `analysis.md` and from `data/runs/<name>-analysis/analysis.md` for each read `scripts/final_read.py` ran; a read's file is used only when `<name>-arms-report.json` beside it names the read's own runs and is not newer than the file, and a missing file, a file with no anomalies section and a report of none each print their own line.

A rule is `stat` of a read tested against `min` and `max` (`min <= stat < max`; `abs: true` tests the magnitude; `min_exclusive: true` makes the lower bound strict and `max_inclusive: true` the upper bound inclusive). The test is on the unrounded statistic, not on the record's rounded figure. For a `paired` or `h2h` read, `stat` is `t` (the paired difference over its standard error, or a head to head's distance from a half over its standard error) or `delta_pp` (the paired difference itself, in points).

A read's `kind` is `paired`, `h2h` or `report`. A `paired` read that declares `seed_bases` is paired by `scripts/paired_arms.py`'s `validated_pairs`: one run per seed base and bridged seat on each side, both seats, exactly the declared bases, complete ranges, and each game's seed and ordered decks the same on both sides; it prints each base apart beside the pooled figure. A `report` read takes the named statistics (`stats`) of a JSON file a read script wrote (`report:`), and its rules name a statistic of that file as `stat`. A `report` or `h2h` read's `expect:` names fields its file must carry, in its `identity` block or at its top level (a seed base, a tag, a checkpoint), so a stale file at the path is refused. A read with `omitted: <reason>` was not run on purpose (a conditional read whose condition did not hold), and its rules print `OMITTED` with the reason. A rule whose read is on file and whose statistic is missing or not finite prints `UNREADABLE` and holds the close (exit 3), as an unresolved `TRIGGERED` rule does.

An arm file may carry a `seeds:` block, the seed manifest: every seed base, pairs file, jar, checkpoint and ability table the arm uses, each a mapping with its `sha256` (64 hex digits, or for a table a mapping of file name to digest). The close script checks its shape and each frozen pairs file's hash; the lookahead pilot's manifest step (`scripts/lookahead_reads.py manifest --frozen`) refuses a stage whose jar, ability table, teacher, pairs file or seed base departs from it.

Records start with M13's second control. Earlier reads are not backfilled. The project map as it was written by hand to 2026-12-10 is frozen at [project-map-archive-2026-12-10.html](../project-map-archive-2026-12-10.html); its watch list, earlier run ledger and milestone blocks have no data source and are not regenerated.
