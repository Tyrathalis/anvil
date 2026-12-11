# The M12 stale-data pass — kill list for sign-off (2026-11-16)

**Nothing has been deleted.** This is the inventory and the proposed list ([ADR-0126](../decisions/ADR-0126-m12-closeout.md) decision 5). The per-group inventory behind it, 1,915 groups with size, mtime and reference counts, is [stale-data-inventory-2026-11-16.tsv](stale-data-inventory-2026-11-16.tsv). Sizes are `du` in GiB. Reference counts come from name matching, not from opening each referencing file.

## Where the space is

`data/` holds about 1,219 GiB and the volume has 1.7 T free, so nothing here is urgent.

| Class | GiB | What it is |
|---|---|---|
| Keep | about 615 | 560 of it is the big run, held whole; the rest is checkpoints of record, baseline-era arm stores, banks, Ante certs, drills and evalsets |
| Ask | about 592 | the big run's ingested store, the shakedown and settings-pass stores, older milestones' loops |
| Kill candidates | about 12 | smokes, bench and profiling scratch, rebuildable jars |

**The largest lever is not on the kill list.** Raw `workers/` output under `data/runs` is 570 GiB of that directory's 710. Earlier passes deleted `workers/` wherever an ingested store in `data/trajectories` carried the games (ADR-0062, ADR-0096, ADR-0100). No ingested store's completeness has been verified in this pass.

## Decision 1 — the kill candidates (about 12 GiB)

Proposed for deletion on sign-off:

| What | GiB | Note |
|---|---|---|
| Smoke dirs under `data/runs` (153 entries, including `h2h-smoke-aa*`, `loopwire-smoke*`, `build0-smoke*`) | 1.9 | `drill-sweep-smoke` is excluded: it holds a `drills.jsonl` |
| Smoke checkpoints under `data/training` (12 entries) | 2.9 | ADR-0113 names `loopwire-smoke3` once, as a narrative |
| Smoke stores under `data/trajectories` (60 entries) | 0.3 | |
| Bench and profiling scratch (`genbench-*`, `jfr-20260914*`, `deep-bench-*`, `fleet-bench*`, `labelbench-*`; 71 entries) | 3.9 | **Hold these until the wall-cost measurement is designed**, in case a bench baseline is wanted |
| Snapshot jars not named as keeps (about 51 files under `data/runs/build{2,3,4}-*`) | about 3.0 | Rebuildable from the fork commits in the fork lineage. `forge-b3pcal.jar` is excluded: the gate's step 0 re-reads that run |
| Profiling dumps and smoke logs elsewhere | under 0.1 | |

## Decision 2 — the big run (about 665 GiB with its ingested store)

Held whole for now. Three thinning options, none proposed until the M13 arms' start is designed:

- **Per-iteration weights.** `data/training/big-run` holds 514 iterations at about 334 MiB each. Keeping the iterations cited by path (099, 301, 405, 513 and the event reads 238, 259, 289, 291), the loop state and the analysis frees about 165 GiB. A ladder of every 25th iteration frees about 161.
- **Raw `workers/` of the generation stores.** 275 GiB sits beside same-named ingested stores. Deleting it keeps `run.json`, `pairs.txt`, `games.jsonl`, `summary.json` and `mu.jsonl` (the ADR-0052 rule) and needs a completeness check of each ingested store first.
- **The in-loop arm reads** (`big-run-arm-*`, `big-run-armla-*`, 48 GiB) have no ingested store. They are the run's per-iteration strength series.

## Decision 3 — the shakedown and settings pass (about 217 GiB)

Eleven loops across `data/runs` (114), `data/training` (55) and `data/trajectories` (33), plus their arm reads (14). ADR-0115 keeps the arms' final checkpoints as the era ladder. Proposed, for the user's yes or no:

- keep each loop's final checkpoint, the iterations cited by path (`shakedown-alloc/iter-019`, `settings-stopgrad-t3e6/iter-019`, `settings-recovery/iter-006`, `settings-anchor-w01/iter-017`) and the ingested stores;
- delete the other per-iteration weights (about 50 GiB) and the raw `workers/` that an ingested store covers (about 97 GiB, after the completeness check).

## Decision 4 — M6 to M11 (about 190 GiB)

