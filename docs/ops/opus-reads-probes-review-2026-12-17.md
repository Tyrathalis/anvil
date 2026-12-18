# Two Opus instances' review of v2's reads and of the probe fixes (2026-12-17)

The commits reviewed are `5936b98` to `7027c3c` on `claude/m14-reads-978a3b`: v2's paired read, variance split and close packet (`O-093`, `O-078`), and the fixes to the weight average, the gradient report and the Ante certifier (`O-023`). Astra and Neon are out of quota until 12-19, and an Opus instance briefed to break an instrument is the stand-in the user allowed 12-16. Each was a subagent of the session that wrote the code, given the code and the claims and told to break them, not to confirm them. One took the reads and one the probes. Neither edited a tracked file; their programs are in the session's scratch directory and are not kept.

**Verdict as given:** eleven faults in each half, every one reproduced. Three of the reads' faults gave a wrong figure or verdict. None of the probes' faults changes a figure on file: the certifier's top-level report and the promoted average both reproduced exactly.

**The session's reading:** the reviews found what the session's own tests did not look for. The tests held each instrument to data whose answer was known, and the faults were in designs the tests never built: several fits on one reference, a reference on other seeds, a deck met on both sides of the table, two runs of one recipe. Nineteen findings are fixed with a test each and three are recorded: one where the claim and not the code was wrong, one where the split's model has one deck factor and the fix is an error printed beside it, and one whose fix moves a figure on file. The finding that matters most is the first: a main run read as five fits against one reference would have had its t computed on an error 1.7 times too small.

## The reads

| Finding | Result |
|---|---|
| 1. With several fits against one shared reference, the pooled paired error took the rows as independent. Five fits gave an error 1.7 times too small, and `t` and `t_restated` were read on it | Fixed. A figure's `se` is clustered on the pairing key wherever a key is met twice, and is the plain error otherwise, where the two are the same number. A test simulates five fits on one reference and holds the error to the spread of the mean |
| 2. The restatement can move the arm's figure up: a key the arm lost and the reference lost the game of restates at 0, above a negative mean | Recorded, and the claim is corrected. Each lost key is at its worst for the arm, so the restated figure is the lowest the mean over every key can be; it was never a bound on the plain figure, and the docstrings said "worst case" without saying of what. A rule that the arm is below is registered on the plain figure. A faulted game of the reference now scores 1 for the reference, as a void one does |
| 3. `se_runs` was under the games-only error in 675 of 1,000 simulated reads with no run effect, because a run estimate below zero was added to the mean's variance | Fixed. A component is still printed uncut; an error of the mean is never under the one with fewer sources. Shares of the mean's variance are not printed where a part is below zero |
| 4. The strict close published a paired read whose reference shared 10 of 40 keys, 1 key or none | Fixed. A key one side holds and the other does not holds the strict close, and a read of fewer than two pairs has no figure |
| 5. A record with one pair held a null error, and `scripts/project_map.py` raised on it | Fixed at the source: a read with fewer than two scored games or two pairs writes no record |
| 6. The split's default unit, the read seat's deck, is unsound where a deck is met on both sides of the table. In a round robin where strength helps the seat that plays a deck and hurts the seat that faces it, its error with the decks as a sample was 3.4 times too large; where an arm's edge depends on the deck it faces, it hid the variance | Fixed for the error, recorded for the split. `reads.dyadic_se` is the error with the decks as a sample: two games are dependent where they share a deck in either seat. It is printed with every figure and tested against a simulated round robin. The split keeps its one deck factor and says in its report that its last error is not that error. On the era's reference read the score's error is 0.69pp over games, 0.72pp by matchup and 0.94pp with the decks as a sample, where the split's last line reads 1.80pp |
| 7. The run component's "+/-" was the delete-one-deck jackknife, 5.6 times too small on two runs | Fixed. The run component has no jackknife error; its line gives the range a variance on that many runs is known to within |
| 8. A paired read on two pools or two formats closed clean when `expect` named no pool | Fixed. `expect` names the pool, and two formats hold the close |
| 9. The pool check passed any side whose frames state no pool, which is every real v2 frame, and the packet's warning then fired on every read | Fixed. A blank pool or format is read from the run's manifest; a side that states none does not meet the expected pool; the packet says which fields differ |
| 10. `v2_game_score.py --source frames` on an old-bridge run read 0 games in silence, and a directory with nothing to read raised `FileNotFoundError` | Fixed. Both are refused by name, and the close reads such a directory as missing |
| 11. A key void on both sides was counted under side a alone; `lost_share` was described as a share of the arm's games; an omitted read whose runs are on disk said nothing of them | Fixed: counted under `both`, described as the share of the join's keys, and the packet says the runs are on disk |

