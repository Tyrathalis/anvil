# The v2 interface freeze: the files the fork, the network and the store build against

**Doc status:** living · written 2026-12-16 for [ADR-0144](../decisions/ADR-0144-m14-charter-amendments.md), point 1, as Build 1's first step ([plan](m14-plan.md)). **It is a first draft by one session and has not been reviewed.** The [contracts](v2-contracts.md) stay the prose; the files in `anvil/v2/contract/` are their executable form, and `tests/test_v2_contract.py` holds them together. Where a file settles something the contracts left open, this document says so and marks it as the session's. Nothing in the fork is built against it yet. Its facts about the fork's code are from two read-only subagent readings of the pin on 12-16 and the session's own dump of the jar's class lists; they are not rechecked line by line.

## What is frozen

| File | What it fixes | Held by |
|---|---|---|
| `wire.proto` | The bridge's wire schema: an envelope around store records | It compiles; the fork's copy is kept identical |
| `store.schema.json` | The six records of a game frame, schema version 4 | The fixture validates; a reader refuses another version |
| `callbacks.yaml` | Every engine callback and cost part: what v2 does with it, its pick form, its options' identity kinds, its task | A test against the engine's list at the pin |
| `events.yaml` | The event kinds: the engine bus's 60 and the 16 the fork adds | A test against the engine's list at the pin |
| `engine_callbacks.txt`, `engine_cost_parts.txt`, `engine_events.txt` | The engine's own lists at `08a27b571b`: 136 overridable controller methods, 40 cost parts, 60 event records | Written by `scripts/v2_engine_callbacks.py` from a jar |
| `__init__.py` | The reference reading: an option's identity, a well-formed ask and answer, and what a seat may see | 22 tests |
| `fixtures/frame.jsonl` | One hand-written frame of 45 records with every pick form, every answerer, an undone action and a shown card | The same tests |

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

## Known cards in the observation (`O-111`)

**A card a seat knows in a zone that is hidden from it is written in the observation with the seats that know it.** The field `vis` becomes a list of seats. It replaces the marker of three values (all, the controller, none), which could not name one opponent of several. A library card that some seat knows is written with its place from the top.

**The fork keeps the knowledge, beside the event subscriber,** because the same places in the engine disclose a card and move it. Today nothing does: a reveal reaches only the stock AI's memory, which is cleared at each end of turn and not at a shuffle, and the engine remembers one known top card a player.

A seat comes to know a card in three ways.

- The engine shows it: a reveal, a look, a search of a library, the seat's own scry or surveil.
- The seat sees it go there by name, as when a permanent returns to a hand or a card is put on top of a library face up.
- A standing permission to look holds.

**Knowledge follows a card through a move the seat can follow.** That is a move it sees by name, or a move from a place it knows: when the known top card of a library is drawn, the seat knows it in the hand.

Knowledge ends in four ways.

- The card enters a zone where every seat sees it, and nothing is left to carry.
- Its library is shuffled or reordered unseen.
- A card leaves its hand by a move the seat does not see by name. Every card the seat knew in that hand is dropped, since any of them may be the one that left.
- A card is taken from its library at a place the seat does not know.

**Only certain knowledge is carried in M14.** A card that is "in the hand or on top" belongs to the hidden-card head (`O-018`). Each drop of the third and fourth kind is counted at the game's end, so that head can be sized from the stores.

**Three builds read it.** The fork writes it (Build 1). The encoder gives a known card the token of a visible card, with its zone and its place (Build 2). A search copy keeps every card its seat knows where it is and deals the rest (Build 5); today's copy shuffles every library and redeals every other hand.

**Tests owed by Build 1:** a scenario for each way knowledge starts, follows and ends, and the swap test of contracts 3.4 on real frames. The reference test in this repository runs the swap on the fixture.

## Card naming (`O-110`)

**The model names from the faces of the game's pool that pass the engine's test,** less any name the effect excludes, in name order, as symbols in the space `card`. The pool is the format's card list and is public. The engine's own candidate set is every face in its database, tens of thousands, and the two decklists would tell the seat the opponent's deck. The harness hands the worker the pool's name list. Where the engine gives an explicit list it is offered as given.

**The fork checks the answer,** which the engine does not: the effect takes any string. By reading and not by a run, the stock answer for a land test can be a nonland name.

Seven cards of the pool name a card, all by the engine's test over the whole database, at 0.053 asks a seat-game.

**The stock answer reads hidden cards.** For six of the seven it reads the opponent's library, every card the opponent owns, or the opponent's decklist, and for Demonic Consultation the seat's own library. So the swap test of ADR-0144, point 33, is expected to fail for naming, and the blind fallback is what serves.

**The blind fallback** reads the seat's view and the candidates, draws nothing from the random stream, and names the first candidate found in this order:

1. a card the seat knows in an opponent's hand;
2. an opponent's commander;
3. the card owned by an opponent that the seat has seen most often in public zones, the higher mana value and then the name breaking a tie;
4. the first candidate by name.

**Two points are open and are the user's.**

- **Whether a seat may be taken to know its own decklist,** as a player does, and never a library's order. The fork's rule for Demonic Consultation reads the seat's own library. Without it the fallback names an opponent's card and the spell exiles the seat's library.
- **Whether the first rung imitates the blind fallback** in place of a handover. The fallback is a teacher that does not peek, so the model would hold a fit record for naming and later rungs could move it. ADR-0144 says a handover.

## What is not frozen

- **The steps inside a payment.** The catalogue has one, the mana source, and the fork extends it with the payability check (`O-072`). A new step is a catalogue row and no wire change.
- **Seventeen cost parts are unread.** Their forms are marked so, a test counts them, and Build 1 leaves none.
- **The 16 added event kinds** are the session's reading of contracts 3.2.3 and 3.2.4. The stream's two checks confirm or correct them.
- **The six bus kinds marked not stored,** by the same checks.
- **The grouping of tasks.**
- **The value and allocation messages,** which Build 5 owns.
- **The caps' values and the stops' list,** which the calibration and the first rung set. The schema fixes only where they are written.

## At a fork bump

`uv run python scripts/v2_engine_callbacks.py --jar <jar> --commit <commit>` rewrites the three engine lists. The tests then fail on any callback, cost part or event the merge added, dropped or changed, and the catalogue is edited until they pass. Upstream changed one callback's signature at the merge of 12-15.
