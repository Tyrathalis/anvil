# Astra review, 2026-12-28: the value branch and the plan up to the main run

**Doc status:** record · an independent review by GPT-6.3 Astra (`codex exec`, read-only sandbox, 14 minutes), with the launching session's check on top and the report unedited below the rule but for its links' roots. Neon answered the same brief apart ([report](neon-value-branch-review-2026-12-28.md)).

**Its verdict: take the branch, and hold the main run until the outcome trainer is calibrated on sampled play.** The brief, the logs and the checks (`check.py`) are in `data/runs/review-2026-12-28-branch/`. The items raised are `O-237` to `O-239` in the registry.

| Claim | Checked here | Stands? |
|---|---|---|
| The answers that did not stand are dropped: 1,032 of 26,693 plays, 2,607 of 33,816 payments, none of 169,443 passes, in 211 of 996 games | Recomputed from the frames | Holds to the count. What it does to the learning is not measured, `O-237` |
| Against the trace's target the pull is 2.2 times as strong as the cross-entropy and turns its sign at 34% of choices | Recomputed: 0.258 against 0.117, and 33.8% | Holds. The pull is off in the outcome's recipe unless named, `O-238` |
| The stored played games are greedy, so the outcome's noise cannot be read on them | 265,096 of 265,096 answers | Holds. `O-235`'s read moves to sampled games |
| The games of the handover check repeat deals of the larger run | 200 of 200 | Holds. The trace look's 1,195 games are 996 deals |
| A stored game gives the outcome trainer a pass of 75,328 tokens | The code was read; the game was not run | Mended 12-28 |
| `O-236` calls 158 choices of a card's face the blind teacher's names | Read in `taskread.py` | Holds. The item is corrected |
| No path leads from the branch's state to an outcome run | Read in `train.py` and `serve.py` | Holds, `O-238` |

---

**Verdict. Take the fitted, pulled branch as the starting value estimator.** Its predictive gain is substantial, survives independent recomputation, and is large enough to justify the extra layers. I would hold the main run until the outcome trainer has been calibrated on sampled play, particularly the interaction between the pull, the bootstrapped return and the exclusion of refused actions.

I reviewed `476aa18d3f378928c04393d76f024b38af6b7ae0`. All computations below used stored data on CPU. I ran no games or training and changed no files. I wrote my independent findings before consulting the earlier reviews.

**Read** denotes a finding from the code or records, **Computed** an independent calculation, and **Judged** a recommendation or interpretation.

# 1. Findings, most serious first

## 1. The policy may learn a preference for actions that survive the engine's refusal process

**Computed + judged — highest priority. This is my answer to question 5.**

The decision record deliberately discards actions that were undone, rolled back or superseded. The engine can nevertheless remember a refusal, exclude the failed continuation, offer another menu and eventually close the option.

- `anvil/v2/sources.py:165–208`
- `anvil/v2/store.py:335–357`
- `docs/design/v2-controller.md:159–163`

I counted the actual model answers in the 996 scored games of `v2-rung-play-46080`, using the pinned `store.read_seat` and `Position.stood`.

| Model answers | Before filtering | Discarded | Share discarded |
|---|---:|---:|---:|
| All | 265,096 | 4,468 | 1.69% |
| Priority plays | 26,693 | 1,032 | 3.87% |
| Priority passes | 169,443 | 0 | 0% |
| Payment | 33,816 | 2,607 | 7.71% |

211 of the 996 games lost at least one model answer. The discarded payment answers also had lower mean probability under the model than those retained, 0.870 against 0.924.

The bookkeeping rule has a good reason. A failed payment should never be taught as a successful payment. The difficulty is that **the policy-gradient estimator is now conditional on which answers stood**.

Consider a choice between a play and a pass. The play has probability \(p\), always fails, and leaves a forced pass. The original pass stands. If the failed play is discarded, the retained decisions contain only passes. Even a constant advantage gives a nonzero expected update on the play logit, proportional to \(-p(1-p)\). The normal cancellation of a state-dependent baseline has been lost.

There are more complicated versions of this problem when an early payment decision survives only if subsequent decisions succeed. The mechanism can couple the value estimator's errors to the probability of an undo.

The counts above establish exposure. They do **not** establish the sign or size of the resulting gradient on sampled play.

**What I would do.** Add one diagnostic to the outcome calibration. On the same sampled games, before any update, compute the play-versus-pass and payment score projections:

- Over all model draws, using a constant advantage.
- Over the draws that survive the current filter, using that same constant.
- Over both populations using the terminal result and the proposed baseline.

