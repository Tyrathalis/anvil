# ADR-0140: the precon benchmark's pins: decks as printed, Forge's default rules per player count, cumulative era tiers, and three fixed reference opponents

- **Date:** 2026-12-10
- **Status:** accepted (the user, 12-10)
- **Design-doc anchor:** §7 of anvil-design-v2.md (evaluation); closes pin 6 of the [M13 plan](../design/m13-plan.md)

## Context

Commander precons are the project's legible benchmark, with a two-player and a four-player track on the same lists and declared release eras ([ADR-0126](ADR-0126-m12-closeout.md), 11-16 addenda). The deck list is 178 decks in three eras, 2011 to 2020, 2021 to 2023 and 2024 to 2026 ([ADR-0130](ADR-0130-m13-held-out-precon-read.md), addenda). Pin 6 left three things open: the rules and bans of each track, how pairs are drawn across eras, and the reference opponents. They were wanted at v2's scoping (registry item `O-060`).

Three facts were read for this decision.

- **Two of the 178 lists hold a card on Forge's Commander banned list.** Trade Secrets is in Political Puppets (2011) and Dockside Extortionist is in Mystic Intellect (2019). The check matched every card name in the installed deck files against `res/formats/Casual/Commander.txt` at the pin `2d10c8b369`.
- **Forge's defaults, as read in the fork at the pin.** A Commander game starts at 40 life ([ADR-0018](ADR-0018-ruleset-scope-clarification.md)). The default mulligan is the London rule. The first mulligan is free only in a game of more than two players. Other rules were not read one by one.
- **Deck strength, not era, explains the gradient in the held-out read.** Once a heuristic holding the same decks is the yardstick, the model's deficit is flat across eras and unseen shares (ADR-0130, third addendum).

## Decision

1. **Decks are played as printed, and no ban list applies.** The canonical list is what makes the benchmark legible, so a later ban does not change a deck.
2. **Each track plays Forge's default Commander rules for its player count, and the benchmark's document writes them out.** The two-player track is the rule set every read so far has used: 40 life, the London mulligan, no free mulligan. The four-player track is assumed to take Forge's four-player defaults, and it is pinned when the pod is built into the setup. The jar at the fork pin is the definition where the written rules and the engine differ.
3. **Eras are cumulative tiers.** Tier 1 is the 46 decks of 2011 to 2020, tier 2 adds the 67 of 2021 to 2023, and tier 3 is all 178. Pairs are drawn from the whole tier, so tiers 2 and 3 mix eras. An entrant names the tier it plays.
4. **Deck strength is controlled in the read, not by keeping eras apart.** Each drawn pair is played with the decks both ways round, and the figure is reported beside a heuristic mirror on the same pairs.
5. **Three fixed reference opponents.**
   - The plain Forge heuristic. It is the continuity number and the internal scoreboard.
   - The Monte Carlo heuristic on its count budget (`FLAT_MC_COUNT_BUDGET`, 8 rounds; [ADR-0128](ADR-0128-m13-upstream-merge-20261118.md)). The budget is a count and never a clock, so the opponent does not change with the box's load. It is the headline number.
   - `big-run/iter-405`, network alone, served with the extended card and ability tables. This is ADR-0130's text arm, which reads 0.4078 ± 0.0069 on precons against 0.2798 ± 0.0063 as served (5,000 games each, the era before the pin).
6. **A reference figure belongs to one engine.** No Monte Carlo figure of an earlier jar compares with one on the pin ([ADR-0138](ADR-0138-m13-rollout-seat-isolation-pin.md)), so the references are read again at every dataset boundary.

## Consequences

- Registry item `O-060` is done.
- The pool grows oldest-first, as already decided, and each growth step now matches a tier.
- The four-player track's rules, its cost measurement and its reference seats stay with the pod's scoping. No item is raised here; the pod is not scheduled.
- The benchmark has no document of its own yet. It is written when the first tiered read is designed, and it carries decision 2's written rules. This is registry item `O-070`.
- The paired read of the Monte Carlo opponent on the old jar and the new, routed to pin 6 by the [11-27 audit review](../ops/audit-review-2026-11-27.md), is not needed for the pin: decision 6 reads the references on one engine. It is dropped with that reason.
- No standing rule is born.
