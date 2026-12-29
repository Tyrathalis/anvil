# The outcome's calibration: what the main run would learn from

**Doc status:** living · the plan and results of Build 3's calibration ([m14-plan.md](m14-plan.md), Build 3, item 5). The first reads are read (12-28); their rules were written before the games were read.

The main run learns from games the network plays with its answers drawn, and not from the heuristic. These reads look at that signal before any weight moves (`O-235`, `O-237`, `O-238`).

## The games

`v2-sampled-1`: 1,000 games by `v2-rung-46080/iter-0024`, every answer drawn at temperature 1, on seed base 20290101, which is this calibration's alone. Half are self-play, and half are against the heuristic with a quarter of all from each seat. The network plays the 28 tasks its held-out read let through. No strength is read from these games. The driver is `scripts/v2_sampled_play.sh` and the instrument is `scripts/v2_outcome_probe.py`.

## The three reads and their rules (written 12-28, before the games were read)

An error is over games, and the two seats of a self-play game are one draw. The values and advantages are the state `data/training/v2-value-branch/net`'s.

1. **Does dropping the answers that did not stand push the policy by itself?** An answer the engine undid is in no gradient today. Two directions of the policy are read, play against pass and a sharper payment.
   - *The instrument's own check:* over all the answers drawn, a constant advantage gives no push. If it gives one past three errors, the read is void until that is explained.
   - *The rule:* the filter's own part is the push of the real advantages over the answers that stood, less their push over all the answers drawn. If its 95% interval leaves out zero in either direction, the outcome source is to learn from every answer drawn, the undone ones among them. Such an answer then has the advantage of what came of it, which is a return to about the same position, and no penalty.
2. **Where is the noise?** The policy's whole gradient is taken game by game and split by task and by how sure the network was. This read prices the games an update needs. No task is thinned or dropped on it alone.
3. **Does the pull help the value on the games it will learn from?** The value alone is fitted on half the games and read on the other half, both ways, with a pull of 0 and of 0.3 from the same start.
   - *The rule:* at the main run's trace of 0.97, the pull is kept if its cross-entropy after the last pass is lower than without it by more than twice the paired error. Otherwise the main run goes without.
   - A short fit of the value alone opens the main run if the arm the rule picks reads better than the start by more than twice its error.

## Results (12-28)

All 1,000 games were played and scored, 1,500 seat-games with 393,924 choices. The probability the server recorded for an answer is the one the trainer computes, to an RMS of 0.0012 in its log (`O-015`). The value reads 5.1 ± 1.4pp high against the heuristic. The figures are in `data/training/v2-outcome-probe/`.

**1. The filter pushes a little, and towards playing.** The check holds: a constant advantage over all the answers drawn pushes play against pass by +0.06 ± 0.06 a game (errors here are one standard error).

| Play against pass, a game | Push |
|---|---|
| The real advantages, over all the answers drawn | +0.0442 ± 0.0079 |
| The same, over the answers that stood | +0.0505 ± 0.0080 |
| The filter's own part | **+0.0063 ± 0.0026** |
| The filter's own part, on a sharper payment | 0.0000 ± 0.0042 |

- **By the rule, the outcome source is to learn from every answer drawn,** since the interval on play against pass leaves out zero. The change waits on the user's word, as it changes contracts 4.4.
- **The sign is not the one the review expected.** An undone play has a mean advantage of -0.015, so dropping it takes away a push against playing. With a constant advantage of one the filter does push towards passing (-0.46 ± 0.07 a game), so a value that drifts low would bring that push in.
- **The signal itself is clear:** the network should play somewhat more often than it does.

**2. The noise is in the asks the network is unsure of.** On 1,000 games a game's gradient has a mean square of 683, and the squared mean is 0.33 ± 0.11. The signal equals the noise at about 2,050 games, with 1,210 to 6,630 as the range.

| Asks | Answers a game | Share of the noise | Signal, squared |
|---|---|---|---|
| Sure (every step at 95% or more), all tasks | 320 | 7.9% | about 0 |
| Priority, unsure | 34 | 32.7% | 0.168 ± 0.057 |
| Payment, unsure | 14 | 16.2% | -0.002 |
| Attack, unsure | 4 | 12.4% | 0.042 |
| Target, unsure | 2.5 | 8.2% | 0.006 |
| Block, unsure | 2 | 3.6% | 0.007 |
| The rest, unsure | 9 | 19.2% | 0.003 |

The sure asks are 82% of the answers. Only the unsure priority asks and the whole have an error of their own. A tenth of the games hold half of the noise.

**3. The main run goes without the pull, and the value learns far more slowly.** Each fit read the half of the games it was not fitted on. The start reads 0.4384.

