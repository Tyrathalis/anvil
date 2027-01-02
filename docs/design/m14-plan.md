# M14 plan — v2: a model that answers every engine decision, trained on one signal at a time (OPENED 2026-12-16, ADR-0143; amended by ADR-0144, ADR-0145 and ADR-0146)

**Doc status:** living · M14 plan. Opened 2026-12-16 by [ADR-0143](../decisions/ADR-0143-m14-charter.md) and amended the same day by [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), after reviews by [Astra](../ops/gpt-m14-plan-review-2026-12-16.md) and [Neon](../ops/neon-m14-plan-review-2026-12-16.md). The user accepted both, each with one change: the main run is spent in blocks of rising length, and the blocks are counted in games. The user agreed the game counts the same day. [ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md), accepted 12-17, states the goal the milestone serves and moves the recipe's second run onto the precon pool. Figures that are this session's are marked. The record is [m14-running-record.md](m14-running-record.md).

*Status: OPEN. Build 0 is closed ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)), the undo's first measurement included ([findings](../ops/undo-measurement-2026-12-16.md)). Build 1's interface freeze is done at interface version 4: 240 real heuristic games written by a prototype frame writer pass every check the files hold, after an Opus instance's review of version 3 found leaks the swap test could not see ([v2-interface.md](v2-interface.md), "Real frames" and "The review of version 3"). The fork's first four commits were proved 12-17 as `33320f3940` ([lineage](fork-lineage.md)): the forkcheck's named profiles, the jar's identity (`O-101`), a copy's own hidden-keyword lists (`O-113`) and the event subscriber, off by default. Four more commits the same day make one jar play one seed the same way at every launch (`O-123` to `O-125`), and the pin was `04b0f0696d`. The undo of an action is built and proved 12-17 (`O-095`): no difference and no void in 217,982 undone steps of heuristic play, after an Opus instance broke the first proof; the pin is `edeae5948a`, and the first run plays no copy ([record](m14-running-record.md), 12-17 23:50). v2's controller is built and proved 12-18 as far as interface version 4 reaches (`O-096`; [v2-controller.md](v2-controller.md); [record](m14-running-record.md), 12-18 20:10): it stands beside the heuristic on the engine's own cast path, a refused action is undone in the callback that took the mark, the seat answers its other callbacks as asks, and every entry into the heuristic is counted; the pin is `6144947532`, pushed 12-18. Left of its order: the payability check (`O-072`), the wire client, and interface version 5 with the payment, cost and target asks (`O-119`). Build 2's Python side is merged 12-17: the reader, encoder, network, sources, trainer and server pass their tests and read 240 real games ([v2-network.md](v2-network.md)); the engine source's step, generation, the holdout and whatever needs the fork's worker are not built, and its seventeen decisions are ruled as recommended ([v2-network.md](v2-network.md)). The prototype is a reference: it moves 1 of 240 games (`O-117`) and misses plays in its listing (`O-118`), payment, cost and target asks are in no real frame yet (`O-119`), and five faults of its tracker are open (`O-122`).*

## Charter

**M14 builds v2 and takes it through its first rung and its main run on the pin `08a27b571b`.** v2 is a single option scorer that answers every decision the engine asks of its seat, with no heuristic behind it unless control is handed over in writing. It trains on one signal at a time from sources built to be swapped. The milestone's product is a v2 network with a ladder of comparable checkpoints, read against the old architecture's two references on the same pin, and a measured answer to whether the engine source beats continued outcome training from inside the climb.

The deployable asset is still the network alone. The benchmark it builds toward is Commander precons, two-player first.

**The goal the milestone serves is the recipe** ([ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md), the user, 12-17): a simple and repeatable method that produces a model that plays Magic. M14 is the recipe's first run from an empty network. The first rung and the first block are on `cf2ca6ba`, and the recipe is then run again, unchanged, on the precon pool (Build 4).

## What is already agreed

