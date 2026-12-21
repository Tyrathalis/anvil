# Opus review, 2026-12-21 (12:20): the audit of the payment bounds as repaired, an attempt to break it

**Doc status:** record · an independent review by an Opus instance (a subagent with command access and a fork worktree of its own, `../forge-v6c-opus`, in which it built and ran tests), with the launching session's check of its findings on top. It was briefed to break the instrument of `O-201` as built in the fork's `0fec7ce884`, on the bar of 12-21 11:30. Its report follows unedited below the rule.

## How it ran

It ran for 40 minutes at the fork's `0fec7ce884`. It wrote 16 fork tests (`V2AuditBreakTest.java`), a planted rule of its own (`planted-early.diff`) and seven tests of the report, all under `data/runs/opus-2026-12-21-audit-instrument/`. Its maven runs overlapped the first arm of `o201-planted-v6i`, whose games no clock cuts.

## What was checked here

**Its verdict is that a pass could be read for closures, tops of X and the cuts of small options, and for nothing wide or large; four defects reproduce and are fixed in the fork's `d28db1a016`, and the report's gaps are closed.** Each fix is held by the reviewer's own test, turned round, which passes.

| Opus's finding | Checked here | What was done |
|---|---|---|
| An eligibility cut that matters by a sacrifice passes; `pay_twin` can never stand (1) | **Its test passed as claimed**, and fails after the fix | An open option a wide play pays and no plain play pays, the plain pass walked whole, is unsound (`cut:wide_only`). The counts of the wide kinds are printed as read by that verdict |
| A count above twelve is never answered (2) | **Its test passed as claimed** | A number ask is answered at its bound's top and one past it; a keyword cost's ask carries the top. A walk whose asks were cut at a cap is not counted whole |
| An unfinished walk adds nothing; the delve board is caught by its salt (3) | **Reproduced by its sweeps** (35 to 39 of 40 salts) | A pass whose walk does not finish is played under 72 seeds. Its four sweeps are caught on 40 of 40 salts |
| A false `x_above` from a source's own X (4) | **Its test passed as claimed** | The pass takes the first X of the play, the option's own, alone |
| The report passes a crashed game, a missing game and a run never judged (5) | **Read here** | `--require` fails on a game that ended in a crash; `--games` and `--judged` fail on a short run and on an audit arm with no judged ask; old runs print their plays as uncounted |
| Five kinds of cut have no count anywhere; three boards are outside the audit (6) | **Holds** | Stated in the record. Reading a closure made after a refusal (`exhausted`, `whole`) under the audit is routed (`O-201`) |
| A wide play's verdict names the first standing cut, which may not be the cause (7) | Read, not tested | Left: the line is investigated on its board either way |
| `-DargLine` does nothing in this tree (7) | **Holds** (the root `pom.xml` sets it) | The test JVM is given its options through `JAVA_TOOL_OPTIONS` |

---

# The audit instrument as repaired in `0fec7ce884`: an attempt to break it (Opus, 2026-12-21)

Marks: [R] read in code, [C] reproduced by a test or script I ran, [I] inferred.

## Verdict

A pass can now be read as evidence about the listing's closures, the tops of X, and the source and colour cuts of options whose play tree the walk finishes. It cannot yet be read as evidence about the eligibility test, the merge of alike sources, any count above twelve, or any cut on a tree of more than 64 plays, and the denominators printed for the first two (59,850 and 1,736 in the smoke run) are not evidence at all. Before the proof chain: give the wide pass a verdict that does not depend on mana, replace the unfinished walk with seeded plays, let number asks reach the bound's top, stop the X pass reading a source's own X, and make the report fail on crashed and missing games.

## Findings, by what a late discovery would cost

### 1. An unsound eligibility cut that matters by a sacrifice passes with a clean count [C]

