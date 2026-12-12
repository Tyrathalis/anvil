# GPT review of the scorer pilot's result, 2026-12-12

**Doc status:** record · an independent review by GPT-6.3 Astra, run through the Codex CLI in a read-only sandbox (08:42 to 08:57, rc 0; brief and log in `data/runs/gpt-2026-12-12-pilot/`). The launching session's check of each finding is the table below; the report follows the rule unedited. A [Neon review](neon-pilot-review-2026-12-12.md) ran on the same brief at the same time.

## The launching session's check

| # | Finding | Check | Result |
|---|---|---|---|
| 1 | The student was served `confirmTrigger` and never trained on it: `TASK_OF_METHOD` in `anvil/training/dataset.py` lists `playTrigger` alone. | Read the map, the engine's two callbacks and the serving featurizer. | **Confirmed.** The defect is in the pilot's data path as this session built it. |
| 1 | The 96k checkpoint declines 1,075 of 5,702 confirmations in its read; the teacher declines none. | Recounted from every arm's census. | **Confirmed**: 239 of 5,631 at 24k, 123 of 5,533 at 48k, 1,075 of 5,709 at 96k, 0 of 5,616 and 0 of 5,529 for `iter-405` with and without the carry. The totals differ from Astra's by a few games' worth, which it took from scored games only. |
| 1 | Held-out agreement on the 545 missing confirmations reads 93.0%, 94.5% and 74.5%. | Not recomputed. | Not checked; the census count in play shows the same collapse. |
| 2 | Light-Paws: 96k reads −20.51 ± 4.17pp against the no-carry teacher on 195 games and −1.71 ± 0.69pp elsewhere; 96k minus 48k is −15.90 ± 3.64pp and +0.85 ± 0.68pp. | Recomputed from the arms' game files, the commander read from the deck files. | **Confirmed to the digit** (net −40 and −82 games; −31 and +41). The split was found after looking, as Astra says. |
| 2 | Among the 2,964 pairs where neither side was asked a confirmation the student reads −2.40 ± 0.86pp. | Recomputed. | **Confirmed.** |
| 3 | First-divergence table: priority choices are 3,927 of 4,997 first differences and −95 of the −122 net games. | Not recomputed. | Not checked. |
| 4 | The budget read has 4,995 pairs and the packet prints 4,997; the held-out split is 310 games and the record says 308. | Recomputed the pair count (4,995); 15,360 − 15,050 = 310. | **Confirmed**, both. The record's entry stands as written and is corrected by the entry of 12-12 that files this review. |
| 4 | 62 of 155 ordered held-out matchups recur in training. | Not recomputed. | Not checked. The split holds out games, not matchups, and the plan's wording is corrected. |
| 5 | The carry changes behaviour (767 of 5,000 identical answer sequences) and not measured strength. | The strength figure is the session's own. | See the Neon review's finding 3: `iter-405`'s carry projections are exactly zero, so the read removed untrained tokens. |
| 6 | Code: attack agreement is read on the joint mode while serving decides attack-or-not first; free combat returns first factors only; `check_mu` drops the seat and mismatches uncounted; `tuck_filled` never counts; the close report tests rounded values and an inclusive bound; the diagnosis script ran drift before carry. | Read each. | **Confirmed** as described. None bears on the verdict; they are entered as `O-082`. The diagnosis order is right: the resolution's "in the agreed order" is wrong about the order run, and all four were read before any was acted on. |

**What it changes.** The pass line's failure stands. The line-3 conclusion does not: it was reached on a student with one decision unsupervised, by diagnoses that could not see a missing decision. See the record's entry of 12-12 for what follows.

---

**Verdict. The scorer pilot failed its pass line, but I would reopen its diagnosis before making the fallback a charter commitment.** I reproduced every reported strength difference. I also found a consequential defect that all four diagnoses missed. The student was served an optional-trigger decision that its trainer silently omitted. On that decision its agreement with the teacher deteriorated from 94.5% at 48k to 74.5% at 96k. One affected commander, Light-Paws, lost 31 paired wins between those checkpoints while the rest of the field gained 41. This is a credible partial explanation for the apparent plateau. It does not explain the entire deficit. I would keep `iter-405` as the provisional starting point, repair and measure this defect, retain the one-scorer design as a candidate, and proceed with a controlled lookahead-distillation pilot.

I used read-only commands and in-memory Python scripts. I did not modify either repository, train a network, start a server or play games. Below, **read** means evidence in the repository or saved artifacts, **recomputed** means an independent calculation from those artifacts, and **inference** identifies my interpretation. Unless otherwise specified, uncertainties are one standard error.

