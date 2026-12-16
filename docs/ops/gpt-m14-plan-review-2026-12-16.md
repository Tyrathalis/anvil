# Astra's review of the M14 charter and plan (2026-12-16)

Brief: `data/runs/gpt-2026-12-16-m14-plan/brief.md`. The commit reviewed is `72dca99` ([ADR-0143](../decisions/ADR-0143-m14-charter.md) and [m14-plan.md](../design/m14-plan.md) as accepted that day). The review ran from 08:36 to 08:44 in a read-only sandbox. Neon reviewed the same commit on the same brief ([its review](neon-m14-plan-review-2026-12-16.md)). The report is below the rule, unedited. What the session proposes from both is [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md).

**Verdict as given:** proceed with the architecture and the first measurement, and amend the charter before Builds 1 and 2 start.

## The session's checks

| Claim | Check | Result |
|---|---|---|
| The big run warm-started from `shakedown-alloc/iter-019`, and its +9.46 ± 0.77pp is over a separate era reference | [ADR-0123](../decisions/ADR-0123-big-run-launch.md), lines 27 to 29; `data/training/big-run/loop_config.json` names that checkpoint | Holds. The plan's "a fresh network leaves the plateau" had no figure behind it and is corrected |
| The recipe of record plays 40% plain heuristic, 10% Monte Carlo and 50% self-play, not half and half | [recipe-of-record.md](../generated/recipe-of-record.md): `--heur-frac 0.5`, `--mc-frac 0.1` | Holds. Corrected in the plan |
| The scorer pilot trained on 15,360 scheduled games, and 19,200 in its third round; 11,520 were the new ones | [v2-scorer-pilot.md](../design/v2-scorer-pilot.md), "Data": the eight stores of 12-09 and 24 new ones | Holds for 11,520 being the new games only. 15,360 follows from eight more stores of 480; 19,200 was not recounted |
| The forkcheck's trace hashes are of heuristic seats, so they do not prove the old served path unchanged | [ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md), decision 6 and "the wrapper is not on a heuristic seat" | Holds. The plan's Build 1 claimed more than the proof gives |
| Contracts 3.2.10 names the event subscriber as the first fork commit, and the plan puts the undo first | [v2-contracts.md](../design/v2-contracts.md), 3.2.10 and the table of first commits | Holds |
| `O-098` puts the allocation fit, the refresh and the two-fit read drivers in Build 2, and the plan puts them in Build 5 | The registry's note on `O-098` | Holds |
| The four reference arms hold five games ended by the clock, which ADR-0141 makes void | `draw_clock` counted in the eight arm directories: 0, 2, 1 and 2; [ADR-0141](../decisions/ADR-0141-outcome-contract.md), decision 2 | Holds. The figures move by 0.02pp at most by Neon's recomputation, which was not repeated |
| A search copy resamples the other seats' hands and treats a revealed card as unknown | `AnvilRun.determinize` read in the fork at the pin | Holds. The comment says so in words |
| The mid-block hold would have stopped M13's second control at iteration 4 (−6.50 ± 2.22pp), which recovered | `scripts/inloop_reads.py --name m13-control2`: −6.50 ± 2.22 at 4, −2.00 ± 2.09 at 9, +1.00 ± 2.09 at 14 | Holds |
| The scorer pilot's head to head is t = −2.04, so "within a point" is a point estimate and not an equivalence | The pilot's close, 0.4925 ± 0.0037 on 9,998 games | Holds. The plan's sentence is reworded |
| M1's heuristic imitation curve read 85.48, 86.95, 87.46 and 86.85% non-pass agreement at 10, 25, 50 and 100 thousand games, and X rose ten points to 50 thousand | [ADR-0006](../decisions/ADR-0006-500k-default-on-stopping-rule.md) | Holds |
| Closing `O-073` left contracts 2.2.5's blind fallback for card naming with no owner | Contracts 2.2.5 and its table still name `O-073` | Holds. The work is restored as `O-110` |
| The `d6-run1` timings, the power table from subsampled reference games, and the cost table | Not checked | |

---

# Independent review — M14

**Verdict: proceed with the architecture and the first measurement. Amend the charter before Builds 1 and 2 start.** [I]

The principal risk is that M14 can satisfy its closing conditions without establishing that v2 learned from outcomes, or whether the engine is the better source during the climb. The first rung can also pass while concealing serious failures on individual decisions. These are repairable design problems. None calls for another pilot on `iter-405`.

