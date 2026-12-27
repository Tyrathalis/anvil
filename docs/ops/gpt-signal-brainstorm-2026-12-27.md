# GPT brainstorm, 2026-12-27: more learning signal per game

**Doc status:** record · an independent brainstorm by GPT-6.3 Astra (`codex exec`, read-only sandbox, 12:45 to 12:49), with the launching session's check on top and the report unedited below the rule but for its links' roots. Neon answered the same brief apart ([report](neon-signal-brainstorm-2026-12-27.md)). The brief and log are in `data/runs/gpt-2026-12-27-signal/`.

**Its verdict is to keep the first outcome block as registered, and to put the research budget on cheaper comparisons between actions.**

**What both say, each on its own.** The limit is the credit of one result shared by hundreds of decisions, with a signal that shrinks as the policy climbs. The trace should not count its steps in single answers. A pair of options needs few rolls and many positions. Lookahead's second roll buys little.

| Claim | Checked here | Stands? |
|---|---|---|
| The trace steps λ at every answered ask with more than one answer, the parts of a cast among them | Read in `anvil/v2/sources.py` (`vtrace`) and `train.py` (`lam` 0.97) | Holds. A forced ask is skipped. |
| 379.7 `priority` examples a game are both seats' | Neon's reading, by the count of mulligans and of play-or-draw | Not recomputed. The brief said "one seat" and was likely wrong. |
| Sharpening alone has a detectable outcome gradient at the plateau, +0.0637 ± 0.0215 | Read in the [M13 record](../design/m13-running-record.md), 12-11 | Holds |
| Two rolls agree in sign on 90.6% of pairs; about 80% of the movement is where the search would not have acted | Read in the [pilot](../design/v2-lookahead-pilot.md) | Holds |
| The second lookahead round ran on values that had not moved, correlation 0.999 | Read in [round 2](../design/v2-lookahead-round2.md) | Holds |
| The gains named in signal per hour | Marked as judgment by both | Not measured |

Nothing is built or changed by this review. The items it raises are in `O-235`.

---

# Anvil — getting more learning signal per game

## Ranked shortlist

I would keep the outcome run, make its gradient cheaper and more trustworthy, and put the largest research bet on **buying more comparisons between actions, at less cost per comparison**.

| Rank | Idea | Expected return | Cheapest rejection test |
|---|---|---|---|
| 1 | Make lookahead a cheaper, broader teacher | 1.2–1.4× teaching efficiency **[J]** | Reuse the pilot's individual rolls |
| 2 | Spend backward passes where the policy gradient lives | 1.1–1.4× outcome learning per hour **[J]** | Subsample recorded gradients |
| 3 | Bootstrap on a clock that understands Magic | Potentially substantial reduction in gradient bias at similar cost **[J]** | Recompute returns on the old games |
| 4 | Learn a few directions of improvement from outcomes | Possibly several times the statistical power in those directions **[J]** | Recover a known improvement from old sampled games |
| 5 | Buy many shallow paired experiments instead of precise answers to a few | About 2× information per rollout budget under favourable assumptions **[C]** | Thin the existing paired rolls |

**Figure key throughout:** **[D]** read from a document or recorded result, **[C]** calculated here, **[J]** judgment, including proposed test budgets and thresholds. The efficiency estimates are for the affected training activity. They are not forecasts of proportional win-rate gains.

## 1. Make lookahead a cheaper, broader teacher

This has the best evidence that there is anything worth buying.

The old search's two rolls agreed on the sign of option differences 90.6% of the time, with estimated two-roll reliability 0.90 **[D]**. About 80% of the teacher's probability movement came from windows where search would *not* have overridden the policy **[D]**. An older comparison with end outcomes found a slope of +0.351 ± 0.073 below the acting threshold, against −0.061 ± 0.110 above it **[D]**. The latter is an exploratory finding with substantial uncertainty.

I would try **one paired shallow roll per candidate, covering more positions**, with the existing anchored soft target. Keep the allocator's uniform sampling floor. Test the cheap version before investing further in predicting exactly where a large override will occur. A second roll could eventually be reserved for ambiguous cases, but I would start with the simpler constant count.

