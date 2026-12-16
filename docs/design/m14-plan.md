# M14 plan — v2: a model that answers every engine decision, trained on one signal at a time (PROPOSED 2026-12-16, ADR-0143)

**Doc status:** living · M14 plan, a proposal of 2026-12-16 with [ADR-0143](../decisions/ADR-0143-m14-charter.md); not opened. What the user has already agreed is marked with its date. Everything marked *proposed* is this session's recommendation and is not decided. The record stays [m13-running-record.md](m13-running-record.md) until the charter is accepted, and is [m14-running-record.md](m14-running-record.md) from then.

*Status: PROPOSED. Nothing in it is built. Build 0 is closed ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)).*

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

## The facts it starts from

- **The references on the pin.** `iter-405` reads 0.5922 ± 0.0069 plain and 0.3967 ± 0.0069 on held-out precons. The checkpoint of record reads 0.6116 ± 0.0069 and 0.4163 ± 0.0070, paired +1.94 ± 0.72pp and +1.96 ± 0.68pp over `iter-405` ([packet](../generated/arms/era4-refs.md), 5,000 games a read).
- **No reference exists on the pin for lookahead or the Monte Carlo opponent** (`O-064`).
- **The scorer architecture is no objection.** A fresh scorer distilled from `iter-405` read −0.69 ± 0.67pp against its teacher and 0.4925 ± 0.0037 head to head.
- **One engine step gains a little at the plateau and a second under an unchanged value is not detected** (+0.78 ± 0.27pp on four bases; −0.27 ± 0.37pp). Nothing is measured off the plateau or on v2's network.
- **The outcome's gradient had no detectable mean on the trunk at `iter-405`** and has one along a sharpening direction (+0.064 ± 0.022, `O-076`). A fresh network leaves the plateau; from its own start the big run gained +9.46 ± 0.77pp over its era reference.
- **Skipping pass-only asks and fixed stops save an estimated 46.7% of a model seat's forward calls** for 0.70% of its actions (contracts, 2.10; counted on stored games, not replayed).
- **Search off costs 0.44 box hours an iteration against 1.20** on the old loop. v2's own costs are unmeasured.
- **The fork has a whole-game save and restore** (`GameMemento`), which leaves out the random stream and the controllers.

## Build order

The fork has one writer at a time. Python pieces are written in parallel in worktrees while no run is live, and the box's runs go one after another. Sizes are given only where one is on file.

### Build 0 — the upstream merge and the references (closed)

Closed 12-16: the pin is `08a27b571b`, its ability tables are extended, and the references are re-read ([ADR-0142](../decisions/ADR-0142-upstream-merge-20261215.md)). Two reads on the merged jar remain before any fork commit, both already agreed:

1. **`O-090`'s eight saved games are replayed** on the merged jar, with the combat-damage error's cause read in the same pass.
2. **The undo's first measurement:** a mark and a restore at every priority ask of the standing 500 seeds, with the fields that differ after a restore listed (`O-095`). The same pass compares a copy's fields with its mainline's for `O-100`.

### Build 1 — the fork: v2's controller, the undo, the end records and the event record

Every commit proves the old bridge's path unchanged by trace hashes (ADR-0025), so `iter-405` stays playable and the references stand. A commit that fails the proof is a boundary, and the references are read again on it.

1. **The undo** (`O-095`), with its proof that an undone action leaves the whole state as it was and a void where it does not.
2. **v2's controller** (`O-096`): the seat casts through the engine's own cast procedure, the heuristic's entries of the contracts' table 2.8 are removed or hooked, and the tripwire counts any that remain. With it go the payability check (`O-072`), the reveal before any served answer (`O-102`), the two upstream heuristics that plan across callbacks (`O-104`) and the wrapper's generator (`O-099`).
3. **The engine's side of the outcome contract** (`O-092`).
4. **The event record and the store's fields** (`O-097`, `O-066`), with the ability key cleaned of card ids, doubled cost notes and empty hosts (`O-105`).
5. **The harness names the jar's commit and refuses a jar that is not the checkout's** (`O-101`).
6. *Proposed:* **one game can seat v2's controller against the old bridge's,** which the head-to-head read of the close needs.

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
2. **The first rung's data** is games the heuristic plays in every seat on v2's bridge, on the pool's decks, with every ask recorded. *Proposed:* its size is read from a learning curve at three budgets, starting from the scorer pilot's 11,520 games.
3. **The fit** gives every task a fit record. The fixed stops are fitted on these games.
4. **The calibration,** on games that are not strength seeds: the caps from v2's own games (`O-013`), the learning rate under the recipe's constant, games an hour, and the source test's budget and margins.
5. **The read.** *Proposed:* the seed set and the state bank rotate here (`O-024`), and the two references are read once more on the new bases, about 4 box hours, so that every later v2 read pairs with them.
6. **Package pins start here** and hold through the main run and the source test, with an update only at a pause and a forkcheck after it (*proposed*; the user asked 12-15).

