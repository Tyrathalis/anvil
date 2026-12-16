# The undo measurement in the forkcheck (2026-12-16)

**The memento puts back everything it walks, and play changes state that it does not walk.** A mark and a restore with nothing in between left no difference outside the view layer at any of 187,174 priority asks of 500 games, and the undo manager refused 1,339 of those marks for want of heap. A played step that was rolled back left no difference in what the memento walks at any of 37,507 steps. It left a difference beyond the walk at 20,471 of them (54.58%): `Combat`'s tables, each zone's record of the cards added this turn, and abilities reached only through such containers. A step played again from the restored state reached another state in 905 of 37,386 replays (2.42%), and 867 of the 905 began in a combat phase. For `O-100`, the copy differs from its mainline in 39 fields in every one of 499 games, and no field separates the 38 games whose copy plays differently. The measurement also found that a `GameCopier` copy shares its cards' hidden-keyword lists with the game it was copied from, and a copy's play through an untap step changed the mainline in 11 of 500 games.

This file reports a measurement for the registry items `O-095` and `O-100`. It builds no undo and proposes no design. The prior reading is [undo-prior-work-2026-12-15.md](undo-prior-work-2026-12-15.md).

## What was built and run

The diagnostic is on the fork branch `undo-measure`, in the worktree `../forge-undo`, five commits on the fork pin `08a27b571b`. Nothing is pushed. It is one new class, `ForkUndoMeasure`, and hooks in `ForkFidelityCheck`, all behind system properties that are off by default.

| Commit | What it adds |
|---|---|
| `b0a28b9c2f` | The three measurements: `-Dforkcheck.undo=on`, `-Dforkcheck.undo.real=N` and `-Dforkcheck.copydiff=on`. |
| `2ee662cd82` | The copy comparison pairs the objects that are in their games first and marks the rest. |
| `af9e3c33ac` | Three switches that separate what a copy's play leaves in the mainline. |
| `7da170e53e` | A fourth switch, the copy made without the stack. |
| `a7a5f766a4` | Two more: the mainline snapshotted around each copy, and the copy's hidden-keyword lists made its own. This is the tip. |

The fork's 31 anvil test classes passed on each of the five, 156 tests each time, run as the merge's chain ran them. Each commit's jar was then proved inert with every flag off: the standing 500 seeds, compared with [the pin's baseline](../decisions/ADR-0142-upstream-merge-20261215.md) `data/forkcheck/run-20261215-mergefix-baseline`.

| Run | Jar's commit | What it ran | Result | Return code |
|---|---|---|---|---|
| `undo-proof-20261216` | `b0a28b9c2f` | Flags off, 500 seeds | 500 of 500 mainline hashes, 500 of 500 copy hashes and 500 of 500 statuses identical | 0 |
| `undo-measure-20261216` | `b0a28b9c2f` | The rolled-back step, the first copy comparison and the no-op restore, 500 seeds each | Sections 1 to 3 | 0 |
| `undo-copydiff-20261216` | `2ee662cd82` | Flags off, and the copy comparison of record, 500 seeds each | 500 of 500 on all three counts; section 4 | 0 |
| `undo-diag-20261216` | `af9e3c33ac` | Flags off on 500 seeds, and three switches on four seeds | 500 of 500 on all three counts; superseded by the tip's run | 0 |
| `undo-freshrng-20261216` | `b0a28b9c2f` | `-freshrng`, 500 seeds | Sections 4 and 5 | 0 |
| `undo-tip-proof-20261216` | `7da170e53e` | Flags off, 500 seeds | 500 of 500 on all three counts | 0 |
| `undo-tip-variants-20261216` | `7da170e53e` | Five switches on the 11 seeds of section 5 | Section 5 | 0 |
| `undo-leak-20261216` | `a7a5f766a4` | Flags off on 500 seeds, four more replays of the 11 seeds, and the mainline snapshotted around every copy of 500 games | 500 of 500 on all three counts; section 5 | 0 |

The undo measurements ran on the first commit's jar. The later commits add switches and the copy comparison's pairing, and each was proved inert with its switches off.

Every run's working directory was `../forge/forge-gui`, the checkout at the pin, and not the jar's own worktree. The reason is the first surprise below.

## What a moment is, and what is compared

**The moments are the mainline's priority asks.** The measurement subscribes to `GameEventPlayerPriority`, which `PhaseHandler` fires each time a player receives priority, after state-based actions and before the controller is asked. Asks inside an action are not moments: targets, costs, modes, attackers, blockers and the choices of a resolving effect. Mulligans come before the first moment.

**The comparison is a second reflective snapshot, independent of the memento's.** It walks from the `Game` by the memento's own rule, so its first part is exactly what the memento walks. It reads every instance field of every object there, final fields included, and the contents of every collection, map, multimap, table and array. It then goes on into what the memento treats as a value and neither saves nor walks. Those are immutable and unmodifiable containers, JDK and Guava nested-class containers, and what a Guava memoizing supplier has made. A difference there is called "beyond the walk" below.

Two snapshots are compared by identity for objects and by equality for strings, numbers and enums. A cache that was rebuilt with equal new objects therefore counts as a difference. A difference in a class of `forge.trackable`, or in a view class, is counted apart as the view layer.

Beside the snapshot, the forkcheck's hidden digest is compared as text. It covers the turn, phase and active player. For each player it covers life, poison, counters, mana, lands played, hand limit, commander damage and commander casts. It covers every zone's cards, in order where the zone is ordered. For each battlefield card it covers the tapped state, damage, counters, power and toughness, attachment, sickness, turn in zone, the counts of keywords, abilities, triggers, replacement effects and static abilities, and the AI's creature value. The count of random draws is read around every mark and every restore.

## 1. A mark and a restore with nothing in between

**The moments are all 187,174 priority asks of the 500 mainlines, a median of 340 a game.** At each one the bare memento is captured and restored, and then the undo manager marks and rolls back, with a snapshot before, between and after.

| With nothing in between | Moments |
|---|---:|
| `GameMemento.capture` and `restore`: any difference, the view layer included | 0 of 187,174 |
| `markForRollback` refused the mark | 1,339 of 187,174 (0.72%) |
| `markForRollback` and `rollbackTo`: a difference outside the view layer | 0 of 185,835 |
| The same: a difference beyond the memento's walk | 0 of 185,835 |
| The same: a difference in the view layer | 185,835 of 185,835 |
| The same: a difference in the hidden digest | 0 of 185,835 |
| The same: a rollback that reported a problem | 0 of 185,835 |
| A draw from the random stream inside a mark or a restore | 0 of 187,174 |

**The pass did not change the games.** Its mainline hashes match the baseline's in 500 of 500 games, its copy hashes in 500 and its statuses in 500. A mark and a restore in the mainline at every priority ask are therefore invisible to the play that follows, on these seeds.