- **Board.** The seat has Phyrexian Tower, Lys Alana Dignitary and Elvish Visionary, with Kalonian Tusker ({G}{G}) in hand. The opponent has Mana Reflection, so the bound reads no board (`board:replace`) and the listing leaves the Tusker open.
- **What is true.** The Tower's sacrifice of the Visionary turns the Dignitary on, and the Dignitary pays {G}{G}. The Tower makes only {B}, so `isManaAbilityFor` removes it and the seat's own payment never offers it. Walked whole with the narrowings on, no play of the seat's pays the Tusker (1 play); walked wide, a play pays it (3 plays).
- **What the audit counts.** `cut_tried:pay_elig=3`, `judge:open>stood=1`, `judge_unsound` absent. The Tower's {B}{B} only floats, and a cut stands only where mana that came of the pick is on the cost (`V2Pay.java:562-579`, `598-605`).
- **Why it matters.** With the same board read (no Mana Reflection) the listing closes the Tusker and the wide play catches it as `judge:pay:colour>stood`, so the gap is exactly the options the bound does not read. Those were 12.65% of listed options in the deep audit of this morning. The smoke run of today tried `pay_elig` 59,850 times with none standing; that count can only ever stand through a trigger's mana (the Untaidake board), so it says little.
- **`pay_twin` cannot stand at all** [R]. A twin pick is only counted (`V2Pay.java:538-540`); nothing ever calls `stand` for it. It is a denominator with no numerator, and the bar's line "every kind of cut has a count above zero" is met for it by a count that can show nothing.
- **Change.** Give the wide pass an option-level verdict that needs no attribution: an open option that a wide play pays and no plain play pays is unsound where the plain pass was walked whole, and is a printed count where it was sampled. `judgeAll` already holds both results.
- Test: `brokenAnEligibilityCutThatMattersByASacrificePasses`; the read-board control is `heldTheTuskerIsCaughtWhereTheListingClosesIt`.

### 2. A count above twelve is never answered, so the planted keyword bound passes on a larger board [C]

- **Board.** The power test's own plant and card: `PLANT=kw`, Everflowing Chalice, 26 Islands in place of four. The bound reads 13, the plant makes it 12, and the true answer 13 is payable.
- **What the audit counts.** `judge:open>stood=1`, `judge_sampled=1`, no `cut_tried:keyword_count`, no `judge_unsound`. With four Islands the same plant is caught.
- **Cause.** A number ask is answered at its first 13 values by the walk and by the seeds alike (`V2Judge.NUMBERS`, `V2Judge.java:182`, `194`, `267`). Only X has a pass that answers one past the bound's top.
- **The same holds** for an announced value that is not X (`announcedMost`, `V2Controller.java:1440-1446`, `1478`) [R], and for the payment of an X spell at its tight values: with 13 or more mana the judge never plays X at its top, which is where a source cut bites [I].
- **A related overstatement** [R]. An option is counted `judge_walked` where its asks were cut: numbers at 13 values, sets at 4,096 subsets, orders at 720 (`V2Judge.answers`). "Walked whole" is then not whole.
- **Change.** Answer a bounded number ask at the bound's top and one past it as well as at its least values, for every number ask that carries a bound and not X alone.
- Tests: `brokenThePlantedKeywordCountPassesAboveTwelve`; `heldThePlantedTopOfAnXIsCaughtAboveTwelve` shows X is caught at 16 Forests.

### 3. Where the walk does not finish it adds nothing, and the catch rests on eight seeds a pass [C]

- **Measured.** Each board was audited at 40 salts (the count of options the seat judged before, which the seeds are mixed with).

