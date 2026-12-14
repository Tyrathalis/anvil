# Astra's review of the lookahead pilot's Phase 0 and the limits' calibration (2026-12-13)

Brief: `data/runs/gpt-2026-12-13-phase0/brief.md`. The supervising session's recommendations were in a separate file the brief said to open only after the reviewer had written its own calibration (`data/runs/gpt-2026-12-13-phase0/recommendations.md`). Model `gpt-6.3-astra`, read-only sandbox; it had no GPU and checked on CPU in bf16 beside the saved GPU evaluations.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| Both doses survive the drop rule; the checkpoint rule is applied correctly, including the T 0.025 placebo's step 0 | Read the compare logs; the cutoffs recomputed by hand | Holds |
| T 0.025 picks step 1,500 even if step 1,000 were admitted (cutoff 0.002318 against 0.002235) | 0.00257 − 0.00025 = 0.00232 | Holds; the record's reason ("since step 1,000 trips the void limit") is wrong |
| The placebo's void rise at step 1,000 is 5 to 6.5 clustered errors above zero, so it is movement, not noise | T 0.025 placebo 0.00272 ± 0.00051 (5.4 errors); T 0.05 0.00202 ± 0.00031 (6.5) | Holds; the record's "reads noise" is withdrawn |
| An evaluation takes about 287 s, so the generation's grid needs about 4 hours of evaluation | The driver's log: 16 evaluations, a mean of 290 s | Holds; the plan's 1 box hour for fits is short by about 5 to 6 |
| Void is read on the tilt stream alone; X has choices on the tilt stream | `by_stream` and the void block of `fit-placebo-T0.025/eval-1000.json` | Holds |
| The pass maximum 0.48 is the doses'; the placebo reaches 0.648 pooled | The compare log at T 0.025 step 1,500 | Holds |
| Fold leakage, the per-matchup signs, the CPU replication, the smoke's void populations | Not rechecked | Taken as the reviewer's |

---

**Verdict — keep both doses and proceed to generation once the remaining launch checks are in place.** I independently recomputed the Phase 0 verdict from the evaluation files. Both doses clear all three parts of the drop rule, and both beat their trained placebos at every fixed checkpoint. I would freeze the existing numerical limits, with two changes to how they are checked. Check anchored priority divergence and directional pass movement separately on the two anchored streams. Keep the remaining factors pooled, including X, and keep an absolute limit on void-mass rise. I disagree with making X and void relative to a shared placebo. The evidence shows that a shuffled fit can cause substantial drift. It does not establish that such drift is harmless. **[Recomputed and inferred]**

I use **Read** for evidence from the code, documents and recorded outputs, **Recomputed** for my own calculations and offline evaluations, and **Inferred** for interpretation, projections and recommendations.

## Findings, ranked

### Defects and corrections

**1. The proposed two-stream rule cannot check the void limit and would omit some anchored factors.**  
**[Read]** `lookahead_distill.py:1082–1122, 1203–1247`, `lookahead_data.py:428–435, 792–805`, `recommendations.md:6`.

Void is available only on `tilt`. Neither `other` nor `anchor_holdout` has a void reading. Moreover, the tilted stream contains 158 of the 807 X choices and 2,704 target choices. Checking only the proposed two streams loses those observations. The current evaluator checks pooled figures only.

**Action —** define the population separately for each limit and implement that definition in `inside_limits` before checkpoint selection. Reject missing required populations. Keep the stream diagnostics.

**2. The projected fit budget substantially understates evaluation time.**  
**[Recomputed]** `phase0.log:1–25`, the sixteen main evaluation files, `scripts/lookahead_phase0_run.sh:43–55`.

Phase 0 took 1 h 58 min. The four fits took about 38 minutes collectively. The evaluations averaged 287 seconds apiece. The generation grid requires 48 nonzero checkpoint evaluations plus at least one step-zero evaluation.

**Action —** budget approximately 6–7 box hours for the two-dose grid at observed throughput, before any placebo grid. Reuse the identical step-zero evaluation and consider caching the development inputs and teacher outputs.

**3. Two statements in the running record need correcting.**  
**[Read and recomputed]** `docs/design/m13-running-record.md:1356–1359`.

