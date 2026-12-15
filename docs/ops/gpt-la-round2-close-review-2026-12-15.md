# Astra's review of the second round's close and the next steps (2026-12-15)

Brief: `data/runs/gpt-2026-12-15-la-round2-close/brief.md`. The commit reviewed is `b30364c`. The report is below the rule, unedited.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| All requested figures reproduce from the workers' game records | Neon recomputed the same figures apart from Astra | Stands |
| The new strength arms had 3, 3 and 2 recorded crashes and 0, 0 and 2 skips; one model error and fallback on each of three servers | The read logs and `grep` of the server logs | Holds. The record's 09:30 entry left the crashes and fallbacks out; the correction entry names them |
| Every skip of the pilot and the round involves `dc-863109`, with heap exhaustion twice a skip | Not recomputed by the session; Neon reports the same apart from Astra | Taken from the two reviews; `O-090` |
| The frozen arm at `c1c7dcf` and the closed arm have identical seeds and all 14 rules | The new fixture test compares the two files | Holds, and is now a test |
| The list form of a side's checkpoint permits any declared mixture | Read | Holds. Fixed: the files are read and must be one network (`one_network_problems`) |
| The round's strict close does not rebuild the stage-to-read binding as the pilot's does (`EVIDENCE_ARMS` holds the pilot alone) | Read | Holds. Said in the plan's result section; Astra checked the binding by hand |
| The changed tests: no two-file pass, no unequal-network refusal, the unfilled-file test lost, resolutions unchecked | Read | Holds. All four are added |
| The second increment minus the first reads −0.69 ± 0.61pp | Not recomputed by the session | Taken from the review |
| Removing base 20270512 leaves the first step at +0.34 ± 0.31pp | Arithmetic on the three bases' figures | Agrees |
| The heterogeneity statistic is 9.72 by game and 8.40 with shared matchups | The session's own figure was about 9.7; Neon reads 8.49 by matchup | Agrees |
| The fitted steps change the top option on about a fifth of the windows where the search fired | Neon reads 20.3% for `la-T05` | Taken from the two reviews |
| Six wording corrections to the record and the plan | Read | Made in the plan; the record gains a correction entry, since a record is not rewritten |
| `CLAUDE.md`'s +2.32 ± 0.55pp is an earlier-jar figure | The state table places it on the pin `24598437de` | Holds. `Now` labels it and gives the pilot's +1.72 ± 0.53pp beside it |
| M13 is a cost warning and weak evidence about a refreshed loop | ADR-0135 and ADR-0139, decision 4 | Holds. The session's argument to the user is corrected |
| The design for `O-011`: engine, outcome and a qualified critic at equal box hours from common weights, two seeds a source, a refreshed second block on a win or a near miss | A recommendation | In `O-011`'s note beside Neon's, to be written with the user |

---

**[I] The close stands. I would run nothing more on `iter-405`, settle the design of `O-011` with the user, and move to v2.** [C] The deciding result is −0.27 ± 0.37pp, exactly as reported. [I] There is reasonable evidence for a small first-step benefit against the heuristic, no demonstrated second-step benefit, and substantial remaining benefit from searching at play. The evidence does **not** establish that a finishing step is better than a loop with refreshed values. I would keep the engine in the first-source comparison, initially test one application on a climbing v2 network against equal-time outcome training, and make a second, value-refreshed application conditional on that comparison.

Throughout, **[R]** means read from the repository or run artifacts, **[C]** independently recomputed, and **[I]** my interpretation or recommendation. Errors are one standard error unless specified.

## A. The round and its close

### 1. Numerical audit

[C] I streamed the individual workers’ game records, checked them against the merged records, index coverage, skips, scheduled decks, derived seeds and jar identities, and independently calculated the differences and errors. All requested figures reproduce.

