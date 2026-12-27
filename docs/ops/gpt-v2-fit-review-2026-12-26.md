# GPT review, 2026-12-26: the design of v2's imitation fit

**Doc status:** record · an independent review by GPT-6.3 Astra (`codex exec`, read-only sandbox, 20:43 to 20:57) at Anvil `main` after `33692464`, with the launching session's check on top and the report unedited below the rule. Neon reviewed the same brief apart ([review](neon-v2-fit-review-2026-12-26.md)). The brief and log are in `data/runs/gpt-2026-12-26-v2-fit/`.

**Its verdict is to keep the live fit running and to commit the two larger budgets only after its first states are looked at.** The launching session agrees.

| Finding | Checked here | What was done 12-26 |
|---|---|---|
| The trunk's attention saturated by the first state | Holds, on another panel: entropy 0.15 at 4,000 steps and 0.03 at 96,000, against 0.68 to 0.76 in the trials | `scripts/v2_health.py` reads it, with an alarm; it runs on each state of the live fit |
| The first fit does not follow an option to its card; `thin` does | Holds, on other games: the first pick moved for 0.5% of card choices against 39.0% | The same script |
| The value head's gradient shares the policy's clip | Holds, by reading (`Trainer.step`) | Nothing: it changes the recipe (`O-233`) |
| A set is trained in one arbitrary order | Holds, by reading (`sources.game_record`, `imitation`) | Nothing: it changes the recipe (`O-233`) |
| The count of training examples is wrong | Holds: 9,523 where 11,520 were met | Fixed (`taskread.met`), an estimate from the passes and the share |
| A cast with a member unread can be served | Holds, by reading | Fixed |
| The bar's third condition is not read by the script | Holds; its docstring says so | Nothing (`O-233`) |
| The trunk's attention output projections still start as copies | Holds, by reading torch's `_reset_parameters` | Nothing: it changes the recipe (`O-233`) |
| Half of the largest budget's `priority` labels are never drawn | Holds, by the arithmetic | Nothing (`O-233`) |
| The two ideas for the learning rate | Agrees with the check made before the review | None is taken |

---

# Verdict

**Keep the new recipe running. Do not commit the two larger budgets to it until its first few states have been examined.** The new recipe is a substantial improvement, and there is good evidence for both its lower learning rate and its change of draw. There is much less evidence that it will remain healthy for 96,000 steps.

The first fit suffered two distinct failures.

1. **The trunk became an extraordinarily poor reader of its input.** Its attention saturated, its residual stream grew, and different tokens became nearly parallel. The failure was already present at 4,000 steps.
2. **Even a healthy trunk given the original draw was slow to learn how to connect an option to the card it names.** Thinning the common tasks produced a striking improvement in that ability.

The second finding matters particularly. It suggests that much of what looks like a limitation of the architecture is a failure to learn a useful operation that the architecture can already perform.

I would spend the next engineering effort on detecting these failures early, correcting the accounting of training examples, and improving the learning signal for sets of cards. I would keep AdamW and resist adding a sophisticated learning-rate controller.

I made the measurements below on the CPU, using saved states and streamed games. I ran no training or games and changed no files. At my last inspection, at 20:54, the live run had registered the expected recipe but had no committed state yet. **All measurements of the new recipe below are from the trial fits**, principally `thin`, whose initialization and sampling implementation differ slightly from the live code.

---

# 1. What went wrong

## 1.1 The trunk failed very early

I ran the checkpoints on the same 12 held-out opening hands. I measured the residual stream before the final output normalization, the similarity of different tokens within a position, and the attention probabilities reconstructed from each layer's queries and keys.

Attention entropy here is divided by the logarithm of the number of visible tokens, so that uniform attention scores one. The last column counts attention rows putting more than 99% of their probability on a single token. Padding is excluded.

