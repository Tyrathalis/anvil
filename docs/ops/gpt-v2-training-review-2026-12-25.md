# GPT review, 2026-12-25: v2's training side, before the first fit

**Doc status:** record · an independent review by GPT-6.3 Astra (`codex exec`, read-only sandbox, 12:32 to about 12:43) at Anvil `76de24d3`, with the launching session's check on top and the report unedited below the rule. An Opus instance reviewed the same code apart ([review](opus-v2-training-review-2026-12-25.md)). The brief and log are in `data/runs/gpt-2026-12-25-v2-training/`.

**Its verdict is to keep the games and hold the first fit until labels, tables and the experiment's registration are settled.** The launching session agrees.

| Finding | Checked here | What was done 12-25 |
|---|---|---|
| 1. A task is served after one example | Holds, by reading | The server plays by a held-out read (`--approved`) or says it does not (`--serve-all`) |
| 2. `name` holds choices of a face and no card named | Holds, recounted: 121, 158 and 286 asks, the 158 in 82 games | `name` is not approved until the blind teacher's labels exist (`O-227`) |
| 3. Tables, and their files' identity | Holds, by reading | The tables' tool was under way (`O-142`); a state now holds the files' digests |
| 4. The bound is not paired and takes a seat's game as one draw | Holds, by reading | A game is one draw. The paired bound is printed; making it the bar is the user's |
| 5. The prior is credited with sets it would not pick | Holds; the counterexample is a test | Fixed. Surprise in any order is printed; making it the bar is the user's |
| 6. 99% agreement says nothing of the rare answers | Holds | The read prints agreement where the prior is likely wrong |
| 7. "Level" between budgets is not defined | Holds | Each game's totals are kept for a paired comparison; the margin is the user's |
| 8. What 1,000 games resolve | Not recomputed | Nothing |
| 9. A partial store passes for a budget | Holds; the Opus review reproduced it | A run with a game missing is refused, and so is a held-out store the fit was trained on |
| 10. Clipped gradient rows; an average does not load | Holds, by reading; both have tests | Fixed |

---

# Verdict

**Keep the games. Hold the first real fit until the naming labels, input tables and experiment registration are settled.**

The trainer looks capable of answering a useful question about how well v2 imitates the heuristic on fresh games from the current pool. I found no reason to regenerate the corpus, no seed collision, and no fundamental error in the imitation gradient or its accumulation across parts of a batch.

The experiment as built has three more serious weaknesses.

- It can authorize the network to play a task that has failed its agreed bar.
- It can certify a task using examples of a different decision. Card naming is a concrete instance in the completed corpus.
- It cannot establish that the two larger budgets are equivalent, or reliably exclude a 3 percentage-point loss on every task, from the proposed comparisons alone.

The distinction matters. A successful imitation fit, a justified decision to serve a task, and a measurement of playing strength are three different results.

## Findings

### 1. The checkpoint's permission to play a task bypasses the agreed bar

**Fix before the first fit.**

**Code.** `anvil/v2/train.py:103,505–527`, `serve.py:227–231,322–332`, `taskread.py:190–201`, `scripts/v2_fit_read.py:35–52`. Compare `docs/design/v2-first-rung.md:73–85`.

`fit_min` defaults to **one**. The trainer increments a task's count each time an example is drawn and sets `served` from that count. The server trusts that flag. The held-out read computes its own verdict separately. I found no step connecting the two.

**Computed from the pilot checkpoint and its saved read.**

| Task | Training draws | Checkpoint permits serving | Held-out verdict |
|---|---:|---|---|
| `free_cast` | 5 | Yes | Absent |
| `vote` | 7 | Yes | Not learned |
| `name` | 13 | Yes | Not learned |
| `ability_set` | 58 | Yes | Not copied |
| `priority` | — | Yes | Not learned |

All 34 observed policy tasks were enabled. Among the 33 tasks reported by the held-out read, one was learned and one copied. Serving everything was useful for the pilot's plumbing test. The same behavior is unsuitable for the real certification.

Raising `fit_min` to 1,000 would still count repeat visits. A task with 300 distinct examples can cross that threshold on the fourth pass. It also wouldn't enforce the held-out floor, the learning test, the gradient condition or the joint decision for mode, target, cost and payment.