| What | Where | Agreed |
|---|---|---|
| The direction: complete by default, one signal at a time, three swappable sources, the next-event head left out with its storage made ready | [sketch](v2-value-architecture-sketch.md) | the user, 12-09 and 12-10 |
| The ten charter decisions of the full audit, and that the masks are the project's own | sketch, "the charter decisions" | the user, 12-10 and 12-11 |
| A fresh network, since the scorer holds `iter-405`'s play to within a point | [scorer pilot](v2-scorer-pilot.md) | the user, 12-13 |
| The outcome contract | [ADR-0141](../decisions/ADR-0141-outcome-contract.md) | the user, 12-15 |
| The bridge, the store, the model and the trainer's interface | [contracts](v2-contracts.md) | the user, 12-15 |
| The source test's route and lines: the main run starts on the outcome and the engine is tested from inside the climb | [source test](v2-source-test.md) | the user, 12-15 |
| The first rung imitates one teacher, the heuristic, on every ask of v2's bridge | record, 12-15 20:30 | the user, 12-15 |
| v2's bridge is a new controller beside the old one, and the old path is proven unchanged at each fork commit | record, 12-15 20:30 | the user, 12-15 |
| The undo of an action is built on upstream's `GameMemento` | [findings](../ops/undo-prior-work-2026-12-15.md) | the user, 12-15 |
| Fixed stops from the start; learned stops deferred | contracts, 2.10 | the user, 12-15 |
| The build order, the done-when and hold clauses and the nine charter decisions below | [ADR-0143](../decisions/ADR-0143-m14-charter.md) | the user, 12-16 |
| The main run is spent in shorter blocks of rising length, and nothing waits on v2 reaching the old architecture's level | Build 4 below | the user, 12-16 |
| The amendments after the two reviews: the build order, a bar for each task, the main run's read, the fit with the source test, and the close | [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md) | the user, 12-16 |
| The main run's checkpoints are counts of games; hours are its cost and the source test's clock | Build 4 below | the user, 12-16 |
| The goal is the recipe, read on six lines; the pool is `cf2ca6ba` through the first block and the precon pool after it, on all 178 decks | [ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md) | the user, 12-17 |

## The facts it starts from

- **The references on the pin.** `iter-405` reads 0.5922 ± 0.0069 plain and 0.3967 ± 0.0069 on held-out precons. The checkpoint of record reads 0.6116 ± 0.0069 and 0.4163 ± 0.0070, paired +1.94 ± 0.72pp and +1.96 ± 0.68pp over `iter-405` ([packet](../generated/arms/era4-refs.md), 5,000 games a read).
- **No reference exists on the pin for lookahead or the Monte Carlo opponent** (`O-064`).
- **The scorer architecture is no objection.** A fresh scorer distilled from `iter-405` read −0.69 ± 0.67pp against its teacher through the heuristic and 0.4925 ± 0.0037 head to head (t −2.04 against a half). It passed its lines; that it is within a point of the teacher is a point estimate and is not shown as an equivalence.
- **One engine step gains a little at the plateau and a second under an unchanged value is not detected** (+0.78 ± 0.27pp on four bases; −0.27 ± 0.37pp). Nothing is measured off the plateau or on v2's network.
- **The outcome's gradient had no detectable mean on the trunk at `iter-405`** and has one along a sharpening direction (+0.064 ± 0.022, `O-076`). The big run was warm-started from `shakedown-alloc/iter-019` and gained +9.46 ± 0.77pp over its era reference. How fast a fresh v2 network gains is not measured.
- **Skipping pass-only asks and fixed stops save an estimated 46.7% of a model seat's forward calls** for 0.70% of its actions (contracts, 2.10; counted on stored games, not replayed).
- **From an imitation start the old architecture gained +6.75 ± 2.31pp in 12,000 games** with the search off (`d6-run1` and then `d6-run3`, 25 iterations of 480; [ADR-0019](../decisions/ADR-0019-d6-donewhen4-resolution.md)). It is the one curve on file from such a start, on another network, pin and loader.
- **Search off cost 0.44 box hours an iteration of 480 games against 1.20** on the old loop ([ADR-0135](../decisions/ADR-0135-m13-build3-arms.md)), with a 10% Monte Carlo share in both. That is about 1,090 games an hour. Both reviews recompute 0.47 against 1.30 by the loop's whole wall time. v2's own costs are unmeasured.
- **The fork has a whole-game save and restore** (`GameMemento`), which leaves out the random stream, the controllers and the static id counters. It also treats Guava-built multimaps and what a memoizing supplier holds as values, and play changes them; a mark costs a median of 16.6 ms and a restore 7.7 ms.

## Build order

The fork has one writer at a time. Python pieces are written in parallel in worktrees while no run is live, and the box's runs go one after another. Sizes are given only where one is on file. The milestone is priced by build before Build 3 generates anything; Astra's estimate is about 140 box hours from here and Neon's is 200 to 300, and neither is checked.