| Fit | Steps | Final residual RMS | Mean token cosine | Attention entropy | Rows over 99% |
|---|---:|---:|---:|---:|---:|
| Fresh current initialization | 0 | 1.03 | .658 | .990 | 0% |
| First recipe | 4,000 | 35.9 | .9966 | .158 | 59.9% |
| First recipe | 8,000 | 62.8 | .9963 | .134 | 50.0% |
| First recipe | 32,000 | 197.2 | .9976 | .108 | 67.3% |
| First recipe | 96,000 | 405.9 | .9985 | .046 | 74.8% |
| `lr1` | 4,000 | 5.45 | .823 | .776 | 1.3% |
| `lr1-init` | 4,000 | 1.88 | .734 | .783 | 1.1% |
| `lr1-init-on` | 8,000 | 2.03 | .770 | .737 | 0.9% |
| `thin` | 4,000 | 1.70 | .609 | .792 | 0.3% |

These are small, matched diagnostic samples, not estimates of the distribution over all positions. The differences are large enough to be decisive on those positions.

The damage extends well beyond growing activation norms. At 96,000 steps the median difference between the largest and smallest attention logits on these hands was **283**. At `thin` it was **5.1**. Most of the old network's attention had effectively become hard selection, with very little gradient available to change what it selected.

The old network still learned useful shortcuts. Its overall held-out whole-answer agreement was 86.6%, and its training surprise continued falling. Its last 4,000 steps averaged 0.356 nats per pick, against 0.518 in the first 4,000. Neither figure establishes that it learned to read a board.

**My inference:** the original rate and short warm-up allowed the attention and residual branches to grow into a regime from which the optimizer never recovered. Pre-normalization makes it possible for a network in this condition to remain numerically finite and to improve its loss for a very long time.

The trials identify the rate **and warm-up together**. They do not isolate the two. The healthy `lr1` state is strong evidence that separating the initial layers was unnecessary to avert the early failure. I would nevertheless keep the smaller residual initialization as cheap insurance.

There is a minor implementation detail in `net.py:134`. PyTorch's installed `MultiheadAttention._reset_parameters()` resets the input projection but leaves the output projection's weight alone. Thus the attention output projections still start as scaled copies. I measured mean adjacent-layer weight cosine of .548 for those projections in `lr1-init` at 4,000 steps, against .0004 for the input projections. Explicitly reset the output projections next time. This is a small cleanup, with little evidence that it matters to the result.

## 1.2 The network largely ignored which card an option named

This is the most informative experiment I made.

I streamed 32 held-out games and selected 118 decisions across `zone_one`, `entity_one`, `scry`, `target` and `attack`. Each had at least two open card options identified by references, with different visible card names.

I rotated the card-name rows among those referenced card tokens, leaving the options, pointers, other card fields and rest of the position fixed. I then read the first pick again. This is a sensitivity test. The altered positions need not be legal positions.

| Fit | Top card changed | Mean change in probability distribution¹ |
|---|---:|---:|
| First recipe, 4,000 | 3 / 118 | .0031 |
| First recipe, 96,000 | **0 / 118** | **.0025** |
| `lr1-init-on`, 8,000 | 13 / 118 | .0248 |
| `thin`, 4,000 | **54 / 118** | **.1852** |

¹ Total variation distance, conditional on the eligible card options.

I also measured whether an option's attention went to the particular card it referenced. For each head I averaged the attention to the right card and to the other cards on the same menu.

- The best matching head in `thin` put **90.5%** on the right card and **0.43%** on an average other card.
- At 8,000 steps of the healthier full-mix fit, the best separation was 20.4% against 5.5%.
- At 96,000 steps of the first fit, even the best separation was only 2.46% against 2.01%.

This is direct evidence that `thin` has learned a reusable operation the old fit lacked. It also explains why the improvement can be abrupt when the draw changes.

An option for a land to fetch, an attacker or a card to scry away is frequently little more than a reference. A network that cannot follow references is reduced to learning from the menu, the question, and incidental correlations with the pointer codes.

This fits the full held-out results.

| Task | Network agreement | Prior | Network surprise² | Prior surprise² |
|---|---:|---:|---:|---:|
| `mulligan` | 71.0% | 71.0% | .594 | .602 |
| `zone_one` | 19.0% | 18.5% | 2.145 | 2.142 |
| `entity_one` | 34.9% | 34.2% | 1.391 | 1.387 |
| `scry` | 65.8% | 67.6% | .740 | .753 |

² Nats per answer, counting sets in any order.

`zone_one` has a statistically detectable but practically negligible agreement lead. Its surprise is worse than the prior's.

