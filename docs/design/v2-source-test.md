# The source test: the outcome first, the engine gated in mid-climb

**Doc status:** living · registry `O-011` · **a second draft of 2026-12-15, on the route the user chose that day. Nothing in it has run, and nothing can until v2's network, its first rung and its main run exist. Agreed with the user: the end recipe is planned as the canonical loop and exploration is not held to it early; the main run starts on the outcome and the engine is tested from inside the climb (Neon's route), with the defects Astra found kept in mind; a read that can change the main run's source is fitted from two seeds a source; the critic stays ineligible until one clears the sketch's conditions. The lines below are proposals and are not agreed. The first draft and the two reviews that replaced it are in git at `e67c032` and under [what the reviews found](#what-the-reviews-of-the-first-draft-found-12-15).**

v2 trains its policy on one signal at a time, from three sources built to be swapped ([sketch](v2-value-architecture-sketch.md), decided 12-10). The first draft of this plan put a test between the first rung and the main run to pick the first source. Two reviews found that test most often returns its own default, the outcome. So the main run starts on the outcome with no test before it, and the engine is tested from a checkpoint of the climb in two stages: a cheap gate on one seed, and on a pass a comparison of refreshed engine rounds with outcome training on two seeds. That second stage asks the loop's question.

## What the evidence so far gives it

The [lookahead pilot](v2-lookahead-pilot.md) and its [second round](v2-lookahead-round2.md) ran on `iter-405` at its plateau.

- **One engine step gains a little at the plateau.** `la-T05` minus `iter-405` reads +0.42 ± 0.38pp on two fresh bases and +0.78 ± 0.27pp on four. It is one generated dataset, one fit seed and one opponent.
- **A second step under an unchanged value is not detected** (−0.27 ± 0.37pp, 95% interval −0.99 to +0.45pp). Two exact tilts on one set of options with the same values halve the temperature, and the value head was near unmoved, so the second fit mostly sharpened the first's preferences. It does not speak to a loop that refreshes its value.
- **Lookahead still lifts the fitted network** (+1.62 ± 0.53pp). Where the search fired, the fitted steps changed the top option on about 21% and 17% of the windows the target changed it on; that is a count of windows, not a share of the winrate.
- **No refreshed lookahead-distillation loop has been observed.** M13's control trained on outcomes with a 5% acted-pick share. Its search-off comparison is a cost warning: 1.20 box hours an iteration against 0.44.
- **Nothing here is off the plateau or on v2's network.**

## The route

1. **The main run starts on the outcome** from the end of v2's first rung. Its own in-loop reads say whether it climbs; no test is run for that.
2. **The engine source is built on v2 while the main run trains.** The main run does not wait for it.
3. **The gate** runs once the engine source is built, from the main run's checkpoint at that time. One seed. It decides only whether the second stage is worth its cost; it never changes the main run's source.
4. **The loop comparison** runs when the gate passes. Two seeds a source. It can change the main run's source.
5. **When the gate does not pass,** the main run stays on the outcome. The gate is run once more at the end of the next rung, and one engine round is tried as a finishing step when the main run plateaus, as the pilot was. Anything more is talked over first.

## What is compared

Both stages compare two training recipes as they would run, at equal box time, from one starting file. A recipe includes its coverage, its update frequency and its data. The comparison does not isolate the information in the two sources' labels: the engine improves priority choices in one fit, and the outcome can move every decision over many updates.

**Both recipes are registered before the gate.** Each names its opponents and decks, its sampling, replay and penalty, its learning rates and gradient routing, its regularisers, its checkpoint rule and its clock (what the wall time counts, and what happens to an overrun). The two recipes do not share regularisers: the outcome trainer has an entropy hinge and a value anchor and no policy anchor, and the pilot's fit anchors every other factor to its teacher and has no entropy term. Each keeps its own. The value and allocation heads take no gradient from the policy's loss in either arm.

**Both get the same small calibration on v2,** on games that are not the strength seeds, for stability and for the shakedown's limits. Neither is tuned on strength.

**Both generate against the main run's opponents** where lookahead can play them. The pilot's engine generated against the plain heuristic alone, which is the reads' opponent and could favour the engine; where that cannot be matched it is named at registration.

| Recipe | What one block is |
|---|---|
| Outcome | The main run's own recipe, continued from the starting file for the block's wall time, ending on the main run's registered checkpoint rule. |
| Engine | Rounds. In a round the current network with lookahead plays a searched generation, and the policy is fitted toward lookahead's values (the pilot's recipe unless calibration changes it). Between rounds the fitted network plays fresh plain games, and the value head and the allocation threshold are refitted on those games and audited against rollout truth. No policy gradient is trained. |