I verified both checkout commits. I streamed the relevant game records and training monitors, and checked the historical registry at `3452e0a`. I left the earlier reviews under `docs/ops/` unread. [R]

**Evidence key:** [R] read directly · [C] recomputed or derived · [I] judgment or recommendation. Uncertainties below are one standard error unless stated otherwise.

## 1. Build order

**The proposed order is longer than necessary and contains dependencies in both directions.** [I]

| Dependency | Finding and required change |
|---|---|
| Shared interface | [R] The contracts describe records in prose. They supply no executable wire schema, callback catalogue, identity specification or shared fixtures. [I] Freeze these first, including nested actions, failed attempts, conditional picks, visibility and versioning. |
| Build 1 → Build 2 | [R] Build 1 closes on model-row seat permutations, task coverage, served-versus-withheld probes and exact event replay. These need Python serving, encoding and replay machinery. [I] Make these joint integration proofs. |
| Build 1 ordering | [R] Contracts §3.2.10 names the subscriber as the first fork commit. The plan puts events fourth and jar identification fifth. [I] Put jar/resource identification and the subscriber first, then measure event size immediately. |
| The teacher | [R] Contracts §2.7.1 says the stock AI answers many announcements with nothing and pays without callbacks. [I] A heuristic that produces legal labels in **v2's** decision space is a separate deliverable, needed even for round one. Prove reconstruction of bundled modes, targets, costs and mana choices before generating the corpus. |
| Undo and copies | [C] The final merged forkcheck has 461 clean copies, 36 divergent, two outcome mismatches and one game without a fork. [R] The M14 record additionally reports 11/500 possible mainline mutations, still unverified. [I] Require isolation under actual play before using copies for labels, payability, rollouts or search. A mark immediately restored tests less than a failed action undone. |
| Build 2 → Build 3 | [R] A served game and a whole-loop clone require a fitted network, while serving without a fit record is forbidden. [I] Use a small real imitation fit for integration. Finish the full trainer and clone proof before outcome training. |
| Build 3 → Build 5 | [R] Calibration sets both recipes' budget and refresh margins before the engine recipe exists. `O-098` assigns its fit, refresh and two-fit reads to Build 2, the plan to Build 5. [I] Split calibration into outcome and engine stages and assign one owner to each deliverable. |

[I] The shortest sound path is **schema → instrumented controller and teacher → imitation-capable scorer and reader → first strength read**. Develop the outcome trainer alongside that path. Move mixed-controller head-to-head support off the first-read path, but prove its feasibility early. Build the engine source in an isolated worktree while training runs, with integration and measurements at pauses.

[R] The merged forkcheck uses heuristic seats. It cannot prove old *served* bridge identity. ADR-0142 explicitly says the wrapper is absent from that check. [I] Add a one-worker served trace comparison, including observations and answers, at each relevant commit.

## 2. The first rung

**0.40 is defensible as a provisional disaster floor. It has no demonstrated relationship to subsequent learnability.** [I]

| Historical evidence | Result |
|---|---:|
| [R] M1 imitation, ADR-0009 | 46.8 ± 2.5% |
| [C] D5 imitation, `d5arm-d0`, 400 games | 45.50% |
| [R] D5 after the M3 rebase, ADR-0025, Ante-corrected | 44.52 ± 1.09% |
| [C] Scorer pilot round three, 4,999 scored games | 58.92 ± 0.70% |
| [C] Sampling error at 40%, 5,000 independent games | 0.69pp |

[R] The historical imitation networks left decisions to Forge. The scorer pilot learned distributions from a much stronger network through the old bridge. Neither establishes the attainable score of complete heuristic imitation. The 0.3967 precon reference is irrelevant to a plain-pool floor.

[C] At a true score of 40%, a single 5,000-game read passes roughly half the time. [I] Keep the floor, require fresh confirmation where the interval crosses it, and diagnose failures before prescribing more student data.

[C] The pilot's manifests contain **15,360 scheduled games in rounds one and two, 19,200 in round three**. The 11,520 were newly generated. [R] ADR-0006's matched-compute heuristic curve found nonpass agreement of 85.48/86.95/87.46/86.85% at 10/25/50/100 thousand games. X agreement rose ten points from 10K to 50K.

[I] Register nested budgets of **11,520 / 23,040 / 46,080**, matched optimizer steps, a common matchup holdout, and a stopping rule on meaningful gains in frequent and rare tasks. Price a small label-reliability and learnability probe first.

Coverage needs more than a record:

