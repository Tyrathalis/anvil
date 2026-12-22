# Opus review, 2026-12-21 (17:45): the audit's bookkeeping of whose mana is whose, a second attempt to break it

**Doc status:** record · an independent review by an Opus instance (a subagent with command access and a fork worktree of its own, in which it built and ran tests), with the launching session's check of its findings on top. It was briefed to make the judge of `O-201`, as built in the fork's `df4ac7a4e1`, miss a real unsound cut. Its report follows unedited below the rule.

## How it ran

It ran for 13 minutes at the fork's `df4ac7a4e1`, after the audit `o197-audit-v6k` had ended, with nothing else on the box. It wrote six fork tests (`V2AuditAttributionTest.java`) and one planted rule of its own (`planted-outer.diff`), all under `data/runs/opus-2026-12-21-audit-attribution/` with its brief. Its worktree is `forge/forge-v6k-opus`, inside the main fork checkout and not beside it as the brief said: the launching session's command made it there.

## What was checked here

**Its verdict stands: the judge misses an unsound cut whose source matters by its cost or a side effect and not by its mana on the cost, so the audit's pass of 17:20 is narrower than it was read.** Its test class was run again here in its worktree: 40 tests, 0 failures, its six among them. A test named `missed…` asserts the miss, so it passes while the judge is blind and will fail when it is not.

| Opus's finding | Checked here | What follows |
|---|---|---|
| A cut source that matters by its sacrifice is not caught where the bound reads the source (Phyrexian Tower under Heartbeat of Spring; the sacrifice turns on Lys Alana Dignitary, whose mana pays) (1) | **Its two tests pass as claimed**, and so do its two controls: no plant prints nothing, and without Heartbeat the wide verdict catches it | Not fixed. The judge credits a cut pick only by its mana on the cost, and `cut:wide_only` cannot fire where the plain pass stands through the cut. Its proposed verdict needs no attribution: the seat's own pass, bounds applied and walked whole, never stands while a judged play does |
| A cut source whose mana pays another source's mana cost is never credited (Mountain into Fire-Lit Thicket) (2) | **Its test and its control pass as claimed** | No move is lost on its board, since the seat can pay in the other order. The proposed verdict would cover the case where one is |
| The `removeIf` of `df4ac7a4e1` removes none of a pick's own mana | Reasoned by it, not run; not checked here | Stands as its reading |

**What the pass of 17:20 now says.** No closed option stood, no top of X was too low, and no cut source whose own mana reached the cost was unsound, in 200 games. It does not say that no cut lost the seat a move by another road. The real bounds have not been shown unsound by this review: both findings use planted rules.

**Not done by the review:** convoke, improvise and delve as roads, `x_above` by a test, and a run of its proposed verdict.

---

# The audit's bookkeeping of whose mana is whose, an attempt to make it miss (Opus, 2026-12-21, evening)

Marks: [C] reproduced by a test I ran, [R] read in code, [I] inferred.

## Verdict

A clean audit can be read as "no cut source whose mana landed on the cost was unsound". It cannot be read as "no unsound cut was played". A cut source that matters by its cost or by a side effect, and whose own mana pays nothing of the cost, passes clean even where it loses the move. I reproduced this on one board with the existing `source` plant (finding 1). A cut source whose mana floats and pays another source's mana cost is also never credited, but on the board I built the other order of picks stays open, so no move is lost (finding 2). The `removeIf` of `df4ac7a4e1` and the identity of `Mana` objects held against everything I tried, by reading and in tests (see "What held").

## Findings

### 1. A cut source that matters by its sacrifice, whose mana pays nothing, passes clean [C]

