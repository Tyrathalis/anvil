# The test that picks v2's first training source

**Doc status:** living · registry `O-011` · **a draft of 2026-12-15, with the user's answers to its four questions and out for review by Astra and Neon. Nothing in it has run and nothing can until v2's network and its first rung exist. Agreed with the user: the test starts with the engine (12-14); the end recipe is planned as the canonical loop and exploration is not held to it early (12-15); each source is fitted from two seeds (12-15); the start is the end of the first rung, the thresholds are the draft's, and the critic stays ineligible until one clears the sketch's conditions (12-15). The lines are frozen after the two reviews are read, and the budget after v2's calibration.**

v2 trains its policy on one signal at a time, from three sources built to be swapped ([sketch](v2-value-architecture-sketch.md), decided 12-10). This test picks the first. It asks one question: from the same starting weights and for the same box hours, which source leaves the network alone stronger? A second, conditional part asks the loop's question: does a second engine round add once the value has been refreshed?

## What the evidence so far gives it

The [lookahead pilot](v2-lookahead-pilot.md) and its [second round](v2-lookahead-round2.md) ran on `iter-405` at its plateau. Four reviews read them ([pilot close](../ops/gpt-la-close-review-2026-12-14.md), [Neon's](../ops/neon-la-close-review-2026-12-14.md); [round close](../ops/gpt-la-round2-close-review-2026-12-15.md), [Neon's](../ops/neon-la-round2-close-review-2026-12-15.md)).

- **One engine step gains a little at the plateau.** `la-T05` minus `iter-405` reads +0.42 ± 0.38pp on two fresh bases and +0.78 ± 0.27pp on four, a figure that keeps the pilot's choice of dose. It is one generated dataset, one fit seed and one opponent.
- **A second step under an unchanged value is not detected** (−0.27 ± 0.37pp, 95% interval −0.99 to +0.45pp). With the value head unmoved it was the first step at half the temperature, so it does not speak to a loop that refreshes its value.
- **Lookahead still lifts the fitted network** (+1.62 ± 0.53pp), and the fit absorbs about a fifth of what the search changes.
- **No refreshed lookahead-distillation loop has been observed.** M13's control trained on outcomes with a 5% acted-pick share. Its search-off comparison is a cost warning: 1.20 box hours an iteration against 0.44.
- **Nothing here is off the plateau or on v2's network.** That is what this test supplies.

## The design

**The starting point is v2's network at the end of its first rung.** That rung is supervised: match `iter-405` on today's surfaces and the heuristic on the new ones. Its end is where the real run chooses a source, so the test starts there and every arm starts from the same file. Whether that network is still improving is read by the test itself (line 5).

**Each arm trains the policy from one source, for one block of equal box time.** The value head is trained on each arm's own games in every arm; it is not a policy source. The regularisers (the anchor to the starting checkpoint, the entropy bonus) are the same in every arm.