- The sharper dose selects step 1,500 even if step 1,000 is admitted. Its one-error cutoff is 0.00231835, above step 1,000's G of 0.00223496.
- The statement that a limit the shuffled tilt breaks reads noise is unsupported. At step 1,000 the two placebo void rises are approximately 6.5 and 5.4 matchup-clustered errors above zero. There is real movement at these particular checkpoints. Its reproducibility across training draws is a different question.

Also qualify the reported pass maximum of 0.48 points as applying to the doses. The sharper placebo reaches 0.648 pooled and 0.749 on `anchor`.

**Action —** correct the record before using it to justify the freeze.

**4. The comparison tool does not verify population identity strongly enough for a future gate.**  
**[Read]** `lookahead_distill.py:827–844, 1272–1289, 1318–1328`.

`same_population` compares two totals. `same_choices` compares counts per matchup. Neither establishes that the underlying window identities, masks and Q values match. A mismatch produces a warning rather than preventing a paired comparison. A missing best-checkpoint SE is treated as zero.

**[Recomputed]** I found no evidence that this affected Phase 0. The development counts and matchup denominators agree throughout.

**Action —** save a deterministic fingerprint of the evaluation population and relevant target data, and require matching fingerprints, teacher, fold and limit definitions before pairing. Refuse checkpoint selection with an unavailable G error. Add a regression test with equal counts and different windows.

### Calibration judgments

**5. A shared-placebo allowance would forgive precisely the drift these limits are intended to detect.**  
**[Recomputed and inferred]** `compare-T0.025.json`, `fit-placebo-T0.025/eval-{1000,1500}.json`, `recommendations.md:3–4`.

At step 1,000 the proposed rule would permit a void rise of **0.003724**. At step 1,500 it would permit pooled X divergence of **0.04524**, or **0.04809** on the anchor hold-out. Those allowances change with the particular realization of another optimizer trajectory.

**Action —** keep absolute teacher-relative gates. Use placebo differences to investigate causes of drift.

**6. The sample-size premise needs correction.**  
**[Read and recomputed]** Plan lines 48–49 and 66, `steps12/windows-pilot.npz`.

Phase 0 already contains 91,352 tilted windows, of which 79,878 train. Generation is another 5,000 games. The identity smoke yielded 1,475 tilted windows in 80 games using the current loader. A straight extrapolation gives about 92,000 tilted windows, subject to matchup variation.

**[Inferred]** Generation should have roughly eight to ten times the *current development* count across its entire dataset. There is no evidence for ten times the Phase 0 training population. The generation's development fold should have roughly 50 matchup clusters instead of 20, with fewer games per matchup. This distinction matters for both drift and uncertainty.

---

## 1. Is Phase 0's verdict sound?

### The drop rule

**[Recomputed]** I reconstructed G and its clustered error from `tilted.G_by_matchup` in the evaluation files, checked the limit rows against their thresholds, independently applied the checkpoint rule, and checked the paired calculations against both `compare-T*.json` files.

All figures in the following table are in raw leaf-value units.

| T | Selected dose step | G ± SE | G − SE | Selected placebo step | Placebo G | Paired difference ± SE | Verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| 0.05 | 1,000 | 0.001729 ± 0.000207 | 0.001522 | 500 | 0.000351 | 0.001379 ± 0.000203 | Keep |
| 0.025 | 1,500 | 0.002572 ± 0.000253 | 0.002318 | 0 | 0 | 0.002572 ± 0.000253 | Keep |

Both selected dose checkpoints meet every starting limit.

The independently selected checkpoints at T = 0.05 are correct. The dose's step 500 falls just below the best-minus-one-SE cutoff, by about 0.000040.

At T = 0.025 the best eligible placebo checkpoint is step 500, with G of 0.00013895 and SE of 0.00014612. Its cutoff is **−0.00000717**. Step zero qualifies and wins on earliest step. That is the correct application of the rule.

### The placebo comparison

**[Read and recomputed]** `lookahead_distill.py:788–844, 1302–1328, 1373–1432`.

The paired comparison is appropriate for the stated equal-window estimand. For matching matchup counts, with \(D_c\) the difference in sums and \(n_c\) the number of windows in matchup \(c\), the calculation is