| Comparison [C] | Base | Pairs | Δ pp | SE game | SE matchup | Δ with caps at ½ |
|---|---:|---:|---:|---:|---:|---:|
| Search lift on 405 | 01 | 4,998 | +1.72 | 0.53 | 0.53 | +1.82 |
| Search lift on T05 | 02 | 4,998 | +1.62 | 0.53 | 0.53 | +1.70 |
| R2 − T05 | 17 | 4,997 | −0.36 | 0.52 | 0.54 | −0.31 |
| | 18 | 4,998 | −0.18 | 0.52 | 0.49 | −0.24 |
| | **Pooled** | **9,995** | **−0.27** | **0.37** | **0.38** | **−0.28** |
| R2 − 405 | 17 | 4,998 | +0.54 | 0.61 | 0.65 | +0.64 |
| | 18 | 4,997 | −0.24 | 0.60 | 0.56 | −0.19 |
| | **Pooled** | **9,995** | **+0.15** | **0.43** | **0.43** | **+0.23** |
| T05 − 405 | 11 | 4,999 | +0.18 | 0.53 | 0.59 | +0.07 |
| | 12 | 4,998 | +2.08 | 0.54 | 0.58 | +2.05 |
| | 17 | 4,998 | +0.90 | 0.54 | 0.50 | +0.95 |
| | 18 | 4,998 | −0.06 | 0.53 | 0.55 | +0.05 |
| | Pilot | 9,997 | +1.13 | 0.38 | 0.40 | +1.06 |
| | New | 9,996 | +0.42 | 0.38 | 0.33 | +0.50 |
| | **All four** | **19,993** | **+0.78** | **0.27** | **0.24** | **+0.78** |

[C] Bases abbreviate `202705xx`. Matching was by base, bridged seat and game index. The clustered calculation aggregates centered differences over unordered matchups, retaining the same cluster across bases, with the finite-cluster correction. There were 195 evaluation matchups and 500 per generation.

[R/C] Wins score one, losses and caps zero, rules draws half. A crash, yield void or skip removes the pair. In the new strength arms, 405/T05/R2 had respectively 64/80/79 caps, 3/3/2 recorded crashes and 0/0/2 skips. Every recorded crash was a `StackOverflowError`. The alternative cap convention changes no conclusion.

**The skips have a much more specific explanation than network instability.** [C] Both R2 skips, both generation skips, the pilot generation skip and all six pilot strength skips across the three networks involved `dc-863109`, Witherbloom, the Balancer. The quarantined logs show Java heap exhaustion twice per skip. That deck appears in only 90 of each 5,000 scheduled strength games. R2’s two missing opponents’ results were both wins for T05 and 405. Restoring the two pairs could move R2−T05 from −0.27 to approximately −0.29pp at worst.

[I] Some play sequences evidently expose a heap problem. Investigate the deck and engine path if fixing reliability, without treating these two cases as evidence of R2 pathology.

[R] Separately, the server logs show one `assignCombatDamage: nothing to decide` model error and fallback apiece on R2-17, T05-17 and 405-18. The battery missed them. [I] These deserve counting under `O-009` and `O-008`. They cannot explain the result at this scale.

### 2. Execution and decision audit

| Stage | Finding |
|---|---|
| Registration | [C] The frozen prelaunch arm at `c1c7dcf` and the closed arm have identical seeds and all 14 rules. The intervening commit changed documentation only. |
| Teacher | [C] All 263 state-dict entries match T05 exactly. Serving configuration differs only in `alloc_fit`. The original and copied files have the registered hashes. |
| Threshold | [C] On 109,736 cached rows, weighted recall/share reproduce as 0.84650/0.33929 at the old threshold and 0.90108/0.42101 at 0.0128. T05 scores lower on 99.76% of rows. |
| Generation | [C] Correct base, one jar, 500 matchups disjoint from pilot generation and evaluation. Streaming the labels gives recall 0.90905 ± 0.00993, 109,565 searched of 225,128 windows, positive rate 0.03663. Lift t = 3.084. |
| Fit | [R/C] Correct searched runs and identical anchor-store contract. T 0.05, rate 1e−5, seed zero, 4,000 steps, 64/64/128 batch mix, 256,000 tilted draws, zero nonfinite steps. All nine checkpoints qualify. |
| Selection | [C] Recalculated G from the saved matchup sums. Best is 0.002748855 at 3,500, giving a lower band of 0.002411457. Step 2,000 misses narrowly at 0.002407363. Step 2,500 qualifies at 0.002500036 ± 0.000300331. |
| Shakedown | [C] Re-reading games and censuses gives four caps, zero crashes/skips, 1.6757% veto, +0.2204pp pass gap. All four stops clear. |
| Strength and close | [C] All six new arms have the intended identities. Recomputing the live lines reproduces `lines.json` exactly. All eight read records agree, all five triggered rules are resolved, and the strict dry-run packet matches the published file byte for byte. |