**The view layer's difference is the manager's own.** The bare memento leaves the views as they were. `rollbackTo` then calls `refreshViews`, which builds the property collections of every view again at every moment and a new `CombatView` at 65,095 of them. Whether the rebuilt views show the same contents was not compared. The eight names are these.

| Name | Moments | Occurrences | Games |
|---|---:|---:|---:|
| `content TrackableObject.props<EnumMap>` | 185,835 | 557,505 | 500 |
| `gone TrackableObject.props[]<HashMap>` | 185,835 | 371,670 | 500 |
| `gone TrackableObject.props[]<TrackableCollection>` | 185,835 | 5,749,385 | 500 |
| `new TrackableObject.props[]<HashMap>` | 185,835 | 371,670 | 500 |
| `new TrackableObject.props[]<TrackableCollection>` | 185,835 | 5,760,885 | 500 |
| `content Tracker.objLookups<HashBasedTable>` | 65,095 | 65,095 | 500 |
| `new TrackableObject.props[]<CombatView>` | 65,095 | 65,095 | 500 |
| `new Tracker.objLookups[]<TrackableObjectType>` | 500 | 500 | 500 |

**The manager refused 1,339 marks, in 415 of 500 games, and each refusal is a moment with no undo.** `markForRollback` returns null when its heap check finds less free heap than its estimate of a capture. The check reads the heap as it stands, with garbage not yet collected, and these JVMs had the forkcheck's 2 GB. A refused mark took a median of 0.04 ms. At the manager's mark the measurement itself holds two snapshots and a bare memento of the same game, so the heap is fuller than play alone makes it, and the rate is this run's and not a rate of play. The rolled-back-step pass had no refusal in 37,507 marks.

## 2. A played step that is rolled back

**The step was played in a copy of the game, because playing it in the mainline would change the mainline.** At every fifth priority ask the mainline is copied by `GameCopier` with its stack, which is the copier the forkcheck uses. The copier gives priority to the active player and copies only the spells on the stack. In the copy a step of one, two or three priority asks is marked with `UndoManager.markForRollback`, played by the heuristic, and rolled back with `rollbackTo`. The three lengths take turns. The mainline's random stream is saved before the copy and put back after it. Section 5 shows that this still changed 11 of the 500 mainlines.

The pass made 37,507 copies in 500 games, at 187,091 priority asks. No copy crashed, no mark was refused, no rollback reported a problem, and no rollback drew from the random stream.

| After the rollback | Steps of 37,507 |
|---|---:|
| A difference in what the memento walks, outside the view layer | 0 |
| A difference in the hidden digest | 0 |
| A difference in the view layer | 37,507 |
| A difference beyond the memento's walk | 20,471 (54.58%) |
| A memoizing supplier that made its empty container, counted apart from the row above | 37,191 (99.16%) |

**What is not put back is in three places.** Each is a field whose value the memento classes as a leaf. Appendix A lists all 36 names with their counts.

- **Multimaps built by Guava's `MultimapBuilder`.** `Zone.cardsAddedThisTurn` kept a card the step added at 8,751 steps (23.33%), in all 500 games. `Zone.cardsAddedLastTurn` did at 56. `KeywordCollection.map` held a new `Hexproof` keyword object at 1,550 steps (4.13%), in 61 games.
- **What a memoizing supplier holds.** All of `Combat`'s tables are behind one: `attackedByBands` differed at 1,623 steps (4.33%), `lkiCache` at 1,925, `blockedBands` at 518, and the two damage-assignment orders at 320 each.
- **Objects reached only through those containers.** A spell ability beyond the walk kept a changed `activatingPlayer` at 13,254 steps (35.34%), in 257 games, and changed targets at 870. The measurement names the field and not the path that reaches the object.

The comparison is sensitive inside the walk as well: the view layer's differences, at every step, are inside it and are found by the same code.

**A step played again does not always reach the same state.** After the rollback the measurement put back the random stream and the AI's card memory, let the same step play again, and compared the hidden digest, with its count of random draws, with the one the first play reached.

| Step, by what happened in it | Steps | Replays | Replays that differ |
|---|---:|---:|---:|
| Attackers declared | 2,490 | 2,490 | 364 (14.62%) |
| Blockers declared | 1,024 | 1,024 | 248 (24.22%) |
| A spell cast, neither of the rows above | 4,085 | 4,085 | 25 (0.61%) |
| A land played, none of the rows above | 1,403 | 1,403 | 8 (0.57%) |
| A resolution, none of the rows above | 1,647 | 1,647 | 3 (0.18%) |
| A turn began, none of the rows above | 1,894 | 1,894 | 0 |
| A phase changed, none of the rows above | 13,243 | 13,122 | 208 (1.59%) |
| Priority passed and nothing else | 11,721 | 11,721 | 49 (0.42%) |
| All | 37,507 | 37,386 | 905 (2.42%) |

The 121 steps without a replay ended the game. Of the 905 replays that differ, 867 began at a mark in a combat phase. At 825 of the 905 a table of `Combat` differed beyond the walk after the rollback, and at 5 nothing did. The names column that this split reads is cut at 600 characters in 341 of the 37,507 rows, so 825 is a lower bound. The measurement does not show which unrestored state makes a replay differ. The static counters are not it on the games tested. In the 11 games of section 5, 960 of 994 replays reached the same digest with the counters put back before the replay, and 960 of 994 without.

The static id counters moved inside nearly every step: `SpellAbility.maxId` in 37,479 of 37,507 and `ReplacementEffect.maxId` in 36,261. `StaticAbility.maxId`, `Trigger.maxId`, `SpellAbilityStackInstance.maxId` and the view's `CombatView.nextId` moved in 12% to 23%. No rollback puts them back.

## 3. Random draws and times

**Neither a mark nor a restore draws from the random stream.** That holds at 187,174 no-op moments and 37,507 rollbacks. The step in between drew in 20,838 of 37,507 steps (55.56%), 278,734 draws in all. The stream is static state outside the memento, and the measurement saved it and put it back itself for the replays.

**A mark of the mainline takes a median of 16.6 ms and a restore 7.7 ms.** The times are wall time on the game thread, in five JVMs of 2 GB at nice 19 on the 16-core box. Other chains of this work ran beside the pass between 05:47 and 07:43, with one to three more JVMs and two Maven builds. The rows marked alone are the 171 games that began after they had ended.

| Call | Where | Moments | Median, ms | 99th percentile, ms |
|---|---|---:|---:|---:|
| `GameMemento.capture` | mainline, all 500 games | 187,174 | 16.6 | 211.2 |
| `GameMemento.capture` | mainline, the 171 games run alone | 64,285 | 14.1 | 232.1 |
| `GameMemento.restore` | mainline, all 500 games | 187,174 | 7.7 | 80.2 |
| `GameMemento.restore` | mainline, the 171 games run alone | 64,285 | 6.6 | 82.9 |
| `UndoManager.markForRollback` | mainline, all 500 games | 185,835 | 16.7 | 208.9 |
| `UndoManager.markForRollback` | mainline, the 171 games run alone | 63,796 | 14.3 | 240.2 |
| `UndoManager.rollbackTo` | mainline, all 500 games | 185,835 | 7.8 | 79.1 |
| `UndoManager.rollbackTo` | mainline, the 171 games run alone | 63,796 | 6.6 | 82.5 |
| `UndoManager.markForRollback` | a copy, six JVMs | 37,507 | 35.8 | 252.8 |
| `UndoManager.rollbackTo` | a copy, six JVMs | 37,507 | 14.8 | 98.0 |

