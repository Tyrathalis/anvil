# The codebase quality pass

**Doc status:** living · **step 1 is done 12-24, after the pin of version 7; step 2 is done 12-25 and pinned (`8285cde1b4`); step 3 is written 12-25 on the branch `claude/quality-step3-f92d94` and waits for the label games to close, its served proof and the merge.** It ranks the cleanups that three read-only surveys of 12-24 found and says when each is done (`O-220`).

The code of v2 is sound, in the library and in the fork. The trouble is accumulation: `scripts/` has never had a file deleted, and 184 of its 321 tracked files are one-off drivers and reads whose results are on the record. The surveys are in `data/runs/quality-survey/` (`shared.md`, `python-v2.md`, `fork.md`), with file and line for each finding and a class for every script. They rest on reading; line counts are estimates. The main claims below were checked a second time against the callers.

## Rules of the pass

- No cleanup changes behaviour. A move, a deletion and a change of speed are separate commits, so a proof that fails can be traced to one.
- The fork's part and the speed work share one proof chain, since they touch the same files.
- Two checks that look alike stay apart where one tests the other (the frame check's own visibility rules, the raw-byte comparison, the encoder's tables beside the contract's lists).
- No script is edited while a chain or a run reads it.

## Step 1: deletions, right after the pin (done 12-24)

The tree before it is at the tag `scripts-before-2026-12-cleanup`: `git show scripts-before-2026-12-cleanup:scripts/<name>` prints a deleted script.

| What | Lines | Note |
|---|---|---|
| 184 spent scripts | 23,080 | A tag before the commit keeps them easy to find. Links from old records stop resolving in the working tree. 17 names leave `tests/test_outcome.py` |
| Four tests of spent scripts | 414 | In the same commit |
| Modules of version 1 that nothing imports | 894 | `d8_report`, `schemas/`, `eval_x`, `diagnose_value`, `calibrate_pass`, `target_refit`. About 1,290 more lose their last caller with the scripts; `search_distill.py` stays while `O-086` names it |
| Proof tools of interface versions 4 to 6 | 700 | `v2_upgrade_v4.py` and its test, `v2_v5_check.py`, `b1_v5_proofs.sh`, `b1_v6_proofs.sh` |
| An unused view of a seat in the contract | 65 | `view_obs`, `view_events`, `_strip`: only tests call them, so the tests' assertions move to `SeatView` first |
| The old watcher | 390 | `O-039`: `anvil.runs` replaced it, and its timer still fires every ten minutes |

The 20 scripts classed as unsure stay until version 1 retires. `scipy`, `pyyaml` and `jsonschema` are declared as dependencies in the same step.

## Step 2: v2's own code, with the speed work, before the label games

**The fork** (350 to 500 lines removed, about 1,800 moved; tests 250 to 350 removed):

1. `V2Controller` (2,969 lines) holds four jobs. The audit and the undo proof's injection go to classes of their own.
2. "Mark, play, undo" is written three times and the re-ask loop three times. Each becomes one helper.
3. The convoke and delve sets leave `V2Pay`, and the target test and cost readability leave `V2Check`.
4. Wrong and misplaced comments are mended, and a few unused methods go.
5. The test classes share one audit fixture and one frame tap.

**Python** (about 450 lines removed):

1. One reader of raw frames replaces copies in eight files, and one function loads a trained state in place of three.
2. `v2_frame_check.py` and `v2_bar_check.py` (3,512 lines) become a package. The code moves unedited first and is compared on a stored run.
3. `tilt_batch` moves into v2, which then imports no training code of version 1.
4. The proof chains share one shell library. Their default worktrees have drifted apart.

**Speed costs seen, none timed:** the fork walks every zone at each event (`V2Know`), reads every ability's player by reflection up to four times an ask (`V2Opt.quiet`) and rebuilds the board at each payment step (`V2Pay`). The frame check builds a schema validator for every record. The store copies the whole history at each ask. They join `O-215`, `O-216` and `O-218`, and each is measured before it is changed.

## Step 3: shared code and the tests, while the label games run (written 12-25)

It is done in a worktree and merged when the games are finished. The user added the survey of the tests on 12-25.

1. **Library code left `scripts/` for the package.** `anvil/pool/mana.py` holds the mana arithmetic, `anvil/bridge/sched_arms.py` and `sched_pins.py` hold the arms and the pinned rolls, and the package no longer puts `scripts/` on its path. The statements moved word for word. The command-line halves of four scripts and their tests are deleted. `iter-405` is served through this code. On stored windows of two stores the old and new trees give the same 62,901 lines; the served proof on the GPU is not run.
2. **The copied test networks are one,** `tests/_tiny.py`, and the stored windows and checkpoints of seven more files are `tests/_stored.py`.
3. **The open items are printed in full once,** in `open-items.md`. The project map prints their counts and what waits on the user.
4. **The tests are surveyed** ([test-survey-2026-12-25.md](../ops/test-survey-2026-12-25.md)): 17 repeats are deleted, each after a planted fault failed its survivor too, about 20 are merged, four that called no code of the project are deleted on the user's word, and the helpers written out twice are shared. The survey lists what is unclear and waits on the user.

## Suspected bugs

None changes a game played for the model or for labels.

| Where | What | When |
|---|---|---|
| `V2Controller.tried` | A trial of the audit does not put the loop counter back, as the judge's does, so an audited game can meet its loop cap early. Confirmed by reading | Step 2 |
| `V2Know` | The `know_*` counts are not taken back by an undo. Nothing reads them | Step 2 |
| `b1_v7_proofs.sh`, `served_audit` | It takes whatever server holds its port and stops it afterwards. Confirmed by reading | Step 2 |
| `b1_v7_proofs.sh`, `play` | A run on disk is used again by its tag without a check of its jar. Tags have not been reused | Step 2 |
| `scripts/migration_read.py` | It divides by zero when one group has no matched game | If the script stays |

## Left alone

- `selfplay.py`, `rl.py` and the rest of version 1's training code. About 23,000 lines go whole when v2 replaces it. Keeping `iter-405` playable needs about 8,750 lines of it.
- `anvil/runs.py`, which is large, well tested and supervises live runs.
- `V2CostDecision`, a twin of the engine's class that is compared at each upstream merge, and the generated `V2Base` and `V2Costs`.
- The structure of v2's trainer, stream, server and network.
