# ADR-0143: M14 charter — v2 is built whole, imitates the heuristic on every ask, and trains on the outcome with the engine tested from inside the climb

- **Date:** 2026-12-16
- **Status:** accepted (the user, 2026-12-16, with one change: the main run is spent in blocks of rising length)
- **Design-doc anchor:** §13 (sequencing); §3 (the policy) and §9 (the bridge and the store); the [v2 sketch](../design/v2-value-architecture-sketch.md)

## Context

[ADR-0139](ADR-0139-m13-closeout.md) closed M13 and named the next milestone as the v2 boundary without chartering it. It ordered three pieces of work first, and all three are closed: the decision-surface audit's full pass, the scorer pilot (a fresh scorer holds `iter-405`'s play to within a point) and the lookahead-distillation pilot (one engine step gains +0.78 ± 0.27pp at the plateau and a second is not detected).

Since then the user has agreed the pieces a charter rests on. The outcome contract is [ADR-0141](ADR-0141-outcome-contract.md). The bridge, the store, the model and the trainer's interface are the [contracts](../design/v2-contracts.md). The source test's route and lines are its [plan](../design/v2-source-test.md). The upstream merge that sets v2 up is the pin `08a27b571b` ([ADR-0142](ADR-0142-upstream-merge-20261215.md)), and the old architecture's two references are read on it: `iter-405` at 0.5922 ± 0.0069 plain and 0.3967 ± 0.0069 on held-out precons, and the checkpoint of record at 0.6116 ± 0.0069 and 0.4163 ± 0.0070.

What is not agreed is the milestone itself: its order, what closes each part, what it leaves out, and the handful of settings the contracts leave to the charter (4.7).

## Decision

**M14 opens.** Its plan is [m14-plan.md](../design/m14-plan.md), which holds the build order, the done-when clauses and the hold conditions. In brief:

1. **Build 0, closed:** the upstream merge and the references' re-read. One agreed read on the merged jar comes before any fork commit, the undo's first measurement (`O-095`); `O-090`'s replays are done.
2. **Build 1, the fork:** the undo, v2's controller beside the old one, the engine's side of the outcome contract, and the event record. Each commit proves the old path unchanged, so the references stand.
3. **Build 2, Python:** the network, the decision record and the sources' adapters, a new driver and trainer, and the reads through `anvil.outcome`.
4. **Build 3, the first rung and the calibration:** v2 imitates the heuristic on every ask. The rung closes on coverage, with a strength floor and no parity gate.
5. **Build 4, the main run on the outcome,** with the search off, spent in blocks of rising length. Each block ends on a full read and a talk with the user.
6. **Build 5, the engine source and the source test,** built beside the main run.

**The verdict is registered in three forms:** at the budget spent, v2 is above `iter-405` on the pin (a paired t of 2 or more), level with it, or below it (−2 or under). The milestone closes on any of the three.

**Nine charter questions are decided as the draft recommended,** but for the main run's length: the pool is held at `cf2ca6ba`; revealed cards are known cards in the observation; every surface is decoded one pick at a time; card naming is imitated at the first rung; there is no Duel Commander track; the first rung's floor is 0.40, λ is 0.97 and the network's sizes are the pilot's; package pins hold from the calibration on; the seed set rotates at the first rung's read; and one session supervises at most three working.

**The user's change, 12-16.** The draft proposed a first block of 84 loop hours, the length of an M13 arm. The user asked for a shorter main run or runs of several lengths, for two reasons: the new architecture may not take the old one's time to improve, and v2 need not reach the old one's level before the work goes on. The plan now spends the main run in blocks of rising length, each closed by a full read and a talk, and no block or later build waits on v2 reaching `iter-405`'s level. The block lengths in the plan (12, 24 and 48 loop hours) are the drafting session's figures and wait on the user's word.

## Consequences

- **The milestone trains one new network and compares it with two references, not arms with each other.** The source test is its only comparison of recipes, and it is already registered.
- **The references are read once more** on rotated seed bases at the first rung's read, about 4 box hours.
- **The old bridge and `iter-405` stay playable through the fork work.** A fork commit that fails its identity proof is a dataset boundary, and the references are read again on it.
- **v2's stores are a new format.** No store of the old format trains v2, and the rows on file serve as fixtures only.
- **No rule is born here.** The standing rules a v2 surface must meet are the existing ones the contracts cite (ADR-0102, ADR-0104, ADR-0116).

**Routing.** Every open item with the destination `v2-scoping` is routed in the registry at acceptance, with the route in its note. They fall in five groups:

- **Into a build:** `O-013`, `O-014`, `O-015`, `O-056`, `O-066`, `O-072`, `O-076`, `O-078`, `O-082`, `O-086`, `O-087`, `O-102`, `O-104`, `O-105`; with them from other destinations, `O-011`, `O-024`, `O-029` to `O-033`, `O-044`, `O-092`, `O-093`, `O-095` to `O-101`.
- **Settled by a charter question:** `O-073`, `O-075`, `O-083`, `O-103`.
- **Closed as already decided or overtaken:** `O-047` (split into four builds' items and one dropped), `O-048`, `O-049`, `O-081`.
- **Conditional, with its trigger named:** `O-016`, `O-017`, `O-020`, `O-091`, `O-094`, `O-106`.
- **Deferred past M14 with a reason:** `O-012`, `O-018`, `O-019`, `O-070`.

Three items of the destination `conditional` are overtaken by the contracts: `O-043` is answered by the source test's two seeds a source, and `O-045` and `O-046` are dropped.

The wrap-up checklist's milestone-open steps run at acceptance: the README's row, the design doc's §13, the registry's `done` and `dropped` items deleted, and the stale-data pass with `O-059`'s labels on its kill list for the user's sign-off.
