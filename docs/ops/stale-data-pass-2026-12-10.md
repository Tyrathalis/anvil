# The M13 stale-data pass — kill list for sign-off (2026-12-10)

**Nothing has been deleted.** This is the inventory and the proposed list ([ADR-0139](../decisions/ADR-0139-m13-closeout.md), decision 8). The inventory behind it is [stale-data-inventory-2026-12-10.tsv](stale-data-inventory-2026-12-10.tsv): every top-level entry of `data/runs`, `data/training` and `data/trajectories` touched since the M12 pass (2026-11-16) or named for M13 or the big run, 7,419 entries, with its size in MiB from `du -s`. The rest of the [M12 list](stale-data-pass-2026-11-16.md) is still open with the user and is not repeated here.

## Where the space is

`data/` holds 1.6 T and the volume has 1.5 T free, so nothing here is urgent. No reference count by grep was run for this pass; the keeps below are named from ADR-0139 and the state table.

| Class | GiB | Entries | What it is |
|---|---|---|---|
| The big run | 480 | 3,499 | Held whole by the M12 pass; its three thinning options are still open there |
| The arms' generation output under `data/runs` | 201 | 1,731 | Raw `workers/` output and in-loop reads of the control, the second control and search off |
| The arms' checkpoints under `data/training` | 102 | 3 | 65, 65 and 178 iterations at about 334 MiB each, with loop state and analysis |
| The arms' ingested stores under `data/trajectories` | 81 | 1,541 | One store per iteration |
| Reads (`*arm-s0-*`, `*arm-s1-*`) | 79 | 172 | Promotion reads, head to heads, the ladder, the era bridge, the precon reads |
| Other M13 runs | 65 | 47 | 40 of it is two directories of probe sums; the rest is critics' caches, probes and diagnostics |
| Other M13 training and stores | 5 | 19 | The critics and their diagnostics |
| Smokes | 3.3 | 85 | |

## Unconditional keeps

- The checkpoint of record `data/training/m13-nosearch/avg-169-173`, and `big-run/iter-405`.
- Each arm's loop state, `monitor.jsonl`, `analysis` and the iterations a record cites by path: `m13-control/iter-059` and `iter-064`; `m13-control2/iter-060` to `iter-064`; `m13-nosearch/iter-169` to `iter-177`.
- The fresh on-policy set `onp405-0` to `onp405-7` (runs and stores, 2 GiB) and the pair-fork set.
- The served jar `data/runs/m13-pin-a/forge-audit-a2.jar` and the reference reads on the pin (`promo-i405pin*`, `pamcckarm*`, `la405pinarm*`).
- Every directory an arm record under `docs/data/arms/` names, and every `docs/data/reads/` source.
- The critics' `best.pt` files (`m13-critic-2`, `m13-critic-sp`, `m13-critic-td`) and the gate reports (`data/runs/m13-gate2`, `m13-gate3`: reports, tables and chains, not the sums).

## Decision 1 — the kill candidates (about 55 GiB)

| What | GiB | Note |
|---|---|---|
| Probe sums: `data/runs/m13-onp-probe/sp` and `data/runs/m13-gate2/td` | 40 | Rebuildable from the fresh set and the two critics by rerunning the probes. Neon's review read them; its scratch is in `data/runs/neon-2026-12-10-gates/` |
| The earlier probes' sums and caches (`m13-grad-probe`, `m13-grad-probe-ctl`, `m13-gae-probe`, `m13-gae-debias`, `m13-gae-cross`, `m13-critic-oof`, `m13-crn-check`) | about 10 | Their reports stay; superseded by the fresh-set probe |
| Smokes (85 entries, `m13s-*` and `*smoke*`) | 3.3 | |
| `data/training/d4-critic-fullvis` | 0.2 | Retired as the Ante evaluator on 12-09 (ADR-0125). **It is named by old Ante certs; say if it should stay as a cert asset** |
| The critic diagnostics (`m13-critic-diag-both`, `-decorr`, `-lr1e5`) | about 1.7 | Their reads are in the record |

## Decision 2 — the arms (about 384 GiB)

Three options, each for the user's yes or no:

- **Per-iteration weights.** Keeping the cited iterations frees about 95 of 102 GiB. A weight average or a retrain of any other iteration is then not possible.
- **Raw `workers/` output under `data/runs`.** About 185 GiB sits beside same-named ingested stores. Deleting it keeps `run.json`, `games.jsonl`, `summary.json` and `mu.jsonl` (the ADR-0052 rule) and needs a completeness check of each ingested store first. The second control's stores are the only games made on the corrected tree.
- **The in-loop reads** (`m13-*-arm-*`, `m13-*-armla-*`, about 16 GiB) have no ingested store and are the arms' strength series. Proposed: keep.