\[
\widehat{\Delta}=\frac{\sum_c D_c}{N},\qquad
SE=\frac{\sqrt{\frac{C}{C-1}\sum_c(D_c-\widehat{\Delta}n_c)^2}}{N}.
\]

The code implements the corresponding difference-of-ratios formula correctly. I reproduced the paired means and errors for G and the limit rows in all three comparison reports, including the short fits.

The plan requires G to exceed the placebo's point estimate. It does not require the paired difference's lower bound to exceed zero. Both doses comfortably meet that stronger criterion as well.

The same-step comparisons are particularly helpful because a selected step-zero placebo is simply the teacher.

| T | Step 500 | Step 1,000 | Step 1,500 |
|---|---:|---:|---:|
| 0.05 | 1.131 ± 0.224 | 2.340 ± 0.242 | 1.507 ± 0.280 |
| 0.025 | 1.878 ± 0.265 | 2.985 ± 0.254 | 2.648 ± 0.385 |

**[Recomputed]** Figures are dose minus trained placebo, multiplied by 1,000. The comparisons include limit-breaking checkpoints for diagnosis.

Even comparing each selected dose against its placebo's highest observed G gives differences of approximately 0.001379 and 0.002433.

**[Inferred]** These are convincing offline results. The clustered errors condition on the fitted models and development population. They do not account for training-seed variation, checkpoint selection or repeated examination of this fold.

### Could G be positive for the wrong reason?

I tested several possibilities.

**Fold construction and leakage. [Read and recomputed]** `lookahead_data.py:225–261, 580–620, 698–755, 990–1053`.

I independently reconstructed the SHA-1 matchup fold from the searched runs' outcomes and streamed the outcome records of all 32 anchor stores.

| Check | Result |
|---|---:|
| Searched unordered matchups | 195 |
| Development matchups | 20 |
| Crash-free searched development games | 580 |
| Tilted development windows | 11,474 |
| Tilted training windows | 79,878 |
| Development matchups present in training | 0 |
| Development searched game seeds present in training | 0 |
| Development decks shared with searched training | 33 of 34 |
| Development decks shared with anchor training | 34 of 34 |

The saved pilot window file contains 91,352 unique game/decision/seat tuples. I found no overlap between the searched training and development game IDs or their seed-base/index pairs. Its development matchup counts reproduce the evaluation files exactly.

The extra anchor hold-out is intentionally different. Of 709 matchups represented in this held-out slice, 705 also occur in training. It tests drift on unseen games, usually of familiar matchups. It contributes no G observations.

**[Inferred]** The fold is a genuine held-out matchup test. It is a weak test of generalization to unfamiliar decks and card interactions. A student could learn broad card preferences that generalize across these matchups.

**The 20 clusters. [Recomputed]** Matchup sizes range from 194 to 1,157 tilted windows. Their effective count from unequal weighting is approximately 17.3.

- Both selected doses have positive G in **20 of 20** matchups.
- Removing any one matchup leaves G at least 0.001657 and 0.002454, respectively.
- Equal weighting across matchups gives 0.001802 and 0.002645.

No individual matchup or weighting choice explains the result. Shared decks can still correlate clusters, so the reported SEs should not be interpreted as precise population-level uncertainty.

**Search-selection effects. [Recomputed]** `eval-1000.json` at T = 0.05 and `eval-1500.json` at T = 0.025.

| Population | Windows | G, T = 0.05 | G, T = 0.025 |
|---|---:|---:|---:|
| Rule fired | 954 | 0.011534 | 0.017244 |
| Did not fire | 10,520 | 0.000840 ± 0.000176 | 0.001241 ± 0.000207 |
| Allocation floor | 944 | 0.000133 ± 0.000136 | 0.000070 ± 0.000156 |

About 55% of total G comes from the 8.3% of windows where the rule fired. Placebos also have positive fired-window G. Those windows are selected for having an alternative that scores much better than the natural choice, so arbitrary changes can help there.

The positive unfired results are important evidence against that explanation accounting for everything. The floor results offer little evidence of transfer away from the allocation head's preferred population.

**Ties and leaving S. [Read and recomputed]** `lookahead_distill.py:847–863, 1090–1154`, `anvil/policy/model.py:935–960`.

