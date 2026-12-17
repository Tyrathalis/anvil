# The v2 interface freeze: the files the fork, the network and the store build against

**Doc status:** living · written 2026-12-16 for [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), point 1, as Build 1's first step ([plan](m14-plan.md)). **This is the second draft, interface version 2, with the changes its review asked for.** Astra reviewed the first draft 12-16 and held that the sessions could not split on it ([review](../ops/gpt-v2-interface-review-2026-12-16.md)). An Opus instance attacked the second draft with code the same day and held that no session should start before three changes ([review](../ops/opus-v2-interface-review-2026-12-16.md)); the three are made in the files, and the section "The second draft's review" says what the fork now owes. The [contracts](v2-contracts.md) stay the prose; the files in `anvil/v2/contract/` are their executable form, and `tests/test_v2_contract.py` holds them together. Nothing in the fork is built against it but a prototype that only reads.

## What is frozen

| File | What it fixes | Held by |
|---|---|---|
| `wire.proto` | The bridge's wire schema: an envelope around store records | It compiles; the fork's copy is kept identical |
| `store.schema.json` | The six records of a game frame, schema version 4, with a closed list of an observation's fields | The fixture validates; a reader refuses another version |
| `callbacks.yaml` | Every engine callback and cost part: what v2 does with it, its pick form, its options' identity kinds, its task | A test against the engine's list at the pin |
| `events.yaml` | The event kinds: the engine bus's 60 and the 16 the fork adds | A test against the engine's list at the pin |
| `engine_callbacks.txt`, `engine_cost_parts.txt`, `engine_events.txt` | The engine's own lists at `08a27b571b`: 136 overridable controller methods, 40 cost parts, 60 event records | Written by `scripts/v2_engine_callbacks.py` from a jar |
| `__init__.py` | The reference reading: an option's identity and occurrence, a well-formed ask and answer, and the whole of a seat's input | 46 tests |
| `fixtures/frame.jsonl` | One hand-written frame of 45 records with every pick form, every answerer but a handover, an undone action and a shown card | The same tests |

The schema and the fixture are printed by two small programs kept outside the tree in `data/runs/v2-contract-gen/` (its README says which of the four there still reproduce their files); the checked-in files are the record. A change to any of them is a change to the interface. It bumps `INTERFACE_VERSION`, which the frame's header and the wire's hello both carry, and a worker and a server that disagree end the session.

## What the files settle that the contracts left open

Each of these is the session's choice of 12-16.