### Build 0 — the upstream merge and the references (closed)

Closed 12-16: the pin is `08a27b571b`, its ability tables are extended, and the references are re-read ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)). `O-090`'s eight saved games were replayed on the merged jar 12-16 and all finish, and the combat-damage error's cause is found (contracts, 2.3.3). The one read that came before any fork commit ran 12-16 ([findings](../ops/undo-measurement-2026-12-16.md)):

1. **The undo's first measurement** (`O-095`, `O-100`). The memento restores everything it walks, at every one of 187,174 priority asks. A played step that is rolled back leaves state it does not walk at 54.58% of 37,507 steps, and 2.42% of steps played again reach another state, nearly all from combat. No field at the copy separates the 38 divergent games. A copy's play reaches its mainline through shared hidden-keyword lists (`O-113`).

### Build 1 — the interface freeze, then the fork

**The interface freeze comes first, before the sessions split.** One session writes what the others build against, as files a test can read: the wire schema, the store's record schema, the catalogue of callbacks with each one's pick form, the identity rules, the known-cards part of the observation (`O-111`), card naming's candidate set and blind fallback (`O-110`), and shared fixtures. The [contracts](v2-contracts.md) stay the prose, and these are their executable form.

**Every fork commit is proved twice.** Trace hashes prove the heuristic seats unchanged (ADR-0025). A second proof plays `iter-405` through the old bridge on fixed seeds, one worker on an idle server, and compares observations and answers, since the hashes do not see a served seat. A commit that fails either is a boundary, and the references are read again on it.

The fork's first three commits, in order (all three done 12-17, with the forkcheck's named profiles before them and the four commits of `O-123` to `O-125` after; [lineage](fork-lineage.md)):

1. **The jar names its commit, and the harness refuses a jar that is not the checkout's** (`O-101`). The trace hashes' dependence on the JVM's directory is found here or worked around.
2. **The event subscriber** (contracts 3.2.10), followed at once by a 100-game smoke that reports the stream's bytes, its longest sequence, memory, games an hour and the undo's cost.
3. **A copy gets hidden-keyword lists of its own** (`O-113`), before any copy is used for a label, a payability check, a rollout or a search.

Then:

4. **The undo** (`O-095`, done 12-17), on the memento with its walk extended to the three kinds of state the measurement found it leaves. Its proof is that an undone action leaves the whole state as it was, with a void where it does not. It is proved at a priority ask on heuristic seats; the point a refused action is undone from is the controller's to define and prove.
5. **v2's controller** (`O-096`): the seat casts through the engine's own cast procedure, the heuristic's entries of the contracts' table 2.8 are removed or hooked, and the tripwire counts any that remain. With it go the payability check and its corpus read (`O-072`, 2.4.4), the reveal before any served answer (`O-102`), the two upstream heuristics that plan across callbacks (`O-104`), the wrapper's generator (`O-099`), the fixed stops' hooks (2.10) and the fault counters (2.2.8).
6. **The teacher's labels.** The stock AI answers some announcements with nothing and pays without a callback, so its labels in v2's decision space are reconstructed. A corpus shows the heuristic's modes, targets, costs and mana choices recovered as v2's picks.
7. **The engine's side of the outcome contract** (`O-092`).
8. **The event record and the store's fields** (`O-097`, `O-066`), with the ability key cleaned of card ids, doubled cost notes and empty hosts, and new ability tables for the cleaned keys (`O-105`).
9. **Seating v2's controller against the old bridge's in one game is shown feasible,** and no more. The build is beside the main run (Build 4).

Done when the contracts' proofs pass (2.9's seven on a registered corpus with the tripwire at zero, and 3.4's three) and the teacher's corpus recovers its labels.

### Build 2 — Python: the network, the decision record, the loop and the reads