G uses deterministic first-maximum tie breaking, consistent with the greedy policy's argmax convention. A change to an equally valued option contributes zero. The reported `tie` counts equal-Q changes, which differ from tied logits.

| Selected checkpoint | Changed top in S | Gains / losses / equal Q | Both global tops in S | G on that subset | Student mass on S |
|---|---:|---:|---:|---:|---:|
| T = 0.05 | 591 | 414 / 162 / 15 | 9,883 | 0.001806 | 0.856686 |
| T = 0.025 | 917 | 636 / 267 / 14 | 9,851 | 0.002493 | 0.856774 |

The teacher's mass is 0.856164. Its global top is in S on 9,924 windows. The selected students lose that property on 41 and 73 windows, respectively, while gaining it on 51 and 73 others.

I also ran an independent CPU bf16 evaluation of the selected checkpoints on the matched development searches. The different numerical path gives G of 0.001669 and 0.002597. Excluding every window with a tied in-S maximum in either network gives 0.001660 and 0.002583. Averaging Q over tied maxima changes the readings negligibly.

**[Inferred]** Neither ties nor leaving S explains the observed G. Nevertheless, approximate gains on windows where greedy play actually chooses outside S remain unverified. Reporting the contribution with both tops in S, using the original denominator, gives 0.001556 and 0.002140. I would add that diagnostic alongside the existing conditional statistic.

**Coarse action preferences. [Recomputed and inferred]** In the CPU check, among windows where both global tops stayed in S, changes between two non-pass candidates contributed 0.000728 and 0.000918 to G over the full denominator. Both directions of pass movement contributed positively. That weakens the hypothesis that a single uniform pass bias explains the result.

It still leaves land-versus-spell preferences, card-level memorization, systematic leaf-value biases and the old carry-on, second-stage trajectory distribution. A within-window shuffle destroys action-kind correlations and therefore cannot distinguish learning a coarse preference from learning context-sensitive search decisions.

**Bottom line —** Phase 0 establishes offline transfer of a preference correlated with lookahead's Q. It cannot establish stronger play or correctly calibrated Q.

---

## 2. The limits as they read

### Main runs

**[Recomputed]** All sixteen evaluation files under `data/runs/lookahead-phase0-20261213/`. The table shows pooled readings at each nonzero checkpoint. Priority KL, X KL and void rise are multiplied by 1,000. Pass movement is in probability points.

| T | Fit | Step | Priority KL | X KL | Void rise | Toward / away pass | Failure |
|---|---|---:|---:|---:|---:|---:|---|
| .05 | Dose | 500 | 1.174 | 6.947 | 0.109 | .161 / .195 | — |
| .05 | Dose | 1,000 | 1.395 | 7.159 | 0.483 | .218 / .184 | — |
| .05 | Dose | 1,500 | 1.520 | 12.076 | 0.804 | .172 / .259 | — |
| .05 | Placebo | 500 | 1.521 | 5.178 | −0.648 | .479 / .038 | — |
| .05 | Placebo | 1,000 | 1.383 | 4.149 | **2.016** | .087 / .360 | Void |
| .05 | Placebo | 1,500 | 1.729 | 18.996 | 0.060 | .436 / .085 | — |
| .025 | Dose | 500 | 2.548 | 8.097 | 0.576 | .293 / .263 | — |
| .025 | Dose | 1,000 | 3.282 | 8.603 | **1.512** | .173 / .477 | Void |
| .025 | Dose | 1,500 | 3.319 | 13.791 | 0.810 | .373 / .299 | — |
| .025 | Placebo | 500 | 4.348 | 9.216 | 0.817 | .496 / .263 | — |
| .025 | Placebo | 1,000 | 4.780 | 10.187 | **2.724** | .285 / .521 | Void |
| .025 | Placebo | 1,500 | 5.738 | 20.240 | 0.544 | .648 / .274 | — |
| | **Limit** | | **10** | **25** | **1** | **1 / 1** | |

Every step-zero reading is zero. All 19 served factors are exercised. No other checked limit fails, either pooled or on an applicable stream in the main runs.

### By stream

**[Recomputed]** The maximum readings across the main runs are as follows. The anchor hold-out is a subset of `anchor` and must not be counted twice.