# Ranked findings

## 1. The student was served a decision that it was never trained to answer

**Defect. High confidence. Potentially material to the verdict.**

**Read.** Forge has two distinct callbacks served under `mtg.trigger`.

- `../forge/forge-ai/src/main/java/forge/ai/anvil/PlayerControllerAnvil.java:994–1015` bridges both `confirmTrigger` and optional `playTrigger`.
- `anvil/bridge/featurize.py:56,378–381` maps the tag to the trigger task.
- `anvil/training/dataset.py:186–195` maps `playTrigger` to that task and omits `confirmTrigger`.
- `dataset.py:508–529` consequently returns no task for `confirmTrigger`. `scorer_distill.py:127–156` inherits that omission.

The answer matters. In `../forge/forge-game/src/main/java/forge/game/trigger/WrappedAbility.java:426–436`, a negative confirmation returns before the ability executes.

**Recomputed.** I streamed the compressed observation frames, selected the training split with the pilot's actual seat filters, and counted bridged decisions by method.

| Callback | Training | Held out | Student drift games |
|---|---:|---:|---:|
| `confirmTrigger` | 27,868 | 545 | 1,023 |
| `playTrigger` | 208 | 5 | 8 |

The pilot missed over 99% of the training set's bridged trigger decisions.

I checked the loader directly on the held-out frames. Its 748 reported yes/no examples comprise 667 mulligan keeps, 76 binary choices and five triggers. All 545 confirmations return `None` from `_task_of`.

I then loaded the teacher and all three student checkpoints on CPU. In memory, I passed the missing decisions through `PriorityWindows._window` with task `"trigger"`, reconstructed their original histories, and evaluated the four networks on identical positions.

The essential calculation was:

```python
ex = pw._window(traj, i, "trigger", traj.decisions[:i], g, 0, -1)
logits = net(collate(examples))["bool_logit"]
answers = logits > 0
```

The result on all 545 held-out confirmations was as follows.

| Network | Yes answers | Agreement with teacher | Teacher-to-student KL |
|---|---:|---:|---:|
| `iter-405`, carry absent | 545 | 100% | — |
| 24k | 507 | 93.0% ± 1.7 | 0.216 |
| 48k | 515 | 94.5% ± 1.5 | 0.179 |
| 96k | 406 | **74.5% ± 3.1** | **0.504** |

The agreement uncertainties here cluster decisions by game. KL is in nats per confirmation.

On the 1,023 drift confirmations the teacher again answered yes every time. The corresponding student agreements were 94.3%, 96.4% and 80.0%. The deterioration appears on both populations.

This changes the interpretation of the published fit considerably. Combining the missing held-out confirmations with the reported yes/no choices would take that family's agreement from approximately **95.1% at 48k to 87.2% at 96k**, while the recorded figure rises from 95.5% to 96.4%.

**Inference.** Shared parameters evidently learned a useful default early in training and subsequently lost it without a direct loss to correct them. The specific mechanism inside the network remains unmeasured.

**What I would do.** Fix the mapping, test it against real stored examples, and establish a coverage test that starts with Forge's served callbacks and accounts for each in training and evaluation. A shared tag is insufficient evidence of coverage.

## 2. The omitted decision coincides with a substantial, identifiable strength regression

**New empirical finding. High confidence in the measurements, moderate confidence in the causal interpretation.**

**Recomputed.** I read the answer tapes in `data/runs/promo-*/workers/inv-*/obs.zst`, using each frame's index and retaining the scored games. The actual greedy answers agree with the independent checkpoint calculation.

| Network | Declined confirmations | Total confirmations | Decline rate |
|---|---:|---:|---:|
| `iter-405` | 0 | 5,616 | 0% |
| `iter-405`, no carry | 0 | 5,529 | 0% |
| 24k | 239 | 5,628 | 4.2% |
| 48k | 123 | 5,520 | 2.2% |
| 96k | **1,075** | **5,702** | **18.9%** |

The most conspicuous case is Light-Paws, Emperor's Voice. Its optional trigger searches for another Aura and puts it onto the battlefield attached to the commander. The implementation is in `../forge/forge-gui/res/cardsfolder/l/light_paws_emperors_voice.txt:5–6`.

On Light-Paws's Aura trigger specifically, 96k declined **385 of 616** opportunities. The carry-disabled teacher declined zero of 572. The 48k student declined 84 of 575.

I partitioned the paired scores using the model seat's commander in the game header. This is a property known before play, avoiding the survival bias of selecting games by whether a trigger happened.