1. **The wire carries the store's records, byte for byte, and every one of them.** An ask sends every record written to the game's frame since the worker's last message, and its last record is the ask's own `dec`. A game's close sends the rest, ending in its `end`. Each message carries the place of its first record, the server answers with the count it holds, and a gap or a repeat makes the game void. The server therefore reads at serving time what a trainer reads from the store. This also meets contracts 2.1.4: an ask carries its own record.
2. **One Python class makes the whole of what a seat's policy is given** (`SeatView`): the ask with its options and conditions, the observation, the answers the seat gave, and the history. The fork writes the whole state with who knows what, and nothing is hidden in Java. Every field has a rule and a field with none raises. A reference to a card the seat may not see (`see`) is hidden wherever it stands: in an event, an option, a trigger's cause, a target or a stack entry. No card id of the engine leaves the class, because the engine gives ids out in the sorted order of a deck (`Match.preparePlayerZone`) and keeps a card's id through every zone. A card is named by an alias keyed on its id and on the count of times the seat lost sight of it (`sg`), so a card seen in a hand and later played face down is a new card to the seat that lost it. Cards first seen together take aliases in the order of what the seat sees of them, and cards that look alike by a draw seeded by the game. The count of asks across the seats and an action's id across the seats are not given; an action is named by its place among the actions the seat has seen, and another seat's action reaches the history when it commits. An ask's options are given in the order of their keys and not in the engine's. A label is never given.
3. **An option is its identity and, where two options share one, its occurrence.** The identity is one of six forms: an entity, a player, an ability (its key and its host), a number, a symbol in a vocabulary the engine publishes (a colour, a type, a card name), or a literal (pass, none, yes, no). The occurrence (`occ`) is what the engine holds that tells two such options apart: the card whose permission allows a play, the alternative and optional costs, the whole cost, the face, and a trigger's cause. It holds no engine object id; that is `eng`, for the fork and for diagnosis, and no seat's view carries it. In an order, options alike in everything stay apart by their place in the engine's order. Anywhere else they are one option and the fork merges them. The label is for people.
4. **The wire and the store name an ask by its callback and a step.** The task, which is the unit of a fit record and of the first rung's bars, is read from the catalogue. Tasks can be regrouped without touching the fork. The catalogue has 36 tasks today.
5. **There are five pick forms, and every answer is decoded one pick at a time by one function** (`open_picks`). A yes-or-no ask lists the two literals. A number ask gives a range and no options. Where the engine states a condition on a legal answer up front, the ask carries it (`cond`): a budget across the options is the one written so far. Where the engine judges an answer only whole, as it does an attack or a block, the ask is marked `whole`, a refused answer is undone and counted, and no pick is refused on its own. A generating network writes one log probability for each step of the decoder, the stop included (`decoder_steps`).
6. **A callback that is several choices is a sequence of asks, each with a step.** An attack is the set of attackers and then a defender for each attacker that has more than one. A block is one ask for each creature that can block, whose answer is the attackers it blocks. Combat damage and a divided target are number asks, one for each recipient but the last. A scry is the set kept on top and then an order. The declaration is validated whole and a refused one is undone.
7. **Each attempt of a play is an action with an id of its own.** A refused attempt ends in an `undo` mark and the next attempt is a new action whose asks carry the attempt's count.
8. **A row's answerer is one of six:** the model, a handover, a fault, coverage (a callback the catalogue does not enumerate), forced, or stock for a seat the heuristic plays. A forced ask and a skipped priority ask both read `forced`; the `dec` says which.
9. **The `end` record carries** the cause, the cap's or the stop's reason, the seats the engine marked as winners, the winner by the unique-winner rule, the turns, the priority grants, the loop guard's callback and streak, the counts of asks, and the faults by callback and reason (ADR-0141, decision 9).
10. **An event's field that names a card carries the seats that may know which card it is.** The view replaces it with a hidden marker for every other seat. An event the seat may not know of at all carries the same list on the event.
11. **A callback the engine reaches while it lists options or tests a cost is a probe and never an ask.** The engine asks the controller for cards to convoke or delve with and for a static ability to apply inside `CostAdjustment.adjust`, which runs for a test of whether a cost can be paid as well as for a payment. The stock option listing asks it for optional costs (`ComputerUtilAbility.getOriginalAndAltCostAbilities`). In 135 games with the model on one seat, 72% to 90% of these four callbacks' asks came straight before the same seat's priority ask. v2's fork answers a probe by a fixed rule, writes no record for it and counts it; the catalogue marks the three callbacks that are also real asks (`probed`). v2's option listing writes each combination of optional and alternative costs as an option (`occ`) and does not call the stock listing.
12. **An ability's key holds no engine id.** The key is a hash of the ability's canonical text, and the present text holds a card's id wherever the engine prints one: 28 of 3,308 texts in those 135 games stood under several keys that differ only by an id, one under 17. The fork strips every `(digits)` from the text before the hash. This is a rule for the fork's v2 key and is not yet built.

## What a seat knows of hidden cards (`O-111`)

**A seat's knowledge of a card has two levels, and the frame carries both.** A seat has *identified* a card when it knows the card is one of its owner's cards. It has *placed* a card when it also knows where the card is now. The user's direction of 12-16 is the reason for the first level: a seat knows its own decklist by default, as a player usually does, and a seat that does not learns it when it searches its library.

**A placed card is written in the observation with the seats that know it.** The field `vis` becomes a list of seats. It replaces the marker of three values (all, the controller, none), which could not name one opponent of several. A library card that some seat knows is written with its place from the top.

**A card a seat has identified and cannot place is written by name alone,** in the observation's `rest`: for a seat and an owner, the names in name order. It says the card is in one of the owner's places the seat cannot see, and nothing about which. The entry is marked `whole` when the seat has identified every card the owner owns; the names are then exactly what the hidden places hold.

