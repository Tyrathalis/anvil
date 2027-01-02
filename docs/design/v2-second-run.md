# The recipe's second run: two engine fixes, then the precon pool

**Doc status:** living · **agreed with the user 12-29.** Done 01-01: the recipe repeats, with a gain of 11.7 points on training decks ([packet](../generated/arms/v2-precon-main-1.md)) and 11.6 on unseen ones ([packet](../generated/arms/v2-precon-heldout.md)). It fills in what [m14-plan.md](m14-plan.md), Build 4, says of the second run.

The first run lifted a copy of the heuristic by 10.5 points in 9,600 games ([packet](../generated/arms/v2-main-1.md)). The second run asks whether the same recipe does it again, from an empty network, on 160 precon decks. The fork is fixed first, because the fixes change which plays are offered and so change every game the run learns from.

## Part 1: the fork's next pin

**Done 12-30: the pin is `3467b99915`.** Both fixes went on one branch from `8285cde1b4` and moved the pin once.

### The mana test (`O-243`)

`V2Check` closes a play only when it can show the seat cannot pay. Where it meets something it does not read, it leaves the play open, often every play on the board. The model then tries plays that cannot be paid, and the engine refuses them: 6.1 a self-play game late in the first block.

**Causes found 12-29,** by reading the code and the scripts, and by counting 1,440 self-play games of batches 15 to 20 (9,466 refusals):

| Cause | Evidence | Fix |
|---|---|---|
| A land that makes one of two kinds of mana is counted as making both | Gemstone Caverns and River of Tears hold two mana parts with opposite conditions, and `source` adds the units of both. Both stand untapped or in play more often at refusals than at plays made (3.7 and 4.9 times) | Parts whose conditions exclude each other count once, with the types of both |
| An opponent's static that helps only the opponent switches the seat's test off | The scan in `board` reads every card in play and does not ask whom a cost static or a stack keyword is for. With Party Thrasher or Helitrooper on the opponent's side a refusal is 15 and 11 times as common beside a play made, on only 10 and 11 games | Skip a static that by its script cannot apply to the seat, as the scan already does for conversions of mana |
| Exerting a land is taken for something that can raise a count | `lowers` does not list the exert cost. Arena of Glory then marks the board unread whenever another source is refused by its own condition: 122 unread plays a game with it against 33 without | Add exert to the costs that raise nothing |
| A cost that taps other permanents is not bounded | `cost:CostTapType` marks the whole board unread, 175 plays a game in the games that hold Gemstone Caverns. The deck behind it is not traced | Bound the activations by the untapped permanents that fit, as a sacrifice is bounded |
| One unread cost static opens every play | `costWild` is one flag for the board. Curse of Silence and Elite Spellbinder only raise a cost | Read the cost at its least: an unread raise is left out, and an unread reduction of a known size is taken in full. A reduction of unknown size stays unread, for the plays it can apply to |
| A second face is never read | An adventure or a split half is `face`, about 19 plays a game | Read it where nothing in play tests a spell's type or colour, since its own cost is then all there is |
| Amounts the test does not know | 3 cards of the live pool and 19 of the precon pool, by a script scan. Nine of the 19 are lands and creatures that turn X counters or X mana into mana | Bound the kind that spends counters by the counters held. The rest stay unread unless the count below shows them |

Gemstone Caverns' figure is mixed up with the row on tapping other permanents, since the two share games. The first row rests on the code and not on that figure.

**The order of work.**

1. Count, at each refusal, the reason its play had been left open. It is a counter in the game's end record, so the frame and interface version 7 stay as they are.
2. Make the fixes above, each a commit of its own with a fork test on a board that shows the fault and one on a board where the play can be paid.
3. Play 480 self-play games of `v2-main-1/avg-0014-0018`, answers drawn, on the old jar and on the new, and compare refusals a game.
4. **Not built: keeping a refused play closed until something it could be paid from changes.** Refusals were 3.16 ± 0.35 a game after the first build, above the line of 2, and this step would remove 0.11 of them. A card's own discount is read at its most in its place, and the final build refuses 2.79 ± 0.31 a game.

**The bar.** No play that can be paid is closed, in the audit of `O-197` on 200 games of the live pool and on 100 of the precon training decks. That bar comes before any gain in refusals. There is no price on a refusal in training (the user, 12-29).

### The memory (`O-242`)

1. **Counters.** The undo's mark saves a multiset one entry a counter. It will save each kind of counter and its count. Millions of counters are then one entry.
2. **Sacrifices.** Each cost that moves cards holds a table with copies of the whole battlefield and graveyard. `CostPartWithList.resetLists` clears the table's moves and not those copies, and they stay until the turn ends. The part will take a new table once its triggers have been collected. A trigger that still holds the old table keeps it, so none loses what it reads.

