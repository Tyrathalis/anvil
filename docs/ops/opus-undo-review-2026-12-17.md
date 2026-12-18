# An Opus instance's review of the undo's proof (2026-12-17)

Reviewed: the fork branch `v2-build1` at `f02fee3de4` (four commits on the pin `04b0f0696d`): `GameMemento`'s extended walk, `forge.ai.anvil.AnvilUndo`, the forkcheck's proof mode `-Dforkcheck.undo.main=N` in `ForkUndoMeasure`, and `scripts/b1_undo_report.py` and `scripts/b1_undo_chain.sh`. The undo session launched it 12-17 as a subagent, briefed to break the proof, under the user's standing word of 12-16 that an Opus instance reviews while Astra and Neon are out. It ran 38 minutes beside the proof runs, made a worktree of its own (`../forge-undo-review`, detached at `f02fee3de4`, with a perturb flag and a test class that prints), and wrote scratch files only under the session's scratchpad. It changed neither repository's branches.

**Verdict as given:** three silent holes, each demonstrated: the undo returned clean and the instrument's comparison was empty, and the game was not the marked game. A fourth, an identity map whose order a restore cannot rebuild, is reported by the undo itself and voids. None moved a heuristic game: with the undone step played from another random stream the mainline hashes were the baseline's on 80 of 80 seeds. The largest gap for the undo of a refused action is that the proof never undoes from where a refusal happens.