**Whether a seat knows its decklist is a setting of the seat in the game record** (`knows_list`). When it is on, the seat has identified every card it owns from the first observation. It is on for every mode M14 runs. A mode that turns it off leaves the seat to learn its list from play, and no other part of the interface changes.

**The fork keeps the knowledge, beside the event subscriber,** because the same places in the engine disclose a card and move it. Today nothing does: a reveal reaches only the stock AI's memory, which is cleared at each end of turn and not at a shuffle, and the engine remembers one known top card a player.

A seat identifies a card in four ways.

- The setting above, at the game's start, for its own cards.
- The engine shows it: a reveal, a look, the seat's own scry or surveil, and a search of a library, which shows the searcher the cards the engine lets it look at: every card, the top four under a limit, or none.
- The seat sees it in a zone every seat sees.
- A standing permission to look holds.

**An identified card stays identified to the game's end.** A deck card does not leave its owner's cards. A token or a copy is not a deck card and is never in `rest`.

**A card stays placed through a move the seat can follow.** That is a move it sees by name, or a move from a place it knows: when the known top card of a library is drawn, the seat knows it in the hand.

A card stops being placed, and goes to the seat's `rest` for its owner, in three ways.

- Its library is shuffled, or the cards at its place are reordered unseen. A reorder of the top cards leaves a known bottom card placed. A card's place from the top is counted again whenever a card enters or leaves above it, and is lost when the seat cannot count how many did. A card the seat knew on top is still known to be in the deck.
- A card leaves its hand by a move the seat does not see by name. Every card the seat had placed in that hand goes, since any of them may be the one that left.
- A card is taken from its library at a place the seat does not know.

**`rest` lists a name as often as the seat can prove.** For the seat's own deck with the setting on that is every copy. For another owner it is the most copies of the name the seat has had placed at one time: two sightings of one name across a shuffle may be one card. The tracker therefore counts by what the seat saw, and never by the engine's ids.

**Nothing here is a guess.** "In the hand or on top" is not carried as such: the card is in `rest`, which says only that it is hidden. Sharper beliefs belong to the hidden-card head (`O-018`). The game's end counts how often a card stopped being placed in the second and third ways, so that head can be sized from the stores.

**What each build does with it.** The fork writes it (Build 1). The encoder gives a placed card the token of a visible card with its zone and its place, and gives the unplaced cards a form that Build 2 chooses: a token a card is the plain form and costs up to about 90 tokens an observation for a seat's own deck, and one pooled token an owner is the cheap form. A search copy keeps every placed card where it is and deals the hidden places from each owner's cards (Build 5); for a seat whose `rest` is whole, the deal for that owner is exact in content. Today's copy shuffles every library and redeals every other hand.

**Tests owed by Build 1:** a scenario for each way a card is identified, stays placed and stops being placed, one with the setting off in which a search makes the seat's own list whole, and the swap test of contracts 3.4 on real frames. The reference tests in this repository run the swap on the fixture.

## Card naming (`O-110`)

**The model names from the faces of the game's pool that pass the engine's test,** less any name the effect excludes, in name order, as symbols in the space `card`. The pool is the format's card list and is public. The engine's own candidate set is every face in its database, tens of thousands. The harness hands the worker the pool's name list. Where the engine gives an explicit list it is offered as given.

**The fork checks the answer,** which the engine does not: the effect takes any string. The stock answer for a land test is a nonland in the stores of 12-16: Lórien Revealed was named for `Land` (`promo-e4-avg5arm-s0`, `inv-0001`, game 27).

Seven cards of the pool name a card, all by the engine's test over the whole database, at 0.053 asks a seat-game in the audit and 0.031 in a sample of 648 seat-games of 12-16.

**The stock answer reads hidden cards.** For six of the seven it reads the opponent's library, every card the opponent owns, or the opponent's decklist, and for Demonic Consultation the seat's own library. So the swap test of ADR-0144, point 33, is expected to fail for naming.