**Recommendation:** make the reference-following experiment a permanent diagnostic. It requires a few hundred forward passes, no training and no new games. It is much more informative than checking whether some gradient reached a pointer embedding.

## 1.3 Mulligan is a separate, particularly good test

I constructed a deliberately simple reference. I counted lands in the acting player's visible hand using the front-face type in the existing card texts. I estimated the probability of keeping at each land count from the first 512 training games, with one pseudocount for each answer.

On **all 12,975 held-out mulligans**, this gave:

| | Agreement | Surprise |
|---|---:|---:|
| Task prior | 71.03% | .602 |
| First fit, 96,000 steps | 71.03% | .594 |
| Land count alone | **86.17%** | **.351** |

The first fit had drawn 133,350 mulligans. It rejected **none of the 3,759 hands the teacher rejected** in the held-out read.

The improvement under thinning is real but incomplete. I separately read 355 mulligans from held-out games 64–191.

| Fit | Agreement | Surprise | Teacher rejections identified |
|---|---:|---:|---:|
| First recipe, 4,000 | 72.1% | .603 | 0 / 99 |
| First recipe, 96,000 | 72.1% | .596 | 0 / 99 |
| `lr1`, 4,000 | 72.1% | .596 | 0 / 99 |
| `lr1-init`, 4,000 | 72.1% | .608 | 0 / 99 |
| `lr1-init-on`, 8,000 | 72.1% | .582 | 0 / 99 |
| `thin`, 4,000 | **74.6%** | **.523** | **11 / 99** |

`thin` gave hands with zero, one and three lands mean keep probabilities of .494, .695 and .857 respectively. The old final fit gave .673, .707 and .708.

So `thin` has begun learning a relationship with land count. There is considerable work left. The live fit might finish it, or might settle for this partial rule.

**Recommendation:** keep this reference indefinitely, including its breakdown by land count. It costs almost nothing to compute, and is a stronger test of learning than the present prior. It should be a diagnostic alongside the registered bar.

---

# 2. The optimizer and schedule

## 2.1 Keep AdamW. Fix what the clip couples together.

The loss implementation is mathematically sound for imitation. In `sources.py:219,289`, the detached direction produces exactly the ordinary cross-entropy gradient on the open logits. The scalar called `policy` is a surrogate whose displayed value has no useful interpretation. The logged NLL is the quantity to watch.

Summing over chunks before the optimizer step is also correct.

The constants of 64 at batch 256 give roughly four times the corresponding per-decision mean gradient, with additional weight from answers containing several picks. Adam largely cancels a common constant scale. The interaction with clipping is much more important.

| Fit | Steps clipped | Median pre-clip norm | Maximum |
|---|---:|---:|---:|
| First recipe | 95,949 / 96,000 | 2.49 | 630 |
| `lr1` | 4,000 / 4,000 | 3.65 | 46 |
| `lr1-init` | 4,000 / 4,000 | 3.24 | 25 |
| `thin` | 4,000 / 4,000 | 4.27 | 891 |

Clipping is effectively a routine normalization of each batch. The healthy trials clip at least as often as the failed fit. Clip frequency alone would be a terrible failure alarm.

There is a more specific defect in `train.py:511`. Although `value_stopgrad` cuts the value loss from the trunk, the value gradient participates in the **same global clip**. A difficult value batch can therefore shrink the policy gradient before it enters Adam's moments.

I computed the ratio of the existing policy gradient multiplier to the multiplier from clipping the policy alone, from the saved family norm rows. In the old final iteration its median was .877, and its tenth percentile was .771. In `thin` they were .936 and .738. The value head influences policy training appreciably despite the detach.

**Change for the next recipe:** clip the detached value head separately, or postpone its fit. Keep the policy clip initially. This takes a few lines and gives a cleaner experiment.

I would eventually express the imitation losses as sums divided by the registered batch size and rescale the clip accordingly, simply for interpretability. Changing the divisor alone would be a poor experiment.

Keep the default betas and zero weight decay for the present comparison. The available evidence does not justify tuning either. Modest decoupled weight decay on matrices is worth testing if the new states show sustained weight growth or a widening train–validation gap. It is a weak remedy for an attention collapse already visible at 4,000 steps.