| Board and plant | Default (64 walked, 8 seeds) | Same budget, all seeded (`walk=0`, `seeds=72`) |
|---|---|---|
| Treasure Cruise, 7 to delve, `delve` (the power test's own board) | 37 of 40 | 40 of 40 |
| Stoke the Flames, 7 Goblins, `set` | 39 of 40 | 40 of 40 |
| Mahamoti Djinn, Island, six plain lands, Mystic Gate first, `early` | 35 of 40 | 40 of 40 |
| The same with the Gate last | 35 of 40 | 40 of 40 |

- **Reading.** The walk is an odometer, so its 64 plays share their first answers and sample one corner of the tree. The Gate boards show it: the catch is 35 of 40 whether the cut source is the first option or the last, which is what 16 seeded plays alone give for a one-in-eight pick (1 − (7/8)^16 = 0.88).
- **The power test's delve board is caught by its salt.** `aPlantedDelveBoundIsCaught` runs on a fresh seat. At salts 2, 4 and 28 the same board and plant pass.
- **`early` is my plant** (`planted-early.diff`): a source that costs more than its tap is not offered while nothing is paid. It stands for a cut that is wrong only as a first pick, which is the shape of the Loremaster board.
- **Change.** Where a pass does not finish in 64 plays, spend the whole budget on seeded plays. It is a two-line change in `judgeAll` (`V2Controller.java:958-976`) and ran faster here.
- Tests: `brokenThePlantedDelveIsCaughtOnSomeSaltsOnly`, `sweepThePlantedSetBoundWithSevenCreatures`, `sweepAnEarlyCutWithTheGateFirst`, `sweepAnEarlyCutWithTheGateLast`.

### 4. A false `JUDGE_UNSOUND x_above` on a board with no wrong bound [C]

- **Board.** Four Swamps, Wizard's Rockets untapped, Abandon Hope ({X}{1}{B}, discard X cards) and one other card in hand. Without the Rockets the audit passes.
- **What happens.** The cards cap the spell's X at 1 and the mana bound's top is 2, so the pass that answers one past the top leaves the spell's X to the walk. The same wrapper then answers the Rockets' own X one past its top and sets `took` (`V2Controller.java:999-1001`). The engine refuses that activation, the Swamps pay, the play stands, and the verdict is `x_above`.
- **Printed:** `[v2-check] JUDGE_UNSOUND x_above null | Abandon Hope (8)`, with `judge:x>x_above=1, judge_unsound=1`.
- **Cause.** The repair takes a cut back where the engine refuses the activation it was taken in (`cutsBack`), and `took` has no such rule and is not tied to the option's own ability.
- **Reach.** It needs a mana ability with X in its mana cost beside an X option whose own X the pass does not take. Storage lands do not trigger it (their X is a count of counters). It is rare, and its cost is a failed chain and an afternoon.
- Test: `brokenAnXOfASourcesOwnCostIsReadAsTheOptionsX`.

### 5. The report passes runs the bar fails [C]

`test_report_break.py` writes each run and reads it with `sum --require`; every one returns 0.

- **A crashed game passes.** Only `crash:undo_void` is read as void (`b1_check_read.py:202`). `crash:crash_or_hang`, `crash:no_outcome`, `crash:wire_void`, `crash:draw_clock` and `cap:loop`, which `AnvilRun.java:1390-1399` writes, all pass. A game the audit broke without a failed undo would end as one of these.
- **A missing game passes.** A game whose worker died has no line in the index, so "no end record" cannot see it, and `sum` takes no game count. 23 frames of 24 pass. The harness's own return code is the only guard.
- **A run whose judge never ran passes**, as does a run with no audit counters at all, and a run whose every ask was cut at the cap (`audit_asks` 0).
- **A kind of cut at zero passes.** That is the bar's design (a board may carry it), but nothing ties the board's count to the run, so `--require` cannot fail on this line of the bar.
- **Old runs are misreported.** On this morning's deep audit the new script prints "49982 options judged in 0 plays" and every kind at 0 beside three `cut:pay_source` verdicts. It does now end with 3 faults, which is right.
- The column header is cut at 13 characters (`cut:pay_sourc`); cosmetic.

### 6. Lines of the bar the build does not meet [R], [C]

- **Kinds with no count anywhere.** The smoke run has `pay_reflect`, `set_none`, `set_member`, `set_size` and `set_strands` at 0, and `V2AuditPowerTest` tries only `set_size` of these. My Reverse Engineer board tries `set_size` (81) and `set_strands` (36) and the real bound passes there; I found no board for `pay_reflect`, `set_none` or `set_member`.
- **The three exclusion boards.** I agree they are outside the audit as built: a judged play's exclusion scope is inert (`V2Asks.java:260`), and the audit runs only at a fresh listing, never after a refusal (`V2Controller.java:446`). The bar's sentence names six boards, so it is met on three.
- **Whether the audit could read them cheaply** [I]. An option closed as `exhausted` or `whole` is closed in `refused()` (`V2Controller.java:719-731`) with the game back at the mark. Under the audit, `judgeAll(opt, false, false)` there and a count where it says `stood` would catch Reverse Engineer and any closure of a payable option; it needs `open`, `last` and `calls` saved round it. `pay_short` (the Monument and Lattice boards) excludes a prefix and leaves the option open, so it needs a pick that replays the blamed prefix and walks the rest, which is more work.
- **The planted game runs** were in flight while I worked (`o201-planted-v6i`, the `source` arm); I did not read them.

### 7. Smaller points

- **Attribution in a wide play** [I]. The verdict names the first standing cut. A sound `pay_source` cut can be named where the play completed through an ineligible source, so a `cut:pay_source` line from a wide pass may be a `pay_elig` fault.
- **`-DargLine` does nothing in this tree** [C]. The root `pom.xml:138` sets `argLine` in the plugin's configuration, so the command-line property is ignored: my judge properties took effect only through `JAVA_TOOL_OPTIONS`. The `user.home` isolation in the brief's command is therefore not applied either [I].

## What I tried that held

| Attempt | Result |
|---|---|
| The X plant with the top above twelve (Endless One, 16 Forests) | Caught, `judge:x>x_above` [C] |
| The Tower and Dignitary board with the board read | Caught as a closed option that stood [C] |
| A host that taps itself as a cost (Kher Keep, one Mountain) | Not paid by the wide play; the tap is paid first (`CostTap.paymentOrder` −1) and rechecked [C], [R] |
| A wide play over 14 sources, most ineligible (Eldrazi Temple, Workshop, Ziggurat, Tower, Altar, Petal, Sphere, Drum, both Spirit Guides) | No throw, no void, zones and tapped state the same after 114 plays [C] |
| Endless One and Explosion beside the Rockets, the spell's X bounded | No false line; the spell's X is taken first and the play is refused [C] |
| A Reflecting Pool beside Islands and a Mountain | Real bound passes; the Pool is eligible there [C] |
| Mana identity: floating mana, a trigger's mana, twins, nested payments | No false positive found by reading; `Mana` objects keep identity from pool to cost [R] |
| A cut whose mana pays a nested cost | The nested payment judges it against its own cost and `cutsBack` takes it back on a refusal; sound [R] |
| The 15 tests of `V2AuditPowerTest` in my worktree | Pass [C] |

## Files

- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-audit-instrument/V2AuditBreakTest.java`: 16 fork tests. A name that begins `broken` asserts the defect as it stands and fails when it is fixed.
- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-audit-instrument/planted-early.diff`: the one change to `V2Pay.java`, the `early` plant.
- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-audit-instrument/test_report_break.py`: seven report tests.
- `/home/tyrathalis/Everything/Projects/Anvil/data/runs/opus-2026-12-21-audit-instrument/run-default.txt` and `run-walk0-seeds72.txt`: the lines the tests printed.
- The worktree is `/home/tyrathalis/Everything/Projects/forge-v6c-opus` at `0fec7ce884`, uncommitted. All 31 tests (mine and the power test's) pass at the default settings.

## One thing to know about the box

I waited for `o201-smoke-v6i` to read `done` before the first build. `o201-planted-v6i` started 25 seconds after it ended, and my eight maven runs (12:08 to 12:19) ran beside it. Its games are not cut by a clock, so its counts should be unaffected, but its wall time is not a timing.