There is a related implementation gap. `tests/test_v2_net.py:374–386` checks gradients into shared modules on a fixture. `train.py:488–503` reports gradients by parameter family. Neither demonstrates that each new version-7 input receives a gradient on the fitted network for the task being certified.

**Consequence.** A checkpoint can appear properly fitted and play an entirely different set of tasks from those the report approved. Conversely, merely disabling a task causes an `unfit` fault. That is not an intentional handover to the heuristic and can invalidate the paired comparison.

**Smallest fix.** Separate training exposure from permission to serve. Produce a checkpoint-specific approval record combining distinct training examples actually consumed, held-out counts, the task verdict, the input-gradient check and any paired exception. Enforce cast grouping there. Give the early smoke test an explicitly named override, and implement the deliberate heuristic handover needed for the comparison.

### 2. The `name` examples are teaching a different decision from unrestricted card naming

**Fix before the first fit.**

**Code and design.** `anvil/v2/contract/callbacks.yaml:50–51,96–97`, `store.py:299–312`, `sources.py:88–91`, `docs/design/v2-interface.md:94–102`, `docs/decisions/ADR-0145…md:16–26`.

**Computed from all 4,608 held-out games and all 500 pilot generation games.**

| Decision | Held-out | Pilot | Eligible stock labels |
|---|---:|---:|---|
| Choose a card name from 1,756 names | 121 | 11 | None |
| Choose a face from three candidates | 158 | 14 | Yes |
| Choose the only available face | 286 | 41 | None |

Every unrestricted naming answer carried `reads_hidden`. The reader correctly excludes it. Both callbacks nevertheless belong to the same `name` task.

The 158 eligible held-out examples came from **82 games and one acting deck**. The `name` task therefore clears the numerical held-out floor without a single unrestricted naming label.

The accepted design calls for a blind teacher for this exact reason. I found the exclusion of stock answers, but no replacement of them by blind-teacher labels in the training path.

**Consequence.** More games containing unrestricted naming cards will produce more excluded answers. The network can eventually pass `name` on face selection alone and be asked to choose from thousands of cards in play.

**Smallest fix.** Derive the blind teacher's answer from the existing seat-view observation and candidates, run the stipulated hidden-card swap test, and count and read unrestricted naming separately from face selection. Preserve the original records. This should be a derived label, never the excluded stock answer.

### 3. The current default text tables still fail the user's prerequisite

**Fix before the first fit.**

**Code.** `anvil/v2/encode.py:90–92,273–300`, `stream.py:53–78`, `train.py:255–266`, `net.py:100–108,163–179`. The later ruling is in `docs/design/m14-running-record.md:1125`.

I encoded every eligible position in **12 randomly selected held-out games**, using the current default stems.

| Leaf | Outside table | Share |
|---|---:|---:|
| Card names | 39,859 | 3.97% |
| Ability keys | 7,703 | 7.16% |

These are repeated leaf occurrences, not distinct missing names. The encoder substitutes hashed symbols. The streaming worker does not return the encoder's coverage counters with its examples.

I also saw the table-extension work in progress in `scripts/extend_v2_tables.py`. Its separate `check` command is the right direction.

There is a second issue. Frozen text tensors are deliberately absent from the checkpoint. The corpus reference hashes the row mappings, while `V2Net.from_config` reloads the tensor files by stem and checks their counts. Replacing embeddings with different values of the same shape can change a read of an existing checkpoint without changing the checkpoint itself.

**Consequence.** A wrong pair of stems can give a perfectly plausible fit. A later table change can also make the same checkpoint mean something different.

**Smallest fix.** Require the full coverage check on the final stems, pass those stems explicitly to every budget, and record and verify the embedding-file digests alongside the mapping digests on training, resume, evaluation and serving. Keep the stems immutable for the experiment.

### 4. The task decision uses the wrong uncertainty for comparing the network with its prior

**Fix before the first fit**, so the instrument is fixed before seeing the results.

**Code.** `anvil/v2/taskread.py:93–142,190–201,215–232,240–272`; `tests/test_v2_stream.py:293–305`.

There are three separate issues.

**The comparison is paired, but the verdict isn't.** The code computes `lead_low`, the lower bound on network agreement minus prior agreement on the same examples. The verdict instead compares the network's own lower bound with the prior's point estimate. These can disagree in either direction.

