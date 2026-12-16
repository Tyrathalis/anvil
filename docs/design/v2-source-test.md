# The source test: the outcome first, the engine gated in mid-climb

**Doc status:** living · registry `O-011` · **its lines were agreed with the user 2026-12-15, on the route the user chose that day and after two rounds of review. Nothing in it has run, and nothing can until v2's network, its first rung and its main run exist. Agreed with the user: the end recipe is planned as the canonical loop and exploration is not held to it early; the main run starts on the outcome and the engine is tested from inside the climb (Neon's route), with the defects Astra found kept in mind; a read that can change the main run's source is fitted from two seeds a source; the critic stays ineligible until one clears the sketch's conditions. Where the reviewers differed the user took Astra's version: the gate's thresholds (t = 1 or more over the start, 0 or more against the outcome's endpoint), and the rule for an engine win whose second round does not add. The lines do not change after data is seen; the budget and the registered margins are set at v2's calibration. **Its scheduling and accounting were rewritten 2026-12-16 around the main run's blocks ([ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), points 20 to 25, accepted by the user); no threshold or line moved.** Earlier drafts are in git (`e67c032`, `c24be73`), and what their reviews found is at the [end](#what-the-reviews-found-12-15).**

v2 trains its policy on one signal at a time, from three sources built to be swapped ([sketch](v2-value-architecture-sketch.md), decided 12-10). The first draft of this plan put a test between the first rung and the main run to pick the first source. Two reviews found that test most often returns its own default, the outcome. So the main run starts on the outcome with no test before it, and the engine is tested from a checkpoint of the climb in two stages: a cheap gate on one seed, and on a pass a comparison of refreshed engine rounds with outcome training on two seeds. That second stage asks the loop's question.

## What the evidence so far gives it

The [lookahead pilot](v2-lookahead-pilot.md) and its [second round](v2-lookahead-round2.md) ran on `iter-405` at its plateau.

- **One engine step gains a little at the plateau.** `la-T05` minus `iter-405` reads +0.42 ± 0.38pp on two fresh bases and +0.78 ± 0.27pp on four. It is one generated dataset, one fit seed and one opponent.
- **A second step under an unchanged value is not detected** (−0.27 ± 0.37pp, 95% interval −0.99 to +0.45pp). Two exact tilts on one set of options with the same values halve the temperature, and the value head was near unmoved, so the second fit mostly sharpened the first's preferences. It does not speak to a loop that refreshes its value.
- **Lookahead still lifts the fitted network** (+1.62 ± 0.53pp). On the development windows where the search fired, the two fitted steps changed the top option on 151 of 733 and 122 of 702, where their targets changed it on 529 and 496 (Astra's counts). That is a count of windows, not a share of the winrate.
- **No refreshed lookahead-distillation loop has been observed.** M13's control trained on outcomes with a 5% acted-pick share. Its search-off comparison is a cost warning: generation and training took about 1.20 box hours an iteration against 0.44.
- **Nothing here is off the plateau or on v2's network.**

## The route

1. **The main run starts on the outcome** from the end of v2's first rung. Its own in-loop reads say whether it climbs; no test is run for that.
2. **The engine source is built on v2 while the main run trains.** The main run does not wait for it.
3. **The gate** runs once the engine source is built, from the first whole state the main run saves after that. A whole state is saved at each block's end. One seed. It decides only whether the second stage is worth its cost; it never changes the main run's source.
4. **The loop comparison** runs when the gate passes. Two seeds a source. It can change the main run's source.
5. **When the gate does not pass,** the main run stays on the outcome. Two things are registered before the first gate: the block's end at which the gate is run once more, on fresh seed bases, and the margin that defines the main run's plateau. The plateau is two block-to-block gains in a row, on block-end reads, whose upper bound is under that margin. Too little precision to tell is reported as that, and is not a plateau. If the plateau comes first the second gate is skipped. At the plateau one engine round is compared with equal-time continuation from two fits a source, under the comparison's rules for a preference and its guard, and a winning round is taken once. Anything more is talked over first.
6. **If the main run has closed before the engine source is ready,** the gate and the comparison run from its last saved state and can no longer change the run. That is said before any result is seen.
7. **A source block does not cross a main-run block's end.** A source block is a wall time and the main run's block is a count of games ([plan](m14-plan.md), Build 4). The outcome's block is the main run's own continuation when the games its block has left, at the rate that block has measured, outlast the source block. It is a clone when they do not.

## What is compared

Both stages compare two training recipes as they would run, at equal box time, from one starting file. A recipe includes its coverage, its update frequency and its data. The comparison does not isolate the information in the two sources' labels: the engine improves priority choices in one fit, and the outcome can move every decision over many updates.

**Both recipes are registered before the gate.** Each names its opponents and decks, its sampling, replay and penalty, its learning rates and gradient routing, its regularisers and its checkpoint rule. The two recipes do not share regularisers: the outcome trainer has an entropy hinge and a value anchor and no policy anchor, and the pilot's fit anchors every other factor to its teacher and has no entropy term. Each keeps its own. In both arms the trunk takes no gradient from the value or the allocation loss, and the engine's fit leaves both heads frozen.

**Both get the same small calibration on v2,** on games that are not the strength seeds, for stability and for the shakedown's limits. Neither is tuned on strength.

**Both generate against the main run's opponents** where lookahead can play them. The pilot's engine generated against the plain heuristic alone, which is the reads' opponent and could favour the engine, and a searched self-play game searches both seats. What the engine generates against, and what that does to its block, is named at registration and limits what a result is said to show.

| Recipe | What one block is |
|---|---|
| Outcome | The main run's own recipe, continued from the starting file for the block's wall time, ending on the last accepted iteration inside it. A fit is a clone of the main run's whole state at the starting file (replay window, optimiser, schedules) with its own randomness from there. |
| Engine | Rounds. In a round the current network with lookahead plays a searched generation, and the policy is fitted toward lookahead's values (the pilot's recipe unless calibration changes it). A fit that selects step zero has made no network. Between rounds comes the refresh below. No policy gradient is trained. |

**The clocks are two.** The training clock is what the equal-time rule uses. A ledger beside it counts all box time, reads and shakedowns included. The block is the engine's measured wall time on the training clock, fixed by the engine's calibration, and it counts everything the engine needs to deliver its endpoint: the allocation fit on the starting file, the searched generation, the fit, and the refresh. The plain twin of the searched generation, which reads lookahead's lift and trains nothing, is outside it. The outcome's in-loop reads are outside its clock, and its last iteration is the last that ends inside the block.

**The refresh, between the engine's rounds.** The fitted network's policy is frozen. It plays fresh plain games, and the value head is refitted on them with the rollout anchor. The allocation threshold is re-derived from the refitted network's scores on the round's searched windows, weighted to the population, with the uniform floor. Before the second round may search, four things are checked against margins registered beforehand: the value head ranks and calibrates on held-out rollout truth no worse than the head it replaces, the policy is identical to the fitted network's, and the threshold meets its recall without its searched share running away. A refresh that fails stops that engine block, and the comparison is suspended and reported as a refresh failure.

**The allocation fit's first data.** A checkpoint trained with the search off has no fitted allocator and no searched windows. A registered, uniformly sampled searched set comes first, sized for the error of the recall it is held to and not only for 900 positives.

## The gate (one seed)

From the starting file G, one engine round makes E1 and one block of outcome training makes O1; O1 is the main run's own continuation, or a clone under route 7. G, E1 and O1 each play 10,000 games against the plain heuristic on two fresh seed bases, on shared seeds. The main run's trailing reads at G are recorded beside as climbing or flat.

Each line is on a t with errors by game, on the games every network in the contrast finished, with the matchup-clustered error printed beside. The lines are read in stage order and the first that applies decides.

1. **Validity, at every stage.** A fault of the infrastructure, a missing statistic that a later line needs, or games left out whose worst scoring would change the verdict suspends the gate; the evidence is kept and the gate resumes after the repair. A crash traced to the fork (`O-027`, `O-090`) does not stop a network. A fit that selects step zero, or an engine endpoint stopped at its shakedown by its own play, ends the gate as a valid non-pass with no strength read.
2. **The lift, before the fit.** If lookahead's lift on G reads under t = 1 on the 5,000 matched pairs, nothing later runs and the gate is a valid non-pass.
3. **The verdict.** The gate passes when E1 minus G reads t = 1 or more and E1 minus O1 reads 0 or more. Otherwise it is a valid non-pass.

A pass buys the second stage and says nothing else. One fit does not read a recipe.

## The loop comparison (two seeds a source)

From the main run's checkpoint S at that time, each source runs its block twice with independent generation and fit seeds. The engine's block is two rounds with the refresh between them, which makes E1 and then E2. The outcome's block is the same wall time and makes O2. Both outcome fits are clones of the main run's state at S, and which of them the main run continues as is named before any strength read.

S, both E1, both E2 and both O2 play 10,000 games on two seed bases that the gate did not use. Every contrast is computed on the games that every network in it finished, keyed by base, seat, seed and matchup. A source's two fits are averaged within each game before the error is computed; they are never stacked as twice the games, and one fit never stands in for a pair. Write E, O and E1 for those averages. "Each fit above each fit" means the lower-scoring fit of one source scores strictly above the higher-scoring fit of the other on those games.

The rules are read in this order, and the first that applies decides.

1. **Validity,** as the gate's line 1, with a failed refresh and the guard reads included. No preference is declared from the fits that survive. Games left out are counted by arm, with crashes shared by every arm counted apart, and any verdict below that would change under the worst scoring of the rest is held. A second fit that selects step zero is read as E2 equal to E1.
2. **No improvement.** If neither E minus S nor O minus S reaches t = 1, no improvement is detected at this budget. The main run stays on the outcome, and holds at S if both read below it. The result is talked over before more is spent.
3. **The engine is preferred** when E minus O reads t = 2 or more, each engine fit reads above each outcome fit, E minus S reads t = 2 or more and neither engine fit reads below S. The higher-scoring engine fit then goes to the guard below. If it clears, the main run takes that network, and what it trains on next is decided by the second round:
   - **The second round adds** when E minus E1 reads t = 2 or more and each fit's E2 reads above its own E1. The main run moves to refreshed engine rounds. Their cadence, and drift on the surfaces the engine does not train, are read over its first rounds.
   - **Otherwise** the engine's network is taken once and the main run resumes outcome training from it. The second round's gain is recorded as measured.
   - **Either way the trainer it resumes with is registered before the move:** the optimiser, the replay window, the guards and the next refresh. The outcome-only ladder is kept beside it.
4. **The outcome is preferred** on the same four conditions with the sources exchanged. The main run stays on the outcome.
5. **Unresolved otherwise,** split fits and exact ties included. The main run stays on the outcome, which is what is running and is the cheaper recipe by forward calls per generated game. If the outcome's own gain over S is under t = 1, that is talked over.

**The guard on a move to the engine.** Each source's higher-scoring fit, ties broken by the registered seed order, plays 10,000 games head to head and 2,000 paired games on held-out precons, on registered seed bases no other read used. A read against the engine at t = −2 or beyond, or a guard read that is not valid, holds the move, and the main run continues on the outcome until that is talked over. The guard is asked only of the engine; the rules lean toward staying on the outcome by design.

## Size and cost

- **Errors.** A fitted network against its own start reads to 0.37 to 0.43pp on 10,000 pairs (the pilot's and the round's reads). Two separately trained checkpoints agree on fewer games and read to about 0.50pp (both reviewers). So the gate's first condition is about +0.4pp. For the comparison, two fits a source averaged within shared games read to 0.38 to 0.40pp by sampling, so the t = 2 line sits at about 0.8pp, and a true difference of that size clears it about half the time. The second round's own gain reads to about 0.3pp, so its line sits at about 0.6pp. The spread between fits is unmeasured. Astra's stress figure, from four M13 retrains of one iteration, is a standard deviation of 0.77pp, under which the difference between sources reads to 0.86 to 0.87pp. Two fits support a development decision and no more.
- **What the gate does, by the reviewers' simulations.** With a fit spread of 0.30pp, Astra's figures for these thresholds are a pass in 17% of worlds where neither source gains, 46% and 74% where the engine alone gains 0.42 and 0.78pp, 46% at an equal gain of 0.8pp, 14% where the outcome leads by 0.7pp, and 95% where the engine leads by 1.1pp. The second gate raises each of those.
- **The gate, at `iter-405`'s prices.** A searched generation (3.3 box hours), its plain twin (1.0), a fit (0.6), an outcome block of the engine's 3.9 hours, three networks' reads (5.7) and shakedowns (0.6): about 15 box hours, or 4.3 when the lift stops it. The outcome block is the main run's own progress.
- **The comparison.** An engine block is two rounds (7.9) and the refresh's fresh games (1.0), about 8.9 box hours before the refit and its audit, which are unmeasured. Four blocks are 35.5, seven networks' reads 13.3, and shakedowns 1.3: about 50 box hours, plus four times the refit, and 4 more for the guard on an engine preference. About 9 of those hours are the main run's own progress.
- **The allocation fit on G and on S is inside the engine's clock and is not in those totals.** The main run trains with the search off, so neither file has a fitted allocator, and the fit's cost is unmeasured. Each engine block above is short by it, and the outcome's equal-time block grows with it.
- **Also not in those totals:** the calibration of both recipes on v2, the fit's first searched set, the rollout-truth bank and the anchor stores, a second gate (15) and the finishing step.
- **All figures are `iter-405`'s.** v2's games answer more decisions and its costs are unmeasured; Neon's estimate is 1.3 to 1.6 times these. The calibration reprices the budget and measures v2's own errors; it does not reopen the lines.

## What must exist first

**For the main run:** v2's network, its bridge contract and its first rung ([sketch](v2-value-architecture-sketch.md); registry `O-005` to `O-009`, `O-067`, `O-068`), on the fork after the upstream merge (`O-074`); the outcome trainer on v2's scorer, whose λ recipe is not built (the trainer runs clipped V-trace, and an explicit λ exists only as a gradient probe); and a rollout-truth holdout for v2's value head.

**For the gate, built beside the main run:**

- The pilot's fit on v2's scorer. Today it refuses a scorer architecture, a served payment and a trained ability projection.
- The interface the sources share (`O-079`): a target and a weight does not carry a negative advantage or a two-option comparison alike.
- An allocation head on the scorer, which has none, with the scorer's switches that keep the value and allocation losses off the trunk, and a routine that fits the head and its threshold on a checkpoint trained with search off.
- Lookahead on v2's bridge with the option identity of `O-085` in every reader (`O-086`).

**For the comparison:** the refresh routine with its audit, a way to clone the main run's whole state, and read drivers for two fits a side. `paired_arms.py` refuses two runs of one seed base on a side; its exact t is drawn only at 1 and 2 and assumes half-point scores, where a two-fit average has quarter points and the guard reads a negative bound; and the close's identity check names one network a side.

## What it does not ask

- Which source would have been the better first one. The main run starts on the outcome untested.
- Whether a loop keeps paying. Two rounds say whether moving to the engine now, for one block, beats equal-time outcome training, and whether the second round adds. They do not show sustained returns or how often to search.
- Whether a stronger search (more rolls, more surfaces, more games) would change the answer.
- How the sources rank against opponents other than the heuristic, beyond the guard's two reads.

## What the reviews found (12-15)

**Of the first draft** ([Astra](../ops/gpt-source-test-review-2026-12-15.md), [Neon](../ops/neon-source-test-review-2026-12-15.md), at `e67c032`), which compared the two sources from the end of the first rung, before the main run. Both said its lines were not to be frozen: lines could fire together or leave gaps, a source could be preferred without gaining on the start, the sign rule was undefined for independent fits, a near miss bought a second block in most worlds, the value "refresh" used games the fitted policy did not play, the engine was charged a plain generation, shared games were pooled as independent, and the test most often returned "unresolved, so the outcome" (above half in ten of the reviewers' thirteen simulated worlds). They differed on the route. Astra kept a corrected test before the main run; Neon proposed this route, and the user chose it.

**Of the second draft** ([Astra](../ops/gpt-source-test2-review-2026-12-15.md), [Neon](../ops/neon-source-test2-review-2026-12-15.md), at `c24be73`), on this route. Both agreed the route and asked for named changes, which this draft holds: a failed lift and a step-zero fit are valid non-passes and not suspensions; the refresh has an anchor, a threshold from searched windows and an acceptance test; an engine win without a second round that adds has a rule; both outcome fits are clones of the main run's whole state; the guard names its games and its tie-break; and the second gate and the finishing step are registered. Both judged the second draft's gate (t = 1.5 over the start, t = −0.5 against the outcome) to reject modest engine gains too often and to buy the comparison too often when the outcome leads; this draft takes Astra's thresholds. Three statements were wrong and are corrected: the direction of the stop-gradient, the denominators of the fired-window counts, and the error under a fit spread (0.86 to 0.87pp, not 0.83).