| Comparison | Light-Paws, 195 games | All other games |
|---|---:|---:|
| 24k minus no-carry teacher | −6.67 ± 3.85pp | −2.89 ± 0.71pp |
| 48k minus no-carry teacher | −4.62 ± 3.87pp | −2.52 ± 0.71pp |
| 96k minus no-carry teacher | **−20.51 ± 4.17pp** | **−1.71 ± 0.69pp** |
| 96k minus 48k | **−15.90 ± 3.64pp** | **+0.85 ± 0.68pp** |

The teacher won 139 of these 195 games, 48k won 130 and 96k won 99. Light-Paws accounts for 40 of the student's 122 net lost games against the carry-disabled teacher. The 96k versus 48k comparison consists of **−31 games on Light-Paws and +41 elsewhere**.

The 195 games cover 15 ordered deck matchups. Clustering the Light-Paws comparison by those matchups gives −20.51 ± 4.41pp against the teacher.

I also found 107 paired games in which the **first different bridge answer**, following identical recorded decision histories, was a `confirmTrigger` rejection by 96k that the no-carry teacher accepted. The student won five games that the teacher lost and lost 21 that the teacher won. In the Light-Paws subset those counts were two and 15.

**Inference.** This is a particularly plausible explanation for part of the discrepancy between improving fit and stationary strength. The callback has an established mechanism, its answer regresses on identical states, and the affected commander regresses sharply in play.

There are important limits. Light-Paws was discovered after inspecting the data. Different answers change subsequent positions, and the student continues making other decisions differently. The 40 games cannot be assigned to the trigger without an intervention.

Indeed, among the 2,964 pairs where **neither** 96k nor the no-carry teacher received a confirmation, the student still reads **−2.40 ± 0.86pp**, or 71 net lost games. That is a descriptive, post-treatment subset. It establishes that the existing missing answers cannot directly account for every lost game.

**What I would do.** Measure a 96k arm in which only `confirmTrigger` is answered by the teacher, with everything else unchanged. An always-yes diagnostic would be a cheap approximation on this pool given the observed teacher behavior. Keep it explicitly separate from the eventual learned solution.

## 3. The apparent 96% agreement conceals frequent, early decisions on which the policies take different paths

**Measurement finding. High confidence.**

**Recomputed.** From `data/training/v2-scorer-pilot/b96k/eval.json:37–46`, the student disagrees with the teacher on 4,125 of 108,137 real priority choices. Of those disagreements, 3,167 occur where the teacher acts.

That is already roughly 13 priority disagreements per held-out game, before accounting for the mixed one-seat and two-seat population or the other decisions.

I tested what happens in the deployed greedy games directly. I joined each 96k answer tape to its no-carry teacher tape, compared successive answers, and required the observation prefix since the game header to match byte for byte before classifying the first different answer.

| First different answer | Paired games | Net student wins |
|---|---:|---:|
| Both act, different priority options | 2,218 | −52 |
| Student passes, teacher acts | 912 | −17 |
| Student acts, teacher passes | 797 | −26 |
| Same priority option, different plan details | 104 | +4 |
| Mulligan keep or tuck | 338 | −13 |
| Trigger | 108 | −16 |
| Attack or block | 62 | −2 |
| Other decisions | 434 | −2 |
| No different answer | 24 | 0 |
| **Total** | **4,997** | **−122** |

The three priority-option categories account for **3,927 first divergences and −95 net wins**. The median first difference in those categories occurs around turn three or four. There were 1,125 first divergences between two land plays, with 121 student gains and 162 losses.

I also reconstructed those 3,927 common priority positions and ran both checkpoints on CPU in float32. The teacher reproduced 3,863 of its recorded picks and the student 3,885. For 3,821 positions both matched. The remaining 106 deserve caution because of numerical precision, batching and offline reconstruction.

Among those reproduced positions:

| Teacher logit advantage over the student's choice | Positions | Net student wins |
|---|---:|---:|
| Below 0.25 | 884 | −13 |
| 0.25 to 1 | 1,662 | −44 |
| 1 to 2 | 899 | −22 |
| At least 2 | 376 | −17 |

For the last group the median teacher probabilities for its own and the student's choices were 0.883 and 0.057. These differences extend well beyond numerical ties.

**Inference.** A small per-decision error rate over a long game readily produces two policies that almost always take different paths. The overall −2.44pp requires only an imbalance of 122 games among 1,184 changed results. There is no mathematical paradox here.

First divergence is an instrument for finding promising investigations. It cannot establish which decision cost the game. Early priority choices have far more opportunities to become the first difference than late blocks, and teacher confidence is an imperfect proxy for the value of an action.