**The block is the engine's measured wall time,** fixed by the calibration. The plain twin of the searched generation, which reads lookahead's lift and trains nothing, is outside the block and is not charged to the engine.

## The gate (one seed)

From the starting file G, one engine round makes E1 and one block of outcome training makes O1. G, E1 and O1 each play 10,000 games against the plain heuristic on two fresh seed bases, on shared seeds. The main run's trailing reads at G are recorded beside as climbing or flat.

Each line is on a t with errors by game, the matchup-clustered error printed beside.

1. **Validity.** A failed shakedown, an invalid fit or a missing endpoint suspends the gate, and the evidence is kept. An engine crash traced to the fork (`O-027`, `O-090`) does not stop a network. A missing statistic is never a pass.
2. **The lift.** If lookahead's lift on G reads under t = 1, no fit is made and the gate does not pass.
3. **The gate passes** when E1 minus G reads t = 1.5 or more and E1 minus O1 reads t = −0.5 or more. It does not pass otherwise.

A pass buys the second stage and says nothing else. One fit does not read a recipe.

## The loop comparison (two seeds a source)

From the main run's checkpoint S at that time, each source runs its block twice with independent generation and fit seeds. The engine's block is two rounds with a refresh between them, which makes E1 and then E2. The outcome's block is the same wall time and makes O2. One of the two outcome fits is the main run's own continuation.

S, both E1, both E2 and both O2 play 10,000 games on two seed bases that the gate did not use. A contrast averages a source's two fits within each shared game before its error is computed; the two fits are never stacked as twice the games. Write E, O and E1 for those averages.

The rules are read in this order, and the first that applies decides.

1. **Validity,** as the gate's line 1. No preference is declared from the fits that survive. Games left out are counted by arm, and a decision that would change under the worst scoring of them is held.
2. **No improvement.** If neither E minus S nor O minus S reaches t = 1, no improvement is detected at this budget. The main run's source does not change, and the result is talked over before more is spent.
3. **The engine is preferred** when E minus O reads t = 2 or more, each engine fit reads above each outcome fit, E minus S reads t = 2 or more and neither engine fit reads below S.
   - **With a second round that adds** (E minus E1 at t = 2 or more), the main run moves to refreshed engine rounds, and their cadence becomes a scoping question.
   - **Without it,** the result is recorded as the engine winning at two rounds with the second round's own gain not shown. What the main run trains on next is talked over; no rule decides it.
4. **The outcome is preferred** on the same four conditions with the sources exchanged. The main run stays on the outcome.
5. **Unresolved otherwise,** split fits and exact ties included. The main run stays on the outcome, which is what is running and is the cheaper recipe by forward calls per generated game. If the outcome's own gain over S is under t = 1, that is talked over.

**Before a move to the engine,** the engine's better fit plays the outcome's better fit head to head and both play held-out precons. A read against the engine at t = −2 or beyond suspends the move.

## Size and cost

