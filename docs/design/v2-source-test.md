# The test that picks v2's first training source

**Doc status:** living · registry `O-011` · **a first draft of 2026-12-15, reviewed the same day by Astra and Neon. Both say its lines are not to be frozen as written, and they differ on whether the test runs before the main run at all ([what they found](#what-the-two-reviews-found-12-15)). The lines below are the first draft's, kept for the reviews' references; a second draft waits on the user's choice of route. Nothing in it has run and nothing can until v2's network and its first rung exist. Agreed with the user: the test starts with the engine (12-14); the end recipe is planned as the canonical loop and exploration is not held to it early (12-15); each source is fitted from two seeds (12-15); the critic stays ineligible until one clears the sketch's conditions (12-15). The start at the end of the first rung, agreed 12-15, is reopened by Neon's review.**

v2 trains its policy on one signal at a time, from three sources built to be swapped ([sketch](v2-value-architecture-sketch.md), decided 12-10). This test picks the first. It asks one question: from the same starting weights and for the same box hours, which source leaves the network alone stronger? A second, conditional part asks the loop's question: does a second engine round add once the value has been refreshed?

## What the evidence so far gives it

The [lookahead pilot](v2-lookahead-pilot.md) and its [second round](v2-lookahead-round2.md) ran on `iter-405` at its plateau. Four reviews read them ([pilot close](../ops/gpt-la-close-review-2026-12-14.md), [Neon's](../ops/neon-la-close-review-2026-12-14.md); [round close](../ops/gpt-la-round2-close-review-2026-12-15.md), [Neon's](../ops/neon-la-round2-close-review-2026-12-15.md)).

- **One engine step gains a little at the plateau.** `la-T05` minus `iter-405` reads +0.42 ± 0.38pp on two fresh bases and +0.78 ± 0.27pp on four, a figure that keeps the pilot's choice of dose. It is one generated dataset, one fit seed and one opponent.
- **A second step under an unchanged value is not detected** (−0.27 ± 0.37pp, 95% interval −0.99 to +0.45pp). Two exact tilts on one set of options with the same values halve the temperature, and the value head was near unmoved, so the second fit mostly sharpened the first's preferences. It does not speak to a loop that refreshes its value.
- **Lookahead still lifts the fitted network** (+1.62 ± 0.53pp). Where the search fired, the fitted steps changed the top option on about 21% and 17% of the windows the target changed it on; that is a count of windows, not a share of the winrate.
- **No refreshed lookahead-distillation loop has been observed.** M13's control trained on outcomes with a 5% acted-pick share. Its search-off comparison is a cost warning: 1.20 box hours an iteration against 0.44.
- **Nothing here is off the plateau or on v2's network.** That is what this test supplies.

## The design

**The starting point is v2's network at the end of its first rung.** That rung is supervised: match `iter-405` on today's surfaces and the heuristic on the new ones. Its end is where the real run chooses a source, so the test starts there and every arm starts from the same file. Whether that network is still improving is read by the test itself (line 5).

**Each arm trains the policy from one source, for one block of equal box time.** The value head is trained on each arm's own games in every arm; it is not a policy source. The two recipes do not share regularisers today, and the first draft's sentence that they do was wrong. The outcome trainer has an entropy hinge and a value anchor and no policy anchor; the pilot's fit anchors every other factor to the teacher and has no entropy term. A second draft registers each recipe's own and calibrates both on v2 without the strength seeds.

| Arm | What one block is |
|---|---|
| Outcome | The whole-decision policy gradient at λ of 0.97 or more, search off, generation and training together, for the block's wall time. That recipe is not built: the trainer runs clipped V-trace, and an explicit λ exists only as a gradient probe. Its opponents, replay, endpoint rule and clock are not named here, and both reviews ask that they be. |
| Engine | One round. `start` with lookahead plays a searched generation and a plain one; the policy is fitted toward lookahead's values at the pilot's recipe (two rolls on priority options, T 0.05, rate 1e-5, the pilot's limits and checkpoint rule); the value head and the allocation threshold are then refitted on the generation's games. The round's games train no policy gradient. |
| Critic | Eligible only when a critic shows no dip after a pass and ranks the pair-fork points better than the policy (the sketch's conditions). Otherwise it is recorded as ineligible and the test runs on two sources. |

**The block is the engine round's measured wall time on v2,** fixed by a calibration before any arm runs. On `iter-405` a round cost about 5 box hours (3.3 for 5,000 searched games, 1.0 for 5,000 plain, 0.6 for the fit); the value refit is unmeasured. The plain generation is in the engine's budget, because without the lift a null engine result cannot be told from a value head too weak to search with.

**Two seeds a source.** Each source runs its block twice from the starting weights, with independent generation and fit seeds. The pilot's +1.13pp replicated at +0.42pp, and M13 read adjacent checkpoints 2.06 ± 0.64pp apart, so one fit is not a read of a recipe.

**The reads.** The starting checkpoint and the four endpoints each play 10,000 games against the plain heuristic on two fresh seed bases, paired on shared seeds. The two sources' first-seed endpoints play a head to head, and the chosen source's endpoint plays held-out precons; both are reported beside and decide nothing.

## The lines (the first draft's; both reviews say not to freeze them)

Each line is on a t with errors by game, the matchup-clustered error printed beside, as in the second round.

1. **Shakedown.** Every endpoint passes the pilot's four stops before it is read. A stop removes that seed's endpoint and is reported.
2. **The engine's lift.** If lookahead's lift on the starting network is under t = 1 on both seeds' generations, the engine is read as not usable at this point of the climb. The outcome is taken provisionally and the engine is tried again as a single step at a later rung.
3. **The engine is preferred** when engine minus outcome, pooled over both seeds, reads t = 2 or more, both seeds have the same sign, and the engine's endpoints are not below the start.
4. **The outcome is preferred** on the converse. **Unresolved otherwise,** and the outcome is then taken provisionally as the cheaper arm, under the standing rule that no detectable difference selects the cheaper arm.
5. **No source improved.** If both sources read under t = 1 against the start, the first rung's end is a plateau for this block size, and that is talked over before anything more runs.
6. **The second block (the loop's question)** runs when the engine is preferred, or when engine minus outcome is above t = −1. Each arm takes one more block from its own endpoint; the engine's second round searches with its refitted value and threshold. The engine's second round **adds** at t = 2 or more over its first endpoint and **does not add** under t = 1. If it adds, the engine source is built as a loop and its cadence becomes a scoping question. If it does not, the engine is a single step.

## Size and cost

- **Errors, corrected after the reviews.** A paired read of a fitted network against its own start on 10,000 pairs has a standard error of 0.37 to 0.43pp (the pilot's and the round's reads). Neon reads 0.49 to 0.53pp for two separately trained checkpoints, which agree on fewer games. Every network in this test plays the same 10,000 games, so two seeds do not pool to 20,000 pairs: averaged within a game, the pilot's two doses read 0.353pp against their start where stacking reads 0.277pp (both reviews). The first draft's 0.27pp and its "about 0.6pp" were therefore too small; a preference at t = 2 resolves about 0.8pp by sampling error. The spread between fits is unmeasured. Astra's stress figure, from four M13 retrains of one iteration, is a standard deviation of 0.77pp, under which two seeds a source read the difference to 0.83pp.
- **First part, at `iter-405`'s prices.** Four blocks at about 5 box hours (20), five networks' reads at 1.9 (9.5), five shakedowns (0.95), a 10,000-game head to head (3.07) and a 2,000-pair precon read (0.91): about 34 box hours, beside the calibration and the starting network's allocation fit. The first draft's 32 left out the shakedowns and the precon read and underpriced the head to head.
- **Second block,** if one is called: four more blocks, endpoints and shakedowns, about 28 box hours.
- **All figures are `iter-405`'s.** v2's games answer more decisions and its costs are unmeasured. Neon's estimate is 1.3 to 1.6 times these. The calibration reprices the budget; it does not reopen the lines.

## What must exist first

The first draft listed four things and both reviews say the list is larger than it reads.

- v2's network, its bridge contract and its first rung ([sketch](v2-value-architecture-sketch.md); registry `O-005` to `O-009`, `O-067`, `O-068`), on the fork after the upstream merge (`O-074`).
- **Both trainers on v2's scorer.** The pilot's fit refuses a scorer architecture and a served payment today, and the outcome trainer's λ recipe is not built.
- **The interface the sources share** (`O-079`): a target and a weight does not carry a negative advantage or a two-option comparison alike.
- **A fitted allocation head and threshold on the starting network.** The scorer returns a zero allocation, and a head is served only with a fit record.
- **A rollout-truth holdout for v2's value head,** which any refit is audited against.
- Lookahead on v2's bridge with the option identity of `O-085` in every reader (`O-086`).
- **The read drivers for more than one fit a side.** `paired_arms.py` refuses two runs of one seed base on a side, its exact t does not take negative bounds, and the close's identity check names one network a side.

## What it does not ask

- How often a loop should search. Line 6 says only whether a refreshed second round adds.
- Whether a stronger search (more rolls, more surfaces, more games) would change the answer. Both reviewers say not to tune the step before this test.
- How the sources rank against opponents other than the heuristic, beyond the two reads reported beside.
- The spread of a recipe across many fits. Two seeds support a development decision and no more.

## What the two reviews found (12-15)

[Astra](../ops/gpt-source-test-review-2026-12-15.md) and [Neon](../ops/neon-source-test-review-2026-12-15.md) read the draft at `e67c032`, each with the session's checks on top. Both say the lines are not to be frozen as written.

**What both find, and the fix both give.**

| Defect in the first draft | The fix |
|---|---|
| Lines 5 and 6 can fire together, line 6 names no action for a second round between t = 1 and 2, and a source can be preferred without having gained on the start. | One ordered set of rules. No improvement is read first. A preference needs the preferred source's own gain over the start. Everything else is unresolved. |
| "Both seeds have the same sign" is not defined for two independent fits a source. | Average the fits within each shared game before the error is computed. Astra fixes the pairing before launch; Neon asks that every fit of one source beat every fit of the other. |
| The second block is called when the engine is above t = −1, which is most worlds, and the outcome's second block is paid for and read by no line. | No extension on a near miss (Astra withdraws its own earlier advice). A second engine round is compared with equal-time outcome training. |
| The value "refresh" refits on games the fitted policy did not play. | Fresh games of the fitted policy, audited against rollout truth before the second round searches. |
| The engine's block is charged an hour of plain generation that trains nothing. | The lift is read once outside the block. |
| A shakedown stop removes a seed, and any crash is a stop. The engine's own crashes run at about 17 in 60,000 games. | A stop pauses the comparison; an engine crash traced to the fork does not remove a fit. |
| "Unresolved goes to the outcome" is the likeliest result in most of the worlds either reviewer simulates (above half in ten of their thirteen). | Named as what the test most likely returns, with "cheaper" defined as forward calls per generated game. |

**Where they differ.**

- **Astra keeps the comparison** at the end of the first rung with two fits a source, at about 28 box hours at `iter-405`'s prices, and prices a continuation test apart. Its argument is that starting on the outcome never answers which source is the better first one, and that building a long loop commits before its first round is measured.
- **Neon says this is not the right test before the main run.** The end of the first rung is near `iter-405`'s plateau on the one surface lookahead changes, so a block of either source moves little and the test returns the default. Its route starts the main run on the outcome at once, reads one engine round against equal-time outcome training on one seed from a checkpoint that is shown to be climbing (13 to 16 box hours), and on a pass compares two or three refreshed engine rounds with the outcome on two seeds (35 to 45).

The choice between the two routes is the user's, and a second draft of the lines follows it. Neon's route reopens the start agreed 12-15 and takes one seed at its gate.

## Settled with the user (12-15), before the reviews

The first draft asked four questions and the user took its recommendation on each.

1. **The starting checkpoint is the end of the first rung.** That is where the real run chooses a source. Neon's review reopens this.
2. **The thresholds stand as drafted:** a source is preferred at t = 2 or more pooled over both seeds with both seeds of one sign, and the second block is called when engine minus outcome is above t = −1. Both reviews find these rules defective as written.
3. **The critic is left ineligible** until one clears the sketch's two conditions. Both reviews keep this.
4. **Astra and Neon review this version** before the lines are frozen. Done 12-15.