**What I would do.** Keep the first-divergence report, add whole-answer and per-callback agreement, and adjudicate selected disagreements with paired continuations. Include high-margin errors, ordinary errors and a sample of near-ties. Treat expected playing cost and imitation frequency as separate quantities.

## 4. The score arithmetic is sound, with two corrections to the record

**Reporting defects. High confidence.**

**Recomputed.** The direct budget comparison has **4,995 pairs**, although the packet displays 4,997. The 96k arm has 4,997 scored games and the 48k arm also has 4,997, with only one excluded index in common.

`docs/data/reads/v2-scorer-96k-over-48k.json:8–15` contains the correct `paired_n`. `scripts/arm_close_report.py:81–90,179` uses `n_scored` for the packet's games column.

Second, the held-out split contained **310 games**. The running record at `docs/design/m13-running-record.md:1224–1227` says 308. There were 308 wins and two draws. My independent loader pass produced the exact recorded 158,087 windows from all 310 games.

The split also establishes weaker generalization than the phrase “a deck pair's games are held out together” suggests. `scorer_distill.py:116–118,131–135` splits by the scheduled pair index. Across all 32 stores, **62 of 155 ordered validation matchups recur in training, or 102 of 155 when order is ignored**. I found no repeated game seeds between training, validation, drift and the promotion read.

**What I would do.** Print both counts in the packet, correct the held-out population, and distinguish a held-out game sample from unseen matchup generalization.

## 5. Removing carry changes behavior substantially while leaving measured strength level

**Empirical finding. High confidence in this population.**

**Recomputed.** Carry-off minus ordinary `iter-405` is −0.22 ± 0.51pp. Of 5,000 paired games, 319 changed in its favor and 330 against it. Only 767 had identical answer sequences throughout.

The approximate 95% interval for the strength difference is **−1.22 to +0.78pp**.

**Inference.** There is good reason to simplify v2 by removing the service-time plan and schedule carry. The evidence does not establish that these inputs are ignored by the network, that each component is individually worthless, or that their auxiliary training never helped. Also, this experiment turns off injection into the existing trained network. Removing tokens or parameters from the trunk can have different effects.

**What I would do.** Use carry-disabled `iter-405` as the migration control. Keep the ordinary checkpoint as the historical reference and test actual removal separately when its architecture changes.

# Answers to the seven questions

## 1. Are the results right?

Yes, for the strength arithmetic and the registered comparisons.

**Recomputed.** I used `.venv/bin/python -B` to stream each `games.jsonl`, index the scores by `(seat, i)`, check the matching metadata and calculate the paired differences independently. The scoring follows `anvil/evals/game_score.py:1–40`. I scored rules draws at half, caps at zero, and excluded voids and missing games on both sides.

For each comparison I calculated the mean paired score difference and the sample standard deviation of those differences divided by the square root of the pair count. The reported scripts use the same estimator.

| Comparison | Pairs | Recomputed difference | Up / down | Caps scored at half |
|---|---:|---:|---:|---:|
| 24k − 405 | 4,999 | −3.26 ± 0.71pp | 559 / 722 | −3.15pp |
| 48k − 405 | 4,997 | −2.82 ± 0.70pp | 545 / 686 | −2.64pp |
| 96k − 405 | 4,997 | −2.66 ± 0.69pp | 534 / 667 | −2.57pp |
| 96k − 48k | 4,995 | +0.20 ± 0.67pp | 573 / 563 | +0.11pp |
| 405 no carry − 405 | 5,000 | −0.22 ± 0.51pp | 319 / 330 | −0.09pp |
| 96k − 405 no carry | 4,997 | −2.44 ± 0.69pp | 531 / 653 | −2.48pp |

The up/down columns count positive and negative differences, including half-point differences.

The primary score of 96k is 57.174%, against 59.820% for ordinary 405 and 59.600% for no-carry 405.

**Pairing and exclusions, recomputed.**

- Every common scored index matched on recorded seed, ordered decks, starting player and heuristic profiles. The bridge seats matched. Each arm used seed base 20261107, the same 200-pair file, five games per pair and pool `cf2ca6ba`.
- 24k had one void at seat 1 index 841. 48k had voids at seat 1 indices 841 and 2175 and a skipped game at 1671. 96k had voids at seat 0 index 989 and seat 1 indices 15 and 841. The teachers had none.
- The reported student cap counts of 36, 43 and 34 are correct. The ordinary and no-carry teacher had 25 and 38.
- I streamed the census files and reproduced veto rates of 3.082%, 2.389%, 2.102%, 1.917% and 1.971% for 24k, 48k, 96k, ordinary 405 and no-carry 405 respectively.
- Grouping uncertainty by the 195 unordered matchups changes the 96k versus ordinary teacher SE from 0.693 to 0.713pp, the no-carry comparison from 0.688 to 0.729pp, and the budget comparison from 0.674 to 0.720pp. The verdict survives.