## 2.2 What should determine the learning rate?

**Use the optimizer step and the planned duration of the fit.** Keep one schedule for all three budgets.

My baseline is the registered 1,000-step linear warm-up to 1e-4 and a hold. For the next matched experiment I would try a hold followed by a simple linear cooldown over the final 15–20% of steps. That preserves most of the time available to discover operations such as reference matching and allows smaller final adjustments.

A cosine decay is a reasonable conventional alternative for a known training horizon. I prefer the late cooldown here because the rarer tasks are still developing capabilities well into the run. Inverse-square-root decay is useful when the horizon is unknown, which is not the case here.

I would first compare the saved last state with a short average of recent states, already supported by `average.py`. That can reveal whether late optimization noise is costing accuracy before spending another fit on a schedule comparison. Keep the registered last state as the official result.

### The two proposed controllers

| Proposed signal | Assessment |
|---|---|
| **Value head or critic** | Reject as a learning-rate controller for imitation. The head is detached, learns a different target, and sees highly correlated copies of game outcomes. Its apparent improvement can come from recognizing winners or late boards. The failed fit finished with held-out value cross-entropy .653 and Brier .230 while completely missing mulligan rejections. |
| **Extreme weights relative to the mean log-weight** | Reject as a stepwise controller. Signed weights require an arbitrary convention for zeros and signs. The smallest magnitudes are dominated by near-zero crossings and tensor size. Different parameter families have different natural scales. A uniform multiplication of a matrix leaves the centered log-magnitude distribution unchanged, though it can radically increase the attention logits. |

The latter objection is visible in the saved states. For the first layer's input projection, the maximum log-magnitude minus the mean log-magnitude was approximately 2.03 at 4,000 steps and 2.42 at 96,000. Over the run the trunk's median input-projection RMS went from .035 to .091, and the residual RMS on the opening hands went from 36 to 406. The proposed statistic misses much of the movement that matters.

### Signals I would actually use

I reconstructed the Adam update from saved first and second moments, including bias correction. The median update-to-weight RMS ratio for the attention input projections was about .00120 in the failed 4,000-step state and .00071 in the failed final state. The healthy `thin` state was .00077. Even this more directly relevant optimizer statistic cannot diagnose the failure by itself.

I would log it by matrix family, alongside attention entropy and residual magnitudes. For the actual control decision I would use:

- **An emergency guard** on sustained attention saturation together with excessive residual growth or disappearing option sensitivity.
- **A slower quality check** on fixed development examples, using per-task surprise relative to the reference, with a separate read of the uncommon answers.

The old fit would have tripped the emergency guard at its first state. I would stop that arm, restore the last healthy state if available and lower the peak rate substantially. With no healthy state available, restart. Merely cooling the already failed 96,000-step network is unlikely to recover the lost learning time.

That keeps the ordinary schedule repeatable. It also avoids paying for a noisy, path-dependent controller on every step.

---

# 3. The draw and the three budgets

## 3.1 What thinning actually buys

The old fit's counters give 74.24% `priority` and 12.09% `pay`. Together they account for 86.33% of decisions.

With the new acceptance probabilities, the expected fraction retained is

\[
r=0.15(0.7424)+0.30(0.1209)+(1-0.7424-0.1209)
  \simeq 0.2843.
\]

At a fixed number of optimizer steps the effect is therefore:

| Task | Old batch share | New expected share | Draws relative to old fit |
|---|---:|---:|---:|
| `priority` | 74.24% | 39.17% | 0.53× |
| `pay` | 12.09% | 12.76% | **1.06×** |
| Everything else | 13.67% | 48.07% | **3.52×** |

The actual 4,000-step trials confirm this. `priority` went from 760,475 to 401,006 draws. `pay` went from 124,224 to **130,612**. Mulligans went from 5,508 to 19,560.

`pay` is thinned within a pass but gains examples per optimizer step. Its early accuracy can still suffer from competition for capacity, the altered gradients and the different distribution of games.

This also makes the original explanation of scarcity more precise. An old batch had an expected 1.39 mulligans and 0.95 scry decisions. Under thinning those become 4.89 and 3.33. Learning a common operation across many card-selection tasks receives dramatically more consistent support.