**Size and cost.** The old generation cost 3.3 hours searched and 1.0 plain, with 0.6 for fitting **[D]**. Halving the incremental generation cost would make a round 2.75 instead of 3.9 hours **[C]**. Under independent equal-variance roll noise, reliability falls from 0.90 to 0.818 **[C]**. That gives roughly 1.29× reliability-weighted examples per training hour **[C]**. Fixed copy costs and correlated errors could erase part of this. Small additional trainer work once Build 5 exists **[J]**.

**Bias.** Both rolls share the same mistaken value function. Even perfectly repeatable lookahead can teach the wrong answer. One noisy roll followed by exponentiation can also exaggerate accidental winners.

**Kill test.** On the existing pilot, use 20,000 searched windows **[J]**, split by game. Construct the one-roll target, evaluate its movement against the other roll, reverse the rolls, and compare with the two-roll fit using held-out games and the existing end-outcome ranking data. Match the policy divergence. Drop the cheap version if it preserves under 80% **[J]** of useful held-out movement, or measured end-to-end round cost exceeds 85% **[J]** of the original. Budget 0.5–1.5 hours **[J]**, no new games initially.

The eventual strength comparison remains essential. The first distillation gained +0.78 ± 0.27pp across four bases and +0.42 ± 0.38pp on the fresh two **[D]**. I would budget for a modest gain and regard compounding as unproved.

[Lookahead pilot](../design/v2-lookahead-pilot.md) · [Ranking measurements](../design/m13-prescoping-measurements.md) · [Second round](../design/v2-lookahead-round2.md)

## 2. Spend backward passes where the policy gradient lives

Anvil already discovered a version of this in imitation. Priority and payment made up 87% of examples **[D]**. Thinning them markedly improved learning of other tasks. The outcome case deserves a more careful version because changing the sampling distribution can change the game objective.

Compute the complete trajectory's returns and current probabilities. Then sample decisions for the expensive policy backward pass in proportion to a cheap estimate of their gradient magnitude:

\[
|A_t|\;\|\mathbf e_{a_t}-\pi_t\|_2.
\]

Keep a sampling floor, retain whole decisions, and divide each retained contribution by its inclusion probability. Use the existing constant normalisation. Keep the value fit and regularisers correctly weighted. A confidently predicted action usually contributes little, while a surprising action can be important even at a low-entropy decision.

This is ordinary importance sampling applied to computation. It requires no new game labels.

**Size and cost.** If half the whole loop is avoidable backward work and half of that can be removed, the speedup is 1.33× **[C]**. The actual fraction is unknown. The imitation fit's throughput is encouraging but does not measure the outcome trainer. Moderate Python work, particularly avoiding a second expensive forward pass **[J]**.

**Bias.** Inverse-probability weighting preserves the expected gradient conditional on the recorded batch. Clipping those weights, thinning the trace itself, or discarding surprising passes would introduce bias. The score-space norm is only a proxy for trunk-gradient magnitude.

**Kill test.** Use 512 sampled games from the copying network during calibration **[J]**. Compare the full gradient with repeated half-budget subsamples, including uniform sampling, on identical batches. Measure wall time times game-clustered gradient variance, with the means checked for agreement. Reject unless that product falls at least 15% **[J]**, with no major task's variance doubling **[J]**. Budget 1–2 additional hours **[J]**. Existing stores can screen the concentration of the score-space proxy first.

This is the idea I would most like to have available during the initial climb. Its economics improve if v2's larger decision surface makes training expensive.

