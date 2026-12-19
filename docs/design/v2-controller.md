# v2's controller in the fork

**Doc status:** reference · describes the classes under `forge-ai/src/main/java/forge/ai/anvil/V2*.java` on the fork's branch `v2-build1` as they stand; the history is in the [running record](m14-running-record.md), 12-18. It builds to [contracts](v2-contracts.md) section 2 and the frozen [interface](v2-interface.md) at version 4. The user accepted its four decisions 12-18 (the last section). The controller is not finished: it answers the priority ask, the choices an option carries and the asks listed under "The asks" below, and the heuristic still answers payment, costs, targets and the callbacks not yet built, through one counted call.

## The pieces

1. **`V2Frame`** writes a game's frame: the game record, each ask and its answer, the events, the action marks and the end record, as the store's schema has them. `-v2frame <dir>` switches it on (`beside-results` puts the frames beside a worker's results).
2. **`V2Bus`** subscribes to the engine's event bus and hands each event to the frame, and **`V2Know`** is the hidden-card tracker: what each seat can point at and which cards it knows. The tracker is saved at a mark and put back after an undo.
3. **`V2Snap`** takes a seat's observation, and **`V2Probe`** is a thread's count of probes: an event or an ask inside a probe is no part of the game and is not written. A test payment and a tested cost are probes (`ComputerUtilMana`).
4. **`V2Opt.listing`** lists what a seat may play at a priority ask. It walks the engine's own enumeration (`Card.getAllPossibleAbilities`), expands additional and optional costs, and keeps what the engine's play test and restrictions pass. It has no payability test yet, and it leaves mana abilities out.
5. **`V2Asks`** builds the ask of each callback, once for both controllers. Each method takes what the ask is built from and the stock answer as a supplier.
6. **`V2Recorder`** is a heuristic seat's controller when frames are written. It is the stock AI's controller with each callback written as an ask that the heuristic answered (`by` `stock`).
7. **`V2Controller`** is the model's seat. `-v2seat random` gives it to each bridged seat with the fork's seeded random answerer (`V2Answerer.Random`).
8. **`V2Stops`** holds the fixed stops (contracts 2.10).

## A listing leaves the game as it found it, less three named things

A recorded heuristic game is the heuristic's game only if writing it changes nothing. With the writer on, 240 of 240 heuristic games are the games played with it off.

- A snapshot leaves nothing: no field differs in a walk of the whole state, and nothing is drawn from the random stream.
- A listing draws nothing from the random stream. It consumes ability ids and `Game.timestamp`, and the engine's play test rebuilds caches and continuous effects it would rebuild in any case. It makes a few objects the engine makes lazily.
- The engine's enumeration writes the asking seat into `activatingPlayer` of every ability it tests, and the heuristic reads that field later. The listing saves each ability's field before it runs and puts each back after.

The whole-state walk behind these is `-Danvil.v2.audit=on` (`ForkUndoMeasure.v2Around`).

## The model's seat

**The controller stands beside the heuristic.** `V2Controller` extends the engine's bare `PlayerController` through the generated `V2Base`, so the engine takes the seat for a person's: it casts through `PlaySpellAbility.playSpellAbility`, the engine's own procedure, and the engine's 999-play guard of an AI seat does not apply (the controller caps itself at 999 plays without a pass and writes the cap with its callback). Ten sites of `forge-game` branch on `isAI()`, and the seat takes the person's branch at each; one of them asks a search for its cards as one set where an AI seat is asked card by card (`ChangeZoneEffect.allowMultiSelect`).

**The heuristic is reached through one call.** `V2Base.stock(callback, call)` is the only road to the seat's inner `PlayerControllerAi`. It counts the entry by its kind (the table under "The asks"), installs the inner controller as the player's for the length of the call, since the heuristic's code casts `player.getController()`, and puts the seat's controller back in a `finally`. A cost part is decided through `V2Costs`, which wraps the heuristic's decision maker so that each part takes the same road. Both files are generated once from the engine's 112 controller methods and 40 cost parts.

**A priority ask.** `chooseSpellAbilityToPlay` lists the seat's options, writes the ask, and puts it to the seat's `V2Answerer`. The answer is the pass or one option, and the engine is handed that option's base ability. `getAbilityToPlay` and `chooseOptionalCosts`, which the engine's procedure asks next, are answered from the option itself: the option says which additional-cost copy and which optional costs it is.

## The asks

**One class builds every ask, and who answers is the only difference between the two controllers.** A recorded heuristic seat takes the stock answer and writes it as picks. The model's seat counts the legal answers itself, applies the only one where the ask is forced, and otherwise puts the ask to its answerer, writes `by` `model` with one log probability for each step of the decoder, and reads the picks back into the engine's objects. An answer is whole and in the ask's form, decoded one pick at a time as the interface's `open_picks` has it. The recorder's frames are the regression test: the same heuristic games give the same frames before and after a change of `V2Asks`.

**The model's seat answers** the mulligan and the cards it puts back, the yes-or-no asks (`confirmAction`, `confirmTrigger`, `confirmReplacementEffect`, `chooseBinary`, `willPutCardOnTop`), the number asks (a range wider than 99 is cut to 99 and counted `number_cut:`, since the engine gives the largest integer for a cost that may be paid any number of times), a choice of one or several cards, players, abilities, modes, colours, counter types and card types, the choice among replacement effects and static abilities, discards and sacrifices an effect asks for, the order of simultaneous abilities and of cards moved to a zone, scry and surveil, and the attack and the block. A card an ask is about is shown to the seat before the ask is written, since the engine posts nothing for a choice among cards (`V2Asks.obs`).

**An attack and a block are several asks and the engine judges the declaration whole.** The seat declares step by step into the engine's combat. A declaration the engine refuses (`CombatUtil.validateAttackers`, `validateBlocks`) is taken out of the combat, counted as `whole_refused:<callback>`, and the seat is asked again, up to 4 times (`-Danvil.v2.reasks`). After that the stock declaration is applied as a fault with reason `reask_exhausted`. The asks of a refused declaration stay in the frame as they were asked; the frame at version 4 has no mark for them (`O-140`).

**What the heuristic still answers for the seat, and why.**

- **Payment, costs and targets** (`payManaCost`, the cost parts, `chooseTargetsFor`, delve, convoke): the frame has no ask for them until interface version 5 (`O-119`).
- **A yes that also plays or pays** (`playSaFromPlayEffect`, `payCostToPreventEffect`): the heuristic's answer casts the spell or pays the cost itself, so the model's yes needs the payment asks.
- **Combat damage among several recipients:** the engine takes any division and the rules do not, and the ask states no condition yet.
- **The catalogue's asks not built yet** and the procedures that run engine code for the seat (`playTrigger`, `playSpellAbilityNoStack`).

**Every entry into the heuristic for the seat is counted by kind,** in the game's end record:

| Count | What it is |
|---|---|
| `stock:<callback>` | A decision the heuristic made for the model's seat outside a stamped row. This is the tripwire of contracts 2.2.11 and the list of what is left to build. |
| `fault:<callback>:<reason>` and `fault_stock:<callback>` | A fault and the stock answer applied for it. The frame's answer carries `by` `fault` and the reason. |
| `coverage:<callback>` | A callback the catalogue does not enumerate (contracts 2.2.7). |
| `probe:<callback>` | A call beneath a listing or a cost test, which is no decision of the game. |
| `other:<callback>` | A row that is no decision: what the seat is shown, the lifecycle, and what is outside a game. |

**Fixed stops.** `-Danvil.v2.stops=own:UPKEEP:empty,...` names the steps at which the seat's priority ask is not put to the model, and `-Danvil.v2.stops.share` (0.05) the share of those asks that is put all the same, drawn from a stream of the seat's own that is seeded from the game's seed. A skipped ask is written with its observation and options, marked `skip` `stop`, and answered with the pass. The frame's game record holds the list. With no list nothing is skipped; the list is fitted on the first rung's games.

## The point a refused action is undone from

Every action but a land play is played under a mark (`AnvilUndo.mark`). `playChosenSpellAbility` takes the mark, saves the tracker, opens the action in the frame and calls the engine's procedure. The procedure returns false when the engine refuses the action after its own rollback, a callback of the controller may throw `Refused`, and any other exception from beneath is caught. In each case the action is undone **in `playChosenSpellAbility` itself, after everything the engine ran beneath it has returned or unwound**: nothing of the engine's cast procedure is on the Java stack when `AnvilUndo.undo` runs, so no local of it outlives the undo.

After the undo the tracker and the answerer are put back as they were, the action is closed in the frame as undone with its reason, the refused continuation is closed, and the callback returns false. The engine's loop then asks the seat again. The seat is shown the listing it was shown before, less what is closed, unless the game's stamp has moved. An ask that is left with the pass alone is not put to the answerer.

Two things of a refused action outlive its undo by design. The count of plays without a pass includes refused attempts, as the engine's own count for an AI seat does, so a seat that is refused 999 times without passing ends the game as a loop. And the random stand-in is put back to where it stood before the ask, so its first draw repeats and it does not pass until an option stands or every option is closed; a model samples again. A mark that cannot be taken is handled as a refusal is: nothing is played, the option is closed, and the seat is asked again.

**What the undo puts back beside the game.** The heuristic keeps a cache that is static and one for the process (`AiCache`), and clears it each time a heuristic seat takes priority. An entry made inside an undone action answered a later question about another board and skipped the random draws of the work it stood for, so a mark saves the cache and an undo puts it back. The model's seat also forgets for its heuristic at each priority ask (`AiController.forgetAtPriority`), since that heuristic never takes priority itself: a stock answer reads nothing older than the seat's last ask, as in a game of two heuristics. The undo restores the random stream into the stream's own object, because the thread that started the game's thread holds the same object. The engine also keeps a static map of the cards it builds for display (`Card.cp2card`), filled the first time a view asks for the other face of a double-faced card, and building one draws ability ids. A display card built inside an undone action kept ids the undo had rewound, so the next abilities built took other numbers than in a game without the undone action, and an effect card's name carries such a number into the state. A mark saves the map's keys and an undo drops the entries made since (`Card.uiCardsRestore`); the map's size is one of the static counters the proof compares.

**A map's table.** The memento puts a hash map back in the table it had, since the order a map is read in is part of the state. `HashMap.merge` and `compute` test a table's limit before they add an entry and `put` tests it after, so a map filled by `merge` can hold one entry more than `put` allows in its table: 13 in a table of 16. The restore holds the table at its size while the entries go back (`GameMemento.HashTables.hold`). A map that does not come back in its captured order is reported, and the game voids.

An undo that does not write everything back voids the game: it ends with status `undo_void`, and its frame's end record has cause `crash` and reason `undo_void`, so it has no score. The plan's hold condition counts these.

## The proof

`scripts/b1_ctl_proof.sh <tag>` plays the same games in two arms, with the controller on seat 0 and the heuristic on seat 1, and `scripts/b1_ctl_proof_report.py` reads them.

- **inject.** Every refusal the game brings is undone. A refusal is forced into a third of the marked actions, by a throw or by a cancel in turn, at a callback depth that walks from 1 to 12. Another third are refused once they have stood: the engine has taken the action whole, with every cost paid and the action on the stack, and it is undone all the same. An action that stands although its injection landed is refused at its end as well: the engine takes a cancel at a charm's choice of modes for no mode chosen and casts the spell with none, which is an answer the seat did not give and the other arm cannot follow. Right after each undo the text dump, the random stream, the loop tables, the log, the named statics and the id counters are compared with the mark's. At every fifth marked action the whole state is walked and compared as well, with the view layer, which the seat's observation reads, and the heuristic's static cache beside the undo's own roots. What was refused at each priority ask is written down.
- **oracle.** The same games with no undo in them. Where the inject arm saw a continuation refused, this arm does not play it: the option is closed as a refusal closes it and the seat is asked again, so the engine's loop runs as it did in the inject arm with no mark, no play and no undo. An action the inject arm saw stand is played with no mark, and a refusal there voids the game.

Both arms write frames, since a listing draws ability ids. Each arm folds the engine's state digest at every priority ask of the seat that follows no undone action. A game's two digests are equal when the undone actions left nothing that a later ask of the game shows. Each arm also writes the id counters and the static counters a game ended on, which shows what an undo left that neither play nor the digest does.

The bar is that every game is the same in both arms, in its digest, status, count of asks, id counters and every static counter both arms list; that no undo is unclean or leaves a difference in the whole state; that the oracle arm meets no refusal and skips as many attempts as the inject arm undid; that all three kinds of injection landed; that no line of the proof fails to parse; and that the frame checker finds no problem in either arm's frames. The checker folds two things it cannot hold a seat to, and counts each: picks among options the seat cannot tell apart (`swap_twins_folded`), and the swap test for a seat of a game where commander damage names a commander the seat has lost sight of (`swap_left_out_unseen_commander`, `O-163`). `V2ControllerTest` holds four hand-built cases, one of them a sacrifice paid, the ability on the stack and the action refused after it stood.

An Opus instance briefed to break the proof read it before the pin moved ([review](../ops/opus-ctl-proof-review-2026-12-18.md)).

The proof's figures on the commit of record are in the [running record](m14-running-record.md).

## Flags

| Flag | What it does |
|---|---|
| `-v2frame <dir>` | Writes a frame a game. Heuristic seats get `V2Recorder`. |
| `-v2seat random` | Each bridged seat is `V2Controller` with `V2Answerer.Random`, seeded from the game's seed. |
| `-Danvil.v2.proof=inject\|oracle\|digest` | The undo point's proof (`ForkUndoMeasure.V2Proof`); `-Danvil.v2.proof.dir` is where the refused continuations are written and read, `.every` (3) and `.depth` (12) set the injections (of every three marked actions one is refused at a depth and one at its end), and `.walk` (1) walks the whole state at every nth marked action. `.asks=true` prints each folded ask's hash, `.dump=<n>` the digest at ask n, and in an oracle run `.upto=<n>` and `.only=<n>` play and undo the named attempts instead of skipping them, which finds by bisection the undone attempt after which two arms part. |
| `-Danvil.v2.audit=on` | Walks the whole state around each snapshot and each listing and reports what the part left. |
| `-Danvil.v2.audit.clock=<s>` | The draw clock in seconds, for instruments that slow a game. |
| `-Danvil.v2.cap.streak=<n>` | The plays a model's seat may make without a pass (999). |
| `-Danvil.v2.reasks=<n>` | How often the model's seat is asked again for an attack or a block the engine refused, before the stock declaration is applied as a fault (4). |
| `-Danvil.v2.stops=<list>`, `.share=<x>` | The fixed stops and the share of their asks that is still put (none, 0.05). |
| `-Danvil.v2.trace=true` | Prints a stack for the first cases of a counted miss. |

With none of these the fork plays as it did: the commits are proved flags off against the forkcheck baseline and the pin's served games ([lineage](fork-lineage.md)).

## The decisions, as accepted 12-18

1. The controller stands beside the heuristic. It extends the engine's bare `PlayerController`, casts through `PlaySpellAbility`, and reaches the heuristic only through one explicit stamped call.
2. A refused action is undone in the callback that took the mark, after everything the engine ran beneath it has returned, and the engine's loop asks again with the refused continuation closed.
3. A seeded random answerer inside the fork plays the seat in the proofs. The wire client follows.
4. The order: the frame writer, tracker and listing, made neutral; the controller on the engine's cast path with the random answerer, the undo point and its proof; the remaining callbacks as asks, with the fault and coverage counters, the tripwire, the reveal before an answer (`O-102`) and the fixed stops' hooks; the payability check, sound first, with its corpus read (`O-072`); the wire client, then interface version 5 (`O-140`, `O-119`).

A mark is taken for every action but a land play.