**Jar and serving, read and recomputed.** The stored ordinary teacher arms use `24598437de`. The students and no-carry teacher use `2d10c8b369`. I checked both jar hashes against their manifests and inspected the worker commands. The existing exemption is appropriate for this use. `docs/design/fork-lineage.md:30` and `data/runs/fb-pair-proof-20261210/run.log:3–7` record 500/500 matching traces outside `-forcebranch`. None of the promotion worker commands enabled that path.

The five `data/runs/promo-*-arm-server.log` files confirm the expected steps, ability table, greedy serving, zero pass adjustment, target masking, no unfit pruning and matching advertised decision tags. The mode gate was left at its default of on. The historical teacher's disabled schedule binding is distinct from disabled carry. `anvil/bridge/server.py:448–472,555–564,949–965` implements the distinction correctly.

I found one model error in the 24k server log at line 56, an `assignCombatDamage` ask with nothing to decide. I found no corresponding errors in the other four promotion logs.

**Fit, read and recomputed.** The saved checkpoints and initialization records agree with the three annealed branches from 21k, 45k and 93k. The 96k branch saw 24,572,796 windows. The final model has 46,462,906 parameters, slightly above the pre-change plan's 46.2M description. Both teacher `cand_abil_proj` tensors are exactly zero, as expected. The scorer's two-layer feedback map is present.

**Drift, read and partially recomputed.** Its own 480 games have 473 wins and seven draws, seed base 20270315. The 24 self-play stores supply 232 held-out games. I reconstructed the loader counts independently.

| Population | Windows | Real priority choices | Teacher acts | Agreement |
|---|---:|---:|---:|---:|
| Teacher self-play validation | 133,135 | 90,198 | 13,095 | 10,464 / 13,095 = 79.91% |
| Student self-play | 287,750 | 197,538 | 28,898 | 23,026 / 28,898 = 79.68% |

The agreement numerators come from the saved `drift-{heldout,own}/eval.json:42–46` results. The fall is **0.23pp**, well short of two points. An independence approximation gives about 0.42pp SE for the difference, understating uncertainty if errors cluster within games.

The drift protocol was implemented as specified. Its conclusion needs narrower wording.

**Was the student served as trained?** The checkpoint selection and principal serving configuration were right. The answer is no at the level of complete decision coverage, because of the missing confirmation task. There are also differences between the stored, teacher-forced paths and what is actually decoded and realized in play.

## 2. Were the diagnoses adequate?

They were adequate to implement the written rules. They were inadequate to exclude the proposed causes.

| Diagnosis | What it can detect | What escaped |
|---|---|---|
| Carry | The average strength effect of disabling both carried inputs in the existing teacher | Individual contributions, training effects, interactions with the new architecture and compensating behavioral changes |
| Surface | A sufficiently frequent, measured factor with low agreement and slow KL improvement | Missing callbacks, improving but expensive mistakes, rare tasks, priority, boolean decisions and failures in complete answers |
| Drift | An aggregate fall in teacher-active priority agreement under sampled self-play | Greedy deployment, conditional mistakes, action realization, other callbacks and a changed distribution of valuable positions |
| Budget | A sufficiently large improvement between two particular endpoints | Moderate improvement, checkpoint variability, regression in one task offsetting gains elsewhere and continued gains from a corrected objective |

**Read and recomputed.** Under `docs/design/v2-scorer-pilot.md:56–60`, no measured eligible factor triggers line 2a. For example, free block agreement is 76.07%, but its KL declines from 0.451 to 0.360, a 20.1% improvement. Attack-target divergence falls 10.36%. Tuck has 261 choices, damage 257, X 211 and block count 32.

A missing decision cannot trigger the test. Even if the confirmation decision had been measured as a separate factor, the amended list of eligible tasks excludes yes/no.

The budget comparison's approximate 95% interval is **−1.12 to +1.52pp**. The 96k versus 24k difference is +0.60 ± 0.69pp. These measurements leave meaningful uncertainty about the slope.

The actual missing callback is a concrete answer to what would pass all four diagnoses unseen. More generally, a policy can improve ordinary imitation while becoming less reliable on a small set of consequential choices under the same state distribution. None of the four lines tests that proposition directly.

## 3. Where is the gap?

There are three useful levels of answer.

**Established.** The omitted confirmation task deteriorated sharply. The Light-Paws regression accounts arithmetically for much of the observed cancellation between 48k and 96k.

