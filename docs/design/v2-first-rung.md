# The first rung: the heuristic's games, the fits and the bars

**Doc status:** living · **agreed with the user 12-23.** It fills in what [m14-plan.md](m14-plan.md), Build 3, leaves open: how the teacher's games are generated, what they cost, what is held back, and the bar a task must pass to be served (`O-145`). The pilot of step 1 is read (12-25, [record](m14-running-record.md)): its bars hold, and the 46,080 and 4,608 games are about 21 hours at sixteen workers. The label games are whole since 12-26 (`v2-labels`). The smallest budget and the largest are fitted and read (sections 3a and 3b), and the middle one is skipped by the user's word of 12-28. The section "Decided by the user, 12-23" holds the four choices.

v2 starts from an empty network that learns to copy the heuristic on every ask. This page is that step on the pool `cf2ca6ba`. The precon pool runs the same recipe later, with its own games.

## What is already agreed

- The teacher is the heuristic in both seats, with every ask recorded (the user, 12-15).
- The budgets are 11,520, 23,040 and 46,080 games, each holding the one before it, fitted at the same number of optimizer steps ([plan](m14-plan.md), Build 3).
- A task is served when it passes its own bar, and the bar is "not dramatically worse than the teacher", with a floor under the count of examples (the user, 12-17; `O-145`).
- Outcome training may start when the network, with no handover, wins at least 0.40 of 5,000 games against the heuristic.

## What was measured, 12-23

The counts are from 24 recorded games on `cf2ca6ba` (`vf3-fold-on`) and 80 on the precon pool (`px-v7a-rec`), by `scripts/v2_corpus_count.py`. An example is an answer of the heuristic that stood, was replayed and had more than one choice. The pool's counts are from few games, so a rare task's figure is rough.

| | `cf2ca6ba` | precon |
|---|---|---|
| Positions a game | 703 | 606 |
| Examples a game | 522 | 358 |
| Encoded size of a position | 22.0 KB | 20.0 KB |
| Encoding, one core | 1.7 ms | 1.8 ms |
| Recorded game, eight workers, shared box | 27 s (first 52 games) | 15 s |

**Generation is affordable.** At those rates eight workers record about 1,000 games an hour on `cf2ca6ba`. All 46,080 games would take about two days at eight workers and about 20 hours at twenty, if the speed holds with more workers; that is not measured. The frames take about 140 KB a game, 6.6 GB in all.

**The trainer cannot hold these games.** It keeps every encoded position in memory. 11,520 games are about 180 GB and 46,080 about 710 GB, and the box has 62 GB. A reader that streams games from disk is needed before any fit (`O-217`). Encoding is cheap enough to do as it reads: about 16 core-hours for the whole corpus.

**The common tasks have far more examples than they need, and a few rare ones set the size.**

| Task | Examples a game | In 11,520 games | In 46,080 games |
|---|---|---|---|
| priority | 387 | 4,460,000 | 17,800,000 |
| pay | 69 | 798,000 | 3,190,000 |
| attack | 10.8 | 125,000 | 499,000 |
| target | 10.4 | 120,000 | 478,000 |
| block | 3.3 | 38,000 | 152,000 |
| cost | 2.3 | 26,000 | 104,000 |
| mode | 1.0 | 11,500 | 46,000 |
| announce (an X or an optional cost) | 0.58 | 6,700 | 27,000 |
| replacement, damage | 0.25 | 2,900 | 11,500 |
| color | 0.17 | 1,900 | 7,700 |
| vote, ability_one | 0.08 | 960 | 3,800 |
| number, binary | 0.04 | 480 | 1,900 |

Tasks seen in no pool game (`pile`, `divide`, `free_cast` and `ability_set` among them) are met on the precon pool at 0.01 to 0.10 a game.

## The plan

### 1. Before any label is written

1. Interface version 7 is the pin.
2. The speed work is done (`O-215`, `O-216`), since it sets this step's cost and the main run's.
3. The streaming reader is built and gives the same batches as the reader in memory on a small store (`O-217`).
4. **A pilot of 500 games** runs the whole path: generate, check, fit, serve. It must pass the frame check and the bar check with its self-test. The share of plays that replay is at least 97% (it is 98.7% over 128 games). The share of leaves outside the text tables is read (`O-142`). The user ruled 12-25 that it must be none: both tables are extended from the label games before the first fit, and `scripts/extend_v2_tables.py check` over every game must find nothing outside.

### 2. The games