- [C] Forcing one untrained callback, `confirmTrigger`, to yes recovered **0.84 ± 0.26pp**. [R] The original student lost 20.5pp on the affected Light-Paws slice. A whole-game floor could miss that easily.
- [C] Round two's validation had only 32 real number choices and 32 block-count choices. [I] Require counts, nonzero gradients, above-prior discrimination, free-running sequence agreement, and targeted examples where traffic is inadequate.
- [R] First-instance agreement on student games actually rose by 0.67 and 0.55pp in the pilot. [C] Its third round gained only 0.54 ± 0.66pp. [I] Measure both directions of pass/action error, repeated refusals, payment completion, context loss, stopped opportunities and per-deck outcomes. Compare a student-data refit with equal additional teacher data if drift is the diagnosis.
- [I] Require a whole-game demonstration with zero unstamped or unenumerated decisions, and publish fault-free strength beside the bounded-fault read. Establish the value head's rollout ranking and calibration before the first outcome update.

## 3. Main-run lengths and reads

**Keep one continued run. Register 8, 16 and 24 additional productive loop hours, for checkpoints at 8, 24 and 48 hours.** [I] Leave a further extension to a new decision.

[C] The proposed 12/36/84 curve is a reasonable early-exit arrangement, but still defaults to the former 84-hour investment. Three independent runs at those endpoints cost 132 hours. Independent repetitions at a common budget measure training variance. Two fits starting from the same already-trained source-test checkpoint cannot measure variation in the initial imitation fit or the preceding climb.

### Evidence for timing

| Run | Observed progress |
|---|---|
| [C] `d6-run1`, initialized from D5 imitation | At 3.39 generation-plus-training hours, −0.25 ± 1.79pp. At 7.98 hours, +3.76 ± 2.08pp. At 9.76 hours, +3.76 ± 2.22pp, paired on the original small sample. |
| [C/R] `d6-run1` then `d6-run3` | 21.35 hours through the last accepted update. ADR-0019 reports +6.75 ± 2.31pp over imitation. |
| [R] M12 shakedown, ADR-0123 | +2.2pp in 30 hours, another recipe +0.85pp. |
| [C/R] Big run | Started from `shakedown-alloc/iter-019`. Its first 100 iterations consumed 166.91 loop hours. The first segment gained only +0.81 ± 1.20pp over that warm start on the chain's seeds. |

[I] These support an early look, a second around the historical imitation-to-RL improvement, and a longer optional confirmation. They supply no reliable v2 slope. Reprice at calibration and retain hours as the budget unit.

### What the reads resolve

[C] I subsampled the new pin's actual paired reference games, taking equal counts per seating.

| Games | Plain paired SE | Precon paired SE | Approximate plain effect for 80% power at t = 2 |
|---:|---:|---:|---:|
| 400 | 2.52pp | 2.64pp | 7.15pp |
| 1,000 | 1.63pp | 1.60pp | 4.63pp |
| 2,500 | 1.02pp | 0.97pp | 2.89pp |
| 5,000 | 0.72pp | 0.68pp | 2.04pp |

[C] The power estimates use 2.84 SE and exclude training variance. The actual pilot's closer relatives sometimes paired more tightly. A 5,000-game head-to-head subsample of the scorer pilot gave 0.51pp SE.

| Endpoint | Recommended primary question [I] |
|---|---|
| 8 hours | Has the network improved materially over **its own rung**? Use the 5,000 paired plain games. |
| 24 hours | Is it still improving? Pair against both the rung and hour 8. Add head to head against the earlier checkpoint if the scoreboards need resolving. |
| 48 hours | Has the gain persisted, and does it transfer? Read both references, precons and the closing head to head. |

[I] The proposed full reads are affordable. Keep them if desired, but reserve an untouched closing base. Repeated precon reads used to select the duration turn the guard into development data.

[C] `control2` iterations 63 and 64 differ by **2.06 ± 0.64pp**. Four versions of iteration 64 lost 2.06, 1.74, 0.34 and 2.28pp against 63. The five-weight average lost 0.76 ± 0.53pp. [I] Register the last accepted checkpoint for continuation and a trailing-five weight average as a separate stability read. Never choose between them after seeing strength.

## 4. Reconcile the source test with the blocks

The agreed thresholds can stay. The scheduling and accounting cannot. [I]