The pilot already supplies examples. For `attack_defender`, network agreement was 68.4%, its lower bound 59.3%, and the prior 50%. That particular agreement test passes. The paired lower bound on the lead was **−0.85pp**. Conversely, on `attack`, the paired lower bound was positive while the separate agreement test failed. Both still failed the surprise condition.

**The independent unit is too small.** `_batches` assigns separate groups to the two seats of one game. They share the board, events, matchup and length. Clustering by seat-game is an improvement over treating positions independently, but it can still misstate the uncertainty.

**The prior uses the evaluation answers.** This is deliberate and documented. Its fitted likelihood makes it a demanding in-sample comparator. It does not follow that its greedy agreement is a conservative estimate of out-of-sample agreement, or that uncertainty in the fitted prior can be ignored. This matters most with few games and near ties between answer kinds.

**Computed from the held-out frames.** These are eligible examples before encoder refusals.

| Task | Examples | Distinct games | Most in one game | Acting decks |
|---|---:|---:|---:|---:|
| `ability_set` | 805 | 173 | 75 | 37 |
| `replacement` | 892 | 225 | 94 | 62 |
| `binary` | 786 | 240 | 17 | 11 |
| `name` | 158 | 82 | 7 | 1 |
| `pile` | 103 | 95 | 2 | 7 |
| `vote` | 74 | 29 | 10 | 27 |
| `free_cast` | 34 | 17 | 5 | 2 |

For a concrete check, I recomputed the variation in the fitted prior's agreement contributions for `vote`. Its standard error was 1.74pp treating positions independently, 2.13pp clustering by seat-game and **3.04pp clustering by game**. For `attack` the corresponding figures were 0.21, 0.35 and 0.39pp. These are illustrative prior errors, not estimates of the future network's error.

The count floor alone is particularly misleading for `ability_set`. Under perfect within-game correlation, its unequal game sizes give an effective count of only about 29, calculated as \((\sum n_g)^2/\sum n_g^2\).

**Consequence.** The existing report can approve or reject tasks on differences smaller than the uncertainty warrants. The smaller budget can also appear worse merely because its gains occur on the same examples the prior already gets right.

**Smallest fix.** Retain per-game paired totals, with both seats together. Print and use the paired agreement lead with a game-clustered interval. Report uncertainty on the surprise comparison too. Preserve the agreed in-sample prior for continuity, and include a game-fold cross-fitted or game-bootstrap-refitted sensitivity read. Report distinct games and deck concentration beside the existing floors.

`vote` and `free_cast` already need additional held-out coverage. Keep targeted training and targeted evaluation games disjoint and report targeted results separately from natural pool frequency.

### 5. Set agreement and set surprise measure different things, and the prior has a real decoding error

**Fix before the first fit** for the prior calculation. **Note** for the existing loss convention.

**Code.** `sources.py:176–184`, `batch.py:108–121`, `taskread.py:73–90,132–166`, `decode.py:141–148`, `tests/test_v2_stream.py:230–250`.

The teacher's unordered set is sorted into one sequence. The likelihood scores that particular sequence. Greedy agreement accepts any ordering of the set. This distinction is material.

For a uniform chooser of two distinct cards from four, the recorded sequence has probability \(1/12\), while the correct set has probability \(1/6\). The existing test explicitly expects those different answers. There were 20,587 multi-pick attack examples alone in the held-out scan.

The prior's claimed whole-answer agreement has an additional error. It gives credit for choosing any remaining correct member, but computes the next menu along the teacher's sequence.

**Reproduced with the actual `Prior.read` and `kinds` functions.** Suppose the target is `{A,B}`, the recorded order is A then B, and the three candidate kinds have weights A = 0.1, B = 0.6, C = 0.3. The prior greedily chooses B then C. Its true agreement is zero. The implementation returns **1.0** because it continues as though A was taken first.

There were 124 held-out multi-pick target answers spanning multiple candidate kinds. I did not establish how many actually change the fitted prior's result.

**Consequence.** The prior can receive credit for an answer it would never give. Separately, the half-surprise condition can reject a network that chooses the right set in another order.

