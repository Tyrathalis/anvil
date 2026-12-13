# The v2 scorer pilot: a unified option scorer distilled from `iter-405`

**Doc status:** historical · closed 2026-12-13 by the user; the second of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-071`); built and sized 2026-12-11; the user agreed the data, budget and lines 12-11; a [Neon review](../ops/neon-scorer-review-2026-12-11.md) of 12-11 found defects in the trainer's data path and read-outs, fixed the same day, and gaps in the lines; the user agreed the amended lines 12-11, with the carry-off read run only on a fail; the arm's file is written; the teacher games closed clean and the fit, run `v2-scorer-fit`, and reads closed; the 96,000 checkpoint reads −2.66 ± 0.69pp and fails the pass line; two reviews of 12-12 ([GPT](../ops/gpt-pilot-review-2026-12-12.md), [Neon](../ops/neon-pilot-review-2026-12-12.md)) found the student was served trigger confirmations it was never trained on, so the line-3 conclusion is withdrawn; a second round with that decision trained, run `v2-scorer-r2` (arm `v2-scorer-pilot-r2`), closed 12-12: the 96,000 checkpoint reads −1.47 ± 0.70pp, still under the pass line, with drift and two surfaces flagged and the budget's gain not shown, so line 3 does not apply; the user reads drift as a large part of the remaining gap and holds the surfaces' form (`O-083`); a third round with the student's own games in the stores, run `v2-scorer-r3` (arm `v2-scorer-pilot-r3`), closed 12-13: the 96,000 checkpoint reads −0.69 ± 0.67pp against the no-carry teacher, inside the pass line, with the gain over the second round not shown; a head to head against that teacher closed 12-13 at 0.4925 ± 0.0037, t −2.04, the student losing by a little (run `v2-scorer-h2h`; arm `v2-scorer-pilot-h2h`; [record](m13-running-record.md), 12-13 09:45)

The pilot asks one question: does a fresh network whose every decision is one function, score(state, context, candidate), reach `iter-405`'s strength when it is trained only to match `iter-405`? It is v2's first rung run on today's inputs. The direction is in the [sketch](v2-value-architecture-sketch.md); the sessions that planned and built it are in the [record](m13-running-record.md), 12-10 23:22 to 12-11.

## What is decided (the user, 12-10)

- **The network is v2's architecture from a fresh start.** It is not `iter-405`'s trunk with a new head.
- **The pilot is Python only.** It keeps today's observation, today's served surfaces and today's bridge on the pin `2d10c8b369`, with the mode gate on and no ability text at the pointer, since `iter-405` was trained that way. The payment tag is not served and is not in the pilot.
- **A fail does not stop v2.** It decides whether the charter may assume a fresh network, one scorer and a supervised first rung, or carries a fallback.

## What is built (12-11; reviewed by Neon 12-11 and corrected)

- **The network** is `ScorerNet` in [`anvil/policy/scorer.py`](../../anvil/policy/scorer.py): AnvilNet's card encoder, assembler and trunk at a fresh initialisation, a layer norm on the trunk's output that AnvilNet does not have, a value head, and one scorer. It has 46.2M parameters, of which about 2.2M are the assembler's plan and schedule parameters and are never read.
- **One scorer.** A logit is the dot product of a query and a key. The query is made from the state read-out, a context and the running sum of the picks so far. The context is the factor (which question), the task, the asking method and a context candidate: the creature a combat row is about, the spell whose targets are being chosen, the ability a surface resolves. The key is made from the candidate: an entity's trunk output, a player, an ability descriptor, a number carried as its value, or a literal (pass, stop, yes, no, none).
- **Every served head is a candidate list.** Priority, cast targets, X, the yes-or-no and number tasks, the mulligan tuck, attack, block and the six served surfaces. A selection is decoded one pick at a time. A pick is fed back through a two-layer map of the context and the pick, so that the memory keeps which context took which pick (linear until the GPT review of 12-11; the sizing figures are of the linear form).
- **Combat is decoded one row at a time, and every row's picks are fed to the rows after it.** An attack row answers how many of its group attack (a number from 0 to the group's size) and then what they attack. A block row answers which attacker it blocks, or none, and then how many of its group block. There is no count head. AnvilNet decides its combat rows independently of one another, so this is a change of form and not only of parameters.
- **No fixed caps in the scorer.** A number is a candidate, so a range of any size is a list. A decode runs for as many picks as its caller asks. The widths that remain (four target slots, twelve surface slots, eighteen number classes, a group of twelve) belong to today's batch layout and to the server's reply shape.
- **Serving.** `ScorerNet.act` returns what `AnvilNet.act` returns, greedy or sampled under the same noise tensors. A checkpoint whose config carries `arch: scorer` is built by `build_net` and played by `anvil.bridge.server`, which serves combat and the checkpoint's surface shapes and carries no plan vector and no schedule for it. The read drivers take the checkpoint unchanged.
- **The loss** is in [`anvil/training/scorer_loss.py`](../../anvil/training/scorer_loss.py). The teacher and the student run teacher-forced on one batch, both forced along the stored game's picks. At each decision factor the loss is the divergence from the teacher's distribution to the student's over the same legal candidates. A window's factors are summed and the batch is averaged over windows. The stored pick is never a label. Every factor is counted on real choices only: an element with one open candidate agrees by construction and is left out. The value head matches the teacher's win probability.
- **The trainer** is `uv run python -m anvil.training.scorer_distill`. It reads windows through `PriorityWindows`, the one loader that yields every served task from a store's decision records, in one shuffled game order across stores and through a shuffle buffer. A store named `path:seat` gives one seat's windows, for a store whose other seat the teacher did not play. A deck pair's games are held out together, one pair in fifty. The learning rate holds after its warm-up; a checkpoint to be read is a short annealed branch off the held run (`--save-at`, `--init`, `--decay-steps`). Every evaluation reads the whole held-out split, teacher-forced, and also reads each combat row's first factor decoded on the student's own picks. It also reads a checkpoint on any store (`--eval-only`, `--split all`) and measures the offline teacher against its served record (`--check-mu`).
- **Tests:** `tests/test_scorer_net.py`, eight tests on a small network: the layouts and closed candidates match AnvilNet's, the loss counts real choices and trains, the scorer's main parameters get a gradient, `act` replies in AnvilNet's shape greedy and sampled, and the split holds a pair out together.

## What the sizing found (12-11)

- **The offline teacher is close to the served one.** The server carries a plan vector and schedule tokens for `iter-405`, and the loader rebuilds neither. On 14,455 sampled priority windows of 30 games the recorded log-probability of the pick exceeds the offline one by 0.0039 ± 0.0008 nats on average.
- **The eight stores of 12-09 hold 2.05M training windows** (`onp405-0` to `onp405-7`: 3,840 self-play games of `iter-405` sampled at temperature 1 on the pin `24598437de`). The held-out split is 2% of games, 45,875 windows.
- **The sizing fit ran 12,000 steps at batch 256 in 0.62 hours** (run `v2-scorer-size`, 5.4 steps a second, 1.5 passes over the data, cosine learning rate from 3e-4). Training and held-out divergence are level at its end (0.0413 and 0.0398 on the priority pick), so it has not started to fit the training games.
- **The priority pick's held-out divergence fell from 0.131 at step 1,000 to 0.040 at step 12,000,** about as the inverse square root of the steps. At its end the student's top candidate is the teacher's on 94.9% of 30,586 windows with a choice, and on 72.7% of the 4,542 where the teacher's top candidate is not pass.
- **By factor at step 12,000, held-out agreement and count on real choices** (reread 12-11 after Neon's review; 80 held-out games, the second of each pair trained on): cast targets 0.917 (2,037); the attack number 0.946 (1,789); the defender 0.918 (110); the block pick 0.694 (513); the surfaces between 0.62 and 0.82 (81 to 785 each); yes-or-no 0.948 (213); the tuck 0.80 (83); X 0.50 (54). The block number (8) and the number ask (10) are too rare to read. The figures first written here counted forced elements and read higher: targets 0.971, the defender 0.989, the surfaces 0.79 to 0.91.
- **Combat decoded on the student's own picks reads about the same** as on the stored ones: the attack number 0.941 against 0.946 and the block pick 0.696 against 0.694.
- **The server plays it.** The step-12,000 checkpoint read 0.5271 ± 0.0224 against the plain heuristic on 499 games on the pin's jar; game 218 of seat 0 ran out of heap twice and was skipped, which the read's report does not count as a crash. Paired with `iter-405`'s arms on file it is −3.61 ± 2.26pp (run `v2-scorer-size-read`). This is a smoke of the serving path on a 37-minute fit, not the pilot's read.

## The fit's data, budget and lines (agreed by the user 12-11 before Neon's review; amended below)

**Data.** The eight stores of 12-09 and 24 new ones on the pin's jar `2d10c8b369`, seed base 20270211: 16 of self-play and 8 with `iter-405` against the plain heuristic, four a seat, all sampled at temperature 1 (`scripts/v2_scorer_gen.sh`; run `v2-scorer-gen`, launched 12-11 10:59). The read is against the heuristic, and the first eight stores hold no game against it. The read's own seeds (20261107) are in no store. That is 15,360 games, about four times the windows.

**Budget.** 96,000 steps at batch 256, about five hours: eight times the sizing fit and about three passes over the larger set. Checkpoints at 24,000, 48,000 and 96,000 steps.

**The read.** A paired plain read against `iter-405`'s arms on file, 2,500 games a seat on the seeds of 11-07, at each of the three checkpoints. A paired difference on 5,000 games has a standard error near 0.7pp. Held-out agreement by factor is read beside it.

**The lines.**

1. **Pass:** the paired difference at 96,000 steps is −1.0pp or better. The charter assumes a fresh network, one scorer and a supervised first rung.
2. **Below that, the gap is diagnosed in this order.**
   - **A surface's form.** A factor with 1,000 or more held-out elements whose agreement is under 0.90 at the end, and whose divergence fell by less than a tenth over the second half of the budget, is flagged. The charter keeps a joint form for a flagged surface. The block pick is the one to watch.
   - **Drift.** With no factor flagged: the student plays 500 games and `iter-405` labels them. Agreement on the priority pick where the teacher acts is compared between the student's games and the teacher's. A fall of 2 points or more is drift, and labelling the student's own games becomes part of rung 1. The trainer reads such a store as it is.
   - **Budget.** The gap is read at the three checkpoints. If the gap is still closing (the 96,000-step gap is better than the 48,000-step gap by more than one standard error of their difference) the budget is doubled once, and the fitted curve is rung 1's cost estimate.
3. **A gap worse than −1.0pp that is flat across the three checkpoints and traces to neither a surface nor drift changes course:** rung 1 starts from `iter-405`'s weights.

## Amendments after Neon's review (the session's proposal; agreed by the user 12-11)

The pass line, the data and the read stand. Five things change.

1. **The schedule.** The held run goes to 93,000 steps at a held learning rate. The checkpoints read are three branches annealed to zero over 3,000 steps, from steps 21,000, 45,000 and 93,000, so each has 24,000, 48,000 and 96,000 steps behind it and was read at a learning rate of zero. It costs about 20 more minutes. A doubling extends the held run and wastes nothing.
2. **Line 2a, a surface's form,** is read on real choices, between the 48,000 and 96,000 branches' `eval.json` (the same held-out games, both annealed). It covers the combat and surface factors, cast targets and the tuck, not the priority pick. The floor is 300 real choices, which at about 307 held-out games every factor above is expected to clear but the block number. Agreement under 0.90 and a divergence that fell by less than a tenth flags it, as before. Combat is read on the student's own picks.
3. **Line 2b, drift,** names its protocol: the 96,000 checkpoint plays 480 self-play games sampled at temperature 1 on a seed base no store uses, as the teacher's stores were made, and `iter-405` labels all of them (`--eval-only --split all`). The fall of 2 points is in agreement where the teacher acts, against the held-out figure of the self-play stores.
4. **Line 2c, budget,** takes its standard error from pairing the two checkpoints' arms directly. The three diagnoses are all read whenever line 1 fails, and they are acted on in the order written. A 96,000 gap that is no better than the 48,000 gap by more than that standard error, a regression included, is "not closing" and goes to line 3 when nothing is flagged.
5. **A new first diagnosis, the carry.** `iter-405`'s arms on file were served with its plan vector and schedule tokens. The student's teacher had neither. If line 1 fails, `iter-405` is read without them on the same 5,000 games (about 2.5 hours; the server needs a switch for it) before anything else, and the student's gap is taken against that read. The user chose to run it only on a fail (12-11).

The arm's file also carries the exception to `O-024` (the 11-07 seeds are kept so the read pairs with arms on file), the veto rate at each checkpoint, and each read's `skips.json`.

## The fit

Run `v2-scorer-gen` closed clean on 12-11: 24 stores, 11,520 games, 1 crash, and the heuristic stores hold the model in the seat their names say ([record](m13-running-record.md), 12-11 17:05). Run `v2-scorer-fit` was launched through the launcher the same day: the held run to 93,000 steps, then the three annealed branches. It closed clean at 23:26, and run `v2-scorer-reads` is playing the three paired reads ([record](m13-running-record.md), 12-11 23:30). The arm's file is [`v2-scorer-pilot.yaml`](../data/arms/v2-scorer-pilot.yaml), with the pass line and the budget line as its rules and the other diagnoses in its header.

## The second round

The first round's student was served trigger confirmations it was never trained on (`O-080`). Run `v2-scorer-r2` trained that decision and changed nothing else. Its figures are in the [packet](../generated/arms/v2-scorer-pilot-r2.md) and the [record](m13-running-record.md), 12-12 20:40.

- **Line 1 fails.** The 96,000 checkpoint reads −1.47 ± 0.70pp against `iter-405` on 4,998 pairs. The first round read −2.66 ± 0.69pp.
- **Line 2a flags two surfaces at the threshold.** They are the ordering surface (agreement 0.849, divergence down 9%) and the set surface (0.772, down 5%). The first round's fit read both over the tenth.
- **Line 2b flags drift.** Agreement where the teacher acts falls 2.32 points from the teacher's greedy read games to the student's own, against the line's 2.
- **Line 2c does not show a gain.** The 96,000 arms read +0.05 ± 0.66pp over the 48,000 arms and +2.02 ± 0.69pp over the 24,000 arms.
- **Line 3 does not apply as written,** since the gap traces to a surface and to drift. The user holds the two surfaces' form as a note for v2 scoping (`O-083`) and asked for a third round on drift.

## The third round

Run `v2-scorer-r3` adds 3,840 games played by the second round's 96,000 checkpoint to the stores, labelled by the teacher as every store is, and refits from scratch on the same schedule. Each new arm is paired with the second round's arm of the same budget, and the pass line is kept beside it ([arm file](../data/arms/v2-scorer-pilot-r3.yaml)). The user leans to moving on if the round is clearly moving in the right direction.

Two reviews of 12-12 evening ([GPT](../ops/gpt-pilot-r2-review-2026-12-12.md), [Neon](../ops/neon-pilot-r2-review-2026-12-12.md)) qualify both rounds:

- **The matched reference is `iter-405` without the carry** (amendment 5), and against it the second round reads −1.23 ± 0.68pp.
- **Line 2b's instrument changed in the second round** from amendment 3's sampled self-play games to the reads' own greedy games, with the 2-point line kept. The fall of 2.33 points has an interval that holds the line, and much of it may be one refused play asked again (`O-084`).
- **The two surface flags are read as noise,** and the teacher has no joint form to keep (`O-083`).
- **The third round tests a recipe, not a cause:** it changes the amount of data, the passes over each store and the positions at once. Its arm file was amended before any result.

The round closed 12-13 ([packet](../generated/arms/v2-scorer-pilot-r3.md); [record](m13-running-record.md), 12-13 09:45):

- **The 96,000 checkpoint is inside the pass line, not firmly.** It reads −0.69 ± 0.67pp against the no-carry teacher and −0.91 ± 0.69pp against the arms on file, each on 4,999 pairs.
- **The gain from the student's own games is not shown.** Against the second round's arm of the same budget it reads +0.54 ± 0.66pp at 96,000, −0.34 ± 0.68pp at 48,000 and +0.12 ± 0.67pp at 24,000.
- **The fall on a student's own games is 1.46 points against the second round's 2.33,** and most of that change is in the games. The figures carry no uncertainty (`O-084`).

## The head to head

Run `v2-scorer-h2h` seats the third round's 96,000 checkpoint against `iter-405` served without its carry, 5,000 games in each seating on seeds no earlier read used ([arm file](../data/arms/v2-scorer-pilot-h2h.yaml)). Neon's review asked for it and the user agreed to it 12-13. The pass line is not applied to it; at t ≤ −2 the student loses at one table and the size is talked over with the user.

**Closed 12-13 12:48 (rc 0): the student scored 0.4925 ± 0.0037 on 9,998 games, t −2.04 against a half** (4,887 wins, 5,037 losses, 74 draws; [packet](../generated/arms/v2-scorer-pilot-h2h.md)). The rule `h2h-student-loses` is triggered at its edge and resolved in the arm's file. The cost of the fresh network at one table is 0.75 ± 0.37 points of score, which is 1.5 ± 0.7 points of win share. It agrees in sign and rough size with the read against the heuristic, −0.69 ± 0.67pp. Seat 0 skipped game 2672, one game crashed, and one model error is counted on the damage surface; both seats were routed on every request. The user closed `O-071` on this 12-13.

## What the pilot settled

A fresh network whose every decision is the one scorer holds `iter-405`'s play to within a point: −0.69 ± 0.67pp against the no-carry teacher over the heuristic and 0.4925 ± 0.0037 head to head. The architecture is therefore no objection to starting v2 fresh. The student's own games in the stores showed no gain at this size (+0.54 ± 0.66pp over the second round). The user's reading 12-13 is that v2's main run starts fresh, for a ladder of checkpoints under the new recipe and as the one clean test that the recipe climbs, and that `iter-405` and the distilled student stay as vehicles for pilots. The drift instrument (`O-084`) and the joint-form question (`O-083`) outlive the pilot.

**The drift instrument at size (12-13, after the close).** By first instances of each ask, neither student agrees less with the teacher on its own games (+0.67 ± 0.15 and +0.55 ± 0.15 points); the raw fall of 2.33 and 1.46 points that the second round's flag was read on is in repeated asks ([record](m13-running-record.md), 12-13 13:46).