| Conflict or omission [R] | Replacement rule [I] |
|---|---|
| Source test lines 19–23, plan 92–101. Gate timing depends on software completion. A short run can close first. | Save complete immutable states at predetermined eligible checkpoints. Gate from hour 8, with hour 24 reserved for a retry. If implementation is late, run retrospectively from the saved state and declare whether a result can still change the live run. |
| Source lines 37–40, 46, 58. O1 is the actual continuation, O2 is a nominated clone. No rule handles a source block crossing a main-run boundary. | Register G and S at committed iterations, S normally O1. Preserve scheduled reads and pause at boundaries. Decide before launch which clone continues and whether an unfinished comparison requires separately authorized hours. |
| Source line 23. A non-pass requires a retry or plateau comparison. Plan 108 requires one gate. | Predeclare retry, plateau, and close-before-either dispositions. A valid non-pass buys no preference. At an early close, explicitly fund the remaining comparison or record the source question unanswered. |
| Plan 96. No trailing statistic, cadence, window or definition of flat. | At calibration register a practical gain margin and two consecutive trailing intervals. Call plateau only when the upper confidence bound on each gain falls below the margin. Report insufficient precision separately. |
| Plan 72, contracts §4.5. Only the same-salt proof closes Build 2. | Require identical deterministic continuation and independently salted generation, sampling and fitting. Include pending stragglers, optimizer, replay, schedules, guards, RNG and wall ledger. |
| Source lines 29–42, 66–68. An engine win changes weights or recipe without specifying the resumed trainer. | Register optimizer reset/transfer, replay eligibility, value and allocation requalification, guard baselines, schedules, and the next refresh after E2. Preserve a distinct outcome-only ladder. |
| Source lines 40, 78–81. Allocation is inside equal time but excluded from quoted totals. In-loop reads are excluded there and charged by the old loop. | Keep a productive training clock and a total box ledger. Charge all endpoint-producing work equally, including allocation bootstrap, refresh and audit. Exclude diagnostics symmetrically. Credit only continuation actually retained. |
| Source lines 50, 64–72. Shakedown failure, step zero and invalid guard have different treatments across stages. | Specify the disposition of either first fit failing in comparison, zero-variance contrasts, failed refresh and invalid guard. Validity precedes preference. Never select a surviving fit alone. |

[I] The allocation fit also has a circular dependency. A search-off checkpoint has no trained allocator or searched margins. Generate a registered ungated or uniformly sampled pilot first, obtain the required positives, fit the allocator and independently validate its population-weighted recall.

[C] Round two had 7,571 searched positives, but only 75 from the uniform floor. Its weighted recall error was 0.99pp. The contract's 900 raw positives alone cannot guarantee that precision.

## 5. Closing conditions and holds

[R] Plan lines 103–118 allow the following failures.

| Problem | Resolution [I] |
|---|---|
| Coverage can close below the floor while the second-round hold fires. | Separate coverage certification from permission to start outcome training. |
| A valid failed lift ends the gate without an endpoint comparison. The charter nevertheless promises a measured source answer. | Require an explicit source verdict of preferred, unresolved, or screened out. A screened-out gate leaves relative strength unmeasured. |
| Main-run close, a source-test hold at S, an engine preference and a throughput hold can coexist. | Give validity and safety holds priority, then source disposition, then the user's block-close decision. |
| “Level” has no equivalence margin. Plain, precon and direct play can disagree. | Name paired plain score against `iter-405` as primary. Use above at t ≥ 2, below at t ≤ −2, otherwise **unresolved at this budget**. Publish the other contrasts separately. Confirm a marginal or adaptively selected result on fresh seeds. |
| No clause asks whether v2 improved over its own start. | Require the rung-to-close difference, uncertainty, learning curve and cost even when the final reference verdict is below. |
| Mid-block t = −2 lacks cadence, pairing and repeat policy. | Use a fixed matched diagnostic panel and confirm a breach before a hold, unless a hard safety limit fires. Cover deterioration at the endpoint too. |
| Undo and throughput thresholds have no specified denominator or operating conditions. | Register voids per attempted undo and per game, and generation throughput on matched fleet, chunk, mix and caps before seeing the decisive measurements. |

[C] The proposed mid-block hold would have stopped `control2` at iteration 4, −6.50 ± 2.22pp. It recovered to −2.00 ± 2.09 at iteration 9 and +1.00 ± 2.09 at 14. Single looks are poor stopping instruments.

## 6. The nine decisions

