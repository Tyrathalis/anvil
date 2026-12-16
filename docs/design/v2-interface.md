# The v2 interface freeze: the files the fork, the network and the store build against

**Doc status:** living · written 2026-12-16 for [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), point 1, as Build 1's first step ([plan](m14-plan.md)). **It is a first draft by one session. Astra reviewed it 12-16 and holds that the sessions cannot split on it yet ([review](../ops/gpt-v2-interface-review-2026-12-16.md)); the section "What the review found" lists what a second draft settles.** The [contracts](v2-contracts.md) stay the prose; the files in `anvil/v2/contract/` are their executable form, and `tests/test_v2_contract.py` holds them together. Where a file settles something the contracts left open, this document says so and marks it as the session's. Nothing in the fork is built against it yet. Its facts about the fork's code are from two read-only subagent readings of the pin on 12-16 and the session's own dump of the jar's class lists; they are not rechecked line by line.

## What is frozen

| File | What it fixes | Held by |
|---|---|---|
| `wire.proto` | The bridge's wire schema: an envelope around store records | It compiles; the fork's copy is kept identical |
| `store.schema.json` | The six records of a game frame, schema version 4 | The fixture validates; a reader refuses another version |
| `callbacks.yaml` | Every engine callback and cost part: what v2 does with it, its pick form, its options' identity kinds, its task | A test against the engine's list at the pin |
| `events.yaml` | The event kinds: the engine bus's 60 and the 16 the fork adds | A test against the engine's list at the pin |
| `engine_callbacks.txt`, `engine_cost_parts.txt`, `engine_events.txt` | The engine's own lists at `08a27b571b`: 136 overridable controller methods, 40 cost parts, 60 event records | Written by `scripts/v2_engine_callbacks.py` from a jar |
| `__init__.py` | The reference reading: an option's identity, a well-formed ask and answer, and what a seat may see | 22 tests |
| `fixtures/frame.jsonl` | One hand-written frame of 45 records with every pick form, every answerer but a handover, an undone action and a shown card | The same tests |

A change to any of them is a change to the interface. It bumps `INTERFACE_VERSION`, which the frame's header and the wire's hello both carry, and a worker and a server that disagree end the session.

## What the files settle that the contracts left open

Each of these is the session's choice of 12-16.

1. **The wire carries the store's records, byte for byte.** An ask sends every record written to the game's frame since the worker's last message, and its last record is the ask's own `dec`. The server therefore reads at serving time what a trainer reads from the store. This also meets contracts 2.1.4: an ask carries its own record.
2. **One Python function decides what a seat may see** (`view_obs`, `view_events`). The fork writes the whole state with who knows what, as it does today for the observation, and nothing is hidden in Java. Serving and training cannot disagree about the information set, because they share the function.
3. **An option's identity is one of six forms:** an entity, a player, an ability (its key and its host), a number, a symbol in a vocabulary the engine publishes (a colour, a type, a card name), or a literal (pass, none, yes, no). No two options of an ask share an identity. The label is for people, and `option_index` refuses a row that has a label and no identity.
4. **The wire and the store name an ask by its callback and a step.** The task, which is the unit of a fit record and of the first rung's bars, is read from the catalogue. Tasks can be regrouped without touching the fork. The catalogue has 36 tasks today.
5. **There are five pick forms, and every answer is decoded one pick at a time by one function** (`open_picks`). A yes-or-no ask lists the two literals. A number ask gives a range and no options.
6. **A callback that is several choices is a sequence of asks, each with a step.** An attack is the set of attackers and then a defender for each attacker that has more than one. A block is one ask for each creature that can block, whose answer is the attackers it blocks. Combat damage and a divided target are number asks, one for each recipient but the last. A scry is the set kept on top and then an order. The declaration is validated whole and a refused one is undone.
7. **Each attempt of a play is an action with an id of its own.** A refused attempt ends in an `undo` mark and the next attempt is a new action whose asks carry the attempt's count.
8. **A row's answerer is one of six:** the model, a handover, a fault, coverage (a callback the catalogue does not enumerate), forced, or stock for a seat the heuristic plays. A forced ask and a skipped priority ask both read `forced`; the `dec` says which.
9. **The `end` record carries** the cause, the cap's or the stop's reason, the seats the engine marked as winners, the winner by the unique-winner rule, the turns, the priority grants, the loop guard's callback and streak, the counts of asks, and the faults by callback and reason (ADR-0141, decision 9).
10. **An event's field that names a card carries the seats that may know which card it is.** The view replaces it with a hidden marker for every other seat. An event the seat may not know of at all carries the same list on the event.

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

- Its library is shuffled or reordered unseen. A card the seat knew on top is still known to be in the deck.
- A card leaves its hand by a move the seat does not see by name. Every card the seat had placed in that hand goes, since any of them may be the one that left.
- A card is taken from its library at a place the seat does not know.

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

## What the review found

Astra's review of 12-16 holds that the sessions cannot split on this draft, and the session's checks agree ([review](../ops/gpt-v2-interface-review-2026-12-16.md), with the check table). A second draft settles these six before any session builds on the files.

1. **Identity of an occurrence.** Two options of one ask share an entity and an ability key in about 5% of priority asks and a fifth of trigger-order asks in the stores of 12-16. Two triggers of one permanent for two causes are the plain case. An option needs a reference to the occurrence the engine holds, beside the ability's key. A card's id is given out in the sorted order of its deck, so the network takes an id as an alias in the seat's view and never as a number.
2. **The whole of what the model is given.** The draft's view covers the observation and the events. The ask itself is not projected: its labels, its subject, its bounds and the order of its options can each carry hidden state. One projection gives the whole input, by a list of fields allowed and not by a list removed.
3. **Which answers are legal.** The five forms give a count and not the engine's conditions: a budget across modes, an early stop, a decline, a null. Each pick needs the options open after it from the engine, or another ask.
4. **The records.** A decision's context, the answer as tried and as applied, a probability for each step of the decoder with the stop, and an end record that the outcome accounting can read without the harness's own file.
5. **The wire's tail.** The records after a game's last ask never reach the server. A game needs a cursor over its records, and a close that carries the rest.
6. **Knowledge of hidden cards.** A search can be limited. A reorder of the top cards leaves the bottom known. Two sightings of one name across a shuffle are not two copies, so `rest` has to carry what is guaranteed and no more.

The review also corrects catalogue rows (an optional trigger's acceptance, optional costs on a cast from an effect, the order of costs, attack and block as more than sets, damage that can be deferred) and classifies the 17 unread cost parts; those were not all checked by the session.

## At a fork bump

`uv run python scripts/v2_engine_callbacks.py --jar <jar> --commit <commit>` rewrites the three engine lists. The tests then fail on any callback whose name or parameter types changed, and on any cost part or event whose name or field names changed, and the catalogue is edited until they pass. They do not hold a return type or what a callback does. Upstream changed one callback's signature at the merge of 12-15.