| Arm | What one block is |
|---|---|
| Outcome | The whole-decision policy gradient at λ of 0.97 or more, search off, generation and training together, for the block's wall time. |
| Engine | One round. `start` with lookahead plays a searched generation and a plain one; the policy is fitted toward lookahead's values at the pilot's recipe (two rolls on priority options, T 0.05, rate 1e-5, the pilot's limits and checkpoint rule); the value head and the allocation threshold are then refitted on the generation's games. The round's games train no policy gradient. |
| Critic | Eligible only when a critic shows no dip after a pass and ranks the pair-fork points better than the policy (the sketch's conditions). Otherwise it is recorded as ineligible and the test runs on two sources. |

**The block is the engine round's measured wall time on v2,** fixed by a calibration before any arm runs. On `iter-405` a round cost about 5 box hours (3.3 for 5,000 searched games, 1.0 for 5,000 plain, 0.6 for the fit); the value refit is unmeasured. The plain generation is in the engine's budget, because without the lift a null engine result cannot be told from a value head too weak to search with.

**Two seeds a source.** Each source runs its block twice from the starting weights, with independent generation and fit seeds. The pilot's +1.13pp replicated at +0.42pp, and M13 read adjacent checkpoints 2.06 ± 0.64pp apart, so one fit is not a read of a recipe.

**The reads.** The starting checkpoint and the four endpoints each play 10,000 games against the plain heuristic on two fresh seed bases, paired on shared seeds. The two sources' first-seed endpoints play a head to head, and the chosen source's endpoint plays held-out precons; both are reported beside and decide nothing.

## The lines (the user's version of 12-15; frozen after the two reviews)

Each line is on a t with errors by game, the matchup-clustered error printed beside, as in the second round.

1. **Shakedown.** Every endpoint passes the pilot's four stops before it is read. A stop removes that seed's endpoint and is reported.
2. **The engine's lift.** If lookahead's lift on the starting network is under t = 1 on both seeds' generations, the engine is read as not usable at this point of the climb. The outcome is taken provisionally and the engine is tried again as a single step at a later rung.
3. **The engine is preferred** when engine minus outcome, pooled over both seeds, reads t = 2 or more, both seeds have the same sign, and the engine's endpoints are not below the start.
4. **The outcome is preferred** on the converse. **Unresolved otherwise,** and the outcome is then taken provisionally as the cheaper arm, under the standing rule that no detectable difference selects the cheaper arm.
5. **No source improved.** If both sources read under t = 1 against the start, the first rung's end is a plateau for this block size, and that is talked over before anything more runs.
6. **The second block (the loop's question)** runs when the engine is preferred, or when engine minus outcome is above t = −1. Each arm takes one more block from its own endpoint; the engine's second round searches with its refitted value and threshold. The engine's second round **adds** at t = 2 or more over its first endpoint and **does not add** under t = 1. If it adds, the engine source is built as a loop and its cadence becomes a scoping question. If it does not, the engine is a single step.

## Size and cost

- **Errors, from reads on disk.** A paired read of two networks on 10,000 pairs has a standard error of 0.37 to 0.43pp, and the four-base pooled read of 19,993 pairs has 0.27pp. So line 3 resolves a difference of about 0.6pp by sampling error. Two seeds do not measure the spread between fits; the same-sign condition is the guard, and it is a weak one.
- **First part.** Four blocks at about 5 box hours, five networks at about 2 hours of reads each, and about 2 hours for the head to head: about 32 box hours beside the calibration.
- **Second block,** if line 6 calls it: four more blocks and four more endpoints, about 28 box hours.
- **All figures are `iter-405`'s.** v2's games answer more decisions and its costs are unmeasured, so the calibration reprices this section before the lines are frozen.

## What must exist first

- v2's network, its bridge contract and its first rung ([sketch](v2-value-architecture-sketch.md); registry `O-005` to `O-009`, `O-067`, `O-068`), on the fork after the upstream merge (`O-074`).
- The one interface the three sources share: a target over a window's options, with a weight.
- Lookahead on v2's bridge with the option identity of `O-085`, an allocation head on v2's network, and a routine that refits the value head and the threshold on a generation's games.
- The pilot's generation, fit, shakedown and read drivers, which already take their round from an arm file.

## What it does not ask

- How often a loop should search. Line 6 says only whether a refreshed second round adds.
- Whether a stronger search (more rolls, more surfaces, more games) would change the answer. Both reviewers say not to tune the step before this test.
- How the sources rank against opponents other than the heuristic, beyond the two reads reported beside.
- The spread of a recipe across many fits. Two seeds support a development decision and no more.

## Settled with the user (12-15)

The draft asked four questions and the user took its recommendation on each.

1. **The starting checkpoint is the end of the first rung.** That is where the real run chooses a source. Neon proposed an earlier, weaker checkpoint so that a climb is certain; an early checkpoint is weak from too little imitation, which is not the state the choice is made in. Line 5 reads whether the start still climbs.
2. **The thresholds stand as drafted:** a source is preferred at t = 2 or more pooled over both seeds with both seeds of one sign, and the second block is called when engine minus outcome is above t = −1.
3. **The critic is left ineligible** until one clears the sketch's two conditions. Its eligibility is not tested before this test, which then runs on two sources.
4. **Astra and Neon review this version** before the lines are frozen, as they did the pilot and the round.