The two draws optimize different objectives. That is a legitimate decision to make when the goal is competence across tasks.

## 3.2 The budget comparison changes substantially

The first fit drew 24,576,000 decisions and ended four full passes plus about six of 45 blocks into the fifth. That implies approximately 5.94 million eligible decisions in the smallest budget.

Using its measured task mix and scaling the corpus with game count gives the following estimates. They are projections, with game length and task mix assumed similar across the nested budgets.

| Games | Original passes | New passes | Expected `priority` exposures per label | Expected `pay` exposures per label |
|---:|---:|---:|---:|---:|
| 11,520 | 4.14 | 14.54 | 2.18 | 4.36 |
| 23,040 | 2.07 | 7.27 | 1.09 | 2.18 |
| 46,080 | 1.03 | 3.64 | .55 | 1.09 |

The `Stream` implementation draws a fresh Bernoulli subset each pass. Consequently, even the number of **distinct** labels seen changes.

| Games | Approximate `priority` labels seen at least once | Approximate `pay` labels seen at least once |
|---:|---:|---:|
| 11,520 | 91% | 99% |
| 23,040 | 69% | 92% |
| 46,080 | 44% | 72% |

The largest fit will leave more than half of its available priority decisions untouched while reading almost every mulligan three or four times.

Equal steps remains a useful comparison of the return from buying more games at a fixed training budget. It cannot establish that the extra games contain no useful information if the two larger budgets read level. They may need more training to exploit it.

There is also a cost in the reader. `stream.py:197` filters **after** encoding the examples. The reader must encode about 3.5 times as many raw decisions per retained decision. `thin` also had 1.173 picks per decision against 1.049 in the original first iteration, so even the model's workload changes.

**Recommendation:** retain matched steps and report distinct exposure, passes, picks, wall time and train–held gaps by task. Include a read at matching numbers of passes where the saved states permit it. That is a secondary comparison available without another training run.

## 3.3 A general rule for the draw

I would use **capped square-root sampling**, based on frequencies estimated once from the training corpus.

For task frequency \(p_t\), accept each example with probability

\[
a_t=\min\left(1,\sqrt{\frac{c}{p_t}}\right).
\]

Rare tasks are kept in full. Above the threshold, the number drawn grows with the square root of the task's frequency.

Choose the single constant \(c\) by specifying the total retention fraction or the desired number of passes over the smallest budget. Freeze the resulting rule for all three fits. There is no hand-selected task list.

At the current retention fraction, the old fit's frequencies give \(c \simeq .01644\).

| Task | Present acceptance | Square-root rule |
|---|---:|---:|
| `priority` | .150 | .149 |
| `pay` | .300 | .369 |
| `attack` | 1 | .835 |
| `target` | 1 | .846 |
| Other tasks | 1 | 1 |

The current shares are quite close to this general rule. I see no compelling reason to disturb the live experiment. The general rule earns its place when moving to a pool with different frequencies.

I would avoid equalizing all 34 tasks. There are tasks with a few hundred distinct examples and tasks whose labels are essentially constant. Giving each the same batch share invites memorization and wastes updates.

One further improvement, if coverage matters, is a deterministic rotating subset for the common tasks, exhausting a shuffled list before repeating its examples. That would increase distinct coverage at the same draw count. It requires more care with resumability than the present Bernoulli rule.

---

# 4. The network and the loss

## 4.1 The weakest part is the route from a card to its use

`encode.py` and `net.py:205` describe an appealingly general representation. The field paths are hashed, typed payloads are bound to their paths, and the resulting leaves are summed and normalized per token.

That simplicity comes at a price. A card's identity, its location, a random pointer, and several numerical fields all compete inside one sum. The network must first learn how much each source matters, then learn to extract and combine them.

I measured the variation in bound leaves over 512 card rows and pointer codes. The figure is the RMS spread about each feature's mean.

| Fit | Card-name leaf | Self-pointer leaf |
|---|---:|---:|
| Fresh initialization | .00025 | .0699 |
| `lr1-init`, 4,000 | .0249 | .0604 |
| `thin`, 4,000 | .0200 | .0846 |

