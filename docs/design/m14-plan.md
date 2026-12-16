# M14 plan — v2: a model that answers every engine decision, trained on one signal at a time (OPENED 2026-12-16, ADR-0143)

**Doc status:** living · M14 plan (opened 2026-12-16, [ADR-0143](../decisions/ADR-0143-m14-charter.md), accepted by the user the same day with one change: the main run is spent in blocks of rising length). What the user agreed is marked with its date. The main run's block lengths are this session's figures and wait on the user's word. The record is [m14-running-record.md](m14-running-record.md).

*Status: OPEN, and held for amendments. Build 0 is closed ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)), the undo's first measurement included ([findings](../ops/undo-measurement-2026-12-16.md)). Nothing of Builds 1 to 5 is built.*

**Reviewed 12-16 by [Astra](../ops/gpt-m14-plan-review-2026-12-16.md) and [Neon](../ops/neon-m14-plan-review-2026-12-16.md), at the user's request, before any build.** Both say the direction is sound and the plan is not ready to build against. The errors of fact they found are corrected below. What they found missing or unsound is in [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), a proposal that waits on the user (`O-112`): the build order, the first rung's close, the main run's lengths and reads, the fit with the source test, and the closing clauses. This plan is rewritten to it when it is accepted, and no build starts before then.

## Charter

**M14 builds v2 and takes it through its first rung and its main run on the pin `08a27b571b`.** v2 is a single option scorer that answers every decision the engine asks of its seat, with no heuristic behind it unless control is handed over in writing. It trains on one signal at a time from sources built to be swapped. The milestone's product is a v2 network with a ladder of comparable checkpoints, read against the old architecture's two references on the same pin, and a measured answer to whether the engine source beats continued outcome training from inside the climb.

The deployable asset is still the network alone. The benchmark it builds toward is Commander precons, two-player first.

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

## The facts it starts from

- **The references on the pin.** `iter-405` reads 0.5922 ± 0.0069 plain and 0.3967 ± 0.0069 on held-out precons. The checkpoint of record reads 0.6116 ± 0.0069 and 0.4163 ± 0.0070, paired +1.94 ± 0.72pp and +1.96 ± 0.68pp over `iter-405` ([packet](../generated/arms/era4-refs.md), 5,000 games a read).
- **No reference exists on the pin for lookahead or the Monte Carlo opponent** (`O-064`).
- **The scorer architecture is no objection.** A fresh scorer distilled from `iter-405` read −0.69 ± 0.67pp against its teacher through the heuristic and 0.4925 ± 0.0037 head to head (t −2.04 against a half). It passed its lines; that it is within a point of the teacher is a point estimate and is not shown as an equivalence.
- **One engine step gains a little at the plateau and a second under an unchanged value is not detected** (+0.78 ± 0.27pp on four bases; −0.27 ± 0.37pp). Nothing is measured off the plateau or on v2's network.
- **The outcome's gradient had no detectable mean on the trunk at `iter-405`** and has one along a sharpening direction (+0.064 ± 0.022, `O-076`). The big run was warm-started from `shakedown-alloc/iter-019` and gained +9.46 ± 0.77pp over its era reference. How fast a fresh v2 network gains is not measured.
- **Skipping pass-only asks and fixed stops save an estimated 46.7% of a model seat's forward calls** for 0.70% of its actions (contracts, 2.10; counted on stored games, not replayed).
- **Search off cost 0.44 box hours an iteration against 1.20** on the old loop ([ADR-0135](../decisions/ADR-0135-m13-build3-arms.md)), with a 10% Monte Carlo share in both. Both reviews recompute 0.47 against 1.30 by the loop's whole wall time. v2's own costs are unmeasured.
- **The fork has a whole-game save and restore** (`GameMemento`), which leaves out the random stream, the controllers and the static id counters. It also treats Guava-built multimaps and what a memoizing supplier holds as values, and play changes them; a mark costs a median of 16.6 ms and a restore 7.7 ms.

## Build order

The fork has one writer at a time. Python pieces are written in parallel in worktrees while no run is live, and the box's runs go one after another. Sizes are given only where one is on file.

### Build 0 — the upstream merge and the references (closed)

Closed 12-16: the pin is `08a27b571b`, its ability tables are extended, and the references are re-read ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)). `O-090`'s eight saved games were replayed on the merged jar 12-16 and all finish, and the combat-damage error's cause is found (contracts, 2.3.3). The one read that came before any fork commit ran 12-16 ([findings](../ops/undo-measurement-2026-12-16.md)):