1. **The network** of contracts 4.1: ability text at every candidate, no fixed widths, numbers as candidates, payment as asks, event tokens as history, known cards in the observation (`O-111`), three outputs, working stop-gradient switches, and the allocation head's architecture. The head's fit is Build 5's.
2. **v2's server, the store's reader and the encoder** for event tokens and known cards, with the `memory` and `unfit` faults and the gradient-norm rows (4.6).
3. **The decision record and the sources' adapters** (4.4), each with its gradient test, the outcome's with the sharpening projection as its positive control (`O-076`).
4. **The new driver and trainer** (`O-098`), with the run that can be cloned whole (`O-044` goes with its proof) and the rollout-truth holdout as a routine. A whole state is saved from the first iteration, since that is cheap to design in and costly to add to a run that is training.
5. **The reads keep score through `anvil.outcome`** (`O-093`), print the matchup-clustered error beside the per-game one (`O-078`), and take the close report's fixes and the two launcher tests that collide across sessions (`O-082`). `avg_ckpts.py`'s fix is here (`O-023`).
6. **A served game is the same game twice** (`O-015`), since the clone's proof needs it.

Done when each adapter passes its test against the loss it replaces, the stop-gradient test passes, and a clone with the same salt continues identically.

### Build 3 — the first rung and the outcome's calibration

The rung is written out in [v2-first-rung.md](v2-first-rung.md), agreed with the user 12-23: the games and their cost, the held-out set, the fits and the bar for a task.

1. **Run supervision is hardened before a long run** (`O-029` to `O-033`).
2. **The first rung's data** is games the heuristic plays in every seat on v2's bridge, on the pool's decks, with every ask recorded. It is three nested budgets of 11,520, 23,040 and 46,080 games, fitted at matched optimizer steps. M1's curve on the heuristic's picks rose to 50 thousand games and was flat to 100 thousand ([ADR-0006](../decisions/ADR-0006-500k-default-on-stopping-rule.md)).
3. **A task is served when it has passed its own bar.** The bar is a count of training examples with a real choice, a held-out agreement above the task's prior, agreement on whole answers for sequences, and a nonzero gradient into each new input. A task with too little traffic gets targeted data first. The fixed stops are fitted on these games.
4. **Card naming is imitated from the blind teacher, which reads only the seat's view** ([ADR-0145](../decisions/ADR-0145-naming-teacher-and-own-decklist.md), amending ADR-0144's point 33). The test that swaps the hidden cards is run on the teacher, and the teacher must pass it (`O-110`).
5. **The calibration of the outcome's side,** on games that are not strength seeds. It sets the caps from v2's own games, with the tails measured first and straggler carry-over built only if a cap is raised (`O-013`); the wall-clock guard with its void limit (ADR-0141, decision 7); the three fault ceilings (contracts 2.2.9); the learning rate under the recipe's constant; games an hour; the plateau's margin; and the forecast of each main-run block in loop hours. The outcome adapter's gradient test reports the trunk's mean at λ of 0.97 and of 1. The rollout-truth bank is generated here.
6. **Seed bases are reserved before first use:** one each for the calibration, the block-end reads, the source test and the closing confirmation. The seed set and the state bank rotate here (`O-024`).
7. **The references are read again** on the new bases at the calibrated caps, scored through `anvil.outcome`, with read records (`O-064`), about 4 box hours.
8. **The rung's reads:** 5,000 games against the plain heuristic with no handover; 5,000 on held-out precons; the value head's ranking and calibration on the rollout-truth bank before any outcome update; a day-zero read on the main run's in-loop seeds; the served network against its offline scores; and fixed stops on against off on a small paired set.
9. **Package pins start here** and hold through the main run and the source test, with an update only at a pause and a forkcheck after it.

*The close of the rung is two findings, reported apart.* **Coverage** is certified when every served task has passed its bar, the whole-game read runs with no handover and every fault class under its ceiling, and held-out agreement is reported by task. **The permission to start outcome training** is the floor: the plain read is at or above 0.40 on 5,000 games, with a second read on fresh seeds when the first is within two standard errors of it. The floor catches a broken rung, and the bars catch a broken task. A read under the floor is diagnosed before more data is prescribed, and a second round then compares a refit on the student's games with a refit on as many more of the teacher's.

### Build 4 — the main run, on the outcome, in blocks counted in games

The main run starts from the end of the first rung with the search off. It is one run, and its recipe is registered whole before launch.