| Stream | Windows | Anchored choices | X choices | Max priority KL | Max X KL | Max pass movement, either direction |
|---|---:|---:|---:|---:|---:|---:|
| Tilt | 11,474 | — | 158 | — | 0.01498 | — |
| Other | 171,603 | 116,840 | 135 | 0.00295 | 0.01849 | 0.416 pp |
| Anchor | 402,645 | 275,221 | 514 | 0.00692 | 0.02245 | 0.749 pp |
| Anchor hold-out | 383,675 | 262,467 | 493 | 0.00691 | 0.02309 | 0.746 pp |

The three void failures occur on `tilt` alone. All other non-X anchored factor readings remain below 0.006 on every stream.

The difference between anchored populations is genuine. At the selected sharper checkpoint, priority KL is 0.002014 on `other`, 0.003872 on `anchor` and 0.003878 on `anchor_holdout`. The softer dose gives 0.000814, 0.001642 and 0.001640.

An additional diagnostic deserves attention. At the sharper selected checkpoint, `choose_act` divergence is **0.01701** on the 49,772 anchored windows where the teacher's top pick is a non-pass action. Overall anchored divergence is 0.00332. The corresponding agreements are 93.45% and 98.87%.

**[Inferred]** The large number of easy pass windows dilutes drift where a decision actually leads to a play. I would retain `choose_act` as a prominent diagnostic alongside the freeze.

### Short fits at 3e-5

**[Recomputed]** `train-fix/runs2/fit-{dose,placebo}/eval-*.json`, batch 256, T = 0.05.

| Fit | Step | X KL ± SE | Void rise | Failures |
|---|---:|---:|---:|---|
| Dose | 100 | .00452 ± .00054 | −.000241 | — |
| Dose | 200 | .02158 ± .00339 | .001244 | Void |
| Dose | 300 | **.05376 ± .00941** | .000362 | X |
| Placebo | 100 | .00594 ± .00090 | .000219 | — |
| Placebo | 200 | **.02628 ± .00389** | .001023 | X and void |
| Placebo | 300 | .01848 ± .00183 | .001240 | Void |

Stream-level X failures are informative here.

- Dose 200 fails on `tilt` alone, at 0.03036.
- Dose 300 fails on all four reported streams, at 0.05497, 0.02692, 0.06044 and 0.06273 respectively.
- Placebo 200 fails on `tilt` and `anchor_holdout`, at 0.03854 and 0.02555. The full anchor reading is narrowly inside at 0.02497.
- Placebo 300 passes X on every stream.

The earlier Claude review's batch-128 results, on a smaller development population, are consistent with X being sensitive to the aggressive learning rate. They should not be substituted for these batch-256 measurements.

### Does void rise measure what the plan means?

**[Read]** `lookahead_target.py:111–129, 196–223, 242–272`, `lookahead_distill.py:1114–1122, 1155–1175`.

The implemented quantity is

\[
\frac{1}{N_{\rm tilt}}\sum_w \sum_{a\in V_w}
\left[p_{\rm student}(a)-p_{\rm teacher}(a)\right].
\]

It is the signed change in total probability assigned to known non-identity void candidates, averaged over all tilted windows, including those with no void candidates.

That is a defensible interpretation of a narrowly defined mean-mass limit. It has three limitations.

1. It excludes searched windows with fewer than two valued candidates. Their void masks are dropped from `other`.
2. It allows increases on some windows to cancel decreases elsewhere.
3. A search-copy void is a proxy for a failed live attempt. Missing identity, payment, target shape and copy-specific failures have different meanings.

**[Recomputed]** Streaming the old labels, I found 100,998 `no_shape_fit` and 1,239 `unpayable` instances with `void,skip`, alongside 9,648 lacking a recorded reason and 23 `after_stack` instances. The description “void on both rolls” is imprecise. In most cases the second roll was skipped.

In my CPU evaluation, 6,378 of 11,474 tilted windows had a void candidate. The selected checkpoints gave the following supplementary readings.

| Measure | T = 0.05 | T = 0.025 |
|---|---:|---:|
| Signed rise on tilted windows | .000476 | .000779 |
| Mean positive part on tilted windows | .001499 | .002459 |
| Signed rise over all 13,308 matched searches with a real choice | .000371 | .000697 |
| Greedy void picks on tilted windows, teacher → student | 491 → 491 | 491 → 497 |