**Smallest fix.** Evaluate the greedy prior on its own prefix, including proper treatment of ties. Add the counterexample to the tests. Keep the existing training objective for the first fit, but label the metric *canonical-sequence surprise*, and report the set-order discrepancy beside it.

### 6. The 99% exception can certify a majority answer without measuring the minority

**Fix before the first fit** in the report and interpretation. The agreed numerical threshold can stand.

**Code and design.** `taskread.py:172–201,215–222`, `docs/design/v2-first-rung.md:75–83`.

The copied verdict uses two point estimates. At 100 examples a network may miss the one unusual answer and pass. Even 100 successes out of 100 independent trials have a two-sided exact 95% lower bound of only **96.38%**. Within-game dependence can weaken the evidence further. The current normal interval returns exactly 100% when every observation agrees.

The distinction is visible in the data. `play_or_draw` has 4,608 examples across 4,608 games and a perfect prior. Calling it copied is well supported. `free_cast` has a 97.06% prior on 34 examples from 17 games. It is one answer away from a perfect prior and currently fails the count floor.

Priority deserves a companion read even though it is below the copied threshold. Of 1,749,562 eligible priority examples, **1,507,196 were passes**, or 86.15%. The pilot's saved priority agreement was 89.81% against 88.49% for its prior. Its greedy network won 3 of 96 games.

**Consequence.** High overall agreement can conceal failure to initiate plays, or failure on the few situations where the teacher departs from its usual response.

**Smallest fix.** Keep `copied` as the agreed descriptive category. Print minority counts and performance, an interval suitable for near-perfect agreement, and priority's pass/play confusion matrix with exact play agreement conditional on a teacher play. Never count copied as evidence of discrimination.

### 7. Matched steps answer a useful budget question, but “level” has no operational definition

**Fix before the first fit.**

**Design and code.** `docs/design/v2-first-rung.md:60–69`, `stream.py:122–172,183–201`, `taskread.py:204–212,263–272`, `variance.py:33–49,284–297`.

The full held-out count gives approximately 512 eligible decisions per game. At that rate the large corpus holds about 23.58 million decisions, or roughly 92,100 steps at batch 256.

| Training games | Estimated distinct decisions | Passes at that step count |
|---|---:|---:|
| 11,520 | 5.89 million | 4 |
| 23,040 | 11.79 million | 2 |
| 46,080 | 23.58 million | 1 |

This compares **more distinct data against more revisits at matched optimizer work**. That is a defensible experiment. It does not establish the best result each budget can achieve with its own training duration.

The design names one seed and says the precon corpus is halved if the two larger fits read level. I found no registered equivalence margin, primary aggregate, treatment of rare-task disagreement, or uncertainty on the difference between budgets. The saved task report discards the game-level data needed to compute that paired difference.

For a paired per-game difference with standard deviation \(s_D\), 4,608 games give a 95% half-width of \(1.96s_D/\sqrt{4608}\). For illustration, standard deviations of 0.1, 0.25 and 0.5 give **0.29, 0.72 and 1.44pp** respectively for a game-level agreement difference. The actual variance must come from scored predictions, using the appropriate ratio-of-totals calculation for position-weighted metrics.

None of these errors includes training-seed variation. One fit per budget cannot estimate it. The code in `variance.py` correctly acknowledges this limitation.

**Smallest fix.** Register the exact optimizer steps, batch, constants, initialization, shuffle salt, checkpoint selection, primary metric, practical equivalence margin and rare-task safeguards. Save paired game-level sufficient statistics. Require the uncertainty interval to fit inside the equivalence margin before calling the budgets level. Confirm a marginal decision with another independent fit seed, or explicitly make the cheaper choice a cost decision under uncertainty.

There is an additional extrapolation here. A plateau on this deck pool does not establish the same plateau on precons, whose task frequencies and examples per game differ.

### 8. The two 1,000-game reads have different resolving power

**Fix before the first fit** for registration of the task comparison. **Note** for the early smoke test.

**Design and code.** `docs/design/v2-first-rung.md:67,83–89`, `docs/design/m14-plan.md:102–105`, `reads.py:193–216,316–412`.

The first 1,000 games are explicitly a broken-path check. They are adequate for that purpose.