1. **The undo's first measurement** (`O-095`, `O-100`). The memento restores everything it walks, at every one of 187,174 priority asks. A played step that is rolled back leaves state it does not walk at 54.58% of 37,507 steps, and 2.42% of steps played again reach another state, nearly all from combat. No field at the copy separates the 38 divergent games. A copy's play reaches its mainline through shared hidden-keyword lists (`O-113`).

### Build 1 — the fork: v2's controller, the undo, the end records and the event record

Every commit proves the old bridge's path unchanged by trace hashes (ADR-0025), so `iter-405` stays playable and the references stand. A commit that fails the proof is a boundary, and the references are read again on it.

1. **The undo** (`O-095`), with its proof that an undone action leaves the whole state as it was and a void where it does not.
2. **v2's controller** (`O-096`): the seat casts through the engine's own cast procedure, the heuristic's entries of the contracts' table 2.8 are removed or hooked, and the tripwire counts any that remain. With it go the payability check (`O-072`), the reveal before any served answer (`O-102`), the two upstream heuristics that plan across callbacks (`O-104`) and the wrapper's generator (`O-099`).
3. **The engine's side of the outcome contract** (`O-092`).
4. **The event record and the store's fields** (`O-097`, `O-066`), with the ability key cleaned of card ids, doubled cost notes and empty hosts (`O-105`).
5. **The harness names the jar's commit and refuses a jar that is not the checkout's** (`O-101`).
6. **One game can seat v2's controller against the old bridge's,** which the head-to-head read of the close needs. How it is done is not designed.

Done when the contracts' proofs pass: 2.9's seven on a registered corpus with the tripwire at zero, and 3.4's three.

### Build 2 — Python: the network, the decision record, the loop and the reads

1. **The network** of contracts 4.1: ability text at every candidate, no fixed widths, numbers as candidates, payment as asks, event tokens as history, three outputs, working stop-gradient switches.
2. **The decision record and the sources' adapters** (4.4), each with its gradient test, the outcome's with the sharpening projection as its positive control (`O-076`).
3. **The new driver and trainer** (`O-098`), with the run that can be cloned whole (`O-044` goes with its proof) and the rollout-truth holdout as a routine.
4. **The reads keep score through `anvil.outcome`** (`O-093`), print the matchup-clustered error beside the per-game one (`O-078`), and take the close report's fixes (`O-082`).
5. **A served game is the same game twice** (`O-015`), since the clone's proof needs it.

Done when each adapter passes its test against the loss it replaces, the stop-gradient test passes, and a clone with the same salt continues identically.

### Build 3 — the first rung and the calibration

1. **Run supervision is hardened before a long run** (`O-029` to `O-033`).
2. **The first rung's data** is games the heuristic plays in every seat on v2's bridge, on the pool's decks, with every ask recorded. Its size is read from a learning curve at three budgets, starting from 11,520 games. That is the count of the scorer pilot's new games; the pilot trained on 15,360, and on a stronger teacher's soft targets where this rung has the heuristic's single picks.
3. **The fit** gives every task a fit record. The fixed stops are fitted on these games.
4. **The calibration,** on games that are not strength seeds: the caps from v2's own games (`O-013`), the learning rate under the recipe's constant, games an hour, and the source test's budget and margins.
5. **The read.** The seed set and the state bank rotate here (`O-024`), and the two references are read once more on the new bases, about 4 box hours, so that every later v2 read pairs with them.
6. **Package pins start here** and hold through the main run and the source test, with an update only at a pause and a forkcheck after it.

*The close of the rung.* The rung is a coverage test first and a strength test second. It closes when every task has a fit record, a whole-game read against the plain heuristic runs with no handover and every fault class under its registered limit, and held-out agreement with the heuristic is reported by task. Its strength line is a floor and not a gate on parity: the main run starts when the read is at or above 0.40 on 5,000 games. Below the floor a second imitation round on the student's own games runs first, and how the heuristic labels a position without acting on it is not designed.

### Build 4 — the main run, on the outcome, in blocks

The main run starts from the end of the first rung with the search off. Its recipe is registered whole before launch.