**The time follows the size of the game.** A mark of the mainline holds a median of 66,985 objects and 429,539 at the 99th percentile, by the memento's own count. A capture costs a median of 244 ns an object and a restore 109 ns. 4,355 moments, in 18 games, held more than 300,000 objects, and the largest held 1,009,350. A mark of a copy holds a median of 110,535 objects and 473,050 at the 99th percentile, and its times are about twice the mainline's.

## 4. The copy against its mainline (`O-100`)

**The copy is never equal to its mainline, and nothing found at the copy separates the 38.** Where the forkcheck makes its copy, the two games are walked in parallel from the `Game`. Cards and players are paired through the copier's own maps. Other objects are paired by their place in the structure, and the members of a set or the keys of a map by a stable description: a card's id, an entity's id, an ability's class with its host's id and its parameters, a zone's type and owner, a counter's name. Where neither works the container is listed as not compared. The run is `undo-copydiff-20261216`: 499 games compared, one game of the 500 ending before its fork, and a median of 6,136 pairs of objects a game.

A card's equality in Forge is its id. A last-known-information copy, or an earlier object of a card that has changed zone, therefore answers the copier's reverse lookup like the card itself. The comparison pairs the copier's own pairs first and compares the card objects that are in neither game afterwards. The table counts names, and a name is a field with the kind of difference.

| Where the difference is | Names | In every game |
|---|---:|---:|
| On objects that are in their games | 158 | 39 |
| One object held by both games | 26 | 16 |
| Under a card object that is in neither game | 102 | 4 |
| In the view layer | 14 | 7 |

**The 39 that differ in every game are of five kinds.** Appendix B lists all 158 with their counts in clean and divergent games.

- **Fresh ids.** `SpellAbility.id`, `StaticAbility.id`, `Trigger.id`, `ReplacementEffect.id` and `Game.id` are new in the copy.
- **The simulation mark.** `Game.simulationCopy` is set in the copy. The heuristic's loop guard reads it, which is the first candidate of the registry's note.
- **History that is not carried.** The copy starts these empty, at zero or at another value. In `PhaseHandler` they are `nUpkeepsThisGame`, `nUpkeepsThisTurn`, `nMainsThisTurn` and `playerPreviousTurn`. In `Player` they are `numDrawnThisTurn`, `numDrawnLastTurn`, `numDrawnThisDrawStep`, `lastDrawnCard`, `lastTurnNr` and `numCardsInHandStartedThisTurnWith`. In `Zone` they are `cardsAddedThisTurn`, `cardsAddedLastTurn` and `enteredFromThisTurn`. The rest are the three `CardDamageHistory` lists of players since the last upkeep, `Card.drawnThisTurn`, `gameTimestamp` and `layerTimestamp` on some cards, `PlayerStatistics.turnsPlayed` and `AchievementTracker.landsPlayed`.
- **State the copy makes for itself.** `Player.startingLife` is 20 in the copy and 40 in the mainline, and the copy's players have `lifeGainedByTeamThisTurn` of 20 and `lifeGainedTimesThisTurn` of 1 where the mainline's have 0. `Card.turnInController` and `Card.crewedByThisTurn` are set in the copy and null in the mainline.
- **Caches and bookkeeping.** `CardState.replacementCacheRules`, `CardState.loyaltyRep`, `Card.imprintedCards`, `SpellAbility.activatingPlayer` and `SpellAbility.pipsToReduce` are null in the copy on some objects, `Card.collectible` is unset, and `Game.anvilPriorityGrants` is zero.

Beyond these, per-game counts are missing from the copy in most games: `Card.numberGameActivations` in 445, `Player.spellsCastThisGame` in 412, `Card.castFrom` and `Card.castSA` in 396, `MagicStack.lastTurnCast` in 316. `StaticEffects.staticEffects` iterates in another order in 252. The mainline's `Player.commanders` holds an earlier object of the commander than the one in play in 203 games, where the copy holds the one in play.

**Sixteen objects are one object in both games in every game.** They are the stateless effect singletons, `SpellAbility.payCosts`, and containers that a played copy could write: `SpellAbility.targetChosen`, `SpellAbility.replacingObjects`, `StaticAbility.ignoreEffectCards` and `ignoreEffectPlayers`, and the four changed-text maps of `CardTraitBase`. `Trigger.triggerRemembered` is shared in 43 games, and a list of `Card.hiddenExtrinsicKeywords` in 2. The comparison does not show whether any of them is written. Section 5 finds two that are.

**No name separates the divergent games.** The largest gap is `SpellAbility.undoable`, which differs in 8 of 38 divergent games and 59 of 461 clean ones. A game has a median of 24 names beyond the common ones when divergent and 23 when clean. The mainline's AI card memory is not empty at the fork in 27 of 38 divergent games and in 304 of 461 clean ones.

Six names occur in a divergent game and in no clean one, and they cover 4 of the 38.

| Seeds | Names found in no clean game | What the sample shows |
|---|---|---|
| 20260759, 20261070, 20261179 | `GameEntity.counters :keys`, `Card.exiledCards :order` | An entity has a counter in the mainline and none in the copy. A card's exiled cards are in another order. |
| 20261070 | `Card.mayPlay :keys`, `StaticEffects.staticEffects :keys` | A static ability's permission to play a card, and its static effect, are in the mainline and not in the copy. |
| 20260821 | `Phase.untilMap :keys`, `CardState.color :value` | An until-entry for player 1 is in the mainline and not in the copy, and a card is blue in the mainline and colourless in the copy. |

Seed 20260821 is the game of the registry note's second candidate, a duration's end that is not copied, and the comparison agrees with it. The other 34 divergent games have no difference at the copy that a clean game lacks.

**The mainline is not what changes.** The forkcheck plays its copy to the end before the mainline goes on. Under `-freshrng` the copy plays another game, and all 500 mainline hashes were still the baseline's (`undo-freshrng-20261216`). The difference in the 38 is in the copy. Section 5 names the shared containers through which a copy's play was seen to reach its mainline. The one that changed a mainline's play was empty at the two forks where it was shared.

## 5. What a copy's play leaves in the mainline

**A copy shares its cards' hidden-keyword lists with the game it was copied from, and a copy that plays through an untap step changed the mainline's later play in 11 of 500 games.** The rolled-back-step pass matched the baseline's mainline hash in 489 of 500 games and its copy hash in 498. The 11 are seeds 20260776, 20260788, 20260803, 20260872, 20260878, 20260884, 20260905, 20260918, 20260922, 20261071 and 20261101, all clean in the baseline. The change is deterministic: four of them gave the same changed hash in a fresh JVM at two heap sizes.

