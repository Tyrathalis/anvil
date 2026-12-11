# The v2 scorer pilot: a unified option scorer distilled from `iter-405`

**Doc status:** living · the second of [ADR-0139](../decisions/ADR-0139-m13-closeout.md)'s three pre-charter pieces (registry `O-071`); built and sized 2026-12-11; the user agreed the data, budget and lines 12-11; the fit is not launched and waits on a Neon review and the teacher games

The pilot asks one question: does a fresh network whose every decision is one function, score(state, context, candidate), reach `iter-405`'s strength when it is trained only to match `iter-405`? It is v2's first rung run on today's inputs. The direction is in the [sketch](v2-value-architecture-sketch.md); the sessions that planned and built it are in the [record](m13-running-record.md), 12-10 23:22 to 12-11.

## What is decided (the user, 12-10)

- **The network is v2's architecture from a fresh start.** It is not `iter-405`'s trunk with a new head.
- **The pilot is Python only.** It keeps today's observation, today's served surfaces and today's bridge on the pin `2d10c8b369`, with the mode gate on and no ability text at the pointer, since `iter-405` was trained that way. The payment tag is not served and is not in the pilot.
- **A fail does not stop v2.** It decides whether the charter may assume a fresh network, one scorer and a supervised first rung, or carries a fallback.

## What is built (12-11; not reviewed)

- **The network** is `ScorerNet` in [`anvil/policy/scorer.py`](../../anvil/policy/scorer.py): AnvilNet's card encoder, assembler and trunk at a fresh initialisation, a value head, and one scorer. It has 46.2M parameters.
- **One scorer.** A logit is the dot product of a query and a key. The query is made from the state read-out, a context and the running sum of the picks so far. The context is the factor (which question), the task, the asking method and a context candidate: the creature a combat row is about, the spell whose targets are being chosen, the ability a surface resolves. The key is made from the candidate: an entity's trunk output, a player, an ability descriptor, a number carried as its value, or a literal (pass, stop, yes, no, none).
- **Every served head is a candidate list.** Priority, cast targets, X, the yes-or-no and number tasks, the mulligan tuck, attack, block and the six served surfaces. A selection is decoded one pick at a time.
- **Combat is decoded one row at a time, and every row's picks are fed to the rows after it.** An attack row answers how many of its group attack (a number from 0 to the group's size) and then what they attack. A block row answers which attacker it blocks, or none, and then how many of its group block. There is no count head. AnvilNet decides its combat rows independently of one another, so this is a change of form and not only of parameters.
- **No fixed caps in the scorer.** A number is a candidate, so a range of any size is a list. A decode runs for as many picks as its caller asks. The widths that remain (four target slots, twelve surface slots, eighteen number classes, a group of twelve) belong to today's batch layout and to the server's reply shape.
- **Serving.** `ScorerNet.act` returns what `AnvilNet.act` returns, greedy or sampled under the same noise tensors. A checkpoint whose config carries `arch: scorer` is built by `build_net` and played by `anvil.bridge.server`, which serves combat and the checkpoint's surface shapes and carries no plan vector and no schedule for it. The read drivers take the checkpoint unchanged.
- **The loss** is in [`anvil/training/scorer_loss.py`](../../anvil/training/scorer_loss.py). The teacher and the student run teacher-forced on one batch, both forced along the stored game's picks. At each decision factor the loss is the divergence from the teacher's distribution to the student's over the same legal candidates. A window's factors are summed and the batch is averaged over windows. The stored pick is never a label. The value head matches the teacher's win probability.
- **The trainer** is `uv run python -m anvil.training.scorer_distill`. It reads windows through `PriorityWindows`, the one loader that yields every served task from a store's decision records, and passes them through a shuffle buffer. It writes checkpoints at fractions of the budget (`--save-at`), resumes (`--resume`), reads a checkpoint on the held-out games (`--eval-only`) and measures the offline teacher against its served record (`--check-mu`).
- **Tests:** `tests/test_scorer_net.py`, five tests on a small network: the layouts and closed candidates match AnvilNet's, the loss trains and every scorer parameter gets a gradient, and `act` replies in AnvilNet's shape greedy and sampled.

## What the sizing found (12-11)

- **The offline teacher is close to the served one.** The server carries a plan vector and schedule tokens for `iter-405`, and the loader rebuilds neither. On 14,455 sampled priority windows of 30 games the recorded log-probability of the pick exceeds the offline one by 0.0039 ± 0.0008 nats on average.
- **The eight stores of 12-09 hold 2.05M training windows** (`onp405-0` to `onp405-7`: 3,840 self-play games of `iter-405` sampled at temperature 1 on the pin `24598437de`). The held-out split is 2% of games, 45,875 windows.
- **The sizing fit ran 12,000 steps at batch 256 in 0.62 hours** (run `v2-scorer-size`, 5.4 steps a second, 1.5 passes over the data, cosine learning rate from 3e-4). Training and held-out divergence are level at its end (0.0413 and 0.0398 on the priority pick), so it has not started to fit the training games.
- **The priority pick's held-out divergence fell from 0.131 at step 1,000 to 0.040 at step 12,000,** about as the inverse square root of the steps. At its end the student's top candidate is the teacher's on 94.9% of 30,586 windows with a choice, and on 72.7% of the 4,542 where the teacher's top candidate is not pass.
- **By factor at step 12,000, held-out agreement and count:** cast targets 0.971 (5,416); the attack number 0.938 (1,671); the defender 0.989 (1,379); the block pick 0.715 (491); the surfaces between 0.79 and 0.91 (71 to 1,406 each); yes-or-no 0.959 (196); the tuck 0.77 (66); X 0.46 (54); the block number 0.55 (20); the number ask 0.55 (11). The last five are too rare in 77 held-out games to read.
- **The server plays it.** The step-12,000 checkpoint read 0.5271 ± 0.0224 against the plain heuristic on 499 games on the pin's jar, with no crash; paired with `iter-405`'s arms on file it is −3.61 ± 2.26pp (run `v2-scorer-size-read`). This is a smoke of the serving path on a 37-minute fit, not the pilot's read.

## The fit's data, budget and lines (the session's proposal; agreed by the user 12-11, before Neon's review)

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

## Before the fit launches

1. Neon's independent review of the build and the lines is read (asked for by the user 12-11; brief in `data/runs/neon-2026-12-11-scorer/`), and what it changes is put to the user.
2. `v2-scorer-gen` closes and its 24 stores are checked (games, crashes, windows per store).
3. The arm's file is written under `docs/data/arms/` with the lines as its rules.
