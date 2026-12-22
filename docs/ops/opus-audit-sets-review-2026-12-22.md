# Opus review, 2026-12-22: the audit of the keyword sets and of closures after a refusal, a third attempt to break it

**Doc status:** record · an independent review by an Opus instance (a subagent with command access and a fork worktree of its own, in which it built and ran tests), with the launching session's check of its findings on top. It was briefed to make the judge of `O-201` miss an unsound bound by way of convoke, improvise and delve, and to break the judge of closures. Its report follows unedited below the rule.

## How it ran

It ran for 22 minutes at the fork's `7703cf1bbb`. Its tests (`V2AuditSetsTest.java`), its three planted rules (`planted-shared.diff`) and its raw output are under `data/runs/opus-2026-12-22-audit-sets/`. Its worktree is `../forge-v6p-opus`.

## What was checked here

**Its verdict stands: three real bounds were unsound, and the audit passed one of them in silence.** By the rule agreed on the morning of 12-22 that held the proof chain until they were fixed. The fork's `99ff8fcf8f` fixes them, each with its board as a test that failed before the fix (`V2SetOrderTest`).

| Opus's finding | Checked here | What follows |
|---|---|---|
| A set is applied in one order, and with two different hybrids that order can leave a card nothing to pay (1) | **Reproduced**: Jinnie Fay by two Bears and then a Goblin | **Fixed.** The order is searched, for the bound and for the play. A test on 20,000 random costs and sets showed that a card of two colours makes the order matter as well, which the review did not name |
| A source that gains life beside one that costs life (2) | **Reproduced**: Pristine Talisman and Myr Convert at 1 life | **Fixed** by leaving the board unread (`life:gained`) |
| A card tapped for a keyword and then untapped for mana (3) | **Reproduced**: Pili-Pala under Reverse Engineer | **Fixed** by leaving the board unread (`source:untap`) |
| A rule the judge shares with the seat is invisible (4) | **Reproduced** with its plant `idle` | **Counted.** `judge_blind` is an option the heuristic paid and no play of the judge did. Its plant `keep` is not shown by it, and neither is any shared rule that the heuristic does not get past: named as not covered |
| A big tree is missed and nothing says so (5) | **Reproduced**: Organic Extinction by ten artifacts | **Counted** as `judge_no_verdict`. The miss itself is not fixed: named as not covered |
| The closure judge misses what the judge misses | Follows from 1 and 5 | As 1 and 5 |
| The judge adds an entry to the next record's `abil` and counts its plays in `know_moves` | Not checked | Stands as its result. No line of the bar compares an audited game's frames with an unaudited one's |

Its boards for findings 1 to 3 were run again on the fixed code: every one is listed open and paid by the seat, and none prints an unsound line. On its random boards the real bounds were flagged on none of 1,220. Its random test of planted cuts ran past ten minutes and was stopped, so that test was not repeated here.

---

# The audit of the keyword sets and of closures after a refusal: an attempt to make it miss (Opus, 2026-12-22)

Fork commit `7703cf1bbb`, worktree `forge-v6p-opus`. RAN means a test of `V2AuditSetsTest` printed it; REASONED means read in the code only. The tests print and do not assert.

## Verdict

**It does not hold: a real convoke bound is unsound and the audit passes it in silence, because the judge runs the same member-order test (`everyMemberPays`) as the live seat; the new closure judge misses the same board; and two more real bounds are unsound, which the audit does catch.**

Where the judge does not share the code and the tree is small, it held: it caught all 2,082 planted set cuts that lost a move on random boards.

## Real bounds that are unsound

### 1. Convoke with two different hybrids: the set is judged in id order (MISSED by the audit) [RAN]