[First rung](../design/v2-first-rung.md) · [M14 record, December 26](../design/m14-running-record.md) · [Training contract](../design/v2-contracts.md#44-the-training-sources-interface-o-079)

## 3. Bootstrap on a clock that understands Magic

The unit in which λ is applied deserves as much attention as λ itself.

At λ = 0.97 **[D]**, the half-life is 22.8 trace steps **[C]**. An outcome a hundred steps away receives a direct coefficient of 0.048 **[C]**, before importance-ratio truncation. A complicated cast can use more of this horizon than a substantial change in the board.

The old critic's most informative failure was a pass that appeared to lose value, followed by recovery within a few windows. A short bootstrap kept the apparent mistake. v2 introduces additional intermediate decisions, although it already skips forced answers in the trace.

I would try a **minimum bootstrap distance**. For each decision, take the actual intervening transitions through the next few decisions before allowing the usual λ mixture. A second implementation, if warranted, would bootstrap only at settled positions following resolution or a phase boundary. Preserve all intervening action probabilities and off-policy corrections.

**Size and cost.** I would first try a minimum of five decisions **[J]**, since the historical pass disturbance had largely recovered by then **[D]**. A useful result would halve the measured transient bias while adding under 25% gradient variance **[J]**. No dependable strength estimate. Small return-calculation change, negligible recurring game cost **[J]**.

**Bias.** The later estimate can still be wrong. Longer returns increase noise, and a policy-dependent stopping boundary requires careful accounting.

**Kill test.** Reuse the 3,839 old on-policy games **[D]**, comparing ordinary λ, delayed bootstrap and terminal returns on the same games. Measure the pass-versus-cast disturbance, the mean update along that direction, and gradient variance. Drop it if the disturbance falls under 40% from its original size **in reduction** or variance rises over 25% **[J]**. Repeat only a survivor on 1,000 copying-network games **[J]**. Estimated offline cost 1–3 hours **[J]**.

Before adopting it, require evidence that the surviving gradient agrees with independent outcome data. Removing a known error is insufficient evidence of improvement.

[December 10 review](../ops/neon-gates-review-2026-12-10.md) · [v2 network](../design/v2-network.md)

## 4. Learn a few directions of improvement from outcomes

There is an unusually useful positive result missing from the brief.

On untouched sampled self-play games, increasing priority-logit sharpness had an outcome derivative of +0.0637 ± 0.0215 over 7,679 games **[D]**. That direction was detectable at the plateau. It does not improve the greedy player because it leaves rankings unchanged.

The opportunity is to find **directions that change rankings**. Instead of estimating every network parameter independently, construct a small basis of candidate changes from successive checkpoints, differences between independently fitted policies, or the fitted lookahead correction. Express each as a change in option scores. Measure its outcome derivative from the sampled decisions, subtracting its policy expectation at each decision. Fit a small, regularised combination on one set of games and verify it on another.

This is a restricted policy gradient. It uses outcomes alone to decide how far to move. It could be implemented as a brief stage between ordinary blocks.

**Size and cost.** A useful basis may make a signal visible in several thousand games that is invisible in the entire trunk **[J]**. The ratio depends completely on alignment. Expect 1–3 hours for an offline experiment **[J]**, moderate Python work and no Forge changes. Restrict the experiment to four directions **[J]**.

**Bias.** The basis excludes improvements outside its span. Searching many candidate directions produces convincing accidents. A derivative under sampled play can fail under greedy play.

**Kill test.** Use the old sampled stores, starting with the 3,839 original games and 7,679 confirmation games **[D]**. Freeze the candidate basis before confirmation. Include the successful lookahead fit's score difference, with pure sharpening projected out, and the known sharpening direction as an instrument check. Recompute full distributions offline. Reject the approach if the locked, ranking-changing combination cannot achieve a positive confirmation derivative at t ≥ 2 **[J]**, or cannot change greedy answers within the divergence budget.

This is an inexpensive test of whether the plateau is partly a problem of estimating too many degrees of freedom.

[M13 record, December 11, 15:50](../design/m13-running-record.md)

## 5. Buy many shallow paired experiments

The roll count suitable for proving that an individual decision matters is probably wasteful for learning a shared predictor.

Collect comparisons at many positions, initially with four paired end rolls per position **[J]**. Regress the signed difference directly using only the player's observation and candidate features. Include the policy's log-odds as a baseline and ask whether the new predictor explains anything beyond them. Preserve ties and noisy differences. Do not turn each comparison into a supposedly correct winner.

**Size and cost.** The old pair read produced 503 points in 6.7 hours **[D]**, approximately 75 points an hour **[C]**. Its reported correlation ceiling was 0.818 **[D]**. Assuming independent roll errors and approximately 24 rolls per point, that implies a noise-to-signal variance ratio of about 11.9 for a single roll **[C]**. At fixed rollout count, moving from 24 to four would yield approximately 2.26× total reliability-weighted observations **[C]**. Under linear scaling, 2,000 four-roll points would cost about 4.4 hours **[C]**, before fixed overhead and v2's additional costs. I would allow 6–10 hours **[J]**. Substantial fork work.

**Bias.** Fixed hidden hands, the selection of candidate pairs, and the continuation policy all affect the labels. Repeated positions from one game are correlated. Most of the apparent action spread may prove unlearnable.

**Kill test.** Use the existing 466 mapped comparisons from 95 games **[D]**. Hold out entire games, thin the training rolls, and use remaining rolls for validation. Try one small regularised predictor on frozen public features. Require partial correlation above 0.10 and at least two game-clustered standard errors over zero **[J]** beyond the policy. Otherwise buy no new pairs. Budget 0.5–2 hours **[J]**. This is deliberately a harsh screen on a small dataset.

[M13 record, December 8, 15:25–15:38](../design/m13-running-record.md) · [Gate 3](../ops/neon-gates-review-2026-12-10.md)

## What is binding?

My best diagnosis is **weak action-specific credit, compounded by a shrinking useful gradient as the policy improves**. Confidence is moderate for the old plateau and low for v2.

- **Credit assignment.** The held-out fit contains 1,749,539 priority examples in 4,608 games **[D]**, or 379.7 per recorded game **[C]**. I could verify that denominator, but not the brief's additional per-seat qualification. The heuristic corpus records both seats. Either way, hundreds of answers share a terminal label.
- **A genuine decline in signal.** The early trunk estimates read t = 2.47 and 2.53, against −0.23 late **[D]**. Fresh terminal-return probes at the plateau also failed. Yet lookahead improved play, and some of its preferences could be learned. There were still better actions within reach.
- **Luck and hidden cards.** The luck ledger's original 1.03–1.04× improvement **[D]** and the newer critic baseline's 6.4 ± 3.6% noise reduction **[D]** argue against spending heavily on either as a baseline. They do not measure all irreducible chance or the value of learning to infer hidden cards.
- **Representation and opponents.** Neither is excluded. The old priority pointer's ability projection was exactly zero **[D]**. v2 changes that and many other things. The lookahead improvement is established principally against a single opponent. We have no convincing separation of opponent exploitation, inadequate representation and a local policy optimum.

## Before the main run

**Keep the registered first outcome block.** The repaired small copying fit's 0.4056 ± 0.0156 on 996 games **[D]** is encouraging, but it served every task and passed only 15 of 34 **[D]**. Complete the existing coverage, strength-floor and calibration work.

I would add three things to calibration.

- Measure the distribution of trace lengths in decisions, turns and resolved actions, including the actual coefficient reaching the outcome after clipping.
- Save gradient statistics by decision family and opponent, alongside the planned λ comparisons. Include a predeclared ranking-changing projection.
- Price generation, forward passes, backward passes and evaluation separately. Use this to decide whether idea 2 deserves implementation.

Move the **offline** parts of ideas 1 and 3 earlier. Keep the engine gate beside the climb. Do not wait for paired end-roll infrastructure or another critic tower.

Preserve ADR-0146's default move to precons after 9,600 games **[D]** if the rate comparison is settled. The old-priced engine gate and comparison already consume about 15 and 50 box hours respectively **[D]**, before several unpriced items. That is substantial against the first outcome block's old estimate of eight hours **[D]**. I would drop further unchanged-value distillation rounds, broad search during outcome generation, and another luck-ledger campaign.

## What we are most likely misreading

1. **The plateau's noise also grew.** The closeout says otherwise, but the original probe reports per-trajectory trunk noise of 0.0095, 0.0136 and 0.0265 **[D]** across the three checkpoints. The later running record acknowledges the discrepancy. Stale replay complicates attribution.
2. **The fork spread is not available regret.** The 0.114 SD **[D]** includes hidden information, options the policy already ranks correctly, and an unrepresentative slice of decisions. The near-even preference statistic is mechanically attenuated by its own definition.
3. **The critic result is narrower than it sounds.** The 97% state-value figure **[D]** concerns a particular regression target. It is a strong argument for learning differences directly. It does not establish a general ceiling on action-value learning.
4. **The second distillation was a weak test of iteration.** Its value correlation with the previous round was 0.999 **[D]**. Repeating a tilt against almost unchanged values mostly sharpens the original preference.
5. **A stronger-looking gradient can be worse.** The bootstrapped critic demonstrates this vividly. The final currency should be independently replicated, greedy playing strength per total box hour. Every cheaper statistic above is a way to reject an idea before paying for that measurement.

My recommendation is to spend the next research budget on **cheaper action comparisons and better use of the decisions already generated**. Keep the recipe simple enough that any successful change can replace an existing stage, and insist that it earn its place against equal-time continuation.