Cluster by game. The first measurement is a null check. A substantial shift in the second, relative to the real signal in the third, would reopen the outcome estimator's design.

Do not introduce an undo penalty or teach failed answers in the meantime. Those change the problem. The first question is whether the current estimator has a material selection effect.

This risk matters more to me than the remaining jitter. It could let the network steadily improve its apparent training statistics while learning to avoid difficult actions.

## 2. The pull becomes a much stronger training signal under V-trace

**Computed + judged — do not carry 0.3 into the permanent recipe without a check.**

The branch fit uses the final score and

\[
L=\operatorname{mean}\mathrm{BCE}(z_t,Y)
 +0.3\,\operatorname{mean}(z_{t+1}-z_t)^2.
\]

See `scripts/v2_value_branch.py:228–245`. The outcome trainer instead supplies the V-trace target from `anvil/v2/sources.py:330–376`.

The distinction is measurable now.

I reconstructed the on-policy λ-return with λ = 0.97 on the 996 scored all-task games, using `played-branch+pull.npy`, restricted to the 260,638 choices of those games. I also calculated the derivative of the pull with respect to each choice's logit, adding the contributions from both adjacent edges.

These are RMS derivatives before the common loss divisor, with the natural dense extension of the pull to every eligible edge.

| Contribution | RMS |
|---|---:|
| Cross-entropy against the final result | 0.3844 |
| Cross-entropy against the λ-return | 0.1174 |
| Pull, weight 0.3 | **0.2583** |

The pull's derivative is about **2.2 times** the bootstrapped cross-entropy derivative. Adding it reverses the sign of the combined logit derivative at 33.8% of choices.

This is a diagnostic on greedy trajectories, assuming unit ratios. It is not a measurement of parameter-gradient norms or Adam's actual steps. The comparable calculation on the fresh heuristic games gives almost identical RMS figures, 0.1186 and 0.2578.

There is a reason this happens. The fitted branch already predicts a large fraction of its own future predictions. The bootstrapped target supplies a much smaller correction than the final result. Off-policy clipping can reduce that correction further. The smoothing term receives no corresponding reduction.

**What I would do.** Carry the weights over. Make the outcome pull a separately registered setting. During the required short shakedown, compare 0 and 0.3 from the same starting state on the same sampled trajectories. Measure both loss terms' gradient norms separately and read the resulting values on fresh games and the rollout bank.

The question is whether continuing the pull preserves out-of-sample prediction and useful policy gradients. If it does, keep it. If zero does equally well, remove the term from outcome training and retain it as a recipe for initializing the branch.

I would not run a large sweep.

## 3. The existing trace games cannot measure the outcome gradient's noise

**Read + computed — change step 2 of the proposed order.**

The eligibility test is explicit:

- `sources.py:94–98` requires sampled answers at temperature 1.
- `train.py:155–160,365–368` selects those answers and their seat-games.
- `scripts/v2_rung_play.sh:2–4` describes greedy play.

I checked the actual model records in the 996 scored games. **All 265,096 model answer records are greedy.** Temperature is 1.0, but the greedy flag is true.

Running the outcome adapter faithfully on these games gives no eligible trajectories. Overriding that flag gives a biased gradient probe. An argmax answer is distributed differently from a draw from the policy, particularly where the network is confident.

There is also a dependence problem in the trace read. I joined the four played stores by seed, decks and seat. All 199 scored handover-check games repeat a key from the larger all-task run. Of those, 182 even have identical task sequences, pass indicators and scores.

The 1,195 scored games represent 996 distinct scored seat-deal keys, 500 distinct seeds and 99 unordered matchups.

Recomputing on the 996 alone gives:

| Pulled branch | Recorded mixture | All-task games alone |
|---|---:|---:|
| Choices | 311,141 | 260,638 |
| Brier | 0.1462 | 0.1477 |
| Cross-entropy | 0.4428 | 0.4476 |
| Play minus pass, λ-return | +1.34pp | +1.35pp |
| Play minus pass, terminal return | +2.30pp | +2.16pp |
| Difference | −0.97pp | **−0.81pp** |

The last figure has a standard error of 0.48pp clustered by seed, or 0.44pp by matchup. This is weaker evidence than the original account suggests. It remains an exploratory association between two different populations of positions.

**What I would do.** Use the stored games now for the trace arithmetic, confidence distribution, concentration and memory checks. Move the actual O-235 gradient measurement into sampled calibration, which the plan already requires. No additional game-generation campaign is necessary.

On those games, measure the mean and variance of the **game-summed** gradient by task, confidence and opponent. Keep both seats of a self-play game in the same statistical draw. Include:

- The existing sharpening control.
- A direction that changes rankings, such as play against pass.
- λ = 0.97 and 1 on identical draws.
- Payment's contribution to variance and its covariance with the remaining gradient.

A large payment variance alone is insufficient grounds to thin it. Payment may also carry useful signal or cancel noise elsewhere.

## 4. There is no demonstrated path yet from the fitted branch to a continuing outcome run

**Read — implementation blocker.**

The proposed integration entails more than adding two layers.

### The state transition

The fitted checkpoint's `state.json` says:

| Setting | Stored value |
|---|---|
| Source | `imitation` |
| Step | 96,000 |
| Next learning rate | **0** |
| Any-order teacher loss | Enabled |
| Batch | 256 decisions |
| Stores | The imitation corpus |

`train.py:147–148` rejects any-order outcome training. Lines 375–380 give a zero rate after the cooling schedule. Lines 654–688 require the saved corpus and restore the original optimizer. The optimizer itself has the old parameter layout.

The current trainer cannot simply resume this state against an outcome store. `scripts/v2_train.py:108–135` also reads one outcome store, and `average.py:90–104` requires compatible store histories.

Build an explicit transition that imports the named network weights, retains the policy and table identities, introduces the fitted value parameters and starts the outcome schedule and optimizer deliberately. My preference is a fresh optimizer and warm-up for this change of objective. That is a recommendation to register and calibrate.

The continuing loop also needs a defined rule for adding or expiring stores that agrees with resume and checkpoint averaging.

### The approval record

`serve.py:322–344` checks a held-out read against the state's manifest. A new branch changes that manifest. `train.py:564–586` marks tasks served by count, whereas the approved rung uses its empirical bars.

The conversion must produce a fresh, auditable approval for the unchanged policy and preserve that permission through outcome training and averaging. Otherwise a new checkpoint can accidentally restore the six withheld tasks or lose permission for previously fitted ones.

### The proof of unchanged policy

I would require all of these:

1. Old checkpoints still load with their original architecture.
2. All old policy tensors, including buffers, are identical after conversion.
3. Greedy answers and sampled answers with fixed seeds agree before and after conversion. Compare candidate scores and the complete answer probabilities too.
4. The new value loss gives exactly zero gradient to every other parameter family.
5. The complete branch belongs to the value family and is clipped apart.
6. The native value output agrees with the experimental branch on mixed-length padded batches, including long positions.

The last two are particularly important. `net.py:189–201` currently assigns only `value_head` to the value family. `decode.py:55–60` and `net.py:304–305` call `value(feats)` without the padding mask the new branch requires.

The fitted `branch+pull.pt` contains 6,832,129 parameters. I loaded those weights against the pinned experimental architecture and checked 28 positions from the two stores using memory-mapped leaves. The largest CPU-versus-stored logit discrepancy was 0.0122. This is a useful independent compatibility check, with a different arithmetic path. It does not replace the same-device conversion proof.

## 5. The outcome trainer retains the memory failure that was repaired for imitation

**Read + computed — likely to interrupt a long run.**

`train.py:67–81,397–400` limits padded tokens in imitation. Both passes of the outcome source, at lines 422–440 and 455–483, still cut only by the number of positions.

I found a concrete stored case:

`v2-rung-play-46080-s1-20261227-235731/inv-0030/152`  
Seed `8446457023199441679`

I encoded the model seat's observations with the pinned encoder. It has 1,765 observed positions, including 1,571 choices. The outcome trainer's default chunk beginning at position 1,536 contains **75,328 padded tokens**, against imitation's repaired limit of 16,384. Three chunks exceed 65,000.

It is a scored cap, so this is precisely the type of trajectory outcome training should retain.

The branch fit itself ran out of memory. The token-based change in `476aa18d` repairs the experimental fit's batching, not the outcome trainer's.

**What I would do.** Give both outcome passes a token and memory budget. Preserve chronological order for the trace, and make the gradient invariant to the cuts. Test the actual long trajectory above.

For the pull, ensure each eligible chronological edge contributes exactly once, including edges across chunks, with gradients to both endpoints. Adjacent rows of an arbitrary batch are not necessarily neighbours. `stream.py:199–210` explicitly shuffles imitation examples.

Also decide which rows are eligible. The experimental fit uses observed choices. The existing outcome value loss gives unit weight to every observed position, including forced transitions. The 996 games contain 89,014 such additional forced positions, 25.5% of their observed positions. The contract distinguishes the value target from the policy sources, but the intended value population and the masking of fault, handover and unlearned rows need to be explicit. I would start the pull on adjacent eligible choices only and test the masks separately.