The 11 games were played again with one thing changed at a time (`undo-tip-variants-20261216` and `undo-leak-20261216`).

| What was changed | Mainline hash equal to the baseline's, of 11 | Equal to the measurement's changed hash, of 11 |
|---|---:|---:|
| The copy is made, ended and dropped, and nothing is played in it | 11 | 0 |
| The step is played in the copy, with no mark, rollback or second play | 0 | 11 |
| The full measurement, with the six static counters put back after each copy | 0 | 11 |
| The full measurement, on copies made without the stack | 0 | 10 |
| The step is played in a copy made without the stack, with no rollback | 0 | 10 |
| The full measurement, with the copy's hidden-keyword lists replaced by lists of its own | 11 | 0 |
| Play with no rollback, with the copy's lists replaced | 11 | 0 |

**Making a copy is harmless to the mainline's play, and playing in it is not.** The rollback is not the cause, since play alone gives the same changed hash in all 11. The static id counters are not the channel, since putting them back changes nothing. The copied stack is not the cause either: without it the mainline still changes in all 11, and in seed 20260872 it changes to a third hash.

**The channel is `Card.hiddenExtrinsicKeywords`.** With the mainline snapshotted before each copy and after the copy is dropped, one name appears under play and not without it: the contents of a list in that table, at 13 of 996 copies, in all 11 games. The code agrees with it. `Card.copyFrom` puts the original card's own lists into the copy's table. `Untap` then removes the keyword "This card doesn't untap during your next untap step." from such a list in place. A copy that reaches its untap step therefore takes the keyword from the mainline's card, and that card untaps a turn early. Giving the copy lists of its own, 598 lists over 1,014 copies, returned all 11 mainlines and all 11 copies to the baseline's hashes. The keyword is in 127 card scripts of the fork's checkout.

**Over all 500 games the same list accounts for every changed mainline, and one more shared container is written.** The pass of `undo-leak-20261216` played a step in 37,507 copies with no rollback and snapshotted the mainline around each. Its mainline hashes differ from the baseline's in the same 11 games. A hidden-keyword list of the mainline changed at 14 copies in 12 games: the 11, and seed 20261129, whose mainline hash did not change. The contents of a mainline `SpellAbility.replacingObjects` map changed at 10 copies in 10 other games, none of whose mainline hashes changed. Section 4 found that map shared between the two games in every game. This pass has no arm without play on those 10 games, so that play wrote the map is read from the sharing and is not shown.

| Name in the mainline, after a copy was made, played and dropped | Copies of 37,507 | Games of 500 | Of the 11 changed games |
|---|---:|---:|---:|
| `lazy Combat.damageMap` | 8,504 | 500 | 11 |
| `lazy Combat.attackersOrderedForDamageAssignment` | 8,388 | 500 | 11 |
| `lazy Combat.blockersOrderedForDamageAssignment` | 8,388 | 500 | 11 |
| `CardState.replacementCacheRules`, replaced | 1,550 | 77 | 1 |
| `CardState.staticCache`, replaced | 1,481 | 61 | 1 |
| `CardTraitBase.cardState` | 500 | 500 | 11 |
| `lazy SpellAbility.pipsToReduce` | 16 | 14 | 0 |
| `content Card.hiddenExtrinsicKeywords[]<ArrayList>` | 14 | 12 | 11 |
| `content SpellAbility.replacingObjects<EnumMap>` | 10 | 10 | 0 |

The first six names of the table also appear when the copy is made and nothing is played, so the copier makes them. In the 11 games with nothing played, it made the empty containers of three of `Combat`'s memoizing suppliers at 220 and 213 of 1,014 copies. At one copy a game it changed `CardTraitBase.cardState` on two traits. In 2 of the 11 games it replaced a card state's `replacementCacheRules` and `staticCache`. None of this changed a mainline's play, by the first row of the table of replays.

The forkcheck's own copy shares the same lists. At its fork a shared list was found in 2 of 499 games, seeds 20260878 and 20260918, and both lists were empty. That agrees with `-freshrng`, under which all 500 mainlines were unchanged. The two seeds are among the 11. In both, the copy's hash changed with the mainline's under the measurement, which is what a change before the fork gives.

This bears on the figures of section 2 in one way. In the 11 games the mainline after the first change is not the baseline's game, so about 2% of the pass's games are measured on a mainline that no other run plays. The 11 games hold 996 of the 37,507 steps and 34 of the 905 replays that differ. The no-op pass makes no copy.

## What was not compared

- **Static fields.** The id counters were read around each played step and were not part of any snapshot. Static collections and caches were not read at all.
- **The controllers and the AI.** `PlayerControllerAi` and everything behind it is outside both the memento and the snapshot. The AI's card memory was saved and put back for the replays and was never compared. The copy comparison counts its entries in the mainline and does not compare them with the copy's, which is empty.
- **The bridge.** These runs have heuristic seats and no bridge, so nothing of the bridge's state was exercised.
- **What both the memento and the snapshot treat as opaque.** `Match`, `GameRules`, `GameLog`, the event bus and the undo manager are skipped by the memento by name. `ManaCost`, `PaperCard`, the sorted snapshots of the static-ability and replacement caches (`FSnapshotTable$SortedSnap`), a stopwatch and a lock object are kept by reference and not looked into. Closures are kept by reference.
- **Moments that are not priority asks,** as the second section says.
- **What the views show.** A view object that was replaced is counted; whether the rebuilt views show the same contents was not compared.
- **The stack's abilities in a copy.** The copier copies spells only, so no rolled-back step began with a triggered or activated ability on the stack.
- **A real undo in the mainline.** Every played step was in a copy, whose mark holds about 1.7 times the objects of its mainline's.
- **In the copy comparison,** a field is named and its path is not. A set of objects without a stable description is not compared when it holds more than one member; the report lists these.

## Surprises

- **The trace hashes depend on the directory the JVM runs in.** The pin's own jar and this branch's jar each matched the baseline on 10 of 10 seeds from `../forge/forge-gui`, and each on the same 2 of 10 from the new worktree's `forge-gui`. `diff -rq` finds no difference between the two trees. The order in which the filesystem lists `res/cardsfolder` differs between them, which is a candidate and is not proved. A jar of another commit therefore cannot be compared with the standing baseline from a fresh worktree at its own commit, which is what `O-101`'s note recommends.
- **A copy's play reaches the mainline,** section 5. The two lines, in `Card.copyFrom` and in `Untap`, are upstream's. Any user of `GameCopier` whose copy plays through an untap step is exposed. The fork constructs one at seven places in `AnvilRun`, in `FlatMonteCarloPicker` through `GameSimulator.forRollout`, and in `GameStateEvaluator`. Whether those copies reach an untap step was not looked at.
- **A card's equality is its id,** so the copier's reverse lookup cannot tell a card from its last-known-information copy. The first copy comparison named a difference wherever one was met, and the second commit corrects it.
- **The copy is larger than its mainline.** At the fork the copy holds a median of 14,258 game objects and its mainline 8,120, and the copy is the larger in all 499 games. A mark of a copy holds a median of 110,535 objects by the memento's count, against 66,985 for the mainline. The cause was not looked for.
- **The undo manager can refuse a mark,** section 1. A caller that counts on the mark has no undo at that moment.