| Decision | Evidence and judgment |
|---|---|
| 1. Fixed pool | [I] Keep. [R] ADR-0130's extended precon text raised the old score by 12.80 ± 0.72pp. Require the same extension and unknown-key accounting for v2. |
| 2. Known revealed cards | [I] Keep, with invalidation and copy semantics. [R] `AnvilRun.java:2761–2786` explicitly resamples revealed hand cards and shuffles every library. |
| 3. Sequential picks | [I] Keep. [C] Round-two ordering/set agreement was 84.94/77.18%. [R] The flags changed across fits. Require swap/reorder tests and whole-answer evaluation. |
| 4. Imitate naming | [I] Conditional. [R] `PlayerControllerAi.java:1985–2036` reads both libraries, but only some branches use opposing information. Measure dependence under hidden-state swaps. Require a blind fallback. |
| 5. No Duel Commander | [I] Keep. [R] ADR-0018 and ADR-0142 establish the research rules and the newly available separate format. |
| 6. Floor, λ, size, duration | [I] Keep the provisional floor, λ and size. Shorten the default budget. [R] The λ=.97 projection share is 0.86 ± 0.55. It is weak evidence for alignment. [C] The pilot's −0.69 ± 0.67pp implies an approximate 95% interval of −2.00 to +0.62pp. |
| 7. Package pins | [I] Keep through comparable measurements. [R] The 12-13 package proof covered heuristic games only. Recheck served determinism and throughput after updates. |
| 8. Rotate seeds | [I] Keep. Rotate the bank before first use and reserve separate calibration, development, source and final-confirmation bases. [R] ADR-0139 records extensive prior reuse. |
| 9. Three workers | [I] Keep the ceiling. Freeze interfaces first. [R] The 12-15 record documents a live shell chain broken by editing its script. Isolate running trees. |

## 7. Routing repairs

| Item | Missing work |
|---|---|
| `O-073`, closed | [R] Deciding to imitate naming leaves contracts §2.2.5's blind fallback outstanding. |
| `O-075`, closed, `O-018`, deferred | [I] Carry known-card persistence, loss of knowledge and information-consistent determinization into Builds 1 and 5. The learned belief model can wait. |
| `O-043`, closed | [I] Two source fits answer a local recipe question. They leave whole-run variance unmeasured. |
| `O-047`, closed | [I] Test generating-versus-training masks and whole-decision ratios after refusals. The direction formula alone cannot establish agreement. |
| `O-013`, `O-016`, `O-023` | [I] Explicitly deliver straggler carry-over before raising caps, replay-to-rollout fork points before the value bank, and corrected stack-aware anchor and averaging paths. |
| `O-078`, `O-082`, `O-098` | [R] Matchup errors already exist. [I] Deliver variance decomposition, actual callback-to-loss reconciliation, whole-batch gradient instrumentation and both clone proofs. |
| Contracts §§3–4 and source test | [I] Assign the server, featurizer, lossless tape replay, fault counters and worst-case bounds, harness dead-worker rows, value warm-up, fresh anchor and holdout banks, allocation bootstrap, search-copy isolation, and two-fit exact contrast driver explicitly. |

[I] I found no case for restoring the old `O-045` or `O-046` experiments. Preserve the full-visibility observation interface for the deferred critic.

## 8. Box-hour budget

These are planning proxies using historical prices. The records do not support a firm M14 total. [I]

| Build | Box hours | Basis |
|---|---:|---|
| 0 | 4.05 spent, plus merge and undo work | [R] Reference chain 14,563 seconds. Undo measurement unfinished. |
| 1 | 0.18 per heuristic forkcheck, plus unknown | [C] Final baseline timestamps. Served proofs, audit-scale corpus, undo overhead and event storage need measurement. |
| 2 | <1 for serving probe, remainder unknown | [R] `O-015`. [I] Price replay, clone and all-flags integration separately. |
| 3 | Roughly 30–35, plus calibration and anchors | [C/I] At 46,080 games, bare heuristic mirror worker time gives 5.4 hours at 24 slots. Three pilot-sized fits cost 19.2, references 4.05, first read about 1, historical rollout holdout 3.8. The mirror omitted observations. |
| 4 | 85–92 as drafted, about 56 recommended | [C] 84 or 48 loop hours, three two-hour reads, roughly 1.6–1.9 for a 5,000-game head to head. Excludes extra confirmation and any separately charged monitoring. |
| 5 | 4.3 early stop, 15 full gate, 50 comparison, 4 guard | [R] Source-test estimates. [C] Full gate plus comparison adds about 52 hours if 12.8 hours of outcome continuation are retained. A second gate adds up to 15. A one-round two-fit finish is roughly 26 gross before guard. |

