# The M14-open stale-data pass — kill list for sign-off (2026-12-16)

**The list was executed 12-16 on the user's word; see [Executed](#executed-12-16) at the end.** This is the inventory and the proposed list that the milestone-open checklist asks for ([ADR-0143](../decisions/ADR-0143-m14-charter.md)). The inventory behind it is [stale-data-inventory-2026-12-16.tsv](stale-data-inventory-2026-12-16.tsv): every top-level entry of `data/runs`, `data/training` and `data/trajectories` touched since the [M13 pass](stale-data-pass-2026-12-10.md) of 12-10, 560 entries, with its size in MiB from `du -s`. Older entries were ruled on by that pass and the [M12 pass](stale-data-pass-2026-11-16.md) and are not repeated here.

## Where the space is

`data/` holds 831 GiB and the volume has 1.8 TiB free, so nothing here is urgent. The six days since the last pass added 103 GiB. No reference count by grep was run for this pass; the keeps below are named from the state table, the arm records and the plan.

| Class | GiB | Entries | What it is |
|---|---|---|---|
| The lookahead pilot, its second round and phase 0 | 63.2 | 195 | Searched and plain generation, seven fits and their reads |
| The scorer pilot | 28.0 | 93 | The teacher's games, three rounds of fits at three budgets, and their reads |
| The references on the pin (`era4-refs`, `promo-e4-*`) | 5.9 | 21 | The reads of record |
| Other | 3.7 | 90 | The teacher's 24 game sets `v2t405-*` (3.5 GiB), proofs and reviewers' scratch |
| Other reads | 1.6 | 79 | The no-carry promotion read and the merge's arms |
| The merge, the undo measurement, smokes, M13 leftovers, the `O-090` replay | 1.0 | 31 | |

## Unconditional keeps

- The references on the pin: `data/runs/era4-refs` and the eight `promo-e4-*` arms, with their stores.
- The served jar and the merge's proofs in `data/runs/merge-20261215`, and the forkcheck baseline `data/forkcheck/run-20261215-mergefix-baseline`.
- The three lookahead checkpoints that were read: `lookahead-pilot/fit/fit-T0.05-lr1e-05/step-2000.pt`, `lookahead-pilot/fit/fit-T0.025-lr1e-05/step-2000.pt` and `lookahead-round2/fit/fit-T0.05-lr1e-05/step-2500.pt`. Each fit's `config.json`, evaluations and `metrics.jsonl` stay too.
- The lookahead pilots' generation, reads and reports. The source test's figures cite them.
- The scorer pilot whole, until the first rung closes. Its 11,520 games are where the rung's learning curve starts, and its network is the size Build 2 builds.
- `data/runs/undo-measure` and the `O-090` replay.

## Decision 1 — the kill candidates (about 37 GiB)

| What | GiB | Note |
|---|---|---|
| The lookahead fits' step checkpoints that were not read: 60 of 63 files in seven fits under `lookahead-pilot/fit` and `lookahead-round2/fit` | 17.0 | Each fit wrote nine checkpoints of 290 MiB. Their evaluations stay, so every point of the fit curves is still on file |
| The two development caches, `lookahead-pilot/fit/devcache` and `lookahead-round2/fit/devcache` | 12.7 | Built from the generation stores by the fit, and rebuildable from them |
| The four phase-0 fits under `lookahead-phase0-20261213` (`fit-placebo-*`, `fit-dose-*`) | 4.6 | Their report is in the pilot's document. `steps12` stays |
| The big run's labels (`O-059`) | about 3 on disk, 23.5 by `du` | Kept on the user's word until this pass. They are the search's value for every option at every searched window of the run of record. v2's stores are a new format and no store of the old format trains v2 |

## Decision 2 — nothing else is proposed

The scorer pilot's 28 GiB is the largest class left and is held until the first rung closes. The rest is reads of record or under 1 GiB.

## Not checked

- No grep of the docs or the code for a path on the kill list was run.
- That the development caches rebuild identically from the stores was not tested.

## Executed 12-16

The user signed the list off 12-16 ("Those deletions sound fine") and it was executed at 08:38. The volume's free space went from 1,755 to 1,786 GiB.

| What | Deleted | Kept |
|---|---|---|
| The lookahead fits' step checkpoints | 60 files, 17.0 GiB | The three selected checkpoints, each checked against its selection file's `chosen_ckpt_sha256` before the deletion; every `config.json`, evaluation and `metrics.jsonl` |
| The two development caches | Both directories, 12.7 GiB | |
| The four phase-0 fits | Their 16 checkpoints, 4.5 GiB | Each fit's `config.json`, evaluations and `metrics.jsonl`, which the list had proposed to delete with the directories; `steps12` |
| The big run's labels | 185,425 `labels.jsonl` files under the workers of the generation runs `big-run-iNNN`, `-iNNNh0` and `-iNNNh1`, 23.50 GiB apparent | Each worker's `cmd.txt`, `out.log`, `games.jsonl` and `census.jsonl.zst` |

**The grep was run before the deletion.** The docs, scripts, package and tests name only the three kept checkpoints by path. The other mentions of a step checkpoint, a development cache or a phase-0 fit are in reviews and records of 12-13 and 12-14, which describe what was read then. A fit whose unselected checkpoints are gone can no longer be re-evaluated at those steps; `lookahead_fit_grid.py` refuses a fit whose checkpoint is not the one its evaluation read.