The broader measurement leaves both checkpoints inside 0.001 here. Changing from signed rise to positive-part movement would drop both, so it would constitute a material change of metric requiring its own calibration.

**[Inferred]** Keep the existing signed measure and label its population explicitly. Add the broader measure, positive-part movement, greedy void picks and identity-only mass as diagnostics. The agreed first-attempt veto shakedown remains essential.

### Is X informative enough?

**[Recomputed]** Yes, pooled. The 807 choices span 309 matchup clusters, with an effective count around 77 from unequal cluster sizes. At the selected checkpoints:

- T = 0.05 gives 0.00716 ± 0.00117, with 21 changed X argmaxes.
- T = 0.025 gives 0.01379 ± 0.00211, with 30 changed X argmaxes.

At the high-rate dose's step 300, dropping any one matchup still leaves X divergence between 0.04875 and 0.05550. The dose-minus-placebo X difference is **0.03528 ± 0.00893**. This is a credible warning of substantial drift.

Conversely, the high-rate placebo's step-200 crossing is marginal. Removing one matchup can bring it below the limit.

**[Inferred]** X supports a guardrail against appreciable deterioration. It cannot reliably distinguish tiny differences near 0.025, especially when split into 158 choices across 16 tilt matchups and 135 across 18 other matchups. Report uncertainty and greedy agreement, and avoid using these small subsets as independent hard gates.

---

## 3. What the generation's fit will meet

**[Inferred from recomputed trajectories]**

| Learning rate | Expected binding limits | Placebo expectation |
|---|---|---|
| 3e-6 | Lowest risk. Void remains possible. X warrants monitoring late. | Occasional void excursions remain plausible. |
| 1e-5 | Void is the likeliest intermittent exclusion. X may become restrictive at later checkpoints. | Both already approach or cross limits. The sharper placebo has greater priority and pass drift. |
| 3e-5 | X is likely to exclude some checkpoints by the first scheduled read. Void is also likely. Priority and pass could eventually bind, especially at T = 0.025. | Expect X and void problems here too. The short fits demonstrate both. |

I would not extrapolate linearly from 300 or 1,500 steps to 4,000. The short placebo's X divergence falls from 0.02628 to 0.01848 within 100 steps. Void movement is similarly non-monotonic.

**[Recomputed]** The Phase 0 fits make 96,000 tilted draws. The training fold has 79,878 unique tilted windows. At generation's 4,000 steps a fit makes 256,000 tilted draws, roughly three passes if the observed density continues. The second tranche, if required by the lift rule, changes that exposure.

**[Inferred]** The high-rate grid may supply no useful eligible checkpoint. That would be an acceptable outcome of a constrained grid. It does not justify relaxing the constraints in advance.

---

## 4. The limits I would freeze

I recorded these recommendations before opening the supervising session's file.

**[Recommendation, inferred from the preceding evidence]**

| Limit | Freeze | Population and decision |
|---|---|---|
| Anchored priority KL | **≤ 0.010 nats** | Check `other` and `anchor` separately. Both must pass. |
| Every remaining served factor, including X | **≤ 0.025 nats per real choice** | Pool each factor across applicable streams. Check each factor independently. |
| Void-mass rise | **≤ 0.001 probability** | Signed rise in non-identity void mass over all tilted real choices. |
| Anchored pass movement | **≤ 1.0 pp toward and ≤ 1.0 pp away** | Check each direction separately on `other` and `anchor`. |
| Switched-off identity | **Exact equality** | Zero parameter movement through the optimizer, zero step-zero drift, all required populations available. |

All four numerical limits are fixed against the frozen teacher. Check point estimates at each checkpoint, report clustered errors alongside them, and retain the earliest-within-one-SE rule among eligible checkpoints.

My reasons are as follows.

