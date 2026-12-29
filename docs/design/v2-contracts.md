# v2 contracts: the bridge, the store, the model and the trainer

**Doc status:** living · the third draft of 2026-12-15 for registry items `O-006` to `O-009`, `O-067`, `O-068` and `O-079`, with the outcome contract in [ADR-0141](../decisions/ADR-0141-outcome-contract.md) (`O-005`). [Astra's](../ops/gpt-v2-contracts-review-2026-12-15.md) and [Neon's](../ops/neon-v2-contracts-review-2026-12-15.md) reviews of the first draft and [Astra's](../ops/gpt-v2-contracts2-review-2026-12-15.md) of the second are folded in. **Agreed by the user 12-15** as this draft; a rule marked proposed below was agreed with it, and the mark says only that this document introduced it. Nothing in the fork is built.

v2 is built in pieces by several sessions ([sketch](v2-value-architecture-sketch.md), "How v2 would be built"). This document fixes what each piece gives the others, and its executable form is the [interface freeze](v2-interface.md) in `anvil/v2/contract/`. It does not reopen what is decided: the ten charter decisions and the masks are the sketch's ("the charter decisions", 12-10 and 12-11), and the source test's needs are its plan's ([v2-source-test.md](v2-source-test.md), "What must exist first"). A rule below is marked **decided** with its date, or **proposed** when this draft adds it.

Code facts are from four read-only readings of `main` at `92031ef` and the fork at `a56adb3c27` on 12-15, made by subagents, and from the two reviews. The session checked the facts each review's file lists in its table; the rest are marked as a reviewer's reading where they carry a rule.

## 1. Terms

- **An ask** is one question the engine puts to a seat: a player-controller callback, or one step inside a cast.
- **An option list** is what an ask offers. Each option has an identity that does not depend on how it prints: an entity, an ability key, a number, or a literal such as pass or none.
- **A row** is the stored record of one ask and its answer.
- **The answerer** of a row is one of four: the model, a handover, a fault, or nobody because the ask was forced.
- **An action** is the group of asks that one play is made of, such as a cast with its modes, targets and payment. It commits whole or is undone whole.

## 2. The bridge (`O-007`, `O-008`, `O-067`, `O-068`)

### 2.1 Every ask is an option list

1. **One form covers every ask** (decided 12-09, the option scorer). An ask names its callback, its context (the host card, the ability key, the action it belongs to and its place in that action's sequence), a minimum, a maximum, whether it is optional, and its options. The answer is a sequence of picks or a number.
2. **No width is fixed on the wire or in the fork** (decided 12-11, decision 10). The three cuts the fork enforces today go: orderings above 12, damage windows above 12 and the history ring of 8.
3. **A number ask gives its legal range** (decided 12-11). The fork checks a number reply against the range and computes a finite legal maximum for each, which it does not compute today: the engine's default for an announced value is the largest integer, and for a chosen number 99.
4. **An ask carries its own record** (proposed). Today the bridge sends "the last record written": a record that failed to write sends the one before it, and one whose snapshot failed is written with no observation (`Obs.java`). In v2 either is a fault.

### 2.2 Who answers

1. **The model answers every ask by default** (decided 12-09 and 12-11: the handover list starts empty).
2. **A handover is a written serving switch.** It names a callback, the heuristic answers it by design, and every row it answers is stamped and counted. It is decided by a read with that surface's mask closed (decided 12-11). **A task the checkpoint's fit record withholds is a handover too** (12-28, `O-228`). The server answers its asks `unfit`, the fork applies the heuristic's answer and stamps the row a fault with that reason, and every reader counts it as a handover. The list of such tasks is the fit's read (`--approved`), and a paired read's close names the callbacks it allows.
3. **A fault is answered once by the stock controller, and stamped** (the user, 12-15). A fault is any ask the model should have answered and did not. The stock answer for that callback is applied and the row carries `fault` and a reason. If the stock answer cannot be applied either, the game is void. The random echo goes, and with it the draw from the game's random stream that every single-pick, set-pick, yes-or-no and number ask makes today before the server replies.
4. **A fault row is never the model's action.** It carries no model probability and has weight zero in every training source (4.4). Its game is flagged, because the outcome was produced by the model and the heuristic together.
5. **A fault's answer reads nothing the seat may not see.** The stock answer for naming a card reads the opponent's library (`PlayerControllerAi`, the card-name chooser; `O-073`). A callback whose stock answer does that gets a blind fallback before it is opened.
6. **The fault reasons are a closed list** (proposed): `server_decline`, `model_error`, `invalid_reply` (an answer outside the option list or the range), `unfit` (the checkpoint has no fit record that serves the task; read as a handover, rule 2), `trivial_ask` (an ask that should have been forced reached the server), `record` (rule 2.1.4), `memory` (a batch over its registered limit) and `reask_exhausted`. A transport failure still poisons the bridge and voids the game, as today. A failed value or allocation ask voids the computation that needed it and is counted beside these.
7. **A callback that is not yet enumerated is counted apart, as coverage** (proposed). Its reason is `unenumerated`, the stock controller answers it, and it is the same in every arm. The handover list stays empty and means only deliberate switches. The callbacks with no traffic in 247,000 seat-games cost nothing until a pool change makes them appear, and then the count names them.
8. **Faults are counted on both sides by callback and reason.** The store row carries the stamp. The server keeps a counter for each pair, and the fork keeps one that does not depend on the row being written. The close packet and the analysis battery read the counters, not the log.
9. **A read registers three ceilings, none of them a pooled rate** (proposed). They are the share of games with a fault, with the verdict restated as if every such game had gone the other way; the fault rate of each callback against that callback's own asks; and the difference in faulted games between the arms. Priority asks are most of the traffic, so a rate over all asks would hide a rare surface that faults every time. `confirmTrigger` was about 0.35% of asks and moved one deck by 20.5pp (`O-080`). The values are set at v2's calibration.
10. **An action commits whole or is undone whole, and where it cannot be undone the game is void.** When the engine refuses an action, the game returns to the state before its first ask, with costs, triggers, the random stream and the heuristic's memory as they were, and the seat is asked again with only the refused continuation closed. Each row keeps the attempted answer beside the applied one, with the refusal's reason (decided 12-11, decision 9). Forge's cast paths do not give this. Its payment decides and pays one cost part at a time (`CostPayment.java:147-166`), its rollback of an ability returns the card and refunds mana and not a sacrifice, a discard or life, and `playChosenSpellAbility` reports success after a failed play. Forge does have a save and restore of the whole game in place (`UndoManager.markForRollback` and `rollbackTo`, on `GameMemento`), which the human Undo button uses and the AI's cast leaves switched off. It does not restore the random stream, the controllers' state or static counters, and nothing proves it exact ([prior work](../ops/undo-prior-work-2026-12-15.md)). The build therefore owes a checkpoint taken before an action's first ask, proved by comparing the whole state after an undo with the state before. It is built on that memento, with the random stream and the bridge's state saved beside it (the user, 12-15), and it is an item of its own. Today's re-ask covers the cast plan's vetoes for up to eight attempts.
11. **No heuristic decision code runs for the model's seat outside a stamped row** (proposed). The build enforces it with a tripwire: an entry into the heuristic's decision classes on the model seat's behalf, outside a fault or a handover, is counted and fails the proof of 2.9. The known entries at the pin are the list in 2.8.

### 2.3 Asks that are not decisions

1. **An ask whose whole legal answer is unique never reaches the server.** It is stored as a counted non-decision (decided 12-11, decision 3). Uniqueness counts the decline, an empty pick, a repeat count, a division and an order. An ask with no legal answer where one is required is an enumeration failure, counted by name.
2. **A priority ask that offers nothing but pass is skipped at the bridge,** counted, and stored with its observation so the value side keeps the position (the user's lean, 12-11, decision 5). Today the bridge sends it.
3. **The combat-damage error.** The lookahead reads' servers logged `assignCombatDamage: nothing to decide` once in each of three arms. The server raises it when a damage window arrives with fewer than two options or more than 12. The cause is the cap, read from the three arms' stores on 12-16: each refused window is a trampling attacker blocked by twelve creatures, which with the defending player makes thirteen options. The server declined, and the engine's fallback assigned the damage. Rule 2.1.2 removes it. The two other causes possible in code (a record that failed to write sends the previous one; the record's fallback path writes no options) were not seen, and rules 2.1.4 and 2.3.1 remove them.

### 2.4 The masks

The masks are the project's own (the user, 12-11). A mask is the engine's legality. It never hides a legal option and it has no side effects.

1. **Each combination of optional costs is its own option of the cast** (decided 12-11, decision 2). The heuristic's `chooseOptionalCosts` is no longer asked for the seat. The ability key already tells a kicked copy from a plain one (`AbilityKey.java`, the `OPT:` suffix). A cost with a count (multikicker, replicate) is a number pick in the cast's sequence.
2. **Every alternative cost is offered beside the base cost.** At the pin `getSpellAbilities` removes an alternative when the base can be played, and a later method expands the list again (`ComputerUtilAbility.java:88-156`), so the final list is not established by reading. The build compares the offered list with the engine's own enumeration (`getAllPossibleAbilities`, with the optional costs expanded) on a corpus.
3. **Payability is the project's own check, built on the payment's enumeration** (decided 12-11; registry `O-072`). Payment is asks in v2, so the fork enumerates a payment's options in any case, and the check is a search of the same enumeration. An option is offered when some completion of its remaining picks can be paid, which includes X, a sacrifice or a target that changes the cost.
4. **The check is sound before it is exact** (proposed). It closes an option only when it can show that no payment exists, and it offers an option when it cannot tell. Rule 2.2.10 stands behind it: an action that cannot be paid is undone and counted by reason. This has a price in speed. An option the check cannot close turns an ask that would have offered only pass into one the model must answer, so the 27% of forward calls rule 2.3.2 saves holds only as far as the check is exact. The check's exactness on a corpus, against the auto-payer on a copy, is therefore measured before the first rung and sizes `O-072`; the count of refusals alone would see only the options the model tried.
5. **The mask never runs the heuristic's payer** (proposed; closes `O-068`'s question). Today the mask's scan runs the auto-payer in test mode. It reads reservations other heuristics wrote, writes the tap, sacrifice and unpaid-cost sets, and by the reviews' reading also writes a card's `NumTimes` variable, clears delve state, and removes and refunds real mana with events fired. A snapshot of the memory does not cover those, so v2 has no interim mask on that path. How often the scan changed a mask is not measured and no longer needs to be.
6. **The auto-payer is a cross-check only, in the mainline under a mark** (amended 12-18 by the user's ruling of 12-17; it was "on a copy of the game"). The game is marked, the auto-payer runs and writes what it likes, its verdict is read, and the game is put back to the mark (`AnvilUndo`). Its disagreements with the project's check are counted. A copy is not exact (36 of 500 forkcheck games diverge on one), and the undo is proved exact at a settled priority ask and at the point a refused action is undone, so the first run plays no copy. A cross-check whose undo does not write everything back voids the game, and the void counts against the limit in the plan's hold condition.
7. **A heuristic answer taken as an imitation label is computed the same way: in the mainline under a mark** (amended 12-18, the same ruling). The game is marked, the heuristic plays its own action through its own cast path and its picks are read, the game is put back to the mark, and the seat's action is then played through v2's asks. The label writes nothing the game keeps, the heuristic's memory included: a mark holds each seat's heuristic with the game. An applied heuristic answer, a fault's or a handover's, writes memory as stock Forge does, and no mask reads it. A copy of the game is kept for a probe only where a residue of the undo is found.

### 2.5 Declines

**An optional ask offers a `none` option wherever the engine accepts no answer** (decided 12-11, decision 8). The census wrapper already holds the engine's `isOptional` flag for the single-entity and zone-change picks and does not pass it on; 72.5% of library picks are optional. The build proves on a corpus that the engine accepts a null there for each callback it opens, as the stock controller's own effect classes return one.

### 2.6 Play or draw

**Play or draw is an ordinary two-option ask** (proposed). The engine asks `chooseStartingPlayer` before the mulligans. The snapshot shows the seat both commanders and the library counts there, and not its own decklist; v2 accepts that. Today the wrapper only records the ask and the heuristic always plays first. At the first rung the heuristic's label is always "play", so imitation teaches that and later rungs can move it.

### 2.7 Casts, targets, modes and costs

1. **The model's seat casts through the engine's own cast procedure** (proposed; `O-067`). Forge has two cast paths. The human seat's (`PlaySpellAbility.java:581-713`) announces X where the modes depend on it, chooses modes, adds splice, moves the spell to the stack, adds keyword costs, announces the remaining values, checks restrictions, sets up targets, checks timing and legality on the stack, and pays through the controller's cost decisions; a failure at any step restores the state. The AI seat's (`ComputerUtil.handlePlayingSpellAbility`) adds splice under the heuristic's veto, moves the spell, does not set a model-picked mode's targets (the refused casts below), pays through `AiCostDecision` with no callback, and on failure marks every ability of the card skipped for the turn. v2 gives the model's seat the first path, with each of its steps an ask. The procedure takes any controller. What it needs is a controller without a screen: the human's cost decisions, target selection and mana input are GUI classes, and the stock AI controller answers many of the announcements with nothing. A modal spell's targets, the announced values and the cost picks come from that change; the undo of 2.2.10 does not, and is its own work. A free cast from an effect, a play with no stack, a trigger and a copy keep their own paths, each hooked (rules 3 and 5).
2. **A modal spell's modes are aimed by the model** (decided 12-10, decision 6). Today the stack refuses the spell when a chosen mode needs a target: 0.056 refused modal casts a seat-game of about 0.44. The mode ask lists the engine's legal modes and nothing narrower. The engine's list already drops a mode that needs a target and has no candidate (`CharmEffect.makePossibleOptions`), which is a first filter and not a guarantee, so 2.2.10 stands behind it. The heuristic's mode gate and its probe are deleted, and with them the probe's partial restore of a spell's state, the fourth defect of `O-009`.
3. **Every targeting node is aimed by the one target ask.** The three generic choosers are bridged to it today. What is not: targets set inside `playSpellAbilityNoStack` and `playSaFromPlayEffect`, the copy of a spell, and a trigger's targets, which `prepareSingleSa` passes through the heuristic's `doTrigger` before the model is asked. v2 hooks each. No pool replacement script carries a target (0 of 206 chains).
4. **A divided target is offered** (proposed). The targets are picked first and then an amount for each, as number asks whose range is what remains after the minimum owed to the rest.
5. **A cost pick is an ask.** On the engine's path each cost part with a real choice is asked through the controller's cost decisions, as a set pick in the cast's sequence. A trigger's cost and a no-stack effect keep their own paths; the silent decline of an unpayable trigger cost and the dropped mandatory trigger are counted by name.
6. **The rest of the heuristic's callbacks are sequences of five pick forms:** pick one, yes or no, pick a set, order a list, or pick a number. A division, an assignment and a repeat are sequences of those with a stated end. The [full audit](../ops/decision-surface-audit-full-2026-12.md)'s traffic table is the list. Its rows marked handover are in the model by decision 1. The two overloads that bypass the census and the three sticker methods are wrapped.

### 2.8 The heuristic's known entries at the pin

These are the places where the heuristic still decides, hides or filters for the model's seat. The first three were read by the session; the rest are the reviewers' readings. Rule 2.2.11's tripwire finds any that are missing.

| Entry | Where | In v2 |
|---|---|---|
| A cast is refused before the model's modes when the spell has no legal target, and the failure is remembered | `ComputerUtil.java:93-94` | Gone with the AI cast path (2.7.1) |
| The heuristic's judgment vetoes a spliced spell | `ComputerUtil.java:111` | Gone with the AI cast path |
| A failed cast marks every ability of the card skipped for the turn | `ComputerUtil.java:162-166` | Gone; a refusal closes one continuation (2.2.10) |
| Same-named cards in hand are offered once, and failed-cast memory closes options | `AnvilOptions.java:311-347` | The list is the engine's; identical options may be merged only by identity |
| A trigger is prepared by `doTrigger`, which can drop a mandatory trigger | `PlayerControllerAi.java:1497-1629` | Hooked (2.7.3) |
| Attackers that cannot pay a tax are removed, and a failed block falls back to the heuristic's blocks | `CombatRealizer.java:72`, `:187-195` | A refusal under 2.2.10; a fallback is a stamped fault |
| The engine itself shortcuts for an AI player | `PlayEffect`, `CopyPermanentEffect`, `GameAction.java:2513`, `CamouflageEffect`, `ChangeZoneEffect` | Each is read and either asked or accepted by name |
| Draw offers and sideboarding are unwrapped | the stock controller | Wrapped, or accepted by name |

### 2.9 What the build proves

- **The mask is zero-miss on a corpus** before a surface serves, with residual refusals counted by name (standing rule, ADR-0102).
- **A mask and a probe change nothing.** The whole game state, the random stream and the heuristic's memory are compared before and after, and a served read is compared with a withheld one (standing rule).
- **The offered list equals the engine's own enumeration** on a corpus, for casts with alternative and optional costs.
- **Refused modal casts fall to the refusals the engine still owes,** counted by reason, on a corpus of the size the audit used.
- **The tripwire of 2.2.11 reads zero** on that corpus.
- **A coverage test runs from the engine's callback list to the model's tasks,** so a callback with no task is counted as coverage and not answered silently. `O-080`'s test is its start.
- **Seat conventions pass a seat-swap test through the model's row space** for every new ask (standing rule, ADR-0116).

### 2.10 Stops

**Fixed stops are in v2 from the start, and learned stops are deferred** (the user, 12-15). A stop saves forward calls and adds no play the model cannot make by passing.

1. **A priority ask is skipped at a step where the seat acts under 1% of the time.** A step is the turn's owner, the step and whether the stack is empty. The list is fitted on the first rung's games, is written in the store's header and the checkpoint's config, and is part of the recipe.
2. **No play becomes unavailable.** A share of the asks at stopped steps is still put to the model (5%, proposed), drawn from the game's seed, so the network keeps training at every step and the list can be shortened later without a step the network has never answered at. The share costs about one point of the saving.
3. **A skipped ask is stored as rule 2.3.2 stores one,** with its observation and its option list, and counted by step, so the plays a stop removed can be read from the store and a learned stop has its labels.
4. **A stop is the environment's and not the model's.** The trainer sees a game in which the seat was not asked, so no source assigns the skip a probability.
5. **Learned stops** (`O-091`) wait on v2's measured throughput.

**Their size, counted on stored games** (a subagent's count of 12-15 on 4,800 `m13-nosearch` self-play games and 4,999 read games against the heuristic; the two samples agree, and the self-play figures are given). No game was replayed, so an action lost is counted and not valued.

| What is skipped | Forward calls saved | Actions lost |
|---|---|---|
| Asks that offer nothing but pass (rule 2.3.2, already in v2) | 27.2% | none |
| Those, and fixed stops at each step where the seat acts under 1% of the time | 46.7% | 0.70%, or 0.21 a seat-game |
| Those, and a yield until something happens | 54.3% | 3.5%, or 1.03 a seat-game |
| Every ask the seat passed at (the bound for a learned stop) | 82.6% | none |

Priority asks are 93% of a model seat's forward calls, and 79% of its actions fall in one cell, its own first main phase with an empty stack. The fixed stops lose mostly spells cast in the seat's own draw step; the yield loses a play at the opponent's end step 84% of the time. At 1% the stopped steps are the seat's own draw step, the combat steps after attackers are declared, its own end step with an empty stack, and the opponent's draw, beginning of combat and end of combat. The opponent's end step is not stopped: the seat acts there 7.9% of the time. In games an hour, the server's batcher holds an estimated 38% of the M13 loop's generation time and 76% of a self-play game's own time, so the bound is worth between +46% and +169%, fixed stops at 1% between +22% and +55%, and rule 2.3.2 alone between +12% and +26%. What the fixed stops add to rule 2.3.2 is therefore between +9% and +23%. The estimate assumes the time of a remaining ask does not change; the bridge's time outside the batcher is not measured. The counting scripts and tables are in the session's notes folder (`stops-sizing/`).

### 2.11 What waits on the upstream merge

Every rule above stands whatever the merge brings. The line at which each fork change lands waits on `O-074`: upstream moved `ComputerUtilMana.java` by 590 lines and `PlayerControllerAi.java` by 254 between the pin's base and 12-11.

## 3. The store and the event record (`O-006`)

### 3.1 The frame

A game is one compressed frame of JSON lines, as today. v2's frame is a new schema version, and readers refuse a version they do not know.

| Record | Holds | Change from today |
|---|---|---|
| `game` | Format, pool, fork commit, seed, players, the caps of ADR-0141, the handover list, and which answerer each seat has | The caps and the handover list are new |
| `dec` | One ask: its callback, context, action and attempt ids, option list with identities, and the observation | The option list is kept for every ask, the heuristic's included; a forced ask is a compact row with no observation unless rule 2.3.2 asks for one |
| `ret` | The answer: who answered, the fault's reason, the attempted answer and the applied one | The answerer and the attempted answer are new (decision 9, `O-077`) |
| `ev` | One engine event, with its place in the order and the action it belongs to | New |
| `mark` | A fork point; an action's commit or undo | Shuffles move to `ev`; the action marks are new |
| `end` | The cause, the winners and the counters | Written by the engine (ADR-0141) |

These are the fields the audit's count lacked (`O-066`): a row for each cost pick, the option list of each heuristic-answered ask, and the two overloads. The payment's amount is carried by its picks. A probe writes no row.

A frame's header carries the format and pool ids for every row in it, which is how the standing rule on explicit ids is met.

### 3.2 The event record

**The store keeps the engine's whole event stream** (the user, 12-10 23:50).

1. **An `ev` record is typed and ordered.** It holds a counter within the game, the ask it falls after, the turn and phase, the event's kind, its fields, the action it belongs to, and which seats may see each identity it names.
2. **The main source is the game's event bus.** Each game has one, and a subscriber runs on the game thread in the engine's own order. The shuffle mark already rides it. One subscriber is registered when the frame opens. The watchdog can post from another thread, and its event is written by the harness and not by the subscriber.
3. **The bus is not enough, and the fork adds an emit where it is silent.** By the reviews' readings nothing fires for a change of controller, the monarch and the initiative, a chosen colour, type, number or name, a card turned face down or up, a tap set directly (about 33 call sites), a zone reorder, a counter added with events off, or the starting life. A mana ability resolves with a log line and a pool event that carries colours without their count. A spell's removal from the stack does not say how it left. A mulligan carries no counts. Each of these gets a typed record at its choke point, in the order the check of rule 7 ranks them.
4. **What a seat is shown is a third source.** A reveal and a look fire no event. The engine tells each viewer through `reveal` and `notifyOfValue`, which the census wrapper intercepts and stores as text. In v2 it stores the cards' identities and the viewer. A scry and a surveil have an arrangement callback and an event with a count, and a search of a library has a zone-choice callback; v2 records the identities seen there and who saw them. A standing permission to look (a card that shows the top of a library) reaches no callback and gets a record.
5. **Visibility is per seat and fixed when the fact is disclosed.** For a move it is read before the move at the origin and after it at the destination, with face-down state and permissions to look at both ends, because a view read later shows a different zone and the engine clears a permission when the card moves. A public zone at one end does not disclose a hidden order or a private choice. The snapshot's marker has three values today (all, the controller, none) and cannot name a subset of seats, which a multiplayer game needs. The full-visibility critic reads every event.
6. **An undone action leaves another seat only what that seat was shown.** Each fact is captured when it happens, with its viewers, and written with its action's id; the action's commit or undo is a mark. A seat's history holds a committed action's events. Of an undone one, the acting seat holds its own record that it was refused, and another seat holds only what it was shown or asked while the action ran, such as a card revealed as a cost. A spell moves to the stack before it is paid for, so without this rule a refused cast would show the opponent a card from the hand. An ask inside an action reads the facts so far.
7. **A written list of events is not stored,** and it is short: an event whose content another record written at the same point holds whole. `CardStatsChanged` and `PlayerStatsChanged` are kept, since they are the only events a transform, a pump, a clone and a prevention shield fire. Text log lines are stored as text.
8. **Two checks find what the stream misses** (proposed). The first compares, between two consecutive snapshots, the change in a written list of primary fields (life, mana, counters, zone membership outside libraries, tapped, phased, attached, controller, the monarch, choices, turn and phase) with what the events between them account for; fields the engine derives, such as power and toughness after its layers, are not on the list. It counts each unexplained change by kind. The second is a scripted scenario for each event kind that asserts the record it should write, because a change that is made and reverted between two snapshots shows in neither.
9. **A copy inherits its game's history and writes none to the store at first.** A search copy is a new game with its own bus. The model that plays in it reads the mainline's events up to the fork and the copy's own after it, held in memory. A fork frame's header says it holds no events.
10. **Its size is not measured,** and cannot be at a desk: no store or log on disk holds events. The reviewers' estimates from the audit's traffic are 1,000 to 2,500 records a game. The first fork commit after the merge is the subscriber, and a smoke of about 100 games reports events a game by kind and the frame's compressed size with and without them.

### 3.3 What the model reads

**The model's history is a filtered list of events, by turn** (the user, 12-10 23:50, in outline). The proposals below fill the outline in.

1. **The filter keeps what the seat may see and the snapshot cannot show.** That is: a spell or an ability put on the stack, a trigger included, with its targets and modes, and how it left; attackers and blockers once combat has ended; damage dealt and life lost, gained or paid; a card that died, was discarded or was played as a land; a card that moved into a hidden zone after the seat saw it; a reveal or a look with what was seen; a shuffle; a scry or surveil with its counts; a random result; and an opponent's visible decline.
2. **An answered ask is not history by itself.** Its effect is an event, so a pass and a payment pick add nothing; passes are about 89% of priority answers and filled the old ring.
3. **The window is one cycle of turns: the current turn and back through the seat's previous one** (proposed). In a two-seat game that is the current turn and the one before it. It has no count limit. An extra turn lengthens it. Mulligan counts are a player's features, since the window leaves them behind by turn two.
4. **An event is one token:** its kind, whether the seat or an opponent caused it, its cards and players as a short variable list, a number and how many turns ago. A card is given by its identity when the seat knows it.
5. **Event kinds are an enumeration the engine publishes,** as the callback names are, so the Python schema holds no Magic vocabulary.
6. **The window's length is measured in the same smoke** as the stream. A length the trunk cannot take is a counted truncation with a registered limit, never a silent cut.
7. **A fact that outlasts the window is not left to it** (the user, 12-10). What was revealed and hidden again, and anything else a seat knows for the rest of the game, is carried as known cards in the observation or by the hidden-card head; which one stays open as `O-075`. The store holds what either needs.

### 3.4 What the build proves

- **A replayed game reproduces its events exactly.** The tape replay can report a difference as "same game" today (`tape_replay.py:245-253`); for events it may not.
- **The stream accounts for the snapshots** to the count rule 3.2.8 reports, and each event kind has its scenario.
- **A seat never reads an identity it may not see.** The test swaps the seats, and it compares two games that differ only in what is hidden from the seat, whose histories must be equal.

## 4. The model and the trainer (`O-009`, with `O-079`)

v2 trains a fresh network, so the model's definition is the list of what the loop keeps. Today the loop driver has 164 flags and the trainer 116. Of the driver's, 57 are set by the recipe of record and 86 belong to machinery v2 does not carry; of the trainer's, about 81 do.

### 4.1 The network

**v2's network is the scorer of the pilot** (`anvil/policy/scorer.py`; decided 12-10) with these changes.

1. **It reads ability text at every candidate** (decided 12-11, decision 7). Today it reads it at the stack and at surface options and not at priority candidates.
2. **No answer has a fixed width** (decided 12-11). Today the scorer inherits the old model's limits: 4 target slots, 12 set picks, 12 for a combat count, 18 number classes, 8 stack entries and 8 history records.
3. **A number is a candidate built from its own features and its place in the legal range** (proposed). Today's features give the value alone, so the network cannot tell the maximum from two under it; v2 adds the distance to each end of the range and the two end flags. Numbers are exact integers. A range wider than a registered span is answered in steps, a coarse pick and then a fine one, and is never cut short. What stays bounded is a batch's memory, as a registered limit whose breach is the fault `memory`.
4. **Payment is asks through the scorer** (decided 12-11, decision 1).
5. **Its history input is the event tokens of 3.3.**
6. **Its memory of earlier picks tells apart two answers that differ only in order** (proposed). The scorer already projects each pick with the option it answered through a nonlinear map, so two blockers that swap attackers give different states. What it does not hold is the order of picks that share a context, as in an ordering or a damage assignment. The requirement is the test: a swap and a reorder each give a different state.
7. **It has three outputs.** The scorer answers every ask. The value predicts the seat's expected score under ADR-0141, and has two transformer layers of its own over all of the trunk's tokens (since 12-28; [v2-first-rung.md](v2-first-rung.md), section 3d). The allocation head predicts whether a search at an ask would change the answer by more than its acting margin; it is fitted on a frozen trunk when a search is to run, by the source test's routine (its plan, "The gate"), and it takes no loss in a run that trains with search off.
8. **The stop-gradient switches work.** The scorer sets `value_stopgrad` and `alloc_stopgrad` and reads neither, its forward pass returns no allocation, and its acting path returns zeros. In v2 the cut sits after the trunk's output norm. A test shows that with a switch set every parameter outside that head has a gradient of exactly zero from that head's loss, and that with it clear the gradient is not zero.
9. **The plan and schedule parameters leave.** The scorer's assembler still builds them and nothing reads them.
10. **A task is served only with a fit record** (standing rule, ADR-0104). The server reads the record and never infers a capability from the presence of parameters, which is how the old plan carry was switched on. A task without a record is the fault `unfit`.

### 4.2 The checkpoint's config

The config names the architecture and its sizes, the task list, the event kinds, the caps and the version of the outcome contract. The task list is checked against the engine's callback list by the coverage test of 2.9.

### 4.3 The loop

1. **v2's loop is a new driver and a new trainer** (proposed; both reviews agree). `selfplay.py` and `rl.py` stay as they are, as the recipe of record that v2 is compared with (ADR-0139, decision 2). The trainer cannot train a scorer today, and removing 167 flags in place would break the reference's reproduction for no gain. The new loop reuses the harness, the fleet, the store and the run launcher, and takes the hardened parts of the old driver (resume at the game, the yield ledger, the guards' rollback) as shared helpers with their tests.
2. **It keeps** generation with its opponents' mix and re-ask, the wall budget in one loop and one state file, the first-iteration gate, the guards on divergence and entropy with rollback, the rollout audit of the value head every iteration, and seeds for everything.
3. **It does not carry** the plan and schedule heads and their paired read, the drills and campaigns, the seed, sequence and follow labels, the soft targets, surface distillation and the payment drills. A search and its allocation fit belong to the engine source's rounds and not to the main loop.
4. **It always saves the optimiser's state.** The recipe of record runs without it, and a run that does not save it cannot be cloned.

### 4.4 The training sources' interface (`O-079`)

v2 trains its policy on one signal at a time from sources built to be swapped (the user, 12-10). The sketch's interface, a target over a window's options and a weight, does not carry a negative advantage (Astra, 12-11). The first draft's "improved policy" does not either: the outcome's step can leave the simplex. The user's direction of 12-15 is an elegant and canonical form.

**A source gives the trainer a direction on the scores, and one expression turns every source's direction into the loss** (proposed; both reviews arrive at this form).

1. **The decision record** is what every source reads. It holds the game, seat and position; each ask with its option list by identity; each pick in order with the options open at that pick; the attempted and the applied answer and who answered; the provenance the hard conventions ask for; and the game's end kind and the seat's score. A teacher's answer is in it only if it stood. The model's own answers are all in it, those the engine undid with their mark (amended 12-28 with the user's word, `O-237`).
2. **A source is an adapter.** It reads decision records and the network's current scores. For each pick it returns a direction over that pick's open options and a weight that is not negative. A direction sums to zero and is zero on a closed option. It is held constant: no gradient passes through it.
3. **The trainer's policy loss is one expression.** It is minus the sum over picks of the weight times the inner product of the direction and the scores, divided by a constant of the recipe, with the direction and the weight both held constant. Its negative gradient on a pick's scores is the weight times the direction over the constant. What the scores then do is the optimiser's, since the parameters are shared.
4. **The outcome's direction is the advantage times the pick taken minus the current policy.** Every pick of a decision takes the decision's one advantage, and the importance ratio is one clipped ratio for the whole decision, the product over its picks. For the same picks, rewards and advantages this is today's gradient on the scores before normalisation; the normalisation differs (rule 10). A negative advantage is a direction away from the pick, and nothing is claimed to be a distribution. An answer the engine undid is learned from like any other: its advantage is that of what came of it, about the same position again, and it carries no penalty. Only plays and payments can fail, so leaving the failed ones out would push the policy by the choice of what is left out ([calibration](v2-calibration.md), read 1).
5. **The engine's direction is a target minus the current policy.** The target is a fixed reference policy with its mass on the searched options redistributed among them by their values at a temperature; on every other option it is the reference. The direction therefore tilts the searched options and pulls the rest toward the reference, which is the pilot's fit as built. The reference is the network that generated the round's searches and is fixed for the round. It is never the current policy: a tilt of the current policy at fixed values, repeated, moves the searched options' mass onto the best of them. The other stored picks of a searched decision take the reference minus the current policy.
6. **A two-option comparison is the engine's case with two searched options.** The tilt's part of its step is scaled by the mass the reference gives the pair. A logistic loss on the two scores alone is a different recipe, with another scale, and is not used; if a pair with little mass should count for more, that is its weight.
7. **Imitation's direction is the teacher minus the current policy.** The teacher is its whole distribution when it has one, and its one answer when it is the heuristic.
8. **A critic is not a fifth case.** A critic that values states changes the values inside the outcome's advantage. A critic that valued the options not played would stand where the search's values stand. None is qualified today ([ADR-0125](../decisions/ADR-0125-value-head-track.md)).
9. **What is shared is the trainer, the record and the tests; a recipe is registered whole.** A recipe names its source, its regularisers, its constant, its sampling unit and its batch's shape. The outcome's recipe has an entropy hinge and whole trajectories in order; the engine's has its anchor inside its target, no entropy term and sampled windows ([source test](v2-source-test.md), "Both recipes are registered before the gate"). Changing the source is changing the recipe, on one trainer and one record.
10. **The constant is the recipe's and never a game's own length** (proposed). Today's trainer divides each trajectory by its realised length times the trajectories in a step, and the actions themselves change the length (Astra, 12-11). A constant gives every pick the same weight where today every game has. No one constant reproduces today's weights when lengths differ, so the learning rate is calibrated again.
11. **The outcome's return is V-trace with an explicit λ** (proposed). The trace coefficient is λ times the clipped ratio, the ratio on the temporal-difference term is clipped apart from it, and the advantage bootstraps from the next value mixed with the next trace target by λ, which is what makes it the probe's λ-return when on policy. Today the trainer runs clipped V-trace and an explicit λ exists only as a gradient probe. The record says which attempted picks count in a decision and how a fault's transition crosses the trace: it is a step of the environment, with no ratio. λ is 0.97, the sketch's floor (the charter, 12-16).
12. **A fault, a forced ask and a handover have weight zero in every source.**
13. **Each adapter is tested against the loss it replaces.** Under the same reduction its weighted direction equals minus that loss's gradient on the scores, after the student has moved off the reference, with negative advantages, closed options, a yes-or-no ask's single score and games of unequal length; a deliberate difference, such as rule 10's, has its own test. A divergence source is exactly zero where the student equals its target, which needs one numerical path for both: double precision, one shared softmax, and a target that is not rounded on the way (today's is stored in single precision, `lookahead_data.py:855`).
14. **The value head has its own target,** the seat's score under ADR-0141 by the registered return, and is not a source. Under the outcome source a recipe may add a pull, the squared difference of the value's logits at neighbouring choices of a seat-game (`Recipe.value_pull`; 12-28). Under imitation the value is best left to a fit of its own on the frozen trunk (`value_coef` 0, then `scripts/v2_value_branch.py`), since a stream of whole games teaches it who won them.

**What the record must hold for each source.** The outcome needs the probability the generating network gave each pick, its sampling temperature and any override, the order of a seat's asks and the next one. The engine needs the search row (option identities, each rollout's value and kind, the searched set and the allocation's probability of searching) and the reference's checkpoint. Imitation needs the teacher's identity and its distribution or answer. A critic needs the full-visibility observation.

### 4.5 What the source test asks of the build

- **Option identity in every reader of search rows** (`O-085`, `O-086`, `O-087`). v2's code joins a search row to an ask by the identity fields and never by label. The allocation fit matches labels inline today (`scripts/alloc_fit.py:53`) and is rewritten on identity; the readers that reproduce M13 are frozen. The test is that a row with a label and no identity is refused by every v2 reader, since a test on imports would miss an inline match.
- **The allocation head's fit,** on a checkpoint trained with search off, with its threshold and its floor written into the checkpoint's fit record. The threshold is fitted on every searched window of the round, with at least about 900 positives, so that a recall near 0.90 reads to about 1 point before weighting; M13's fit had about 350 and read to 1.6. The fit record carries a bootstrap interval for the threshold, and nothing is smoothed across rounds, since each round has its own network (`O-055`, the user, 12-15).
- **A rollout-truth holdout for the value head, as a routine.** Given a checkpoint and seeds it samples positions from that checkpoint's games, rolls each out, and labels it with the seat's mean score under ADR-0141 over the rollouts that are not void, with their count. It reports ranking and calibration. v2's holdout is generated fresh on v2's fork: the rows on file hold the old network's tensors and labels with the winner fault of ADR-0141, and serve only as fixtures.
- **The refresh routine with its acceptance checks,** as the source test's plan defines them.
- **A run that can be cloned whole.** A run's state is one manifest, with hashes, of every file its next iteration reads: the checkpoint, the optimiser's state, the replay stores by reference and their order, the guards' baselines, the schedules, the counters, the fit records and the wall used. A clone is taken at a committed iteration. The proof has two parts: a clone with the same salt continues identically, and a clone with a new salt differs in generation, sampling and fitting. Restoring the optimiser's state on the GPU is untested today (`O-044`).
- **Read drivers for two fits a side.** `paired_arms.py` and the close's identity check are extended as the source test's plan lists: two runs of one seed base on a side, quarter-point scores and a negative bound in the exact t.

### 4.6 The instruments

- **`tuck_filled`** is fixed on `main`.
- **Model errors** are the counters of 2.2.8.
- **The gradient-norm rows** are measured on a whole batch, each term at the loss's own normalisation, with a bucket for every parameter family and a test that the buckets cover the network. Today they are read on the first segment of the first trajectory, where terms divided by a game's length sit beside whole-batch terms, and no bucket holds the scorer's own parameters.
- **The mode probe's restore** goes with the gate (2.7.2).

### 4.7 What this does not fix

The charter set the network's sizes to the pilot's, λ to 0.97 and the opponents' mix to half heuristic and half self-play ([plan](m14-plan.md), 12-16). The learning rates and the first rung's data are the calibration's. The ordering and set surfaces are decoded one pick at a time like every other (the charter, 12-16).

## 5. What stays open

| Item | What it waits on |
|---|---|
| `O-072`, the project's own payability check | Its sizing, from the refusals rule 2.4.4 counts; how the enumerator handles cost reductions, restricted mana, convoke and delve |
| `O-110`, the card-name fallback that reads a library | The candidate set and a blind fallback are drafted in the [interface freeze](v2-interface.md); two points wait on the user |
| `O-111`, known cards in the observation | Decided 12-16: carried as known cards. The schema and the rules are drafted in the [interface freeze](v2-interface.md) |
| `O-066`, the store's missing fields | Building 3.1 at the boundary |
| `O-074`, the upstream merge | It comes before any fork work here |
| The undo of an action (2.2.10; `O-095`) | Its proof and its cost, measured first on the merged pin; it is built on upstream's `GameMemento`, which restores the game in place and leaves out the random stream and the controllers ([prior work](../ops/undo-prior-work-2026-12-15.md)) |
| A controller without a screen for the engine's cast procedure (2.7.1; `O-096`) | Fork work after the merge |
| Learned stops (`O-091`) | v2's measured throughput |
| The event stream's size, its silent sites and the window's length (`O-097`) | The first fork commits after the merge |
| The cause of the combat-damage error | The saved seeds, after the merge (`O-090`) |
| The luck ledger under ADR-0141 (`O-094`) | Its certification again |
