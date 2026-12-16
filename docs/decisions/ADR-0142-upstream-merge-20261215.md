# ADR-0142: the upstream merge before v2 (engine `2d8fef80a0` → `d39bff03e9`): one merge commit, three crash guards, two integration fixes and the forkcheck's diagnostics inside the boundary

- **Date:** 2026-12-15
- **Status:** proposed (the user, 12-15: the merge comes before any v2 fork work, and the fork's `master` is not pushed until the user has seen the read; the pin moves on the user's acceptance)
- **Design-doc anchor:** §9 (fork discipline; engine upgrades as dataset boundaries); registry `O-074`

## Context

v2 is built in the fork: a new bridge beside the old one, and an undo of an action on upstream's `GameMemento` ([contracts](../design/v2-contracts.md); registry `O-095`, `O-096`). The user's order of work puts an upstream merge first, so that this fork work starts on a current engine and the milestone has one dataset boundary at its start.

Upstream `master` was at `d39bff03e9` (2026-12-15 UTC), 309 commits past the pin's base `2d8fef80a0`: 74 touch `forge-ai`, 59 `forge-game` and 17 `forge-core`, over 1,898 files. A trial merge predicted six conflicting files.

The first draft of this ADR went to two independent reviewers, who were given the fork and the draft and none of the session's conclusions ([GPT](../ops/gpt-merge-20261215-review-2026-12-15.md), [Neon](../ops/neon-merge-20261215-review-2026-12-15.md)). Both found the same two integration errors and one error in the smoke's method. This text is the draft after those were fixed and re-read; what each review changed is in its file.

## Decision