## Files

- Chain scripts: [undo_measure_chain.sh](../../scripts/undo_measure_chain.sh), [undo_measure_copydiff_chain.sh](../../scripts/undo_measure_copydiff_chain.sh), [undo_measure_diag_chain.sh](../../scripts/undo_measure_diag_chain.sh), [undo_measure_freshrng_chain.sh](../../scripts/undo_measure_freshrng_chain.sh), [undo_measure_tip_chain.sh](../../scripts/undo_measure_tip_chain.sh) and [undo_measure_leak_chain.sh](../../scripts/undo_measure_leak_chain.sh). The read of every figure here is [undo_measure_report.py](../../scripts/undo_measure_report.py).
- Jars, each beside its `.commit`, and the test logs: `data/runs/undo-measure/`. The undo measurements' jar is `forge-undo-measure.jar` and the tip's is `forge-undo-measure-leak.jar`. The report of the final figures is `final-report.txt` there.
- Forkcheck outputs are under `data/forkcheck/`. `run-20261216-undo-*` are the first proof and the three measurement passes. `run-20261216-undo2-*` are the copy comparison of record and its proof. The diagnostics are `run-20261216-undo3-*`, `run-20261216-undo4-freshrng`, `run-20261216-undo5-*` and `run-20261216-undo6-*`. A measurement pass holds `undo-moments.csv`, one row a measured moment, and `undo-opaque.txt`. A copy comparison holds `copydiff-samples.txt`, one sample of every name.
- Each launched run's log and report: `data/runs/undo-measure/<run>/`.

## Appendix A. What a rolled-back step leaves, by name

The run is the rolled-back-step pass of `undo-measure-20261216`: 37,507 steps in 500 games. A name is a field, or a container with the field that reaches it and its class. `content` is a container whose members changed, `new` and `gone` are a member or an object that came or went, and a name with `()` is what a memoizing supplier holds. No name was found in what the memento walks outside the view layer.

**Beyond the memento's walk** (36 names).

| Name | Steps | Share | Occurrences | Games |
|---|---:|---:|---:|---:|
| `SpellAbility.activatingPlayer` | 13,254 | 35.34% | 16,381 | 257 |
| `content Zone.cardsAddedThisTurn<CustomListMultimap>` | 8,751 | 23.33% | 10,435 | 500 |
| `new Zone.cardsAddedThisTurn[]<Card>` | 8,751 | 23.33% | 10,691 | 500 |
| `content Combat.lkiCache()<CardCollection>` | 1,925 | 5.13% | 1,925 | 492 |
| `content Combat.attackedByBands()<SynchronizedMultimap>` | 1,623 | 4.33% | 1,623 | 480 |
| `content KeywordCollection.map<CustomSetMultimap>` | 1,553 | 4.14% | 1,553 | 61 |
| `new KeywordCollection.map[]<Hexproof>` | 1,550 | 4.13% | 1,550 | 61 |
| `new Combat.lkiCache()[]<Card>` | 1,197 | 3.19% | 2,600 | 454 |
| `new Combat.attackedByBands()[]<AttackingBand>` | 877 | 2.34% | 2,089 | 420 |
| `SpellAbility.targetChosen` | 870 | 2.32% | 870 | 139 |
| `gone SpellAbility.targetChosen<TargetChoices>` | 870 | 2.32% | 870 | 139 |
| `new SpellAbility.targetChosen<TargetChoices>` | 870 | 2.32% | 870 | 139 |
| `content Combat.blockedBands()<SynchronizedMultimap>` | 518 | 1.38% | 518 | 274 |
| `content Combat.attackersOrderedForDamageAssignment<NonSerializableMemoizingSupplier>` | 320 | 0.85% | 320 | 222 |
| `content Combat.blockersOrderedForDamageAssignment<NonSerializableMemoizingSupplier>` | 320 | 0.85% | 320 | 222 |
| `new Combat.attackersOrderedForDamageAssignment()<HashMap>` | 320 | 0.85% | 320 | 222 |
| `new Combat.blockersOrderedForDamageAssignment()<HashMap>` | 320 | 0.85% | 320 | 222 |
| `content Combat.blockersOrderedForDamageAssignment()<HashMap>` | 210 | 0.56% | 210 | 145 |
| `gone Combat.blockersOrderedForDamageAssignment()[]<CardCollection>` | 210 | 0.56% | 254 | 145 |
| `content Combat.attackersOrderedForDamageAssignment()<HashMap>` | 198 | 0.53% | 198 | 136 |
| `gone Combat.attackersOrderedForDamageAssignment()[]<CardCollection>` | 198 | 0.53% | 257 | 136 |
| `content Combat.blockersOrderedForDamageAssignment()[]<CardCollection>` | 83 | 0.22% | 106 | 76 |
| `content Zone.cardsAddedLastTurn<CustomListMultimap>` | 56 | 0.15% | 56 | 45 |
| `new Zone.cardsAddedLastTurn[]<Card>` | 56 | 0.15% | 74 | 45 |
| `content Combat.attackersOrderedForDamageAssignment()[]<CardCollection>` | 55 | 0.15% | 59 | 53 |
| `content SpellAbility.payingMana<ArrayList>` | 49 | 0.13% | 49 | 38 |
| `content SpellAbility.paidAbilities<ArrayList>` | 45 | 0.12% | 45 | 35 |
| `new SpellAbility.payingMana[]<Mana>` | 45 | 0.12% | 47 | 35 |
| `gone Combat.attackedByBands()[]<AttackingBand>` | 39 | 0.10% | 39 | 33 |
| `content Combat.combatantsThatDealtFirstStrikeDamage<NonSerializableMemoizingSupplier>` | 32 | 0.09% | 32 | 25 |
| `new Combat.combatantsThatDealtFirstStrikeDamage()<CardCollection>` | 32 | 0.09% | 32 | 25 |
| `new Combat.attackedByBands()[]<Card>` | 11 | 0.03% | 11 | 11 |
| `gone Combat.attackedByBands()[]<Card>` | 8 | 0.02% | 8 | 8 |
| `AttackingBand.blocked` | 3 | 0.01% | 3 | 3 |
| `content SpellAbility.paidLists<TreeBasedTable>` | 1 | 0.00% | 1 | 1 |
| `new SpellAbility.paidLists[]<CardCollection>` | 1 | 0.00% | 2 | 1 |