At initialization, changing the pointer has roughly **280 times** the effect of changing the card name by this measure. The text embeddings are unit-normalized, the pointer codes are ordinary Gaussian vectors, and the two routes have quite different projections.

The network learns to compensate. Nevertheless it has to learn against a very unfavorable starting scale.

**Cheapest architecture experiment:** normalize the projected payloads by kind before binding, with comparable initial scales for card, ability, number and pointer payloads. This is a small change to `tokens()`. Test it on the same early diagnostics, including the ability to follow pointers. Excessive suppression of pointer identity would be harmful.

**The architectural change I would most like to test:** give a referenced option a direct path to the visible card token it names. Gather the referenced token's input representation and add a learned projection to the option, retaining the pointer and the ordinary attention path. This is cheap compared with another transformer layer, and it explicitly supplies an operation that otherwise has to emerge from the training mix.

The `thin` attention measurements show that the existing model can learn this operation. The experiment would establish whether making it cheap frees capacity or accelerates learning elsewhere.

## 4.2 Weighing a hand or a collection of cards

There are three different aggregation problems here.

- **Counting.** Attention computes weighted averages. Counting lands in seven cards embedded among a much larger collection of board, history and unplaced-card tokens requires identifying the relevant subset and recovering its composition. A small sum-pooled representation of the acting player's visible hand is a reasonable experiment if mulligan stalls. A public card-type feature derived from the existing card table is another cheap test.
- **Comparing candidates.** Ordinary candidates participate in the trunk, which permits rich interactions. The key–query dot product is a reasonable final scorer. The loose name candidates do have a real limitation because they never see one another, but that is peripheral to the present failures.
- **Choosing several cards together.** The trunk is run once. Later picks alter the query through a summed memory and count. Candidate keys remain fixed. This puts much of the burden of representing complementarity, resources already committed and remaining needs on a single query vector.

I would keep the ten-layer trunk and its width. There is no convincing evidence of insufficient size. If the new fit has good first-pick scores and deteriorates sharply on later picks, I would next test a small attention layer over the remaining options conditioned on picked cards, before considering a larger trunk.

## 4.3 The set loss teaches an arbitrary order

This is the most questionable part of the imitation objective.

`sources.py:153` sorts the teacher's picks for a set into the view's order. Every subsequent step is trained against one particular remaining card. The network receives a penalty for choosing another card in the teacher's set first, even though the final answer could be exactly right.

The held-out read already quantifies how much surprise disappears when any remaining correct card receives credit.

| Task | Ordered surprise | Any-order surprise | Difference |
|---|---:|---:|---:|
| `attack` | 1.775 | 1.004 | .771 |
| `cost` | 2.676 | 1.962 | .715 |
| `entity_set` | 2.003 | 1.746 | .257 |
| `scry` | .831 | .740 | .091 |

Some difference is inevitable when more than one pick is acceptable. These figures do not measure how much accuracy a loss change would recover. They show the scale of the discrepancy between training and judgment.

I would test the following loss for unordered sets. At each teacher-forced prefix, let \(R\) be the still-open members of the teacher's set that remain to be picked. Use

\[
-\log \sum_{i\in R} \pi(i)
\]

and train the stop normally once the set is complete.

This can be implemented in the existing direction machinery by replacing the one-hot target with the detached policy renormalized over \(R\). Keep the chosen teacher prefix legal. Ordered tasks retain their existing objective.

This is a relatively inexpensive experiment. It aligns the local training objective with the existing `surprise_any` read. It is still a prefix-based approximation to the likelihood of an unordered answer. Exact marginalization over all possible orders would be much more expensive.

I would also log loss by answer length. `thin` contains a step with 528 picks, 9.51 nats per pick and a gradient norm of 891. Long decisions can dominate an entire update before clipping. Investigate the actual examples behind such spikes before introducing length normalization or caps.

---

# 5. Judgment and an alarm within the first hour

## 5.1 The existing read could have shown it

Yes. The whole-answer prior comparison, uncommon agreement, and the absence of mulligan rejections would have exposed the behavioral problem early. The first 4,000-step state took 1,173 seconds of recorded training time.

