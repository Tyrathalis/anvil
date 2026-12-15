# The v2 lookahead-distillation pilot: does lookahead's lift on `iter-405` train into the network alone?

**Doc status:** living · the third of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-010`); **a third draft of 2026-12-13. The user agreed that day to the second draft and then, after two reviews of it ([GPT](../ops/gpt-lookahead-plan2-review-2026-12-13.md), [Neon](../ops/neon-lookahead-plan2-review-2026-12-13.md)), to the changes this draft makes: two doses in play in place of a dose rule, generation off the evaluation schedule, one second tranche on a near miss of the lift, a precon read on a pass, and a fix of option identity if it is small. The lines are agreed. The code is built and reviewed; Phase 0 kept both doses on 12-13 and the limits are frozen (below, agreed by the user after [Astra's review](../ops/gpt-phase0-review-2026-12-13.md)). The pilot ran 12-14 and passed its lines; two reviews of the close reproduce its figures and limit what the pass bears (the result is below the lines; [packet](../generated/arms/v2-lookahead-pilot.md)).** The first draft's reviews are [GPT](../ops/gpt-lookahead-plan-review-2026-12-13.md) and [Neon](../ops/neon-lookahead-plan-review-2026-12-13.md).

The pilot asks one question: when `iter-405` is trained toward what lookahead prefers among a window's options, does the network alone get stronger than `iter-405`? The answer picks whether the engine is the first of v2's three training sources ([sketch](v2-value-architecture-sketch.md), "one training signal at a time"). It also carries the question of M13's deferred soft-target arm (ADR-0139, decision 4).

## What is known

- **Lookahead lifts `iter-405` by +2.32 ± 0.55pp** against the plain heuristic (4,997 pairs on the 11-07 seeds, jar `24598437de`, carry on; [record](m13-running-record.md), 12-05 and 12-06; both reviewers recomputed it). The pin's changes since that jar are confined to `-forcebranch`, which lookahead does not use.
- **What lookahead is.** It runs in the fork. At the bridged seat's quiet main-phase windows an allocation head decides whether to search (`-searchalloc 0.01855 -searchfloor 0.1`). A searched window plays every non-mana option, pass included, on its own determinised copy for 2 paired rolls; the network plays each copy to the seat's next quiet window and the value head scores it. When the best option beats the natural pick by 0.10 of win probability, the option is sampled from a softmax at temperature 0.025.
- **The 12-05 read also searched follow-up answers** (`-searchsurf 2 -searchsurfcap 8 -searchactkinds entity_one,entity_set,mode`). That second stage ran on 43% of searched windows and took 40% of the search's worker time. It selected 475 answer overrides and moved 249 priority decisions across the bar, 170 up and 79 down (Neon and GPT, recomputed twice). The first draft left it out.
- **Counts at size** (both reviewers; this session recounted the rows): 110,214 searched windows in 5,000 games, 22.0 a game. The rule fired on 7,886 (7.2%). 98,310 have two or more valued options.
- **A search identifies an option by its display string, cut to 60 characters, and forces the first match.** Options that print alike are not told apart: 39% of usable windows hold a repeated label and 27% hold one shared by distinct candidates of the network (Neon; 26% after the encoder's grouping, GPT), mostly `Play land`, and 310 of 6,161 applied non-pass choices (5.0%) played a different card from the one indexed (GPT, recomputed; this session read one example, four lands with one value). Dropping every repeated label leaves 91,256 usable windows, and leaves 15% of the teacher's probability on those windows outside the tilt, most of it lands in a hand that holds two or more (Neon).
- **The values are consistent between rolls.** Across 390,360 option pairs the two rolls agree in sign 90.6% of the time, with a two-roll reliability of 0.90 (Neon). An earlier check against four-roll end outcomes read a slope of +0.351 ± 0.073 below the acting bar and −0.061 ± 0.110 at or above it ([measurements](m13-prescoping-measurements.md)).
- **A search copy's forced option is played by the network, not the heuristic.** The first draft carried ADR-0111's caution; [ADR-0114](../decisions/ADR-0114-m12-route-b-rescoped-void-rescue.md) had already retired it.
- **Cost.** 5,000 games took 4.85 hours with lookahead and the carry, 1.03 hours plain with the carry, and 0.90 hours plain without it. A searched run without the second stage is not timed; Neon estimates 3.3 to 3.5 hours.
- **Earlier distillation toward the search lost strength or showed nothing** ([ADR-0111](../decisions/ADR-0111-m12-build4-opening-targets-surface-site.md)): 7 to 9pp lost at full strength, and −0.7 ± 1.9pp at a gentler setting that changed three things at once.
- **The scorer pilot's lesson.** A fresh network distilled from `iter-405` reads about 0.7 to 1.2pp under it, so this pilot starts from `iter-405`'s own weights.
- **The two servings of `iter-405` are different functions** (`O-081`). The offline no-carry teacher's top option differs from the 12-05 read's natural pick on 6.3% of searched windows (Neon, all 5,000 games; GPT reads 6.1% on 108). The first draft's 15% matched the pick to the first option with its label and so counted the label fault. The value and allocation asks never used the carry.
- **What the second draft's reviews measured** ([GPT](../ops/gpt-lookahead-plan2-review-2026-12-13.md), [Neon](../ops/neon-lookahead-plan2-review-2026-12-13.md); two independent sweeps of the 12-05 rows with the offline no-carry teacher, which agree to three figures).

  | temperature, at full weight | gain across rolls, points of leaf value | divergence from the teacher, nats | top option changed | movement where the rule fired | on floor windows |
  |---|---|---|---|---|---|
  | 0.010 | +1.82 ± 0.03 | 0.60 | 29% | 0.66 | 0.098 |
  | 0.025 | +1.36 ± 0.02 | 0.24 | 19% | 0.53 | 0.047 |
  | 0.050 | +0.92 ± 0.02 | 0.094 | 12% | 0.33 | 0.026 |
  | 0.100 | +0.55 ± 0.01 | 0.030 | 7% | 0.17 | 0.014 |

  The table is on 91,273 windows; movement is mean total variation; errors are clustered by game. The gain is linear in a mixing weight and grows as the temperature falls, so it cannot choose a dose. About 80% of the movement is on windows where the rule did not fire. The tilt moves mean pass probability by at most +0.23 points on any dose, though the search rates pass best at 23% of the windows where the pick is a land.
- **The evaluation schedule** is 200 ordered rows, 195 unordered matchups of 111 decks, all in one connected component (recounted by this session).
- **The teacher without the carry** vetoes 1.76% of first non-pass attempts and caps 38 of 5,000 games (GPT and Neon, not recounted).

## The plan (third draft; the user's decisions of 12-13)

### One network, two doses, no separate control fit

- **The network is `iter-405`'s, from its own weights, served without the carry everywhere.**
- **The target.** Let p be the frozen no-carry teacher's distribution over the window's legal priority candidates. Let S be the candidates that map to exactly one searched option, whose option has two finite raw first-stage values, and whose label is not shared with a different candidate. Q is the mean of an option's two values. The target y keeps p outside S, and inside S it is p's mass on S redistributed in proportion to p times exp(Q / T). A window with fewer than two candidates in S is anchored. Pass is a candidate like any other. Void, skipped, single-roll and mana options keep the teacher's probability. Lifted values of the 12-05 rows are not used.
- **There is no mixing weight.** It scales movement as the temperature does and the offline gain is linear in it.
- **Two doses go into play: T = 0.05 and T = 0.025.** The values are not trusted more than lookahead trusts them, and 0.025 is lookahead's own temperature. No offline measure picks between them, since leaf value always prefers the sharper; play does. The user chose two arms over one on 12-13.
- **The loss** on a tilted window is the forward divergence of y from the student over the full candidate distribution. Every other factor of every window is anchored to the frozen teacher, combat included.
- **The value and allocation heads are frozen and carry no loss.** The student is served alone, so neither is read; its checkpoint drops the allocation fit and names the merged ability table.
- **There is no control fit.** With the tilt off the trainer must leave every parameter unchanged. As first coded it does not: the loss's gradient at equality is rounding residue, and Adam turns residue into a step of about the learning rate (both reviewers). The loss is built so its gradient is exactly zero when student and teacher agree, and the identity is tested through the optimiser for many steps, on the GPU, in the precision the fit uses.
- **A placebo stands in for the control, offline:** the same tilt with the values shuffled among a window's options in S.

### The batch and the folds

- **A batch of 256 is 64 tilted windows, 64 other windows of the searched games and 128 windows of the anchor stores,** each window at equal weight. A pass over the tilted windows is about 1,400 steps.
- **Folds are by unordered matchup, across every store.** A tenth of the generation's matchups are the development fold; games of those matchups in the anchor stores are held out with them. The 195 matchups of the evaluation schedule are not generated on.
- **The checkpoint the development fold checks is the one served.** There is no refit on all the data.

### Phase 0: offline, on games already on disk

The 12-05 read's games are on seeds no read of this pilot uses. They are read as a stream from the workers' files.

1. **The label audit and the join.** A window's identity comes from the allocation's sequence, skips included, checked against the census and the observation's decisions; the present matcher stays as a cross-check, and rows the two disagree on are set aside and counted. A table reconciles searched rows through matched rows, candidates, S, the attempted and the realised choice.
2. **The dose table is a check, not a selector.** The build reproduces the table above within its errors, with each direction of pass movement and the placebo beside it.
3. **A disposable fit at each dose** on nine tenths of the 12-05 matchups, with the batch above. Its statistic is G: over held-out tilted windows, the mean of Q at the student's top candidate in S minus Q at the teacher's top candidate in S, with errors clustered by matchup, and the student's mass on S reported beside it.

**A dose is dropped** if G's lower one-standard-error bound is at or under zero, if G does not exceed the placebo's, or if it breaks a limit. **The pilot stops** if both doses are dropped. Phase 0 costs about one GPU hour and no generation. It cannot say whether either dose wins games.

**Limits, frozen 12-13 after Phase 0** (the user, on [Astra's review](../ops/gpt-phase0-review-2026-12-13.md)). Every limit is fixed against the frozen teacher, read as the point estimate at each checkpoint with its matchup-clustered error printed beside it; a checkpoint that breaks one is not eligible, and a limit with nothing to read fails closed.

- **Anchored priority divergence at most 0.010 nats,** checked on the searched games' other windows and on the anchor stream apart; both must pass.
- **Pass on anchored windows moved by at most 1.0 point toward and at most 1.0 point away,** each direction checked on the same two streams apart. The signed shift is printed, not checked.
- **Every other served factor at most 0.025 nats a real choice,** X included, each factor pooled over every stream it is read on.
- **Mass on void options up by at most 0.001,** the signed rise over the tilted windows. Identity-only void mass, the positive part and greedy void picks are printed beside it, not checked.
- **Printed, not checked:** the priority divergence on anchored windows whose teacher's top pick is a play rather than pass (0.017 at Phase 0's sharper checkpoint against 0.0033 pooled), and the placebo, whose movement is a diagnostic and sets no allowance.

Phase 0 read these limits as follows: the starting values, with void tripping on both placebos and the sharper dose at step 1,000 only. A placebo-relative rule was proposed and set aside: a shuffled fit moves the network more than either dose, and the served network must keep the teacher's behaviour whatever a placebo does.

### The games

- **5,000 games of `iter-405` with lookahead on priority options only,** without the carry, against the plain heuristic: 500 random matchups of the pool that are not on the schedule, five games a matchup in each seat, seed base 20270501. Flags: `-search -searchrate 1 -searchrolls 2 -searchact 0.10 -searchtemp 0.025 -searchalloc 0.01855 -searchfloor 0.1`, greedy, `--no-carry`, the merged ability table, labels on. The allocation's weighted recall is recomputed on these games and reported; under 80% is talked over.
- **The same 5,000 games without lookahead,** for the lift alone. They are not trained on.
- **The anchor's other windows** come from the 32 `iter-405` stores of the scorer pilot (`onp405-*`, `v2t405-*`), with the teacher's seat only in the eight heuristic stores and the two crashed games left out. The teacher's distribution is recomputed on them without the carry.
- **Option identity in the search** (`O-085`) is fixed before the generation. The sizing of 12-13 found about 90 to 130 lines in four files, all on paths only a searched game runs. An option is keyed by its host card's id, its label and its ordinal among that host's options with that label; the game copy keeps card ids. Each option of a search row then carries the host's id, the ability key and its index in the natural ask's list, and the join uses those in place of the label, so the repeated-label exclusion does not apply to the generation and lands in a hand of several are valued each on its own. The fix lands on a `forkcheck` proof that games without search are unchanged, and the pin moves; a smoke of searched games checks that every applied choice plays the card that was indexed. Phase 0 reads the 12-05 rows, which have no identity, under the label rule.

### The fit

- **Model weights only, a fresh optimiser, weight decay zero, the ability projection at the pointer frozen** (weight and bias; both are zero in `iter-405`).
- **Learning rates 3e-6, 1e-5 and 3e-5** with a 150-step warm-up, checkpoints every 500 steps to 4,000, step zero included. For each dose the served checkpoint is the earliest in steps, the lower rate first, whose G on the development fold is within one matchup-clustered standard error of the best and which is inside the limits.
- **A shakedown of 500 games for each dose** (base 20270510) before any strength read. It stops a dose at ten or more capped games, at a first-attempt veto rate of 3.5% or more, at any crash, or at a first-ask pass rate more than 2 points from the teacher's on the same games.

### The reads

Every strength read is on the generation's jar, without the carry, against the plain heuristic on the evaluation schedule, on seed bases 20270511 and 20270512 (5,000 games each, 10,000 pairs; a paired standard error near 0.47pp, and perhaps 0.40). Errors are by game, with the matchup-clustered error beside them and each base printed apart.

| read | what it is | cost |
|---|---|---|
| the lift | the generation's lookahead games minus its plain games, 5,000 pairs | in the generation |
| each dose | the dose's network minus `iter-405`, 10,000 pairs | 1.8 h for `iter-405`, 1.8 h a dose |
| the head to head | the better-reading dose against `iter-405` at one table, 5,000 games a seating (base 20270513); run only if its paired read is +0.3pp or more | 3.7 h |
| held-out precons | the passing dose minus `iter-405`, 2,000 pairs (base 20270516); run only on a pass | about 1 h |

A pass costs about 23 box hours (1 offline, spent; about 4.3 of generation; about 6.5 of fits, most of it the 48 checkpoint reads at about 5 minutes each; 1 of shakedowns; 5.4 of paired reads; 3.7 of head to head; 1 of precons). A stop at the lift costs about 4.3 from Phase 0, and a fail about 17. A second tranche of the lift adds about 4.3. The fits' figure was 1 until Phase 0 timed an evaluation.

### The lines (agreed by the user 12-13; written before anything runs)

1. **No object.** If the priority-only, no-carry lift is under t = 1, the lift is unconfirmed at this size and nothing is fitted. Between t = 1 and t = 2 one second tranche of 5,000 pairs is generated (base 20270502, 500 further matchups), the two are pooled, and the pooled lift is judged at t = 2; its searched games join the training set. There is no third tranche. A stop here leaves the transfer question open; it is not a result against the engine as a source.
2. **Pass.** A dose's network minus `iter-405` is +1.0pp or more. This recipe made `iter-405` a point stronger against the heuristic, and the charter's test of the three sources starts with the engine. It does not say what share of the lift transferred; the gain is printed beside the lift.
3. **Fail.** Both doses read under +0.3pp. This is a decision to put the recipe aside, not a proof.
4. **Unclear.** Otherwise. The user chooses between one doubling of the better dose's paired read to a fixed 20,000 pairs (bases 20270514 and 20270515), judged on lines 2 and 3, and moving on with the question open. There is no second doubling.
5. **The head to head is reported beside the lines and decides nothing by itself.** A loss at t under −2 suspends a pass until it is talked over, and a score at or under one half is said aloud.
6. **The precon read is reported beside a pass and decides nothing by itself.**

**Three readings of these lines (agreed by the user 12-14, after the generation and before any strength read).**

- **A dose that is not read cannot pass, and fail is read on the doses that were read.** A dose is not read when the checkpoint rule picks step zero for it or the shakedown stops it. With one dose read, line 3 is that dose under +0.3pp.
- **One surviving dose goes on to the strength reads alone.**
- **The precon read waits while the head to head suspends a pass.** It plays once the suspension is talked over and lifted.

**What the lines can resolve.** At 0.47pp one dose with a true gain of +1.2pp passes about two times in three, and a true gain of zero passes about 2% of the time. With two doses a pass by chance when neither helps is about 3%. A true lift of +1.2pp clears line 1 about 57% of the time at first and more with the tranche. A network that gains against the heuristic and is level head to head passes; the head to head suspends a pass only on a clear loss.

### The result (12-14)

**A pass on line 2: these two networks are stronger than `iter-405` against the heuristic, and whether the gain is a point or more is not resolved.** The figures are the [packet](../generated/arms/v2-lookahead-pilot.md)'s, and two reviews reproduced them from the workers' files ([Astra](../ops/gpt-la-close-review-2026-12-14.md), [Neon](../ops/neon-la-close-review-2026-12-14.md)).

| Read | Figure | Line |
|---|---|---|
| The lift of the search that made the targets (line 1) | +1.72 ± 0.53pp on 4,998 pairs (t +3.22) | confirmed; no second tranche |
| The allocation's recall | 0.908 ± 0.010 | above 80% |
| T 0.05 minus `iter-405` | +1.13 ± 0.38pp on 9,997 pairs (t +3.00; ± 0.40 by matchup) | pass |
| T 0.025 minus `iter-405` | +0.98 ± 0.41pp on 9,998 pairs (t +2.41; ± 0.42 by matchup) | unclear on its own; the other dose passes |
| T 0.05 minus T 0.025, paired | +0.14 ± 0.34pp on 9,997 pairs | not told apart |
| Head to head, T 0.05 against `iter-405` (line 5) | 0.5042 ± 0.0031 on 9,998 games (t +1.35) | no suspension |
| Held-out precons, T 0.05 minus `iter-405` (line 6) | +0.30 ± 0.76pp on 1,999 pairs (t +0.40) | reported; decides nothing |

**What the pass bears** (the two reviews' readings, which agree):

- **A gain over zero is well supported for these checkpoints against the plain heuristic on the pool's decks.** The interval on T 0.05 by matchup is about +0.3 to +1.9pp, and the two doses' mean is +1.06 ± 0.37pp.
- **A gain of a point or more is not resolved.** The pooled figure is 0.13pp over the line, a third of one error. Taking the better of two doses whose reads correlate at 0.63 adds about that much by itself (Neon's computation).
- **T 0.05's two seed bases disagree:** +0.18 ± 0.53pp on 20270511 and +2.08 ± 0.54pp on 20270512, a split of 1.90 ± 0.85pp by matchup. No one matchup or deck carries it.
- **The two doses are one fit seed, one data order, one rate and one step,** and their weight changes have cosine 0.92. They corroborate each other and are not two replications. The errors hold no variance from refitting, regenerating or reselecting, so the read is of two checkpoints and not yet of the recipe.
- **The head to head and the precon read detect no difference at their sizes.** Neither shows the gain carries beyond the heuristic or the pool, and neither rules it out (the precon interval is about −1.2 to +1.8pp).
- **Nothing here says what share of the lift transferred.** The lift and the gain are on different matchups.

**What the design does not rule out.**

- **A gain from the perturbation and not from the values.** No shuffled-value fit on the generation's games was played. Phase 0's shuffled fits learned no G and drifted more than either dose, which makes this unlikely and does not test it in games.
- **A gain that is specific to the heuristic opponent.**
- **A gain that does not repeat** with another fit seed or generation, does not compound over a second round, or does not appear on v2's own network.

On disk already, the reviews find that main-phase priority choices carry nearly all of the net gain (a net +119 of T 0.05's +113 score-changing pairs), and that schedule matchups absent from the anchor stores gain as much as those present (+1.20 ± 0.67pp against +1.10 ± 0.45pp), so familiarity with the schedule is not the explanation.

**Departures from this plan,** none of which changes a figure:

- The later stages' code landed while the generation played, not before any game.
- The verify's tolerance for a scan mismatch on a naturally played row was set after the generation stopped on one such row (`O-087`).
- The anchor's development fold holds out games as well as matchups.
- The three readings above were agreed after five of the six fits had logged their evaluations, and before any strength game.
- The closing session filled the arm file's reads from the pilot's own evidence by hand.

**What follows (the user, 12-14):** the test of the three sources (`O-011`) starts with the engine, with these limits written beside it. The pass picks an order of testing and does not pick v2's source. The reviews' replication reads are not run; a [second round](v2-lookahead-round2.md) of the recipe asks whether the gain adds again (`O-089`).

## What has to be built

In order, and all of it before any game is played:

1. **The arm file and the seed manifest,** with every line above as a rule; the close report's bound on `max` is strict, so a rule at t ≤ −2 needs a test of its own, and a read on two bases needs both recorded.
2. **A streaming reader of the workers' files and the join** by allocation sequence, with the present matcher as the cross-check and the reviewer's wrong-window example as a regression test.
3. **The target,** with hand-computed tests: pass, equal values, one roll, zero mass, repeated labels on one candidate and on two, masked candidates, extreme logits, mass kept outside S.
4. **The loader:** forced single-option asks and veto retries kept out of the priority examples; seat filters; folds by unordered matchup across stores; the three-stream batch.
5. **The `AnvilNet`-to-`AnvilNet` factor loss** with all four combat outputs, the trigger mapping kept, a gradient that is exactly zero at equality, and the identity test through the optimiser.
6. **The checkpoint:** model weights only on the way in; on the way out the teacher's configuration with the allocation fit dropped and the merged ability table named; a round trip through the server with the same greedy choices as `iter-405` on both seats.
7. **The offline evaluator:** G on a fixed population, the placebo, movement in each direction, per-factor divergence, clustered errors.
8. **The generation and read scripts** (`final_read.py` with the flags above and an explicit ingest), the round's script, and the shakedown's counts.

Each piece is reviewed by Astra and Neon before it lands.

## What is still open

Nothing. The limits were the last open item; they are frozen above.
