# ADR-0147: A cap made by the heuristic's payability probes is void for outcome training

- **Date:** 2026-12-20
- **Status:** accepted
- **Amends:** ADR-0141 (decision 2, "every seat of a capped game scores 0")
- **Design-doc anchor:** §6 of anvil-design-v2.md; [v2-interface.md](../design/v2-interface.md), Interface version 6, point 7

## Context

ADR-0141 scores a capped game 0 for every seat, on the user's direction of 12-15 that running out of the compute budget is a loss, because a player has some control over whether it reaches a state that is expensive to compute. Version 5's fourth proof chain found a cap no player chose: in game 98 of the check read, Forge's heuristic asked itself 1,431 times in a row whether it could pay Aang's Waterbend, and the stock loop tripwire capped the game at the 256th probe, where the engine would have gone on and the game was won on turn 29 (`O-188`). Version 6 has v2's seat and a recorded heuristic seat cap a loop as the stock controller does, so such caps stay in the games. Astra's review of version 6's design (12-20, section 5) pointed out that a network trained on a score of 0 for them would learn a property of the controller: to avoid the choices that precede an opponent's probe loop, or to reach one when losing.

## Decision

1. A cap whose streak is made only of the heuristic's payability probes has the reason `loop:probe:<method>`, and any other loop cap keeps `loop:<method>`.
2. A `loop:probe` cap is void for outcome training and for every read that scores games: it has no score, as a crash has none. Every other cap stays 0 for every seat, as ADR-0141 decides.
3. The count of `loop:probe` caps is printed by each read that drops them.

## Consequences

`anvil/outcome.py` reads the reason and returns a void outcome for `loop:probe`, with a test, when version 6 is built. A read that leaves games out must say how many it left out. The decision record of Build 2 states which games give an outcome (`O-193`). Nothing read so far is changed: no run before version 6 writes the reason.