- λ is 0.97, the sketch's floor. It is a setting a later block can change.
- The network's sizes are the pilot's (width 512, 10 layers, 8 heads), since that size held `iter-405`'s play.
- Half of generation is against the plain heuristic and half is self-play. The recipe of record played 40% plain heuristic, 10% the Monte Carlo opponent and 50% self-play; the Monte Carlo opponent waits on a reference on the pin (`O-014`).
- **The run is spent in blocks of rising length, each ended by a full read and a talk with the user** (the user, 12-16). No block and no later build waits on v2 reaching `iter-405`'s level.
- **The checkpoints are at 9,600, 28,800 and 57,600 games generated** (the user, 12-16). A block ends at the first iteration that completes its count, and void and faulted games are counted in it and reported apart. The counts are 8, 24 and 48 loop hours at the old search-off loop's rate. A block past the third is registered anew.
- **Hours are the cost and not the length.** The calibration forecasts each block's loop hours, and the user sees the forecast and sets a cap in loop hours for each block before the launch. A block that reaches its cap ends there, is read, and is reported as short.
- **A block continues the one before it as the same run,** from the last accepted iteration inside the count. A whole state is saved at each block's end.
- **The block's read is of the average of the last five iterations' weights,** with the last iteration read beside it on the plain pool. If the two differ at t of 2 the block is reported as unstable, and neither is chosen after the fact.
- **Each block's end asks one question.** At the first checkpoint: has the network gained on its own rung, on 5,000 paired plain games. At the second: is it still gaining, paired with the rung and with the first checkpoint. At the third: has the gain held and does it carry over, with both references, held-out precons and the head to head. Precons are not read at every block, so that the guard does not become the data the length is chosen on.
- **The talk after a read** picks the next block as registered, a block of another count, or the main run's close at that checkpoint. A close after one block is allowed.
- **The first block is closed (12-29).** The average of its last five states scores 0.529 ± 0.007 against the heuristic, +10.48 ± 0.77 points over the rung on the same games (t = 13.7), and the last state does not differ from it (+0.38 ± 0.54) ([packet](../generated/arms/v2-main-1.md)). Neither rule is triggered.
- **The second run's plan is written** (12-29, [v2-second-run.md](v2-second-run.md)): the fork's two fixes first, then the recipe on the precon pool. **Its block is closed (01-01):** +11.70 ± 0.72 points over its rung, stable, and the gain carries to the held-out decks ([packet](../generated/arms/v2-precon-main-1.md)).
- **The plateau** is two block-to-block gains in a row whose upper bound is under the margin registered at the calibration. Too little precision to tell is reported as that.
- The rollout audit of the value head runs every iteration. The loop watches for unstable updates and confirms a loss of strength against a registered baseline (`O-056`); a 400-game in-loop read cannot see 2pp.
- **After the first block the default next step is the recipe's second run, on the precon pool** ([ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md), decisions 6 and 7). The first block's talk picks it unless the first block leaves v2's rate of gain unresolved beside the old architecture's, and the blocks of 28,800 and 57,600 games on `cf2ca6ba` are run only in that case. The second run starts from an empty network on the pool of all 178 precon decks, with its own first rung and no setting changed. Its training games are drawn from 160 of them: 18 decks, six an era, are held out (the user, 12-19; the decks are in the pool's [findings](../ops/precon-pool-prep-2026-12-19.md)). It is registered before its launch: the recipe as one document, the band a repeat must land in, its reads on ADR-0140's reference opponents, and the read on the held-out decks (`O-070`). The pool is built beside the live one as `869c95f1`, and its ability table and rung games wait on Build 1 (`O-147`). Which run the source test's gate is taken from is settled at the same talk (`O-011`).
- **Built beside the run:** the game that seats v2's controller against the old bridge's, with the two-server harness it needs in Python. The close's head to head needs it and the first reads do not.

### Build 5 — the engine source and the source test

The engine source is built on v2 beside the main run and never holds it up. Build 5 owns the allocation head's fit and its first data, lookahead on v2's bridge with option identity in every reader (`O-086`, `O-087`), the refresh routine, the read drivers for two fits a side, and the calibration of the engine's side, which cannot be priced before the engine runs on v2. It also owns the first trial of drills, positions of real games played on from, for rare and difficult decisions (the user, 12-28; `O-240`); whether to run it is asked at the first block's talk. The gate and, on a pass, the loop comparison run as the [source test](v2-source-test.md) says, from the first whole state saved after the engine source is ready. Its blocks are wall times and do not cross a main-run block's end. On file the gate is about 15 box hours and the comparison about 50, at `iter-405`'s prices.

## Done when

1. Builds 1 and 2 pass their proofs.
2. The first rung closes as above.
3. The main run has closed at a block's end on the user's word. The recipe's second run, on the precon pool, has closed at a block's end on the user's word or is reported as not run, and its reads are reported apart from the verdict.
4. The source test's gate has run once, and whatever it bought has closed by its own rules; or it is reported as not run.
5. A closeout ADR reports three results apart, and a result that was not measured is reported as not measured:
   - **Completeness:** every ask answered, with faults under their ceilings.
   - **Learning:** the gain from the rung's end to the close, with its curve and its cost. After one block the ladder is reported as not delivered.
   - **The source:** preferred, unresolved, screened out by the gate, or not run.
6. **The verdict is one named read:** the closing checkpoint paired against `iter-405` on 5,000 plain games of the reserved closing base. It is above at t of 2 or more, below at −2 or under, and otherwise unresolved at this budget. Held-out precons, the head to head against `iter-405` through the old bridge, and the checkpoint of record are reported beside it. The verdict is restated with every void and faulted game counted against it, and a verdict that flips is reported as invalid. Any of the three closes the milestone, and the verdict says the main run was one run.

## Hold conditions

Each stops the work for a talk with the user. None is a verdict. They are taken in this order: validity and safety, then the source test's disposition, then the user's choice at a block's end.

- **The undo voids more than its limit,** counted per attempted undo and per game, in live play in Builds 3 to 5. The limit, registered 12-18 (the user; `O-157`): live play holds when more than 1 in 10,000 attempted undos void, or when the undo voids more than 1 game in 200. Each figure is read only once three voids are counted. Any void in a proof run is a finding on its own. The mainline's first measurement, 12-17, read no void in 217,982 undone steps of heuristic play, which puts the rate under 1.4 in 100,000 at 95%.
- **A fault class passes its ceiling, or the clock's voids pass their limit.**
- **The first rung is under its floor** after its diagnosis and second round.
- **A block is losing:** two in-loop reads in a row, each paired with the rung's day-zero read on the same seeds, both at t of −2 or under; or a block-end read below the rung at −2 or under.
- **v2 generates fewer than half the old search-off loop's games an hour** in an outcome block with the search off (*the fraction is this session's*). With the blocks counted in games, this is what stops a slow block before its cap in hours does.