1. **A merge, as one commit after a tag** ([ADR-0110](ADR-0110-m12-upstream-merge-20260916.md)'s rule). Tag `pre-merge-20261215` = `a56adb3c27`. The merge commit is `7f4ab0967f` on the fork's `master`.
2. **The six conflicts were the predicted six.**
   - `ComputerUtilAbility.java`, `SacrificeEffect.java`: upstream's form taken whole. Upstream merged the fork's cast-payoff fix ([#12949](https://github.com/Card-Forge/forge/pull/12949)) and fixed the per-type sacrifice prompt in its own way. The fork's delta in both files is now zero.
   - `AiController.java`: both sides added methods at one place. The fork's count-budget helpers and upstream's `wastedCounter` are both kept.
   - `ComputerUtilMana.java`: upstream gave `groupSourcesByManaColor` a set of sources to leave out. The fork's per-scan memo of that grouping holds every source, so it is used only when the set is empty; a call that leaves sources out builds its own grouping.
   - `FlatMonteCarloPicker.java`: upstream's confirmation of a win found on the first sample, with the fork's `measured()` on its return. Under the count budget the hard deadline is unbounded, so the confirmation's loop is not bound by the clock.
   - `GameCopier.java`: upstream's loop over the players, its known top card, its phased-out battlefield and its hoisted `lenientMap`, with the fork's two counts of what a copy leaves out (a departed commander, a departed player's card).
3. **Two fixes follow upstream changes that merged without a conflict.** Both reviews found both.
   - *The copier asks the original game who has left* (`f509425b14`, `08a27b571b`). Upstream's [#13303](https://github.com/Card-Forge/forge/pull/13303) puts a departed player into the copy's player map, marked as having left. The fork's two checks asked whether an owner was in the map, so after the merge neither fired: a departed commander went uncounted, and a departed player's card in a survivor's command zone was copied where the pin left it out. A three-player test fails without the fix. No game of two players is touched.
   - *The census wrapper reveals a discard's cards before a served answer* (`1f0f61185f`). Upstream's [#12096](https://github.com/Card-Forge/forge/pull/12096) leaves the chooser out of a discard effect's own reveal and hands the cards to `chooseCardsToDiscardFrom`, whose AI controller reveals them inside its answer. The wrapper returns a served answer before that controller is reached. On the first merged jar the model's seat got no reveal on any of 18 served discards from another player's hand: no census row, and nothing in the AI's memory of revealed cards. The wrapper now reveals before the question, where the pin's engine did.
   - The wrapper was fitted to the callback's new signature by hand in the merge commit. Its census field `visibleToChooser` is now `revealed`; no Python reader names either. The wrapper's generator was not used, because it no longer reproduces the checked-in wrapper (`O-099`).
4. **Three crash guards are inside the boundary.** Each is one case of a charm that resolves on another mode after the stack has removed this mode's target as illegal; each mode now does nothing (CR 608.2b).
   - `e654441e91`, `CountersPutAllEffect`: upstream's [#13263](https://github.com/Card-Forge/forge/pull/13263) (12-09) renamed the placer of Shadrix Silverquill's third mode to `ThisTargetedPlayer`, and the effect read the first entry of an empty list. It crashed 6 of 500 forkcheck games.
   - `e63e874d8f`, `CountersPutEffect` and the hidden-zone `ChangeZoneEffect`: the same read of a missing player, found by both reviews by reading the code. No run has hit either. Mikey & Mona, Mutant Sitters has both modes; Obscura Confluence and Donnie & April have the second. None is a pool card, and two decks of the precon stores hold one. A test of each fails without its guard.
   - A crash fix changes games, so these land before the pin moves, as [ADR-0128](ADR-0128-m13-upstream-merge-20261118.md)'s did. All three are queued for upstream as one PR ([worklist](../design/upstream-worklist.md), Tier 0.14).
5. **The forkcheck's diagnostics ride as their own commits**, `0bc07d4b4f` and `57a63a6135`: two opt-in flags that add hidden state to the digest and carry the card sets of the AI's memory into the copy. With both off nothing of theirs runs.
6. **The boundary's forkcheck baseline is `run-20261215-mergefix-baseline`**, on the jar of `e654441e91`, heuristic seats, Monte Carlo off, the standing seed set 20260703+500. Every later tip here matches it on every game. `compare.py`'s default baseline moves to it when the pin moves.
7. **The pin moves to `08a27b571b` on the user's acceptance.** The jar that serves runs is `data/runs/merge-20261215/forge-merge-20261215-final.jar` (sha256 `1b68a0cbb1b01a77`). The fork's delta from upstream is 100 files. Until acceptance nothing is pushed and the state of record names `a56adb3c27`.
8. **The fork's tests pass on the tip:** 31 classes, 156 of 156, with three new ones (`CountersPutAllPlacerTest`, `ModeWithoutItsTargetTest`, and the departed-player case in `CopierStateTest`). No test had to move to the merged engine's behaviour. The logs are in `data/runs/merge-20261215/divergence-look/`.

## What the forkcheck read

Identity with the old jar was not expected. It was read for crashes, for the copier's fidelity, and for whether the new baseline reproduces.

| Run | Jar | Clean | Divergent | Outcome mismatch | Mainline crash | Rows identical to |
|---|---|---|---|---|---|---|
| `run-20261213-optid-a56adb3c27` (the pin) | `a56adb3c27` | 467 | 33 | 0 | 0 | — |
| `run-20261215-merge-baseline` | the merge (`7f4ab0967f`) | 455 | 36 | 2 | 6 | the pin: 5 of 500 |
| `run-20261215-merge-repeat` | the same jar | 455 | 36 | 2 | 6 | the pass above: 500 of 500 |
| `run-20261215-mergefix-baseline` | + the first guard (`e654441e91`) | 461 | 36 | 2 | 0 | the unfixed merge: 494 of 500 |
| `run-20261215-mergefix-repeat` | the same jar | 461 | 36 | 2 | 0 | the pass above: 500 of 500 |
| `run-20261215-mergediag-baseline` | + the diagnostics (`0bc07d4b4f`) | 461 | 36 | 2 | 0 | the fixed baseline: 500 of 500 |
| `run-20261215-mergerev-baseline` | + the two integration fixes (`57a63a6135`) | 461 | 36 | 2 | 0 | the fixed baseline: 500 of 500 |
| `run-20261215-mergefinal-baseline` | + the sibling guards (`08a27b571b`) | 461 | 36 | 2 | 0 | the fixed baseline: 500 of 500 |

A row is identical when its mainline hash is. From the fixed baseline on, the copies' hashes are identical on all 500 rows as well. One game of each merged pass ended before its planned fork turn (seed 20261168): it has no hash and is in no status column, so 499 games forked. Two more have an empty trace after the fork, and their hash is the hash of nothing.

- **The unfixed merge crashed 6 of 500 mainline games, all on the one bug.** The forkcheck's precon pair holds Shadrix Silverquill. A recording of thrown exceptions on seed 20260742 gave the trace, which holds no fork code. Stock `master` with only [#12180](https://github.com/Card-Forge/forge/pull/12180)'s log lines threw the same trace six times in 500 `sim` games of the same pair. Why the heuristic leaves that mode without a legal target was not traced.
- **With the guard no game crashes, and on these games the guard changes only the six.** The other 494 rows match the unfixed merge's. The six seeds each play clean alone on the fixed jar.
- **The merged jar reproduces.** Two passes on the same jar and seeds gave identical rows on all 500 games, for the unfixed jar and for the fixed one. No AI deadline fired in any pass, and the logs hold no exception from the game path.
- **The two integration fixes and the sibling guards change no heuristic game of this pair.** That is the expected read: the wrapper is not on a heuristic seat, the copier's fix needs a third player, and no game here reaches the guarded modes. The pass shows that the tips carry nothing else.
- **The copier's fidelity is not distinguishable from the pin's.** 38 of 499 forked games diverge or end differently (7.6%) against 33 of 500 on the pin (6.6%). The difference is 1.0pp with a standard error near 1.5pp, so a small change either way is not ruled out. The copy's winner differs from the mainline's in 6 games against 4 on the pin. The two rows labelled as outcome mismatches keep the winner and end on another turn.
- **Five of 500 rows match the pin's.** The heuristic's play has changed almost everywhere. On this pair the mean game is 17.0 turns against 18.9, and Abzan Armor wins 459 of 499 against 445 of 500.
- **The box changed between the pin's pass and these.** The kernel went to 7.3.9-1 on 12-15; the pin's pass of 12-13 ran on the one before. Every merged pass ran on the new kernel and they reproduce each other.

## What a look at the divergent copies read

The user asked whether another set of copier fixes was within reach at this boundary, as three were at the last one. None was found ([record](../design/m13-running-record.md), 12-15; registry `O-100`). The replays are kept in `data/runs/merge-20261215/divergence-look/`.

- **The classes are the last merge's.** By first differing play: 15 block declarations, 14 mana and land choices, 5 attacks and 4 singles, against 11, 12, 3 and 7 on the pin. Nine of the blocks are one play, a double block of the attacking commander: in eight the mainline makes it and the copy does not, and in one it is the reverse.
- **Nothing the hidden digest holds differs at the moment of the copy,** in any of the 38: the zones' walking order, commander damage and casts, and each battlefield card's sickness, turn in zone, commander flag, ability counts, attachments and AI creature value.
- **The card sets of the AI's memory are not the cause.** Carrying them into the copy's seats changed none of the 38 copies. The experiment did not carry the memory's unpaid costs, the controller's own fields, or the loop counts, so those are not ruled out.
- **The first measurable difference is the count of random draws** in 32 of the 38. Of 16 seeds read with draw sites, 13 drift first in the block AI's random-trade check, which the attack AI runs as a prediction and which draws from the game's stream. What makes it run a different number of times in a copy was not found.
- **Neon's review names two candidates this look did not test.** A copy is marked as a simulation, and the heuristic's loop guard allows an ability 5 activations a turn there against 40 in a real game (so on the pin as well). In seed 20260821 the copy keeps a planeswalker's until-your-next-turn effect in the command zone after the mainline has ended it, which reads as a duration's end not being copied. Both are added to `O-100`.

## What the served smoke read

200 games of `big-run/iter-405` against the heuristic on each jar, with the same pairs and seeds (24 workers, seed base 20261215, the served table passed to both). They were read for crashes and for the model seat's callbacks per game, old jar against new (`scripts/merge_smoke_census.py`). The win rates are not a read.

**The first smoke compared the wrong thing, and was run again.** The harness runs a worker in the fork checkout's `forge-gui` directory, where Forge reads its card scripts, AI profiles and strings. The first smoke's pin arm (`m1215smokepin`) therefore ran the pin's jar on the merged checkout's scripts; it logged 22 missing-string errors and showed the merged engine's ability keys. Both reviews found this. The arms read below are `m1215revpin`, the pin's jar with `FORGE_DIR` on a worktree at the pin, and `m1215finalnew`, the final jar in the merged checkout. The first smoke's runs are kept as they are. A run of the pin's jar from `../forge` reads the merged scripts for as long as the checkout is ahead of the pin (`O-101`).

- **No game crashed on either jar.** The pin's arm finished 199 games won and 1 drawn at the turn cap, the final jar's 198 and 2. No worker logged an exception from a game, a missing string or an AI deadline, and neither server logged a fallback. The workers vetoed 159 picked options on the pin's jar and 153 on the final one, nearly all with the reason `no_shape_fit`.
- **Every served surface is reached and answered at a like rate.** Per game, pin against final: the priority window is answered 285.2 times against 287.6, attacks 4.90 against 4.95, blocks 1.30 against 1.19, a trigger's confirmation 1.26 against 1.24 and its targets 1.84 against 1.88, the zone-change choice 4.24 against 4.21, the two orders 1.26 against 1.37 and 1.78 against 2.08, the keep 1.19 on both and the tuck 0.19 on both. The mode choice moved most: 0.94 asks against 1.26, and 0.74 answers against 1.08.
- **A served discard is preceded by its reveal again.** On the final jar each of the 26 asks to choose from another player's hand has a reveal before it and none after; the pin's arm has 19 of 19. The first merged jar had 0 of 25.
- **`chooseCardsToDiscardFrom` is asked half again as often:** 0.69 times a game against 0.45, and by a like margin in each of the three merged arms played. One deck pair holds much of the rise (the GPT review). It was not traced.
- **One long turn accounts for the one large move.** `chooseManaFromPool` is asked 8.8 times a game against 2.0, and 98% of the final jar's calls are one game, a lands deck's 26-turn win, which the pin's jar plays in 22 turns without that turn. Outside that game the two arms ask alike.

## What else the boundary changes

- **Eight of the pool's 5,149 ability keys changed, across six cards** (`data/runs/merge-20261215/abilities-0bc07d4b4f.jsonl` against the pool's dump; 162 keys at the last merge). The cards are Barrowgoyf, Bumi, Unleashed, Kozilek's Command, Nihil Spellbomb, Synthesizer Labship and Will of the Jeskai. None of the eight is in the served table `abil-cf2ca6ba-m13-qwen3`. Upstream changed 212 card scripts, 15 of them pool cards.
- **In play, the served table misses about as much as it did.** On the pin's arm 1.69% of 794,480 key mentions are outside it, and on the final jar's 3.80% of 961,095. One key is the difference: a land-untap trigger on the stack, which the table lacked on the pin as well, is 22,710 of the final arm's 36,543 misses, 15,557 of them in the one long game. Without that key the arms miss 1.57% and 1.47%. 179 keys the final arm misses were not seen on the pin's arm (0.29% of its mentions); they and the eight pool keys are what the table's extension is for.
- **The precon table needs its own dump.** 70 of the 212 changed scripts are hosts in `abil-precon-m13-qwen3`, the table the precon reads serve with. Its keys on the merged jar were not dumped here.
- **Upstream now holds two of the fork's fixes.** #12949 (Tier 0.11 of the worklist, merged 11-18) is in the merged base, and upstream fixed the sacrifice prompt itself, which the fork never filed.
- **Upstream now implements Duel Commander** ([#12090](https://github.com/Card-Forge/forge/pull/12090)), which [ADR-0018](ADR-0018-ruleset-scope-clarification.md) recorded as absent from the engine. The harness still registers its players for the 40-life Commander game, and nothing here changes the ruleset (`O-103`).
- **The mulligan's keep question is passed a different count.** Upstream passes the cards still to be put on the bottom if the hand is kept, which is 0 under the London mulligan, where it passed the count to tuck. The served keep ignores the argument and the tuck callback is unchanged; no Python reader uses the census field.
- **Flat Monte Carlo changed in several ways.** It confirms a win found on the first sample with more samples, it simulates the opponent's responses under a new setting that is on by default (`FLAT_MC_OPPONENT_RESPONSES`), and its pruning and lookahead constants moved. Only Flat Monte Carlo reads the setting, so a game without it is not touched. No Monte Carlo figure of an earlier jar compares with one on this pin, as before ([ADR-0138](ADR-0138-m13-rollout-seat-isolation-pin.md)). Upstream's attack mode drops the attack of a confirmed win, on the pin as well; the mode is off in every profile (worklist).

## What was not checked

- **Lookahead.** No run here used `-search`, so `AnvilRun`'s save and restore of the random stream and the search's option identity are unread on this pin.
- **Monte Carlo.** No run here switched it on.
- **A game of three or more players,** beyond the copier's one unit test.
- **The reveal before a served answer on four other callbacks.** `chooseSingleEntityForEffect`, `chooseEntitiesForEffect` and the two zone-change choices also take cards to reveal, and the wrapper returns a served answer before the AI controller reveals them. This is the pin's behaviour too and is left as it is (`O-102`).
- **Upstream heuristics that plan across callbacks.** A combo's mode and its target are planned together, and the bonus mana of an enchanted land is chosen for the shard being paid; a served answer or a directed payment passes neither context. Neither was exercised: this recipe's payments are the engine's own (`O-104`).

## Consequences

- **The merge is a dataset boundary.** Every figure read on `a56adb3c27` or earlier is the old era's. Nothing is compared across the merge until the references are re-read.
- **Before v2's fork work, in this order:** the user's acceptance and the push of `master` with the tag; the pin's rows in [state.yaml](../data/state.yaml) and [fork-lineage.md](../design/fork-lineage.md); the served table extended with the eight pool keys and the in-play keys new to the merged engine, and the pool dump re-pinned; the precon table's dump and extension; the references re-read on the new pin (`big-run/iter-405` and `m13-nosearch/avg-169-173`, plain and on precons; the user, 12-15).
- **No bar is set here on the re-reads.** ADR-0128's era bridge had one. v2 compares nothing with an old-era figure, so the re-reads are taken as the new era's reference figures unless the user sets a bar.
- **The checkpoint rows of the state table do not move until those re-reads close.** A lookahead figure starts again on this pin, as it did on the last one.
- **Routed by name:**
  - *The crash guards' upstream PR* is Tier 0.14 of the [worklist](../design/upstream-worklist.md), first in the engine slot after #12180. The worklist also takes Flat Monte Carlo's dropped attack.
  - *The census wrapper's generator* is `O-099`: v2's controller either regenerates from a generator that holds the surfaces or retires it. Its note takes the census's two kinds of row, which share a name and no decision id.
  - *The copies' divergence* is `O-100`: a field-by-field comparison of a mainline and its copy, taken together with the undo's proof (`O-095`).
  - *A guard against a jar on another commit's scripts* is `O-101`.
  - *The reveal before any served answer* is `O-102`, for v2's bridge.
  - *Duel Commander in the engine* is `O-103`.
  - *Heuristic context a served answer bypasses* is `O-104`.
  - *The saved games of `O-090`* are replayed on the merged jar, as that item's routing says.
  - *A served smoke with lookahead* was not run. The first lookahead read on this pin is its smoke.
- **The playable fork is untouched.** Its own merge of upstream is the playable worklist's.