| Read | Standard error | Approximate 95% half-width |
|---|---:|---:|
| 1,000 games at 50% | 1.58pp | 3.10pp |
| 1,000 games at 40% | 1.55pp | 3.04pp |
| 5,000 games at 40% | 0.69pp | 1.36pp |

These are independent-game binomial approximations. As a check on scale, four consecutive 1,000-game scored subsets of the held-out stock games gave empirical standard errors of 1.58pp each, to rounding.

The separate **1,000 paired games per uncertain task** depend on how often the two sides get different results. With binary scores, disagreement share \(q\) and mean difference \(\Delta\),

\[
SE(\widehat\Delta)\simeq\sqrt{\frac{q-\Delta^2}{1000}}.
\]

For general scores, use the observed variance of paired score differences.

| Pairs with different outcomes | 95% half-width near zero | Approximate difference detectable with 80% power |
|---:|---:|---:|
| 10% | 1.96pp | 2.80pp |
| 25% | 3.10pp | 4.43pp |
| 50% | 4.38pp | 6.26pp |

The pilot's greedy and sampled runs have 96 matching seeds and ordered deck pairs. I recomputed eight discordant outcomes, a sampled-minus-greedy difference of +4.17pp and an SE of 2.93pp. That illustrates the value of pairing, although those two policies do not calibrate the disagreement rate for a future task ablation.

The proposed point rule serves unless the observed loss exceeds 3pp. If the true loss is 4pp and disagreement is 25%, its approximate probability of nevertheless serving is **26%**.

There is a more fundamental limitation for rare tasks. `pile` occurred in 95 of 4,608 held-out games. At that exposure rate about 21 of 1,000 games would encounter it in either seat. Even losing every one of those games would cost only about 2.1pp. Such a test can protect aggregate playing strength while missing a completely broken task.

**Smallest fix.** Keep the early smoke test. For each paired exception report discordance, exposure, the ordinary and adverse-restated differences, and an interval against −3pp. Distinguish a default-to-serve decision from demonstrated non-inferiority. Use targeted, prospectively selected matchups where a rare capability itself needs checking. Keep the later 5,000-game floor and its already planned fresh-seed repeat near the boundary.

### 9. A partial or differently filtered corpus can look like the intended budget

**Fix before the first fit.**

**Code.** `store.py:146–168`, `stream.py:90–101,134–141`, `train.py:165–217,247–266`, `scripts/v2_train.py:98–137`, `scripts/v2_corpus_count.py:42–72`, `scripts/v2_fit_read.py:35–52`.

`Stream` sorts the available index rows and slices the first N. It does not require N rows, unique consecutive game numbers, or a completed run.

At my last check the live training index contained 1,351 games, with game numbers reaching 1,395. This is normal during generation. It demonstrates why the available first N rows and the intended first N game numbers need to be distinguished.

Other ways the denominator can diverge include:

- The separate corpus counter reads the whole store and uses the in-memory path. An over-limit position there drops its seat-game, whereas streaming imitation drops that position alone.
- The held-out driver reports refused games but omits the stream's `skipped` counters from its saved report.
- The training driver reports refusals after fitting and can already have committed the checkpoint.
- The stream's consumed-game and exclusion counters are process-local across resume. The checkpoint preserves the draw position, but these counters do not constitute a cumulative coverage census.
- The fit reader accepts any store supplied to it, including the training store.

**Consequence.** A short, repeated, selectively filtered or accidentally overlapping dataset can yield an ordinary-looking result. The nominal training count need not be the count behind the fit.

**Smallest fix.** Before training, validate and freeze the exact prefix manifest, seed and pairing identities, completed counts and uniqueness. Count accepted examples by task through the actual imitation filter. Save cumulative consumption and exclusions, require a common held-out manifest across budgets, and refuse train/evaluation overlap.

### 10. Two secondary implementation defects

**Fix later.** Neither appears to require delaying a first fit with the pilot's batch configuration.

