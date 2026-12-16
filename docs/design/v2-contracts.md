# v2 contracts: the bridge, the store, the model and the trainer

**Doc status:** living · a first draft of 2026-12-15 for registry items `O-006` to `O-009`, `O-067` and `O-068`, with the outcome contract in [ADR-0141](../decisions/ADR-0141-outcome-contract.md) (`O-005`). **Nothing here is agreed.** It is written for review by Astra and Neon and then for the user. Nothing is built, and no fork file is changed.

v2 is built in pieces by several sessions ([sketch](v2-value-architecture-sketch.md), "How v2 would be built"). This document fixes what each piece gives the others. It does not reopen what is decided: the ten charter decisions and the masks are the sketch's ("the charter decisions", 12-10 and 12-11), and the source test's needs are its plan's ([v2-source-test.md](v2-source-test.md), "What must exist first"). A rule below is marked **decided** with its date, or **proposed** when this draft adds it.

Code facts are from four read-only readings of `main` at `92031ef` and the fork at `a56adb3c27` on 12-15. They were made by subagents and are not rechecked line by line.

## 1. Terms

- **An ask** is one question the engine puts to a seat: a player-controller callback, or one step inside a cast.
- **An option list** is what an ask offers. Each option has an identity that does not depend on how it prints: an entity, an ability key, a number, or a literal such as pass or none.
- **A row** is the stored record of one ask and its answer.
- **The answerer** of a row is one of four: the model, a handover, a fault, or nobody because the ask was forced.

## 2. The bridge (`O-007`, `O-008`, `O-067`, `O-068`)

### 2.1 Every ask is an option list