## Decision 3 — the reads (79 GiB)

Proposed: keep every read on the pin `24598437de` whole, and for reads on earlier jars (the ladder, the era bridge, the 11-25 and 11-29 promotion reads; not summed here) keep `games.jsonl`, the reports and the server logs and delete `workers/`. No figure from an earlier jar compares with one on the pin (ADR-0138), so their games are evidence of record and not inputs to a new read.

## Outcome (2026-12-10, on the user's sign-off: "I agree with those deletion recommendations, I lean towards deleting the unneeded worker output")

**Deleted, about 92 GiB by `du` before each removal:**

| What | GiB | Note |
|---|---|---|
| `probe.pt.sums` and `probe.pt.mean` in the nine probe directories of decision 1 (55 files) | 49.7 | Each directory keeps its `probe.pt`, config, logs, reports and tables |
| The 85 smoke entries | 3.2 | None held a `drills.jsonl` |
| The three critic diagnostics under `data/training` | 1.7 | |
| `obs.zst` and `obs.idx.jsonl` under `workers/` of the arms' 1,540 generation runs | 8.2 | Every game was first matched to its ingested store by seed, record count and raw and compressed length; 1,540 of 1,540 runs matched |
| `workers/` of 37 reads on earlier jars: the ladder (`lad-*`), the era bridge (`eb-*`), and the 11-25 and 11-29 promotion reads (`promo-ctl*`, `promo-ns*` without `avg5`) | 27.0 | `games.jsonl`, `pairs.txt`, `run.json` and `summary.json` stay |

**Kept against the list:** `data/training/d4-critic-fullvis` (0.2 GiB), since old Ante certs name it as their evaluator.

**Two corrections to this list, found by the check before deleting.**

- **Decision 2's second option was mis-sized and mis-described.** The arms' `workers/` output is 108 GiB, not about 185, and only 7.6 GiB of it duplicated the ingested stores. The rest is `census.jsonl` (92 GiB, one line per engine decision callback), `labels.jsonl` (7 GiB) and logs (1.4 GiB), none of which is in a store. They are kept. The census is the input a traffic count of the decision surface would read, which is the first piece of the v2 pre-charter work. It is uncompressed text and could be compressed in place rather than deleted.
- **Decision 3 named four groups and the rule matched more.** Fifty more read directories on earlier jars hold 17.8 GiB of `workers/` and were not named in the list put to the user: `b1tape-srch`, `h2h-ns-ctl`, `maskproof-*`, `mcck`, `pc-asis`, `pc-idmean`, `pc-idnull`, `rf-*`, `rgate`. They were held for the user's word and their `workers/` was deleted on it the same evening ("Delete them", 20:39); the same four files stay in each.

**Still open:** the per-iteration weights (about 95 GiB), and whether the census is compressed.

**Later the same evening (22:31), on the user's word:** the arms' per-iteration weights are thinned, 269 files and 76.3 GiB. Kept: every iteration a document cites by path, every 20th, and each arm's last (`m13-control` 0, 20, 40, 59, 60, 64; `m13-control2` 0, 2, 4, 19, 20, 39, 40, 60 to 64; `m13-nosearch` 0, 20 to 160 by 20, 59, 119, 154, 169 to 177, and the average of record). Each thinned iteration keeps its `mu.jsonl`, config, metrics and logs. The older eras' deletions of the same evening are in the [M12 pass](stale-data-pass-2026-11-16.md).

**The census is compressed (23:09, on the user's word: "we should go with compressing the census").** `scripts/census_compress.sh` compressed the 311,079 `census.jsonl` files of the big run and the M13 arms in place at zstd level 12: about 338 GiB became 9.6 GiB (6.3 for the big run, 3.3 for the arms and their in-loop reads). Each `census.jsonl.zst` passed zstd's integrity test before its original was removed, and no file failed. `anvil/store/census.py` finds and reads either form; `scripts/arms_report.py` and `scripts/surface_served_census.py` go through it. A live loop's own tallies read the uncompressed files it has just written and are unchanged. The census of other runs (114.7 GiB) is not compressed; it is registry item `O-069`.
## Sizes in this document are logical (found 2026-12-10, 23:30)

`/home` is btrfs mounted `compress=zstd:1`, and `du` on it reports a file's uncompressed length. Every GiB figure above is therefore what the files held, not what the disk gave back. Text compresses about 10 times at that setting (a sample of census files: 10.7; of label files: 8.2); weights, `obs.zst` and jars do not compress and their figures are real.

- **The census compression freed about 22 GiB, not 328.** The 338 GiB of census held about 32 GiB on disk before and holds 9.6 now (*estimate*: the sample's ratio applied to the whole).
- The other runs' census (114.7 GiB by `du`, about 11 on disk) is recommended left as it is; `O-069`.