- **46,080 games for training, made in one go in nested order.** The small budgets are its first 11,520 and 23,040.
- **4,608 more games are held out,** on seeds of their own. Every fit is read on the same ones. In a rare task they hold about 180 examples, enough to see a large gap and not a small one.
- **The schedule is the pool's own:** decks are paired in shuffled passes, so that each of the 113 is played equally often.
- **Raw frames are kept.** A change to the reader or the network then needs no new games. A change to the fork's format does.

### 3. The fits

- **The smallest budget is fitted first and played,** 1,000 games against the heuristic. It finds a broken path a day early, and decides nothing else.
- **The three budgets are then fitted at matched steps** with one seed, and read on the held-out games. The largest is the one served. If the two larger budgets read level, the precon pool's rung is generated at 23,040. **The middle budget is not fitted** (the user, 12-28), so the precon rung is generated at 46,080: the fit costs about what the smaller generation would save. **Level** is the user's rule of 12-25: the 95% interval of their difference in whole-answer agreement, game against game on the same held-out games, lies inside ±0.5pp, and the bar lets the same tasks through (`scripts/v2_fit_compare.py`).
- **The value head is cut from the trunk** (`value_stopgrad`, the default since 12-25; `O-229`). Joined, it learned its training games' winners by heart. Its own fit comes after, before the main run takes it as a baseline.
- **The recipe is registered** (12-27, by the user's word after the trials of section 3a; it adds three changes to the recipe of 12-26, `O-233`): 96,000 steps at batch 256 for every budget. `priority` is drawn at 0.15 of its examples and `pay` at 0.3, so the steps are about 15 passes over the smallest budget, 7 over the middle one and 4 over the largest. The learning rate is 1e-4 with a warm-up of 1,000, and falls in a line to zero from 80,000 steps to 96,000. A set is learned in any order, and the value head's gradient is clipped apart. The seed is 0, the salt 0, the constants 64, the value head cut, the text tables `cf2ca6ba-v2` and `abil-cf2ca6ba-v2`. A state is kept every 4,000 steps. `scripts/v2_rung_fit.sh` holds the flags.
- **The largest budget is fitted next** (the user, 12-27), and the middle one waits on its read. The smallest budget's fit is on the recipe of 12-26 and is not made again, so its figures and the largest's differ by the recipe as well as by the games.
- **A fit is read at its last state on all 4,608 held-out games,** and the bar is taken there. The states at 32,000, 48,000, 64,000 and 80,000 steps are read on the first 1,024 beside it. If the state at 80,000 lets through more tasks than the last, the falling rate is the suspect and the choice of state is talked over with the user before anything is served.
- **A fit takes about 7.6 hours.** The pilot fits stepped at about 890 examples a second from disk (12-25).
- **The smallest budget's 1,000 games are played with every task served** (`--serve-all`), as a first look at the path. A task the bar withholds is a handover since 12-28 (`O-228`; [contracts](v2-contracts.md), 2.2.2), so the bar can be served. A game with over 5% of a seat's choices handed over still gives no outcome.

### 3a. The trials before the larger fits (12-27)

The user approved short trials of three changes before the two larger budgets are fitted (`O-233`). The rules below were written before any trial was read. `scripts/v2_recipe_trials.sh` runs them.

| Trial | Starts from | Steps | What it changes | Read beside |
|---|---|---|---|---|
| `seed1` | nothing | 4,000 | only the starting weights | the second fit's state at 4,000 |
| `any` | nothing | 4,000 | a set's step is right at any pick of the teacher's that is left, and the picks before it stand in a drawn order (`any_order`) | the same |
| `apart` | nothing | 4,000 | the value head's gradient is clipped apart (`clip_apart`) | the same |
| `cool` | the second fit's state at 80,000 | 16,000 | the rate falls in a line to zero at 96,000 (`cool_from`, `cool_to`) | the second fit's state at 96,000 |
| `all` | the same | 16,000 | the three together | the same, and `cool` |

Each is read on the first 1,024 held-out games, game against game (`scripts/v2_fit_compare.py`). `seed1` says how far two fits of one recipe differ at 4,000 steps, and a difference no larger than that is no finding.

- **`any` is taken** when the surprise at `cost` and at `attack`, in any order, is lower than the reference's by more than `seed1`'s differs from it, and the mean agreement over tasks is not lower by more than `seed1`'s.
- **`apart` is taken** unless its mean agreement over tasks or its agreement over answers is lower than the reference's by more than `seed1`'s. It is a repair of a coupling nobody chose, so it need only do no harm.
- **`cool` is taken** when its agreement over answers is higher than the reference's with a 95% interval above zero, and its mean over tasks is not lower.
- **`all` decides nothing alone.** It shows whether the changes taken together do harm the single trials did not show, and whether `cost` comes under its bar. If it reads worse than `cool` in agreement over answers, with the interval below zero, the recipe is not registered before that is explained.
- **The health check** (`scripts/v2_health.py`) raising its alarm on any trial refuses that trial's change.

The held-out games of these trials are the first 1,024 of the 4,608 that the bar is read on. Two or three choices made on them bend a later read of the bar very little, and no figure of a trial is quoted as the recipe's.

**Read 12-27** ([record](m14-running-record.md), 14:15). The rules take all three changes, and no trial raised the health alarm. The recipe is registered anew only on the user's word.

| Trial | Agreement over answers | Mean over tasks | Surprise at `cost` | Tasks through the bar |
|---|---|---|---|---|
| `any` | +0.60 ± 0.07pp | +2.1pp | 1.627 against 1.773 | not compared |
| `seed1` | +0.40 ± 0.08pp | +1.9pp | 1.689 against 1.773 | not compared |
| `apart` | +0.19 ± 0.06pp | +1.2pp | 1.744 against 1.773 | not compared |
| `cool` | +0.60 ± 0.05pp | +0.4pp | 1.642 against 1.100 | 7 against 16 |
| `all` | +0.64 ± 0.06pp | +0.6pp | 1.604 against 1.100 | 10 against 16 |

- **The falling rate makes the smallest fit overconfident.** It agrees more often and is surer where it is wrong, after about 15 passes over 11,520 games. One divisor a task takes the surprise under the reference's and changes no greedy choice.
- **The smallest fit is best by the bar between 32,000 and 64,000 steps,** 5 to 10 passes, where 22 tasks go through, `cost` and its cast among them. At 96,000 steps 16 do.
- **A fit's read therefore takes the states along its length** and not the last alone. The state before the rate falls is read beside the last.

### 3b. The largest budget's fit (12-27)

The fit `v2-rung-46080` ran whole, and its last state is read on all 4,608 held-out games ([record](m14-running-record.md), 12-27 23:40). It lets through 28 of 34 tasks, the whole of the cast among them. The smallest budget's fit let through 15.

The states along its length, on the first 1,024 held-out games, beside the smallest budget's fit where that was read:

| Steps, thousands | 32 | 48 | 64 | 80 | 96 |
|---|---|---|---|---|---|
| Agreement over answers | 0.920 | 0.929 | 0.934 | 0.940 | 0.951 |
| The smallest budget's | 0.919 | 0.927 | 0.933 | 0.936 | 0.937 |
| Tasks through the bar | 23 | 25 | 25 | 27 | 27 |
| The smallest budget's | 22 | 22 | 22 | 21 | 16 |
| Surprise at `cost` | 0.827 | 0.783 | 0.659 | 0.614 | 0.499 |

- **The last state is the one to serve.** It lets through the same tasks as the state at 80,000 steps and agrees more often by 1.12 ± 0.06pp.
- **More games keep the fit from going stale, and the falling rate then pays.** Before the rate falls the two budgets agree with the heuristic about equally often. The two recipes differ as well, so the gain is not the games' alone.
- **In play it scores 0.434 ± 0.016 over 996 games against the heuristic,** with every task served ([packet](../generated/arms/v2-rung-46080.md)). The smallest budget's fit scored 0.406 ± 0.016 on the same seeds, and the difference of 2.6 ± 1.9pp is not settled.

### 3c. The value head's own fit (planned 12-28, `O-229`)

**Approved by the user 12-28.** The main run takes the value head as its baseline. The head that the imitation fit made in passing jumps by 0.110 between neighbouring choices, and about two thirds of that is taken back at once ([record](m14-running-record.md), 12-28 08:30). The jump is 0.095 from one priority ask to the next, and 0.15 to 0.17 where the kind of ask changes, as from a play to its payment. The mean of a seat's last eight values predicts the result better than the last alone (Brier 0.1688 against 0.1741).

**The question** is whether the trunk that copies the heuristic holds a steady estimate that a better head can read, or whether the value needs more layers of its own.

1. **Store the trunk's output once.** `v2-rung-46080/iter-0024` reads 16 choices of each seat of the 46,079 training games, eight pairs of neighbours drawn evenly over the game, and every choice of 1,024 held-out games. Two vectors are kept for each: the state's readout, which the present head reads, and the mean of all tokens. No game is played.
2. **Fit four heads on what is stored,** each in minutes and with the trunk frozen: the present shape on the readout; the same on both vectors; each of the two again with a second term that pulls the values of neighbouring choices of one game together. The term's weight is chosen on 512 of the held-out games and read on the other 512.
3. **Read each beside the present head** on the same held-out games, a game as one draw: the cross-entropy, the calibration by tenths, and the share of a step's variance that the next step takes back.

**The rules, written before any fit:**

- **A head is better** when its cross-entropy on the 512 games is lower with the 95% interval of the difference below zero, or not higher by more than 0.005 with the jitter's share at most half the present one's. The pull alone can make a value steady by making it blind, so a steadier head that predicts worse is refused.
- **If a frozen-trunk head is better,** it replaces the present one, and the look at the trace is taken again with it.
- **If none is,** the trunk's two stored vectors are the limit, and not yet the trunk. The next trial is a branch: layers of the value's own that read all of the trunk's tokens, with the trunk still frozen (the user, 12-28). A second network comes only after a branch has failed.

**What it does not settle.** The heads learn from the heuristic's games, so a value read on another player's games stays off by that player's strength. The main run learns the head on its own games as it goes.

**Read 12-28** ([record](m14-running-record.md), 09:30), on the 510 scored games of the reading half. All four heads are better by the rule.

| Head | Cross-entropy | Less the present head's, 95% | Jitter's share | Step |
|---|---|---|---|---|
| The present one | 0.465 | | 0.66 | 0.109 |
| On the readout | 0.455 | -0.010 ± 0.007 | 0.66 | 0.114 |
| On the readout, with a pull of 0.1 | 0.459 | -0.006 ± 0.006 | 0.57 | 0.082 |
| On the readout and the tokens' mean | **0.440** | **-0.025 ± 0.010** | 0.68 | 0.106 |
| On both, with a pull of 0.3 | 0.451 | -0.014 ± 0.007 | 0.50 | 0.059 |

- **The trunk holds more of who is winning than its readout shows.** The mean of its tokens, the crudest look at them, gives most of the gain. A branch that reads the tokens with layers of its own is therefore worth its trial, though the rule did not call for it.
- **The pull buys steadiness with prediction.** It halves the step and gives up about half the gain. No head brings the jitter's share to half the present one's.
- **The network is not changed yet.** The head that reads both vectors stands ready (`data/training/v2-value-fit/heads/both.pt`), and the branch is read beside it, so the network's shape changes once.

### 3d. A branch of the value's own (planned 12-28, `O-229`)

**Approved by the user 12-28.** The mean of the tokens is a crude look, and it gave most of the gain in 3c. This asks whether layers of the value's own, reading every token, find more.

- **The branch** is two transformer layers of the trunk's own shape on the trunk's output, and then the head `both` of 3c on the branch's readout and the mean of its tokens. With its layers silent it is `both`, so it can only add to it. The trunk stays frozen, so no play changes.
- **The fit** takes the choices of 3c: 16 a seat of the 46,079 training games, in pairs of neighbours, about four passes over them. Three heads learn side by side from the same draws: the branch, the branch with the pull of 0.3 that 3c chose, and `both` again as a check of the shorter fit. Each is kept at the step that reads best on the 1,024 held-out games of 3c.
- **The read** is on 1,536 other held-out games, every choice of them, which no value head was chosen or read on. The reference is 3c's stored `both`. The 1,195 played games of the trace's look are read too, and decide nothing.

**The rules, written before any fit:**

- **The branch is taken** when its cross-entropy is lower than `both`'s by at least 0.005, with the 95% interval of the difference below zero, a game as one draw. A smaller gain does not pay for two more layers at every position.
- **The pulled branch is taken instead of the plain one** when it passes the same rule and its jitter's share is lower.
- **If neither passes,** `both` goes into the network. A second network is then talked over with the user. A branch still improving at its last step has not failed, and the record says which it was.

**Read 12-28** ([record](m14-running-record.md), 12:55), on 778,686 choices of 1,533 scored games. Both branches pass, and by the second rule **the pulled branch is taken**.

| Head | Cross-entropy | Less 3c's `both`, 95% | Jitter's share | Step |
|---|---|---|---|---|
| The present one | 0.500 | +0.025 ± 0.006 | 0.67 | 0.110 |
| `both`, of 3c | 0.475 | | 0.67 | 0.107 |
| `both`, on this fit's draws | 0.482 | +0.007 ± 0.002 | 0.65 | 0.106 |
| The branch | 0.445 | -0.030 ± 0.011 | 0.68 | 0.095 |
| **The branch, with a pull of 0.3** | **0.427** | **-0.049 ± 0.009** | 0.49 | 0.049 |

- **The pull now helps the prediction as well.** The plain branch learns the training games too closely: it reads better than the pulled one on them and worse on new ones. It is also overconfident, winning 6% of the games it puts at 3%. The pulled branch wins 5% of those it puts at 4%.
- **The fit lacks its last 400 steps of 5,600.** One batch of long positions did not fit in the card's memory. The rate was near its end, and the pulled branch's curve had gained 0.0006 over the last 400 steps it ran.
- **It is in the network since 12-28** (`net.ValueBranch`; the state is `data/training/v2-value-branch/net`). In exact arithmetic every score and every drawn answer is the old network's, on 62,251 held-out choices of all 34 tasks. Two reviews pass it ([Astra](../ops/gpt-value-branch-review-2026-12-28.md), [Neon](../ops/neon-value-branch-review-2026-12-28.md)).
- **The pull belongs to this fit and not yet to the main run.** There the value learns from a target that already leans on its own later values, against which the pull is 2.2 times as strong as the loss it steadies (`O-238`).

### 4. The bar for a task

A task is served when all three hold, read on the held-out games.

1. **Enough data:** at least 1,000 training examples and 100 held-out ones.
2. **It has learned:** its surprise at the teacher's answers is at most half that of the prior, which knows only the kind of ask and how often each kind of answer is given. A set's picks count in any order, for both. The 95% bound of its lead over the prior in whole-answer agreement, taken on the same answers with a game as one draw, is above zero.
3. **It uses what it is shown:** each input that version 7 added has a nonzero gradient.

**A task the teacher always answers the same way has a bar of its own** (the user, 12-23). Where the prior's whole-answer agreement on the held-out games is 99% or more, as for playing first, there is nothing for the second line to beat. The network's whole-answer agreement must then be 99% or more, and the first line holds as for any task. The report lists such a task as copied, with nothing learned.

A task that fails the first is given targeted games: decks that hold its cards, up to 4,608 more. If it still fails, the heuristic answers it and the report says so.

A task that fails only the second may be one where many answers are equally good, such as which land to tap. It is played: 1,000 paired games with the network answering it against the heuristic answering it. It is served unless it loses more than 3pp. On 1,000 pairs that resolves only a large loss, which is what "dramatically" asks.

Tasks inside one cast (mode, target, cost, payment) are served together or not at all.

### 5. The close

The whole-game reads are the plan's: 5,000 games against the heuristic, 5,000 on held-out precons, and the value head's calibration. The floor is 0.40. Copying the heuristic exactly would score 0.50.

**The first is read, 12-28:** `v2-rung-46080/iter-0024` scores 0.424 ± 0.007 on fresh seeds, over the floor. The other two are not run.

## What the labels cannot teach

- **About 1.3% of the heuristic's plays give no label,** because the replay did not match (2.0% in the pilot). The choice of the play itself is kept where the play was legal, made and on the menu (`O-221`).
- **It always chooses to play first,** so the network learns that and nothing about when to draw.
- **It activates mana abilities outside a payment 13 times in 240 games,** and v2's seat is not offered them (`O-159`).
- **Its own mistakes are copied.** The main run is what improves on them.

## Decided by the user, 12-23

The user accepted the four recommendations of the draft.

1. **The whole corpus is generated:** 46,080 games, since the rare tasks need the count.
2. **The speed work comes before the games** (`O-215`, `O-216`).
3. **The bar for a task is the one above.** Half of the prior's surprise and the 3pp are judgement with no evidence behind them. They are fixed before a fit is read and are not moved after.
4. **A rare task may stay with the heuristic for the first rung,** reported by name. The rung's coverage is then not certified for that task, and the outcome run may still start.
5. **A task the teacher always answers the same way** passes on 99% agreement and is reported as copied, with nothing learned. This was added the same evening, before any fit was read.
6. **Three rules of the read** (12-25, after the pilot fits and before any fit of the rung was read). A set is scored in any order. The network's lead over the prior is bounded on the same answers. "Level" has the definition in section 3.