- **Board.** Fallaji Wayfarer (tapped; it gives multicoloured spells convoke), two Grizzly Bears and then a Raging Goblin, no lands. Jinnie Fay, Jetmir's Second ({R/G}{G}{G/W}) in hand.
- **Truth.** Payable: the Goblin takes {R/G}, the Bears take {G} and {G/W}. With the Goblin created first, the same cards on the same board pay it. A person can click the Goblin first, since `InputSelectCardsForConvokeOrImprovise` applies each click in turn (REASONED).
- **Cause.** `convoke()` sorts the set by card id. The second Bear takes {R/G}, the first hybrid in the enum map, and the Goblin then pays nothing. `everyMemberPays` calls the set idle. The live seat reads `set_none` and the action is refused.
- **Printed.** `audit:open>stood=1, cut_tried:set_none=70, judge:open>refused=1, judge_walked=1`. No `JUDGE_UNSOUND`. The live pass and the judged pass were both walked whole and neither stands.
- **Should have printed.** `JUDGE_UNSOUND cut:set_none` (or an idle kind). The heuristic's trial stood on this option, so the audit already held the contradiction and did not flag it.
- **Second defect, caught.** With the order Bear, Goblin, Bear, `sets()` weighs members grouped by kind (Bear, Bear, Goblin), while the ask applies id order, which pays. The real bound reads `set_none`, and the audit printed `JUDGE_UNSOUND cut:set_none`.
- **Same results** with Rigo, Streetwise Mentor ({G/W}{W}{W/U}) under Eirdu, Carrier of Dawn.
- **Reach.** Neither spell is in the live pool `cf2ca6ba`. Jinnie Fay and Fallaji Wayfarer are both in the precon pool `869c95f1`, in different decks (pc-133, pc-078). It needs a cost with two different hybrids and granted convoke; I found no card with printed convoke and two different hybrids.
- **Tests.** `hybridOrderPrecon`, `hybridOrder`.
- **Change** [REASONED]. Search the assignment of members to parts instead of one order, in `everyMemberPays`, `completes` and the application of the set. Separately, count "heuristic trial stood, judge refused" as a fault of the instrument.

### 2. A source that gains life beside one that pays life (caught) [RAN]

- **Cause.** `V2Check.source` bounds a pay-life source by the life held now, or drops it where the engine's play test refuses it now. `GainLife` is in `QUIET`, so nothing marks the board unread.
- **Precon-pool board.** Pristine Talisman and Myr Convert at 1 life, Mind Stone in hand. The Talisman makes 2 life and the Convert pays 2, which leaves the seat at 0. Listed `pay:count`. Printed `JUDGE_UNSOUND stood pay:count`.
- **Set form.** The Great Henge and a tapped Treasonous Ogre at 5 life, Stoke the Flames in hand. The seat ends at 1 life. Listed `pay:count`, and caught. With a Raging Goblin added, the set bound is 1..1 though the empty set pays: caught as `cut:set_size`, and no move is lost there.
- **Reach.** Talisman and Convert are in the precon pool in different decks; the Henge and the Ogre are in neither pool.
- **Test.** `lifeGained`.

### 3. A card tapped by a keyword and then untapped for mana (caught) [RAN]

- **Board.** An Island, four Wastes, Pili-Pala ({2}, {Q}: one mana of any colour), Reverse Engineer in hand.
- **Truth.** Pili-Pala is tapped for improvise, then untapped for {U} with two Wastes.
- **Cause.** Untapped, its ability fails the play test, so it is no source, and `dormant` returns 0 for it.
- **Printed.** Listed `pay:colour`; `JUDGE_UNSOUND stood pay:colour`. With the listing held open by Eirdu: `JUDGE_UNSOUND cut:set_none`.
- **Reach.** Pili-Pala is the only card my search of the scripts found with {Q} in a mana ability's cost, and it is in neither pool.
- **Test.** `piliPala`.

## Misses with a planted bound

### 4. Anything the judge shares with the live seat is invisible [RAN]

New plants, in `planted-shared.diff`. Each made the live seat lose a move the unplanted seat makes, and each printed `judge:open>refused` with no `JUDGE_UNSOUND`; each should have printed one.