**What a seat knows is what fixes this, and not a rule about naming.** With the section above, the seat's view holds what a player would name from: its own unseen cards, and each opponent's cards it has seen and lost sight of. The fork's rule for Demonic Consultation reads the seat's own `rest` in place of its library. The line that names a card outside the library to exile it all needs the `rest` to be whole, and does not fire otherwise.

**The blind teacher** reads the seat's view and the candidates and draws nothing from the random stream. Where the fork has a rule for the card, the rule runs on the view. Otherwise it names the first candidate found in this order:

1. a card the seat has placed in an opponent's hand;
2. an opponent's commander;
3. a card in the seat's `rest` for an opponent, the higher mana value and then the name breaking a tie;
4. the card owned by an opponent that the seat has seen most often in public zones, by the same tie;
5. the first candidate by name.

**The first rung imitates the blind teacher** in place of a handover ([ADR-0145](../decisions/ADR-0145-naming-teacher-and-own-decklist.md), the user, 12-16). The teacher does not peek, so the model holds a fit record for naming and later rungs can move it. The swap test is run on the teacher.

## What is not frozen

- **The steps inside a payment.** The catalogue has one, the mana source, and the fork extends it with the payability check (`O-072`). A new step is a catalogue row and no wire change.
- **Seventeen cost parts are unread.** Their forms are marked so, a test counts them, and Build 1 leaves none.
- **The 16 added event kinds** are the session's reading of contracts 3.2.3 and 3.2.4. The stream's two checks confirm or correct them.
- **The six bus kinds marked not stored,** by the same checks.
- **The grouping of tasks.**
- **The encoder's form for a seat's unplaced cards,** which Build 2 chooses.
- **The value and allocation messages,** which Build 5 owns.
- **The caps' values and the stops' list,** which the calibration and the first rung set. The schema fixes only where they are written.

## The second draft

Astra's review of the first draft named six areas ([review](../ops/gpt-v2-interface-review-2026-12-16.md), with the session's check table). The user's direction of 12-16 was to write the second draft against a running fork, to take the six with two limits, and to settle identical options by what the engine holds. The fork side is a prototype that only reads: the worktree `../forge-v2`, branch `v2-freeze-proto`, behind the flags `-Danvil.v2.occ=1` and `-Danvil.v2.ev=1`. The figures below are from its runs of 12-16, 240 games with both seats the heuristic, unless a line says otherwise.

| Area | What the second draft does | Measured | Still owed |
|---|---|---|---|
| 1. Identity of an occurrence | An option is its identity and its occurrence (point 3 above) | Of the 103 trigger-order asks, of 766, that held two options with one entity and key, a trigger's cause separates 101. The other two hold one trigger twice on one card with one cause, and take the ordinal. Of 6,641 such priority asks, of 91,063, the occurrence separates 16; the other 6,625 are one cast listed twice by a double expansion of cast permissions, and are merged | The fork's merge, and a count on model seats |
| 2. The whole input | `SeatView` (point 2 above), with a test that moves every hidden card, every engine id and every label and finds the seat's input unchanged | The observation's fields in real frames are the ones the class lists: 17 of a card, 8 of a player, 6 global, 5 of a stack entry | Face-down cards' public values; the rules for zones beside hand and library; the sideboard |
| 3. Legal answers | A budget across options, and `whole` for an answer the engine judges whole (point 5 above) | None | The engine's other up-front conditions, found when the controller is written; an early stop on a discard; a combat-damage answer that defers an attacker is not offered |
| 4. The records | One log probability a decoder step; a decision must carry an observation; the heuristic may not answer the model's seat unwritten | None | The answer as tried beside the answer as applied; the `end` record's reading by `anvil.outcome`, the one module allowed to read it (ADR-0141); provenance fields on the game record |
| 5. The wire's tail | A record cursor, and a close that carries the rest (point 1 above) | None | Restart, drain and a deadline's expiry in words; concurrent games on one session |
| 6. Hidden cards | A search shows what the engine lets the searcher see. A reorder of the top cards ends the place of those cards only. `rest` lists a name as often as the seat can prove, which for an opponent's card is the most copies it has identified at one time | None | The tracker, its scenarios, and constrained dealing for a search copy |