## 6. A moving trunk and repeated use of the same games could undo the branch's advantage

**Judged, supported by the existing measurements.**

The branch is a good solution to an architectural conflict. The policy trunk learns distinctions useful for choosing actions. The value estimator needs a different aggregation of the same evidence. The branch can learn that aggregation without training the shared representation on winners.

Stop-gradient protects the trunk from the value loss. It gives the value branch no protection against changes in the trunk.

The main run introduces three simultaneous changes.

- The input representation moves after every policy update.
- The distribution changes from heuristic mirrors to a mixture of self-play and heuristic opponents.
- The target increasingly depends on the branch's own predictions.

The model is already optimistic on its greedy games against the heuristic. On the 996, its mean prediction averaged equally over games is 0.4810 against a score of 0.4337, a gap of **4.73pp**, with a matchup-clustered 95% interval of approximately ±1.99pp. Averaged over choices the gap is 5.62pp.

The fresh heuristic games have a choice-weighted gap of only 0.14pp.

A further risk is learning the current iteration's results rapidly enough to remove the advantages on replay. O-229 established that a value estimator can remember an imitation block. A branch with 6.8 million parameters can do so too. Cutting its gradient from the trunk leaves the indirect path through the next calculation of advantages.

**What I would do.** Use the following inexpensive guard at each iteration:

- Score newly generated games **before** fitting them. Report calibration, Brier and cross-entropy separately by opponent.
- Compare those figures with the training games after fitting, including the decline of advantage RMS by reuse count.
- Retain the registered rollout-truth audit on a fixed bank, with ranking and calibration.
- Measure policy divergence, entropy, clipping and the effective importance ratios by whole decision.

The pre-update read supplies an honest measure of prediction on current play. The fixed bank detects drift. They answer different questions.

Start with fresh data and conservative reuse. If training residuals collapse while the next games' prediction or the rollout audit deteriorates, reduce reuse or change the value update before increasing the branch's size.

# 2. Is the evidence for the branch sound?

**Computed — yes, for the stated frozen-trunk question.**

I independently reconstructed the losses, Brier scores, adjacent-step RMS and jitter statistic from the five `read-*.npy` arrays and `read/rows.npz`.

The intervals below use the paired difference, with a whole game as the independent draw. There are 778,686 choices from 1,533 scored games.

| Estimator | Cross-entropy | Difference from 3c `both`, 95% | Brier | Step RMS | Jitter |
|---|---:|---:|---:|---:|---:|
| Present | 0.49989 | +0.02460 ± 0.00575 | 0.16689 | 0.11026 | 0.671 |
| 3c `both` | 0.47529 | — | 0.15734 | 0.10657 | 0.671 |
| Short-fit `both` | 0.48216 | +0.00687 ± 0.00237 | 0.16007 | 0.10573 | 0.652 |
| Branch | 0.44543 | −0.02986 ± 0.01118 | 0.14457 | 0.09527 | 0.679 |
| **Branch + pull** | **0.42668** | **−0.04862 ± 0.00944** | **0.13971** | **0.04926** | **0.486** |

The direct comparison of the two branches, absent from the original table, is **−0.01876 ± 0.00706** in favour of the pull.

The fixed rules in `v2-first-rung.md:170–174` existed in commit `304586d6` before the experimental implementation. Both branches clear the 0.005 threshold comfortably.

### What could mislead

**1. The selector and the deciding read weight games differently. [Computed]**

`chain.sh` calls the choosing store with the default eight pairs per seat. It contains 32,608 choices from 1,019 scored games. The final read takes all choices.

Averaging the final loss equally over games gives:

| Comparison | Difference, 95% |
|---|---:|
| Pulled branch versus 3c `both` | −0.05394 ± 0.00716 |
| Pulled branch versus plain branch | −0.01017 ± 0.00365 |

The choice survives both conventions. The smaller second difference matters. Long games account for much of the gain from smoothing. The pulled branch beats the plain one on average while winning the individual game comparison in only 45.1% of games.

The choosing set's jitter measurement is essentially unusable. It contains just **86 consecutive triples**. This explains the negative and unstable figures in `heads/fit.jsonl`. The selector uses cross-entropy, so that defect did not choose the checkpoint.

For the repeat, use the same explicit weighting for selection and evaluation, and calculate jitter only on contiguous traces.

**2. The stopping step is a good available step. Its optimality is unresolved. [Read]**

The saved minima in `heads/fit.jsonl` are:

- Plain branch at 4,400.
- Pulled branch at 5,200.
- Short-fit `both` at 4,800.