| Trace 0.97 | Pass 1 | Pass 2 | Pass 3 |
|---|---|---|---|
| Rate 1e-4, no pull | 0.4906 | 0.5181 | 0.4702 |
| Rate 1e-4, pull 0.3 | 0.4794 | 0.4967 | 0.4665 |
| Rate 3e-5, pull 0.3 | 0.4512 | 0.4529 | |
| Rate 1e-5, no pull | 0.4362 | 0.4377 | |
| Rate 1e-5, pull 0.3 | 0.4405 | 0.4437 | |
| Rate 3e-6, pull 0.3 | 0.4355 | 0.4367 | |

- **By the rule, the pull is off:** after the last pass at 1e-4 it reads -0.0036 ± 0.0043 against no pull. At 1e-5, added after the first fits were seen to fail, it does harm (+0.0060 ± 0.0029).
- **By the rule, no fit of the value alone opens the main run,** since the arm it picks reads worse than the start.
- **At 1e-4 the value forgets what it knew.** 500 games are few for 6.8 million weights. At 1e-5 or less it holds, and one pass gains no more than about one error (-0.0022 ± 0.0022). A second pass over the same games gains nothing. These rates were tried after the result at 1e-4 and have no rule behind them.
- **What follows for the recipe:** the value needs a rate of its own, at 1e-5 or under, and each game is learned from once.

## The policy's rate (rule written 12-28, before any pass was read)

Three runs start from the same state and take one pass over the same 1,000 games, at a policy rate of 1e-5, 3e-5 and 1e-4. The value's rate is 1e-5 in all three, the batch is 16 seat-games and the warm-up is 10 steps. Each game is read by the network before it is learned from, so the figures of the later games are of games not seen.

- **The rule:** the main run's rate is the largest that passes all three of these. Its policy has moved by a divergence of at most 0.02 a choice over the last quarter of the pass, a third of the guard M13 ran with. No task it plays agrees with the teacher less than the start does by over 5 points and twice the error, on 512 held-out games. The value's cross-entropy on the pass's games is not worse than at 1e-5 by over 0.01.
- **`gain` is printed and decides nothing.** It is the advantages times the policy's moves, summed over a game. To first order it is what the move adds to a game's score, and on 750 games it will hardly leave its noise.
- If 1e-5 fails, a smaller rate is tried.

**Read 12-28: by the rule the policy's rate is 1e-5.**

| Policy rate | Moved, last quarter | Tasks slipped | Priority, agreement (0.969 at the start) | Value's cross-entropy, heuristic and self-play |
|---|---|---|---|---|
| 1e-5 | 0.0050 | none | 0.967 | 0.456 and 0.427 |
| 3e-5 | 0.0535 | none | 0.941 | 0.463 and 0.432 |
| 1e-4 | 1.37 | 15 of those it plays | 0.744 | 0.619 and 0.572 |

- **3e-5 fails on the move alone,** and 1e-4 fails on all three. At 1e-4 the network has lost much of what the first rung taught it in 94 steps.
- **At 1e-5 the held-out value reads 0.399 against 0.397 at the start.**
- **`gain` as printed in these passes is void.** It multiplied the advantages by the log of the ratio, whose mean under the draws is minus the divergence, so a value that reads high makes it positive by itself. It read 2.4 a game at 1e-4, more than a game is worth. It now uses the ratio less one, which has mean zero. Whether the move at 1e-5 is in the right direction is therefore not known from these passes.

## The loop's trial (12-28)

`v2-loop-trial` played two batches of 480 games at these rates and learned from each once (`data/training/v2-loop-trial/ledger.jsonl`). It ran 1.2 hours with no refusal.

| | Batch 1 | Batch 2 |
|---|---|---|
| Score against the heuristic, answers drawn | 0.379 ± 0.031 over 240 | 0.402 ± 0.032 over 239 |
| The value's cross-entropy, heuristic and self-play, before learning | 0.427 and 0.415 | 0.374 and 0.426 |
| The value reads high against the heuristic by | 6.6 ± 1.9pp | 5.3 ± 1.8pp |
| Moved in the pass | 0.0015 | 0.0010 |
| `gain` a game, on games not yet seen | +0.0165 ± 0.0059 | +0.0052 ± 0.0044 |
| Hours: play, fit, look | 0.37, 0.16, 0.12 | 0.39, 0.15, 0.06 |

- **No task slipped by the watch's rule.** Blocking fell from 0.886 to 0.879 and priority from 0.969 to 0.967. Leaving the teacher is what the run is for, so a slow fall is not a fault by itself.
- **The held-out value reads 0.397, 0.398 and 0.403** at the start and after each batch. It is the value on the teacher's games, which this run no longer learns from.
- **The moves point the right way, weakly.** The two gains average +0.0093 ± 0.0035 a game. This is a first-order figure that leans on the value, and no strength read.
- **The two scores say nothing of learning.** The first batch was played by the starting state, and one batch's error is 3pp.
- **A block of 9,600 games is 20 batches, about 12 hours.**

