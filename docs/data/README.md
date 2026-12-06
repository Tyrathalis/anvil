# docs/data: the project's records as data

**Doc status:** reference · what lives here, who writes it, and what is generated from it.

One fact has one home. A view of it is generated and never edited.

| Path | What it holds | Written by |
|---|---|---|
| `arms/<arm>.yaml` | An arm's pre-registered reads, bars and rules, and how each triggered rule was resolved | By hand: at launch, and when a rule is acted on or waived |
| `reads/<id>.json` | One read: its score, uncertainty, pairing and basis | `scripts/arm_close_report.py`, from `games.jsonl`. Never by hand |
| `../generated/arms/<arm>.md` | The arm's closeout packet: reads, each rule's outcome, the battery's anomalies, the in-loop table | `scripts/arm_close_report.py`. Never by hand |

**At a launch:** write the arm's file with its reads (the run directories can be filled in as the reads finish) and every rule the ADR pre-registers.

**At a close:** `uv run python scripts/arm_close_report.py --arm <arm>`. A rule that reads `TRIGGERED` gets an entry under `resolutions:` in the arm's file (`action: acted` or `waived`, with who, when and a note) before the close is written; until then the script exits 3. The record quotes the packet; it does not retype it.

A rule is `stat` of a read tested against `min` and `max` (`min <= stat < max`; `abs: true` tests the magnitude). `stat` is `t` (the paired difference over its standard error, or a head to head's distance from a half over its standard error).

Records start with M13's second control. Earlier reads are not backfilled.