**A memoizing supplier that made its empty container** (6 names). The memento keeps the supplier by reference, so the container stays after a rollback.

| Name | Steps | Share | Occurrences | Games |
|---|---:|---:|---:|---:|
| `lazy SpellAbility.pipsToReduce<NonSerializableMemoizingSupplier>` | 37,191 | 99.16% | 556,733 | 500 |
| `lazy SpellAbility.tappedForConvoke<NonSerializableMemoizingSupplier>` | 3,197 | 8.52% | 3,208 | 498 |
| `lazy Combat.combatantsThatDealtFirstStrikeDamage<NonSerializableMemoizingSupplier>` | 2,983 | 7.95% | 2,983 | 500 |
| `lazy Combat.blockersOrderedForDamageAssignment<NonSerializableMemoizingSupplier>` | 2,632 | 7.02% | 2,632 | 500 |
| `lazy Combat.attackersOrderedForDamageAssignment<NonSerializableMemoizingSupplier>` | 2,081 | 5.55% | 2,081 | 497 |
| `lazy Combat.damageMap<NonSerializableMemoizingSupplier>` | 875 | 2.33% | 875 | 403 |

**The view layer** (8 names). These are inside the memento's walk; the manager's rollback rebuilds the views after the restore.

| Name | Steps | Share | Occurrences | Games |
|---|---:|---:|---:|---:|
| `content TrackableObject.props<EnumMap>` | 37,507 | 100.00% | 112,521 | 500 |
| `gone TrackableObject.props[]<HashMap>` | 37,507 | 100.00% | 75,014 | 500 |
| `gone TrackableObject.props[]<TrackableCollection>` | 37,507 | 100.00% | 429,572 | 500 |
| `new TrackableObject.props[]<HashMap>` | 37,507 | 100.00% | 75,014 | 500 |
| `new TrackableObject.props[]<TrackableCollection>` | 37,507 | 100.00% | 1,162,717 | 500 |
| `content Tracker.objLookups<HashBasedTable>` | 13,074 | 34.86% | 13,074 | 500 |
| `new TrackableObject.props[]<CombatView>` | 13,074 | 34.86% | 13,074 | 500 |
| `new Tracker.objLookups[]<TrackableObjectType>` | 397 | 1.06% | 397 | 397 |

## Appendix B. The copy against its mainline, by name

The run is the copy comparison of `undo-copydiff-20261216`: 499 games, 461 clean and 38 divergent. A name is a field and the kind of difference. `:value`, `:null in copy`, `:null in main`, `:size`, `:order` and `:class` say what they are. `:keys` means that the members of a set or the keys of a map differ. `:identity` means that the two objects are not the copier's pair. `:alias` means one object held by both games. `:detached in main` means that the mainline refers to a card object that is not in its game. `{}` is a value of a map and `[]` a member of a list. Occurrences are summed over games.

**On objects that are in their games** (158 names).