A full held-out read is unnecessarily expensive for this purpose. Also, the current bar answers whether a task is fit to serve. It does not distinguish a slow learner from a network with a broken representation.

I would register a small, fixed development read and run it at 1,000, 4,000 and 8,000 steps, then at every committed state. An external reader of the existing 4,000-step states is already sufficient to catch the observed failure within an hour at the measured training rates.

### Proposed checks

| Check | What to measure | What the failed fit would have shown |
|---|---|---|
| Trunk health | Residual RMS by layer, normalized attention entropy, fraction of saturated rows | RMS 35.9 and entropy .158 at 4,000 |
| Reference following | Matching attention and response when visible card names are exchanged | 3 of 118 top-card changes at 4,000 |
| Hand composition | Keep probability by land count, rejection recall and NLL | No rejected hands, virtually flat probabilities |
| Behavior by task | Whole-answer NLL, agreement, uncommon agreement, first and later picks | Strong common tasks concealing weak card decisions |
| Optimization | Pre-clip norms, family update ratios, value contribution to clipping, largest-loss examples | Frequent clipping and intermittent large spikes |
| Generalization | Same small read on fixed training and development examples | Distinguishes failure to learn from memorization |

For this network I would start with an alarm if normalized attention entropy falls below .3 **and** final residual RMS exceeds 10 on the fixed opening-hand panel, sustained across two probes. Those thresholds are provisional, chosen from the separation measured here. They should be recorded before the next fit.

One saturated head can be an excellent pointer reader. The alarm should concern widespread saturation and loss of useful discrimination.

Use a separate development subset for repeated decisions about the recipe. Preserve the registered 4,608-game read as the comparison of record.

## 5.2 The training-count gate is incorrect

`scripts/v2_fit_read.py:50` computes

```python
trained = decisions // (pass_number + 1)
```

The comment says this counts each example once. It does not.

The first fit entered five passes and completed about 4.14. Its `play_or_draw` count was 47,618. The read reports 9,523 training examples, although the 11,520 games had already been traversed four complete times.

With thinning, the calculation returns the average accepted count per begun pass. That can be very different from the number of distinct examples ever seen. A task accepted at .15 on each of 14 passes can have about 90% of its examples seen at least once.

This error is conservative for the count floor under the current ordinary stream, but it can prevent a qualifying task from being approved. I found no reason to attribute the four main failures to it.

**Fix:** count distinct accepted `(game, seat, ask)` identities. For unthinned tasks after a complete pass, one corpus census suffices. For thinned tasks, reconstruct the deterministic selections or maintain a compact bitmap. The original draw can be reconstructed from its salt, pass, block and order without repeating optimization.

This can be corrected for the live run's last state.

## 5.3 The serving bar has gaps

The first result was **six learned tasks and one copied task**, reduced to five playable tasks because `pay` and `mode` were withheld with the failed members of the cast.

I agree with withholding the entire cast. Two details need attention:

- The registered third condition, that the new inputs receive gradients, is explicitly omitted from `v2_fit_read.py`. `serve.approved` consumes the resulting `plays` directly. Make the third check an explicit prerequisite of approval. Add actual input-sensitivity checks beside it.
- `taskread.approve` checks failed members of `CAST` present in the read. An entirely absent member does not enter the failed list. Require the whole group to be present and cleared.

Both are inexpensive evaluation changes. Neither requires retraining.

I would keep the registered prior and threshold for the present comparison. Fitting the prior on the held-out set is deliberately conservative for surprise, and the paired game-level agreement bound is sensible. It is important to recognize that the prior is a fitted reference, not an independently evaluated baseline. Its weights are estimated from the same labels on which the agreement bound is calculated.

The half-surprise rule is also demanding. The land-count reference reaches .351 against a cutoff of .301. It would fail despite achieving 86.2% agreement. That is a good reason to retain the planned paired play tests for tasks with defensible alternative answers.

---

# 6. What else I would ask

**How much of the network's apparent competence survives its own earlier mistakes?** The held-out read uses teacher-generated positions. A network making its own priority decisions reaches different payment, combat and recovery positions. Measure whole casts completed successfully, rollback and fallback rates, and the first point at which the model's play diverges badly. The 1,000-game play is important for this reason.

