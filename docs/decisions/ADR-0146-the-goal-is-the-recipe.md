# ADR-0146: The goal is the recipe, a simple and repeatable method that produces a model that plays Magic; the next step is two-player Commander precons with a bot players can reach

- **Date:** 2026-12-17
- **Status:** accepted (the user, 2026-12-17: decisions 1 to 3 are the user's words, and decisions 4 to 8 were accepted as written)
- **Amends:** ADR-0143 (charter decision 1, the pool held for the whole milestone)
- **Design-doc anchor:** the opening and §13 of anvil-design-v2.md

## Context

The user asked on 12-17 for an audit of whether the project's goals had become unwieldy. The audit found the work focused and the goal unwritten.

- **The founding gate is met.** The design doc's §14 budgets 4 to 8 months to "beats the heuristic AI". Parity came at M3 on 07-28, and the checkpoint of record reads 0.6116 ± 0.0069 on 5,000 plain games on the fork commit `08a27b571b`.
- **The successor goal is written in addenda.** The user chose Commander precons as the legible benchmark on 11-16 ([ADR-0126](ADR-0126-m12-closeout.md), last addendum), and [ADR-0140](ADR-0140-precon-benchmark-pins.md) pinned its rules and tiers. The benchmark's own document (`O-070`) and pool growth (`O-012`) are deferred past M14.
- **On that benchmark the model is under the heuristic.** The checkpoint of record reads 0.4163 ± 0.0070 on 5,000 held-out precon games on the same commit.
- **The checkpoint of record has no recipe.** Its lineage runs through imitation, an early self-play run, a warm start, a big run in five segments and an average of five checkpoints. The recipe of record is marked not attributed ([ADR-0139](ADR-0139-m13-closeout.md)).
- **The design doc describes five modules and one is live.** `anvil/tutor`, `anvil/mentor` and `anvil/heads` are one line each, drills are off in the recipe of record, and the luck ledger measured ×1.03 to ×1.04 against a bar of 1.5×.
- **Nothing a player can use holds the agent.** The playable release and the Chronicle mode ship without it.

## Decision

**The user's words, 12-17.**

1. **The prize is the recipe.** The goal is "a simple and repeatable method of producing a model that can play Magic", and the aim is to solve the problem of Magic bots. A strong model is the recipe's evidence. A few weeks of compute to produce one is acceptable.
2. **The next step is two-player Commander precons with a bot that real players can reach.**
3. **The pool decision of ADR-0143 may be reopened where that is appropriate.** The pool was held apart from v2 to see how quickly v2 improves beside the old architecture. The project wants the whole precon pool soon and wants to be efficient.

**Proposed by this session, waiting on the user.**

4. **The recipe is read on six lines.** The first three are the model's and the last three are the recipe's own.
   - Complete: the model answers every engine decision with no heuristic behind it.
   - Strong: the paired two-player precon read against the plain heuristic, beside ADR-0140's other two reference opponents.
   - Playable: a person can sit across from it in Forge.
   - Cheap: the games and box hours from an empty network to that read, on one box.
   - Repeatable: a second run from an empty network, with no setting changed, lands inside a band registered before it runs.
   - Simple: the recipe is one document, with its stages, the one signal each trains on, and every setting.
5. **Work is on the path if it moves one of the six lines or is needed by work that does.** Everything else is parked by name in the registry and takes no session. A read whose answer would not change the recipe is not run.
6. **The pool route.** The first rung and the first block of 9,600 games stay on `cf2ca6ba`. They give v2's rate of gain beside the one curve on file from an imitation start, which is +6.75 ± 2.31pp in 12,000 games on another network, pin and loader ([ADR-0019](ADR-0019-d6-donewhen4-resolution.md)). At the first block's talk the default next step is the registered recipe run again from an empty network, unchanged, on the precon pool. That run is the repeat of decision 4 and not a second cost. The blocks of 28,800 and 57,600 games on `cf2ca6ba` are run only if the first block leaves the rate comparison unresolved. The precon pool is prepared beside Build 1, so that it does not wait on the talk.
7. **The first precon run is on tier 3, all 178 decks.** One model is then read on every tier, and ADR-0140's tiers stay the ladder an entrant names. A run that falls short is diagnosed on tier 1. Retraining tier by tier measures how cost grows with the pool, and that answer changes no decision now.
8. **The design doc says which parts are scheduled.** At the next documentation pass Tutor, Mentor, Grindstone, the belief head, match play, the Rust engine and the second game are marked as the long-run vision with no slot. The Chronicle mode is named as its own product outside this goal. The playable build is the route for the Playable line, and a first seat for a v2 checkpoint in it is scoped after the first rung.

## Consequences

- **M14 is the recipe's first run from an empty network.** A verdict of level with `iter-405`, from a written recipe at a measured cost, is a result for this goal and not a null. The audit called M14 an investment milestone, and under decision 1 it is the main line.
- **M14's registered verdict and reads do not change.** The plain read against `iter-405` stays the verdict on `cf2ca6ba`, and precons stay a guard there, not read at every block. The audit's suggestion to watch the precon read at each block's end is withdrawn: the plan keeps the guard off the data the length is chosen on, and the reason stands.
- **The holdout is defined before the pool grows.** Today's precon read is on decks and cards the model has not seen. A pool of all 178 decks leaves none, so `O-070`'s document names the decks held out of training and the read that takes the guard's place.
- **On acceptance** `O-012` and `O-070` move from after M14 into it, the open items of Builds 1 and 5 are each asked whether the first run from an empty network needs them, and an item is raised for the playable seat. Until then the registry holds one item, `O-146`.
- **No standing rule is born while this is proposed.** Decision 5 becomes one on acceptance.

## Addendum, 2026-12-17: accepted

The user accepted decisions 4 to 8 as written, the same evening. The acceptance carried out the consequences above.

- **Decision 5 is a standing rule,** under "Scoping and routing" in [standing-rules.md](../standing-rules.md).
- **The M14 plan carries the pool route:** charter decision 1, Build 4 and the done-when clauses ([m14-plan.md](../design/m14-plan.md)).
- **The registry:** `O-146` is done. `O-012` and `O-070` are routed into M14. `O-147` is the precon pool's preparation, `O-148` the v2 seat in the playable build, `O-149` the Build 1 items the first run may not need, and `O-150` the design doc's marking.
- **The triage of Builds 1 and 5 was done by the items' text only.** Five Build 1 items are candidates to leave the first run's path, and none is moved until the fork session confirms it (`O-149`). The source test stays, and which run its gate is taken from is settled at the first block's talk (`O-011`).