- **Gradient diagnostics can be clipped before reporting.** `train.py:453–478,488–503` initially assigns the same gradient tensor to the total and per-term accumulators. Where one contribution reaches a parameter, the in-place clip can change the saved per-term gradient as well. The intended diagnostic is pre-clip. I found every one of the pilot's 900 logged step norms exceeded its clipping threshold, so tests should exercise actual clipping. Compute diagnostic rows before clipping or give their accumulator independent storage. This affects the diagnostic, not the gradient applied by the optimizer.
- **A normal weight average cannot pass the standard network loader.** `average.py:42,146–148` writes an average without `opt.pt`, while `train.py:612–648` requires it even through `load_net`. The average test manually reconstructs the network in `tests/test_avg_ckpts.py:147–150`. Give the inference loader a validated average-specific manifest path and test it through the real loader. Keep training resumes strict.

## What the labels and split actually measure

### The replay rule is substantially right

**Note.** I would retain the current `NO_PLAY` rule.

`store.py:194–196,234–236,285–347,362–366`, `sources.py:88–91,153–184` and `train.py:114–119,172–206` together give the following selection.

| Recorded situation | Imitation label |
|---|---|
| Applied stock answer that stood, with a genuine choice and observation | Yes |
| Forced answer, skipped priority, fault, handover, coverage or model answer | No |
| Undo, rollback, applicable redo, dropped attempt or open action | No |
| Answerless row, hidden-reading answer or truncated menu | No |
| Failed replay, initial priority choice, otherwise eligible | Yes, except `NO_PLAY` |
| Failed replay, asks inside that play | No |
| Position over an encoding limit | No, position alone in streaming imitation |
| Eligible decision in a game without an outcome | Policy yes, value no |

The last distinction is intentional in the code. An unscored game can still teach a valid earlier choice.

**Computed across all held-out frames.** There were 348,396 successful replay marks and 6,269 failed marks, a replay rate of **98.23%**. Among the failures, 1,947 began at priority. Of those, 296 were `illegal`, 227 `not_played` and 335 `unlisted`. The other 1,089 qualified for the priority-pick exception before other exclusions.

The exception matters much more locally than its global rate suggests.

| Ability | Kept priority uses | Of those, restored by the exception |
|---|---:|---:|
| Pyrokinesis, two ability keys combined | 601 | 414 |
| Dargo, the Shipwrecker, one key | 59 | 59 |
| Chthonian Nightmare, one key | 32 | 32 |
| Lazotep Quarry, one key | 34 | 19 |

For the Quarry key, 229 further uses were excluded as illegal. I found no key with discarded `NO_PLAY` choices, retained appearances in eligible menus, and zero retained positive choices in this scan.

The writer also explains why an unlisted option can appear in a recorded menu. `../forge-b1c/forge-ai/src/main/java/forge/ai/anvil/V2Recorder.java:167–203,269–279` can append the heuristic's otherwise unavailable choice to describe it. Giving that artificial menu a training label would teach a choice the server cannot offer.

The remaining selection bias is real. The model can learn to initiate Dargo or Chthonian Nightmare while receiving little direct supervision on completing those particular plays. Held-out imitation excludes the same difficult interiors. Report attempted and successfully completed casts by affected ability, with undo, rollback and refusal rates, when playing the network.

### The seeds are independent by construction for these runs. The decks and matchups are shared.

**Note.** `scripts/v2_label_games.sh:26–38`, `anvil/bridge/harness/seeds.py:21–24`, `pairs.py:22–32`.

I compared every held-out seed and the complete scheduled training seed sequence, plus the generated training indexes available during this review. The bases differ by 1,000, but the sequence is SplitMix64, not consecutive integers. **There are zero shared game seeds.**

I also compared both `pairs.txt` schedules.

| Training prefix | Held-out decks also in training | Held-out games with same ordered pairing | Same pairing in either order |
|---|---:|---:|---:|
| 11,520 | 113/113 | 2,715 | 3,823 |
| 23,040 | 113/113 | 3,794 | 4,485 |
| 46,080 | 113/113 | 4,482 | 4,604 |

The held-out schedule itself contains 3,323 distinct unordered matchups. Deck exposure is near-uniform, from 78 to 83 appearances per deck in the held-out games.

This is a good split for fresh deals, trajectories and teacher decisions from the same population. It gives almost no evidence about unseen matchups at the largest budget, and none about unseen decks. Moreover, the larger budgets gain matchup familiarity as well as more positions. A useful additional read is the paired change on matchups already present at 11,520 versus those first encountered later. The held-out precon read remains necessary.

## What I checked and found sound