- **`d6-run*`**, 15 loops across training (72), runs (39) and trajectories (20). `d6-run11/iter-019` is the era reference and is kept. Thinning the weights to the iterations cited by path frees about 68 GiB. These stores survived five earlier passes, so they are a question, not a proposal.
- **M10 and M11 stores** (about 55 GiB): the `sched-*` paired reads, `choice-probes-m11`, the `m10-probe*` and `m10-planner-distill*` checkpoints. ADR-0096 kept the paired-read dirs as reads of record and kept `m10-planner-distill-hand2/last.pt` by name.
- **`critic-lookahead-cl2` and its forks** (1.9 GiB). ADR-0100 kept them "through M12 Build 1". That condition has lapsed. The Build 1 bank in `data/runs/m12-build1` is three files and looks self-contained; not verified.

## Decision 5 — M12 build-era stores (about 60 GiB)

The Build 2 to 4 arm and label stores. `b3-surflab*` and `b4-tgtlab` (about 13 GiB) are the label corpora behind the served surface build and are almost all raw `workers/`. Proposed: keep them until M13 decides whether any head is refit.

## Found in passing

- **Two paths in ADR-0124 do not exist:** `data/runs/seg3-bank/` and `data/training/big-run/iter-301-refit/`. What was built is `iter-301-rechead` and `data/runs/run-holdout-seg4`.
- **The fork lineage names no snapshot jar path.** CLAUDE.md's state table now names the three serving jars itself.
- **An earlier pass over-deleted once** (ADR-0063; restored from the kopia snapshot). Any `workers/` deletion in this pass is preceded by a kopia snapshot check.
- **State outside `data/`:** 41 run state files and 326 alert rows (95 unacked) under `~/.local/state/anvil`; `anvil.runs prune` is not scheduled.

## Executed 2026-11-16 (the user ran `scripts/big_run_thin.py --go`)

- The raw `workers/` output of the 408 in-loop arm reads: 47.7 GiB. Each directory keeps `games.jsonl`, `summary.json`, `run.json` and `pairs.txt`.
- 483 per-iteration weight files of the big run: 136.9 GiB. Kept: iterations 0 to 500 in steps of 25, the segment closes 99, 202, 301, 405 and 513, the cited 238, 259, 289 and 291, and 510 to 512. `data/training/big-run` is now 32 GiB.
- Verified after: the script's dry run finds nothing left to delete, the kept checkpoints are present, and the volume reads 1.8 T free.
- Not executed: everything else on this list, including the 275 GiB of raw generation output, which waits on a completeness check and the crash-trace extraction.

## Executed 2026-12-10 (on the user's word: "delete the older stuff that doesn't seem useful any more ... keep ones used for important reads that we might want to reexamine")

About 240 GiB, sized by `du` or file size before each removal. The hourly backup of 22:00 the same evening holds all of it for the backup's retention window.

| What | GiB | Note |
|---|---|---|
| Per-iteration weights of the 34 older loops (`d6-run*`, `shakedown-*`, `settings-*`, `m10-probe*`; 485 files) | 102.1 | Each loop keeps its first and last iteration and every iteration a document cites by path. The era reference `d6-run11/iter-019` and the four cited settings and shakedown checkpoints were confirmed present afterwards |
| Decision 1's scratch: 285 smoke, bench and profiling entries | 8.8 | `drill-sweep-smoke` is kept (it holds a `drills.jsonl`). The bench hold lapsed when the wall-cost measurement closed on 11-18 |
| 24 snapshot jars under `data/runs/build{2,3,4}-*` that no document names | 1.4 | Rebuildable from the fork lineage |
| `census.jsonl`, `labels.jsonl`, `obs.zst` and `obs.idx.jsonl` under `workers/` of the older loops' 1,028 generation runs | 114.3 | Every game was first matched to its ingested store by seed, record count and raw and compressed length. `out.log`, `cmd.txt` and `games.jsonl` stay in each worker directory |
| `obs.zst` and `obs.idx.jsonl` under `workers/` of the big run's 1,542 generation runs | 13.5 | Matched to the stores the same way. The big run's census, labels and logs stay |