## Charter decisions (the user, 12-16)

The user agreed all nine, with a change to the sixth, and then the amendments to the second, third, fourth, sixth and ninth.

1. **The pool is `cf2ca6ba` through the first rung and the first block,** so that v2's rate of gain is read beside the old architecture's and against the references. The recipe's second run is on the precon pool (`O-012`; Build 4), by [ADR-0146](../decisions/ADR-0146-the-goal-is-the-recipe.md), which amends the charter's hold for the whole milestone. On `cf2ca6ba` the precon read stays a guard on unseen cards.
2. **Revealed cards are carried as known cards in the observation.** The design is owed at the interface freeze (`O-111`).
3. **Every answer is decoded one pick at a time, the ordering and set surfaces included.** Two tests are owed: two answers that differ only in order, and agreement on whole answers. Contracts 4.1.6 requires of the scorer the memory of pick order it needs, which is not built, and payments were not in the pilot.
4. **Card naming is imitated from a teacher that does not peek,** and a seat knows its own decklist by default (ADR-0145; Build 3, `O-110`).
5. **No Duel Commander track in M14,** although upstream now implements the format. The ruleset is ADR-0018's and the benchmark is precons.
6. **The first rung's floor is 0.40 with a bar for each task, λ is 0.97 and the network's sizes are the pilot's.** The main run is spent in blocks counted in games (Build 4).
7. **Package pins hold from the calibration on.**
8. **The seed set rotates at the first rung's read,** and the references are read again on the new bases.
9. **One supervising session and at most three working at once,** after the interface freeze: one writer in the fork, one on the network and trainer in a worktree, one on the store and the reads. The frozen files are the interface between them.

## Not in M14 (each routed in the registry)

The trunk-capacity probe unless the precon run falls short (`O-012`), the four-player track (`O-019`), the hidden-card head and the belief sampler (`O-018`), learned stops (`O-091`), a length term in the reward (`O-020`), a critic as a source and the gates' reruns (`O-017`), the masked student (`O-061`), the next-event head, the luck ledger's recertification until an Ante-corrected read is wanted (`O-094`), and the unscheduled list (`O-028`, `O-050`).