*Proposed close of the rung.* The rung is a coverage test first and a strength test second. It closes when every task has a fit record, a whole-game read against the plain heuristic runs with no handover and every fault class under its registered limit, and held-out agreement with the heuristic is reported by task. Its strength line is a floor and not a gate on parity: the main run starts when the read is at or above 0.40 on 5,000 games. Below the floor a second imitation round on the student's own games runs first, and how the heuristic labels a position without acting on it is not designed.

### Build 4 — the main run, on the outcome

The main run starts from the end of the first rung with the search off. Its recipe is registered whole before launch.

- *Proposed:* λ = 0.97, the sketch's floor.
- *Proposed:* the network's sizes are the pilot's (width 512, 10 layers, 8 heads), since that size held `iter-405`'s play.
- *Proposed:* half of generation is against the heuristic and half is self-play, as the recipe of record has it (`--heur-frac 0.5`); the Monte Carlo opponent waits on a reference on the pin (`O-014`).
- *Proposed:* a first block of 84 loop hours, the length of an M13 arm, continued while its trailing reads climb. The plateau's figure is registered at the calibration, as the source test asks.
- The rollout audit of the value head runs every iteration, and a guard watches for an iteration that loses about 2pp to its batch order (`O-056`).

### Build 5 — the engine source and the source test

The engine source is built on v2 beside the main run and never holds it up: the scorer's allocation head and its fit, lookahead on v2's bridge with option identity in every reader (`O-086`, `O-087`), the refresh routine, and the read drivers for two fits a side. The gate and, on a pass, the loop comparison run as the [source test](v2-source-test.md) says. On file the gate is about 15 box hours and the comparison about 50, at `iter-405`'s prices.

## Done when (proposed)

1. Builds 1 and 2 pass their proofs.
2. The first rung closes as above.
3. The main run reaches its registered plateau or spends its registered budget, and its checkpoint of record is read on 5,000 games against each reference: plain, on held-out precons, and head to head against `iter-405`, which plays through the old bridge.
4. The source test's gate has run once, and whatever it bought has closed by the plan's own rules.
5. A closeout ADR states the verdict in one of three registered forms: v2 is above `iter-405` (paired t of 2 or more), level with it, or below it (t of −2 or under), at the budget spent.

## Hold conditions (proposed)

Each stops the work for a talk with the user. None is a verdict.

- The undo's proof voids more games than a limit registered with its first measurement.
- The first rung is under its floor after a second round.
- The main run's trailing reads show no gain over the rung's end at t = 2 after its first 20 box hours.
- v2 generates fewer games an hour than a fraction of the old search-off loop registered at the calibration.

## Charter questions for the user

Each has this session's recommendation. None is decided.

1. **The pool stays `cf2ca6ba` for the whole milestone** (*recommended*), so that v2 is read against the references. Pool growth by precon era (`O-012`) is the milestone after. The precon read stays a guard on unseen cards.
2. **Revealed cards are carried as known cards in the observation** (*recommended*, `O-075`). It is the simpler form, the event record already has to say what a seat was shown, and the hidden-card head is not in this milestone.
3. **Every answer is decoded one pick at a time, the ordering and set surfaces included** (*recommended*, `O-083`). Both reviews of 12-12 advise against a joint form, and contracts 4.1.6 gives the scorer the memory of pick order it needs.
4. **Card naming is imitated at the first rung like any other ask** (*recommended*, `O-073`). The heuristic reads the opponent's library, so the student learns the average of a teacher that peeks and its agreement will be low. The alternative, no rung-1 training for naming, leaves the task without a fit record and so unserved.
5. **No Duel Commander track in M14** (*recommended*, `O-103`), although upstream now implements the format. The ruleset is ADR-0018's and the benchmark is precons.
6. **The first rung's floor of 0.40,** the main run's first block of 84 hours, λ of 0.97 and the pilot's sizes, as above.
7. **Package pins from the calibration on,** as above.
8. **The seed rotation at the first rung's read,** with the references read again on the new bases.
9. **How the work is split across sessions.** *Recommended:* one supervising session and at most three working at once: one writer in the fork, one on the network and trainer in a worktree, one on the store and the reads. The contracts are the interface between them.

## Not in M14 (each routed in the registry)

Pool growth and the capacity probe (`O-012`), the precon benchmark's own document (`O-070`), the four-player track (`O-019`), the hidden-card head and the belief sampler (`O-018`), learned stops (`O-091`), a length term in the reward (`O-020`), a critic as a source and the gates' reruns (`O-017`, `O-061`), the next-event head, the luck ledger's recertification until an Ante-corrected read is wanted (`O-094`), and the unscheduled list (`O-028`, `O-050`).