**Localized, with limited attribution.** Priority choices dominate first divergence and held-out imitation error. At 96k the priority distribution contributes approximately 3,471 of 5,612 accumulated held-out policy-KL nats, or 62%. Blocks contribute about 535, and cast targets about 600. These are recomputed from the saved factor means and counts. They measure imitation workload, with no claim that a nat in each family has equal playing value.

**Still unresolved.** The residual deficit could reflect priority ranking, land sequencing, target and execution errors, combat or several of these together. The available trajectories do not provide counterfactual outcomes for every alternative.

The most valuable existing-data read was therefore the combination of callback coverage, first different served answers, fixed-position checkpoint comparison and commander-stratified paired results. I ran all four. A purely aggregate inspection of `eval.json` would have missed the strongest finding.

## 4. Is the conclusion earned?

**As the registered operational decision, yes. As a general conclusion about fresh networks, no.**

The observed 96k gap against ordinary 405 has an approximate 95% interval of −4.02 to −1.30pp. Against no-carry 405 it is −3.79 to −1.09pp using the registered estimator. The failure is convincing for this particular implementation, training seed, opponent and evaluation schedule. It is stronger evidence than a marginal miss of the point-estimate rule.

The registered line 3 applies. I would retain that fact in the historical record. I would add a dated correction documenting that the fitted student lacked one consequential supervised decision.

There is no comparison in this pilot between fresh and inherited weights under identical scorer architecture. Nor is there a comparison between the old multi-head model and a fresh scorer with every served callback correctly covered. The measured treatment combines initialization, output normalization, a shared scorer, sequential combat, value imitation, shortened training and incomplete data coverage.

The architectural result is encouraging in one respect. The new model achieved 57.17% against a 59.82% teacher after a relatively short supervised fit. It remains capable of learning multiple kinds of decisions.

My recommendation is to **retain the fallback as a planning assumption and make successful strength preservation an explicit migration gate**. Starting from compatible teacher weights has practical value. It is still an experiment. The scorer's new output normalization and new scoring layers prevent a simple trunk copy from guaranteeing equivalent behavior.

## 5. Broader implications

### The v2 sketch and its ten decisions

The finding strengthens the case for a single, explicit representation of the engine's decisions. It weakens the assumption in `docs/design/v2-value-architecture-sketch.md:77–78` that migration to one scorer is largely engineering with little research risk.

I would keep the direction of the ten decisions at sketch lines 163–172, with the following qualifications.

| Decision | Implication for the charter |
|---|---|
| 1. Empty handover list, payment and naming | Make complete coverage testable by callback. Build payment and naming support, but require demonstrated training coverage, legality, information boundaries and controlled strength reads before enabling each new responsibility. |
| 2. Optional-cost variants | Record the precise variants offered, their legality and the variant ultimately executed. |
| 3. Skip one-option asks | Count them by method and retain the distinction between a forced choice and an optional choice with one affirmative candidate. |
| 4. Event history | Preserve the event stream. Test its predictive contribution separately from the removal of recurrent carry. |
| 5. Skip pass-only priority | Sensible for policy computation. Preserve value positions and explicitly redefine the time unit for discounting, eligibility traces and trajectory normalization. |
| 6. Remove the mode gate | Measure this as a separate change in control. The pilot retained the gate and supplies no evidence of safe removal. |
| 7. Ability text at the pointer | Worth testing. The existing teacher and pilot did not use it there. The question's own context also needs representation, especially for confirmations. |
| 8. Decline wherever legal | Particularly important. A legal decline can be strategically disastrous. Model and audit the choice explicitly. |
| 9. Missing store records | Treat this as foundational. Preserve the offered candidates, model answer, veto, repair, executed effect and reason for every excluded training row. |
| 10. Remove caps | Preserve semantic completeness with variable-length or structured decoding, and instrument resource limits and exceptional execution paths. The pilot's fixed wire and batch layouts do not establish this capability. |

The trigger issue also illustrates a limitation of the current context representation. `scorer.py:368–373` conditions its boolean query on the task and an optional entity row. Forge's `confirmTrigger` record supplies `sa`, while `featurize.py:378–381` looks for `host`. The confirmation normally has no resolved host context through this path. Learning 405's almost-always-yes default would repair imitation. Learning *when* an optional trigger is desirable is a larger representation question.

### The lookahead-distillation pilot

**Inference.** Proceed, using the existing teacher architecture and weights. Otherwise the scorer's measured reproduction loss is large enough to consume the entire historical lookahead gain of +2.32 ± 0.55pp.