1. **One form covers every ask** (decided 12-09, the option scorer). An ask names its callback, its context (the host card, the ability key, the decision it belongs to and its place in that decision's sequence), a minimum, a maximum, whether it is optional, and its options. The answer is a sequence of picks or a number.
2. **No width is fixed on the wire or in the fork** (decided 12-11, decision 10). The three cuts the fork enforces today go: orderings above 12, damage windows above 12 and the history ring of 8.
3. **A number ask gives its legal range** (decided 12-11). The fork checks a number reply against the range and computes the legal maximum of X for each cast option, which it does not compute today.
4. **An ask carries its own record** (proposed). Today the bridge sends "the last record written", and a record that failed to write sends the one before it (`Obs.java`, `decInternal` and `lastDecForBridge`). In v2 an ask whose record cannot be written is a fault.

### 2.2 Who answers

1. **The model answers every ask by default** (decided 12-09 and 12-11: the handover list starts empty).
2. **A handover is a written serving switch.** It names a callback, the heuristic answers it by design, and every row it answers is stamped and counted. It is decided by a read with that surface's mask closed (decided 12-11).
3. **A fault is answered by the heuristic and stamped** (the user, 12-15). A fault is any ask the model should have answered and did not. The stock controller's answer for that callback is applied, the row carries `fault` and a reason, and nothing random is applied. The random echo goes, and with it the draw from the game's random stream that every single-pick, yes-or-no and number ask makes today before the server replies.
4. **The fault reasons are a closed list** (proposed): `server_decline`, `model_error`, `unfit` (the checkpoint has no fit record for the task), `unenumerated` (the fork has not built this callback's option list), `trivial_ask` (fewer than two options reached the server) and `record` (rule 2.1.4). A transport failure still poisons the bridge and voids the game, as today.
5. **A callback that is not yet enumerated is a fault, not a handover** (proposed). The handover list stays empty and means only deliberate switches. The callbacks with no traffic in 247,000 seat-games (the dice callbacks, the assist pair, the stickers and the like) cost nothing until a pool change makes them appear, and then the fault count names them.
6. **Faults are counted on both sides by callback and reason.** The store row carries the stamp. The server keeps a counter for each pair, the value and allocation asks included; today an error on those is not counted as a model error. The close packet and the analysis battery read the counters, not the log.
7. **A read or an iteration registers a ceiling on its fault rate** (proposed). Above it the read is suspended. The ceiling's value is set at v2's calibration.
8. **An answer the engine refuses is rolled back and asked again with that option closed,** as the recipe's re-ask does today. The row keeps the attempted answer beside the applied one, with the refusal's reason (decided 12-11, decision 9).

### 2.3 Asks that are not decisions

1. **An ask with one option, or none, never reaches the server.** It is stored as a counted non-decision (decided 12-11, decision 3). Today such asks fill the history ring.
2. **A priority ask that offers nothing but pass is skipped at the bridge,** counted, and stored with its observation so the value side keeps the position (the user's lean, 12-11, decision 5). Today the bridge sends it.
3. **The combat-damage error.** The lookahead reads' servers logged `assignCombatDamage: nothing to decide` once in each of three arms. The server raises it when a damage window arrives with fewer than two options or more than 12. Three causes are possible in code and none is confirmed: twelve blockers with trample make thirteen options; a record that failed to write sends the previous one; and the record's fallback path writes no options. Rules 2.1.2, 2.1.4 and 2.3.1 remove all three. The cause is read on the saved seeds after the upstream merge and is noted on `O-090`.

### 2.4 The masks

The masks are the project's own (the user, 12-11). A mask is the engine's legality. It never hides a legal option and it has no side effects.

1. **Each combination of optional costs is its own option of the cast** (decided 12-11, decision 2). The heuristic's `chooseOptionalCosts` is no longer asked for the seat. The ability key already tells a kicked copy from a plain one (`AbilityKey.java`, the `OPT:` suffix). A cost with a count (multikicker, replicate) is a number pick in the cast's sequence.
2. **Every alternative cost is offered beside the base cost.** At the current pin this is already so: the audit's "hidden when the base cost is payable" is not found in `ComputerUtilAbility.getOriginalAndAltCostAbilities`, which keeps every alternative. The contract states it so that it stays so.
3. **Payability is the project's own check, built on the payment's enumeration** (decided 12-11; registry `O-072`, not sized). An option is offered when some completion of its remaining picks can be paid. That includes X, a sacrifice or a target that changes the cost, which is the late-pricing class of ADR-0005 that today's scan tests with X at 0. Where the check is not exact, the engine's refusal and a rollback stand behind it, counted by reason.
4. **The mask reads no heuristic memory** (proposed; closes `O-068`'s question). Today the mask's scan runs the heuristic's auto-payer in test mode with no snapshot. It writes the tap, sacrifice and unpaid-cost sets and clears reservation sets on every scan, and it reads reservations that trigger heuristics wrote. Under rule 3 that path is not on the mask. How often it changed a mask is not measured and no longer needs to be.
5. **The auto-payer is the cross-check only.** It runs under a snapshot of the heuristic's memory and the scratch random stream, and its disagreements with the project's check are counted.
6. **Until `O-072`'s check exists, the present scan runs under the same snapshot** (proposed). `quietProbe` copies every memory set on each call, which is its cost. The standing rule's proof applies: a served read against a withheld one by `scripts/obs_diff.py`.
7. **A heuristic body that is not the applied answer runs under the snapshot.** That covers a cross-check and a shadow answer taken as an imitation label. An applied heuristic answer, a fault's or a handover's, writes memory as stock Forge does, and no mask reads it.

### 2.5 Declines

**An optional ask offers a `none` option wherever the engine accepts no answer** (decided 12-11, decision 8). The census wrapper already holds the engine's `isOptional` flag for the single-entity and zone-change picks and does not pass it on; 72.5% of library picks are optional. The build proves on a corpus that the engine accepts a null there for each callback it opens, as the stock controller's own effect classes return one.

### 2.6 Play or draw

**Play or draw is an ordinary two-option ask** (proposed). The engine asks `chooseStartingPlayer` before the mulligans, so the seat sees its deck and the opponent's commander and no hand. Today the wrapper only records it and the heuristic always plays first. In a four-player game it has as many options as players. At the first rung the heuristic's label is always "play", so imitation teaches that and later rungs can move it.

### 2.7 Targets, modes and costs with no callback

1. **Every targeting node is aimed by the one target ask.** The three generic choosers (`chooseTargetsFor`, `chooseNewTargetsFor`, `chooseTarget`) are bridged to it today. What is not: targets set inside `playSpellAbilityNoStack` and `playSaFromPlayEffect`, where the heuristic sets them with no hook. v2 hooks both. No pool replacement script carries a target (0 of 206 chains), so the first is small.
2. **A modal spell's modes are aimed by the model** (decided 12-10, decision 6; `O-067`). On the AI cast path no step sets targets after the modes are chosen, and the stack refuses the spell when a chosen mode needs one: 0.056 refused modal casts a seat-game of about 0.44. The human path has the missing step. It chooses modes, moves the spell to the stack, announces X, calls `setupTargets`, which asks `chooseTargetsFor` for each chosen mode that targets, and then pays. v2's cast path gains that step in that order, through the same target ask.
3. **The mode ask lists the engine's legal modes and nothing narrower.** The engine's own list already drops a mode that needs a target and has no candidate (`CharmEffect.makePossibleOptions`). The heuristic's mode gate and its probe are deleted, and with them the probe's partial restore of a spell's state, which is the fourth defect of `O-009`.
4. **A divided target is offered** (proposed). The targets are picked first and then an amount for each, as number asks whose range is what remains.
5. **A cost pick with no callback becomes an ask** (decided 12-11 with the masks). `AiCostDecision` chooses what to sacrifice, discard, exile or tap with no callback today. Each cost part with a real choice is a set pick in the cast's sequence. The silent decline of an unpayable trigger cost and the dropped mandatory trigger are counted by name.
6. **The rest of the heuristic's callbacks take one of five forms:** pick one, yes or no, pick a set, order a list, or pick a number. The [full audit](../ops/decision-surface-audit-full-2026-12.md)'s traffic table is the list. Its rows marked handover are in the model by decision 1. The two overloads that bypass the census and the three sticker methods are wrapped.

### 2.8 Stops

**Learnable stops are not in v2's first whole test** (the user, 12-15: fine to defer if they are not a big deal). A stop saves forward calls and shortens the game the trainer sees, and it adds no play the model cannot make by passing. About 163 of a seat's 271 priority asks a game are passes at windows with something to play. They are their own item for v2's scoping (`O-093`), sized when v2's throughput is measured. Rule 2.3.2 stores every position the seat was not asked at, so the labels exist.

### 2.9 What the build proves

- **The mask is zero-miss on a corpus** before a surface serves, with residual refusals counted by name (standing rule, ADR-0102).
- **Every probe is neutral in the random stream and the heuristic's memory,** by a served read against a withheld one (standing rule).
- **Refused modal casts fall to the refusals the engine still owes,** counted by reason, on a corpus of the size the audit used.
- **A coverage test runs from the engine's callback list to the model's tasks,** so a callback with no task is a named fault and not a silent heuristic answer. `O-080`'s test is its start.
- **Seat conventions pass a seat-swap test through the model's row space** for every new ask (standing rule, ADR-0116).

### 2.10 What waits on the upstream merge

Every rule above stands whatever the merge brings. The line at which each fork change lands waits on `O-074`: upstream moved `ComputerUtilMana.java` by 590 lines and `PlayerControllerAi.java` by 254 between the pin's base and 12-11, and those two files hold the cast path, the auto-payer and the choosers.

## 3. The store and the event record (`O-006`)

### 3.1 The frame

A game is one compressed frame of JSON lines, as today. v2's frame is a new schema version, and readers refuse a version they do not know.

| Record | Holds | Change from today |
|---|---|---|
| `game` | Format, pool, fork commit, seed, players, the caps of ADR-0141, the handover list, and which answerer each seat has | The caps and the handover list are new |
| `dec` | One ask: its callback, context, option list with identities, and the observation | The option list is kept for every ask, the heuristic's included; a forced ask is a compact row with no observation unless rule 2.3.2 asks for one |
| `ret` | The answer: who answered, the fault's reason, the attempted answer and the applied one | The answerer and the attempted answer are new (decision 9, `O-077`) |
| `ev` | One engine event between asks | New |
| `mark` | A fork point | Shuffles move to `ev` |
| `end` | The end kind, the cap's reason and the winner | The kind is written by the engine (ADR-0141) |

These are the fields the audit's count lacked (`O-066`): a row for each cost pick, the option list of each heuristic-answered ask, and the two overloads. The payment's amount is carried by its picks, since payment is asks in v2. A probe writes no row, so no probe flag is needed.

A frame's header carries the format and pool ids for every row in it, which is how the standing rule on explicit ids is met.

### 3.2 The event record

**The store keeps the engine's whole event stream** (the user, 12-10 23:50).

1. **The first source is the game's event bus.** Each game has one, and a subscriber runs on the game thread in the engine's own order. The shuffle mark already rides it. One subscriber is registered when the frame opens and writes an `ev` record for each event.
2. **The second source is the controller's reveal callbacks.** A reveal and a look fire no event. The engine tells each viewer through `reveal` and `notifyOfValue`, which the census wrapper already intercepts. Today it stores a count. In v2 it stores the cards' identities and the viewer.
3. **An `ev` record** holds the sequence position it falls at, a counter within the game, the turn and phase, the event's kind, its fields, and which seats may see the identities it names.
4. **Visibility is fixed when the event fires,** by the rule the snapshot uses for a hidden zone. The engine's events carry live card views and no statement of who may see them, and a view read later can show a different zone. A zone move is visible to a seat when the card is visible to it at either end. The full-visibility critic reads every event.
5. **A short written list of events is not stored:** the ones that only tell a screen to redraw and carry no content (`CardStatsChanged`, `PlayerStatsChanged`, `CombatChanged` and the fieldless ones). Text log lines are stored as text, since some effects leave no other trace.
6. **The bus has known gaps,** and a check finds the rest (proposed). A tap set directly (about 33 call sites), a zone reorder, a counter added with events off and the starting life fire nothing. The check replays the events between two consecutive snapshots of a game onto the first and compares the result with the second, field by field. Each unexplained change is counted by kind. A kind that matters gets an event at its choke point in the fork; one that does not is accepted by name.
7. **Only the mainline writes events at first.** A search copy is a new game with its own bus, so the mainline's subscriber does not hear it, and a fork frame's header says it holds none.
8. **Its size is not measured,** and cannot be at a desk: no store or log on disk holds events. The first fork commit after the merge is the subscriber, and a smoke of about 100 games reports events a game by kind and the frame's compressed size with and without them.

### 3.3 What the model reads

**The model's history is a filtered list of events, by turn** (the user, 12-10 23:50, in outline). The proposals below fill the outline in.

1. **The filter keeps what the seat may see and the snapshot cannot show.** That is: a spell cast and how it left the stack, an ability activated, attackers and blockers once combat has ended, a card that moved into a hidden zone after the seat saw it, a reveal or a look with what was seen, a shuffle, a scry or surveil with its counts, a mulligan, and each seat's answered asks.
2. **The window is the current turn and the one before it** (proposed). It holds what the opponent did on its turn and what the seat has done on its own. It has no count limit, since the ring of 8 is gone.
3. **An event is one token:** its kind, whether the seat or an opponent caused it, up to two cards, a number and how many turns ago. A card is given by its identity when the seat knows it.
4. **Event kinds are an enumeration the engine publishes,** as the callback names are, so the Python schema holds no Magic vocabulary.
5. **The window's length is measured in the same smoke** as the stream. A length the trunk cannot take is a counted truncation with a registered limit, never a silent cut.
6. **What was revealed and hidden again is not left to the window** (the user, 12-10). Whether it is carried as known cards in the observation or by the hidden-card head stays open as `O-075`. The store holds what either needs.

### 3.4 What the build proves

- **A replayed game reproduces its events,** since the tape replay compares every record that is not an answer line.
- **The stream explains the snapshots** to the count rule 3.2.6 reports.
- **A seat never reads an identity it may not see,** by a test that swaps the seats.

## 4. The model and the trainer (`O-009`, with `O-079`)

v2 trains a fresh network, so the model's definition is the list of what the loop keeps. Today the loop driver has 164 flags and the trainer 116. Of the driver's, 57 are set by the recipe of record and 86 belong to machinery v2 does not carry; of the trainer's, about 81 do.

### 4.1 The network

**v2's network is the scorer of the pilot** (`anvil/policy/scorer.py`; decided 12-10) with these changes.

1. **It reads ability text at every candidate** (decided 12-11, decision 7). Today it reads it at the stack and at surface options and not at priority candidates.
2. **No answer has a fixed width** (decided 12-11). Today the scorer inherits the old model's limits: 4 target slots, 12 set picks, 12 for a combat count, 18 number classes, 8 stack entries and 8 history records. A number is a candidate built from the number's own features, so no class table bounds it. What stays bounded is a batch's memory, as a registered limit whose breach is a counted fault.
3. **Payment is asks through the scorer** (decided 12-11, decision 1).
4. **Its history input is the event tokens of 3.3.**
5. **Its memory of earlier picks tells two assignments apart** (proposed, from Astra's review of 12-11). Today that memory is a sum of projections of the picks, so swapping the attackers assigned to two blockers leaves the same state. The requirement is the test: a swap gives a different state.
6. **It has three outputs.** The scorer answers every ask. The value head predicts the seat's expected score under ADR-0141. The allocation head says where a search is worth its cost; it is fitted on a frozen trunk when a search is to run, and it takes no loss in a run that trains with search off.
7. **The stop-gradient switches work.** The scorer sets `value_stopgrad` and `alloc_stopgrad` and reads neither, and it returns a zero allocation. In v2 a test shows the trunk's gradient from the value loss and from the allocation loss is exactly zero when each switch is set.
8. **The plan and schedule parameters leave.** The scorer's assembler still builds them and nothing reads them.
9. **A task is served only with a fit record** (standing rule, ADR-0104). The server reads the record and never infers a capability from the presence of parameters, which is how the old plan carry was switched on. A task without a record is the fault `unfit`.

### 4.2 The checkpoint's config

The config names the architecture and its sizes, the task list, the event kinds, the caps and the version of the outcome contract. The task list is checked against the engine's callback list by the coverage test of 2.9.

### 4.3 The loop

1. **v2's loop is a new driver and a new trainer** (proposed). `selfplay.py` and `rl.py` stay as they are, as the recipe of record that v2 is compared with (ADR-0139, decision 2). The trainer cannot train a scorer today, and removing 167 flags in place would break the reference's reproduction for no gain. The new loop reuses the harness, the fleet, the store and the run launcher.
2. **It keeps** generation with its opponents' mix and re-ask, the wall budget in one loop and one state file, the first-iteration gate, the guards on divergence and entropy with rollback, the rollout audit of the value head every iteration, and seeds for everything.
3. **It does not carry** the plan and schedule heads and their paired read, the drills and campaigns, the seed, sequence and follow labels, the soft targets, surface distillation and the payment drills. A search and its allocation fit belong to the engine source's rounds and not to the main loop.
4. **It always saves the optimiser's state.** The recipe of record runs without it, and a run that does not save it cannot be cloned.

### 4.4 The training sources' interface (`O-079`)

v2 trains its policy on one signal at a time from sources built to be swapped (the user, 12-10). The sketch's interface, a target over a window's options and a weight, does not carry a negative advantage or a two-option comparison (Astra, 12-11). The user's direction of 12-15 is an elegant and canonical form.

**A source hands the trainer an improved policy, and the trainer takes one step toward it** (proposed).

1. **The decision record** is what every source reads. It holds the game, seat and position; the ask and its option list with identities; each pick of the answer with the probability the generating network gave it; the attempted and the applied answer and who answered; the provenance the hard conventions ask for; and the game's end kind and the seat's score.
2. **A source returns, for each pick, a residual over that pick's options and a weight.** The residual is the source's improved policy minus the current policy on those options. It sums to zero, and it is zero on every option the source has no evidence about.
3. **The trainer's policy loss is one expression for every source:** the weighted sum over picks of the residual, held constant, times the scorer's scores, with its sign set so that descent raises the options the residual raises. Its gradient on the scores is the residual.
4. **The four cases.**
   - **The outcome.** The residual is the advantage times the difference between the pick taken and the current policy, with the importance ratio. This is the policy gradient exactly. A negative advantage moves the policy away from the pick, and no target distribution has to be invented for it.
   - **The engine.** The improved policy is the current one with its mass on the searched options redistributed by their values at a temperature. The residual is zero off the searched options.
   - **A two-option comparison** is the engine's case with two searched options, as the sketch says.
   - **Imitation,** the first rung, is the case where the improved policy is the teacher's whole distribution.
   - **The critic,** when one is eligible, is the engine's case with its own values.
5. **Every pick of one decision takes that decision's evidence,** which is the whole-decision form of today's recipe.
6. **The loss is divided by a constant of the recipe and never by a game's own length** (proposed). Today's trainer divides by the realised trajectory length, which the actions themselves change (Astra, 12-11).
7. **Regularisers are not sources.** An entropy floor and an anchor to a reference policy are registered with a recipe and are the same for every source that recipe names.
8. **Each source has a gradient test.** The outcome's residual equals the gradient of the policy-gradient loss, with negative advantages. The engine's equals the gradient of the divergence to its improved policy, with a partial set of searched options. Every residual sums to zero and is zero off its support.
9. **The value head has its own target,** the seat's score under ADR-0141 by the registered return, and is not a source.

### 4.5 What the source test asks of the build

- **Option identity in every reader of search rows** (`O-085`, `O-086`). v2's code joins a search row to an ask by the identity fields and never by label. Of the readers `O-086` names, only the allocation fit is on the source test's path, and it is rewritten on identity; the others reproduce M13 and are frozen. A test shows no v2 module imports the label join.
- **A rollout-truth holdout for the value head, as a routine.** Given a checkpoint and seeds it samples positions from that checkpoint's games, rolls each out, and labels it with the seat's mean score under ADR-0141. It needs the end kind in rollout records, which is fork work after the merge. Today's holdout rows are reusable as data; the reader is tied to the old network.
- **A run that can be cloned whole.** A run's state is one manifest of every file its next iteration reads: the checkpoint, the optimiser's state, the replay stores, the guards' baselines, the schedules and the wall used. Randomness is derived from the seed base and indices, as today. A clone command copies the manifest's files to a new run with a new salt. No such command exists today.

### 4.6 The instruments

- **`tuck_filled`** is fixed on `main`.
- **Model errors** are the counters of 2.2.6.
- **The gradient-norm rows** are measured on a whole batch, each term at the loss's own normalisation, with a bucket for every parameter family and a test that the buckets cover the network. Today they are read on the first segment of the first trajectory, where terms divided by a game's length sit beside whole-batch terms, and no bucket holds the scorer's own parameters.
- **The mode probe's restore** goes with the gate (2.7.3).

### 4.7 What this does not fix

The network's sizes, the learning rates, the return's λ, the opponents' mix and the first rung's data are the charter's and the calibration's. Whether the ordering and set surfaces keep a joint form is `O-083`.

## 5. What stays open

| Item | What it waits on |
|---|---|
| `O-072`, the project's own payability check | Its sizing; how the M9 enumerator handles cost reductions, restricted mana, convoke and delve |
| `O-075`, where revealed cards are carried | A decision, with the hidden-card head (`O-018`) |
| `O-066`, the store's missing fields | Building 3.1 at the boundary |
| `O-074`, the upstream merge | It comes before any fork work here |
| `O-093`, learnable stops | v2's measured throughput |
| The event stream's size and the window's length | The first fork commit after the merge |
| The cause of the combat-damage error | The saved seeds, after the merge (`O-090`) |
