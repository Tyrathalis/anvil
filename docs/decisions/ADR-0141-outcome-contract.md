# ADR-0141: one outcome contract: a game has one end kind and each seat one score, from one module

- **Date:** 2026-12-15
- **Status:** accepted (the user, 2026-12-15, as its third draft; [Astra's](../ops/gpt-v2-contracts-review-2026-12-15.md) and [Neon's](../ops/neon-v2-contracts-review-2026-12-15.md) reviews of the first and [Astra's](../ops/gpt-v2-contracts2-review-2026-12-15.md) of the second are folded in)
- **Amends:** ADR-0135 (late addendum of 2026-11-30, the scoring rule); ADR-0102 (pin 3, the caps)
- **Design-doc anchor:** §7 of anvil-design-v2.md (evaluation); the [v2 sketch](../design/v2-value-architecture-sketch.md), consideration 10; registry `O-005`

## Context

The trainer, the critic's loader and the reads score a capped or drawn game differently. ADR-0139 names three false readings in M13's last week that came from this; the [record](../design/m13-running-record.md) of 12-09 15:35 has the case, where three capped games of 480 made a pattern of offsets by phase because the trainer scored them 0 and the critic left them out.

A read of every site that turns a finished game into a number finds seven conventions in use. The inventory is a subagent's of `main` at `92031ef`, with the sites the two reviews added; it is not rechecked line by line.

| Convention | Where |
|---|---|
| A cap is 0, a rules draw a half, a void game is left out | `anvil/evals/game_score.py` and the reads that import it ([ADR-0135](ADR-0135-m13-build3-arms.md), late addendum) |
| Every game without a winner is 0, a crash is skipped | the policy trainer's reward (`anvil/training/rl.py`) |
| Every game without a winner is 0, a crash is 0 too | `d8_report`, `m13_mc_report`, `m13_precon_report`, `baseline_reads`, `qhead.build_targets` |
| The rollout winrate, with draws and caps as non-wins and crashes out of the count | the value bank and the rollout holdout (`value_pretrain`), the drill reports, `sched_paired_read` |
| Decisive games only | the critic's loader by default, `value_pretrain.bank_outcome`, Ante, the analysis battery, `precon_strength_report`, `build2_read`, `lookahead_data`, `qhead.load_points`, `critic_lookahead_read` |
| A cap and a rules draw are both a half | the head to head, the search's terminal leaf in the fork, three schedule and payment scripts |
| Plus one, minus one and zero | `payment_certify`, `sched_pins` |

Five hazards sit beside them.

- **A rollout the harness ended can be labelled a win for an arbitrary seat.** Forge marks every surviving player a winner when a game is ended as a draw. The mainline reads the winner through the unique-winner rule since ADR-0102. Four rollout sites still read `isDraw()` and `getWinningLobbyPlayer()` (`AnvilRun.java:3376`, `:3555`, `:4407`, `:4615`). How often a rollout ends at a cap is not measured, so labels on file cannot be corrected.
- **A copy has a fresh window budget.** The window counter is a field of the game that starts at zero in a copy, so a rollout from window 1,600 can run 1,650 more where its mainline game had 50 left.
- **The search values a capped copy at a half** where the trainer's reward for the same game is 0, and gives its own clock's expiry no value.
- **`no_outcome` and `drill_skip` score a half** in the reads' module and the head to head, by falling through, where the trainer skips them.
- **Three sites leave games out without counting them,** and the head to head keeps a seed index that has one of its two seatings.

**The causes that end a game today.** The rules end it with a winner or without. Three counts end it and reproduce from the seed: turn 52, 1,650 priority windows, and 256 identical callbacks in a row (`loop:<method>`, `Census.java:153`). A wall clock of 300 seconds ends it as a draw, and a hard limit of 360 seconds is recorded as `crash_or_hang`; both are widened under search, rollouts and Monte Carlo. A worker that dies leaves a skip and no end record. The harness finds afterwards that a clock end overlapped another job's hold on the GPU. The engine's stack has a guard of its own that ends the game as a draw: more than 999 objects on the stack, or a mandatory trigger that keeps returning, which is the rules' own draw (`MagicStack.java:207-215`). A search leaf, a search void, a drill's completion and a replay's horizon also end play through Forge's draw, on a copy or on a mainline; they are stops, not ends of a game.

On the second lookahead round's 29,998 read games against the heuristic, 29,767 were won, 100 ended at the turn cap, 96 at the window cap, 26 at the loop guard, 1 on the clock and 8 crashed. Of its 19,997 searched generation games, 25 ended on the clock.

## Decision

The user's direction of 12-15: scoring is standardised in one module; a rules draw is a half; a crash is left out; running out of the compute budget is a loss, because a player has some control over whether it reaches a state that is expensive to compute; the budget is a count, and the wall clock stops being a cap.

1. **A scheduled game has exactly one end kind,** and a cause that the harness records when it acts.
   - `win`: the rules ended the game and exactly one seat won.
   - `rules_draw`: the rules ended the game with no winner. The stack's returning mandatory trigger is one.
   - `cap`: a count ended it. The reason is `turn`, `windows` or `loop`, as the engine writes them, or `stack` for the stack's depth guard.
   - `void`: anything else. That is a crash, a hang, the wall clock, a dead worker, a game with no outcome, an end record that contradicts itself, and a skipped drill.
   - A void cause wins over every other; a cap wins over the survivors Forge marks as winners; a clock that fires after the game is over changes nothing. The cause is recorded by whatever ends the game, at the moment it does.
   - A deliberate stop (a drill's completion, a replay's horizon, a search's leaf) is a disposition of its own, recorded as a stop, and is not a game end.
2. **Each seat has one score.** The winner scores 1 and the other seat 0. Each seat of a rules draw scores a half. Every seat of a capped game scores 0. A void game has no score. The contract is for two seats; a game of more seats takes its rule with the multiplayer track (`O-019`).
3. **The score is the only terminal number.** It is the trainer's terminal reward, the target of the value head and the critic, a rollout's label, the search's value of a finished copy, and a read's score. A value means the seat's expected score under the recipe's caps and its opponents. The two seats' values sum to one minus the chance of a cap, so no consumer takes one seat's value as one minus the other's. A return with a penalty or a clamp in it is a shaped return and is named apart from the score.
4. **A comparison is a difference of scores.** A read against a fixed opponent reports the model seat's mean score. A paired read takes the difference of two scores game by game. A head to head reports the mean of one network's score minus the other's, so a capped game counts zero for both; it prints the share (half of one plus that difference) beside each network's own mean score and cap rate. On complete pairings the share is the figure the head to head reports today.
5. **A void game is counted and never scored.** It leaves a pairing on both sides, and a seed index with one seating left is left out. Every report prints its games by kind, its caps by reason and its voids by cause. Leaving games out conditions the figure on finishing, so a read whose verdict the voids could change states the verdict with every void counted for and against. A statistic that conditions on the kind says so in its name and prints what it left out.
6. **The compute budget is counts, and it is part of the recipe.** The caps are written in a store's header and a read's manifest, and two figures compare only at the same caps. The window cap keeps counting the engine's priority grants, which do not depend on who answers a seat; a count of answered asks would give a game against the heuristic a different budget from a self-play game, so forward calls are counted beside the cap and not by it. The caps are raised at v2's calibration, after the straggler carry-over (`O-013`), from the distribution v2's own games show. A copy starts where its mainline game stood: the turn, the grants used, and the loop guard's callback and streak.
7. **The wall clock is a guard and not a cap.** It exists because a game stuck inside the engine never reaches a count. It is set far outside what a healthy game takes on the registered box, and a game it ends is void. A read and a training iteration print their clock voids by arm and cause, a search's stopped copies included, and each registers a limit on them above which it is suspended, because a line that is expensive and losing can leave both the reads and the training data this way. A search's own clock on a copy is the same: a copy it stops has no value.
8. **One module holds the rule.** `anvil/outcome.py` takes a game's raw record and returns its kind, its cause and the seats' scores. Only that module interprets `status`, `winner`, `cap` and `draw_clock`; code that writes, carries or compares those fields for integrity is not a reader. A test fails on a new interpreter outside it. The scripts that only reproduce M13's figures are frozen on a named list with the convention each used.
9. **At v2's boundary the engine writes the cause, and the game's row is the authority.** Every `end` record carries the cause, the seats the engine marked as winners, the winner the unique-winner rule gives and the counters, on a mainline frame, a fork frame and a rollout alike. The harness adds what only it can know (a dead worker, a clock end) to the game's row in `games.jsonl`, which is what the module reads; a game whose worker died gets a row, where today it is only a skip. A stop on a copy (a leaf, a search void, a horizon) is written as a stop and never as a cap. The four rollout sites take the unique-winner rule, and the search's value of a finished copy is the seat's score.

**The luck ledger is outside the contract until it is certified again.** Ante signs a seat-1 correction as the negative of seat 0's and centres play or draw on a half (`anvil/ante/certify.py:54-70`). Both hold only when the seats' values sum to one. Ante stays a statistic of decisive games, named so, and its migration is a registry item.

**What this amends.** In ADR-0135's late addendum, the rule for a read against a fixed opponent stands. The head to head's "a capped game is a half" is restated as point 4. `no_outcome` and `drill_skip` are void. The trainer's reward for a rules draw moves from 0 to a half. A clock end, which the addendum scored as a cap, is void. In ADR-0102's pin 3 the wall clock stops being a cap, and the cap values are set again at v2's calibration.

## Consequences

- **No figure on file changes.** M13's numbers stay under the conventions that made them, and no M13 number is compared with a v2 number except through a bridge read ([ADR-0139](ADR-0139-m13-closeout.md)).
- **Every v2 figure is under this contract.** v2's rollout-truth holdout is generated fresh under it, because rollout labels on file carry the winner fault above.
- **A scored cap reproduces from its seed wherever the game itself does,** which a clock end did not.
- **Rules draws are rare,** so the trainer's change is small: nearly every draw on file is a cap (ADR-0135).
- **The search's values move at v2's boundary.** A capped copy is worth 0 and not a half, and a copy inherits its game's remaining budget. v2 is a dataset boundary already.
- **A hang inside the engine is void and not a loss.** The 8 crashes and the stack overflows of `O-090` are of this kind. A count on the engine's work between two asks would turn them into caps; it is a candidate under `O-090` and is not part of this decision.
- **A standing rule is born,** in [standing-rules.md](../standing-rules.md) under gates and reads: a finished game is scored by `anvil.outcome` and nowhere else.
- **The module exists.** `anvil/outcome.py` and `tests/test_outcome.py` were written on acceptance. The test holds the list of the 51 files that read a game's end fields before it, and fails on a new one.
- **Follow-ups** are in the [registry](../data/open-items.yaml): the migration of the reads v2 keeps (`O-093`); the engine's end records, the rollout sites, the copy's budget and the terminal leaf, after the upstream merge (`O-092`, behind `O-074`); Ante's certification under the contract (`O-094`).