**How much of the answer is identifiable from the view?** The exclusion of hidden-information labels is appropriate. There can still be arbitrary tie-breaking, reliance on internal ordering, and strategic choices the view cannot determine. Compare identical or equivalent observable decisions, and report disagreements between acceptable choices separately from strategically bad choices.

**Does the small budget memorize its cards and decks?** Fourteen passes over the uncommon tasks make this a serious possibility. Separate performance on frequent and infrequent cards, commander pairs, and uncommon board situations. The held-out seeds test new games from the same pool. They give limited evidence about transfer to new decks.

**Is the budget comparison measuring what the owner cares about?** `priority` and `pay` make up 86.31% of the held-out decisions. The registered half-percentage-point equivalence interval can conceal substantial changes in combat and card selection. Keep the registered criterion and add a task-balanced summary, a cast-completion summary, and the list of material regressions. A single seed cannot estimate optimization variance.

Finally, I would measure value calibration on its intended use distribution before outcome training. Thinning changes which positions the value head sees, and repeated terminal scores from a long seat-game are numerous correlated labels. The value head deserves its own assessment.

---

# 7. Agreement and differences with the running record

I wrote down the findings above before reading the 12-26 entries from 19:15 onward.

I agree with the record's diagnosis of early trunk failure, the improvement from the lower rate and longer warm-up, and the importance of reducing common-task dominance. Its mulligan-only experiment strengthens the conclusion that the existing input contains sufficient information to learn that task.

I differ in four respects.

- I would describe the trunk failure more specifically as widespread attention saturation and loss of discrimination. The measured inability to follow a card reference is especially strong evidence.
- The copied initialization is largely acquitted by `lr1`, but the current initialization still leaves the attention output projections as scaled copies.
- The record says both common tasks learn slower by the step. Its accuracy measurements support concern about both. Only `priority` actually receives fewer training draws per step. `pay` receives slightly more.
- I am less ready to call the problem cured. The trial gives convincing evidence of a newly learned reference-matching operation. Mulligan rejection recall remains poor, and no trial establishes stability over the full horizon.

The record's reported 17.94% win rate when serving the failed fit on every task is consistent with the behavioral failure. I would treat that as evidence of the cost of the problem, without using it to infer which individual task caused how much of the loss.

---

# 8. Changes ranked by worth for cost

**Last state** means the change can benefit the live fit without repeating its training. **New fit** means it changes the training trajectory and should be compared as a separate recipe.

| Rank | Change | Cost | When |
|---:|---|---|---|
| 1 | Add the small fixed health and behavior read, including reference following and land-count sensitivity | Low | **Live states and last state** |
| 2 | Correct distinct-example counting and enforce all serving conditions | Low to moderate | **Last state** |
| 3 | Report actual passes, distinct coverage, task-balanced quality, uncommon answers and train–held gaps | Low to moderate | **Last state** |
| 4 | Keep the new rate, warm-up and thinning across matched budgets if the early health checks pass | No additional training cost | **Live recipe** |
| 5 | Compare a short average of late checkpoints with the registered final state | Low, plus evaluation | **Last state** |
| 6 | Separate clipping of the detached value head, log relative updates and identify extreme-loss examples | Low | Logging partly retrospective, clipping needs **new fit** |
| 7 | Train unordered sets with credit for any remaining correct pick | Moderate | **New fit** |
| 8 | Test balanced payload scales, then a direct visible card-to-option connection if needed | Low code cost, trial training | **New fit** |
| 9 | Replace named thinning shares with capped square-root sampling when changing pools | Low | **New fit** |
| 10 | Test a late linear cooldown, especially if late checkpoints fluctuate or overfit | Low code cost, matched comparison | **New fit or separate continuation** |
| 11 | Change the pick-memory architecture, add special hand pooling or tune weight decay | Moderate | **New fit**, conditional on residual failures |

I would leave the critic-controlled rate and the extreme-log-weight controller off this list. Neither earns its complexity from the failure we can measure.

**The decisive next question is whether the live fit retains the card-reference matching that `thin` discovered, while progressing from a weak land-count response to actual mulligan decisions.** Those two checks will tell you considerably more about the value of the next 90,000 steps than another fall in aggregate training loss.