The pulled branch was still improving at the last completed look. The failed final 400 steps do not invalidate the saved result. I would accept the existing weights and record the interruption. Recovering the missing steps is unlikely to change the architectural decision.

The `--read-only` recovery derives step numbers from rounded logged losses, while the weights were selected using unrounded losses. The minima here are distinguishable. For reproduction, store the selected step and precise selection score with the weights.

**3. The evidence establishes a useful pull, with little information about its optimum. [Read + computed]**

In 3c the choosing half's present-head loss is 0.47111. The rule in `v2_value_fit.py:131–142` chooses the steadiest candidate within 0.005 of that head. For `both`, 0.3 qualifies at 0.4582 and 1.0 fails at 0.4841. The best prediction among the tried pulled versions was actually 0.1 at 0.4481.

The branch then tried only zero and 0.3. This is a clean test of the transferred setting, sufficient for the registered choice.

There is a small reproducibility defect. The actual 3c grid in `fit.txt` is `0.1,0.3,1,3`. The script default is `0.3,1,3,10` (`v2_value_fit.py:76`). Register the actual command.

**4. Part of the pull's apparent benefit is calibration. [Computed]**

As an exploratory check, I multiplied the plain branch's stored logits by 0.7. Its fresh-read cross-entropy falls from 0.4454 to 0.4335. On the 996 played games it falls from 0.4585 to 0.4428, close to the pulled branch's 0.4476.

The transformation was examined after the read and earns no selection claim. It illustrates that some of the gain is recoverable by reducing confidence.

The pulled branch also improves outcome-ranking AUC on the fresh games, from 0.8778 to 0.8834. Its step RMS remains considerably smaller than the rescaled plain branch's 0.0783. The improvement therefore extends beyond a simple change in logit scale.

**5. The read is strong evidence about familiar decks. [Computed]**

I found zero shared seeds between the 46,079 training games and 4,608 held-out games. However, **1,531 of the 1,533 scored deciding games have an unordered deck pairing seen in training**.

I reproduced the deck-record calculation in `leak.py`. Using only each deck's training win record gives 0.5886 cross-entropy at choice zero. The pulled branch gives 0.6067. Its gain over the old heads remains large later in play.

This is reassuring about simple outcome leakage. It also shows how much of the problem can be solved by knowing the decks. The initial held-out precon read and the eventual 18-deck holdout are important tests of transfer. I would spend no additional games on a new generalization study before those agreed reads.

**6. The intervals describe these fitted weights. [Judged]**

There is one fit per condition and one initialization seed. The paired intervals quantify game sampling uncertainty. They cannot say how much the result would move with another fit.

The effect is sufficiently large to proceed. The next useful replication is the registered recipe on the precon pool.

# 3. What the pull does to the baseline and advantages

**Judged, with calculations on the stored traces.**

For an on-policy terminal return, subtracting a state-only baseline leaves the expected policy gradient unchanged, provided the decisions are sampled from the policy and included without action-dependent selection.

A better predictor will often reduce variance. The variance-minimizing baseline also depends on the size of the policy gradient at the chosen action, so prediction loss alone cannot establish that it is the best baseline.

With bootstrapping, the situation changes. For this project, with no intermediate reward and unit importance ratios,

\[
A_t =
-V_t+
(1-\lambda)\sum_{j=1}^{L}\lambda^{j-1}V_{t+j}
+\lambda^L Y,
\]

where \(L\) is the number of remaining choices after this one.

The current baseline is subtracted. Future predictions depend on what was played. Errors in those predictions can change the expected preference between actions.

On the 996 stored games, at λ = 0.97:

- The median direct coefficient of the final result is **0.0169**.
- At 44.5% of choices it is below 0.01.
- The RMS advantage falls from 0.1386 with the plain branch to 0.1174 with the pulled branch.
- The two estimates disagree on the sign of approximately **20.4%** of advantages.

These are unit-ratio calculations. Clipped off-policy traces can rely even more heavily on nearby predictions.

The pull penalizes genuine changes of information as well as prediction noise. Indeed, on the last choice of each seat in the fresh heuristic games, the pulled branch's cross-entropy is 0.0737 against 0.0581 for the plain branch, a deterioration of **0.0155 ± 0.0048**.

That is consistent with smoothing a real late change. It does not identify the cause by itself.

I would also call the jitter statistic a **reversal statistic**. Its interpretation as a share of noise requires assumptions about independent observation error and the underlying value process. A sequence of changing menus, hidden information, repeated representations and policy-dependent decisions need not satisfy them. A lower figure is useful evidence, especially alongside better prediction, but it cannot certify better credit assignment.