**The two limits the user set.** A legal-answer mask at every pick is not written for combat: the engine judges a declaration whole. A callback with no traffic keeps the heuristic's answer, counted as coverage: none of the 19 was called in 648 seat-games of `promo-e4-avg5arm-s0`.

**The events on real frames.** The bus posts 5,386 records a game against 1,211 asks, and 47 of its 60 kinds fired. `Zone`, `CardStatsChanged` and `PlayerStatsChanged` are 2,354 of them and 64% of the event bytes; each says that something changed and not what. With every kind stored, events are 15.8% of a raw frame. Which kinds are stored and which are history is not changed in this draft and is decided on these figures with the fork's subscriber.

**Catalogue rows the review corrects, not yet changed:** an optional trigger's acceptance (`playTrigger`), optional costs on a cast from an effect (the 23.8 `chooseOptionalCosts` asks a seat-game in the stores are the stock option listing's own calls and not such casts; point 11), `playTriggerTargets`, a fork surface with traffic and no row, attack and block as more than sets, and the 17 unread cost parts, whose classification by Astra the session has not checked.

## The second draft's review

An Opus instance attacked the second draft with code on 12-16 ([review](../ops/opus-v2-interface-review-2026-12-16.md), with the session's check table; its programs are in `data/runs/opus-2026-12-16-v2-interface-draft2/`). It held that no session should start before three changes. The table says what was changed in the files and what the change now asks of the fork.

| Finding | Changed in the files | The fork owes |
|---|---|---|
| The engine calls the controller while it lists options and tests costs | Point 11; three catalogue rows marked `probed` | A mark around option listing and payability tests, a fixed answer for each probe, a count, and an option listing of its own |
| A hidden card's name reached a seat through an option's cause and a stack entry | `SeatView` hides by `see` everywhere; the schema types a cause's reference; `check_frame` refuses a card the seat is not shown that is named with no `see` | `see` on every card reference outside an option's identity |
| An alias followed a card through places the seat could not | The alias is keyed on the id and `sg`; cards first seen together are ordered by what is seen, alike cards by a seeded draw | `sg`, counted by the hidden-card tracker |
| The count of asks and the action id crossed the seats | Neither is given; another seat's action is held until it commits | Nothing |
| Open fields carried engine ids | `cho` is aliased; an option's features and a cause's reference are closed lists in the schema | Point 12 |
| A budget could lead the decoder to a dead end | `open_picks` offers a pick only if the answer can still be finished; an exhaustive test over small budgets | Nothing |
| An ask with nothing to choose, and a game stopped at an open ask, were refused | An empty forced set is accepted whatever the row's form; a stopped game may end on one open ask | The empty set written for such an ask |
| A seat did not see its own face-down permanent | `sees` includes the controller | Nothing |

**Not changed, and owed to the session that writes the store's checks.** `check_frame` still accepts 30 of the 45 broken frames in the review's mutation program, against 37 before the changes: an `end` record that disagrees with the frame, an undo mark of the wrong seat, an attempt count that does not rise, an event that names an ask or an action that does not exist, a hand count that disagrees with the hand's cards, two cards with one id, a `rest` entry for a placed card, and others the review lists. `_count_sets` takes time exponential in the options when a budget cannot be met. A teacher's set has no order of its own, and the trainer sorts its picks by the view's places.

**Accepted as a loss.** A seat that knows a card is one of the top two, and not which, holds a certainty the format cannot write. The format keeps placed and identified only.

**What the review's exact comparison cannot show.** Two cards that look alike when first seen take their aliases by a draw. Two frames that differ only in which of the two is which therefore give a seat inputs that differ in the aliases and carry nothing: the draw is seeded by the game and not by the cards.

## At a fork bump

`uv run python scripts/v2_engine_callbacks.py --jar <jar> --commit <commit>` rewrites the three engine lists. The tests then fail on any callback whose name or parameter types changed, and on any cost part or event whose name or field names changed, and the catalogue is edited until they pass. They do not hold a return type or what a callback does. Upstream changed one callback's signature at the merge of 12-15.