- **Errors.** A fitted network against its own start reads to 0.37 to 0.43pp on 10,000 pairs (the pilot's and the round's reads). Two separately trained checkpoints agree on fewer games and read to 0.49 to 0.53pp (Neon). So the gate's first condition is about +0.6pp and its second about −0.25pp. For the comparison, two fits a source averaged within shared games read to 0.38 to 0.40pp by sampling (Neon), so a preference resolves about 0.8pp. The spread between fits is unmeasured. Astra's stress figure, from four M13 retrains of one iteration, is a standard deviation of 0.77pp, under which two fits a source read the difference to 0.83pp. Two fits support a development decision and no more.
- **The gate, at `iter-405`'s prices.** A searched generation (3.3 box hours), its plain twin (1.0), a fit (0.6), an outcome block of the engine's 3.9 hours, three networks' reads (5.7) and shakedowns (0.6): about 15 box hours. The outcome block is the main run's own progress.
- **The comparison.** An engine block is a round, a refresh (about 1.0 for the fresh games; the refit is unmeasured) and a second round, about 9 box hours. Four blocks are 36, seven networks' reads 13, and shakedowns 1.3: about 50 box hours, with the head to head and the precon read (4) on an engine preference. About 9 of those hours are the main run's own progress.
- **All figures are `iter-405`'s.** v2's games answer more decisions and its costs are unmeasured; Neon's estimate is 1.3 to 1.6 times these. The calibration reprices the budget and does not reopen the lines.

## What must exist first

**For the main run:** v2's network, its bridge contract and its first rung ([sketch](v2-value-architecture-sketch.md); registry `O-005` to `O-009`, `O-067`, `O-068`), on the fork after the upstream merge (`O-074`); the outcome trainer on v2's scorer, whose λ recipe is not built (the trainer runs clipped V-trace, and an explicit λ exists only as a gradient probe); and a rollout-truth holdout for v2's value head.

**For the gate, built beside the main run:**

- The pilot's fit on v2's scorer. It refuses a scorer architecture and a served payment today.
- The interface the sources share (`O-079`): a target and a weight does not carry a negative advantage or a two-option comparison alike.
- A fitted allocation head and threshold. The scorer returns a zero allocation, and a head is served only with a fit record.
- Lookahead on v2's bridge with the option identity of `O-085` in every reader (`O-086`).

**For the comparison:** the refresh routine with its audit, and read drivers for more than one fit a side. `paired_arms.py` refuses two runs of one seed base on a side, its exact t does not take negative bounds, and the close's identity check names one network a side.

## What it does not ask

- Which source would have been the better first one. The main run starts on the outcome untested.
- How often a loop should search. The comparison says only whether two refreshed rounds beat equal-time outcome training and whether the second round adds.
- Whether a stronger search (more rolls, more surfaces, more games) would change the answer.
- How the sources rank against opponents other than the heuristic, beyond the two reads that guard a move to the engine.

## What the reviews of the first draft found (12-15)

[Astra](../ops/gpt-source-test-review-2026-12-15.md) and [Neon](../ops/neon-source-test-review-2026-12-15.md) read the first draft at `e67c032`. It compared the two sources from the end of the first rung, before the main run. Both said its lines were not to be frozen.

| Defect in the first draft | Where this draft answers it |
|---|---|
| Two lines could fire together, one left a gap, and a source could be preferred without gaining on the start. | The comparison's rules are ordered, and a preference needs the source's own gain. |
| "Both seeds of one sign" was undefined for independent fits. | Fits are averaged within shared games, and each fit of one source must beat each of the other. |
| A near miss called a second block in most worlds, and the outcome's second block was read by no line. | No extension on a near miss. The second round sits inside a block that is compared with outcome training. |
| The value "refresh" used games the fitted policy did not play. | The refresh is fresh games of the fitted network, audited against rollout truth. |
| The engine was charged a plain generation that trains nothing. | The plain twin is outside the block. |
| A shakedown stop removed a seed, and any crash was a stop. | A stop suspends; a crash traced to the fork does not stop a network. |
| The test most often returned "unresolved, so the outcome" (above half in ten of the reviewers' thirteen simulated worlds). | The main run starts on the outcome without the test. |
| Shared games were pooled as independent, the regularisers were called equal, and the cost left reads out. | Corrected under Size and cost and What is compared. |

They differed on the route. Astra kept a corrected comparison before the main run, on the ground that starting on the outcome never answers which source is the better first one. Neon proposed this route. The user chose Neon's on 12-15, with Astra's defects kept in mind.