**The imitation loss.** `sources.py:199–230,289–294,382–388` implements the contract's detached-direction surrogate. For each open candidate the policy gradient with respect to its score is

\[
\frac{\pi_j-\mathbf{1}[j=\text{teacher}]}{C}.
\]

That is the cross-entropy gradient under the registered constant. The scalar surrogate itself is unsuitable as a likelihood statistic, and the trainer correctly logs a separately computed negative log likelihood.

The value loss is one binary cross-entropy per eligible scored position, divided by its own constant. Its default gradient also trains the trunk. That makes this a joint policy-and-value fit, as designed.

**The weighting.** There is no task balancing, game balancing or division by answer length. A long game contributes more positions, and a multi-pick answer contributes more policy terms. This matches `docs/design/v2-contracts.md:214–226`.

My independent held-out scan found approximately **2,357,855 eligible examples** before encoder refusals. Priority accounts for 74.2% and priority passes alone for 63.9%. In the 256-game production-reader sample, the longest 26 games contributed 22.4% of examples. The 2,930 attack answers generated 6,005 decoder steps, whereas 94,360 priority answers generated 94,360 steps.

This is an important limitation of pooled training loss as a health indicator. It is consistent with the specified objective. I would retain the objective and monitor rare tasks separately.

**Forced decisions and batching.** The 256-game sample contained 189,323 asks, including 61,892 forced answers. The production reader selected 127,333 imitation examples, exactly matching my independent count for those games, including the per-task counts. Of 134,361 decoder steps, 1,386 had only one open candidate. Those steps have zero policy gradient, though they dilute the logged per-pick surprise. I found no selected example without a branching step.

`train.py:346–360,443–480` adds the parts' gradients using fixed recipe divisors, then clips and steps once. `tests/test_v2_train.py:62–74` checks multiple cuts. The pilot used 256 positions with divisors of 64, so its gradients before clipping are four times the corresponding per-position mean scale. This is a recipe choice. Keep that scale fixed across budgets.

**The stream and game scoring.** The deterministic pass ordering, nested prefixes on a complete store, worker-independent ordering and saved draw position agree with the design and the relevant tests in `tests/test_v2_stream.py:68–176`. The outcome reader and paired join in `reads.py` correctly use the central outcome contract, ordered deck identities, seed and seat, with adverse restatement of lost games. My recomputation of the held-out game rows yielded 4,569 wins, 25 scoring caps and 14 voids. The paired pilot comparison joined all 96 games.

## What the earlier reviews already had

I opened `docs/ops/` after recording the independent findings. The [December 24 review](docs/ops/opus-v7e-results-review-2026-12-24.md) already identified the selective loss of positive play labels, including Chthonian Nightmare, Pyrokinesis and Dargo, and the served-only `chooseNewTargetsFor` gap. The current priority-pick exception addresses the former. The [December 23 GPT review](docs/ops/gpt-v6-frozen-review-2026-12-23.md) already distinguished face selection from unrestricted naming, called for the blind teacher, and identified procedural labels, forced decisions and teacher/served mismatches. The [December 17 Build 2 review](docs/ops/opus-v2-build2-review-2026-12-17.md) had already broken the earlier checkpoint, server and encoder checks, with fixes recorded there. I did not find an earlier review resolving the current permission path, fitted-prior comparison, set-prior counterexample, budget equivalence or paired-task power questions.

## Scope and limits of this review

I streamed the 4,608 held-out frames one game at a time for the raw census, used a reproducible random sample of 256 for the production seat and decision readers, and encoded 5,771 eligible positions from 12 of those games. I inspected the pilot's 500 generation games for naming, its saved checkpoint metadata and read, all 900 step logs, and both 96-game playing runs. I checked the complete planned schedules and the available live training indexes.

I did not encode the entire corpus, evaluate a network, run the test suite, replay games, start training, use the GPU, write files or launch subagents. The final training corpus, final extended embedding tables, actual budget differences, fitted-network error correlations, and task-ablation disagreement rates remain unmeasured. The power figures above identify what the proposed experiment can resolve under stated assumptions.

**The first fit is worth doing. The strongest protection against wasting it is to settle what constitutes a label, what earns permission to play, and what counts as a budget plateau before the first real scores are available.**
