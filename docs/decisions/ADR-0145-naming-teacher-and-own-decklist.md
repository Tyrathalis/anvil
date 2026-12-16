# ADR-0145: Card naming is imitated from a teacher that does not peek, and a seat knows its own decklist

- **Date:** 2026-12-16
- **Status:** accepted (the user, 2026-12-16)
- **Amends:** ADR-0144 (point 33)
- **Design-doc anchor:** new ([v2-interface.md](../design/v2-interface.md), "What a seat knows of hidden cards" and "Card naming")

## Context

ADR-0144, point 33, made card naming conditional. Naming was to be imitated only if a test that swaps the hidden cards showed the heuristic's label does not lean on them, and served by a blind fallback, as a handover in writing, where it does.

The interface freeze read the stock chooser at the pin `08a27b571b`. For six of the pool's seven naming cards it reads the opponent's library, every card the opponent owns or the opponent's decklist, and for Demonic Consultation the seat's own library. That is a reading and not a run of the swap test. Astra's review of 12-16 read the same code and agrees ([review](../ops/gpt-v2-interface-review-2026-12-16.md), section 8). So the handover would be what serves naming, and the model would hold no fit record for it.

The freeze also raised what a seat knows of its own deck. Without its own list, a teacher that does not peek has nothing to name for Demonic Consultation but an opponent's card, and the spell then exiles the seat's own library.

## Decision

1. **In the first rung the model imitates the blind teacher's label for card naming.** The teacher reads the seat's view and the candidates and nothing else. Naming is not handed over. The swap test of point 33 is still run, on the teacher in place of the stock chooser, and the teacher must pass it.
2. **A seat knows its own decklist by default.** It is a setting of the seat in the game record, on for every mode M14 runs. It gives the seat the cards it owns and never a library's order. A seat with the setting off learns its list from play, a search of its library included.
3. **The setting is a mode and not a rule of the interface.** A later mode may turn it off, for a seat that is to work its list out.

The user decided 2 and 3 on 12-16, and accepted 1 as the session's recommendation the same day.

## Consequences

- The first rung's bar for naming is agreement with the blind teacher. Naming is 0.031 to 0.053 asks a seat-game, so the bar is read on few asks and its interval is wide.
- The blind teacher is written in the fork with the controller (Build 1). Its order of preference and the rule for Demonic Consultation are in the freeze's note and go through the freeze's second draft with the rest (`O-116`, `O-110`).
- The encoder carries a seat's unseen cards (Build 2). One token a card adds up to about 90 tokens an observation for a seat's own deck; the form is Build 2's to choose.
- `O-115` closes.