[R] The log orders generation, fit, shakedown and reads correctly, ending successfully after approximately 11 hours. The fitted network and rate were chosen using pilot evidence before this round. The threshold was chosen after examining pilot allocation scores, before round-two play.

[I] Those are defensible adaptations. The threshold maintains the intended allocation operating point. It does mean the lift comparison changes both network and threshold.

[R] The manual evidence fill, resolutions and checkpoint-list change occurred after the results. [I] I found no post-result change to a deciding line, selected checkpoint, game population or budget. The post-result code change warrants a narrower audit than the record gives it.

### 3. Strict close and tests

[R] At `scripts/arm_close_report.py:351`, scalar expectations retain exactly their former check. A list now demands equality of the **set** of observed hashes with the specified set.

[I] Existing scalar reads retain their protection. The new general facility permits any multi-checkpoint mixture someone declares, without independently establishing identical weights, matching hashes to particular bases, or requiring a legitimate reason to pool. That is a real weakening of the general identity guarantee.

[R/C] The actual pooled read is sound. `round2_lines()` separately proves the weights and serving configuration equivalent. However, `EVIDENCE_ARMS` contains only the pilot. Round two’s strict close does not independently reconstruct the stage-to-read binding as the pilot’s does. I checked that binding separately.

| Changed test [R] | Assessment [I] |
|---|---|
| `test_the_strict_close_pins_each_reads_identity` | Existing assertions retained. Adds excess-hash rejection and singleton-list acceptance. Missing a genuine two-file success case and an unequal-network rejection. |
| `test_the_second_rounds_arm_file_as_closed` | Replaces the original unfilled-file dry-run test. Loses its missing-evidence coverage. Resolution assertions would even accept an empty list. |
| `test_the_ordinary_close_reads_the_round_once_its_reads_are_filled_in` | Preserves the synthetic ordinary-close arithmetic and trigger test by stripping real identities and resolutions. It never tested strict evidence binding. |

[I] Restore the prelaunch fixture as the pilot did, require the five actual resolutions, and bind multi-file sides to a checked common model identity. No reason to reopen this result.

### 4. What the result establishes

**Second step.** [C] The 95% interval is −0.99 to +0.45pp. On the 9,994 games scored by all three networks, the second increment minus the first is −0.69 ± 0.61pp by game, ±0.57 by matchup. [I] Even the direct comparison does not firmly establish diminishing returns. The result weighs against another +1.13pp, permits a modest benefit, and permits meaningful harm. Line 5 is a sound decision to stop.

**First step.** [C] The independent replication’s approximate 95% interval is −0.32 to +1.16pp. The pooled interval is +0.25 to +1.30pp before selection and fit uncertainty. Removing base 12 leaves +0.34 ± 0.31pp.

[I] +0.4 to +0.8pp is a reasonable planning estimate, with considerable uncertainty outside it. The pilot selected the better dose. All four bases still evaluate one generated dataset and fitted checkpoint.

**Base variation.** [C] The four estimates have an observed SD of 0.96pp versus nominal errors near 0.53pp. The heterogeneity statistic is 9.72 on three degrees of freedom, nominal p = 0.021. Accounting for shared matchups with a joint clustered covariance gives 8.40, nominal p ≈ 0.038.

[I] Worth taking seriously, especially after selection and exploratory inspection. Four bases cannot establish a general error multiplier. Use multiple prespecified independent bases for consequential sub-point decisions, print them separately and repeat training independently. A single 5,000-pair base remains useful for screening large effects.

**Lift.** [C] The difference in lifts is −0.10 ± 0.75pp assuming independent generations. [I] Search remains useful on T05. Equality of the lifts, or the fraction of searchable improvement remaining, is unresolved.

