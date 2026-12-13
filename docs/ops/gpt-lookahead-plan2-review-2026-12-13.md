# GPT's review of the lookahead pilot's second draft (2026-12-13)

**Doc status:** historical · an external review (Astra, through Codex with read-only command access), filed as received below the rule; the check table above it is the supervising session's.

The user agreed 12-13 to the second draft's proposals and asked for a review of the project's state before the build, with Astra and Neon used freely. The brief is `data/runs/gpt-2026-12-13-lookahead-plan2/brief.md`; the review ran 14:17 to 14:36 on an idle box (its sandbox could not reach the GPU, so its sweeps ran on the CPU). It reviews the second draft of [v2-lookahead-pilot.md](../design/v2-lookahead-pilot.md) (commit `29ae05d`). [Neon's review](neon-lookahead-plan2-review-2026-12-13.md) answers the same brief.

## What this session checked

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | The join can attach a search row to an earlier window of the same phase with the same options, one the allocation head skipped: 827 of 109,662 matched rows, 535 of them eligible for the tilt, none where the rule fired. | Read `search_join.py:93-175`: the walk takes the first later decision that fits and never reads the allocation's skip events. The counts and the named example are not recomputed. | **Confirmed in kind.** A build item: window identity from the allocation sequence, the present matcher kept as a cross-check. Neon did not see it. |
| 2 | The dose rule picks the harshest dose on the grid, T = 0.01 and α = 1, at +1.823 ± 0.035 points of leaf value; no other dose is within one standard error. The gain is linear in α. | The linearity is algebra: the trained target is a mix, so its expected value is. Neon's independent sweep on the GPU gives +182.31 ± 2.45 hundredths of a point on the same 91,273 windows. Not rerun here. | **Agreed.** The rule cannot pick a weight under 1 and rewards sharpness without limit. For the user. |
| 3 | The switched-off trainer is not an identity as coded: rounding residue in the loss's gradient is turned into a step of about the learning rate by Adam. | Arithmetic: a gradient of 2e-8 against Adam's epsilon of 1e-8 gives a first step of 0.68 of the learning rate, which is Neon's measured 6.82e-5 at 1e-4. Not rerun. | **Agreed.** The plan's line 28 claimed more than was shown. A build item: a loss whose gradient is exactly zero at equality, tested through the optimiser. |
| 4 | The fit's effective dose is unstated: how often a tilted window enters a batch and at what weight. Uniform sampling puts the treatment on about 1% of examples. | Read the plan; it gives neither. The window counts are not recomputed; Neon's agree. | **Agreed.** For the user, with a two-stream batch as both reviewers' proposal. |
| 5 | A pass shows that this recipe improved `iter-405` against the heuristic; it does not show how much of the lift transferred or rank the three sources. Only 5,896 of 7,886 firings are identifiable in S. | Not recomputed. | **Taken** as wording for the plan's question and lines. |
| 6 | The validation rule cannot be run as written: the schedule's 200 rows are 195 unordered matchups of 111 decks, five reversed; the anchor stores overlap them; the statistic and the limits have no numbers. | Recomputed the schedule: 200 ordered, 195 unordered, 111 decks, one connected component. | **Confirmed.** Folds by unordered matchup across every store; the checked checkpoint is the one served. |
| 7 | The no-object line stops a real lift of +1.2pp 43% of the time, and 57% of the time at +1.0pp. | Arithmetic; Neon's table agrees. The plan states the +1.2pp figure. | **Agreed**; whether a near miss extends the lift's read is for the user. |
| 8 | "A rise in capped games" on 500 games trips by chance: at the teacher's 0.76% a sample shows four or more caps 53% of the time. | Arithmetic on the binomial; the 38 of 5,000 is not recounted. | **Taken.** A count threshold (ten or more of 500). |
| — | The 15% disagreement between the two servings is mostly the label fault: 6.1% against the stored candidate. | Not recomputed; Neon's full count is 6.30%. | **Taken.** The plan's line is corrected. |
| — | Seed bases 20261214 to 20261221 are unused. | Neon's list of used bases holds 20261212 and 20261221, and a grep of the record finds 20261215. | **Not taken.** Neon's block from 20270501 is clear of both lists. |
| — | Numerical limits for the anchored factors, the pass rate, vetoes and caps; a learning-rate grid of 1e-6 to 1e-5. | The teacher's veto rate (1.76%) and pass rate are not recounted. Neon proposes looser limits and rates three to ten times higher. | To be calibrated on the switched-off trainer and the disposable fit, then frozen. |
| — | A read against a second opponent on a pass; a positive lower bound for a strong claim. | — | For the user. |

---

**Verdict — revise the specification before building the trainer, and keep the pilot.** The second draft is a credible test of whether one particular use of search values can improve `iter-405` against the plain heuristic. It still overstates how directly that answers whether lookahead’s serving lift transfers. I found two implementation defects serious enough to invalidate a result, a dose rule that selects the most aggressive setting on the actual data, and several missing definitions that would leave consequential experimental decisions to the builder. The proposed primary comparison is sound, the historical lift reproduces, and there is enough supervision to justify a pilot. I would retain the agreed priority-only generation, unchanged teacher reference, exclusion of the paired plain games from training, and separate head-to-head read. I would settle the remaining issues below before committing the box time.

Throughout this report, **Read** means evidence from a file, **Recomputed** means my calculation from the repository or stored data, and **Inferred** includes my interpretation and recommendations. Unless specified otherwise, ± is one standard error. Counts are exact for the files or subsets examined. Projected probabilities condition on the stated error model. Proposed limits are engineering recommendations, with their calibration evidence given separately.

## Ranked findings

### 1. The search join can silently attach the right values to the wrong decision

**Wrong. Fix before fitting.**

**Read.** `anvil/training/search_join.py:93–175` matches searched rows by walking forward through the decisions, looking for matching phase, turn, option count and display strings. It has a stronger check for applied non-pass choices. It ignores allocation-skip rows. The fork records those skips, and a `searchAlloc` census event for every allocation decision, in `AnvilRun.java:1868–1912`.

**Recomputed.** I streamed the observations, search labels and census of both historical arms. Independently of the existing matching algorithm, I identified the mainline priority ask following each allocation event, aligning the ordered census priority calls with the observation decisions, including the forced single-option calls. I excluded games where that cross-check could not establish matching counts.

| Historical join check | Result |
|---|---:|
| Games with consistent cross-check counts | 4,993 / 5,000 |
| Search rows in those games | 109,663 |
| Rows matched by `match_rows` | 109,662 |
| Matched to a different decision from the census identification | **827** |
| Of those, eligible under the draft’s two-roll, unique-label rule | **535** |
| Wrong matches among fired rows in this check | 0 |

A reproducible example is seat 0, `workers/inv-0000`, game 12, search window 28. The existing join selected decision sequence 713. The allocation event identifies sequence 723. Both have four options.

A reported match rate of almost 100% therefore conceals a roughly 0.6% error rate among usable labels. The unmatched and exceptional games require separate accounting.

**Inferred.** The likely mechanism is an earlier, indistinguishable-looking window receiving a later search row. The absence of errors on fired rows is reassuring for those rows. The treatment explicitly includes the much larger unfired population.

**Recommendation.** Use the allocation sequence, including skips, to establish window identity. Cross-check it against the mainline census and observation sequence, option identity and forced calls. Reject or quarantine unresolved joins. Keep the existing matcher as an independent comparison. Test this on the complete historical corpus before generating anything.

### 2. The dose rule picks the strongest dose, with extensive movement away from lookahead’s acting decisions

**Wrong as a selection criterion for a supposedly gentle intervention.**

**Recomputed.** My full offline calculation selects **\(T=0.010,\ \alpha=1\)**. The cross-roll advantage is **+1.823 ± 0.035 percentage points of leaf value** on eligible windows, using ordered-matchup clusters. The next best temperature at full weight gives +1.359 ± 0.028. No other dose is within one standard error.

At that dose, the two-roll target changes the teacher’s top candidate on 30.35% of eligible windows. It changes 79.71% of eligible fired windows and 25.82% of eligible unfired windows. Approximately **21,590 of 27,701 changes, or 78%, occur where search did not fire**. The mean total variation from the teacher is 27.64%.

These are target movements on stored positions, before fitting. They are not measured changes in the student.

**Inferred.** The objective rewards reliable differences in leaf values. It gives no cost to overturning a confident teacher, learning a small below-bar advantage, or moving the network a long way. The one-standard-error rule does little to restrain it at this sample size. Moreover, cross-roll expected gain is exactly linear in \(\alpha\) for a fixed temperature. The weight competition largely reduces to whether sampling uncertainty is large enough to admit a weaker intervention.

**Recommendation.** Keep this calculation as a label-quality and target-motion diagnostic. Select the dose using held-out **student** improvement under explicit movement, void and anchor limits. Include a gentler candidate in the disposable fit even though it loses the raw cross-roll contest. The earlier corrected aggressive distillations lost 7–9pp (`ADR-0111:193–199`), so the consequence of getting this wrong is material.

### 3. The proposed switch-off identity is false for the existing numerical implementation

**Wrong. Fix the test and the numerical path.**

**Read.** The mathematical premise in draft line 28 is correct for exact arithmetic. Dropout is zero (`model.py:107`). The existing factor loss uses ordinary floating-point KL and Bernoulli KL (`scorer_loss.py:55–89`), and the trainer evaluates the teacher and trains the student through potentially different execution paths (`scorer_distill.py:535–545`).

**Recomputed.** I loaded the checkpoint, cloned its parameters in memory, and ran the 28 searched priority examples from historical seat 0, game 0 through the existing factor loss. No training run was launched. I calculated the effect of a fresh first Adam step using learning rate \(3\times10^{-6}\), epsilon \(10^{-8}\), and zero decay.

| CPU execution, one batch | Maximum logit difference | Loss | Maximum absolute gradient | Parameters that would change |
|---|---:|---:|---:|---:|
| Ordinary fp32, teacher eval and student train | 0.0000267 | −0.0000000071 | 0.00000143 | 20,256,088 |
| CPU bf16 autocast, same modes | 0.176 | 0.000149 | 0.00985 | 34,090,034 |
| fp32, attention fast path disabled for both | 0 | 0 | 0.000000129 | 13,221,585 |

These are deterministic observations of one CPU batch, with no estimate of GPU behavior. Even the last case, with identical logits and exactly zero reported loss, produces a maximum first-step displacement of \(2.78\times10^{-6}\).

**Inferred.** Adam can amplify tiny residual gradients. The draft has converted an ideal mathematical null into a promised executable invariant without demonstrating it. Weight decay is not the only possible source of movement.

**Recommendation.** Preserve the no-control design. Implement matching numerical paths and an anchor gradient expressed through an explicitly zero-at-equality probability residual, or another demonstrably exact construction. Test the actual optimizer for multiple steps, including mixed precision, every active factor and checkpoint round-trip. Do not make the test pass by bypassing the optimizer when the switch is off. Measure residual movement on the production GPU before accepting the invariant.

### 4. The fit’s effective dose is unspecified and could vary by an order of magnitude

**Missing.**

**Read.** Draft lines 26–27 specify a probability distribution. They do not specify how often that distribution enters a batch, how it is weighted against an anchored priority decision, or how the other factors are normalized. The v2 sketch explicitly calls for a target **and a weight** (`v2-value-architecture-sketch.md:149–157`).

The existing scorer loss sums factor KLs and divides by batch size, with a separate value term (`scorer_loss.py:145–186`). `rl.soft_target_kl` instead uses the changing student prior, renormalizes over the valued subset and clips the resulting KL (`rl.py:114–136`). Neither implements the stated treatment.

**Recomputed and inferred.** Approximately 91,000 usable search windows compete with millions of anchor examples. The preceding scorer fit handled roughly eight million training examples per pass, inferred from its reported batch, steps and passes (`v2-scorer-pilot.md:37–42`). A uniform mixture of the 32 stores and the new generation could put the treatment on approximately 1% of training examples. A deliberately balanced sampler could make it 25% or 50%. Those are substantially different experiments.

**Recommendation.** Specify a batch composition, a per-factor denominator, treatment-to-anchor weights and a draw budget. Log actual examples, effective weights, gradient norms and divergence by stratum. I would start with a quarter of each batch drawn from eligible searches, a quarter from other decisions in searched games and half from the independent anchors, with an explicitly weighted priority loss. Calibrate this during Phase 0. This is my proposed starting point, not a measured optimum.

### 5. The serving intervention and the training intervention remain different

**Wrong in the strength of the claim.**

**Read.** Draft lines 43 and 85 say that dropping the second stage means the lift measures what is taught. The actual acting rule uses a margin against the realized natural choice, abstains when that choice is unavailable, and samples from a value-only softmax above the bar (`SearchDirective.java:392–410,450–465,541–545`). The treatment tilts the network’s prior on every eligible searched window.

**Recomputed.** Only 5,896 of the 7,886 historical firings have both the recorded natural label and sampled option identifiable in the conservative set \(S\). This is an optimistic label-level coverage count, before validating the actual mainline candidate. The proposed target’s strongest dose changes many choices the serving rule deliberately leaves alone.

**Inferred.** The new lift measures a closer source of supervision than the historical lift. It remains possible to obtain a useful improvement by learning below-bar rankings while failing to reproduce the serving overrides, or to reproduce many overrides without improving game strength.

A pass establishes that this training recipe improved a fixed checkpoint against the chosen opponent. It does not establish how much of the original +2.32pp transferred, the superiority of the engine over the other sources, or that the learning signal generalizes to a fresh v2 climb.

**Recommendation.** Keep the primary strength test. Add separate measurements of realized override coverage, improvement on fired and unfired ranks, and total policy movement. Describe the conclusion at the level the experiment supports.

### 6. The validation and stopping rules are not executable as written

**Missing.**

**Read.** Draft lines 37–39 and 49–51 leave open the held-out statistic, its denominator, what constitutes learning, the eligible checkpoint set, how to choose among learning rates, whether to refit, and the limits themselves.

**Recomputed.** The actual 200-row evaluation schedule contains 200 ordered matchups, **195 unordered matchups and 111 distinct decks**. Five pairs recur reversed, at zero-based positions `(16,57)`, `(36,140)`, `(12,143)`, `(91,157)` and `(74,175)`. Among the 15,360 anchor games, 238 have an ordered matchup in this schedule and 452 have a matchup in either order.

**Inferred.** A fold of twenty row numbers is not necessarily a holdout of twenty matchup identities. A holdout constructed solely within the search generation can also leak through the anchors. The same validation data cannot simultaneously provide an unbiased estimate of the chosen schedule’s generalization.

**Recommendation.** Group by actual unordered deck matchup across stores, retain both seatings and all recurrences together, and reserve an untouched confirmation set for the final offline gate. State whether the chosen checkpoint is served directly. My recommendation is to serve the checked checkpoint without a final unverified refit.

### 7. The no-object line can terminate the pilot in precisely the range where the charter decision is difficult

**Design choice with a large consequence.**

**Recomputed.** With the historical 0.55pp lift error, a real +1.0pp priority-only lift is missed 57% of the time. A +1.2pp lift is missed 43% of the time. With an error of 0.67pp these rise to 69% and 58%. The old +2.32pp lift would almost always clear the line.

Even if a true +1.2pp lift transfers completely, the probability of clearing both the lift and the first treatment pass line is approximately **38%**, assuming independent read noise and errors of 0.55 and 0.47pp. With half transfer it is about 11%.

**Inferred.** This is an expensive screening rule for a smaller but real effect. The wording “unconfirmed at this size” is appropriate. Treating a stop as evidence against engine supervision would be a mistake.

**Recommendation.** Keep the agreed threshold if +1pp of absolute improvement is the charter’s minimum useful return. Explicitly record that a no-object result leaves the transfer question unanswered. Decide beforehand whether a near-miss warrants one more lift tranche. Do not derive the pass bar mechanically from a noisy, selected lift estimate.

### 8. The shakedown can stop a healthy experiment by chance

**Wrong if “a rise in capped games” is literal.**

**Recomputed.** The no-carry teacher has 38 caps in 5,000 games, 0.76% with an approximate binomial SE of 0.12pp. At that underlying rate, a 500-game sample has a 52.7% chance of observing four or more caps, which already exceeds the reference rate.

**Recommendation.** Use a count threshold with an explicit denominator. My proposed stop is ten or more caps in 500 games, with investigation beginning at eight. The corresponding false-alarm probabilities under the historical rate are approximately 0.56% and 3.95%. Details follow below.

---

## 1. Is the second draft a sound test, and are its facts right?

**Inferred.** Yes for the narrow policy-improvement question, after the defects above are resolved. The comparison against unchanged `iter-405` is a real improvement over a potentially drifting control. A frozen-teacher anchor is consistent with the v2 decision to use one training source at a time. The pilot’s scope should explicitly exclude comparisons between training sources and claims about the architecture or training-seed stability of a future v2 run.

### Audit of “What is known”

I used in-memory `.venv/bin/python -B` calculations, streaming the specified worker files. For game comparisons I used `anvil.evals.game_score.game_score`, matched seat and index and checked actual seeds. I did not run the existing `paired_arms.py` reader because its `_scores` implementation reads a whole game file.

| Draft lines | Evidence and result |
|---|---|
| 9, historical strength | **Recomputed.** 4,997 pairs, +2.321 ± 0.549pp. Scoring caps at half gives +2.381pp. Clustering the primary result by seed gives ±0.558pp and by ordered matchup ±0.613pp. |
| 9, pin | **Read and recomputed.** Fork HEAD is `2d10c8b369`; `git -C ../forge diff --stat 24598437de 2d10c8b369` shows three changed files. The relevant changes are on forced-branch paths. The two jars’ `SearchDirective`, `SearchDirective$Pending` and `AnvilRun$SearchMonitor` classes have matching CRCs. |
| 10, search | **Read.** Broadly correct. Add the unavailable-natural fallback, skipped second roll after a void, terminal outcomes, copy failures and the distinction between the natural ask and executed action. |
| 11, second stage | **Recomputed.** 47,662/110,214 expansions, 43.25%. Total recorded search time was 80.32 worker-hours, of which approximately 32.06 were beyond the first-ply option timings, 39.9%. There were 1,002 lifted rows, 170 upward bar crossings and **79 downward crossings**. |
| 11, changed answers | **Recomputed.** 475 selected answer overrides. The census records 445 clean `surfaceAct` applications, 20 unfired and two misses. Eight more selections are not accounted for by those census outcomes. “Changed 475 answers” is too strong. |
| 12, volume | **Recomputed.** 110,214 completed search rows, 22.04 per game. 7,886 firings, 7,824 applied priority changes, 31 sampled natural again and 31 failed forced applications. Worker logs report zero leaks across 110,215 monitored searches. |
| 12–13, eligible rows | **Recomputed.** 98,310 rows with two options having any value, 98,305 with two fully valued options, 91,274 after excluding repeated labels and requiring two full rolls. Excluding void games leaves 91,257, and the unmatched row explains the draft’s 91,256. |
| 13, collisions | **Recomputed.** 354/6,161 applied non-pass choices targeted a different entity ID, 310 a different card name. None of the mismatches in this check had a unique label. The draft’s 26% refers to collisions across distinct network candidates, as specified in the first GPT review, not all repeated display strings. |
| 14, reliability | **Recomputed.** 390,360 option-versus-natural comparisons, first matching natural label, both rolls valued. Correlation 0.82352, Spearman–Brown reliability 0.90322, sign agreement 90.63% **excluding ties**. Counting exact three-way sign equality gives 86.36%. RMS two-roll SE is 0.02588. |
| 14, outcome validity | **Read.** `m13-prescoping-measurements.md:139–151` gives +0.351 ± 0.073 on 2,264 below-bar windows and −0.061 ± 0.110 on 163 above-bar windows. These are old end-rollout comparisons, not validation of this particular dose. |
| 15, planner | **Read.** Correct on the ordinary bridged path. `PlayerControllerAnvil.java:639–676` and `ADR-0114:19–42` establish the network-planned forced option. Other heuristic-controlled callbacks remain. |
| 16, cost | **Recomputed.** Queue `tail.json` records 17,456.9, 3,700.6 and 3,241.5 seconds, respectively 4.85, 1.03 and 0.90 hours. Each is a single observed timing. Priority-only generation remains an estimate. |
| 17, earlier attempts | **Read.** Correct. `ADR-0111:193–199` records −7.3 ± 2.1 to −9.2 ± 2.0pp and −0.7 ± 1.9pp with several changes together. |
| 18, scorer | **Recomputed.** Round three against the no-carry teacher is −0.690 ± 0.667pp over 4,999 pairs. **Read.** The head-to-head result is 0.4925 ± 0.00367 across 9,998 scored games. |
| 19, carry | **Recomputed.** The 14.75% figure reproduces under the earlier review’s first-label convention. It substantially overstates disagreement with the stored candidate. See below. |

### The carry disagreement needs correction

I reran the first 108 games used in the earlier Neon review, seat 0, `inv-0000` through `inv-0003`, using the offline teacher in fp32.

| Comparison on the same 2,251 usable rows with a known natural label | Disagreements |
|---|---:|
| Teacher top versus first candidate matching `nat` | 332, **14.75%** |
| Teacher top versus any candidate matching `nat` | 142, 6.31% |
| Teacher top versus the stored decision’s candidate | 138, **6.13%** |

**Recomputed.** Across all 110,213 matched search rows in my separate CPU bf16 evaluation, 6,813, or 6.18%, disagreed with the stored candidate. That comparison includes vetoed attempts and the join defects documented above. On the stricter census-aligned sample, excluding vetoes, the disagreement was 1,023/19,210, or 5.33%.

**Inferred.** The 15% figure measures a mixture of carry disagreement, execution differences and the same display-label identity defect the draft already recognizes. It should not be presented as the effect of carry alone. The argument for consistent no-carry serving still holds. The paired plain difference of −0.220 ± 0.510pp says little about equality of the functions.

---

## 2. The target

### Specify it at the network candidate level

**Recommendation.** I would put the following definition in the plan.

Let \(p\) be the frozen no-carry teacher’s probability distribution on the full legal priority candidate set, with ordinary serving masks, before search intervention. For a candidate to enter \(S\), require:

- An unambiguous correspondence to a searched option and to the option that would actually be forced.
- A unique display label, including checks against the complete relevant option list.
- Two finite raw first-stage values.
- A valid, open network candidate. Exclude ambiguous many-to-one mappings unless an explicit equivalence proof permits them.

Define \(Q_i=(v_{i1}+v_{i2})/2\), using `opts[].v`, and \(m=\sum_{i\in S}p_i\). Then

\[
q_i =
\begin{cases}
m\,\dfrac{p_i\exp(Q_i/T)}
{\sum_{j\in S}p_j\exp(Q_j/T)},&i\in S,\\[6pt]
p_i,&i\notin S,
\end{cases}
\qquad
y_i=(1-\alpha)p_i+\alpha q_i.
\]

For fewer than two qualifying candidates, or effectively zero mass, use \(y=p\). Compute the normalization using stable log-space arithmetic. Minimize forward \(KL(y\Vert p_\theta)\) on the **full** candidate distribution.

| Case | Recommended treatment |
|---|---|
| Pass | Candidate zero. Include it in \(S\) whenever both raw values are available. |
| Mana ability omitted by search | Retain teacher mass. |
| Void, skipped, unserved, crashed or otherwise unavailable option | Retain teacher mass. Count reasons individually. |
| Exactly one valued roll | Retain teacher mass. |
| Repeated display label | Exclude every instance of that label from \(S\). |
| Historical lifted value | Ignore it for the tilt. Report its effect separately. |
| Fully valued option at a window with an unavailable natural action | Eligible for the ranking treatment if otherwise valid. Identify this stratum separately, because serving abstains there. |
| Forced single-option call | No ordinary priority-choice loss. Retain the appropriate conditional-factor supervision with its actual conditioning and masks. |

**Recomputed.** Of 625,406 raw option records, 511,980 had two values, 64 had one and 113,362 had none. First-ply roll outcomes included 111,971 voids, 111,908 skips and 2,908 `copy_crash` entries. `no_shape_fit` accounted for 100,998 recorded first-roll void reasons. These exclusions are structural, not just random missing labels.

**Read.** Forge uses the mean of whatever rolls succeeded (`AnvilRun.java:2550–2555,2630–2640`). The proposed two-roll restriction is deliberately more conservative. The model collapses candidates by entity row and normalized ability (`dataset.py:696–712`). Existing `soft_values` accepts partial rolls and takes a maximum over collapsed candidates. Both behaviors must change for this pilot.

### What this target can teach

**Inferred.** Three distinctions matter.

1. A candidate with a low policy prior can have the best leaf value and still lose the tilted ranking. For two candidates the required advantage is \(T\log(p_b/p_a)\).
2. Removing ambiguous options preserves their total teacher probability, but the student can still learn to move relative probability among fully identified alternatives in ways the serving rule never takes.
3. Forced search calls supply the continuation for an option. A student taught to choose that option also needs a competent target, mode, X and subsequent-answer policy when it gets there. Ordinary teacher forcing along historical natural decisions does not guarantee that.

I would report teacher-to-target and student-to-teacher movement separately. In particular, report changes toward void, ambiguous and unvalued candidates, even though the target itself conserves their mass.

---

## 3. Phase 0

### Step 1 — label audit

**Read and recomputed.** Feasible without ingesting a new store. I read each indexed compressed frame by offset and compressed length, decoded one game at a time and joined the worker’s labels. The census provides an independent ordering check. The existing `match_rows` result alone is insufficient.

Require a reconciliation table from monitored search through matched row, natural full ask, network candidates, eligible set, attempted choice and realized choice. Separate `act`, `pass`, `act_void`, sampled natural and never-fired windows. Count skipped allocation events along the same sequence.

### Step 2 — dose calculation

**Recomputed.** I used the actual checkpoint at `data/training/big-run/iter-405/train/last.pt`, the merged M13 ability table, `PriorityWindows._window`, and a frozen CPU teacher without plan or schedule inputs. The full sweep used CPU bf16 autocast, with probability and tilt arithmetic in higher precision.

For each window I formed the target using roll one on the common two-roll eligible set, calculated its expectation minus the original teacher’s expectation under roll two, and swapped the roles. I averaged the two gains, then averaged windows equally. The reported errors cluster by the 200 ordered matchup positions, retaining both seatings. I did not importance-weight the floor for this searched-distribution calculation.

The complete existing join yields 91,273 usable examples, including the seventeen usable rows in void games. The table is therefore a diagnostic of the current data path. It is not a claim of a perfectly repaired join.

**Cross-roll expected gain, in percentage points of leaf value**

| Temperature | α = 0.25 | α = 0.50 | α = 1.00 |
|---:|---:|---:|---:|
| 0.010 | +0.456 ± 0.009 | +0.912 ± 0.017 | **+1.823 ± 0.035** |
| 0.025 | +0.340 ± 0.007 | +0.679 ± 0.014 | +1.359 ± 0.028 |
| 0.050 | +0.230 ± 0.005 | +0.461 ± 0.010 | +0.922 ± 0.020 |
| 0.100 | +0.138 ± 0.003 | +0.276 ± 0.007 | +0.551 ± 0.013 |

The corresponding best result clustered by paired game index is +1.823 ± 0.025. The conclusion is insensitive to that choice of error estimate.

**Independent cross-check.** On 32 worker directories selected by a fixed shuffle seed of 42, I used the census-directed join, exact rendered-label alignment and the same teacher. On 16,153 eligible windows, the full-weight gains in temperature order were +1.741 ± 0.059, +1.290 ± 0.048, +0.861 ± 0.033 and +0.507 ± 0.020. The selected dose is unchanged.

**Other diagnostics at the selected dose**

These use the mean of both rolls for the actual target, with the cross-roll gain alongside it. Movement percentages are descriptive proportions of the evaluated examples. Floor is a subset of the other strata.

| Stratum | Eligible windows | Cross-roll gain | Mean pass-mass change | Mean total variation | Top candidate changes |
|---|---:|---:|---:|---:|---:|
| All | 91,273 | +1.823 ± 0.035pp | +0.13pp | 27.64% | 30.35% |
| Fired | 7,667 | +8.568 ± 0.148pp | +2.05pp | 65.60% | 79.71% |
| Unfired | 83,606 | +1.205 ± 0.023pp | −0.05pp | 24.15% | 25.82% |
| Floor | 7,529 | +0.376 ± 0.024pp | −0.56pp | 9.81% | 11.02% |

The teacher’s top candidate was in \(S\) on 79.75% of all eligible windows. At the strongest dose, 1.52% of eligible windows changed top candidate without both endpoints being covered by the conservative value comparison.

**Inferred.** I trust the answer to the specified arithmetic. I would not trust it to choose the most productive training recipe. In particular, a small aggregate pass change conceals very substantial policy movement.

The draft also needs to define “gentlest” when a lower temperature competes with a smaller weight. I would use average target total variation, with a fixed tie-break, and admit only doses inside prespecified movement limits.

### Step 3 — disposable fit

**Read.** The observations and existing anchor stores are sufficient. The trainer, conditional-factor loss and evaluator needed to perform the test do not exist yet.

**Recommendation.** Make the learning statistic

\[
G=\operatorname{mean}_w \left[
Q_w(\arg\max p_\theta)-Q_w(\arg\max p)
\right]
\]

on a fixed, independently held-out population. Report zero changes, positive changes, losses and ties separately. Include the average over all eligible windows and the conditional average where the pick changed. Report the number and direction of changes whose endpoints cannot be scored. Do not quietly calculate the statistic on whichever subset each checkpoint happens to make scoreable.

For a conservative operational rule, require positive net gain, positive gain against a within-window shuffled-value placebo matched approximately for target movement, and no guard breach. I would require the lower one-SE bound on the main gain to exceed zero on the confirmation fold. Report a two-SE interval alongside it. A result too small to resolve is an offline feasibility failure at this budget, not evidence that engine values have no information.

### Can the two proposed stops actually fire?

- **No positive dose. Recomputed.** No. This historical dataset passes that condition by a very large margin. The weakest dose is also clearly positive. A stop would require all four full-weight cross-roll gains to be nonpositive, since reducing \(\alpha\) cannot change their signs. This could happen with severely inconsistent rolls, inverted association or a broken implementation. It is effectively a data and arithmetic check on this dataset.
- **Failure to learn. Inferred.** Yes. The student might lower KL while its greedy picks stay unchanged, change only unscoreable picks, learn on training matchups and lose on held-out ones, or obtain positive leaf improvement only by violating an anchor. Without numerical definitions this stop is discretionary. A no-change checkpoint must not pass.

### What Phase 0 can establish

**Inferred.** It can establish whether the proposed target carries repeatable within-search preferences, whether the model can generalize those preferences across held-out matchups, and whether the surrounding policy remains sufficiently stable. It can eliminate broken or implausibly damaging recipes cheaply.

It cannot establish the new priority-only serving lift, a training-induced game winrate gain, immunity to systematic value-head error, or generalization to other opponents. Historical continuations were generated with carry and sometimes surface acting. Raw first-stage values avoid crediting a lifted continuation, but they do not turn those historical game states and copy policies into the prospective no-carry population. Repeat the essential diagnostics on the new generation before serving the student.

---

## 4. The fit

### Selection rule

**Inferred.** Twenty matchup groups are adequate for a cheap development screen. They are a weak basis for declaring subtle differences between learning rates and checkpoints. The main strength comparison remains clean if its seeds are untouched until the recipe and exact checkpoint are fixed.

I recommend the following procedure.

1. Freeze the matchup split, draw seed, loss normalization, candidate doses, optimizer grid and checkpoint list.
2. Include step zero. Compare gains against the same frozen teacher on the same decisions. Exclude any checkpoint violating a guard.
3. Find the highest eligible mean gain. Select the earliest checkpoint within one SE, calculated at the matchup level, of that maximum. Use the lower learning rate to break equal-step ties. Report paired differences between candidate checkpoints.
4. Confirm the selected model once on untouched data. Do not select again there.
5. Serve that checkpoint directly. If a full-data refit is wanted, designate an independent confirmation population and budget for it.

The new generation’s lift is necessarily read before fitting. Draft lines 50–51 should say “before any **student strength read**.”

### Numerical starting limits

**Recomputed.** From both no-carry teacher arms I streamed the priority census, retaining first attempts on the mainline. There were 146,708 first non-pass attempts, 2,582 first vetoes and 899,593 recorded passes among 1,046,301 first asks with at least one option.

I clustered uncertainty by the 2,500 shared seed indices. The resulting first-attempt veto rate is **1.760 ± 0.089%**, and the first-ask pass rate on nontrivial wire choices is **85.98 ± 0.09%**. On ten disjoint 500-game subsets, veto rates ranged from 1.41% to 2.30%, and pass rates from 85.63% to 86.40%.

Use separate denominators for actual play, teacher probabilities and offline network candidates. They are not interchangeable.

| Guard | My proposed threshold | Basis |
|---|---|---|
| Anchored priority distribution | Mean forward KL ≤0.005 nats, ≤0.010 where teacher acts | **Inferred.** Same-architecture preservation should be considerably tighter than the fresh scorer’s 0.033 and 0.146 respectively. |
| Other active policy factors | Each common factor ≤0.010 nats per nontrivial decision; inspect rare ones separately | **Inferred.** Report combat elements, target, X, trigger, mulligan, binary, number and individual surfaces separately. Do not conceal rare failures in a pooled average. |
| Value preservation | Mean absolute probability change ≤0.01, mean Bernoulli KL ≤0.002 if retained as an anchor | **Inferred.** The fresh scorer’s corresponding recorded figures are 0.0323 and 0.0080. |
| Anchored pass probability | Absolute mean change ≤0.5pp, with directional act-to-pass and pass-to-act rates reported | **Inferred.** A sensitive static check, evaluated on matching inputs. |
| Void-option probability | Increase ≤0.001 absolute on eligible windows | **Inferred.** No intended transfer of mass to voids. |
| Shakedown first-attempt veto rate | Stop at ≥3.52% | **Recomputed threshold.** Twice the historical rate. Investigate sustained movement above roughly 2.6% before that. |
| Shakedown first-ask pass rate | Investigate an increase ≥1.0pp over the reference on comparable choices | **Inferred.** Approximately three nominal 500-game SEs. Compare against a matching reference where possible. |
| Shakedown caps | Investigate ≥8/500, stop at ≥10/500 | **Recomputed calibration.** At a true 2% cap rate, the stop detects about 54% of samples; at 3%, about 93%. |

The scorer comparison figures are **read** from `data/runs/v2-scorer/drift/r3-on-nc/eval.json`. They provide scale, not proof that these particular limits preserve strength. Calibrate the limits against switch-off numerical noise and the disposable fit, then freeze them. Large changes to proposed limits should be explicit amendments.

I would also stop for an unexpected loss of served task coverage, nonfinite updates or a systematic increase in fallback, crashes or skipped games. The 500-game sample has limited power to detect small changes in rare failures.

### Learning rate and steps

**Read.** `iter-405`’s training configuration records a trunk learning rate of \(3\times10^{-6}\) (`train/config.json:1784`). The scorer’s from-scratch rate is \(3\times10^{-4}\). Its previous observed throughput was roughly 4.4–5.4 steps/s at batch 256 (`m13-running-record.md:1224`, `v2-scorer-pilot.md:29`).

**Inferred.** I would use AdamW with zero decay, fresh moments, gradient clipping, a short warm-up and a bounded schedule.

- Initial learning-rate grid of \(10^{-6}, 3\times10^{-6}, 10^{-5}\).
- Treat \(3\times10^{-5}\) as an exploratory upper stress point if the lower rates show little learning.
- At batch 256 with 64 eligible windows per batch, inspect 250, 500, 1,000, 2,000 and 4,000 updates. Roughly 1,300 updates cover one exposure to the eligible training population, assuming about 82,000 eligible training windows.
- If sampling uniformly from all stores, express the budget in observed treatment draws. The same step counts would provide a much weaker treatment.

At the previous scorer throughput, 4,000 updates take roughly 12–15 minutes before evaluations. An hour may fund a modest grid. Anvil-to-Anvil throughput and full validation cost still require measurement.

Freeze `cand_abil_proj` weight **and bias**. Both are exactly zero in the checkpoint. Preserve the nonzero surface ability projection. Specify the treatment of the value and allocation heads. Freezing a head’s parameters alone does not prevent its loss from changing the trunk. `model.py:144,881–885` implements the relevant stop-gradient switches.

---

## 5. The games, stores and seeds

### Generation recipe

**Read.** The flags work in the pinned source and the relevant jar classes are present. The draft does not yet specify an executable recipe in one place. I would register the following.

| Item | Recommended fixed setting |
|---|---|
| Checkpoint | `data/training/big-run/iter-405/train/last.pt`, step 984387 |
| Jar | `data/runs/fb-pair-proof-20261210/forge-fbpair-2d10c8b369.jar` |
| Pool and format | `cf2ca6ba`, Commander, existing D5 schedule |
| Pairs file | `data/runs/d5arm-d0-s0-20260714-143546/pairs.txt`, SHA-256 beginning `3b3f576f` |
| Games | `--games 2500 --games-per-pair 5`, both seatings through `final_read.py` |
| Fleet | `--workers 24 --servers 2 --chunk 27`, same on both sides |
| Serving | Greedy, pass delta zero, `--abilities data/embeddings/abil-cf2ca6ba-m13-qwen3 --no-carry` |
| Masks and behavior | Target mask on, unfit pruning off, re-asks on, normal mode gate and identical default served tags |
| Search | `-search -searchrate 1 -searchrolls 2 -searchact 0.10 -searchtemp 0.025 -searchalloc 0.01855 -searchfloor 0.1 -searchleaf next` |
| Omitted | Surface expansion and acting, payment expansion, deep search, rescue, mana inclusion, heuristic control and explicit search-seat overrides |
| Records | `--labels` on searched games, observations, census and answer tape, complete run and checkpoint provenance |
| Ingest | Explicitly ingest and validate the searched arms after `--skip-ante`; retain census and worker-level identifiers |

**Read.** `final_read.py:53–70,171–231` interprets games per seat and automatically assigns the bridged seat. Its default worker count is eight. `--servers 0` produces two servers with 24 workers. `--skip-ante` also skips ingest (`:236–237`). Search without labels is rejected by Forge (`AnvilRun.java:1009–1011`). The default surface budget is zero (`:387–390`), and the surface acting structure is only constructed when the requisite flags are present (`:2602–2609`).

`server.py:479–484,678–705` confirms that no-carry disables both plan and schedule injection and that value and allocation already receive independent priority examples. Verify the same common arguments on each routed H2H backend.

**Recomputed.** The pin jar SHA-256 is `574d67746fceace5aebbf90fdafd70a598f3e19e0db978245da96ef8bc547065`. Record hashes of the checkpoint and ability data alongside it in the prospective manifest.

### Does the allocation threshold still work?

**Read and recomputed.** The checkpoint’s actual `config.alloc_fit` has threshold 0.01855, floor 0.1, calibration recall 0.9227 and selected-window share 0.4648 on 4,000 calibration rows. Its adjacent earlier `train/config.json` contains **0.02887**. Use the checkpoint or final `train/search_join.json`, not the earlier configuration.

Historical allocation accounting is as follows.

| Measurement | Recomputed result |
|---|---:|
| Eligible recorded allocation decisions | 221,774 |
| Head / floor / skipped | 97,833 / 12,381 / 111,560 |
| Head-selected fraction | 44.11 ± 0.43% |
| Total searched fraction | 49.70 ± 0.40% |
| Head / floor firings | 7,805 / 81 |
| Estimated head recall, \(7805/(7805+10\times81)\) | **90.60 ± 1.01%** |

Errors use seed-index clusters.

**Recomputed.** I also scored the checkpoint’s allocation head offline on a common sample of ten worker chunks per seat from the two plain servings, selecting first-attempt quiet active-seat main-phase windows. On 22,142 no-carry windows the threshold selected **41.82 ± 1.40%**. On 21,878 carry-on windows it selected **41.02 ± 1.19%**. Errors are clustered by seed index. These are offline approximations of eligible windows, with different game trajectories, rather than the fork’s actual allocation verdicts.

**Inferred.** The threshold appears operationally plausible without carry. Files on disk cannot establish recall of newly valuable actions, since the no-carry plain games have no search values. Keep the threshold fixed. Recompute weighted recall on the new searched generation, report floor positives and uncertainty, and investigate a substantial decline, especially below 80%. A small smoke supplies few floor positives, so I would not automatically refit from 200 games.

### The 32 anchor stores

**Recomputed** from the 32 run manifests, streamed outcomes and schedules. **Read** serving details from `data/runs/m13-critic-sp/gen.sh`, its server log, `scripts/v2_scorer_gen.sh:14–28`, and `data/runs/v2-scorer/gen/server.log`.

| Stores | Games | Generation | Base | Pin |
|---|---:|---|---:|---|
| `onp405-0…7` | 3,840 | `iter-405` self-play, both seats | 20270109 | `24598437de` |
| `v2t405-self0…15` | 7,680 | `iter-405` self-play, both seats | 20270211 | `2d10c8b369` |
| `v2t405-h0x0…3` | 1,920 | `iter-405` in seat 0 against heuristic | 20270211 | `2d10c8b369` |
| `v2t405-h1x0…3` | 1,920 | `iter-405` in seat 1 against heuristic | 20270211 | `2d10c8b369` |

All were sampled at temperature 1, with carry enabled, two games per pair, re-asks enabled, and no search. They contain observation trajectories on which the frozen teacher must be recomputed. They do not contain ready-made no-carry target distributions.

There are two recorded crashed games across the 32 stores. The earlier scorer fit retained at least one such game’s decodable windows (`m13-running-record.md:1221`). Register whether this pilot excludes them. I recommend excluding their games for simplicity.

**Inferred.** These are reasonable independent anchor sources. They have a different occupancy distribution from the prospective greedy serving, and their size needs explicit weighting. Use both seats from self-play and only the designated teacher seat from each heuristic store. Exclude the `v2s*` student stores unless deliberately studying student-state augmentation. The generic `source` field in a trajectory manifest is insufficient to decide who played.

### Seed inventory

**Recomputed.** I enumerated `seed_base` from on-disk run manifests, including nested run directories, and streamed trajectory manifests. The following are literal integers, not necessarily valid calendar dates.

| Population | Used bases |
|---|---|
| Existing D5-schedule runs, including paired reads | 20260710–11, 20261001–03, 20261006, 20261013, 20261021, 20261026, 20261028–29, 20261107, 20261115–16, 20261119–23, 20261211, 20261213 |
| Trajectory-store manifests | 20260704, 20260710–13, 20260715, 20260760, 20260803, 20260806, 20260808–09, 20260818–20, 20260907, 20260914, 20260916, 20260918, 20260921, 20261003–04, 20261101, 20261107, 20261201–02, 20261204, 20261231, 20270109, 20270211, 20270315, 20270412, 1258424190406690057, 2883404466451961688 |

There were 67 distinct bases across all inspected run manifests, including unrelated experiments. The following assignment avoids all of them.

| Purpose | Proposed unused base |
|---|---:|
| Paired searched and plain generation | 20261214 |
| Student shakedown | 20261215 |
| Primary paired read A | 20261216 |
| Primary paired read B | 20261217 |
| H2H | 20261218 |
| Optional extension A and B | 20261219, 20261220 |
| Optional secondary opponent | 20261221 |

**Read.** `anvil/bridge/harness/seeds.py:21–24` uses SplitMix64 on `seed_base + index × GOLDEN`. Consecutive bases do not create the overlapping game streams that a simple `seed_base + index` generator would. Reserve these bases in a manifest and verify actual seeds before pooling.

---

## 6. The five lines and their power

### Error calibration

**Recomputed.** I checked the scaling on the existing comparisons, splitting by game index modulo the number of subsets and keeping both seatings together.

| Comparison | Full approximately 5,000-pair SE | Mean half-sample SE | Mean fifth-sample SE | Projected 10,000-pair SE |
|---|---:|---:|---:|---:|
| Historical lookahead versus plain | 0.549pp | 0.776pp | 1.226pp | 0.388pp |
| No-carry versus carry-on plain | 0.510pp | 0.720pp | 1.139pp | 0.360pp |
| Round-three scorer versus no-carry teacher | 0.667pp | 0.944pp | 1.492pp | 0.472pp |

The draft’s 0.47pp planning error is defensible. The actual treatment may have a smaller error because it starts at the teacher’s weights. Conversely, sharing the same 200 matchup schedule limits the interpretation of additional seed bases.

I recommend seed-index clustering for inference on this fixed schedule, with matchup-clustered sensitivity beside it, and both bases printed separately and pooled. The base must be part of the cluster key.

### Line 1 — no object

Using the fixed-SE normal approximation,

\[
P(\text{stop})=\Phi(2-L/s_L),
\]

where \(L\) is the true priority-only, no-carry lift.

**Recomputed probabilities**

| True lift | Stop at SE 0.55pp | Stop at SE 0.67pp | Pass both first-stage lines if half transfers¹ |
|---:|---:|---:|---:|
| 0.00pp | 97.7% | 97.7% | <0.1% |
| +0.50pp | 86.2% | 89.5% | 0.8% |
| +0.80pp | 70.7% | 79.0% | 3.0% |
| +1.00pp | 57.2% | 69.4% | 6.2% |
| +1.20pp | 42.8% | 58.3% | 11.3% |
| +1.50pp | 23.4% | 40.6% | 22.8% |
| +2.00pp | 5.1% | 16.2% | 47.5% |
| +2.32pp | 1.3% | 7.2% | 62.5% |

¹ Illustrative joint calculation assuming independent game-read noise, \(s_L=0.55\)pp, treatment SE 0.47pp and a true treatment effect of half the lift. It excludes offline stops, shakedown failures, extension and H2H suspension. Training on the searched generation creates dependence that this simple projection does not capture.

**Inferred.** There is no justified narrow prior for the new lift. Carry affects trajectories, and the omitted second stage may account for an unknown share of the historical gain. The 170 upward crossings alone do not bound its contribution. Neither does an outcome decomposition conditioned on whether a game reached a surface override.

At the historical error, detecting a true +1.2pp lift with 80% power at \(t=2\) would require approximately 8,500 pairs under square-root scaling. A +1.0pp lift would require about 12,200. An automatic doubling of generation changes the budget and should not be smuggled into the build.

### Lines 2–4 — pass, fail and one extension

For the first read, with true effect \(D\) and SE \(s\),

\[
P(\mathrm{pass})=\Phi((D-1)/s),\qquad
P(\mathrm{fail})=\Phi((0.3-D)/s).
\]

I also integrated the two-look procedure under an independent equal-sized second tranche, pooling both tranches only when the first result is unclear.

**Recomputed probabilities at 0.47pp initial SE**

| True treatment gain | First pass | First unclear | First fail | Eventual pass if all unclear results extend | Eventual fail if all extend |
|---:|---:|---:|---:|---:|---:|
| −0.50pp | 0.07% | 4.4% | 95.6% | 0.07% | 99.5% |
| 0.00pp | 1.7% | 24.5% | 73.8% | 1.7% | 87.2% |
| +0.30pp | 6.8% | 43.2% | 50.0% | 7.5% | 62.3% |
| +0.50pp | 14.4% | 52.1% | 33.5% | 16.6% | 41.4% |
| +0.70pp | 26.2% | 54.1% | 19.7% | 31.8% | 23.4% |
| +0.80pp | 33.5% | 52.1% | 14.4% | 41.4% | 16.6% |
| +1.00pp | 50.0% | 43.2% | 6.8% | 62.3% | 7.5% |
| +1.20pp | 66.5% | 30.7% | 2.8% | 80.5% | 2.9% |
| +1.50pp | 85.6% | 13.8% | 0.5% | 95.5% | 0.5% |
| +2.00pp | 98.3% | 1.7% | 0.01% | 99.9% | 0.01% |

With initial SE 0.40pp, a true zero passes 0.62% of the time and a true +1.2pp passes 69.1%, failing 1.22%. At the exact +1.0pp boundary, the first-look pass probability remains 50%.

**Inferred.** The draft’s quoted power figures reproduce. The important omissions are the probability of calling a smaller genuine gain a fail, the probability of passing a sub-threshold effect, and the total probability of reaching a pass through line 1.

A true +0.5pp improvement fails one third of first reads. A true +0.8pp effect passes one third of them. Those are appropriate tradeoffs only if these are resource-allocation decisions. They are poor categories for assertions about whether any learning occurred.

The optional extension should be agreed as either an automatic rule or a discretionary funding decision. If discretionary, record the first result and the reason for extending, and avoid treating its eventual estimate as an ordinary fixed-sample read. The threshold at exactly +0.3pp belongs to unclear.

### Is the fixed +1.0pp bar right?

**Inferred.** I would retain it as an **absolute usefulness threshold** if the user would not choose the engine first for a smaller winrate return. It corresponds to 43% of the old lift, 67% of a +1.5pp lift and 100% of a +1.0pp lift.

Those are materially different transfer requirements. A fixed bar answers a different question from “does a meaningful fraction transfer?” I would report the measured lift, the measured treatment gain, and a contrast such as \(D-0.5L\) with uncertainty. A direct ratio is unstable near zero and biased by applying the lift gate first.

I would also require a positive lower confidence bound on the treatment improvement for a strong charter claim, particularly if the actual pooled SE exceeds 0.5pp. That is an amendment to the agreed lines, not an implicit part of them.

### Line 5 — head to head

**Read.** `h2h_read.py:68–103` averages seatings by index, scores caps and draws at half, and compares against 0.5. The heuristic paired read instead scores a cap as zero. The two statistics measure related but different quantities.

**Recomputed projections**, using the most recent scorer H2H SE of approximately 0.37 points of score.

| True treatment H2H edge above 0.5 | Probability of triggering \(t\le-2\) |
|---:|---:|
| 0 | 2.3% |
| −0.25pp | 9.3% |
| −0.50pp | 25.8% |
| −0.75pp | 51.1% |
| −1.00pp | 75.9% |

The head to head adds a direct check against learning a heuristic-specific exploit. It is a useful safeguard and a weak detector of modest regression. A non-trigger is not evidence of equivalence.

**Recommendation.** Keep it beside the primary lines. Run it once on a fresh base when the first paired read reaches +0.3pp, retain the result through any extension, and specify the resolution of a contrary H2H result. Do not combine its \(t\) with the heuristic \(t\) as if the two estimates shared an effect scale.

I would also add a **secondary opponent or held-out deck-distribution check on a pass**, preferably the existing Monte Carlo heuristic instrument or a prespecified precon evaluation. A 2,000-pair diagnostic would have an illustrative SE of roughly 0.87–1.06pp under the observed plain-read variance range. It can reveal gross reversal. It cannot confirm a one-point improvement reliably. Price both sides and any added opponent cost separately.

---

## 7. The build

**Read and inferred.** The draft identifies the main components but omits several required tests and puts the consequential experimental choices too late.

### Before any generation

| Order | Build and verify | Acceptance evidence |
|---|---|---|
| 1 | Manifest and arm schema | All seeds, hashes, seat assignments, scoring rules, folds, weights, stops, extension and H2H conditions represented before runs. |
| 2 | Streaming historical reader and window join | Reconcile search, allocation skips, census, observations, candidate mappings and actual forced entities. Include the sequence-713/723 example as a regression test. |
| 3 | Target implementation | Hand-calculated tests for pass, equal values, partial rolls, zero mass, duplicate labels, masked candidates, merged candidates, extreme logits, permutation and \(\alpha=0\). Verify normalization and exact outside-set mass. |
| 4 | Loader and splits | Correct seat filters, repeated and reversed matchup grouping, per-store games-per-pair, no leaked validation examples, no forced or retry priority-choice examples. Retain their history in later windows. |
| 5 | Anvil-to-Anvil loss | Exercise all active heads, including four combat outputs, `confirmTrigger`, targets, X, tuck and surfaces. Verify nonzero gradients on deliberately perturbed examples and zero residuals at equality. |
| 6 | Checkpoint, optimizer and inference parity | Model-only initialization, fresh moments, frozen pointer ability projection, preserved teacher configuration and allocation fit. Round-trip load, same inputs, same masks, same greedy choices on both seats. |
| 7 | Offline evaluator and placebo | Fixed-population pick-versus-leaf gains, unknown endpoints, directional drift, void mass, conditional factors, sensible cluster errors and reproducible within-window shuffles. |
| 8 | Read and closeout tests | Synthetic and historical fixtures for two bases, extension, missing indices, repeated indices across bases, seed mismatch, cap scoring, exact thresholds, H2H routing and conditional missing reads. |

Everything in this table can be built and substantially checked on stored data without playing new games. The GPU-specific numerical and throughput checks still need offline box time.

### Code traps

- **Read.** `scorer_distill.py:124–137,161–181` contains a trainer-specific `confirmTrigger` mapping, teacher loading and ability-table path. Preserve all three.
- **Read.** `scorer_loss.py:166–170` silently bypasses combat for an Anvil student. Train `atk_logits`, `cmb_count_logits`, `atk_tgt_logits` and `blk_logits` with the correct conditional masks. Test actual served decisions as well as teacher-forced values.
- **Read.** `scorer_distill.py:493–525` restores optimizer state under `--init` and constructs a scorer-specific checkpoint omitting `alloc_fit`. Build a distinct initialization and saving path.
- **Read.** `dataset.py:526–548,571–593` does not distinguish ordinary, forced and retry priority examples. Its candidate-conditioned target and X factor construction at `:725–762` requires special handling when a search call replaces the natural play.
- **Read.** `PlayerControllerAnvil.java:354–397,457–486,657–776` shows that the recorded natural answer can differ from the realized action, and that forced calls themselves invoke the ordinary one-shot machinery. A census filter of `by=bridge` alone does not separate all of these cases.
- **Read.** `search_join.py:374–400` and `rl.py:114–136` have different eligibility, prior and normalization semantics. Do not modify their existing behavior globally for the pilot.
- **Read.** `anvil/store/trajectories.py:538–550,705–735` performs separate rollout-label and search-row ingest. The ordinary ingest also has whole-file reads, and the search ingest accumulates rows. A pilot-specific streaming path or a bounded change to these readers is needed for large inputs.
- **Read.** `scripts/paired_arms.py:32–46` and `scripts/h2h_read.py:306` also read whole game files. The latter and the close report need consistent streaming, duplicate-index and missing-game handling.
- **Read.** `scorer_drift.py:234–259` restricts index clustering to one seed base. It needs a composite key when applied across bases.
- **Read.** `arm_close_report.py:82–115` can concatenate multiple pairs of directories and compute a pooled difference. It overwrites `seed_base` with the final base and lacks sufficient integrity checks. The draft’s statement that it cannot express a two-base rule is imprecise. Its metadata and rule handling are inadequate for a trustworthy pooled record.
- **Read.** `arm_close_report.py:139–157` implements inclusive lower and exclusive upper bounds. A literal \(t\le-2\) is not expressed by a `max: -2` alone. Add explicit boundary tests and conditional rule support.

### After the offline checks

**Recommendation.**

1. Run the disposable fit and confirm the numerical identity on production hardware.
2. Validate the actual generation and serving paths with a small all-flags smoke. Check both seats, both served-mode configurations, answer tape, tags, allocation outcomes, copy leaks, refusals and candidate parity.
3. Complete the paired generation and apply line 1. Recheck label eligibility, weighted allocation recall, distribution shifts and the selected dose on the new data.
4. Fit under the frozen protocol, confirm the exact selected checkpoint, then perform the separate 500-game student shakedown.
5. Run both untouched paired bases. Run H2H and any extension according to the predeclared conditions.

The arm file and conditional close logic should be ready at the start, not added after the first strength result. `docs/data/README.md:19–29` describes the existing record and resolution requirements.

### Budget

**Recomputed.** The proposed pass components sum to 13.6 hours, the estimated fail to 9.9 hours, and the lift stop to 5.3 hours. The recent actual H2H queue took 11,253.7 seconds, or 3.13 hours, though a pair of Anvil networks may differ from a scorer-versus-Anvil pair.

**Inferred.** Allow approximately 13–14 hours for the nominal pass path, subject to measured trainer throughput and search generation. Add the shakedown, any extra lift tranche, a possible 3.6-hour paired extension, the secondary opponent and any in-play placebo separately. An unclear result that triggers both H2H and an extension can cost more than a direct pass.

---

## 8. What I would settle with the user before building

These are recommendations in priority order. I have treated the draft’s previously open choices as agreed, per the brief.

1. **Meaning of a pass.** Agree that the pilot tests a useful absolute winrate improvement from this particular engine-derived priority loss. It cannot identify transfer of the entire historical serving lift or rank all three sources.
2. **Dose and exposure.** Do not automatically fund the strongest dose selected by the raw cross-roll rule. Require a bounded comparison with a gentler dose and prescribe the batch mixture and treatment weight.
3. **Integrity of the label and null paths.** Make an independently verified decision join and an actual optimizer-level switch-off identity prerequisites to the fit.
4. **Offline learning gate.** Freeze the scoring population, unknown-endpoint treatment, statistical threshold, placebo, guardrails, validation split and fate of the selected checkpoint.
5. **No-object risk.** Accept explicitly the high chance of missing a real 1–1.5pp lift, or authorize a fixed near-miss extension of the lift read. Keep an unconfirmed result separate from a negative distillation result.
6. **Absolute versus fractional success.** Retain +1pp if that is the minimum worthwhile gain. Report fractional-transfer evidence separately, with uncertainty, without changing the agreed bar after observing the lift.
7. **Generalization and head to head.** Keep H2H independent of the paired pass rule, retain the contrary-result suspension, and authorize a separately priced secondary-opponent diagnostic on a pass.
8. **Budget and stopping discretion.** Register the shakedown thresholds and define whether an unclear paired read automatically extends. Reserve all necessary seed bases and include the costs of each optional branch.

---

## What I could not check

- **No new games or servers.** The actual priority-only no-carry serving lift, its copy failure rates, allocation recall and wall time remain unmeasured. Static jar and source checks cannot replace the live smoke.
- **No GPU result.** CUDA was unavailable to my read-only process. The offline sweep and numerical probes ran on CPU. CPU bf16 behavior does not establish GPU numerical parity.
- **No disposable or production fit.** The trainer described in the second draft has not been built. The learning-rate range, treatment mixture, guardrails and training costs are recommendations requiring validation.
- **No recovered counterfactuals for ambiguous labels.** The data can identify mistakes in option identity. They cannot recover the values of alternative cards the search failed to force.
- **Incomplete identity assurance on the historical corpus.** Seven games failed my census-to-observation count reconciliation. I reported these exclusions explicitly. The full dose table uses the existing matcher, with a separately validated sample confirming the choice of dose.
- **No independent replication of the fork’s 500-game fidelity proof.** I checked the source diff, matching relevant jar classes and recorded proof scope.
- **No inference about training-seed variability.** All projected game-read errors condition on a particular fitted checkpoint. They do not include variability across independent fits.

I made no repository or data changes and launched no runs.

---

## Closing comparison with the two first-draft reviews

I recorded the independent findings before opening either review. I then read both reports and their supervising-session check tables. The distinction between what a table checked and what it accepted on the original reviewer’s evidence matters here.

### GPT review

References below are to `docs/ops/gpt-lookahead-plan-review-2026-12-13.md`.

| First-review finding | Second draft’s disposition | My assessment |
|---|---|---|
| 1. Option identity, lines 33–69 | Unique-label restriction | **Partly answered.** A reasonable conservative workaround. The separate wrong-window join defect, candidate-level mappings, natural-choice diagnostics and exceptional cases remain. |
| 2. Missing second stage, 71–108 | Priority-only generation | **Answered as an explicit design choice.** The remaining claim that the serving lift exactly matches the training target is incorrect. Raw historical values still need explicit selection. |
| 3. Damaged control and H2H ratchet, 110–130 | Unchanged teacher reference, separate H2H | **Substantially answered.** GPT also proposed positive lower confidence bounds and stronger integrity conditions. These were omitted. |
| 4. Temperature and weight, 132–161 | Explicit mixture and cross-roll grid | **Partly answered.** The mixture is defined, but loss weighting is missing. GPT’s movement constraints are especially important given the strongest-dose result. |
| 5. Special null, 163–181 | Zero decay and switch-off identity | **Answered wrongly in part.** GPT explicitly identified numerical and path mismatches as possible causes of movement. The second draft asserts that only decay matters. My experiment contradicts that assertion. |
| 6. Trainer extension, 183–201 | New factor loss and loader listed | **Partly answered.** Conditional forced calls, trigger coverage, serving-equivalence tests, effective gradient coverage and detailed masks remain unspecified. |
| 7. Validation split, 203–218 | Twenty matchup groups | **Partly answered.** The size is sensible. Reversed matchups, anchor overlap and final independent confirmation remain unresolved. |
| 8. Budget and impossible exposure read, 220–234 | Removed exposure split, revised costs | **Mostly answered.** The current arithmetic and missing contingency costs still need correction. |

**Proposals set aside without a clear entry in the open-choice list**

- GPT’s full matched-control design and demand for evidence against both control and unchanged teacher (`:435–445,530–536`). The new identity-checked design can legitimately replace it once the numerical null works.
- A positive lower confidence bound for the primary improvement and a separate harmful-result classification (`:442–447`).
- Restricting the dose by prior drift limits, reporting teacher KL, noisy-rank behavior, large prior margins and agreement with the search distribution (`:474–481`).
- Selecting schedules partly by the fraction of initial target KL removed, with explicit unmodified-factor fidelity and checkpoint freezing (`:483–489`).
- A movement-matched placebo, as opposed to a bare shuffle, and the detailed end-to-end checks (`:493–508`).
- Per-base results, matchup sensitivity, alternate cap score, and explicit calibration of the fit and shakedown budget (`:495–516`).

The choice between historical two-stage and priority-only generation, including the plain paired games as anchors, the strict fail rule and the H2H’s role did reach the open list. Those are settled choices under the brief.

### Neon review

References are to `docs/ops/neon-lookahead-plan-review-2026-12-13.md`.

| First-review finding | Second draft’s disposition | My assessment |
|---|---|---|
| 1. Degenerate control, lines 36–45 | Removed control, decay zero | **Correct design direction, wrong numerical guarantee.** The check table accepted exact identity from mathematical reasoning without running an optimizer test. |
| 2. Same-seed anchor dilution, 47–54 | Paired plain games excluded | **Answered.** I reproduced 51,389/98,310 usable windows at or before the first recorded override. That is a potential duplication count. Exact input equality in both games is not established for all those windows. |
| 3. Temperature, mass and carry, 56–75 | Explicit mass and mixture, cross-roll dose | **Partly answered.** The original temperature criterion is gone. The new dose still needs movement limits and actual fitted-policy validation. The reported 14.75% conflates first-label matching with carry disagreement. |
| 4. Surface search, 77–85 | Stage removed | **Answered in the generation design.** Surface selection and actual surface execution were conflated in the historical claim. |
| 5. Seven implementation traps, 87–96 | Most named in the build list | **Partly answered.** Value-gradient policy, exact forced-call handling, production identity and multi-base reporting logic are incomplete. |
| 6. Factual corrections and impossible read, 98–105 | Corrected planner, link, volumes and timing | **Mostly answered.** The new exposure and timing statements need the qualifications discussed above. |
| 7. Heuristic overfit and H2H ratchet, 107–113 | No positive H2H upgrade, contrary loss suspends | **Partly answered by agreement.** The H2H co-gate was explicitly declined. A modest opponent-specific regression will often escape suspension. |
| B1. Offline feasibility, 119 | Added | **Partly answered.** The measurable stopping criterion and confirmation on the prospective distribution remain missing. |
| B2. Scale bars with lift, 120 | Fixed bars retained | **Not explicitly surfaced as the alternative Neon proposed.** The general lines were open, but the fractional rule was not explained. |
| B3. Another opponent or self-play, 121 | Omitted | **Unanswered.** The supervising table acknowledges the omission. |
| B4. Matchup-clustered errors, 122 | Omitted | **Unanswered.** This item does not appear in the supervising check table either. |

**Other Neon proposals set aside without a clear entry in the open-choice list**

- The alternative gentle, prior-tempered and two-regime target forms, and explicit treatment-to-anchor weighting (`:205–207`).
- Numerical limits for void mass, pass movement and anchored-factor KL (`:207`).
- A fixed Phase 0 learning recipe, followed by confirmation on new no-carry data before serving, with an explicit choice between refitting and serving the validated checkpoint (`:208,226–228`).
- An allocation recall audit and action if recall deteriorates (`:160`). I agree with the audit and would require stronger evidence before refitting the threshold.
- The additional absolute +1.2pp no-object floor (`:194,227`). I would leave it out because of the already substantial false-stop probability.
- A possible live feasibility smoke of the disposable model before fresh generation (`:220`). I would also leave this out unless the offline signal is promising and the prospective generation unusually costly.
- The independent opponent check, before/after-override distribution diagnostics and the explicit held-out fired/unfired pick-value breakdown (`:148,214–218`).

**Overall assessment.** The second draft adopted the most important structural corrections from both reviews. Its remaining weakness is that it converted several recommendations into short promises without carrying across the measurements that make them enforceable. The full dose calculation, the wrong-window joins and the numerical null are the strongest reasons to finish that work now. The pilot is worth doing once those three issues have explicit, tested answers.