**The bar.** The three seeds that ran out of memory are played whole at 2 GB: index 485 of `v2-loop-trial`, index 98 of `v2-rung-play-11520-r2-s0` and index 1217 of `v2-rung-floor-s1`. The third is not traced, and may have another cause. A game that doubles its counters every turn may still end on the clock, since Forge fires one event a counter.

### The proof and the pin

- The whole chain of `scripts/b1_v7_proofs.sh` ran on the new jar (`3467b99915`, 12-30). Twelve of its thirteen stages met the bar. The cut audit missed on one play that threw, a crash in Forge's own AI that the pin has too ([upstream worklist](upstream-worklist.md), 12-30).
- **With the flags off nothing may change:** 500 forkcheck seeds and 200 served games of `iter-405`, identical. The old references then stand.
- v2's own games do change, since fewer plays are offered. No v2 figure on the new pin is paired with one on the old, and `v2-main-1` is not read again unless a decision needs it.
- The pin moves and is pushed on the user's word.

## Part 2: the precon run

**The rule is that no setting changes.** The run repeats the first one's stages, and only these differ: the pool, its text tables, the new pin, and the loop's guard on undone answers, which now only reports (the user, 12-29). Under the old guard two of the first run's 20 batches were refused.

### Before a game is played

1. **The recipe as one document: done 12-30,** as [v2-recipe.md](v2-recipe.md). The value branch's stage is a standing script, `scripts/v2_value_branch.sh`.
2. **The scripts take a pool: done 12-30.** Each takes `POOL=precon` (the loop `--pool precon`), which draws the 160 training decks. `data/pool/CURRENT` does not move.
3. **The benchmark's document (`O-070`): done 12-30,** as [precon-benchmark.md](precon-benchmark.md), with the held-out read below and the scripts that play and score it.
4. **The repeat-launch null on precon games (`O-130`): done 12-30.** 478 of 480 games agree in every event between two launches, and the other two play the same.
5. **The pilot: done 12-30** (`v2-precon-pilot`, 500 label games). Every stage of the recipe ran once at a small size, the held-out read and two batches of the loop among them. It found two faults, both mended ([record](m14-running-record.md), 12-30 11:20).

The text tables were extended from the label games on 12-31, and nothing those games hold is outside them.

### The stages and what they cost

| Stage | Size | First run's time |
|---|---|---|
| Label games, the heuristic on both seats | 46,080 to train and 4,608 held out, all on the 160 training decks | 17.4 h |
| Text tables extended | every name and key of those games | under an hour, not timed |
| The imitation fit, and its bar for each task | 96,000 steps | 8.5 h |
| The value's branch | as in the first run | about 2 h |
| The rung's read, on fresh seeds | 5,000 games on training decks | 3.1 h |
| The block | 9,600 games | 11.6 h |
| The block's reads: the average and the last state | 10,000 games | 7 h without a pause |
| The held-out reads: the rung and the block's average | 10,000 games, and 5,000 of the heuristic alone | about 8 h |

**That is about 58 box hours, some three days with the looks between stages.** The times are the live pool's. The pilot's 400 training games were played at 2,800 an hour, which gives the label games 18 hours, so the table stands.

### The held-out read

- Each of the 18 held-out decks is played by the model against training decks, both seats, 5,000 games in all or about 278 a deck.
- The heuristic plays the same decks from the same seats on the same seeds. The figure is the model's score less the heuristic's, so that a weak deck does not count against the model (ADR-0140, decision 4).
- It is reported by deck, since a held-out deck's share of unseen cards runs from 15% to 54%.
- It is read once at the rung and once at the block's end, never inside the loop.

### The rules, to be registered in the arms' files before each launch

1. **The floor.** The rung scores at least 0.40 on training decks. Under it the block does not start.
2. **The gain.** The block's average is read paired with its rung, as in the first run. t under 2 is no gain shown, and −2 or under is a loss.
3. **The repeat.** The recipe is said to repeat when the gain is at least 5 points at t of 2 or more. A gain that is shown and is smaller is reported as weaker than the first.
4. **Stability.** The last state and the average differ by t under 2.
5. **Unseen decks.** The gain is read on held-out decks beside the gain on training decks. It carries over when it is above zero at t of 2 or more.

Five points is about half the first run's gain. One run gives no spread between runs, and the pool is another one, so the band is a judgement and not a computed interval.

## What the user decided, 12-29

1. **The repeat's band is a gain of 5 points or more,** as above.
2. **Held-out decks stay held out in full.** Nothing in training prepares the network for the 486 cards that no training deck holds (`O-180`).
3. **The run starts from an empty network,** and not from either state of the first run.

The fork's two fixes are approved to build. The pin's move and the label games are asked for when they are reached.

After the block, the talk picks between a longer block on precons, the engine source's gate (`O-011`) and a first seat for people to play against (`O-148`).
