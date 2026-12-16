# ADR-0144: Amendments to the M14 charter after two reviews — an interface freeze first, a bar for each task at the first rung, a shorter main run counted in games with a registered read, and a close that reports three results apart

- **Date:** 2026-12-16
- **Status:** accepted (the user, 2026-12-16, with one change: the main run's checkpoints are counted in games)
- **Amends:** ADR-0143 (the six builds, the verdict's three forms, and charter questions 4 and 6); it also asks for changes to the scheduling and accounting of [v2-source-test.md](../design/v2-source-test.md), whose thresholds stay
- **Design-doc anchor:** §13 (sequencing)

## Context

The user accepted the M14 charter on 12-16 and asked for a review by Astra and Neon before any build. Both reviewed commit `72dca99` on one brief ([Astra](../ops/gpt-m14-plan-review-2026-12-16.md), [Neon](../ops/neon-m14-plan-review-2026-12-16.md)). The session's checks of their claims are the table on top of each file.

**Both say the direction is sound and the plan is not ready to build against.** Astra's verdict is to proceed with the architecture and amend before Builds 1 and 2. Neon's is not to proceed as chartered. They agree on most of what is wrong:

- The plan can meet its closing clauses without showing that v2 learned from the outcome, or which source is better during the climb.
- The first rung can close with a task that is fitted badly, since a whole-game floor does not see one task.
- Several things the contracts require belong to no build, and two builds each need something from the other.
- The source test was agreed before the main run had blocks, and the two documents now leave cases undefined.
- The mid-block hold fires on a healthy run. M13's second control read −6.50 ± 2.22pp at iteration 4 and +1.00 ± 2.09pp at iteration 14.

The errors of fact they found are already corrected in the [plan](../design/m14-plan.md), and the work lost when `O-073` and `O-075` were closed is restored as `O-110` and `O-111`. This ADR holds the rest. Where the reviewers differ, the session's recommendation is marked.

## Decision

**Accepted by the user 12-16 with one change.** Each numbered point replaces or adds to the plan's text, and the [plan](../design/m14-plan.md) and the [source test](../design/v2-source-test.md) are rewritten to them.

**The user's change, 12-16.** The proposal kept loop hours as the unit of the main run's checkpoints. The user asked for a count of games. Point 14 is rewritten to that, and points 16, 21, 30 and 36 follow it. The proposal's reason for hours was that the source test compares at equal box time. That holds for the source test's own blocks, which stay a wall time, and it does not reach the main run, which is one run and is compared with no arm. The proposal's hours were also read off `d6-run1`, whose loop generated about 590 games an hour by Astra's unchecked timings, where M13's search-off loop generated about 1,090, so they did not put the looks where the proposal said. A count of games means the same block on a loaded box, after a resume, and at whatever rate v2 turns out to generate.

### The build order

1. **An interface freeze comes before the sessions split** (both). One session writes what the others build against, as files a test can read: the wire schema, the store's record schema, the catalogue of callbacks with each one's pick form, the identity rules, the known-cards part of the observation (`O-111`), card naming's candidate set and blind fallback (`O-110`), and shared fixtures. The contracts stay the prose; these are their executable form.
2. **The fork's first commits are the jar's identity, the event subscriber and the copy's own keyword lists** (Astra, contracts 3.2.10, and the undo measurement). The subscriber is followed at once by a 100-game smoke that reports the stream's bytes, its longest sequence, memory, games an hour and the undo's cost. The copy's fix comes before any copy is used for a label, a payability check, a rollout or a search. The undo and the controller follow.
3. **Each fork commit is proved on the served path as well** (Astra). The forkcheck's hashes are of heuristic seats. A second proof plays `iter-405` through the old bridge on fixed seeds, one worker on an idle server, and compares observations and answers.
4. **The teacher is a deliverable of Build 1** (Astra). The stock AI answers some announcements with nothing and pays without a callback, so its labels in v2's decision space have to be reconstructed. Build 1 closes only when a corpus shows the heuristic's modes, targets, costs and mana choices recovered as v2's picks.
5. **What the contracts ask for and no build carried is assigned** (both). Build 1 takes the fixed stops' hooks (2.10), the fault counters (2.2.8), the payability check's corpus read (2.4.4) and new ability tables for the cleaned keys (`O-105`). Build 2 takes v2's server, the store's reader, the encoder for event tokens and known cards, the `memory` and `unfit` faults, the gradient-norm rows (4.6) and the two launcher tests that collide across sessions (`O-082`). Build 3 takes the rollout-truth bank's generation, the wall-clock guard with its void limit (ADR-0141, decision 7), and the three fault ceilings (2.2.9).
6. **The calibration is split, and each engine piece has one owner** (both). Build 3 calibrates the outcome's side. Build 5 calibrates the engine's side, which cannot be priced before the engine runs on v2. The allocation head's architecture is Build 2's. Its fit, lookahead on v2's bridge, the refresh and the read drivers for two fits a side are Build 5's, and `O-098`'s note is changed to say so.
7. **Seating v2's controller against the old bridge's moves off the path to the first read** (both). Its feasibility is shown early in Build 1, and it is built beside the main run with the two-server harness it needs in Python.
8. **Straggler carry-over is built only if the calibration raises a cap** (both, from two sides). The tails are measured first (`O-013`).

*Recommended against Neon:* the run that can be cloned whole stays in Build 2. Neon moves it to Build 5. Saving the whole state from the first iteration is what the clone needs, and that is cheap to design in and costly to add to a run that is already training.

### The first rung

9. **A task is served when it has passed its own bar, not when it has a fit record** (both). The bar is a count of training examples with a real choice, a held-out agreement above the task's prior, agreement on whole answers for sequences, and a nonzero gradient into each new input. A task with too little traffic gets targeted data first.
10. **The data is three nested budgets of 11,520, 23,040 and 46,080 games at matched optimizer steps** (Astra; Neon proposes 15, 30 and 60 thousand). M1's curve on the heuristic's picks rose to 50 thousand games and was flat to 100 thousand ([ADR-0006](ADR-0006-500k-default-on-stopping-rule.md)).
11. **The rung also reads** 5,000 games on held-out precons, the value head's ranking and calibration on the rollout-truth bank before any outcome update, a day-zero read on the main run's in-loop seeds, the served network against its offline scores, and fixed stops on against off on a small paired set (both).
12. **Coverage is certified apart from the permission to start outcome training** (Astra). The floor decides only the second.
13. **A read under the floor is diagnosed before more data is prescribed** (Astra). A second round compares a refit on the student's games with a refit on as many more of the teacher's. That removes the plan's dependence on a heuristic that labels a position without acting on it, unless drift is what the diagnosis finds.

*Recommended, where the reviewers differ:* the floor stays 0.40, with a second read on fresh seeds when the first is within two standard errors of it. Neon proposes 0.44, or 0.40 with a bar for each task. Point 9 gives the bars either way. The imitation networks on file read 0.455 to 0.468, and they left many decisions to Forge, so a network that imitates every ask may well read lower. The floor is there to catch a broken rung, and the bars are what catch a broken task.

### The main run

14. **Its checkpoints are at 9,600, 28,800 and 57,600 games generated** (the unit is the user's; the counts are the session's), in place of 12, 36 and 84 loop hours. A block ends at the first iteration that completes its count. Games that end void or faulted are counted in it and reported apart. The counts are 8, 24 and 48 loop hours, the spend Astra proposed, at the old search-off loop's 480 games in 0.44 hours. The runs on file from an imitation start, `d6-run1` and then `d6-run3`, gained +6.75 ± 2.31pp over their start in 12,000 games ([ADR-0019](ADR-0019-d6-donewhen4-resolution.md); 25 iterations of 480). So the first look comes a little before the old gain was whole, where a gain a quarter as fast would read at about t of 2 on 5,000 pairs. Neon proposed 12, 36 and 72 thousand. A block past the third is a new decision.
    - **Hours are the cost and not the length.** The calibration forecasts each block's loop hours from v2's measured games an hour. The user sees the forecast before the launch and sets a cap in loop hours for each block then. A block that reaches its cap ends there, is read, and is reported as short.
    - **The standing rule that arms are compared at equal box time is untouched.** The blocks are checkpoints on one run. The source test compares two recipes that cost very different amounts a game, and it keeps its clock (point 23).
15. **What continues and what is read are registered apart** (both). The run continues, and is cloned, from the last accepted iteration inside the budget. *Recommended:* the block's read is of the average of the last five iterations' weights, and the last iteration is read beside it on the plain pool, about one more box hour a block. If the two differ at t of 2 the block is reported as unstable, and neither is chosen after the fact. Neon reads the average alone; Astra keeps it as a second read. Reading both is the cheap way to learn whether an average is safe on a network whose weights still move fast. `avg_ckpts.py`'s fix comes first (`O-023`).
16. **Each block's end asks one question** (Astra). At the first checkpoint: has the network gained on its own rung, on 5,000 paired plain games. At the second: is it still gaining, paired with the rung and with the first checkpoint. At the third: has the gain held and does it carry over, with both references, precons and the head to head. Precons are not read at every block, so that the guard does not become the data the length is chosen on.
17. **Seed bases are reserved before first use** (Astra): one each for the calibration, the block-end reads, the source test and the closing confirmation.
18. **The references are read again at the calibrated caps and scored through `anvil.outcome`** (both), with read records (`O-064`). Five of the 20,000 games read on 12-16 ended on the clock and are void under ADR-0141; the figures move by 0.02pp at most.
19. **The guard on a bad iteration is reworded** (both): the loop watches for unstable updates and confirms a loss of strength against a registered baseline. The cause of M13's loss at iteration 64 is not known, and a 400-game read cannot see 2pp.

*Recommended against Neon:* λ stays 0.97. Neon would set 1.0, or gate 0.97 on a probe, because the trunk's gradient sum read +2.5 standard errors at 0.97 against +0.3 at 1 on the critics' probe of 12-09. That record calls the figures "reported, deciding nothing", and Astra keeps 0.97. The outcome adapter's gradient test (`O-076`) reports the trunk's mean at both values at the calibration, and λ is a setting a later block can change.

### The main run and the source test

These change the source test's scheduling and accounting. Its thresholds and lines stay as agreed 12-15.

20. **A whole state is saved at each block's end, and the gate runs from the first one saved after the engine source is ready.** If the main run has closed by then, the gate and the comparison run from the saved state and can no longer change the run. That is said before the result is seen.
21. **A source block does not cross a block's end.** A source block is a wall time and the main run's block is a count of games. The outcome's block is the main run's own continuation when the games the block has left, at the rate the block has measured, outlast it, and a clone when they do not. Which fit the main run continues as is named before any strength read.
22. **The plateau is defined on block-end reads:** two block-to-block gains in a row whose upper bound is under a margin registered at the calibration. Too little precision to tell is reported as that, and is not a plateau.
23. **The clocks are two:** a training clock that the equal-time rule uses, and a ledger of all box time. The allocation fit on the starting file is inside the engine's clock, and the source test's cost table is corrected to count it.
24. **An engine win registers the trainer it resumes with** (optimizer, replay window, guards, the next refresh), and the outcome-only ladder is kept beside it.
25. **The allocation fit's first data is specified:** a checkpoint trained with the search off has no fitted allocator and no searched windows, so a registered, uniformly sampled searched set comes first, sized for the recall's error and not only for 900 positives.

### The close and the holds

26. **The close reports three results apart** (Astra): completeness (every ask answered, with faults under their ceilings), learning (the gain from the rung's end to the close, with its curve and its cost), and the source (preferred, unresolved, screened out by the gate, or not run). A result that was not measured is reported as not measured.
27. **The verdict is one named read** (both): paired plain against `iter-405` on the reserved closing base. It is above at t of 2 or more, below at −2 or under, and otherwise **unresolved at this budget**. "Level" is dropped, since no equivalence margin was ever set. Precons, the head to head and the second reference are reported beside it. The verdict is restated with every void and faulted game counted against it, and a verdict that flips is reported as invalid.
28. **The main run is one run, and the verdict says so.** The source test's two fits measure the spread of one block, not of a whole run.
29. **The mid-block hold** is two in-loop reads in a row, each paired with the rung's day-zero read on the same seeds, both at t of −2 or under; or a block-end read below the rung at −2 or under (Neon's wording).
30. **The throughput hold's fraction is set now, at one half** of the old search-off loop's games an hour, and applies to outcome blocks with the search off. With the blocks counted in games it is what stops a slow block before its cap in hours does. *This figure is the session's.* The reviewers ask only that it be set before the calibration measures it.
31. **The undo's hold counts voids per attempted undo and per game,** and it applies to live play in Builds 3 to 5, beside the fault ceilings and the clock's void limit.
32. **Holds have an order:** validity and safety first, then the source test's disposition, then the user's choice at a block's end.

*Recommended against Neon:* no minimum of two blocks before a close. The user asked that v2 need not reach a set point before the work goes on. A close after one block is allowed, and point 26 then reports the ladder as not delivered.

### The charter questions

33. **Question 4, card naming, becomes conditional** (both). Naming is imitated only if a test that swaps the hidden cards shows the heuristic's label does not lean on them. Where it does, naming is served by the blind fallback, as a handover in writing (`O-110`).
34. **Question 2 stands with its design owed** (`O-111`), and **question 3 stands with tests owed:** two answers that differ only in order, and agreement on whole answers. Payments were not in the pilot.
35. **Question 9 stands** with point 1 before it.

### Cost

36. **The milestone is priced by build before Build 3 generates anything.** The plan gave no total. Astra's estimate is about 140 box hours from here with a 48-hour main run and a full source test. Neon's is 200 to 300 with a 36-hour run and the comparison, and it counts the first rung at 46 to 104. Neither is checked. The main run's share is a forecast until the calibration measures v2's games an hour.

## Consequences

- **Nothing was built before this was settled** but the undo's first measurement, which the user had agreed and which closed 12-16 ([findings](../ops/undo-measurement-2026-12-16.md)).
- **Build 1 grows a first step and Build 3 grows reads.** The first strength read of v2 comes later than the charter implied and rests on more.
- **The source test's document is edited again** a day after it was agreed. Its lines do not move.
- **The main run's default spend falls from 84 loop hours to 57,600 games,** about 53 loop hours at the old search-off loop's rate. v2's rate is unmeasured, and at the throughput hold's floor the same games cost about 106.
- **ADR-0143's routing list left out `O-034` to `O-038`,** which the registry routes to Build 2. `O-036` is dropped, since v2 has no schedule head.
- **No rule is born here.**