[C/I] A full first-gate pass and comparison therefore suggest **about 140 remaining box hours with the shorter run, or 177 with the draft**, before unpriced engineering proofs, calibration, anchors, refresh refits, retries and guard. The draft's 85-hour lower figure applies only if endpoint reads are reduced or absorbed.

[I] Price those omissions before committing to generation. The 100-game event smoke should report compressed bytes, peak sequence length, memory, throughput and undo cost. The rollout bank is particularly consequential. [R] ADR-0124 measured about 500 labels per productive hour and documented anchor memorization.

## 9. Exact wording corrections

The following are proposed replacements for the plan and corresponding ADR-0143 clauses. [I] The accepted ADR should be amended through a new ADR under the project's convention.

| Existing sentence or clause [R] | Replacement |
|---|---|
| “A fresh network leaves the plateau; from its own start the big run gained +9.46 ± 0.77pp over its era reference.” | “The big run warm-started from `shakedown-alloc/iter-019`. Its promoted checkpoint gained 9.46 ± 0.77pp over a separate era reference. The gain of a fresh v2 network is unknown.” [C/R] |
| “A fresh scorer distilled from `iter-405` read −0.69 ± 0.67pp against its teacher and 0.4925 ± 0.0037 head to head.” | “The third-round scorer read −0.69 ± 0.67pp against the no-carry teacher through the heuristic and 0.4925 ± 0.0037 directly, t = −2.04. It passed the point-estimate line. Equivalence within a point remains unproved.” [C] |
| “One engine step gains a little at the plateau and a second under an unchanged value is not detected.” | “The selected first step gained 0.78 ± 0.27pp pooled and 0.42 ± 0.38pp on fresh bases. The second gained −0.27 ± 0.37pp with frozen head weights and no value refresh.” [C/R] |
| “Search off costs 0.44 box hours an iteration against 1.20 on the old loop.” | “Mean logged generation plus training was 0.437 hours search off and 1.179 for control2. Recorded loop budgets divided by completed iterations were 0.473 and 1.300 hours respectively.” [C] |
| “Every commit proves the old bridge's path unchanged by trace hashes … so … the references stand.” | “Each commit checks heuristic and served identity. The new references use the final jar, calibrated caps, registered serving configuration and ADR-0141 scoring.” [I] |
| “Its size is read from a learning curve at three budgets, starting from the scorer pilot's 11,520 games.” | “Start at 11,520 heuristic games as a provisional budget. The scorer pilot used 15,360 scheduled games initially and 19,200 in its passing round.” [C] |
| “The fit gives every task a fit record.” | “Each served task has verified nontrivial training examples, a measured learning signal, a held-out result and a fit record. Missing coverage receives targeted data before serving.” [I] |
| “Half of generation is against the heuristic and half is self-play, as the recipe of record has it.” | “v2 starts with 50% plain heuristic and 50% self-play. The recipe of record used 40% plain, 10% Monte Carlo and 50% self-play.” [R] |
| “The lengths … 12, 24 and 48 loop hours…” | “Register cumulative productive training budgets of 8, 24 and 48 hours, subject to calibration and user agreement. Games are forecasts. Each endpoint is the last accepted iteration completed inside its budget.” [I] |
| “A guard watches for an iteration that loses about 2pp to its batch order.” | “Monitor update instability and confirm strength deterioration against a registered baseline. The cause of M13's iteration-64 loss remains unresolved.” [C/R] |
| “The engine source is built on v2 beside the main run and never holds it up.” | “The engine source develops independently. Its live comparison reserves a main-run pause and named starting state. A retrospective comparison cannot redirect an already closed run.” [I] |
| “The source test's gate has run once, and whatever it bought has closed…” | “Every applicable gate, retry, comparison, finishing step and guard has a recorded disposition. The close distinguishes a measured preference from screening, unresolved evidence and suspension.” [I] |
| “v2 is above `iter-405` … level with it, or below it…” | “The primary paired plain comparison is above, unresolved or below `iter-405` at the registered bounds. Report separately the gain over imitation, transfer to precons, direct play, source verdict and total budget.” [I] |

**One final correction to the references.** [C] All four printed scores and both paired differences reproduce under the historical scoring convention. The raw games contain **five clock draws** across the four arms. ADR-0141 makes those void. The old figures remain historical facts, and the rotated bridge reads must establish the actual comparison under M14's rules.

**Recommendation:** retain all nine decisions with the qualifications above. [I] Give M14 three separately reported outcomes at close — completeness, learning from its own initial checkpoint, and evidence about the engine source. A negative result on any of them is legitimate. An unmeasured result must remain visibly unmeasured.