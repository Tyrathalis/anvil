# A second confirming review of the lookahead pilot's integrated code (2026-12-13)

**Doc status:** historical · a review by a fresh Claude (Opus) subagent with no part in the build, filed as received below the rule; the check table above it is the supervising session's.

Astra was at its usage limit until 19:17, so the brief `data/runs/claude-2026-12-13-la-code2/brief.md` (the same as [Neon's](neon-la-code2-review-2026-12-13.md)) went to a fresh Claude subagent that was told not to open any other review of this round. It is a reviewer from the same family as the builders, and so less independent than Astra would be. It ran 16:55 to 17:20 and reran Phase 0's first two steps, the identity on the real loader, and a 300-step dose fit and placebo fit, and it joined the fork smoke's rows.

## What this session checked

This session read the findings and sent each one to its builder as a fix. It recomputed nothing.

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | At the starting values, the X limit (0.025) fails both the dose fit and the placebo fit after 300 steps (0.065 ± 0.024 and 0.041 ± 0.018 on 314 choices). The placebo's void rise changes sign between two fits. | The builders read X at 0.017 at 300 steps on batch 256 and at 0.39 in an earlier synthetic smoke. | **Agreed** that the limits cannot be frozen at their starting values. Calibration is Phase 0's step and goes to the user, with stating limits against the placebo fit as an option. |
| 2 | Only 36 of 15,360 anchor games are in the development matchups, so the anchored limits are read on the searched games' other windows. | Not recounted. | **Agreed.** Limits by stream (trainer fix 3) and a held-out slice of the anchor stores by game (data fix 8). |
| 3 | The dose's checkpoint is chosen from up to 27 by G on one fold while the placebo's is one draw; there is no tool to pair two evaluation files. | Read the plan's rule. | **Agreed.** Trainer fix 4: one rule applied to both, and a comparison at a fixed step beside it. |
| 4 | 27 new pyright errors would fail CI; the `MultiStore` path raises. | Neon found the same. | **Taken.** Data fix 9. |
| 5 | `tilt_void` counts identity voids (142 of 1,624 both-roll voids in the smoke). | Read. | **Agreed.** Data fix 7: a separate `tilt_idvoid`. |
| 6 | The pass limit bounds movement in each direction, not the mean shift. | Read. | Both readings are reported (trainer fix 5); the user chooses with the limits. |
| 7 | No test drives `fit` and `evaluate` on real loader batches. | Read. | **Taken.** Trainer fix 7, data fix 11. |
| 8 | The label "older rule, 91,273" is the old matcher with crashed games kept; the allocation join under the older rule is 90,644. | The builder's own report says the same. | **Taken.** Data fix 10. |

---

**Verdict: land after named fixes.** Every item on both fix lists is made. The seam fits. The identity join is right on real rows of the new fork, and the switched-off trainer stays bit-identical through the real three-stream loader. I reran Phase 0 steps 1 and 2 and they reproduce the builders' figures to the digit. A short dose fit and a placebo fit reproduce the builders' G closely. Nothing in the code needs rework, and nothing stops Phase 0 from running. One thing stops Phase 0's verdict from meaning anything as configured. At the starting value of 0.025, the X limit fails the dose fit and the placebo fit alike after only 300 steps. Read as frozen, it would drop both doses for reasons unrelated to the tilt. That calibration is the user's decision and has to be made before step 3 is read. I wrote nothing in any repository. Scratch is in `/home/tyrathalis/.cache/claude-tmp/claude-1000/s/376595844025/scratchpad/rv/`.

## Defects, ranked

1. **The X limit and the void limit sit at or below the noise of a fit.** (Ran.) Code: `anvil/training/lookahead_distill.py:726-729`, `check_limits` at 795-817.
   - I ran a 300-step fit at T = 0.05, lr 3e-5, batch 128 (32/32/64), then evaluated it on the full development pass. X read 0.065 ± 0.024 on the dose and 0.041 ± 0.018 on the placebo (314 choices, 19 clusters), against a limit of 0.025. So `inside_limits` is false for both.
   - The placebo's void-mass rise changes sign between two 300-step fits: the builders read +0.00127 and I read −0.00144, each with an error of about 0.0004, against a limit of 0.001.
   - What to do: before step 3's verdict is read, calibrate X and void against the placebo fit, or state those two limits relative to the placebo. Report it to the user as the plan requires. This blocks Phase 0's verdict, not its run.

2. **The anchor stream has almost no development population.** (Ran, and inferred for the generation.)
   - Only 36 of the 15,360 anchor games fall in Phase 0's 20 development matchups (`lookahead_data.py:670`, `Folds.keeps`).
   - The anchor stores span 4,426 of the 6,328 possible pairs. So at the generation I expect about 120 anchor games in the development fold (inferred).
   - `evaluate` pools all three streams, so every anchored limit is in effect read on the searched games' other windows (130,082 `choose` windows). The anchor distribution is checked only in-sample.
   - What to do: report the limits split by `stream` (the key is already collated, `lookahead_data.py:736`). Add a fixed by-game held-out slice of the anchor stores to `DevPass`, or say plainly that the anchor stores are not checked. Do this before Phase 0's limits are frozen.

3. **The placebo comparison has no tool, and selection biases it.** (Read and ran.)
   - G against the placebo is a hand computation from the two files' `G_by_matchup`. My paired difference is +0.00109 ± 0.00033 on 20 matchups.
   - The fit rule picks the dose's checkpoint from up to 27 by G on the same fold, while the placebo is a single draw. That favours the dose.
   - My placebo read +0.00027 ± 0.00020 overall and +0.0060 on fired windows (the dose read +0.0114 there). That is the selection effect Neon described.
   - What to do: a small function that pairs two eval files by matchup. Apply the same checkpoint rule to the placebo, or compare at a fixed step.

4. **27 new pyright errors.** (Ran.) The CI gate `.github/workflows/pyright.yml` fails when the count rises above its baseline of 273.
   - Where: `lookahead_data.py:198,396,661,673,865,889,1046-1053`; `lookahead_join.py:258,490,879,884`; `lookahead_target.py:92`; `scripts/lookahead_phase0.py:148,150,344`. The trainer's files are clean.
   - Lines 661 and 673 are a real defect: `AnchorWindows` reads `store.outcomes` and `store._by_game`, which a `MultiStore` from `open_store` lacks, so a multi-store path raises `AttributeError`. All 32 anchor stores are single stores.
   - What to do: fix the types or bump the baseline when this lands.

5. **`tilt_void` counts identity voids as void.** (Read and ran.)
   - Where: `lookahead_target.py:57,107`. A copy that did not offer the indexed option (for example a top-of-library host after determinisation) is not an unplayable option.
   - In the fork's 80-game smoke, 142 of the 1,624 options void on both rolls were identity voids.
   - What to do: decide what the void limit means, and leave out options whose rolls voided only by `id_unresolved` or `no_option` if it means "unplayable".

6. **The pass limit is read on per-window movement.** (Read.) `_pass_summary` (`lookahead_distill.py:787-792`) bounds the mean positive part and the mean negative part of each window's change. The plan's wording suggests a bound on the mean shift. At 300 steps my dose read 0.19 points toward pass and 0.45 away. Name the choice when the limits go to the user.

7. **The tests do not drive the trainer on real batches.** (Read.) No test runs `fit` or `evaluate` with a net on `lookahead_data` batches. `test_the_seam_fits_the_data_modules_signatures` (`tests/test_lookahead_distill.py:554`) binds signatures only, and the identity join is tested on hand-made rows only. What to do: add a two-step CPU `fit` plus `evaluate` on the fixture, and a test row copied from the fork's smoke.

8. **One builder label is wrong.** (Ran.) The "older rule, 91,273" figure is the `reviewers` configuration: the old matcher with crashed games kept. The allocation join with the older rule reads 90,644.

## The eight questions

**1. The fixes.** (Read.) All are present.
- Data list:
  - `choice_on` for forced asks and retries, with no-return ones left out.
  - The first served option's value on identity rows.
  - The full contract checked in `identity_map` and `_picks`, including scan mismatch, `nat_ambiguous` and like options kept as ambiguity.
  - No `nan_to_num`, a temperature check, closed candidates set to −inf, and `check_tilt`.
  - One canonical matchup, rejected at listing and at collation; `source_name`; a 64-bit placebo key; seed-pair clustering.
  - Global listing, attempt pairing, frame checks and census prefixes.
  - Carried leftovers and `DevPass`; lookup-only featurizers.
  - The reconciliation rows; the narrowed `ValueError` catch.
- Train list:
  - The seam adapter and placeholder drop; `choice_on` masking.
  - The placebo fit, and a permutation sanity check with no verdict.
  - Evidence beside each limit and the unexercised list; void unavailable without `tilt_void`.
  - Gradient-finite skip and the first-batch guard; float64 −inf log-probabilities.
  - Top-in-S G; per-matchup sums; readouts kept apart from divergences.
  - Freezes, bf16 defaults and provenance.
- Item 7's float32 `tilt_y` is handled by taking p outside S inside the loss (`lookahead_loss.py:225-240`). That residual is exactly zero.

**2. The seam.** (Read and ran.)
- Every key in `DATA_KEYS` is filled by `collate_lookahead` with the documented dtype and shape. `from_data` refuses a batch missing one and drops the `tilt_y` placeholder, so the loss cannot read zeros. A tilted batch without `attach_tilt` raises.
- The defaults are safe because every example passes through `_identity`: `choice_on` defaults to true, `fold_dev` to false and `matchup` to −1. Unknown matchups are rejected under a split.
- `permute_in_s` permutes `tilt_v` and `tilt_q` together. `attach_tilt` reads `tilt_v`, and G reads the true `tilt_q`.
- The trainer does not use `seed_base` or `seed_index`; G is clustered by matchup, as the plan says.

**3. The identity rows.** (Ran on `optidsmokearm-s{0,1}-20261213`, 80 games of jar `a56adb3c27`.)
- 1,636 rows, 1,524 with identity; 0 set aside by any identity check; 11 set aside by the cross-check (`old_differs`).
- 0 identity and label maps differ; 126 of 126 fired rows have natural, applied and attempted choices in S.
- 321 candidates group several searched options, 31 of them across different ability keys.
- The contract uses `ak` (the decision record's key), which matches the record when `scan_mis` is 0. `ak_u` is correctly not read.
- I checked the risk that a modal spell's realised return carries a chained key unlike `nat_k`. On 12-05 frames the return's `ak` differs from the option's on 0 of 3,394 bridged picks (41 of 2,847 on heuristic seats). So `same_option(realized, nat_e, nat_k)` holds on the searched seat.
- An option the copy did not offer is void or one-roll, and outside S.
- I found no case of a kept row with a wrong (window, candidate, value). The losses run the other way: twin options leave `act_among` unplaced, and 0.7% of rows fall to the cross-check.

**4. The switched-off trainer and the placebo.** (Ran.)
- With the tilt masked on the real three-stream loader (12-05 runs and two anchor stores), 80 steps in bf16 and 60 in fp32 at lr 3e-5 moved 0 of 261 tensors. The guard held, with 8 to 12 `choice_on`-false windows present.
- The placebo is the plan's: the same tilt and batches, values permuted within S keyed by (seed, game, `dec_seq`), and scored on the true values. It is independent of batching and of the dose fit's draws.
- The permutation is uniform, so with two members in S half the placebo windows carry the true tilt. That is a correct null. It also means the placebo's divergence from the teacher is larger: 0.145 against 0.105 nats.

**5. Phase 0.** (Ran.)
- Steps 1 and 2 on all 5,000 games:
  - pilot: 91,352 windows, +1.985 / +1.482 / +1.007 / +0.602.
  - reviewers: 91,273 windows, +1.823 / +1.359 / +0.922 / +0.551; divergence 0.6017 / 0.2442 / 0.0935 / 0.0297.
- Step 3 at T = 0.05, 300 steps: 202,761 development windows, 11,474 tilted. Dose G +0.00136 ± 0.00025; placebo +0.00027 ± 0.00020. The builders read +0.00156 at batch 256.
- G is the plan's definition, with ratio errors clustered by matchup over 20 clusters.
- Beyond the placebo, G can be positive without the student learning what lookahead prefers in five ways:
  - checkpoint selection on the scoring fold (defect 3);
  - the selection effect on fired windows;
  - mass moved outside S, which G ignores (outside-S mass rose 0.004);
  - value-head kind biases, which a shuffle destroys and so the placebo cannot match;
  - decks shared between folds.
- What blocks is defect 1.

**6. Robustness at size.** (Ran and read.)
- Census files are 2.2 GB a run and indexed per pass by streaming, which is fine.
- The loader at default buffers used about 14 GB of system memory (the change in `free`; inferred).
- Growth is bounded: unique-window sets, development columns and counters.
- Crashed games, reissued attempts and census caps are handled.
- An unexpected exception in a worker stops the fit loudly.

**7. Tests.** (Ran.) 155 pass across the five lookahead files and `test_search_join.py` in 34 s; ruff is clean. What they miss is defect 7.

**8. Fixes in order:**
1. Settle the X and void limits against the placebo. This blocks Phase 0's verdict.
2. Report the limits per stream, or add a held-out anchor slice. This should come before the limits are frozen.
3. A paired comparison helper and a matching checkpoint rule for the placebo.
4. Pyright, including the `MultiStore` access.
5. Decide whether identity voids count as void.
6. Name how the pass limit is read.
7. The integration test.

## Not checked

- The server round trip and live serving.
- A 4,000-step fit.
- Batch 256 at the GPU cap.
- The fork's Java beyond the `Obs` return and option serialisation.
- Searched rows at generation scale: the smoke is 80 games.