| Plant | What it does | Board |
|---|---|---|
| `idle` | a set of two or more is called idle | Stoke the Flames, two Mountains, two Goblins |
| `top` | the span of the set or of the delve is one short before the bound is read | the same; Treasure Cruise, one Island, seven cards in the graveyard |
| `keep` | a multicolour member may pay one colour only | Meddling Mage, a Plains, Azorius Guildmage, Fallaji Wayfarer tapped |

On the Stoke and Cruise boards the heuristic's trial stood, so the check proposed under finding 1 would flag them. On the `keep` board it did not. On random boards `idle` lost the move 110 times and was missed 110 times. Tests: `sharedPlants`, `power`.

### 5. A big tree is missed, and nothing says so [RAN]

- **Board.** Eight Ornithopters and two Marble Diamonds, Organic Extinction ({8}{W}{W}, improvise) in hand. One set of the ten cards pays.
- **Plants.** `none`, `member` and `strands`, each of which loses the move.
- **Printed.** `judge:open>refused=1, judge_sampled=1`, 272 plays. No `JUDGE_UNSOUND`, and neither `judge_live_none_sampled` nor `judge_wide_only_sampled`, since both need a judged play that stood.
- **With no plant** the live seat pays it and the judge still reads `refused`. So `judge:open>refused` with `judge_sampled` is no verdict and needs a counter of its own.
- **Test.** `bigTree`.

## The closure judge (`auditClosure`)

- **Misses a wrong exhausted closure, real bound** [RAN]. The hybrid board (Rigo form): the live option closes `exhausted` and the audit printed `judge:closed_exhausted>refused=1, judge_walked=1`. It should have printed `JUDGE_UNSOUND stood closed_exhausted`.
- **Misses one on a big tree, planted `none`** [RAN]. Organic Extinction: `judge:closed_exhausted>refused=1, judge_sampled=1`.
- **Live state and random stream** [RAN]. Four boards were played with and without the judge from one seed, three of which closed an option. The state (zones, tapped cards, life, pool, stack size) and the next random draw were the same on all four.
- **It does touch the frame** [RAN]. On the Organic Extinction board the next record carried an extra `abil` entry (Marble Diamond's text), so the frame is not byte-identical with the judge on. The `know_moves` counter also counts judged plays (16 became 158, 23 became 567). The other three boards' frames were the same.
- **False alarms.** None found. Test for all of these: `closureLeavesTheGameAlone`.

## What held [RAN]

- **Random boards, planted cuts** (`power`): 1,819 boards the live seat can pay within 60 plays, so these are easy boards. Where a plant provably lost the move, the audit caught `none` 1,818 of 1,818, `member` 142 of 142, `strands` 121 of 121 and `set` 1 of 1. For `strands`, 1,167 further boards were not decided, because the live pass was not walked whole.
- **Random boards, real bounds** (`fuzz`): 1,245 options of 20 spells with convoke, improvise, delve or waterbend (two of them under granted convoke). None was flagged and no game was void. 866 of the 1,245 were sampled and not walked whole, and 31 read `judge_live_none_sampled`, so this is weak evidence for wide boards. The card list held none of the cards of findings 2 (Henge, Ogre) and 3, and life was always 20.
- **Ward by waterbend** (`wardWaterbend`): The Unagi of Kyoshi Island's ward was offered and its set ask read 4..4 with four Bears. I suspected the off-priority bound here and was wrong.

## Not reached

- Waterbend beyond the ward board and one spell of the fuzz; Hogaak only inside the fuzz.
- Delve by plants other than `top`. The `delve` plant had no effect on my Cruise board, whose range is a single number.
- Closures `whole`, and exclusions that leave an option open, which the audit does not judge by design.
- A false alarm of the closure judge from an engine throw or a fault of the model.
- Full games.

## Files

`V2AuditSetsTest.java` (all tests), `planted-shared.diff` (three plants in `V2Pay.java`, inert unless named), and `run1.txt` to `run4.txt` (raw output). Closure results are from `run2.txt` and `run3.txt`; `run1.txt` used an earlier second closure board. The worktree is left uncommitted with both changes in it.