I would register three comparisons in advance.

1. Measure the current teacher with and without lookahead on the same fresh evaluation schedule.
2. Branch identical teacher weights into a lookahead-target fit and a data-, compute-, regularization- and checkpoint-matched ordinary imitation fit.
3. Evaluate both resulting networks **without lookahead**, paired against unchanged 405 and directly against one another.

Record the alternatives actually evaluated, the natural action, the intervention, the complete resulting action bundle, the margin and an independent check on label reliability. Preserve fidelity on untouched callbacks. A student can successfully learn search interventions while forgetting how to answer unrelated questions.

I favor a success rule requiring a worthwhile gain over unchanged 405 and positive evidence over the matched imitation control. Register an inconclusive region for inadequate precision or missing teacher lift. Keep the distinction between distilling the search's actual overrides and learning from alternatives it evaluated but declined to play.

The shared improvement-source interface at sketch lines 149–157 also needs a more precise specification. A signed policy advantage, a comparison of two evaluated candidates, and a distribution over an entire candidate list need different support and weighting semantics. One source at a time remains a good design choice.

### Measuring fit and strength

I would keep separate records for:

- **Coverage**, from engine decision to supervised example and executed action.
- **Fidelity**, including whole answers, per-method errors, teacher margins, free decoding and deployment-distribution checks.
- **Playing value**, measured with paired games and independent engine adjudication of consequential disagreements.

The pilot demonstrates why all three are needed. An omitted decision contributes zero to the fit loss, making optimization look better precisely where the evaluation has gone blind.

I would also report endpoint selection, training-seed variation, matchup-cluster sensitivity and fresh-seed replication for decisions that commit substantial future compute. The current ±0.69pp describes uncertainty in game outcomes for fixed checkpoints. It does not describe the variability of training the recipe again.

### M13 and the carry result

**Read and inference.** ADR-0139's central distinction survives. The plateau arms did not establish an attributable gain, and whether search taught during the climb remains open. This pilot supplies no additional evidence that resolves the historical training mechanism, the critic's bias or the cause of the plateau.

The trigger omission does not automatically invalidate M13's reinforcement-learning loop. `anvil/training/rl.py:641–655` obtains the task from the behavior record and calls the serving featurizer. The scorer pilot uses the separate `PriorityWindows` method map. I would audit other consumers of that map individually.

The carry result makes removal of the M9/M10 serving machinery a better-founded simplification. It supplies no reason to abandon meaningful event history, and no evidence that the ability to plan is intrinsically unhelpful. The earlier investment may have affected training even if its explicit runtime state contributes little at the endpoint.

Finally, ADR-0139:89,102 remains important. Rotate the heavily reused evaluation seeds and make an explicit bridge read across the upstream merge. Historical strength figures should stay on their own engine boundaries.

## 6. Code findings

In addition to the missing callback and packet denominator, I would correct the following.

| Location | Finding and consequence | Recommendation |
|---|---|---|
| `anvil/training/scorer_loss.py:80–96`, `anvil/policy/scorer.py:462–484` | Attack agreement uses the mode of the joint count distribution. Greedy serving first decides whether to attack and then selects a positive count. These can disagree. | Measure the actual greedy answer while keeping the joint KL if desired. |
| `scorer.py:550–561`, `scorer_loss.py:98–108` | Free combat evaluation returns only attack count and block choice. The attack defender and block count are evaluated on stored paths only. | Report the second factors under executed active masks, plus agreement on complete maps. |
| `scorer_distill.py:190–215` | `check_mu` discards the supplied seat and excludes mismatched candidate joins. Its result describes surviving joins only. | Honor seat selection and report coverage, discrepancies and game-clustered uncertainty. |
| `anvil/bridge/server.py:864–893` | `tuck_filled` tests whether an already constructed hand index occurs among the indices of the hand. With successfully parsed labels it misses ordinary fallback filling. | Count how many picks the hand-order completion loop actually adds. |
| `scripts/paired_arms.py:32–45,69–83`, `scripts/arm_close_report.py:36,73–90` | Duplicate indices can overwrite earlier scores. The pairing guards do not check actual seats, seeds, decks or profiles per game. The scorer reader also loads the entire game file. | Stream rows, reject duplicates and validate the game identity and compatible engine boundary explicitly. |
| `arm_close_report.py:87–90,109–118`, `docs/data/arms/v2-scorer-pilot.yaml:63–68` | Rules operate on rounded values. The budget test is inclusive at 1, while the prose says more than one SE. There is no zero-SE guard in this path. | Apply the exact registered inequality to unrounded values and define the zero-variance case. |
| `scripts/v2_scorer_diag.sh:13,34–35,51–60`, `scripts/m13_promo_read.sh:16,33–35` | Several results are selected by newest directory, and reporting failures can be hidden by subsequent successful commands or pipelines. | Persist the launched run identities and propagate reporting failures. |

