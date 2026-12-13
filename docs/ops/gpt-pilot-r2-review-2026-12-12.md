# GPT review of the scorer pilot's second round, 2026-12-12

**Doc status:** record · an independent review by GPT-6.3 Astra, run through the Codex CLI in a read-only sandbox (21:43 to 21:58, rc 0; brief and log in `data/runs/gpt-2026-12-12-pilot-r2/`). Run `v2-scorer-r3` was generating games throughout, and the brief limited the review to 8 CPU threads and no GPU. The launching session's check of each finding is the table below; the report follows the rule unedited. A [Neon review](neon-pilot-r2-review-2026-12-12.md) ran on the same brief at the same time.

## The launching session's check

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | The third round changes the amount of data, the passes over each store and the positions at once, so a gain cannot be put down to the student's own positions, and its drift figure is read on a new population. | Read the round's script and arm file. | **Agreed.** The round tests a recipe and not a cause. The fixed-population table Astra asks for (both students on the teacher's games, on the second round's games and on the third's) is added to the arm file's hand reads before any result. |
| 1 | The first round's sampled self-play drift was 0.23 points and its greedy read drift 1.43: two different instruments. | Reread both `eval.json` files. | **Confirmed**: 0.7968 on 28,898 against 0.7991 on 13,095, and 0.7692 against 0.7835. |
| 2 | Confirm-yes over the first 96k read is +42 net games, +41 of them on the 195 Light-Paws pairs (+21.03 ± 3.50pp) and +1 elsewhere (+0.02 ± 0.23pp). | Recomputed from the arms' game files. | **Confirmed to the digit.** |
| 2 | The refit reads +0.37 ± 0.64pp over the confirm-yes arms, so the retraining bought nothing shown beyond the forced answer. | Recomputed. | **Confirmed** (+18 net games on 4,997 pairs; outside Light-Paws the refit reads +0.43 ± 0.66pp over the first round's 96k). The close's "about half the gap recovered" is the forced answer's gain plus a difference of that size. |
| 3 | The drift fall is 2.33 points from the counts (116,080 of 148,056 against 117,132 of 153,967), and its standard error by game is near 0.18, so the 95% interval is about 1.98 to 2.67 and the 2-point line sits inside it. | Recomputed the counts from the saved figures. The standard error is Astra's, from 50 seeds on CPU. | **Counts confirmed**; the close's 2.32 came from subtracting rounded figures. The interval is not recomputed. The close gave no uncertainty and should have. |
| 3 | Agreement over all priority choices falls only from 95.98% to 95.65%, and rises where the teacher passes. | Reread the saved figures for all priority choices. | **Confirmed** (0.9598 and 0.9565). The split where the teacher passes is not recomputed. |
| 4 | By the first differing answer, the 96k checkpoint's loss to the teacher sits in priority choices (−41.5 of −61.5 net games), and ordering or set first-differences cover 97 games. Against the 48k checkpoint, 96k gains where both act and loses where one passes. | Not recomputed. | Not checked. It needs the answer tapes read in full. |
| 4 | The 96k checkpoint follows the teacher 6.09 ± 0.47 answers longer than the 48k one before first differing. | Not recomputed. | Not checked. |
| 5 | The coverage counter counts a record as answered when a bridge was available and as windowed when a task maps, so it overstates both. The 139 answers without a window are trivial asks (empty or one-option lists) but for three mode answers the mode gate deferred. | Read `coverage`, `_task_of` and the fork's `Surfaces.java:170–184`. | **Confirmed by reading.** The counter's claim in the record (12-12 09:50) that every bridged callback has windows is weaker than written: it shows a task mapping, not a constructed window. Entered in `O-082`. |
| 6 | The packet prints 4,998 pairs for the confirm-yes and the 96k-over-48k reads; both have 4,997. | Read the two read records. | **Confirmed** (`paired_n` 4,997 beside `n_scored` 4,998). The record's 20:40 entry copied 4,998 for the budget pair. This is the defect already in `O-082`, not yet fixed. |
| 6 | Rule `budget-closing-r2` has `min: 1` beside a consequence that describes the miss. | Read the arm file. | **Confirmed.** The rule trips when the gain is shown and its text describes the other branch. The first round's rule has the same form. The third round's rule is written the right way round. |
| 6 | The round scripts can exit clean after a failed pairing. | Read the scripts. | **Confirmed by reading**; the pairing blocks carry no failure check. Each pairing's output was read by hand at the close. In `O-082`. |
| Q1 | The 48k read skipped seat 1 game 1743, and the close does not say so. | Read `skips.json`. | **Confirmed.** The close reported the 96k read's two voids and missed this. |
| Q2 | The record quotes teacher-forced block agreement (0.714 to 0.777) where the line reads the student's own picks (0.716 to 0.783). | Reread the tables. | **Confirmed.** No flag changes. |
| Q2 | The plan's amendment 3 still describes drift on 480 sampled self-play games; the second round's arm file changed the instrument before launch. | Read both. | **Confirmed.** The change was written in the arm file before the launch and told to the user, and the plan was not updated. |
| Q4 | The third round's arm file omits the 24k gain pair the script computes. | Read both. | **Confirmed**; added to the arm file before any result. |
| Q4 | The gain rule has about 39% power at +0.47pp and 61% at +0.84pp. | Arithmetic on a 0.66pp standard error. | **Agreed.** |
| Q6 | `--confirm-yes` with `--sample` would write the behaviour record before the override. | Read `server.py`. | **Confirmed by reading**; no run used the two together. In `O-082`. |

---

**Verdict. Let round three finish, and amend its analysis before its results arrive.** Round two is a credible failure of the agreed pass line. I reproduced its strength differences, and the missing confirmation decision has been repaired. Two reported pair counts are wrong, without changing either verdict. The surface and drift flags follow the second round’s registered rules, but the evidence does not establish that either explains the remaining loss. The strongest new result is that forcing confirmations recovered 42 net wins, 41 of them on Light-Paws decks. The remaining loss is considerably more dispersed. Round three is a worthwhile test of a particular training recipe, with limited power to detect a modest improvement. It cannot by itself establish whether drift caused the gap. I would keep the unified scorer and supervised first rung, retain inherited weights as a fallback, and leave the fresh-network assumption unsettled.

Throughout this report, **read** means obtained from a file or source code, **recomputed** means calculated independently from stored records, and **inferred** means my interpretation. Unless otherwise stated, differences are percentage points of game score with one standard error. I worked at Anvil `a63669f`, read only, with CPU inference and no GPU use.

# Ranked findings

## 1. Round three changes the training distribution in a useful way, but its proposed drift comparison cannot identify the cause

**Design limitation. High confidence. No reason to stop the run.**

**Read.** `scripts/v2_scorer_r3.sh:29–56` and `docs/data/arms/v2-scorer-pilot-r3.yaml:1–12,76–88` prescribe a fresh fit with eight additional stores, then a paired strength comparison and a new measurement on the resulting student’s own games.

The intervention simultaneously changes:

- The number of distinct games available to train on.
- Which policy generated some positions and their preceding choices.
- The number of times the original games are revisited at fixed compute.
- The training order, even with the same random seed.
- The distribution of positions on which the new student’s drift is subsequently measured.

The last change matters especially. A better policy could take itself to more difficult positions, lowering agreement. A worse one could avoid difficult positions and improve agreement.

**Recomputed.** The original fit uses 15,050 training games. The new stores should contribute 3,762 training games and 78 held-out games if generation completes with the intended indices. Only 940 new training games will be against the heuristic, with one model seat each. Most of the intervention is sampled self-play. The diagnostic that triggered it used greedy play against the heuristic.

There is a useful existing counterexample. Round one’s registered sampled-self-play drift was **0.23pp**. Its later greedy-read drift was **1.43pp**. These are substantially different instruments.

**What I would do.** Keep the run and register an additional comparison now. Evaluate both students on all three fixed populations below, once round three's read stores exist.

| Evaluation population | Round-two 96k | Round-three 96k |
|---|---:|---:|
| No-carry teacher’s greedy games | Already available | Measure |
| Round-two student’s greedy games | Already available | Measure |
| Round-three student’s greedy games | Measure | Measure |

Use the same teacher, featurizer, precision and game inclusion rules throughout. Record per-game sufficient statistics. The particularly informative comparison is whether the new student improves **more on the old student’s games than on the teacher’s games**. That is a direct test of whether it learned to handle positions on which its predecessor struggled.

Also evaluate both students separately on the held-out portion of the eight new stores. The planned `b96k-orig` read is correct and important.

A matched addition of 3,840 fresh teacher games would separate the benefit of student-generated positions from the benefit of additional data. I would reserve that expense for a result important enough to warrant attribution.

## 2. The missing confirmation decision had a large, exceptionally concentrated cost. That defect no longer explains the residual

**Recomputed finding. High confidence.**

I streamed the game records, joined on seat and index, and mapped deck IDs to commanders through `data/pool/pool-cf2ca6ba.json`.

| Comparison | Pairs | Net score | Difference |
|---|---:|---:|---:|
| Round-one 96k with confirm-yes over ordinary round-one 96k | 4,997 | +42 | +0.84 ± 0.26 |
| Same comparison, model playing Light-Paws | 195 | +41 | +21.03 ± 3.50 |
| Same comparison, all other model decks | 4,802 | +1 | +0.02 ± 0.23 |
| Round-two 96k over confirm-yes | 4,997 | +18.5 | +0.37 ± 0.64 |
| Round-two 96k over ordinary round-one 96k | 4,996 | +61.5 | +1.23 ± 0.66 |

The first intervention changed one served answer mechanism while keeping the checkpoint fixed. It is much stronger evidence about the cost of the defect than comparing two separately fitted networks.

**Recomputed.** Against the same-jar no-carry teacher, round-two 96k scores **+0.51 ± 2.95pp on the 195 Light-Paws games**, and **−1.30 ± 0.70pp on the remaining 4,803**. The original specific regression has disappeared.

**Inference.** The direct intervention establishes a material cost from the first round’s omission. It provides little evidence that retraining the corrected network bought further strength beyond that intervention. The uncertainty on the latter comparison remains large.

**What I would do.** Close O-080 as a repair to the training path. Preserve the Light-Paws check as a regression test. Keep a separate v2 requirement for representing what the optional trigger actually does. Matching a teacher that essentially always says yes is a much easier achievement than learning when to decline.

## 3. The drift flag is real as a descriptive measurement, and marginal as a threshold decision

**Measurement limitation. High confidence in the aggregate, moderate confidence in its uncertainty.**

**Recomputed from the saved evaluation numerators and denominators.** The relevant files are `data/runs/v2-scorer/{diag,r2}/greedy/*/eval.json`, especially `choose` and `choose_act`.

| Student | Teacher’s games | Student’s games | Fall |
|---|---:|---:|---:|
| Round one | 116,021 / 148,072 = 78.354% | 119,269 / 155,050 = 76.923% | 1.432pp |
| Round two | 116,080 / 148,056 = 78.403% | 117,132 / 153,967 = 76.076% | 2.327pp |

The second fall rounds to **2.33pp** using the underlying counts. The reported 2.32 results from subtracting the displayed four-decimal agreements.

The aggregate files do not preserve the per-game error counts needed for an exact paired uncertainty calculation. Treating decisions as independent gives 0.153pp and 0.151pp SE for rounds two and one respectively. That assumption is inappropriate for repeated decisions in games.

**Additional CPU recomputation.** I selected 50 random seed indices without replacement using `random.Random(435)`, retained both seats for every index, and reconstructed priority windows from the round-two and no-carry trajectory frames. I ran the teacher and student on CPU in bfloat16, restricting student scoring to teacher-active choices. The 100 matched game pairs contained 2,694 and 3,033 teacher-active choices respectively.

I estimated the variance of the difference of the two agreement ratios using each game’s residual, correct choices minus aggregate agreement times eligible choices, divided by the corresponding full-population mean count. Grouping the mirrored seats by seed gave a projected full-read SE of **approximately 0.175pp**. The same calculation treating games separately gave 0.159pp.

That puts the approximate 95% interval for the second fall at **1.98 to 2.67pp**. This is a sample-based uncertainty estimate. Its own precision is limited by the 50 seed clusters, rare long games and CPU reconstruction.

**Inference.** There is convincing evidence of a change in agreement between the two populations. Whether the population fall clears exactly 2pp is much less secure. The distinction matters because the recommendation changes at that line.

There are two further qualifications.

- The same teacher stores produce slightly different teacher-active denominators across the two offline evaluations, 148,072 and 148,056, despite exactly 1,049,145 real priority choices in each. The added callback changes batch composition. Numerical and reconstruction effects are plausible explanations. The difference is too small to explain the result.
- The round-two all-priority agreement falls only from **95.977% to 95.649%**. Where the teacher passes, agreement actually rises from **98.865% to 98.998%**. The flag measures a particular conditional failure.

The 2.33pp fidelity loss and the 1.47pp strength loss are measured on different scales. There is no established conversion between them.

**What I would do.** Keep the flag, report its uncertainty, and remove any language implying that the fraction of lost games attributable to it has been measured. Preserve per-game counts for future evaluations and report paired uncertainty with seed and matchup clustering.

## 4. The 48k and 96k checkpoints really do differ in behavior. Their gains and losses cancel in play

**New empirical finding. Moderate confidence in its interpretation.**

I streamed the compressed answer tapes for round-two 48k, 96k and the no-carry teacher from their respective `workers/inv-*/obs.zst` files using the frame indices. I compared successive recorded lines, requiring identical preceding observations before classifying a first different answer. The answer format is documented in Forge’s `AnswerTape.java:27–41`; pass is option zero in `anvil/bridge/server.py:994–996`.

**Recomputed.** Against the no-carry teacher, 96k’s first differing answers break down as follows.

| First difference | Games | Net student score |
|---|---:|---:|
| Both play a land, different options | 1,111 | 0 |
| Both act, different options, other cases | 1,097 | −23.5 |
| Student passes, teacher acts | 926 | +3 |
| Student acts, teacher passes | 888 | −21 |
| Same priority option, different plan details | 110 | 0 |
| Mulligan keep or tuck | 345 | −3 |
| Ordering or set | 97 | −2 |
| Attack or block | 85 | −3 |
| Other differences or no different answer | 339 | −12 |
| **Total** | **4,998** | **−61.5** |

The four priority-option categories together account for **4,022 games and −41.5 net score**, or −1.03 ± 0.76pp within those games. The ordering and set categories together read −2.06 ± 4.14pp on just 97 games. There was one unmatched observation divergence and 28 games with no differing answer.

The more revealing comparison is 96k directly against 48k.

| First difference between students | Pairs | Net 96k score | Difference |
|---|---:|---:|---:|
| Both act with different priority options | 2,255 | +24.5 | +1.09 ± 1.02 |
| One passes and one acts | 1,656 | −25 | −1.51 ± 1.13 |
| Everything else | 1,086 | +3 | +0.28 ± 1.34 |
| **All** | **4,997** | **+2.5** | **+0.05 ± 0.66** |

In the 770 games where 96k first passed while 48k acted, 96k lost 23 net games, −2.99 ± 1.57pp.

I also compared how long the two students followed the teacher before their first discrepancy. On their common 4,997 games, the median common prefix rose from 29 answers to 33. The mean increase was **6.09 ± 0.47 answers per game**. The prefix lengthened on 1,468 games, shortened on 835 and stayed unchanged on 2,694.

That is evidence that the held-out improvement reaches actual play.

**Inference.** There is no contradiction between longer imitation and level strength. The first different answer is an excellent way to select investigations, but its eventual outcome includes the entire rest of the game. These are exploratory partitions, and the observed offsets can include noise. I would investigate pass-versus-act boundaries before redesigning either flagged surface.

## 5. The coverage counter overstates both its numerator and its denominator

**Code defect. High confidence.**

`anvil/training/scorer_distill.py:171–186` calls `_task_of` and labels the result a window. Actual construction happens later in `dataset.py:555–576,625–646,767–780,796–804`. A mapped task can still yield no example. A constructed example can also contain no real choice under `scorer_loss.py:74–84`.

There is a second issue upstream. Forge’s `Surfaces.java:170–184` marks the observation `by:"bridge"` when a bridge is available for the surface. The actual ask subsequently checks for enough options and whether there is a choice, at lines 243–250, 265–272, 753–755 and 1408–1415.

Consequently, a record tagged `bridge` need not have been answered by the model.

**Recomputed.** I reconstructed the coverage procedure on 300 games shuffled with seed zero from the 32 stores in the saved round-two fit order, applying the same model-seat filters. This sample gave 623 confirmations, so it is demonstrably different from the morning’s unpreserved 482-confirmation sample.

The same three problem methods appeared.

| Method | Tagged records | Rejected by `_task_of` | Reason |
|---|---:|---:|---|
| `chooseSingleCardForZoneChange` | 2,069 | 65 | Empty option list |
| `chooseSingleEntityForEffect` | 1,201 | 63 | 51 empty lists and 12 singleton lists |
| `chooseModeForAbility` | 659 | 13 | 10 singleton lists and 3 multi-option null returns |
| **Total** | **3,929** | **141** | **138 trivial, 3 genuine asks** |

All 141 had a null return. I joined the three multi-option mode records to their actual census records. Each had `ok:false, gate:"defer"`:

- `v2t405-self7`, game 3727, turn 6.
- `v2t405-h0x1`, game 8308, turn 11.
- `v2t405-self2`, game 1323, turn 30.

The model answered, the mode gate rejected its answer, and the natural response was null. See Forge `Surfaces.java:1417–1450` and `CensusPlayerController.java:873–884`.

I also ran actual window construction for the relevant records. For example, **4,676** `orderSimultaneousSa` records accepted by `_task_of` produced no window, while 690 produced one. Trivial calls are excluded later by `surface_fields` in `anvil/policy/surfaces.py:167–213`.

**Inference.** This explains the mechanism behind the reported 139 of 3,222. Most are very likely non-decisions. I cannot certify the exact partition of those particular 139 without their sample specification. The multi-option exceptions are genuine holes in the diagnostic and training path.

**What I would do.** Count, separately, the engine opportunities, actual asks, returned answers, applied answers, constructed windows and factors receiving loss. Reconcile these by callback and reason. For teacher distillation, a null final return need not exclude a valid first-factor teacher distribution if its candidates can be reconstructed.

The new callback map itself is correct. The new counter and test do not establish the stronger claim that every served decision is supervised.

## 6. The closeout packet repeats a known pair-count error, and the new run scripts can conceal failed comparisons

**Reporting and robustness defects. No effect on round two’s point estimates.**

**Recomputed.** Both the confirm-yes comparison against its original checkpoint and the 96k–48k comparison have 4,997 pairs. Both print 4,998 in the packet. The saved JSON for the latter already contains the right `paired_n` at `docs/data/reads/v2r-96k-over-48k.json:9–14`.

`scripts/arm_close_report.py:81–90,175–179` computes both numbers and prints `n_scored`. The recorded round-two budget count at `docs/design/m13-running-record.md:1264` repeats the mistake.

There is also a misleading rule consequence at `docs/data/arms/v2-scorer-pilot-r2.yaml:93–98`. It says a gain is not shown if the rule with `min: 1` triggers. That is the opposite of its intended meaning. The rule did not trigger this time, and the human conclusion was correct.

`scripts/v2_scorer_r2.sh:30–34,39–42` and `scripts/v2_scorer_r3.sh:52–58` do not propagate every pairing failure. A failed comparison can be followed by a successful command and a successful script exit. The promotion helper has a similar issue in its pipelines at `scripts/m13_promo_read.sh:33–35,79–94`.

**What I would do.** Print scored and paired counts, show skipped indices, and make the raw statistic available to the rules before rounding. Require a successfully parsed result for every registered comparison. The current scripts’ newest-directory selection and completion markers deserve the existing O-082 fix.

# Answers to the seven questions

## 1. Are round two’s results right?

**Yes, with the reporting and coverage qualifications above.**

I independently streamed `games.jsonl` from the named arms with `.venv/bin/python -B`, used `anvil.evals.game_score` for the standing scoring convention, checked every actual common game’s seed, ordered decks, first player and profiles, and recomputed the sample standard error of the paired differences. I did not invoke the project’s reporting scripts because their current loaders read whole outcome files.

| Comparison | Usable pairs | Difference |
|---|---:|---:|
| Confirm-yes − original 96k | 4,997 | +0.84 ± 0.26 |
| Confirm-yes − ordinary 405 | 4,998 | −1.82 ± 0.68 |
| Confirm-yes − no-carry 405 | 4,998 | −1.60 ± 0.67 |
| Round-two 24k − ordinary 405 | 5,000 | −3.47 ± 0.72 |
| Round-two 48k − ordinary 405 | 4,999 | −1.52 ± 0.70 |
| Round-two 96k − ordinary 405 | 4,998 | −1.47 ± 0.70 |
| Round-two 24k − no-carry 405 | 5,000 | −3.25 ± 0.71 |
| Round-two 48k − no-carry 405 | 4,999 | −1.32 ± 0.69 |
| Round-two 96k − no-carry 405 | 4,998 | −1.23 ± 0.68 |
| Round-two 48k − 24k | 4,999 | +1.95 ± 0.67 |
| Round-two 96k − 48k | 4,997 | +0.05 ± 0.66 |
| Round-two 96k − 24k | 4,998 | +2.02 ± 0.69 |
| No-carry 405 − ordinary 405 | 5,000 | −0.22 ± 0.51 |

**Recomputed checks.**

- All compared arms use the same 200-pair file, seed base 20261107, five games per pair, Commander pool `cf2ca6ba`, mirrored bridge seats and re-asks. No mismatches in actual common game identities were found.
- Round-two 48k skipped seat 1 game 1743 after two worker failures, confirmed in `r2/b48k/plain.log:245–267` and `skips.json`. Round-two 96k voided seat 1 games 841 and 2178. The confirm-yes arm voided 15 and 841 in seat 1.
- Round-two 96k scored 2,917 wins and one rules draw in 4,998 scored games, with 36 caps. Treating caps as half changes the ordinary-teacher difference to −1.36 ± approximately 0.70pp. The rule still fails.
- Clustering by the 195 unordered matchups gives SEs of 0.65pp for 96k versus ordinary 405, 0.60pp versus no-carry 405 and 0.64pp for 96k versus 48k. The direction and interpretation survive.
- The 15,360 original store games have distinct seeds and no exact seed overlap with the read. The validation split has 310 games. The saved configuration selects teacher step 984387, 15,050 training games, seed zero and the intended three branch points. All saved final evaluations agree with the last validation entries in their streamed metrics files.

**Read and recomputed.** The ordinary reference used the older `24598437de` jar, hash beginning `6cd8a09e`. The students and no-carry reference used `2d10c8b369`, hash beginning `574d6774`. This is the intended exception, supported by the recorded 500/500 matching main traces in `data/runs/fb-pair-proof-20261210/run.log`. The same-jar comparison independently misses the line.

The model logs identify the intended checkpoints, greedy serving, zero pass adjustment and target masking. I loaded the teacher checkpoint on CPU and confirmed zero nonzero entries in both carry projection weights and biases, and in the candidate ability projection. The no-carry comparison is useful as a same-jar reference. It does not test the value of learned carry information.

**Recomputed directly from the census streams.**

| Arm | Declined confirmations | All recorded confirmations |
|---|---:|---:|
| Original 96k | 1,075 | 5,709 |
| Confirm-yes | 0 | 5,640 |
| Round-two 24k | 0 | 5,271 |
| Round-two 48k | 0 | 5,423 |
| Round-two 96k | 0 | 5,387 |
| Ordinary teacher | 0 | 5,616 |
| No-carry teacher | 0 | 5,529 |

These are full census counts, including partial void games. The 96k scored-game subset contains 5,373 confirmations. The confirm-yes server logs count 535 and 522 overridden responses across its two servers. Their sum need not equal the old arm’s 1,075 declines because the intervention changes subsequent play.

I found no comparable second missing callback. I would nevertheless decline to certify exact train-serve parity on every decision. The coverage defect, mode deferrals, teacher forcing, answer realization and the one recorded `assignCombatDamage` server error prevent that stronger conclusion.

## 2. Is the close sound?

**The operational verdict is sound. Its causal wording is too strong.**

**Read and recomputed.** The governing lines are `docs/design/v2-scorer-pilot.md:45–60`, together with the round-specific pre-registration at `docs/data/arms/v2-scorer-pilot-r2.yaml:5–14`.

- **Pass:** Failed. The ordinary-teacher estimate is 0.47pp below the line, only 0.67 SE away. Its approximate 95% interval is −2.84 to −0.10pp. Failure of the point-estimate rule does not establish that the true deficit exceeds 1pp.
- **Carry:** The same-jar teacher comparison also fails the point rule. No evidence supports a substantial carry effect.
- **Surfaces:** Both flags follow the written thresholds.
- **Drift:** Flagged under the round-two protocol. The original plan’s amended text still specifies 480 sampled self-play games. The newer arm explicitly substitutes greedy read games before launch. It is a legitimate protocol amendment and should be reflected in the living plan.
- **Budget:** The last doubling’s gain is not shown. Its approximate 95% interval is −1.25 to +1.35pp. There is appreciable evidence of improvement across the two doublings together.
- **Line 3:** Does not apply. Two diagnostics fired, and the three endpoints are visibly inconsistent with a claim of flat performance throughout. The amendment at line 59 makes the last doubling decisive only when the other flags are absent.

The surface arithmetic from the two round-two `eval.json` files is as follows.

| Factor | Real choices | 48k agreement | 96k agreement | KL reduction |
|---|---:|---:|---:|---:|
| Ordering | 2,297 | 83.89% | 84.94% | 9.25% |
| Set | 859 | 76.14% | 77.18% | 4.78% |
| Block, free decode | 1,496 | 71.59% | 78.28% | 21.02% |
| Attack count, free decode | 6,110 | 95.02% | 95.96% | 24.91% |
| Attack target | 331 | 91.24% | 90.63% | −11.42% |
| Yes/no | 1,293 | 97.45% | 97.91% | 16.12% |

The record quotes teacher-forced block agreement, 71.4% to 77.7%, in place of the registered free-decode figures. The correction does not change the flag.

Round one’s ordering and set KL reductions were 11.37% and 19.07%. A binary threshold that changes verdict across two such similar fits is a poor basis for committing to a different architecture. The paired uncertainty of these KL changes is unavailable from the aggregate files.

I agree with holding O-083 open. I would replace “the gap traces to” in the plan’s close with “the diagnostics flag.” Those are different scientific claims.

## 3. Where is the remaining gap?

Findings 2 and 4 give the strongest localization. I made four further checks.

**Recomputed, by seat.** Against ordinary 405, 96k reads −1.60 ± 0.97pp in seat 0 and −1.34 ± 1.01pp in seat 1. Going first reads −0.78 ± 0.98pp and going second −2.16 ± 0.99pp. That difference weakens against the same-jar reference. I see no convincing seat defect.

**Recomputed, by commander and matchup.** Of the 45 commander identities represented, the student loses net score on 28, gains on 11 and ties on six. Prossh is the largest contributor, −14 net games in 145, or −9.66 ± 4.30pp. One ordered deck pairing, Prossh `864554` against Witherbloom `863109`, accounts for −11 net games across 30 mirrored games. Removing that pairing leaves −1.26 ± 0.70pp against ordinary 405. These were discovered by scanning many groups and need independent confirmation.

**Recomputed, by exposure.** I keyed these splits symmetrically on the student and no-carry teacher censuses.

| Exposure | Pairs | 96k − no-carry teacher |
|---|---:|---:|
| Neither sees a confirmation | 2,975 | −1.60 ± 0.87 |
| Neither sees an ordering choice | 752 | −1.46 ± 1.39 |
| Neither sees a set choice | 2,033 | −2.41 ± 0.98 |
| Both see a set choice | 1,893 | −0.26 ± 1.12 |
| Neither records a cast veto | 3,538 | −1.63 ± 0.76 |

These splits remain dependent on what happened in the games. They are useful evidence against a simple concentration story. They cannot estimate the gain from intervening on one callback.

Using mean paired game length of at least 25 turns, the same-jar deficit is −0.64 ± 1.68pp on longer games and −1.43 ± 0.72pp on shorter ones. I do not find a stable long-game concentration.

**Recomputed, by loss contribution.** On the round-two student’s greedy games, priority accounts for 66.65% of summed policy KL. Ordering and set together account for 3.77%. These shares come from multiplying each factor’s mean KL by its count and dividing by total policy KL, excluding overlapping diagnostic factors. They price imitation errors in the training objective. They do not price mistakes in wins.

**Inference.** The strongest next diagnostic is a fixed-position analysis of priority disagreements, including decision to act, chosen ability and complete cast plan. Sample cases by teacher margin, turn, game phase and whether the stack is populated. Use independently adjudicated continuations to measure the playing cost. The current data support that investigation more strongly than a joint ordering or set decoder.

## 4. Is round three a good test?

**Yes for the recipe question. Weak for causal attribution.**

**Read and checked against the live stream.** `v2_scorer_r3.sh:31–49` uses the correct round-two checkpoint, seed base 20270412, six self-play stores and one heuristic store in each seat. The original teacher remains the label source. `v2_scorer_fit.sh:14–29` appends the stores and retains the branch schedule. `scorer_distill.py:139–164` identifies games by store and index, avoiding the repeated-index issue from the earlier build.

The live server log and mu metadata identify round-two step 96000, temperature 1, zero pass adjustment and the intended abilities. The first completed store contained 480 distinct games and ten validation games, with no seed overlap with either the original stores or the evaluation matches. The next store started at index 480.

One qualification to the description “sampled at temperature 1” is that the server samples only supported tasks. Tucks and the decision surfaces remain greedy under `anvil/policy/sampling.py:24–43` and `anvil/bridge/server.py:745–751`. This applies to teacher generation as well.

**Power, inferred from the recomputed paired SE.** Taking 0.66pp as the expected round-three versus round-two SE, the registered `t ≥ 1` standard has approximately the following operating characteristics under a normal approximation.

| True improvement | Chance to show a gain |
|---:|---:|
| 0pp | 16% |
| +0.30pp | 29% |
| +0.47pp | 39% |
| +0.84pp | 61% |
| +1.00pp | 70% |
| +1.47pp | 89% |

A true gain of around 1.22pp is needed for 80% power at that threshold. The improvement needed to move the current point estimate across the pass line is just 0.47pp.

The gain rule is reasonable for inexpensive directional triage. A result just above it is insufficient to settle a charter assumption. `docs/standing-rules.md:12–18` is appropriately cautious about marginal fixed-seed results.

**How I would interpret the outcomes.**

| Result | Interpretation |
|---|---|
| Strength improves and fixed-position student-state fidelity improves disproportionately | Supports the distribution-coverage hypothesis. Additional data and fit variation remain alternatives. |
| Strength improves while the original student-state deficit persists | The recipe helped, but the proposed drift mechanism has little direct support. |
| Student-state fidelity improves while strength stays level | The measured errors may have little playing cost, or the gain may be smaller than the read can resolve. |
| Neither improves | This particular mixture and budget failed to demonstrate a remedy. Drift remains possible, especially given the sampled-self-play intervention. |

I would retain both registered rules and separately report the gain, absolute score and their intervals. The YAML lists 96k and 48k gains but omits the scripted 24k gain. It also lists a 96k–48k pair that the wrapper does not explicitly calculate. Complete both at close, along with the promised census and drift reads. The empty arm lists are reasonable before the outputs exist.

## 5. Broader implications

**Inference from both rounds and the charter record.**

The pilot bundles fresh initialization, a unified scorer, sequential combat, a particular representation and a supervised distillation objective. A failure of that bundle cannot identify which component is limiting.

- **Fresh network.** Keep it as a candidate. The original unconditional fallback conclusion was premature, and the repaired result is close enough to merit the current test. Inherited 405 weights remain a useful fallback. Their advantage has not been measured in this experiment.
- **One scorer.** Keep it. It has demonstrated broad learnability and actual deployment. The evidence does not demonstrate a need to abandon it or to add specialized joint heads. Preserve the ability to change individual answer representations.
- **Supervised first rung.** Keep it as an equivalence and coverage test. It gives the project a known target before testing improvement signals. Strength equivalence remains an empirical requirement.
- **Completeness.** The decisions at `v2-value-architecture-sketch.md:159–174` become more important. Every model-served choice needs a traceable route through enumeration, context, candidate mask, training loss and execution. The new payment and naming decisions, removal of the mode gate, ability text, decline options and uncapped decoding are beyond the present pilot’s evidence.

For the lookahead-distillation pilot, I would use the original 405 architecture and weights, with a consistent serving configuration. ADR-0139:21,44–46 asks whether the established +2.32 ± 0.55pp lookahead lift transfers into a network alone. The current reproduction deficit is large enough to obscure a substantial portion of that effect.

Register three controls before starting. Re-establish the live lookahead lift on the evaluation schedule, fit an ordinary-imitation control at matched compute and data, and pair the two resulting networks directly against each other and unchanged 405, all without lookahead at evaluation. Monitor fidelity on decisions outside the intervention. Include an inconclusive result for insufficient precision or absent teacher lift.

For fit versus strength, I would maintain three distinct measurements: coverage of actual served choices, fidelity on fixed and deployment populations, and engine-adjudicated playing value of the disagreements. The pilot has now demonstrated why the fidelity measurement alone cannot serve as a promotion instrument.

## 6. Code review

The following is my disposition of the changes since this morning, supplementing findings 5 and 6.

| Location | Assessment | Action |
|---|---|---|
| `scorer_distill.py:94,131–138`, `dataset.py:504–528` | The scorer-specific map fixes `confirmTrigger` without changing the other trainers. | Keep it. |
| `scorer_distill.py:171–186` | Coverage counts eligibility before construction, and treats bridge availability as an actual answer. | Reconcile the full path and record reasons for exclusions. |
| `tests/test_scorer_net.py:230–250` | The regex checks literal `Obs.decBridged` names in one Java file. It does not exercise the loader or the separate surface dispatch and can skip entirely. | Add representative stored decisions, surface dispatch coverage and real loss checks. |
| `server.py:820–821,865–869,1553–1556` | Confirm-yes works for the greedy diagnostic. With `--sample`, the mu record is written before the override and can describe a different action from the one returned. | Reject that flag combination or correctly record the behavior policy. Neither round used the problematic combination. |
| `server.py:452–475` | No-carry and scorer handling are consistent with the intended experiment. The default presence-based carry test remains the O-081 issue. | Use a fit record for general serving changes. |
| `v2_scorer_gen.sh:25–39`, `m13_promo_read.sh:33–47` | Port waiting and newest-directory selection do not guarantee run identity. | Validate startup, bind to the launched run and check the manifest. |
| `v2_scorer_fit.sh:18–29` | The count of 40 stores is useful but cannot prove their identities, coverage or seat assignments. Existing evaluation files also act as unconditional completion markers. | Check a stored input manifest and completed step before accepting outputs. |
| `arm_close_report.py:67–91,109–119,175–179` | Pair count display, missing skips and rounded rule inputs remain wrong or fragile. | Fix before relying on a marginal round-three result. |

Two existing limitations are worth retaining in O-082. Attack agreement uses the joint-number argmax, whereas serving first decides whether to attack and then takes a positive count (`scorer.py:462–476`, `scorer_loss.py:87–98`). Free combat evaluation exposes only the first factors (`scorer.py:551–561`). The ordering and set comparisons are teacher-forced conditional picks, and set-like labels are sorted at `surfaces.py:311–312`. Complete realized-answer fidelity is a different measurement.

The confirmation context also remains limited. Forge’s `PlayerControllerAnvil.java:994–1002` records `sa`, while `dataset.py:747–752` and `featurize.py:378–381` seek `host`. Both paths therefore agree on missing context for that callback. This is a representation limitation, which the current repair deliberately leaves alone.

## 7. What I would do next

1. **Finish round three with the additional fixed-population comparisons.** Preserve per-game agreement counts, verify all store and arm identities, and report both the absolute and incremental strength results. Keep the current registered verdicts intact.
2. **Repair the measurement path and investigate consequential priority disagreements.** Fix the coverage and closeout tools, retain the confirmed trigger regression check, and use paired continuations to price a sample of first priority disagreements. If round three yields a marginal result that would change the charter, confirm it on fresh seeds before committing.
3. **Move to the matched lookahead-distillation pilot.** Keep the scorer decision conditional on the evidence. If the owner needs a demonstrated fallback first, run a narrowly matched inherited-trunk scorer comparison with the corrected supervision.

I would not automatically double the current fit, change the two surface architectures on these flags, declare drift responsible for most of the deficit, or treat one more threshold crossing as proof of fresh-network equivalence. I would also avoid an intervention that changes initialization, sampling mixture, training objective and surface form simultaneously.

# What I could not check

- Round three was still generating games. I verified the live configuration, the first completed store and the next start index. I could not verify its eventual 40-store fit, branch outputs or reads.
- The exact store list and order used for the morning’s 300-game coverage count were unavailable to me. My reconstructed sample establishes the exclusion mechanisms and gives a similar count, without reproducing the exact 139.
- The evaluation outputs lack per-game agreement and KL statistics. My CPU sample estimates the round-two drift uncertainty. I did not rerun full inference over all greedy games or obtain an equally independent clustered SE for round one.
- I checked recorded serving behavior, supplied checkpoints and relevant code paths. I could not reproduce every GPU microbatch or prove numerical parity for every callback.
- No new games, interventions, fits or rollouts were run. The strength attribution beyond the existing confirm-yes intervention remains observational. The game-level confidence intervals do not include training-run variation.

# Comparison with the earlier reviews

I wrote my independent findings before opening the earlier review files. Afterward, I extended the morning GPT review’s answer-tape analysis to the refit.

I agree with both morning reviews that the missing confirmation invalidated round one’s fallback conclusion, that the reporting defects matter, and that the unified scorer remains viable. The direct confirm-yes experiment now establishes the cost much more clearly than the original observational splits.

I agree with Neon that greedy deployment deserves its own drift instrument and that the carry projections were untrained. I disagree with treating the original 300-game greedy estimate or a multiplication of disagreement frequency by assumed playing cost as a causal decomposition. The full round-one greedy fall is 1.43pp, and the repaired student is stronger despite having the larger measured fall.

I agree with GPT’s distinction between coverage, fidelity and strength, and with retaining a matched control for lookahead distillation. The principal additions here are the **41 of 42 recovered net wins on Light-Paws**, the actual-ask versus stored-record distinction behind the coverage discrepancy, the approximate paired uncertainty of round-two drift, and the direct evidence that 96k follows the teacher longer while offsetting gains and losses against 48k. Together they make a stronger case for continuing the experiment while keeping its causal conclusions narrow.