What the reads survived: the split was unbiased on an unbalanced design over 6,000 simulations; `of_the_mean` matched the analytic variance of the mean; what a design cannot separate was named rightly in every case tried; the frames and the rows of the real run agreed in 240 of 240 games; a rule's statistic that is not a number read UNREADABLE and never "not triggered".

## The probes

| Finding | Result |
|---|---|
| 1. The v2 average accepted iterations of two runs of one recipe, which have one recipe and one empty lineage | Fixed. The inputs are in one run directory, and each input's stores are the longest input's or its first ones |
| 2. `--last 0` averaged every iteration, and a window over a missing iteration was taken as the last N | Fixed. N is at least two and the window is consecutive |
| 3. The old-checkpoint average counted a checkpoint twice when it came through a hard link or a copy | Fixed. The inputs' file hashes are compared |
| 4. The seed block's `var_ratio` is a game's variance ratio with an interval over seeds, not the ratio that says what a corrected read saves in seeds | Fixed. `var_ratio_of_mean` is the ratio of the clustered variances of the mean. On the evaluator's ledger it is 0.937 [0.881, 0.992] at the seed-split beta, beside the per-game 0.953 [0.918, 0.989] |
| 5. The interval "with beta fitted again in each resample" is the in-sample ratio, 1 minus a squared correlation: it cannot pass 1 and was printed beside an out-of-sample point as if it were its interval | Fixed. It is named `var_ratio_insample`, printed with its own point (0.936 [0.896, 0.967]) and said to flatter |
| 6. One seed of another type raised out of the whole certifier, and one ledger with no seed dropped the seed block without a word | Fixed. Seeds of two types sort, and a report with no seed block says why |
| 7. Four seeds, one of them holding 200 of 203 games, printed a block with no warning | Fixed. A block on fewer than 20 seeds, or with a seed holding over a fifth of the games, carries a warning |
| 8. The die term leaves out the game and not its seed, which favours the correction by about 0.003 of variance ratio | Recorded, not fixed. The term is the top-level report's, and changing it moves the figures on file (`O-148`) |
| 9. `prio` and `other_heads` were labelled past what they hold. A pay-class window trains the pointer too, and `other_heads` held the auxiliary plan heads and the retired scheduler, 60% of its parameters | Fixed. Those modules are the group `aux`, and `prio`'s description says when it is the priority choice's alone. No S on file moves: the modules read exactly zero on both real probes |
| 10. `--groups 'all,*'` was refused | Fixed |
| 11. The trainer refused an average only because it has no optimiser file, and a dangling link as `--out` was written through | Fixed. The trainer refuses an average by its kind, and a link is a place something is |

Found beside the review and not this branch's: `scripts/grad_probe_report.py --kinds` raises on the stored λ = 0.8 probe, and its `kind_of` reads every `crn-s*-h0` and `-h1` store as self-play (`O-149`).

What the probes survived: the promoted average reproduced bit for bit in four input orders; a model file swapped after its manifest was written was caught; the certifier's top level was identical to the old function on the real ledger and on a mirror of it; the seed bootstrap's variance equalled a brute-force one to 3.5e-17; the clustered error covered 88.2% at a nominal 90% on 80 correlated seeds of unequal size; the modules' Gram matrices summed to `all` exactly on both real probes; `not_trunk` gave the old `heads` rows to the last digit; and the excess-count test of `ante_draw_splits.py` had a z of unit spread on null draws.

## Not reviewed

Rule boundaries in `arm_close_report.rule_outcome`, which the close reuses; `--against` parsing with unequal lists; fits of unequal size in a pooled figure; a seat that is the answerer in only some games of a run; real self-play v2 frames, of which there are none; the `--json` output of the gradient report; `ante_draw_splits.py`'s shuffle counting on real stores; and two writers of one `--out`.
