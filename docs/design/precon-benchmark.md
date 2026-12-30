# The precon benchmark

**Doc status:** living · the benchmark's rules and reads for two players (`O-070`). Its decisions are [ADR-0140](../decisions/ADR-0140-precon-benchmark-pins.md)'s. The held-out read is the user's of 12-19 and 12-29. The four-player track is not scoped.

The benchmark is Commander played with preconstructed decks as they were printed. It asks how well a player pilots decks that anyone can buy, and how well it does with decks it has not met.

## The decks

- **178 decks of 2011 to 2026,** each of 100 cards with one commander or two. They are pool `869c95f1` under `data/pool/precon/`, with 6,586 unique cards.
- **No ban list applies.** Trade Secrets (Political Puppets) and Dockside Extortionist (Mystic Intellect) are played, though Forge's Commander list bans them.
- **Three tiers, each holding the ones before it:** 46 decks to 2020, 113 to 2023, and all 178. A result names its tier.
- **18 decks are held out of all training,** six from each era, by a rule with no seed in it (`anvil.pool.precon.holdout`). The other 160 train.

## The two-player rules

They are Forge's Commander rules for two players. Where this text and the engine at the fork's pin differ, the engine is right. The lines were read at `3467b99915`.

| Rule | Two-player track |
|---|---|
| Starting life | 40 |
| Losing | 0 life, 10 poison counters, drawing from an empty library, 21 combat damage from one commander, or a card that says so |
| Who starts | One player is drawn at random and chooses to play first or second |
| The first turn | The player who goes first skips that turn's draw |
| Mulligan | London: draw seven, then put one card on the bottom for each mulligan taken. The first is not free, as it is with three players or more |
| Hand | Seven at the end of a turn |
| Match | One game, with no sideboard |

**Two limits are ours and not Magic's.** A game that reaches turn 52, or 1,650 priority choices, or an endless loop, ends there and scores 0 for both seats. A win scores 1, and a draw by the rules scores a half each.

## The opponents

The plain Forge heuristic is the yardstick inside the project. ADR-0140 names two more: the Monte Carlo heuristic on its count budget, and `big-run/iter-405`. Neither has a figure on this era and pool, and neither is needed for the second run.

## The read on training decks

Pairs are drawn from the 160 training decks, five games a matchup. The player under test sits in seat 0 for half the games and in seat 1 for the other half, with the same matchups and seeds, against the heuristic.

    env NAME=<name> POOL=precon STATE=<state> GAMES=5000 SEED=<base> bash scripts/v2_rung_play.sh

## The held-out read

It asks what the player makes of a deck it never trained with.

- **The matchups.** The player holds a held-out deck and the heuristic holds a training deck. Each of the 18 plays 138 or 139 different training decks, one game from each seat: 5,000 games, 277 or 278 a deck. The schedule is a function of the pool and the seed (`scripts/v2_heldout_pairs.py`).
- **The mirror.** The heuristic plays both seats of the same games, 5,000 more on the same seeds. **The figure is the player's score less the heuristic's with the same deck in the same seat,** so a weak deck does not count against the player.
- **By deck.** The figure is printed for each held-out deck, with about ± 4 points of error each. Single decks are for looking and decide nothing.
- **When.** Once for the rung and once for the block's average, never inside a run, and no setting is chosen by it. The mirror is played once and serves both.

      env NAME=<name> POOL=precon DECKS=heldout STATE=<state> GAMES=5000 SEED=<base> bash scripts/v2_rung_play.sh
      env NAME=<mirror> POOL=precon DECKS=heldout STATE=heuristic GAMES=5000 SEED=<base> bash scripts/v2_rung_play.sh

  In the arm's file the read is `kind: v2-paired` with `b` the mirror's runs, `mirror: true` and `by_deck: true`.

**What a held-out deck is.** 486 cards, 7.4% of the pool, are in no training deck. A held-out deck has 13 to 44 of them, 15% to 54% of its different cards. Such a card is known to the network by its text alone, and nothing in training prepares the network for that (the user, 12-29). The held-out decks are met by no training game, but their era's themes and most of their cards are.