- **Priority and pass.** The two large streams have enough support to gate separately. Checking both prevents a change of evaluation mixture from concealing a problem. I prefer the full development `anchor` stream because it also includes the held-out matchup games.
- **Other factors.** Pooled per-factor readings preserve the guarded population. Some `other` cells are exceptionally sparse, including binary with 33 choices across two matchups and blocker count with 28 choices across five.
- **Void.** The existing cap admits useful checkpoints at both doses. Raising it threefold or making it depend on an unstable placebo has no demonstrated benefit for play.
- **Pass.** Use the means of the positive and negative parts. The sharper selected dose moves 0.373 points toward and 0.299 away, despite a signed shift of only +0.074. Signed shift alone would hide substantial opposing movements.
- **Identity.** The switched-off fit sets the numerical floor. The active placebo measures the response to a different training signal and cannot set that floor.

**[Recomputed]** Applying this proposed freeze to the saved main evaluations preserves both selected checkpoints and the Phase 0 verdict.

### Box time

**[Recomputed and inferred]** Using the observed training and evaluation throughput, assuming a comparable development population and sequential execution:

| Work | Estimated box hours |
|---|---:|
| Six 4,000-step fits | 2.2–2.5 |
| 48 nonzero evaluations plus one shared step zero | 3.9–4.1 |
| My proposed fixed and stream checks | Negligible additional GPU time |
| Three shared placebo fits, training alone | 1.1–1.25 extra |
| Their 24 full evaluations | 1.9–2.0 extra |
| Six temperature-matched placebo fits and evaluations | About 6.3 extra |

The plan's one-hour fit estimate needs revisiting. The stream checks themselves can be computed from the existing per-checkpoint results. Broader void diagnostics require retaining masks during collation, with little incremental forward-pass cost.

A generation placebo can be valuable as a diagnostic if the project wants one. A relative gate would require the comparators to be evaluated at the corresponding checkpoints.

---

## 5. Comparison with the supervising session

**[Read after recording my calibration]** `data/runs/gpt-2026-12-13-phase0/recommendations.md:3–6`.

| Recommendation | My assessment |
|---|---|
| Void relative to a shared T = 0.025 placebo | **Disagree.** Keep the absolute 0.001 gate. |
| X relative to that placebo | **Disagree.** Keep the pooled absolute 0.025 gate. |
| Fixed priority, remaining factors and directional pass limits | **Agree.** |
| Worse of `other` and `anchor_holdout` for every limit | **Agree in part.** Split abundant anchored priority and pass observations. Retain all applicable observations for the other factors. Void requires `tilt`. |

The strongest objection is that the proposed comparator changes the scientific question. A placebo-relative rule asks whether the dose causes substantially more drift than shuffled supervision. The served model still has to preserve the teacher's other behavior regardless of how badly shuffled supervision perturbs it.

**[Recomputed]** The comparator temperature also matters. At step 500 the softer dose's void excess over its own placebo is +0.000756. Against the proposed shared sharper placebo it becomes −0.000709. At step 1,000 the softer dose's X is 0.003009 above its own placebo and 0.003028 below the sharper placebo.

The placebo training losses provide a reason to expect this mismatch. Over the first 500 steps, mean tilted divergence is approximately 0.093 for the softer dose, 0.137 for its placebo, and 0.373 for the sharper placebo. The shuffled fit is an active, comparatively disruptive intervention.

**[Inferred]** An optional temperature-matched placebo diagnostic would improve attribution. If a relative rule were nevertheless chosen, I would insist on an independently justified absolute ceiling alongside it, and explicitly specify how to handle a placebo that itself fails a limit.

### What both proposals need to address

**[Recomputed]** I evaluated the existing `optidsmokearm-s{0,1}-20261213-165039` games on CPU with the current loader and the saved checkpoints. These are 80 previously generated games across eight matchups.

| Teacher population | Phase 0 development | Identity smoke |
|---|---:|---:|
| Tilted windows | 11,474 | 1,475 |
| Mass on S | .856 | .949 |
| Non-identity void mass | .0422 | .0184 |
| Identity-only void mass | 0 | .0245 |

On the smoke, the selected softer dose's non-identity void rise is approximately 0.00036 ± 0.00076. The selected sharper dose gives 0.00146 ± 0.00130.

**[Inferred]** This tiny smoke is too uncertain to change the Phase 0 verdict. It demonstrates that the identity fix changes the population on which the void gate operates. The relative importance of copy-specific missing options may be substantial. Print both categories, their baseline masses and their greedy choice counts on generation. Avoid silently adding them together or assuming the historical 4.2% baseline will recur.