My recommendation is to retain the registered λ of 0.97 for the first calibration, report λ = 1 beside it as agreed, and revisit the trace only if the sampled gradient comparison supports doing so.

# 4. Which other outputs deserve layers of their own?

**Judged — none before the first outcome block.**

The value branch solves a genuine separation of responsibilities. The shared trunk is trained directly to choose options, while the cut value estimator previously had very limited means of aggregating the available evidence.

That argument is considerably weaker for the other outputs.

## The scorer as a whole

Ordinary options already participate in all ten transformer layers. The scorer has learned nonlinear key, query and pick-memory projections (`net.py:141–149,269–315`).

The largest fit achieves 95.1% agreement, with attack at 91.7%, target at 92.3%, payment at 92.5% and mulligan at 97.8%. Its health record ends with attention entropy 0.707, a token growth factor of 3.45 and no alarm.

The plausible limitation is **interaction after earlier picks**. The keys remain fixed throughout an answer. A further decoder layer could reconsider the remaining candidates in light of resources committed or cards selected.

**Cheapest rejection test:** split held-out errors by the first pick, later picks given a correct prefix, and complete answers. Compare with single-pick versions of the same tasks and stratify by menu size. If errors are mainly at the first pick, reject the proposed extra decoder layer.

I would also look at `zone_one`, which passes its bar at 53.6% agreement over 30,288 examples. It offers much more evidence for a representation limitation than several of the six formally failing tasks.

## The six tasks

The following figures are from `data/runs/v2-rung-46080-reads/iter-0024-whole.{txt,json}`. Training counts are the read's estimates of distinct examples encountered, calculated by `taskread.met`, rather than an exact enumeration.

| Task | Training / held-out | Agreement / prior | Diagnosis and cheapest useful test |
|---|---:|---:|---|
| `ability_one` | 13,053 / 1,319 | 78.2% / 49.7% | Ability comparisons might benefit from a context-specific query. First split surprise by callback, host and menu. Compare with a simple menu-conditioned prior and a single calibrated temperature. |
| `symbol_one` | 20,944 / 2,116 | 63.7% / 37.5% | A symbol's significance depends on the effect and its host. The loss misses its bar by only 0.0058 nats. Test recalibration on separate games and use the agreed paired play test. |
| `name` | 1,542 / 158 | 33.5% / 36.1% | The labels describe another decision. Construct the actual blind labels, separate the callbacks and test the current scorer before changing its architecture. |
| `pile` | 968 / 103 | 72.8% / 66.0% | Direct aggregation of a pile's referenced card tokens could help. First test simple pile counts and pooled card features against the existing scorer on targeted data. |
| `vote` | 843 / 74 | 74.3% / 38.9% | Only 29 held-out games. Check whether previous votes and their context are observable. Collect the already-prescribed targeted examples before considering specialization. |
| `free_cast` | 476 / 34 | 97.1% / 97.1% | One exceptional answer in the whole read. Inspect that case and collect exceptions. There is almost no evidence with which to train a private branch. |

The individual mechanisms matter here:

- In the 3d deciding subset, 383 of 384 `ability_one` choices are `chooseSingleSpellForEffect`. Four host ability keys account for 368 of those 384 choices.
- The 662 `symbol_one` choices consist of 344 type choices, 292 protection choices and 26 keyword choices.
- Of 33 pile choices, 29 share one host ability key. The piles' members are already supplied as references in the option features.
- All ten `free_cast` choices in that subset were answered yes.

Those counts came from the stored held-out frames, joined to the deciding games. They suggest cheap diagnosis by callback and host before a new architecture.

### Naming requires a correction to the record

**Read + computed.** `O-236` describes the 34% result as agreement with the blind naming teacher. `O-227`, `taskread.py:283–285` and the actual fit report contradict that description.

The 158 eligible examples are choices between card faces. The 121 actual naming asks were excluded because their stock answers read hidden cards. In the deciding subset I found 45 face choices and 42 naming asks under the same task.

ADR-0145:18–27 requires imitation from the blind teacher and a hidden-card swap test. The existing result says nothing about the ability to imitate that teacher.

There is a plausible future architectural improvement. The name candidates are outside the transformer and have no contextual interaction with one another (`encode.py:634–656`, `net.py:238–248`). A query with explicit access to visible and remembered cards, or a small candidate-to-state attention operation, could help.

First build the correct labels from the stored views. Check whether the current query and loose candidate keys can learn the teacher's simple preference order. If they can, stop there.

### A group of specialist tasks