| Name | Games of 499 | Occurrences | Divergent of 38 | Clean of 461 |
|---|---:|---:|---:|---:|
| `AchievementTracker.landsPlayed :value` | 499 | 997 | 38 | 461 |
| `Card.collectible :value` | 499 | 99,800 | 38 | 461 |
| `Card.crewedByThisTurn :null in main` | 499 | 4,276 | 38 | 461 |
| `Card.drawnThisTurn :value` | 499 | 1,088 | 38 | 461 |
| `Card.gameTimestamp :value` | 499 | 9,776 | 38 | 461 |
| `Card.imprintedCards :null in copy` | 499 | 13,492 | 38 | 461 |
| `Card.layerTimestamp :value` | 499 | 9,776 | 38 | 461 |
| `Card.turnInController :null in main` | 499 | 85,386 | 38 | 461 |
| `CardDamageHistory.NotAttackedSinceLastUpkeepOf :size` | 499 | 3,964 | 38 | 461 |
| `CardDamageHistory.NotBeenBlockedSinceLastUpkeepOf :size` | 499 | 4,233 | 38 | 461 |
| `CardDamageHistory.NotBlockedSinceLastUpkeepOf :size` | 499 | 4,234 | 38 | 461 |
| `CardState.loyaltyRep :null in copy` | 499 | 499 | 38 | 461 |
| `CardState.replacementCacheRules :null in copy` | 499 | 100,893 | 38 | 461 |
| `Game.anvilPriorityGrants :value` | 499 | 499 | 38 | 461 |
| `Game.id :value` | 499 | 499 | 38 | 461 |
| `Game.simulationCopy :value` | 499 | 499 | 38 | 461 |
| `PhaseHandler.nMainsThisTurn :value` | 499 | 499 | 38 | 461 |
| `PhaseHandler.nUpkeepsThisGame :value` | 499 | 499 | 38 | 461 |
| `PhaseHandler.nUpkeepsThisTurn :value` | 499 | 499 | 38 | 461 |
| `PhaseHandler.playerPreviousTurn :null in copy` | 499 | 499 | 38 | 461 |
| `Player.lastDrawnCard :null in copy` | 499 | 998 | 38 | 461 |
| `Player.lastTurnNr :value` | 499 | 998 | 38 | 461 |
| `Player.lifeGainedByTeamThisTurn :value` | 499 | 979 | 38 | 461 |
| `Player.lifeGainedTimesThisTurn :value` | 499 | 968 | 38 | 461 |
| `Player.numCardsInHandStartedThisTurnWith :value` | 499 | 998 | 38 | 461 |
| `Player.numDrawnLastTurn :value` | 499 | 507 | 38 | 461 |
| `Player.numDrawnThisDrawStep :value` | 499 | 499 | 38 | 461 |
| `Player.numDrawnThisTurn :value` | 499 | 499 | 38 | 461 |
| `Player.startingLife :value` | 499 | 998 | 38 | 461 |
| `PlayerStatistics.turnsPlayed :value` | 499 | 998 | 38 | 461 |
| `ReplacementEffect.id :value` | 499 | 16,467 | 38 | 461 |
| `SpellAbility.activatingPlayer :null in copy` | 499 | 59,724 | 38 | 461 |
| `SpellAbility.id :value` | 499 | 259,035 | 38 | 461 |
| `SpellAbility.pipsToReduce() :null in copy` | 499 | 7,296 | 38 | 461 |
| `StaticAbility.id :value` | 499 | 31,022 | 38 | 461 |
| `Trigger.id :value` | 499 | 38,922 | 38 | 461 |
| `Zone.cardsAddedLastTurn :keys` | 499 | 1,468 | 38 | 461 |
| `Zone.cardsAddedThisTurn :keys` | 499 | 509 | 38 | 461 |
| `Zone.enteredFromThisTurn :keys` | 499 | 509 | 38 | 461 |
| `Player.landsPlayedMyLastTurn :value` | 489 | 874 | 38 | 451 |
| `Card.startedTheTurnUntapped :value` | 475 | 1,645 | 33 | 442 |
| `SpellAbility.replacingObjects :keys` | 451 | 1,054 | 34 | 417 |
| `Card.numberGameActivations :keys` | 445 | 2,891 | 32 | 413 |
| `Card.newPTCharacterDefining{} :keys` | 428 | 428 | 33 | 395 |
| `AbilityManaPart.lastManaProduced :keys` | 412 | 2,442 | 30 | 382 |
| `AchievementTracker.maxStormCount :value` | 412 | 704 | 29 | 383 |
| `AchievementTracker.spellsCast :value` | 412 | 704 | 29 | 383 |
| `Player.spellsCastThisGame :value` | 412 | 704 | 29 | 383 |
| `Player.spellsCastSinceBeginningOfLastTurn :keys` | 402 | 718 | 28 | 374 |
| `Card.castFrom :null in copy` | 396 | 1,224 | 27 | 369 |
| `Card.castSA :null in copy` | 396 | 1,224 | 27 | 369 |
| `Card.exiledCards :null in copy` | 396 | 1,219 | 27 | 369 |
| `PhaseHandler.skipDamageSteps :value` | 392 | 392 | 30 | 362 |
| `Player.numPowerSurgeLands :value` | 346 | 432 | 23 | 323 |
| `MagicStack.lastTurnCast :keys` | 316 | 316 | 20 | 296 |
| `AchievementTracker.mulliganTo :value` | 292 | 336 | 20 | 272 |
| `PlayerStatistics.openingHandSize :value` | 292 | 336 | 20 | 272 |
| `PlayerStatistics.timesMulliganed :value` | 292 | 336 | 20 | 272 |
| `StaticEffects.staticEffects :iteration order` | 252 | 252 | 13 | 239 |
| `Player.descended :value` | 211 | 264 | 17 | 194 |
| `Card.controller :null in main` | 206 | 365 | 16 | 190 |
| `Card.canMoveToCommandZone :value` | 203 | 276 | 13 | 190 |
| `Player.commanders[] :detached in main` | 203 | 276 | 13 | 190 |
| `SpellAbility.xManaCostPaid :null in copy` | 183 | 209 | 15 | 168 |
| `CardDamageHistory.hasdealtDamagetoAny :keys` | 175 | 325 | 12 | 163 |
| `CardDamageHistory.NotAttackedSinceLastUpkeepOf :keys` | 172 | 312 | 10 | 162 |
| `CardDamageHistory.attacksThisGame :value` | 172 | 304 | 10 | 162 |
| `CardDamageHistory.damagedThisGame :keys` | 172 | 321 | 12 | 160 |
| `SpellAbility.targetChosen :keys` | 172 | 247 | 10 | 162 |
| `Player.attackedPlayersLastTurn :keys` | 168 | 189 | 10 | 158 |
| `CardDamageHistory.creatureAttackedLastTurnOf :keys` | 165 | 279 | 10 | 155 |
| `SpellAbility.payingMana :size` | 127 | 152 | 7 | 120 |
| `CardType.calculatedType :null in copy` | 115 | 829 | 4 | 111 |
| `StaticEffect.timestamp :value` | 109 | 114 | 8 | 101 |
| `Player.beenDealtCombatDamageSinceLastTurn :value` | 102 | 102 | 7 | 95 |
| `GameEntity.damageReceivedLastTurn :keys` | 101 | 111 | 10 | 91 |
| `Card.newPTCharacterDefining :keys` | 71 | 71 | 5 | 66 |
| `SpellAbility.undoable :value` | 67 | 74 | 8 | 59 |
| `SpellAbility.tappedForConvoke() :null in copy` | 56 | 61 | 4 | 52 |
| `CardState.imageKey :value` | 54 | 56 | 5 | 49 |
| `Card.exiledSA :null in copy` | 47 | 54 | 6 | 41 |
| `Card.storedKeywords :keys` | 44 | 68 | 1 | 43 |
| `Card.discarded :value` | 43 | 62 | 2 | 41 |
| `Card.effectSource :null in main` | 43 | 44 | 4 | 39 |
| `Card.effectSourceAbility :null in copy` | 43 | 44 | 4 | 39 |
| `CardState.rarity :value` | 43 | 44 | 4 | 39 |
| `CardState.sVars :keys` | 43 | 44 | 4 | 39 |
| `CardState.setCode :value` | 43 | 44 | 4 | 39 |
| `CardState.view :identity` | 43 | 87 | 3 | 40 |
| `Card.changedCardKeywords{} :keys` | 42 | 67 | 1 | 41 |
| `Card.mayLook :keys` | 42 | 43 | 3 | 39 |
| `CardTraitBase.sVars{} :value` | 42 | 69 | 4 | 38 |
| `SpellAbility.triggerObj :class` | 42 | 43 | 3 | 39 |
| `StaticAbilitiesCache.keywords :identity` | 42 | 43 | 3 | 39 |
| `TriggerReplacementBase.overridingAbility :identity` | 42 | 43 | 3 | 39 |
| `Player.notes :keys` | 41 | 50 | 3 | 38 |
| `SpellAbility.chosenList :null in copy` | 33 | 35 | 3 | 30 |
| `SpellAbility.subAbility :null in copy` | 33 | 35 | 3 | 30 |
| `AbilityManaPart.lastExpressChoice :value` | 30 | 31 | 4 | 26 |
| `Player.commanderCast{key} :detached in main` | 29 | 32 | 4 | 25 |
| `CardDamageHistory.NotBeenBlockedSinceLastUpkeepOf :keys` | 28 | 43 | 2 | 26 |
| `Card.numberAbilityResolved :keys` | 26 | 32 | 3 | 23 |
| `CardDamageHistory.NotBlockedSinceLastUpkeepOf :keys` | 26 | 42 | 1 | 25 |
| `SpellAbility.paidAbilities :keys` | 26 | 27 | 1 | 25 |
| `Card.paperCard :null in copy` | 25 | 51 | 0 | 25 |
| `Card.tokenSpawningAbility :null in copy` | 25 | 51 | 0 | 25 |
| `CardTraitBase.changedTextColors :class` | 25 | 64 | 1 | 24 |
| `CardTraitBase.changedTextTypes :class` | 25 | 64 | 1 | 24 |
| `Card.numberTurnActivations :keys` | 24 | 30 | 3 | 21 |
| `MagicStack.maxDistinctSources :value` | 24 | 24 | 3 | 21 |
| `Card.boostPT{} :keys` | 23 | 23 | 2 | 21 |
| `KeywordInstance.st :identity` | 19 | 33 | 0 | 19 |
| `CardTraitBase.cardState :identity` | 18 | 28 | 0 | 18 |
| `SpellAbility.paidLists :keys` | 18 | 18 | 1 | 17 |
| `Card.exiledWith :detached in main` | 13 | 13 | 0 | 13 |
| `SpellAbility.description :value` | 13 | 20 | 0 | 13 |
| `SpellAbility.originalDescription :value` | 13 | 20 | 0 | 13 |
| `Card.changedCardTraits{} :keys` | 12 | 12 | 1 | 11 |
| `Card.exiledCards :null in main` | 12 | 12 | 0 | 12 |
| `CardState.staticAbilities :keys` | 12 | 12 | 1 | 11 |
| `CardState.staticAbilitiesVersion :value` | 12 | 12 | 1 | 11 |
| `KeywordInstance.staticAbilities[] :identity` | 12 | 12 | 1 | 11 |
| `Player.changedKeywords{} :keys` | 12 | 12 | 1 | 11 |
| `StaticAbilitiesCache.ownVersion :value` | 12 | 12 | 1 | 11 |
| `CardTraitBase.hostCard :detached in main` | 11 | 21 | 0 | 11 |
| `GameEntity.damageReceivedLastTurn :size` | 11 | 11 | 0 | 11 |
| `CardState.abilities[] :identity` | 10 | 10 | 0 | 10 |
| `Card.sickness :value` | 9 | 9 | 1 | 8 |
| `Card.exiledSA :class` | 8 | 17 | 1 | 7 |
| `SpellAbility.lastStateBattlefield :null in copy` | 8 | 8 | 0 | 8 |
| `SpellAbility.lastStateGraveyard :null in copy` | 8 | 8 | 0 | 8 |
| `SpellAbility.replacementEffect :null in copy` | 8 | 8 | 0 | 8 |
| `Card.markedColor :null in copy` | 7 | 7 | 1 | 6 |
| `Cost.costParts :size` | 7 | 7 | 1 | 6 |
| `Game.lastStateGraveyard :keys` | 7 | 7 | 0 | 7 |
| `SpellAbility.paidLifeAmount :value` | 6 | 6 | 0 | 6 |
| `Card.tappedThisTurn :value` | 5 | 11 | 0 | 5 |
| `CardTraitBase.sVars :keys` | 5 | 5 | 1 | 4 |
| `MagicStack.thisTurnActivated :keys` | 5 | 5 | 0 | 5 |
| `Player.sacrificedThisTurn :keys` | 5 | 5 | 0 | 5 |
| `Player.tappedLandForManaThisTurn :value` | 5 | 5 | 0 | 5 |
| `Card.hiddenExtrinsicKeywords{} :keys` | 4 | 4 | 1 | 3 |
| `Card.numberGameActivations :size` | 4 | 4 | 0 | 4 |
| `Card.exiledCards :order` | 3 | 3 | 3 | 0 |
| `Game.changeZoneLKIInfo :keys` | 3 | 3 | 0 | 3 |
| `GameEntity.attachedCards :null in main` | 3 | 3 | 0 | 3 |
| `GameEntity.counters :keys` | 3 | 8 | 3 | 0 |
| `Player.commanderDamage{key} :detached in main` | 3 | 3 | 0 | 3 |
| `Card.currentState :identity` | 1 | 1 | 0 | 1 |
| `Card.exiledCards :keys` | 1 | 1 | 0 | 1 |
| `Card.mayPlay :keys` | 1 | 2 | 1 | 0 |
| `Card.states{} :identity` | 1 | 1 | 0 | 1 |
| `CardState.card :detached in main` | 1 | 1 | 0 | 1 |
| `CardState.color :value` | 1 | 1 | 1 | 0 |
| `Phase.untilMap :keys` | 1 | 1 | 1 | 0 |
| `Player.numExtraDrawnThisTurn :value` | 1 | 1 | 0 | 1 |
| `SpellAbility.paidAbilities :size` | 1 | 1 | 0 | 1 |
| `StaticEffects.staticEffects :keys` | 1 | 1 | 1 | 0 |