---

## 6. Anything else to fix before games

### Before launch

**[Read]** Plan lines 101–114, `scripts/final_read.py:51–110, 173–221, 234–257`, `scripts/arm_close_report.py:41–68`.

I found the Phase 0 driver and the supporting trainer and loader on `main`, but no corresponding tracked lookahead pilot arm file, seed manifest or complete generation/read driver. These are explicit pre-game requirements in the plan.

**[Recommendation]** Complete and test the following before launch.

1. **Freeze the arms and schedules.** Verify 500 unique unordered off-schedule matchups, five games per seat, matched searched/plain seeds, and the additional tranche's disjoint matchups if triggered. Assert the actual pairs-file hash. `final_read.py` defaults to the evaluation schedule.
2. **Pin the serving and search configuration.** Record the jar SHA, teacher and ability-table hashes, no-carry setting, greedy service, priority-only search flags and explicit ingest. Verify no answer-search stage is enabled.
3. **Implement the decision boundaries literally.** Cover equality at lift t = 1 and 2, gain +0.3 and +1.0 pp, the one permitted doubling, the head-to-head suspension boundary and both seed bases. Specify what happens if a dose has only its step-zero checkpoint eligible, or is stopped at shakedown.
4. **Check weighted allocation recall using identity-aware rows.** The open item `docs/data/open-items.yaml:555` identifies legacy label-based readers, including `alloc_fit.py`. Confirm that the generation recall calculation does not reintroduce the old ambiguity.
5. **Freeze the evaluation contract.** Record the fold membership, anchor store list, hold-out identities, limit configuration, comparator policy and checkpoint rule in the run manifest. Apply the rule across all three learning rates together.

### Code and run checks that passed

**[Read and recomputed]**

- The old-rule acceptance calculation reproduces 91,273 windows and cross-roll gains of 1.823, 1.359, 0.922 and 0.551 points. The actual pilot rule gives 91,352 windows and 1.985, 1.482, 1.007 and 0.602. These configurations are properly distinguished in `scripts/lookahead_phase0.py:84–97, 437–469`.
- The reconciliation balances. Of 110,214 searched rows, 24 come from crashed games and 905 are set aside, leaving 109,285 matched rows. The narrowed label rule yields 91,352 tilted windows.
- All four main fits completed 1,500 optimizer steps with 96,000 tilted draws and no recorded nonfinite steps.
- I compared all sixteen saved checkpoint state dictionaries with the teacher. Every step-zero state is identical. Each trained checkpoint changes 208 entries and none of the declared frozen parameter tensors. The allocation fit is removed and the merged ability table is named.
- The earlier saved 200-step identity experiment reports zero of 261 parameter tensors changed in both bf16 and fp32 with the corrected loss. The two named reviews independently corroborate identity on real three-stream batches.
- The current identity join keeps 1,633 of 1,636 smoke rows, including eight rescued by the stronger identity check. All 88 applied acts identify the attempted candidate. One exact option ordinal remains ambiguous between indices 3 and 4 with the same host and key. That is accounted for by `lookahead_join.py:1026–1033`. I found no wrong-card case there.
- The driver's starting commit is `5a7ec4c`, while the fit provenance records `173171f`. I checked the relevant diff and found no intervening pilot model, loss or loader change. The short-fit worktree's trainer, loss, data and target hashes match the current files. Its join hash differs, although its development counts agree.

### What I could not check

**[Scope and limitations]** The GPU was unavailable in this review environment. A request to check GPU access outside the sandbox failed approval. I therefore used the saved GPU evaluations for the exact verdict and CPU bf16 for the supplementary window-level and identity-smoke checks. Those CPU results are sensitivity checks and have small numerical differences from the recorded GPU results.

I did not rerun training, replay a live server, generate games, test the final 4,000-step grid or measure variation across independent fit seeds. I could verify the recorded populations and reconstructed folds, but the existing evaluation JSON cannot prove exact window-by-window identity across every original evaluation pass. I made no repository changes.

**Final recommendation —** close Phase 0 with both doses surviving. Freeze the fixed limits above, amend their population definitions, correct the running record and budget, and finish the pre-launch artifacts. Leave the agreed strength, lift and shakedown decision lines unchanged.