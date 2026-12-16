# ADR-0141: one outcome contract: a finished game has one end kind and each seat one score, from one module

- **Date:** 2026-12-15
- **Status:** proposed
- **Amends:** ADR-0135 (late addendum of 2026-11-30, the scoring rule)
- **Design-doc anchor:** §7 of anvil-design-v2.md (evaluation); the [v2 sketch](../design/v2-value-architecture-sketch.md), consideration 10; registry `O-005`

## Context

The trainer, the critic's loader and the reads score a capped or drawn game differently. ADR-0139 names three false readings in M13's last week that came from this; the [record](../design/m13-running-record.md) of 12-09 15:35 has the case, where three capped games of 480 made a pattern of offsets by phase because the trainer scored them 0 and the critic left them out.

A read of every site that turns a finished game into a number (a subagent's inventory of `main` at `92031ef`, 12-15, not rechecked line by line) finds seven conventions in use.

| Convention | Where |
|---|---|
| A cap is 0, a rules draw a half, a void game is left out | `anvil/evals/game_score.py` and the reads that import it ([ADR-0135](ADR-0135-m13-build3-arms.md), late addendum) |
| Every game without a winner is 0, a crash is skipped | the policy trainer's reward (`anvil/training/rl.py`) |
| Every game without a winner is 0, a crash is 0 too | `d8_report`, `m13_mc_report`, `qhead.build_targets` |
| The rollout winrate, with draws and caps as non-wins and crashes out of the count | the value bank and the rollout holdout (`value_pretrain`), the drill reports |
| Decisive games only | the critic's loader by default, `value_pretrain.bank_outcome`, Ante, the analysis battery |
| A cap and a rules draw are both a half | the head to head, the search's terminal leaf in the fork |
| Plus one, minus one and zero | two schedule and payment scripts |

Four hazards sit beside them.

- **A capped rollout cannot be told from a rules draw.** The `end` record of a fork or rollout frame carries no cap field, and the rollout labels merge the two.
- **The search values a capped rollout at a half** where the trainer's reward for the same game is 0.
- **`no_outcome` and `drill_skip` score a half** in the reads' module, by falling through, where the trainer skips them.
- **Three sites leave games out without counting them.**

The harness ends a game in three ways of its own: a turn cap, a cap on decision windows, and a wall clock of 300 seconds that is widened under search. A fourth, a hard limit of 360 seconds, is recorded as a hang.

## Decision

The user's direction of 12-15: scoring is standardised in one module; a rules draw is a half; a crash is left out; a timeout is a loss, because a player has some control over whether it reaches a state that is expensive to compute.

1. **A finished game has exactly one end kind.**
   - `win`: exactly one seat won.
   - `rules_draw`: the rules ended the game with no winner.
   - `cap`: the harness ended it, with the reason `turns`, `windows` or `clock`.
   - `void`: a crash, a hang, a clock end while another job held the GPU, a game with no outcome, or a skipped drill.
2. **Each seat has one score.** The winner scores 1 and every other seat of that game 0. Each seat of a rules draw scores a half. Every seat of a capped game scores 0. A void game has no score.
3. **That score is the only outcome number.** It is the trainer's return, the target of the value head and the critic, a rollout's label, the search's value of a finished copy, and a read's score. A value therefore means the seat's expected score under the recipe's caps, and the two seats' values in one game need not sum to one.
4. **A comparison is a difference of scores.** A read against a fixed opponent reports the model seat's mean score. A paired read takes the difference of two scores game by game. A head to head reports the mean of one network's score minus the other's, so a capped game counts zero for both; the share it prints, half of one plus that difference, is the figure the head to head reports today.
5. **A void game is counted and never scored.** It leaves a pairing on both sides. Every report prints its games by kind and its caps by reason. A statistic that conditions on the kind says so in its name and prints what it left out; no loader leaves out a scored game silently.
6. **The caps are part of the recipe.** The turn cap, the window cap and the clock's allowance are written in a store's header and a read's manifest, and two figures compare only at the same caps. The clock is a guard against a hung game and is set wide enough that the count caps end a game first; a game it ends does not reproduce from its seed, so its count is read before a figure is.
7. **One module holds the rule.** `anvil/outcome.py` classifies an end record and returns the seats' scores, and no other file reads `status`, `winner`, `cap` or `draw_clock`. A test fails on a new reader outside it. The scripts that only reproduce M13's figures are frozen on a named list with the convention each used.
8. **At v2's boundary the engine writes the kind.** Every `end` record carries the end kind and the cap's reason, on a mainline frame, a fork frame and a rollout alike. Rollout labels count caps apart from rules draws, and the search's value of a finished copy is the seat's score.

**What this amends in ADR-0135's late addendum.** The rule for a read against a fixed opponent stands. Three things change. The head to head's "a capped game is a half" is restated as point 4 and gives the same figure. `no_outcome` and `drill_skip` are void, where the module scored them a half by falling through. The trainer's reward for a rules draw moves from 0 to a half, so the addendum's "it matches the trainer's reward (1 for a win, 0 otherwise)" holds for a cap and no longer for a rules draw.

## Consequences

- **No figure on file changes.** M13's numbers stay under the conventions that made them, and no M13 number is compared with a v2 number except through a bridge read ([ADR-0139](ADR-0139-m13-closeout.md)).
- **Every v2 figure is under this contract,** the rollout-truth holdout for v2's value head included.
- **Rules draws are rare,** so the trainer's change is small: nearly every draw on file is a cap (ADR-0135).
- **The search's values move at v2's boundary.** A capped rollout is worth 0 and not a half, which changes lookahead's targets where rollouts reach a cap. v2 is a dataset boundary already.
- **A standing rule is born** and goes into [standing-rules.md](../standing-rules.md) when this is accepted: a finished game is scored by `anvil.outcome` and nowhere else.
- **Follow-ups** are in the [registry](../data/open-items.yaml): the module and the migration of the sites v2 keeps (`O-091`), and the engine's end records, rollout labels and terminal leaf after the upstream merge (`O-092`).