**One object held by both games** (26 names).

| Name | Games of 499 | Occurrences | Divergent of 38 | Clean of 461 |
|---|---:|---:|---:|---:|
| `AbilityApiBased.effect<SpellAbilityEffect> :alias` | 499 | 67,368 | 38 | 461 |
| `AbilitySub.effect<SpellAbilityEffect> :alias` | 499 | 92,987 | 38 | 461 |
| `CardTraitBase.cardState<CardState> :alias` | 499 | 1,377 | 38 | 461 |
| `CardTraitBase.changedTextColors<HashMap> :alias` | 499 | 3,365 | 38 | 461 |
| `CardTraitBase.changedTextTypes<HashMap> :alias` | 499 | 3,365 | 38 | 461 |
| `CardTraitBase.intrinsicChangedTextColors<HashMap> :alias` | 499 | 3,373 | 38 | 461 |
| `CardTraitBase.intrinsicChangedTextTypes<HashMap> :alias` | 499 | 3,373 | 38 | 461 |
| `SpellAbility.optionalCosts<RegularEnumSet> :alias` | 499 | 1,174 | 38 | 461 |
| `SpellAbility.payCosts<Cost> :alias` | 499 | 92,987 | 38 | 461 |
| `SpellAbility.replacingObjects<EnumMap> :alias` | 499 | 1,171 | 38 | 461 |
| `SpellAbility.targetChosen<TargetChoices> :alias` | 499 | 1,174 | 38 | 461 |
| `SpellAbilityVariables.gameTypes<RegularEnumSet> :alias` | 499 | 1,177 | 38 | 461 |
| `SpellAbilityVariables.phases<RegularEnumSet> :alias` | 499 | 1,177 | 38 | 461 |
| `SpellApiBased.effect<SpellAbilityEffect> :alias` | 499 | 61,927 | 38 | 461 |
| `StaticAbility.ignoreEffectCards<CardCollection> :alias` | 499 | 1,071 | 38 | 461 |
| `StaticAbility.ignoreEffectPlayers<ArrayList> :alias` | 499 | 1,071 | 38 | 461 |
| `Trigger.triggerRemembered<ArrayList> :alias` | 43 | 130 | 4 | 39 |
| `TriggerReplacementBase.validHostZones<RegularEnumSet> :alias` | 43 | 130 | 4 | 39 |
| `CardTraitBase.keyword<Hexproof> :alias` | 12 | 12 | 1 | 11 |
| `SpellAbility.lastStateBattlefield<CardCollection> :alias` | 8 | 8 | 0 | 8 |
| `SpellAbility.lastStateGraveyard<CardCollection> :alias` | 8 | 8 | 0 | 8 |
| `SpellAbility.replacementEffect<ReplaceMoved> :alias` | 8 | 8 | 0 | 8 |
| `Card.hiddenExtrinsicKeywords{}{}<ArrayList> :alias` | 2 | 2 | 0 | 2 |
| `CostPartWithList.cardList<CardCollection> :alias` | 2 | 3 | 0 | 2 |
| `CostPartWithList.lkiList<CardCollection> :alias` | 2 | 3 | 0 | 2 |
| `CostPartWithList.table<CardZoneTable> :alias` | 2 | 3 | 0 | 2 |

The 102 names under a card object that is in neither game and the 14 names of the view layer are in `data/runs/undo-measure/final-report.txt`, printed by the report script.