A small shared adapter for ability and symbol comparisons might eventually be justified by conflicting gradients on the shared scorer. The current evidence does not establish such conflict. The first fit's failure was largely cured through the learning rate and task mixture, without specialist capacity.

The cheapest test would be a small residual query adapter on frozen features, with separate game splits and a calibrated shared head as the control. I would authorize that only after the task diagnosis and paired play reads show a material problem.

## Allocation

The allocator predicts whether search is worth spending, a substantially different question from which option the policy prefers. Extra aggregation is plausible here.

However, the current allocator has no v2 fitted search labels. `net.py:259–264` already gives it the state and ask. `v2-contracts.md:233–235` and `v2-source-test.md:44–46` specify its first data and recall requirements.

When Build 5 arrives, compare the existing allocator with a small head that also reads the token mean, top-two score gap, entropy and candidate summaries. Use population-weighted recall at a fixed searched share, with the uniform exploration floor.

If that simple head meets the budget, reject a transformer branch. If it falls short, determine whether the missing information concerns interactions between options before paying for extra layers.

## Outputs that do not exist yet

A hidden-card belief estimator could benefit from private layers that collect evidence across history and known cards. An action-effect predictor could benefit from candidate-conditioned attention. An option-value output would need to distinguish the consequences of actions from the strength of the position.

All three require independent evidence that their labels are reliable and that their improvement changes an acting or training decision. A frozen-feature probe against the simplest appropriate prior is the first test for each. A detached auxiliary output cannot improve the policy through representation learning, and a joined one reopens the interference problem.

I would keep these parked, consistent with `m14-plan.md:166–168` and ADR-0146.

# 5. The order I would use before the main run

The proposed order has the right broad direction. It omits several substantive steps in the agreed plan. The pinned `m14-plan.md:91–128` calls the rung and outcome calibration Build 3, and the main run Build 4.

## A. Finish the rung's actual serving policy

1. Integrate the branch, carry the fitted weights and prove policy identity.
2. Complete the third condition of the task bar. `scripts/v2_fit_read.py:8–12` expressly says the new-input gradient check is omitted.
3. Resolve naming under ADR-0145. Correct the contradictory registry entry.
4. Apply the agreed targeted-data and paired-play rules to the remaining tasks, including the 1,000-pair tests for tasks failing only the second condition.
5. Fit and record the fixed stops. Check them against stops off.

The provisional `--serve-all` result of 0.4337 ± 0.0157 is promising. The approved policy is different. In the handover check, 0.15% of answers were handed over, yet **32 of 200 games** contained a handover (`m14-running-record.md:1284–1287`).

The documents also need one explicit reconciliation. `m14-plan.md:102–105` specifies a no-handover floor read. `v2-first-rung.md:224` permits a rare task to remain with the heuristic and outcome training to start with incomplete coverage. Register exactly which policy receives the floor read, which receives the outcome games and what is claimed about coverage. Keep the served task set identical across the rung and its block comparison.

## B. Reserve the evaluation data and calibrate the actual loop

Before using new evaluation seeds, rotate O-024's seed set and bank. The current `v2_rung_play.sh:13` still hardcodes the old `20261107` base.

Reserve disjoint bases for calibration, block-end reads, source testing and closing confirmation. Start the package pins.

Generate the necessary calibration sample using:

- The actual proposed serving policy and stops.
- Temperature-one sampling.
- The agreed half heuristic, half self-play generation mix.
- The actual trainer, full precision, generation settings and storage path.

A half-and-half mix of games yields roughly twice as many self-play model seat-trajectories as heuristic-opponent trajectories. Register whether that is the intended training weight. Report the two populations separately.

Use this one calibration sample for O-235, the refusal-selection diagnostic, λ comparison, importance-ratio checks, caps, fault ceilings, timing and the value-update comparison.

The existing constants deserve attention. In the final imitation checkpoint's 80 logged gradient measurements, I found **80/80 policy norms and 80/80 value norms above the clip threshold**, with medians 2.77 and 1.81. Outcome batches consist of entire seat-games. Copying the imitation divisors and learning rate would be unjustified.

Calibrate the actual policy movement under Adam, including divergence from the generating policy, clipping frequency and entropy. A detached value branch with its own clip should not resize the policy update.

## C. Prove the machinery before committing the budget

`O-098` remains open for good reason.

Require a short, supervised shakedown of the real loop, consistent with `standing-rules.md:34–39`, that demonstrates:

- Generation, ingestion, training, evaluation and guard rollback.
- Resume and clone across generation as well as fitting.
- A changed salt changes generation and sampling.
- The longest stored positions fit within the registered memory budget.
- Checkpoint approval and last-five averaging work after the stores change.
- The rollout-truth routine produces a valid v2 bank and can be read every iteration.
- The supervisor handles interruption, stragglers and lost workers correctly.

Set caps from measured tails. Register the clock's void limit, the three fault ceilings, the undo limits and the treatment of missing games. Resolve or instrument the Java memory failures in O-234. The existing supervision items O-029 through O-033 also remain on the pre-launch path.

Price the complete loop. The throughput hold in `m14-plan.md:150` is approximately 545 games an hour using the plan's old reference rate. A generation-only benchmark cannot establish that the loop clears it.

## D. Make the registered first-rung reads

Only once the policy, stops, caps and evaluation protocol are fixed:

- Re-read both old references on the rotated bases at the calibrated caps.
- Play the 5,000-game plain floor read, with the prescribed fresh confirmation if within two standard errors of 0.40.
- Make the 5,000-game held-out precon read.
- Record value ranking and calibration against rollout truth before any outcome update.
- Establish the day-zero in-loop baseline.
- Verify served versus offline probabilities, seat conventions, faults and the appropriate adverse restatements.

These are already agreed in `m14-plan.md:99–105`. They are essential to a later claim that the outcome run improved on its own rung.

## E. Start the 9,600-game block

Register the full recipe, iteration size, update count and reuse, regularizers, guards, selection rule, plateau margin and cost forecast. Obtain the user's loop-hour cap as the plan specifies.

Continue from the last accepted state. Read the average of the last five iterations and the final iteration beside it. Preserve the same-seed paired comparison against the rung and the registered instability and loss holds.

Keep the engine source beside the climb. There is no reason here to make allocation, search or another network a prerequisite of the first block.

The default next step remains the empty-network repeat on the precon pool after the first block's discussion, as ADR-0146 specifies.

# 6. What would be costly to discover afterward?

In descending order:

1. **The filtered action distribution biased the outcome gradient.** A learning curve alone could not distinguish this from a weak policy signal.
2. **The critic learned its replay games or retained obsolete trunk features.** A final holdout cannot reconstruct the advantages that drove thousands of earlier updates.
3. **The floor, the main run and its reference used different serving permissions, stops or caps.** The expensive paired comparisons would lose their interpretation.
4. **The loop could neither resume nor average the intended sequence of states.** Retrofitting provenance is particularly difficult once stores have expired.
5. **The full loop missed its throughput or memory budget.** The existing long-trajectory example makes this a concrete risk.
6. **The recipe could not be repeated from an empty network.** The branch fitting command, selection population, selected weights, optimizer transition and outcome-loss convention need to be part of the recipe before the precon repeat.

# 7. What I checked and found sound

- The deciding 3d populations are separate from training and checkpoint selection. The training and held-out seeds are disjoint.
- The branch comparison, Brier scores, reversal statistic and paired game-clustered intervals reproduce. The primary result survives equal game weighting and matchup clustering.
- The two fitted branches receive the same draws and initialization regime. The older, longer-fitted `both` is a fair and relatively demanding reference.
- The padding exclusion in the branch's mean, the neighbour identity checks, whole-decision importance ratios and the on-policy λ-return algebra are sound in the reviewed paths.
- The final imitation checkpoint's logged gradients show the value cut working. Every inspected value-to-trunk and policy-to-value cross-family norm was zero.
- I found no direct result leakage in the inspected branch input path. The deck-record check is reassuring within its limited scope.

# 8. Comparison with the earlier reviews

I read the earlier reports after recording the findings above.

The December 25 Opus training review correctly identified winner memorization and trunk interference. The December 26 fit reviews correctly emphasized clipping, representation health and the limitations of fixed candidate keys. The new branch evidence supports keeping the policy architecture stable while giving the value estimator its own aggregation.

Astra's December 25 training review, lines 66–89, already established the naming-label problem. It deserves particular attention because the newer O-236 description has inadvertently reversed that finding.

I agree with both December 27 brainstorms about measuring the gradient by task and confidence. I give less priority to changing the trace clock now. The actual v2 trace shows relatively few within-action steps, and the repeated-deal issue weakens the evidence for a systematic play/pass distortion. The sampled calibration should decide whether further work on the clock is justified.

The three findings I would add to those reviews are the **action-dependent selection created by discarding refused draws**, the **measured change in the pull's strength under bootstrapping**, and the **existing 75,328-token outcome chunk**.

The branch has earned its place in the recipe. The next investment should establish that the recipe learns from the right actions, with a baseline that remains useful as the player changes.