- **Board.** The seat has Phyrexian Tower, Lys Alana Dignitary and Elvish Visionary, with Kalonian Tusker ({G}{G}) in hand. The opponent has Heartbeat of Spring. A second variant adds the opponent's Mana Reflection, so the board is not read at all.
- **Why the Tower is a bound's source and not an eligibility cut.** Its {B}{B} cannot pay {G}{G}, but Heartbeat makes `V2Check.tapAdds` true for it. That makes it eligible (`V2Pay.java`, the `inelig` line), so the bound reads it.
- **Planted bound.** The existing `PLANT=source`. The Tower's second ability ({T}, sacrifice a creature) has two cost parts, so it is cut. Its {T}: {C} ability stays open, which keeps the bound from being "not believed".
- **What is true.** The Tower's sacrifice of the Visionary puts an Elf in the graveyard. That turns the Dignitary on, and the Dignitary's {G}{G} pays the Tusker. The Tower's {B}{B} and Heartbeat's {B} only float. With the plant on, the live seat's own play (`judge(b, walk, false)`, walked whole) cannot cast the Tusker in 1 play. The judge's plain play casts it in 3 plays.
- **What the judge printed.** It printed no `JUDGE_UNSOUND`. Counters: `cut_tried:pay_source=4, judge:open>stood=1, judge_walked=1, judge_plays=6`, with nothing unsound. Both variants read the same; the second is listed `board:replace`.
- **What it should have printed.** A line of `JUDGE_UNSOUND cut:pay_source:... Phyrexian Tower ...`, or a verdict at the level of the option.
- **Cause** [R]. A cut pick stands only where mana that came of it is in `sa.getPayingMana()` (`V2Pay.java`, the loop after "a cut pick stands where mana that came of it is on the cost"). The Tower's contribution is its sacrifice, so nothing of it is ever on the cost. The backstop `cut:wide_only` cannot fire either: it needs `!plainStood`, and here the plain pass stands, through the cut answer that was not credited.
- **The same board without Heartbeat is caught** [C]. The Tower is then an eligibility cut, the plain pass cannot pay, and the verdict is `cut:wide_only`. This is the breaker's board. So the gap is exactly the cut sources that are eligible and whose mana is useless: today these are the sources a tap trigger makes eligible.
- **The control with no plant passes** [C]. The real bound offers the Tower, the live seat casts the Tusker in 3 plays, and nothing is unsound.
- **Reach** [I]. Two things must hold together: the pick's own mana lands on none of the cost, and its activation is needed for some other reason (a sacrifice, a tap, a trigger, a condition it turns on). If any unit of the pick's mana lands on the cost, the pick stands. A cut on a source of this shape would fall in the 12.65% of options whose board the bound does not read (`board:trigger`/`replace`), or wherever a later bound reads such boards.
- **Change** [I]. Add a verdict at the level of the option that needs no attribution, built the same way as `cut:wide_only`. The verdict: the live seat's own pass (bounds applied, `free` false) walked whole and no play stands, while a plain judged play stands. That is one more pass per option. On this board it costs 1 play. It catches any bound inside the action that loses a move, whatever paid. The attribution can stay as the verdict that names which cut it was.
- **Tests:** `missedACutSourceThatMattersByItsSacrifice` and `missedACutSourceThatMattersByItsSacrificeBoardUnread` assert the miss and will fail when it is caught. The controls are `heldTheTowerBoardWithNoPlant` and `heldWithoutHeartbeatTheWideVerdictCatchesIt`.

### 2. A cut source whose mana floats and pays another source's mana cost is not credited [C], and the move is not lost there

- **Board.** The seat has a Mountain and Fire-Lit Thicket, with Kalonian Tusker in hand. The opponent has Heartbeat of Spring, which makes the Mountain a source for the Tusker.
- **Planted bound.** `PLANT=outer` (`planted-outer.diff`, my own plant): a Mountain is cut toward a spell's cost and not toward a mana ability's.
- **What happens.** A play taps the cut Mountain first and floats {R}{R}. The Thicket's {R/G} is paid from the pool inside the Thicket's own payment, and the Thicket's {G}{G} pays the Tusker. The Mountain's mana is in the Thicket ability's paying mana, not the Tusker's, so the cut does not stand. Counters: `cut_tried:pay_source=8, judge:open>stood=1`, with no `JUDGE_UNSOUND`.
- **Why it costs nothing here.** The other order (the Thicket first, with the Mountain picked inside its payment) is open to the live seat, which casts the Tusker in 2 plays. A plant that also cut the Mountain inside the Thicket's payment would be caught there, since the Mountain's {R} would land on that payment's own cost [R]. I found no board where only the floating order pays.
- **What it tells about the bookkeeping.** Mana spent on a nested cost is credited only to the nested payment's own cut picks. A cut of the outer payment that funds a nested cost is never credited. Today this is sound at the level of the move, as far as I found, but the verdict does not show it as unsound. The verdict proposed under finding 1 would also not flag it, which is correct because no move is lost.
- **Control** [C]. The same plant with Raging Goblin ({R}) is caught as `cut:pay_source`.
- **Tests:** `missedACutSourceWhoseManaPaysAnotherSourcesCost` and `heldACutMountainWhoseManaIsOnTheCostIsCaught`.