**The session's reading:** the three holes and the fourth hold, and all four are fixed the same evening with a test each that fails on the commit before (`3bfcd2ed77`, `b958d0bcd2`). The review's perturbed step is now a pass of the proof. The report's silent pass on a row that does not parse is fixed. What the review argued and did not run is registered: the point a refused action is undone from (`O-096`, with the controller), bridged seats (`O-155`), and the counters' rewind beside a copy that outlives the undo (`O-156`). The review held nothing up; the proof it broke had not been called done.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| D1. A forge class that is a Guava Forwarding container keeps fields neither walk sees (`TargetChoices`' divided amounts and controllers) | `GameMemento.computeKind` tested for a container before the walked prefixes, and so did the instrument's copy of the rule. Nine classes are such containers | Holds. Fixed in `3bfcd2ed77`: such a class is walked as an object, in the memento and in the instrument. `GameMementoTest.aForwardingContainerOfTheGameIsRestoredFieldByField` fails on `f02fee3de4`; `AnvilUndoTest.dividedAmountsAndTargetControllersGoBackWithTheTargets` passes |
| D2. `CardChangedWords` loses a text change it held at the mark | `CardChangedWords.clear()` empties the table its map is rebuilt from, and the restore went through `clear()` | Holds. The same fix. `AnvilUndoTest.aTextChangeHeldAtTheMarkOutlivesTheUndo` plays the review's case against a game never marked |
| D3. An id counter of a class no capture has seen is not rewound and not compared | `AnvilUndo.staticFields` listed the counters of `GameMemento.classesSeen()`, and the comparison read the same list | Holds. Fixed in `b958d0bcd2`: the seven id counters are named, an undo reports a counter found only after its mark, and the forkcheck reads the seven by name itself |
| D4. An `IdentityHashMap`'s order is not rebuilt by putting its entries back | The 500-seed pass on `f02fee3de4` read it: 3 unclean undos of 31,213, all `Game.damageThisTurnLKI` | Holds. Fixed in `3bfcd2ed77`: the snapshot is the table, slot by slot. `GameMementoTest.anIdentityMapWhoseProbeRunWrappedKeepsItsOrder` builds the case from three keys that hash to the last slot and fails on `f02fee3de4` |
| D5. The play after an undo is the play that was undone, so it writes the same values over a residue | The two memento holes passed 31,213 steps and 500 of 500 hashes | Holds. `-Dforkcheck.undo.main.perturb=on` is in `b958d0bcd2`, and the chain runs a perturbed pass |
| D6. The report passes with rows missing | The review's copy of a trial with one row cut printed `BAR MET` | Holds. Fixed: a row that does not parse, a seed twice, a seed outside the baseline and a row count that is not the expected one each miss the bar |
| A1. A refusal is undone from inside a controller ask or after the cast returns, and the proof undoes at a priority ask | Not run; no controller exists | Open: the controller's commit defines the point and tests it (`O-096`) |
| A2. A bridge controller is a leaf to both walks, and the instrument's walk starts at the game | By reading: `forge.ai.anvil` is skipped | Open (`O-155`) |
| A3. Static state by game outside `RunawayLoop` | `TokenInfo.TOKEN_EDITION_PINS` read | The pins are saved and restored in `b958d0bcd2` and compared by the forkcheck. The flat Monte Carlo opponent's static plans are not, and `AnvilUndo` says so (`O-155`) |
| A4. Rewound counters and a copy that outlives the undo | By reading | Open (`O-156`), with the first copy v2 keeps across an action |
| A5. Objects reached only through closures, `Optional` or `Pair` | Not checked | Not registered alone: `O-155` names the leaf classes |
| A6. An error that is not a `RuntimeException` escapes `undo()` | By reading | Fixed in `b958d0bcd2`: any throw returns false |
| A7. No mark is taken inside an action, in mulligans, in a subgame or with other decks | True of the proof | Open (`O-155`) |

## The review as given

### Review of the AnvilUndo proof (forge-b1 at f02fee3de4)

I found three silent holes and demonstrated each: the undo returned clean and the Shadow diff was empty, but the game was not the marked game. A fourth problem, an IdentityHashMap whose order a restore cannot rebuild, is reported by the undo itself and voids the game.

None of these moved a heuristic game. In trials where the undone step played from a different random stream, the mainline hashes matched the baseline on 80 of 80 seeds. The biggest gap for the refused-action use is structural, not a residue: the proof never undoes from where a refusal actually happens.

### Demonstrated

**D1. Forge classes that are collections, maps or tables keep extra fields that neither walk sees (TargetChoices).**
- **Cause:** `computeKind` tests for Map/Collection/Table before it tests the WALK prefixes, in both `GameMemento.java:611-638` and `ForkUndoMeasure.java:244`. A `forge.game` class that extends a Forwarding* class is therefore handled only through its interface, and its own fields are never saved or compared.
- **Where it bites:** `TargetChoices` (a ForwardingList, `TargetChoices.java:45-51`) holds `dividedMap` and `cardControllers` beside the list.
- **Evidence:** test `b_dividedAllocation`. Marked with `divided(opp)=2`, the step changed it to 5 and added another card's entry, then the undo ran. Result: clean=true, empty problems, empty Shadow diff, `divided(opp)=5`, the other card's entry still `=1`, total 6, and `cardControllers` still holds the dropped card.
- **Engine paths that mutate a live TargetChoices in place:**
  - `MagicStack.java:810` (`removeAll` on fizzle drops divided entries for good);
  - `ChangeTargetsEffect.java:149` and `:166`;
  - `GameAction.java:428` (`replaceTargetCard`);
  - `SpellAbility.java:1851` and `:1881`;
  - `TargetSelection.java:176`.
- **Badness:** medium-low. It needs divided spells, retargets or fizzles inside the undone span. It is invisible to everything, and the same-play replay masks it by rewriting the same values.
- **Fix:** classify `forge.*` classes by WALK first and walk their fields, so the delegate becomes a container of its own. Do it in both walks.

**D2. CardChangedWords loses a text change it held at the mark.**
- **Cause:** the restore goes through the ForwardingMap interface. `CardChangedWords.clear()` (`:56-61`) also clears the real table `map`. The `put`s then land only in `resultCache`, which `delegate()` rebuilds from `map` whenever the object is marked dirty.
- **Evidence:** test `c_changedWords`. Undo clean, Shadow diff empty, words right after the undo `{Red=Blue}`.
  - The game then makes a third text change. A never-marked game holds `{Red=Blue, Black=Green}`; the undone game holds `{Black=Green}`.
- **Badness:** text-changing effects are rare in this pool. When it happens, it is a real rules difference with no signal. The D1 fix covers it.

**D3. An id counter in a class no capture has seen yet is not rewound and not compared.**
- **Cause:** `AnvilUndo.staticFields()` lists fields from `GameMemento.classesSeen()`, which only knows classes captured so far in the JVM. `staticsText` uses the same set, so the comparison is blind to the same counters.
- **Evidence:** test `a_unseenCounter`, run first in a fresh JVM. `SpellAbilityStackInstance.maxId` was 0 at the mark, 1 after the step, and still 1 after the undo. The undo was clean, `staticsText` was equal across the undo, and the counter is not in `staticsText`.
- **`CombatView.nextId` has the same exposure.** I argue this from the code (`CombatView.java:24`); I did not test it.
- **In the forkcheck:** this hits the first game of each shard JVM until a stack instance (or a combat view) is in a mark's graph. With N=1 every later id in that game is off by one from the baseline. The trace hashes cannot see this because the digest carries no such ids.
- **Badness:** low for play. v2's seat view drops stack and engine ids (`v2-interface.md`, point 2). It still breaks the claim "the undone game is the marked game".
- **Fix:** a fixed list of counter classes, or register them before the first mark.

**D4. An IdentityHashMap's order cannot be rebuilt by putting its entries back.**
- **What happened:** 3 voids in 5,596 steps of the perturbed N=1 trial, all `order Game.damageThisTurnLKI<IdentityHashMap>`. They came at END_OF_TURN in `2:turn` and `2:cast+turn` steps; the undo returned false and logged the problem.
- **Cause:** linear probing that wrapped past the end of the table is laid out differently when the entries are re-put in iteration order.
- **Badness:** caught, so it is not a hole, but it costs voids. The voids depend on identity hashes, so whether a seeded game voids changes from launch to launch. Your unperturbed 3,052 steps had none, so watch the rate in the 500-seed runs.
- **Fix:** restore an IdentityHashMap by copying the saved `table` array.

**D5. Perturbed-step trials: what the same-play replay hides, and what they show.**
- **The gap:** the proof replays the same play after each undo. A residue that the replay overwrites with identical values (D1, D2, the token pins in A3) is therefore masked end to end. v2's refused action continues with a different action.
- **What I ran:** a review-only flag in my worktree, `-Dforkcheck.undo.main.perturb=on`. After the mark, the step to be undone plays from `new Random(seed*1000003+events)`; the undo puts the real stream back.
- **Results:**

| Trial | Seeds | Steps undone | Mainline hashes = baseline | Unclean |
|---|---|---|---|---|
| p1, N=1 | 20260703 on | 5,596 | 32 of 32 | 3 (D4) |
| p2, N=3 | 20260735 to 20260782 | 4,726 | 48 of 48 | 0 |

- **Copy hashes differ at 8 and 4 seeds.** That is expected because the fork copies an in-flight perturbed step; I did not check each seed.
- **Meaning:** no residue changed later heuristic play in these decks. The mainline trace is coarse, though: turn-start digests with no ids.
- **Recommendation:** add the perturbed mode to the proof as a second pass.

**D6. The report script can pass with rows missing.**
- **Cause:** `b1_undo_report.py:43-47` drops rows that fail to parse without a word. The bar (`:156-161`) never checks the seed set against the baseline's or against 500. The chain's `wc -l` guard still counts a newline-terminated garbled line.
- **Evidence:** a copy of your `t4` with one row truncated, 6 of 8 games read, printed `BAR MET` with rc=0.
- **Badness:** low. A duplicated seed would also silently replace a row.

### Argued (not run)

**A1. The refused-action path is never exercised; this is the main gap for use 1.**
- **What the proof does:** it undoes at the same code position as the mark, inside the `GameEventPlayerPriority` dispatch. There the only stale local is `loopCount`, so the proof's own control flow is sound.
- **What a real refusal does:** it surfaces inside `playChosenSpellAbility`. If the undo runs from inside a controller ask during payment, the engine's failure path then runs on the restored state: `PlaySpellAbility.java:687-728` (`rollbackAbility`, `refundPayment`, `unfreezeStack`).
- **If the undo runs after `playChosenSpellAbility` returns:** the rest of `mainLoopStep` runs on the restored state (`PhaseHandler.java:1222-1255`):
  - `triggerChangesZoneAll` on the local `triggerList` if a zone changed;
  - `copyLastState`;
  - `loopCount++`;
  - state-based actions again;
  - a second priority event (v2's `V2Events` subscriber would record it);
  - `stashGameState`.
- No one has shown that sequence is idempotent. The undo needs a defined unwind point, and a test of it.

**A2. Bridged seats are not covered.**
- **Cause:** `PlayerControllerAnvil` is a leaf to both walks (forge.ai.anvil is in SKIP, `GameMemento.java:35-37`).
- **What follows:**
  - AnvilUndo restores that seat's AiController as a root, but the Shadow is rooted at the game only (`ForkUndoMeasure.java:1197`, `:1227`), so that restore is never compared.
  - The controller object's own fields are not restored: `shardBeingPaid`, `mulligansAsked`, `askScan`, `combatPayCard`.
- The proof plays two heuristic seats only.

**A3. Per-game static state outside RunawayLoop is not restored.**
- **Token edition pins:** `TokenInfo.TOKEN_EDITION_PINS` (`:32-37`, `:274-288`) survives an undo. The same replay pins the same edition, so it is masked; a different continuation gets the undone step's edition, which is cosmetic.
- **The flat-MC opponent's plans:** `DoomsdayPile.PLANS` and `SERVED`, `TriggerLoopPlan.AT_COMPLETION`, and `VetoLog` counts are reached only with flatMc (`AiController.java:2608-2652`). The proof never runs flatMc; a flat-MC opponent under v2 would carry them across an undo.

**A4. Rewinding JVM-global counters is sound only if nothing that outlives the undo took ids in the step.**
- **The counters:** `Game.maxId` and `SpellAbility`, `Trigger`, `StaticAbility` and `ReplacementEffect` ids are per JVM.
- **Failure case:** a search copy that persists across the undo, or concurrent games in one JVM.
  - Reissued SpellAbility ids can then duplicate ids within one game; `SpellAbility.hashCode` and `equals` go by id.
  - A reused game id would make two games share `AITimeoutTracker` keys (`AiController.java:1662` and others).
- The forkcheck's fork plays out synchronously, so the proof never meets this.

**A5. Closures and leaf wrappers.**
- Objects reachable only through anonymous `GameCommand` classes, `Optional` or `Pair` are walked by neither. An example is `SpellAbilityEffect.java:1098`, which captures a `CardZoneTable` and an LKI copy. This is fine while they are not mutated after creation; nothing would see it if they were.
- The opaque tally only counts object fields, not container elements, so the opaque list under-reports.

**A6. Exceptions that escape `undo()`.** Only RuntimeException and OutOfMemoryError are caught. A StackOverflowError or LinkageError escapes half-restored and uncounted, so the caller must void on any throw.

**A7. Coverage.** No mark is taken mid-action, during mulligans, in subgames, with more players or with more decks. Every mark is at a settled priority ask.

### Checked and found sound
- **Guava multimaps:** hashKeys multimaps, HashMultimap and ArrayListMultimap sit on CompactHashMap in Guava 33.3.1-android, which iterates in insertion order, so table size does not matter (test `d_keywordTable`: 20 keywords grown and undone, same order as a never-grown twin). HashBasedTable is backed by LinkedHashMap. No access-order LinkedHashMap, WeakHashMap or CopyOnWrite collection is in game state.
- **Hash containers:** the table-size restore for HashMap, HashSet, ConcurrentHashMap and SetFromMap, and the order check after it, are correct.
- **Random stream:** the thread-local is saved and restored correctly. AI eval threads are created per call and inherit the current stream.
- **Rewound statics:** none should be left alone: `Spell.performanceMode`, `boardDecidesHits` and `MIN_RATING` hold their values. `ComputerUtilMana`'s telemetry counters are never seen, so never rewound.
- **The comparison:** `Shadow.diff` compares by identity and primitive arrays by content, and counts view and blind differences. The report's ZERO list covers every kind.
- **The chain:** it exits nonzero on a miss.
- **Failure paths:** `undo()` returns false on its caught paths, and a Mark serves repeated undos.
- **Inert state:** UndoManager and GameLog formatter state play no part in AI games.

### What I created
- **Worktree** `/home/tyrathalis/Everything/Projects/forge-undo-review`, detached at f02fee3de4 and left in place. Two changes:
  - the perturb flag in `forge-gui-desktop/src/main/java/forge/view/ForkUndoMeasure.java`;
  - a new test, `forge-gui-desktop/src/test/java/forge/view/UndoReviewTest.java`.
- **Scratch** under the session's scratchpad, in `review/`: `review1.jar` (its build), `trial.sh` and `trial2.sh`, the two perturbed trials `p1` and `p2` with their shards, `test1.log` (the four tests' output), `build1.log`, and `t4-corrupt/` (the D6 copy).

No git commits, pushes or deletions. Nothing was written in forge-b1, forge-b1c, forge or the Anvil repo, and no more than 4 of its JVMs ran at once.