### 5. Why ranking improved without a demonstrated strength gain

[C] I additionally evaluated the three stored networks on both development caches, using CPU FP32, their existing candidate sets and recorded search values. These are exploratory calculations, with slight numerical differences from the official BF16 evaluator.

| Stored tilted windows [C] | Pilot, 9,551 | Round two, 9,546 |
|---|---:|---:|
| Value correlation 405/T05 | 0.99925 | 0.99921 |
| Value correlation T05/R2 | 0.99899 | 0.99901 |
| G of first increment | +0.00348 | +0.00293 |
| G of second increment | +0.00291 | +0.00254 |
| Exact T 0.05 target changes top option where search fired | 72.2% | 70.7% |
| Corresponding fitted step changes top option there | 20.6% | 17.4% |

[I] Three implications matter.

- **A nearly fixed evaluator is credible.** The second fit also improves ranking on the *old* search values. It can keep learning a common preference without acquiring better judgment about winning. High state-value correlation alone cannot establish identical option margins.
- **Incomplete absorption is visible.** The fitted policies reproduce only a minority of the target’s top-choice changes on intervention windows. The hard eligibility limits excluded no R2 checkpoint. The best later checkpoint gains only another 0.00025 G. More useful capacity, coverage or optimization might help. A binding checkpoint limit looks unlikely.
- **G and play differ materially.** G measures leaf values within the eligible subset. Live search executes engine transitions, uses an intervention threshold and samples a different distribution. Its benefit may concentrate in rare situations the policy struggles to represent, or depend on fresh computation. Incorrect leaf rankings, adverse changes elsewhere and simple game noise remain plausible.

[I] Distinguishing these requires refreshed-value comparisons, independent generation/fit replication, or measured rollout outcomes on disagreements. A played shuffled-value control would address attribution. None is necessary on this plateau to choose the next design.

### 6. Corrections to the written record

| Recorded wording [R] | Correction [I] |
|---|---|
| Running record, “Lookahead still lifts the first step's network as much as it lifted `iter-405`” | Both lifts are positive. Their difference is unresolved. |
| Plan, “that movement did not win games.” | No net strength gain was detected at this size. |
| Plan, “the first step's size is put at about +0.4 to +0.8pp.” Similar in the record and `O-011`. | Identify these as two point estimates with different selection properties, not an uncertainty range. |
| Record, “which says a single base of 5,000 pairs is a weaker read of a checkpoint than its error suggests.” | The four-base spread raises that possibility. General undercoverage remains unproved. |
| Record, “The battery reports no anomaly on any of the ten analyses.” | Literally correct. Add the three server fallbacks and eight recorded strength crashes. |
| Record, “three tests that assumed an unfilled arm file read the closed one.” | Two round-two tests adapted to closure. The third extends an existing identity test. |
| `CLAUDE.md`, “`iter-405` with lookahead reads +2.32 ± 0.55pp over the network alone.” | Label that historical carry-on, earlier-jar result. The new priority-only, no-carry pilot measured +1.72 ± 0.53pp. |

[I] `O-089` is appropriately closed. `O-011` appropriately remains pending. The plan’s explicit limits already correct its stronger hypothetical claims about exhausted search and step zero.

## B. What comes next

### 7–8. Single step versus loop

[I] **A refreshed loop is the more canonical policy-iteration design. A single step is a perfectly legitimate truncated version.** With a fixed opponent, accurate evaluation of the current policy, adequate coverage and faithful improvement, policy iteration can compound because the next evaluation incorporates improvements made downstream. Approximate search, imperfect information, finite fitting and changing opponents remove that guarantee.

[I] Even with fixed Q, repeated exact tilting can add. On unchanged support, two applications give probabilities proportional to \(p_0\exp(2Q/T)\). They sharpen the same preference, potentially amplifying error. Actual policies also change visited states and continuations. A value refresh is what can supply genuinely improved downstream evaluation.

[I] A single application sacrifices that feedback and the chance to discover decisions unlocked by earlier improvements. It buys simpler attribution, fewer feedback instabilities and lower search expenditure. Frequency is a design variable. Value refresh and which policy supplies the intervening training are additional variables.