**This list's worker-output figures were wrong in the way the M13 list's was.** It read 275 GiB (the big run) and 97 GiB (the shakedown and settings pass) as output an ingested store covers. Measured: the big run's game records are 12.4 GiB of its worker output and its census is 232 GiB; the older loops' game records are 8.4 GiB and their census 97.9 GiB. No store holds a census.

**Kept, and why.**

- The big run's census (232 GiB) and labels (23 GiB): it is the run of record, and its per-callback census is what a traffic count would read. Compressing it is open with the user.
- Four generation runs with no ingested store, left whole: `big-run-i139`, `big-run-i139h0`, `big-run-i139h1` and `d6-run2-i006`.
- The older loops' in-loop reads (`*-arm-*`, `*-armla-*`): they have no store and are each loop's strength series.
- The M10 and M11 stores (`sched-*` paired reads, `choice-probes-m11`, the planner checkpoints), `critic-lookahead-cl2` and its forks, the `d6` ingested stores, and the M12 label corpora (`b3-surflab*`, `b4-tgtlab`). The first three are reads or corpora of record; the label corpora are the only supervised labels of the heuristic's choices on the served surfaces, and v2's first rung trains new surfaces against the heuristic.

## Executed 2026-12-10, 23:02 (on the user's word: "removing the previously-discussed old data from M10 through M12")

190 entries, 62.8 GiB by `du` before the removal. The hourly backup of 22:00 holds all of it for the backup's retention window.

| What | GiB | Note |
|---|---|---|
| The `sched-*` reads, mint, sweep and harvests under `data/runs` and `data/trajectories` (29 entries) | 21.1 | ADR-0096's paired reads of record are among them |
| `data/runs/choice-probes-m11` and `m11-mining`, and the six `m11-scorer-*` entries under `data/training` | 5.4 | |
| `m10-*` under `data/runs`, `data/training` and `data/trajectories` (141 entries) | 19.9 | `m10-planner-distill-hand2/last.pt`, which ADR-0096 kept by name, is gone with them |
| `critic-lookahead-cl2` and its forks | 1.9 | `value_pretrain`'s `bank_leaf` can no longer be rerun; the Build 1 bank in `data/runs/m12-build1` is untouched |
| The M12 label corpora `b3-surflab*` and `b4-tgtlab` | 14.7 | The only supervised labels of the heuristic's choices on the served surfaces. `search_distill` and `pay_fit` cannot be refit without a new label run |

- **Checked before:** no test, state row or data file names any of the paths. `selfplay.py`'s `--sched-reliance-store` default still names `m10-reliance-pop-20260827`, which is gone.
- **Checked after:** none of the 190 paths exists, and the three checkpoints of record are present.
- **Held, not deleted:** the d6 stores (19.6 GiB) and the big run's labels (23.5 GiB). The user's word named M10 to M12, and neither is clearly inside it.
## Sizes in this document are logical (found 2026-12-10, 23:30)

`/home` is btrfs mounted `compress=zstd:1`, and `du` on it reports a file's uncompressed length. Every GiB figure above is therefore what the files held, not what the disk gave back. Text compresses about 10 times at that setting (a sample of census files: 10.7; of label files: 8.2); weights, `obs.zst` and jars do not compress and their figures are real.

- The 114.3 GiB of older loops' census and labels deleted on 12-10 freed about 11 GiB (*estimate*, the same ratio).

## Executed 2026-12-10, 23:35 (on the user's word on the d6 stores: "I think deleting probably makes sense")

- **Deleted: 509 d6 stores under `data/trajectories`, 18.8 GiB.** Their game records are `obs.zst`, so the figure is close to real.
- **Kept: 14 d6 stores that code reads by name.** `d6-run6-i019` and `d6-run18-i000` are test fixtures (both tests pass after the deletion); the twelve `d6-run8` stores of iterations 2 to 5 are `scripts/bench_learner.py`'s fixed input.
- **Not touched:** `data/runs/d6-*` (the loops' in-loop reads and run records, 19.8 GiB by `du`) and `data/training/d6-*`, which the list's item did not name. `d6-run11/iter-019` is present.
- **The big run's labels are held** (23.5 GiB by `du`, about 3 on disk). They are the search's value for each option at each searched window, which the lookahead-distillation pilot may read. `O-059`.

