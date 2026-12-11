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