## What held (read in code unless marked)

| Attempt | Result |
|---|---|
| The `removeIf` eating the pick's own mana | It removes only mana whose `AbilityManaPart.getSourceSA()` is an activated ability of another card. A pick's mana carries its own SA, its sub-abilities' parts have it as root, and trigger mana (Wild Growth, Utopia Sprawl, Crypt Ghast, Heartbeat, Zendikar Resurgent) carries a trigger SA, which `isActivatedAbility()` reports false (`AbilityActivated`: `!isTrigger()`). Granted abilities carry the affected card as host. I found no road by which the pick's own mana is removed [R] |
| Replacements of the amount or type (Mana Reflection, Nyxbloom Ancient, Contamination) | `produceMana` builds the replaced units on the pick's own part, so they are credited [R] |
| A sacrificed host (Treasure, Lotus Petal) | `from` is the same SA object as `o.ma`, so the host compares equal whatever LKI copy it now names [R] |
| Equal objects. `Mana.equals` is loose (colour and restrictions), so `ManaPool.removeMana(m)` removes the first equal unit, which may not be `m` | The credit and the cost both keep identity (`IdentityHashMap`, and `getPayingMana().add(mana)` adds the very object). A swap can hide a unit only when the cut pick's unit floated while an equal unit later went on the cost. That needs the pick's mana to have been usable and not used, and I found no way for that to happen, since the cost only shrinks [R] |
| One object for several units (`produceMana`'s `computeIfAbsent`: {G}{G} is one `Mana` twice) | Harmless: a set by identity holds it once, and `contains` sees either unit [R] |
| Two cut picks, one paying the other's cost (the Loremaster board's shape) | The nested payment's own pending credits the inner pick against its own cost. `cutsBack` takes it back if the outer activation is refused [R]. The power test's Loremaster plant is caught [C] |
| A pick whose cost is paid from floating mana | That mana is in `had`, so it is never in `came` [R] |
| Mana on X | X is in the same `ManaCostBeingPaid`, so it is credited [R] |
| Dead-end and fault exits (`asFault`, `voided`) that return before the pending read | Every payment inside a judged play is marked (`open != null`), so it returns false and the play is refused. Those exits are not reached in a judged play [R] |
| A cut pick whose mana goes on the cost (the Goblin control, the power test's 18 tests, the breaker's 16) | Caught [C] |

## What I did not get to

- Convoke, improvise, delve and the set kinds as roads for a pick's mana. Those are separate asks with their own stand and were not my subject.
- A board in the 1,701-card pool that is unsound under the real bound. I only planted bounds.
- `x_above`. I read that it does not touch attribution, and I wrote no test of it.
- Running the proposed option-level verdict. It is reasoned only.

## Files

All are under `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-audit-attribution/`:

- `V2AuditAttributionTest.java`: the six fork tests. Its place in the worktree is `forge-gui-desktop/src/test/java/forge/ai/anvil/`.
- `planted-outer.diff`: the one change to `V2Pay.java`, the `outer` plant, which is inert unless `PLANT=outer`.
- `run-attribution.txt`: the `[attr]`, `[audit-power]`, `[break]` and `JUDGE_UNSOUND` lines of the last run.
- `surefire-TestSuite.txt`: the last run passed 40 tests (mine, the power test's and the breaker's) with no failure.

The worktree is `/home/tyrathalis/Everything/Projects/forge/forge-v6k-opus`, not `../forge-v6k-opus` as the brief says. It is at `df4ac7a4e1` and uncommitted.