- λ is 0.97, the sketch's floor.
- The network's sizes are the pilot's (width 512, 10 layers, 8 heads), since that size held `iter-405`'s play.
- Half of generation is against the plain heuristic and half is self-play. The recipe of record played 40% plain heuristic, 10% the Monte Carlo opponent and 50% self-play; the Monte Carlo opponent waits on a reference on the pin (`O-014`).
- **The run is spent in blocks of rising length, and each block ends on a full read and a talk with the user** (the user, 12-16). How fast v2 gains is not known, so no block is sized on the old architecture's 84-hour arm. No block and no later build waits on v2 reaching `iter-405`'s level.
- *The lengths are this session's figures and wait on the user's word:* 12, 24 and 48 loop hours, which is 12, 36 and 84 in all. They are restated in games at the calibration, since v2's games an hour are unmeasured.
- **A block continues the one before it as the same run.** The three reads are then one learning curve at the cost of the longest run, where three separate runs of 12, 36 and 84 hours would cost 132. What separate runs would add is the spread from one run to the next, and the source test's two fits a source measure that where a decision rests on it.
- **The read at a block's end** is 5,000 games plain and 5,000 on held-out precons, paired with both references, about 2 box hours at `iter-405`'s prices. The talk after it picks the next block as registered, a block of another length, or the main run's close at that checkpoint. A block past the third is registered anew.
- The plateau's figure is registered at the calibration, as the source test asks. The source test's gate runs from the main run's checkpoint when the engine source is built, whichever block that falls in.
- The rollout audit of the value head runs every iteration, and a guard watches for an iteration that loses about 2pp to its batch order (`O-056`).

### Build 5 — the engine source and the source test

The engine source is built on v2 beside the main run and never holds it up: the scorer's allocation head and its fit, lookahead on v2's bridge with option identity in every reader (`O-086`, `O-087`), the refresh routine, and the read drivers for two fits a side. The gate and, on a pass, the loop comparison run as the [source test](v2-source-test.md) says. On file the gate is about 15 box hours and the comparison about 50, at `iter-405`'s prices.

## Done when

1. Builds 1 and 2 pass their proofs.
2. The first rung closes as above.
3. The main run has closed at a block's end on the user's word, and its checkpoint of record is read on 5,000 games against each reference: plain, on held-out precons, and head to head against `iter-405`, which plays through the old bridge.
4. The source test's gate has run once, and whatever it bought has closed by the plan's own rules.
5. A closeout ADR states the verdict in one of three registered forms: v2 is above `iter-405` (paired t of 2 or more), level with it, or below it (t of −2 or under), at the budget spent. A verdict below `iter-405` closes the milestone like the other two.

## Hold conditions

Each stops the work for a talk with the user. None is a verdict.

- The undo's proof voids more games than a limit registered with its first measurement.
- The first rung is under its floor after a second round.
- A block's in-loop reads fall below the rung's end at t = −2 before the block ends. A block that ends level is not a hold, since every block ends in a talk.
- v2 generates fewer games an hour than a fraction of the old search-off loop registered at the calibration.

## Charter decisions (the user, 12-16)

The user agreed all nine as recommended, with one change to the sixth.

1. **The pool stays `cf2ca6ba` for the whole milestone,** so that v2 is read against the references. Pool growth by precon era (`O-012`) is the milestone after. The precon read stays a guard on unseen cards.
2. **Revealed cards are carried as known cards in the observation.** It is the simpler form, the event record already has to say what a seat was shown, and the hidden-card head is not in this milestone.
3. **Every answer is decoded one pick at a time, the ordering and set surfaces included.** Both reviews of 12-12 advise against a joint form, and contracts 4.1.6 requires of the scorer the memory of pick order it needs, which is not built.
4. **Card naming is imitated at the first rung like any other ask.** The heuristic reads the opponent's library, so the student learns the average of a teacher that peeks and its agreement will be low. Without it the task has no fit record and is not served.
5. **No Duel Commander track in M14,** although upstream now implements the format. The ruleset is ADR-0018's and the benchmark is precons.
6. **The first rung's floor is 0.40, λ is 0.97 and the network's sizes are the pilot's.** The main run's length is changed: it is spent in blocks of rising length (Build 4), and the lengths wait on the user's word.
7. **Package pins hold from the calibration on.**
8. **The seed set rotates at the first rung's read,** and the references are read again on the new bases.
9. **One supervising session and at most three working at once:** one writer in the fork, one on the network and trainer in a worktree, one on the store and the reads. The contracts are the interface between them.

## Not in M14 (each routed in the registry)

Pool growth and the capacity probe (`O-012`), the precon benchmark's own document (`O-070`), the four-player track (`O-019`), the hidden-card head and the belief sampler (`O-018`), learned stops (`O-091`), a length term in the reward (`O-020`), a critic as a source and the gates' reruns (`O-017`), the masked student (`O-061`), the next-event head, the luck ledger's recertification until an Ante-corrected read is wanted (`O-094`), and the unscheduled list (`O-028`, `O-050`).
