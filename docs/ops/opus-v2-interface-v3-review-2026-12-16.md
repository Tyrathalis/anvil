# An Opus instance's review of the v2 interface freeze at version 3 (2026-12-16)

The commit reviewed is `e8d29da`: [v2-interface.md](../design/v2-interface.md), `anvil/v2/contract/` at interface version 3, `scripts/v2_frame_check.py`, and the 240 real frames of `data/runs/v2-frame-final-20261216-220456`. The user asked for it the same evening, as a second pass from another direction, knowing an Opus instance is a nearer relative than Astra or Neon. It was a subagent of the session, run for 32 minutes with command access, told to find a leak the swap does not catch, a weakened reader the swap passes, and a card the tracker wrongly marks visible. It wrote only in `data/runs/opus-2026-12-16-v2-interface-v3/`, where its report (`report.md`) and its 22 programs are kept.

**Verdict as given:** the three sessions may split on version 3 after two changes. No engine-printed string and no event that only says a hidden card changed may reach a seat. The swap must break equality between hidden things and not only change their values.

**The session's reading:** the verdict held, and the two changes are made the same night as interface version 4. Every finding the session checked reproduced. One suggested change was wrong and is not made (finding 9, below). The review's main result is about the freeze's own proof: "480 of 480 seat-games" passed five readers that leaked.

## The session's checks

| Finding | Check | Result |
|---|---|---|
| 1. `CardStatsChanged` gives a seat a marker for each hidden card whose stats changed: 28,460 references into the other seat's hand in 240 games | Counted on 40 games: 37,538 of 44,382 `CardStatsChanged` events hold a reference hidden from a seat | Holds. Fixed in the reader: only a kind marked `hid` in `events.yaml` keeps a hidden card's marker (the note's point 17) |
| 2. `Value.value` is printed text with both lobby names, which hold the deck ids, in 40 of 240 games | 10 of 429 `Value` events in 40 games read "Heur(1)-dc-864203 picked Heur(2)-dc-863947" | Holds. Fixed: `value` is a text field, and what a reader is given is `val` (point 18) |
| 3. Engine ids reach a seat inside card names: 40,396 strings in 240 games | 473 asks and events in 12 games hold a name like "Siphon Insight (177)'s Effect" | Holds. Fixed in the prototype, and the instrument now scans every seat's input for one |
| 4. The swap passes five weakened readers that read which hidden things are equal | The review's `weak.py` read; its five weakenings added to `--self-test` and run before and after | Holds. Fixed: the remake gives every hidden occurrence a value of its own. All five are now caught, with three more the session added |
| 5. Aliases follow the engine's order of a list inside an event: 64 of 64 shown hands of three or more cards are in the order the cards entered the hand | Not recounted. Reproduced as a test: a `Shown` list reversed moved the aliases | Holds. Fixed: cards first met in an event take aliases by the observation's rule, and a list of cards reaches the seat in alias order (point 19) |
| 6. A `Zone` event names a card with the knowledge from before its move: 5 seat-moves in 240 games | The review's `zone_vs_move.py` adapted as a check. It fired 266 times in 12 games as first written, which counted a card's earlier hidden move against its later public one; corrected to pair each `Zone` event with the next move of its card | Holds. Fixed in the prototype: a zone's own events are written after the move is taken. The corrected check finds none in 240 new games |
| 7. A `Shown` event hides a card from the seat it is shown to: 85 references in 240 games. 3 of 49 cards revealed from a library and put into the owner's hand are lost to the seat that saw them | The first part reproduced by a new `check_frame` rule on the old frames (1 in 12 games) | The first part holds and is fixed in the prototype and held by `check_frame`. The second part is not checked and not fixed (`O-122`) |
| 8. The tracker keeps a library card through a search it could not see | Not checked; the review read it from code and found no instance | Open (`O-122`) |
| 9. Points 13 and 14 disagree: `check_frame` accepts an ability option whose host the seat never met and `SeatView` raises on it, leaving the view half made | Reproduced as a test | Holds. Fixed otherwise than the review asked: see below |
| 10. Two stack entries alike in everything but the engine's stack id, in 1,202 observations; spell copies not marked as tokens; an ability activated from a hand hides its card while the stack names its key; 14 asks counted and not written | Not checked | Open (`O-122`, `O-120`); the unwritten asks are in the note |
| The note's counts | The review recounted them | All hold |

## What was done otherwise than the review asked

**Finding 9.** The review proposed that point 14 exempt an ability's host, on the ground that an ask has one host. An ask has one host; its options each have their own. The two swap failures that point 14 came from were exactly that: three copies of a spell, each an ability option with a host of its own that the seat had never met. The exemption would bring them back. What is done is the other half of the finding. `check_frame` now runs the reader for every seat and reports a refusal as a fault of the frame, so the store's checker and the trainer cannot disagree. The refusal is a typed error, `Refusal`, raised before the view takes anything from the record. The note says what a reader does with one.

**Finding 5.** The review's fix covered the aliases. The list itself still reached the seat in the engine's order, so the reader now also gives a list of cards in alias order.

## What the stronger swap found in the reader

The remake as the review wrote it turns an event's lists round. The reader's tie between cards that look alike is a draw seeded by the game, and the draw went with a card's place in the whole list. Turning a list round then moved the draw of two alike cards that the next observation tells apart by their places in a library. A seat that does not know the draw learns nothing from it, so this was not a leak, but the input was not the same. The reader now puts the cards in the order of what the seat sees before it draws, so a draw meets only the order of alike cards among themselves, and the remake keeps that order.

## Not done

- **The tracker.** Findings 7 (second part) and 8, the token moves hidden in their own `CardChangeZone`, and spell copies. They are the tracker's scenarios, owed with its tests (`O-122`).
- **New games for the scenarios the 240 lack.** Face-down permanents and a search of a library another seat had placed.
- **The stack's twins.** No real frame holds an option in the stack's namespace (`O-119`).