[R] M13 spent 1.20 versus 0.44 hours per iteration. Its control combined outcome learning, acted-pick distillation, allocation learning and value training. Its soft-value arm was never run. Search-off’s scheduled final checkpoint lost head to head at 0.4739 ± 0.0040. The retrospectively selected pre-spike checkpoint won at 0.5131 ± 0.0039. ADR-0135 and ADR-0139 acknowledge these limitations.

[I] M13 supplies a strong cost warning and weak evidence about this particular refreshed loop. At 2.7 times the iteration cost, search needs approximately 2.7 times the improvement per iteration locally to pay. Neither experiment measures that ratio during a climb. Following the better observed result is sensible for prioritizing tests, insufficient for choosing the architecture.

### 9. My proposed `O-011`

[I] Keep the agreed engine-first testing order. Start from common fresh v2 supervised-rung weights with a usable, commonly initialized leaf evaluator. Establish that the starting point is still improving. Use a single policy-improvement source per arm.

| Proposed comparison [I] | Design and estimated box hours |
|---|---|
| Engine | Two-roll priority lookahead, T 0.05, one searched generation and anchored fit. About 4–5 h including checkpoint evaluation and checks. |
| Outcome | Whole-decision, high-λ outcome training for the same 4–5 h, including generation. |
| Critic | Same budget when it clears the sketch’s pass-dip and option-ranking qualifications. Otherwise record it as ineligible. |
| Replication | Two independent generation/fit seeds per source, identical starting weights, fixed endpoint rules. Approximately 16–20 h for engine and outcome together. |
| Evaluation | Two fresh bases per endpoint against the same heuristic, shared unchanged reference. Five networks at 10,000 games each, about 10 h. Adding a qualified critic costs another 12–14 h including evaluation. |

[I] **Proposed decision line.** Prefer the engine if it improves over the starting checkpoint, beats equal-time outcome training in both repetitions, and the pooled paired advantage reaches t ≥ 2 with no material stability regression. Apply the converse to outcome training. Treat disagreement or a smaller separation as unresolved and provisionally use the simpler outcome source. Report fit-level spread separately. Two repetitions support a development decision, with limited evidence about recipe variance.

[I] If the engine wins or comes close enough that compounding would change the choice, extend both arms by another equal-time block. Refresh the engine’s evaluator between blocks, holding policy gradients off during evaluation training. Count that work in its budget. This directly tests the disputed design for roughly another 24–28 hours across two repetitions and endpoint reads.

[I] A single mid-climb step measures the local first application of that loop if initialized identically. It misses delayed benefits and instability. Moving search entirely to a finishing test would forfeit the opportunity to discover that it is the best early teacher. I would retain that opportunity.

### 10–11. Strengthening the step and ordering the work

[I] No further tuning on `iter-405` first. More rolls increase generation cost and cannot repair systematic value bias. More games may improve coverage. Longer fitting is cheap but the existing G curve gives little encouragement. Both doses add selection and evaluation costs without demonstrated separation. A value refresh on searched games is worth designing into the conditional second block, recognizing that those outcomes reflect searched behavior.

| Order [I] | Work | Box hours | Decision |
|---|---|---:|---|
| 1 | Discuss the engine design and write `O-011` | 0 | Fix the comparison, budget, eligibility and continuation rules. |
| 2 | `O-005` | 0 | One outcome contract across every learner and read. |
| 3 | `O-006`, `O-007`, `O-008`, `O-067`, `O-068` | 0 for design | Set event storage, legal masks, declines, stops, modal targets and side-effect-free payment checks. |
| 4 | `O-009` and agreed upstream merge before fork implementation | 0 for design | Define the fresh model, remove obsolete machinery and count failures properly. |
| 5 | Build and validate v2’s supervised starting rung | Unmeasured | Establish the common climbing checkpoint and usable evaluator. |
| 6 | Initial engine/outcome comparison | 26–30 | Choose a provisional source or justify the refreshed comparison. |

[I] Zero box hours here excludes engineering time. I would spend that engineering time on the v2 boundary now. The remaining research question worth paying for is **which training source makes the fresh network stronger fastest**, measured at equal cost while improvement is still available.