**Recomputed check on attack decoding.** I examined the 301 multi-creature attack rows in 275 held-out windows. On CPU, the two greedy rules differed on four 48k student rows and three 96k rows, and zero teacher rows. At 96k two agreement classifications changed in opposite directions. The defect is real and too small in this sample to explain the pilot result.

Two smaller discrepancies deserve correction. `scorer_distill.py:297–303,358–382` applies the learning rate at the pre-update step and logs the next step's rate. The final applied rate is extremely close to zero, rather than literally zero. `scripts/v2_scorer_diag.sh:23–53` runs drift before carry, as confirmed by `data/runs/v2-scorer/diag/run.log:1–2`. The resolution says every diagnosis was read in the agreed order. All were obtained, so this has no apparent effect on the decision.

**Design choices I would change separately from defects.** I would retain the sequential scorer as an experiment, test inherited versus fresh initialization under the same complete supervision, and measure errors by callback before changing loss weights. Neither a new block head nor a blanket increase in rare-factor weights is yet justified.

## 7. What next

In order, I would do three things.

1. **Repair decision coverage and isolate the trigger cost.** Correct the mapping, add a real-store callback reconciliation test, and measure the frozen 96k checkpoint with only the missing confirmation behavior restored. Keep both original teacher comparisons. This is the cheapest direct test of the new finding.

2. **Decide the migration strategy with a corrected control.** Make a bounded, explicitly registered comparison of the repaired fresh scorer and an inherited-weight scorer, with compatible inputs, complete supervision and the same endpoint rule. Preserve ordinary 405 and no-carry 405 as controls. If compute is constrained, prioritize establishing a safe inherited-weight migration and retain the corrected fresh experiment as an alternative.

3. **Run the controlled lookahead-distillation pilot on 405.** Establish whether network-alone strength improves when the source of additional supervision is isolated. Then freeze the v2 charter and make the upstream bridge read.

I would **not** automatically double the existing fit, abandon one scorer, declare blocks responsible, extend the M13 plateau arms, or make critic-derived action values the foundation of the charter. I would also avoid using a repaired result to overwrite the original pre-registered failure. Both experiments should remain visible.

# What I could not check

- I did not measure the causal gain from repairing `confirmTrigger`. That requires either new games or suitable matched counterfactual continuations. The latter were not available for the identified comparisons.
- CUDA was unavailable to my process. I used CPU float32 inference for the independent checkpoint reads. The actual promotion answer tapes supply the deployed greedy behavior. I did not reproduce every GPU microbatch or independently regenerate the complete held-out and drift logits.
- I reconstructed the full evaluation populations and their loader counts, checked the saved factor arithmetic, and independently evaluated the missing callback, multi-creature attack rows and first priority disagreements. I did not independently trace every target realization, veto, fallback or surface completion.
- There is one fitted training trajectory. Neither the variance across initializations nor the benefit of loading 405 weights can be estimated from these branches.
- I did not inspect a contemporaneous second review. I found no such report in `docs/ops/` at the time of comparison.

# Comparison with earlier reviews

I wrote down the findings above before opening the earlier reviews.

I agree with [Neon's scorer review](docs/ops/neon-scorer-review-2026-12-11.md) on the need for honest denominators, matched validation populations, annealed checkpoints and an explicit carry comparison. The implemented fixes substantially improved the experiment. I disagree with the general reassurance that the served tasks were covered. The two trigger callbacks expose a remaining hole in that assessment.

I agree with the [December 11 GPT review](docs/ops/gpt-v2-review-2026-12-11.md) on the distinction between practical triage and statistical equivalence, matchup reuse, conditional action reconstruction and matched controls for lookahead distillation. Its warning that the scorer might fail through an unmeasured execution or coverage difference has materialized. The completed fit also lets me quantify its attack-decoding concern as small on this sample.

I broadly agree with [Neon's gates review](docs/ops/neon-gates-review-2026-12-10.md) about preserving the architecture independently of the critic training proposal. I favor the owner's subsequent one-source-at-a-time decision.

The new evidence I would carry into the project record is the missing `confirmTrigger` supervision, its measured agreement collapse, the Light-Paws regression, the paired first-divergence analysis and the distinction between carry's substantial behavioral effect and its small measured strength effect. Together they justify a correction to the pilot's diagnosis while preserving its original score and pass-line verdict.