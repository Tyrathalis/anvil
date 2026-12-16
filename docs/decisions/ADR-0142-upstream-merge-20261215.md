# ADR-0142: the upstream merge before v2 (engine `2d8fef80a0` → `d39bff03e9`): one merge commit, one crash fix and the forkcheck's diagnostics inside the boundary

- **Date:** 2026-12-15
- **Status:** proposed (the user, 12-15: the merge comes before any v2 fork work, and the fork's `master` is not pushed until the user has seen the read; the pin moves on the user's acceptance)
- **Design-doc anchor:** §9 (fork discipline; engine upgrades as dataset boundaries); registry `O-074`

## Context

v2 is built in the fork: a new bridge beside the old one, and an undo of an action on upstream's `GameMemento` ([contracts](../design/v2-contracts.md); registry `O-095`, `O-096`). The user's order of work puts an upstream merge first, so that this fork work starts on a current engine and the milestone has one dataset boundary at its start.

Upstream `master` was at `d39bff03e9` (2026-12-15 UTC), 309 commits past the pin's base `2d8fef80a0`: 74 in `forge-ai`, 59 in `forge-game`, 17 in `forge-core`, 1,898 files. A trial merge predicted six conflicting files.

## Decision

1. **A merge, as one commit after a tag** ([ADR-0110](ADR-0110-m12-upstream-merge-20260916.md)'s rule). Tag `pre-merge-20261215` = `a56adb3c27`. The merge commit is `7f4ab0967f` on the fork's `master`.
2. **The six conflicts were the predicted six.**
   - `ComputerUtilAbility.java`, `SacrificeEffect.java`: upstream's form taken whole. Upstream merged the fork's cast-payoff fix ([#12949](https://github.com/Card-Forge/forge/pull/12949)) and fixed the per-type sacrifice prompt in its own way. The fork's delta in both files is now zero.
   - `AiController.java`: both sides added methods at one place. The fork's count-budget helpers and upstream's `wastedCounter` are both kept.
   - `ComputerUtilMana.java`: upstream gave `groupSourcesByManaColor` a set of sources to leave out. The fork's per-scan memo of that grouping holds every source, so it is used only when the set is empty; a call that leaves sources out builds its own grouping.
   - `FlatMonteCarloPicker.java`: upstream's confirmation of a win found on the first sample, with the fork's `measured()` on its return. Under the count budget the hard deadline is unbounded, so the confirmation's loop is not bound by the clock.
   - `GameCopier.java`: upstream's loop over the players, its known top card, its phased-out battlefield and its lenient commander map, with the fork's two counts of what a copy leaves out (a departed commander, a departed player's card). Upstream's `lenientMap` is the fork's own, line for line.
3. **The census wrapper follows one changed callback by hand.** `PlayerController.chooseCardsToDiscardFrom` takes a `DelayedReveal` where it took the visible cards, and the wrapper merged cleanly but did not compile. Its census field `visibleToChooser` is now `revealed`; no Python reader names either. The wrapper's generator was not used, because it no longer reproduces the checked-in wrapper (`O-099`).
4. **One crash fix is inside the boundary**, `e654441e91`. Upstream's [#13263](https://github.com/Card-Forge/forge/pull/13263) (12-09) renamed the placer of Shadrix Silverquill's third mode to `ThisTargetedPlayer`. When the charm resolves on its other mode and the stack has removed this mode's target as illegal, `CountersPutAllEffect.resolve` read the first entry of an empty list. The mode now does nothing (CR 608.2b). It changes games, so it lands before the baseline, as [ADR-0128](ADR-0128-m13-upstream-merge-20261118.md) did with its crash fix. The fix is queued for upstream ([worklist](../design/upstream-worklist.md), Tier 0.14).
5. **The forkcheck's diagnostics ride as their own commit**, `0bc07d4b4f`: two opt-in flags that add hidden state to the digest and carry the AI's memory into the copy. With both off the digest is unchanged, which its proof shows.
6. **The boundary's forkcheck baseline is `run-20261215-mergefix-baseline`**, on the fixed jar, heuristic seats, Monte Carlo off, the standing seed set 20260703+500. `compare.py`'s default baseline moves to it when the pin moves. Every later tip is proven against it.
7. **The pin moves to `0bc07d4b4f` on the user's acceptance.** The jar that serves runs is `data/runs/merge-20261215/forge-merge-20261215-diag.jar` (sha256 `f376f10651dd5db1`). Until then nothing is pushed and the state of record names `a56adb3c27`.
8. **The fork's tests pass on the tip:** 30 classes, 153 of 153, with the new `CountersPutAllPlacerTest`. No test had to move to the merged engine's behaviour.

## What the forkcheck read

Identity with the old jar was not expected. It was read for crashes, for the copier's fidelity, and for whether the new baseline reproduces.

| Run | Jar | Clean | Divergent | Outcome mismatch | Mainline crash | Hashes identical to |
|---|---|---|---|---|---|---|
| `run-20261213-optid-a56adb3c27` (the pin) | `a56adb3c27` | 467 | 33 | 0 | 0 | — |
| `run-20261215-merge-baseline` | the merge (`7f4ab0967f`) | 455 | 36 | 2 | 6 | the pin: 5 of 500 |
| `run-20261215-merge-repeat` | the same jar | 455 | 36 | 2 | 6 | the pass above: 500 of 500 |
| `run-20261215-mergefix-baseline` | + the fix (`e654441e91`) | 461 | 36 | 2 | 0 | the unfixed merge: 494 of 500 |
| `run-20261215-mergefix-repeat` | the same jar | 461 | 36 | 2 | 0 | the pass above: 500 of 500 |
| `run-20261215-mergediag-baseline` | + the diagnostics (`0bc07d4b4f`) | 461 | 36 | 2 | 0 | the fixed baseline: 500 of 500 |

One game in each merged pass ended before its planned fork turn and is in no column.

- **The unfixed merge crashed 6 of 500 mainline games, all on the one bug.** The forkcheck's precon pair holds Shadrix Silverquill. A recording of thrown exceptions on seed 20260742 gave the trace, which holds no fork code. Stock `master` with only [#12180](https://github.com/Card-Forge/forge/pull/12180)'s log lines threw the same trace six times in 500 `sim` games of the same pair.
- **With the fix no game crashes, and the fix changes only the six crashed games.** The other 494 mainline hashes match the unfixed merge's. The six seeds each play clean alone on the fixed jar.
- **The merged jar reproduces.** Two passes on the same jar and seeds gave identical hashes on all 500 games, for the unfixed jar and for the fixed one. No AI deadline fired in any pass, and the logs hold no exception from the game path.
- **The copier's fidelity is unchanged within noise.** 38 of 500 games diverge or end differently after the fork (7.6%) against 33 of 500 on the pin (6.6%). The difference is 1.0pp with a standard error near 1.6pp. Upstream's copier changes did not break a copy.
- **Five of 500 games match the pin's hash.** The heuristic's play has changed almost everywhere. On this pair the mean game is 17.0 turns against 18.9, and Abzan Armor wins 459 of 500 against 445.

## What a look at the divergent copies read

The user asked whether another set of copier fixes was within reach at this boundary, as three were at the last one. None was found, and two explanations are ruled out ([record](../design/m13-running-record.md), 12-15; registry `O-100`).

- **The classes are the last merge's.** By first differing play: 15 block declarations, 14 mana and land choices, 5 attacks and 4 singles, against 11, 12, 3 and 7 on the pin. Nine of the blocks are one play, a double block of the attacking commander that the copy does not make.
- **Nothing the hidden digest holds differs at the moment of the copy,** in any of the 38: the zones' walking order, commander damage and casts, and each battlefield card's sickness, turn in zone, commander flag, ability counts, attachments and AI creature value.
- **The AI's memory is not the cause.** Carrying the mainline's memory into the copy's seats changed none of the 38 copies. The field guide's explanation is corrected.
- **The first measurable difference is the count of random draws** in 32 of the 38. Of 16 seeds read with draw sites, 13 drift first in the block AI's random-trade check, which the attack AI runs as a prediction and which draws from the game's stream. What makes it run a different number of times in a copy was not found.

## What the served smoke read

200 games of `big-run/iter-405` against the heuristic on the pin's jar, and 200 on the merged tip's jar with the same pairs and seeds (`m1215smokepin`, `m1215smokenew`; 24 workers, seed base 20261215, the served table passed to both). They were read for crashes and for the bridged seat's callbacks per game, old jar against new (`scripts/merge_smoke_census.py`). The win rates are not a read.

- **No game crashed on either jar.** The merged jar finished 199 games won and 1 drawn; the pin's finished 198 and 2. Neither server logged a fallback or a veto.
- **Every served surface is reached at a comparable rate.** The priority window, attacks, blocks, the trigger confirmation and its targets, the zone-change choice, the orders, the modes, the entity sets, the mulligan and the tuck all sit within a quarter of the pin's rate per game, and each is answered by the bridge in the same share of its calls. Two rare served callbacks sit outside it: `chooseSingleSpellForEffect` (110 calls in 7 games against 44 in 6, two games holding 92 of the 110) and `chooseNumber` (22 calls against 14).
- **`chooseCardsToDiscardFrom`, the callback whose signature changed, is called 0.69 times a game against 0.43.** It is a rare callback and 200 games do not separate those rates. It was reached and answered without error.
- **One unserved callback moved a great deal.** `chooseManaFromPool` is called 8.8 times a game against 2.0. It rose at the last merge too, and follows upstream's payment path.
- **One AI deadline fired on the merged jar and none on the pin's,** in the heuristic's candidate evaluation under 24 workers. A deadline that binds changes the game, as [ADR-0128](ADR-0128-m13-upstream-merge-20261118.md) noted; one in 200 games does not show a change in its rate.

## What else the boundary changes

- **Eight of the pool's 5,149 ability keys changed, across six cards** (`data/runs/merge-20261215/abilities-0bc07d4b4f.jsonl` against the pool's dump; 162 keys at the last merge). The cards are Barrowgoyf, Bumi, Unleashed, Kozilek's Command, Nihil Spellbomb, Synthesizer Labship and Will of the Jeskai. None of the eight is in the served table `abil-cf2ca6ba-m13-qwen3`, so a served option on them is keyed on its host row and kind alone until the table is extended. Upstream changed 212 card scripts, 15 of them pool cards.
- **Upstream now holds two of the fork's fixes.** #12949 (Tier 0.11 of the worklist, merged 11-18) is in the merged base, and upstream fixed the sacrifice prompt itself, which the fork never filed. The fork's delta is 97 files.
- **The random stream counts its draws.** Upstream wrapped the per-thread stream in a counter for its undo (`MyRandom.callCount()`), and can tally draws by call site under `-Dforge.undo.debug=true`. The forkcheck's save and restore of the stream by serialisation still reproduces, as the repeats show. `AnvilRun`'s own save and restore, which lookahead uses, was not exercised by any run here.
- **Flat Monte Carlo changed in two ways.** It confirms a win found on the first sample with more samples, and it has a new setting, `FLAT_MC_OPPONENT_RESPONSES`, which is on by default and written into three of the harness's four profiles (`Cautious.ai`, `Experimental.ai`, `Reckless.ai`). Only Flat Monte Carlo reads the setting, so a game without Monte Carlo is not touched by it. No Monte Carlo figure of an earlier jar compares with one on this pin, as before ([ADR-0138](ADR-0138-m13-rollout-seat-isolation-pin.md)).

## Consequences

- **The merge is a dataset boundary.** Every figure read on `a56adb3c27` or earlier is the old era's. Nothing is compared across the merge until the references are re-read.
- **Before v2's fork work, in this order:** the user's acceptance and the push of `master` with the tag; the pin's rows in [state.yaml](../data/state.yaml) and [fork-lineage.md](../design/fork-lineage.md); the ability table extended with the eight keys and the pool dump re-pinned; the references re-read on the new pin (`big-run/iter-405` and `m13-nosearch/avg-169-173`, plain and on precons; the user, 12-15).
- **The checkpoint rows of the state table do not move until those re-reads close.** A lookahead figure starts again on this pin, as it did on the last one.
- **Routed by name:**
  - *The crash fix's upstream PR* is Tier 0.14 of the [worklist](../design/upstream-worklist.md), first in the engine slot after #12180.
  - *The census wrapper's generator* is `O-099`: v2's controller either regenerates from a generator that holds the surfaces or retires it.
  - *The copies' divergence* is `O-100`: a field-by-field comparison of a mainline and its copy, taken together with the undo's proof (`O-095`).
  - *The saved games of `O-090`* are replayed on the merged jar, as that item's routing says.
  - *A served smoke with lookahead* was not run. The first lookahead read on this pin is its smoke.
- **The playable fork is untouched.** Its own merge of upstream is the playable worklist's.
